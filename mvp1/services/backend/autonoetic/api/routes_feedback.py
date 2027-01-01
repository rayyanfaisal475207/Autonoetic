"""Typed feedback (MVP1 8): every user reaction is a typed event in ``feedback_events``.

The types and their targets (REQ-4.17-02) and what each handler changes (REQ-4.17-03) are in
``autonoetic.feedback.handlers``: facts (``correct``, ``confirm``, ``save``, ``delete``),
relevance of an answer or a cited item, convincing ratings, and a suggestion's accept or reject,
timing, ``ignore`` and action outcomes (``acted``, ``completed``, ``not_completed``).

**The pipeline** (REQ-4.17-04, -07). The owner, the target and the type are checked, then the
event is stored. Invalid feedback is stored as ``rejected`` with a ``reason`` code and answered
with its problem (404 for a missing target, 422 for a type that doesn't apply to it); a target
that is another user's is refused exactly like a missing one and writes a security audit event
(``feedback.foreign_target``). Valid feedback is stored as ``pending`` and its handler then
runs outside that transaction: 200 with ``applied`` when it worked, the problem when the target
refused it (stored as rejected: 409 for a closed suggestion or a deleted fact, 412 for a stale
fact). Any other failure answers 202 with ``pending``: the worker retries it with backoff, 5
times, then dead-letters it (``dead``). The web app shows "Saving…" while it polls
``GET /feedback/{feedback_id}``, then an error with a retry, ``POST /feedback/{feedback_id}/retry``
(409 for an event that isn't dead).

**Idempotent:** a request with an ``Idempotency-Key`` is replayed by the shared idempotency
layer (``autonoetic.api.idempotency``, MC1): the same request returns the stored response with
``Idempotent-Replayed: true``, a different request with the key is refused. The event is also
unique per ``client_event_id`` (the key when the body gives none): a repeat of a body-keyed
event returns the first response with ``replayed: true`` and changes nothing.
**Ownership:** a target or an event that isn't the caller's (or doesn't exist) is a 404, never a
403. A repeat of a rejected event's key answers its problem again.

**Undo** (MVP2 10): ``POST /feedback/{feedback_id}/undo`` undoes a relevance or convincing
rating within ten minutes of giving it (``undo_until`` in its response). The undo is a feedback
event of its own (``feedback_type = "undo"``, REQ-4.17-05: events are never changed): the
target's rating is what it was before (the rating it superseded, or none, ``result.restored``)
and the weights or trust are recomputed from it. Idempotent: undoing an undone rating again
returns the first undo's response with ``replayed: true``. 409 ``conflict`` when the ten
minutes have passed, a later rating of the same target replaced it or the rating was never
applied; 422 for anything that
is not a relevance or convincing rating; 404 for another user's rating.

**Trust** (MVP2 10, REQ-4.17-09): ``GET /feedback/trust`` reads the signed-in user's explanation
trust aggregates: per explanation type (``answer``, ``suggestion``) the trust
``(convincing + 0.5 * partial + 1) / (n + 2)`` with its counts and weekly trend. Read-only;
a measurement that never changes retrieval or suggestions.
"""

from datetime import date, datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from autonoetic_contracts.errors import ErrorCode
from autonoetic_contracts.feedback import FeedbackHandlerStatus
from autonoetic_contracts.ids import uuid7
from fastapi import APIRouter, Header, Request, Response
from pydantic import AwareDatetime, BaseModel, Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from autonoetic.api.deps import ClockDep, ConsentedDep, EngineDep
from autonoetic.api.errors import ProblemError
from autonoetic.api.idempotency import IdempotentDep
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import FeedbackEvent
from autonoetic.feedback.handlers import (
    ALLOWED,
    FeedbackRefusedError,
    HandlerContext,
    NotRetryableError,
    attempt,
    check_request,
    find_target,
    foreign_target,
    queue,
)
from autonoetic.feedback.handlers import retry as retry_event
from autonoetic.feedback.model import TIMING, UNDO_WINDOW
from autonoetic.feedback.store import (
    UNDOABLE,
    RatingSupersededError,
    lock_feedback,
    trust_summary,
    undo_rating,
    user_timezone,
)
from autonoetic.policy.audit import Actor, write_audit

router = APIRouter(prefix="/api/v1")

__all__ = ["ALLOWED", "router"]

FeedbackType = Literal[
    "correct",
    "confirm",
    "save",
    "delete",
    "relevant",
    "not_relevant",
    "convincing",
    "partial",
    "not_convincing",
    "accept",
    "reject",
    "snooze",
    "not_now",
    "dismiss",
    "ignore",
    "acted",
    "completed",
    "not_completed",
]
TargetType = Literal["fact", "message", "citation", "suggestion"]
HandlerStatus = Literal["pending", "applied", "rejected", "dead"]


class FeedbackIn(BaseModel):
    target_type: TargetType
    target_id: UUID
    feedback_type: FeedbackType
    citation_ref: UUID | None = None
    value: Annotated[str, Field(min_length=1, max_length=500)] | None = None  # for correct
    note: Annotated[str, Field(max_length=300)] | None = None
    # For correct: when the corrected value holds (REQ-4.11-03). Left out: from now on, until
    # the fact's own rule says it lapses.
    valid_from: AwareDatetime | None = None
    valid_until: AwareDatetime | None = None
    expected_row_version: int | None = None  # for correct, confirm: refuse if the fact changed
    # For dismiss ("Don't suggest this") and reject: why. ``too_many`` also switches a
    # dismissal to Minimal mode.
    reason: Literal["not_relevant", "wrong_time", "wrong_facts", "too_many"] | None = None
    snooze_hours: Annotated[int, Field(ge=1, le=168)] | None = None  # for snooze
    client_event_id: Annotated[str, Field(min_length=1, max_length=200)] | None = None

    @model_validator(mode="after")
    def _valid_time(self) -> "FeedbackIn":
        if self.valid_from and self.valid_until and self.valid_until <= self.valid_from:
            raise ValueError("valid_until must be after valid_from")
        return self


class FeedbackOut(BaseModel):
    id: UUID
    target_type: str
    target_id: UUID
    feedback_type: str
    # pending: stored, its handler not applied yet (being retried); applied; rejected (invalid,
    # with ``reason``); dead: every attempt failed and nothing changed: retry it.
    handler_status: HandlerStatus
    reason: str | None = None  # a rejection's reason code (FeedbackRejectReason)
    result: dict[str, Any]
    replayed: bool = False
    # A relevance or convincing rating can be undone until then (MVP2 10).
    undo_until: datetime | None = None


def _context(request: Request) -> HandlerContext:
    return HandlerContext(
        embedder=lambda: request.app.state.answers().embedder,
        timing_engine=request.app.state.settings.timing_engine,
    )


def _out(stored: dict[str, Any], **changes: Any) -> FeedbackOut:
    return FeedbackOut.model_validate({**stored, **changes})


def _replay(event: FeedbackEvent) -> FeedbackOut:
    """A repeated submission: the stored response again (a rejection raises it again)."""
    problem = (event.response or {}).get("problem")
    if event.handler_status == FeedbackHandlerStatus.REJECTED and isinstance(problem, dict):
        raise ProblemError(int(problem["status"]), ErrorCode(problem["code"]), problem["detail"])
    return _out(event.response, handler_status=event.handler_status, replayed=True)


def _status_code(out: FeedbackOut) -> int:
    return 200 if out.handler_status == "applied" else 202  # pending or dead: not saved yet


def _payload(session: Session, body: FeedbackIn, user_id: UUID) -> dict[str, Any]:
    payload = body.model_dump(
        mode="json",
        exclude={"client_event_id", "target_type", "target_id", "feedback_type", "citation_ref"},
        exclude_none=True,
    )
    if body.target_type == "suggestion" and body.feedback_type in TIMING:
        # The zone it was binned in, so the nightly rebuild bins it the same way.
        payload["timezone"] = user_timezone(session, user_id)
    return payload


def _validate(session: Session, body: FeedbackIn, user_id: UUID, now: datetime) -> None:
    """Owner, target and type (REQ-4.17-04): a refusal names its reason. Another user's
    target is refused exactly like a missing one, and writes a security audit event."""
    try:
        find_target(session, body.target_type, body.target_id, body.citation_ref)
    except FeedbackRefusedError:
        if foreign_target(session, body.target_type, body.target_id):
            write_audit(
                session,
                at=now,
                actor=Actor.USER,
                action="feedback.foreign_target",
                user_id=user_id,
                target_type=body.target_type,
                target_id=str(body.target_id),
                details={"feedback_type": body.feedback_type, "status": 404},
            )
        raise
    check_request(body.target_type, body.feedback_type, body.citation_ref, body.value)


@router.post(
    "/feedback",
    response_model=FeedbackOut,
    dependencies=[IdempotentDep],
    responses={202: {"model": FeedbackOut, "description": "Stored; its handler is retrying"}},
)
def give_feedback(
    body: FeedbackIn,
    request: Request,
    response: Response,
    ctx: ConsentedDep,
    engine: EngineDep,
    clock: ClockDep,
    idempotency_key: Annotated[str | None, Header()] = None,
) -> FeedbackOut:
    """Store one typed feedback event, then apply its handler (REQ-4.17-01, -04, -07). 200 when
    applied; 202 when stored but not applied yet (``pending``: retried in the background, poll
    ``GET /feedback/{id}``); a refusal is stored as rejected and answered with its problem."""
    key = body.client_event_id or idempotency_key
    if not key:
        raise ProblemError(428, ErrorCode.IDEMPOTENCY_KEY_REQUIRED, "send an Idempotency-Key")
    now = clock.now()
    event_id = uuid7(now)
    refused: FeedbackRefusedError | None = None
    with tenant_transaction(engine, ctx.user_id) as session:
        earlier = session.scalar(
            select(FeedbackEvent).where(
                FeedbackEvent.user_id == ctx.user_id, FeedbackEvent.client_event_id == key
            )
        )
        if earlier is not None:
            out = _replay(earlier)
            response.status_code = _status_code(out)
            return out
        try:
            _validate(session, body, ctx.user_id, now)
        except FeedbackRefusedError as exc:
            refused = exc
        status = FeedbackHandlerStatus.REJECTED if refused else FeedbackHandlerStatus.PENDING
        stored: dict[str, Any] = FeedbackOut(
            id=event_id,
            target_type=body.target_type,
            target_id=body.target_id,
            feedback_type=body.feedback_type,
            handler_status=status.value,
            reason=refused.reason.value if refused else None,
            result={},
            undo_until=now + UNDO_WINDOW if body.feedback_type in UNDOABLE else None,
        ).model_dump(mode="json")
        if refused is not None:
            stored["problem"] = refused.problem()
        event = FeedbackEvent(
            id=event_id,
            user_id=ctx.user_id,
            client_event_id=key,
            target_type=body.target_type,
            target_id=body.target_id,
            citation_ref=body.citation_ref,
            feedback_type=body.feedback_type,
            payload=_payload(session, body, ctx.user_id),
            handler_status=status.value,
            reject_reason=refused.reason.value if refused else None,
            response=stored,
            created_at=now,
            handled_at=now if refused else None,
        )
        session.add(event)
        if refused is None:
            session.flush()
            queue(session, event, now)  # the worker's delivery, should this attempt fail
    if refused is not None:
        raise ProblemError(refused.status, refused.code, refused.detail)
    done = attempt(engine, ctx.user_id, event_id, _context(request), now)
    if done.refusal is not None:
        raise ProblemError(
            int(done.refusal["status"]), ErrorCode(done.refusal["code"]), done.refusal["detail"]
        )
    out = _out(done.response)
    response.status_code = _status_code(out)
    return out


@router.post(
    "/feedback/{feedback_id}/retry",
    response_model=FeedbackOut,
    dependencies=[IdempotentDep],
    responses={202: {"model": FeedbackOut, "description": "Queued again; still retrying"}},
)
def retry_feedback(
    feedback_id: UUID,
    request: Request,
    response: Response,
    ctx: ConsentedDep,
    engine: EngineDep,
    clock: ClockDep,
) -> FeedbackOut:
    """Retry a dead-lettered feedback event (REQ-4.17-07): pending again with a new round of
    attempts, the first made now. 409 for an event that isn't dead."""
    now = clock.now()
    with tenant_transaction(engine, ctx.user_id) as session:
        try:
            event = retry_event(session, feedback_id, now)
        except NotRetryableError as exc:
            raise ProblemError(
                409, ErrorCode.CONFLICT, "only feedback that could not be saved can be retried"
            ) from exc
        if event is None:
            raise ProblemError(
                404,
                ErrorCode.NOT_FOUND,
                "This feedback doesn't exist or was deleted. Reload the page.",
            )
    done = attempt(engine, ctx.user_id, feedback_id, _context(request), now)
    if done.refusal is not None:
        raise ProblemError(
            int(done.refusal["status"]), ErrorCode(done.refusal["code"]), done.refusal["detail"]
        )
    out = _out(done.response)
    response.status_code = _status_code(out)
    return out


@router.post(
    "/feedback/{feedback_id}/undo", response_model=FeedbackOut, dependencies=[IdempotentDep]
)
def undo_feedback(
    feedback_id: UUID, ctx: ConsentedDep, engine: EngineDep, clock: ClockDep
) -> FeedbackOut:
    """Undo one of the caller's relevance or convincing ratings within ten minutes of giving
    it (MVP2 10): the target's previous rating (or none) counts again."""
    now = clock.now()
    key = f"undo:{feedback_id}"  # one undo per rating: a repeat finds the first
    with tenant_transaction(engine, ctx.user_id) as session:
        event = session.get(FeedbackEvent, feedback_id)  # RLS: never another user's
        if event is None:
            raise ProblemError(
                404,
                ErrorCode.NOT_FOUND,
                "This feedback doesn't exist or was deleted. Reload the page.",
            )
        lock_feedback(session, ctx.user_id)
        earlier = session.scalar(
            select(FeedbackEvent).where(
                FeedbackEvent.user_id == ctx.user_id, FeedbackEvent.client_event_id == key
            )
        )
        if earlier is not None:
            return FeedbackOut.model_validate({**earlier.response, "replayed": True})
        if event.handler_status != FeedbackHandlerStatus.APPLIED:
            raise ProblemError(
                409, ErrorCode.CONFLICT, "this rating was not saved, so there is nothing to undo"
            )
        if event.feedback_type not in UNDOABLE:
            raise ProblemError(
                422,
                ErrorCode.VALIDATION_FAILED,
                "only a relevance or convincing rating can be undone",
            )
        if now > event.created_at + UNDO_WINDOW:
            raise ProblemError(
                409,
                ErrorCode.CONFLICT,
                "this rating can no longer be undone: undo is available for 10 minutes",
            )
        try:
            result = undo_rating(session, ctx.user_id, event, now)
        except RatingSupersededError as exc:
            raise ProblemError(
                409,
                ErrorCode.CONFLICT,
                "a later rating replaced this one; undo that rating instead",
            ) from exc
        undo_id = uuid7(now)
        out = FeedbackOut(
            id=undo_id,
            target_type=event.target_type,
            target_id=event.target_id,
            feedback_type="undo",
            handler_status="applied",
            result=result,
        )
        session.add(
            FeedbackEvent(
                id=undo_id,
                user_id=ctx.user_id,
                client_event_id=key,
                target_type=event.target_type,
                target_id=event.target_id,
                citation_ref=event.citation_ref,
                feedback_type="undo",
                payload={},
                handler_status="applied",
                response=out.model_dump(mode="json"),
                created_at=now,
                handled_at=now,
                undoes=event.id,
            )
        )
    return out


class TrustWeekOut(BaseModel):
    week: date  # the Monday of the ISO week the ratings were given in (UTC)
    trust: float
    ratings: int
    convincing: int
    partial: int
    not_convincing: int


class TrustTypeOut(BaseModel):
    explanation_type: Literal["answer", "suggestion"]
    trust: float  # (convincing + 0.5 * partial + 1) / (ratings + 2): 0.5 with no ratings
    ratings: int
    convincing: int
    partial: int
    not_convincing: int
    weeks: list[TrustWeekOut]  # oldest first; weeks with no ratings are left out


class TrustOut(BaseModel):
    explanation_types: list[TrustTypeOut]


@router.get("/feedback/trust", response_model=TrustOut)
def read_trust(ctx: ConsentedDep, engine: EngineDep) -> TrustOut:
    """How convincing the caller found Autonoetic's explanations (MVP2 10, REQ-4.17-09): their
    own trust aggregates, per explanation type, with the weekly trend. Read-only."""
    with tenant_transaction(engine, ctx.user_id) as session:
        summary = trust_summary(session, ctx.user_id)
    return TrustOut(
        explanation_types=[
            TrustTypeOut.model_validate({"explanation_type": kind, **values})
            for kind, values in summary.items()
        ]
    )


# After ``/feedback/trust``: the literal path must match before the ID.
@router.get("/feedback/{feedback_id}", response_model=FeedbackOut)
def read_feedback(feedback_id: UUID, ctx: ConsentedDep, engine: EngineDep) -> FeedbackOut:
    """One of the caller's feedback events as it stands: the web app polls a ``pending`` one
    until it is applied, or dead (REQ-4.17-07: saving, then an error with retry)."""
    with tenant_transaction(engine, ctx.user_id) as session:
        event = session.get(FeedbackEvent, feedback_id)  # RLS: never another user's
        if event is None:
            raise ProblemError(
                404,
                ErrorCode.NOT_FOUND,
                "This feedback doesn't exist or was deleted. Reload the page.",
            )
        return _out(
            event.response or {},
            id=event.id,
            target_type=event.target_type,
            target_id=event.target_id,
            feedback_type=event.feedback_type,
            handler_status=event.handler_status,
            reason=event.reject_reason,
            result=(event.response or {}).get("result", {}),
        )
