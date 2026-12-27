"""Typed feedback (MVP1 8): every user reaction is a typed event in ``feedback_events``.

| Target | Types | Effect |
|---|---|---|
| fact | ``correct`` (with ``value``), ``confirm``, ``delete`` | applied at once (the memory |
|   |   | service) |
| message (an answer) | relevance: ``relevant``, ``not_relevant`` | stored only |
|   | trust: ``convincing``, ``partial``, ``not_convincing`` | applied at once: the |
|   |   | answer explanations' trust aggregate (MVP2 10); never a retrieval weight |
| citation (``target_id`` = answer, ``citation_ref`` = item) | ``relevant``, |
|   | ``not_relevant`` | applied at once: the item's relevance weight for the |
|   |   | question's signature (MVP2 10, ``autonoetic.feedback``) |
| suggestion | accept or reject: ``accept``, ``reject`` (``reason``; closed as not |
|   | useful), ``dismiss`` (``reason``; the topic is blocked) | applied at once (MVP1 10); |
|   |   | counted in the acceptance statistics per rule (MVP2 10) only |
|   | timing: ``snooze`` (``snooze_hours``, default 24), ``not_now`` (3 hours) | applied |
|   |   | at once; counted in the Timing Engine's statistics per rule, week and local |
|   |   | three-hour bin only (MVP3 M3-15); back through the timing stage at the end |
|   | trust: ``convincing``, ``partial``, ``not_convincing`` | applied at once: the |
|   |   | suggestions' trust aggregate (MVP2 10) |

**Each type updates only its subsystem** (REQ-4.17-03, MVP3 M3-15). Any outcome of a suggestion
about a goal (or one of its milestones) also counts in that goal's plan-suggestion counts, which
drift reads (REQ-4.13-14). No suggestion outcome changes a fact, a need label or a retrieval
weight.

**Idempotent:** a request with an ``Idempotency-Key`` is replayed by the shared idempotency
layer (``autonoetic.api.idempotency``, MC1): the same request returns the stored response with
``Idempotent-Replayed: true``, a different request with the key is refused. The event is also
unique per ``client_event_id`` (the key when the body gives none): a repeat of a body-keyed
event returns the first response with ``replayed: true`` and changes nothing.
**Ownership:** a target that isn't the caller's (or doesn't exist) is a 404, never a 403.

**Undo** (MVP2 10): ``POST /feedback/{feedback_id}/undo`` undoes a relevance or convincing
rating within ten minutes of giving it (``undo_until`` in its response). The undo is a feedback
event of its own (``feedback_type = "undo"``, REQ-4.17-05: events are never changed): the
target's rating is what it was before (the rating it superseded, or none, ``result.restored``)
and the weights or trust are recomputed from it. Idempotent: undoing an undone rating again
returns the first undo's response with ``replayed: true``. 409 ``conflict`` when the ten
minutes have passed or a later rating of the same target replaced it; 422 for anything that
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
from autonoetic_contracts.ids import uuid7
from fastapi import APIRouter, Header, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from autonoetic.api.deps import ClockDep, ConsentedDep, EngineDep
from autonoetic.api.errors import ProblemError
from autonoetic.api.idempotency import IdempotentDep
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import ChatMessage, Fact, FeedbackEvent, MessageCitation, Suggestion
from autonoetic.feedback.model import ACCEPTANCE, OUTCOMES, TIMING, TRUST, UNDO_WINDOW
from autonoetic.feedback.store import (
    UNDOABLE,
    RatingSupersededError,
    lock_feedback,
    record_acceptance,
    record_plan,
    record_relevance,
    record_timing,
    record_trust,
    trust_summary,
    undo_rating,
    user_timezone,
)
from autonoetic.memory.user_actions import (
    FactDeletedError,
    NothingToConfirmError,
    StaleFactError,
    confirm,
    correct,
    forget,
)
from autonoetic.scheduling.config import default_config as scheduling_config
from autonoetic.suggestions.service import SuggestionClosedError, record_outcome
from autonoetic.timing import reentry

router = APIRouter(prefix="/api/v1")

FeedbackType = Literal[
    "correct",
    "confirm",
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
]
TargetType = Literal["fact", "message", "citation", "suggestion"]
SNOOZES = {"snooze", "not_now"}  # back through the timing stage when they end
ALLOWED: dict[str, set[str]] = {
    "fact": {"correct", "confirm", "delete"},
    "message": {"relevant", "not_relevant", "convincing", "partial", "not_convincing"},
    "citation": {"relevant", "not_relevant"},
    "suggestion": set(OUTCOMES) | {"convincing", "partial", "not_convincing"},
}


class FeedbackIn(BaseModel):
    target_type: TargetType
    target_id: UUID
    feedback_type: FeedbackType
    citation_ref: UUID | None = None
    value: Annotated[str, Field(min_length=1, max_length=500)] | None = None  # for correct
    note: Annotated[str, Field(max_length=300)] | None = None
    expected_row_version: int | None = None  # for correct, confirm: refuse if the fact changed
    # For dismiss ("Don't suggest this") and reject: why. ``too_many`` also switches a
    # dismissal to Minimal mode.
    reason: Literal["not_relevant", "wrong_time", "wrong_facts", "too_many"] | None = None
    snooze_hours: Annotated[int, Field(ge=1, le=168)] | None = None  # for snooze
    client_event_id: Annotated[str, Field(min_length=1, max_length=200)] | None = None


class FeedbackOut(BaseModel):
    id: UUID
    target_type: str
    target_id: UUID
    feedback_type: str
    handler_status: Literal["applied", "pending"]
    result: dict[str, Any]
    replayed: bool = False
    # A relevance or convincing rating can be undone until then (MVP2 10).
    undo_until: datetime | None = None


def _owned(session: Session, body: FeedbackIn) -> Fact | Suggestion | None:
    """The target if it is the caller's (RLS hides everyone else's), else a 404."""
    if body.target_type == "fact":
        fact = session.scalar(select(Fact).where(Fact.id == body.target_id).with_for_update())
        if fact is None:
            raise ProblemError(404, ErrorCode.NOT_FOUND, "no such fact")
        return fact
    if body.target_type == "suggestion":
        suggestion = session.scalar(
            select(Suggestion).where(Suggestion.id == body.target_id).with_for_update()
        )
        if suggestion is None:
            raise ProblemError(404, ErrorCode.NOT_FOUND, "no such suggestion")
        return suggestion
    message = session.get(ChatMessage, body.target_id)
    if message is None or message.role != "assistant":
        raise ProblemError(404, ErrorCode.NOT_FOUND, "no such answer")
    if body.target_type == "citation":
        cited = session.scalar(
            select(MessageCitation.message_id).where(
                MessageCitation.message_id == body.target_id,
                MessageCitation.evidence_ref == body.citation_ref,
            )
        )
        if cited is None:
            raise ProblemError(404, ErrorCode.NOT_FOUND, "no such citation on this answer")
    return None


def _apply(
    session: Session,
    body: FeedbackIn,
    target: Fact | Suggestion | None,
    user_id: UUID,
    now: datetime,
    request: Request,
) -> tuple[str, dict[str, Any]]:
    if body.target_type == "citation" and body.citation_ref is not None:
        # Relevance of a cited item: the reranking weights (MVP2 10); never fact truth or trust.
        result = record_relevance(
            session,
            user_id,
            request.app.state.answers().embedder,
            answer_id=body.target_id,
            ref=body.citation_ref,
            label=body.feedback_type,
            now=now,
        )
        return "applied", result
    if body.feedback_type in TRUST:
        # A convincing rating is a trust measurement only (MVP2 10): never weights or truth.
        result = record_trust(
            session,
            user_id,
            target_type=body.target_type,
            target_id=body.target_id,
            label=body.feedback_type,
            now=now,
        )
        return "applied", result
    if isinstance(target, Suggestion) and body.feedback_type in OUTCOMES:
        try:
            result = record_outcome(
                session,
                target,
                body.feedback_type,
                now,
                snooze_hours=body.snooze_hours,
                reason=body.reason,
            )
        except SuggestionClosedError as exc:
            raise ProblemError(
                409, ErrorCode.CONFLICT, "this suggestion is no longer available"
            ) from exc
        if (
            body.feedback_type in SNOOZES
            and target.snoozed_until is not None
            and request.app.state.settings.timing_engine == "v1"
        ):  # REQ-4.16-05: back to the timing stage when the snooze ends
            reentry.schedule(
                session, scheduling_config(), user_id=user_id, at=target.snoozed_until, now=now
            )
        # Each kind of outcome updates only its own aggregate (REQ-4.17-03, M3-15).
        if body.feedback_type in ACCEPTANCE:  # accept or reject: the acceptance statistics
            record_acceptance(
                session,
                user_id,
                suggestion_id=target.id,
                rule=target.rule,
                outcome=body.feedback_type,
                now=now,
            )
        elif body.feedback_type in TIMING:  # timing: the Timing Engine's statistics
            record_timing(
                session,
                user_id,
                suggestion_id=target.id,
                rule=target.rule,
                label=body.feedback_type,
                timezone=user_timezone(session, user_id),
                now=now,
            )
        # A suggestion about a goal: that goal's plan-suggestion counts (drift, REQ-4.13-14).
        record_plan(session, user_id, suggestion_id=target.id, label=body.feedback_type, now=now)
        return "applied", result
    if not isinstance(target, Fact):
        return "pending", {}  # a whole answer's relevance: stored only
    fact = target
    if body.feedback_type == "delete":
        return "applied", {"versions_deleted": forget(session, user_id=user_id, fact=fact, now=now)}
    if body.feedback_type == "correct" and body.value is None:
        raise ProblemError(422, ErrorCode.VALIDATION_FAILED, "a correction needs a value")
    try:
        if body.feedback_type == "confirm":
            applied = confirm(
                session,
                user_id=user_id,
                fact=fact,
                now=now,
                expected_row_version=body.expected_row_version,
            )
        else:
            applied = correct(
                session,
                user_id=user_id,
                fact=fact,
                value=str(body.value),
                note=body.note,
                now=now,
                expected_row_version=body.expected_row_version,
            )
    except NothingToConfirmError as exc:
        raise ProblemError(409, ErrorCode.CONFLICT, "this fact has no current version") from exc
    except StaleFactError as exc:
        raise ProblemError(
            412, ErrorCode.PRECONDITION_FAILED, "the fact changed; reload it"
        ) from exc
    except FactDeletedError as exc:
        raise ProblemError(409, ErrorCode.CONFLICT, "this fact was deleted") from exc
    return "applied", {"fact_version_id": str(applied.version.id), "row_version": fact.row_version}


@router.post("/feedback", response_model=FeedbackOut, dependencies=[IdempotentDep])
def give_feedback(
    body: FeedbackIn,
    request: Request,
    ctx: ConsentedDep,
    engine: EngineDep,
    clock: ClockDep,
    idempotency_key: Annotated[str | None, Header()] = None,
) -> FeedbackOut:
    key = body.client_event_id or idempotency_key
    if not key:
        raise ProblemError(428, ErrorCode.IDEMPOTENCY_KEY_REQUIRED, "send an Idempotency-Key")
    if body.feedback_type not in ALLOWED[body.target_type]:
        raise ProblemError(
            422,
            ErrorCode.VALIDATION_FAILED,
            f"{body.feedback_type} does not apply to a {body.target_type}",
        )
    if (body.target_type == "citation") != (body.citation_ref is not None):
        raise ProblemError(422, ErrorCode.VALIDATION_FAILED, "citation feedback needs citation_ref")
    now = clock.now()
    with tenant_transaction(engine, ctx.user_id) as session:
        earlier = session.scalar(
            select(FeedbackEvent).where(
                FeedbackEvent.user_id == ctx.user_id, FeedbackEvent.client_event_id == key
            )
        )
        if earlier is not None:
            return FeedbackOut.model_validate({**earlier.response, "replayed": True})
        target = _owned(session, body)
        status, result = _apply(session, body, target, ctx.user_id, now, request)
        event_id = uuid7(now)
        out = FeedbackOut(
            id=event_id,
            target_type=body.target_type,
            target_id=body.target_id,
            feedback_type=body.feedback_type,
            handler_status=status,
            result=result,
            undo_until=now + UNDO_WINDOW if body.feedback_type in UNDOABLE else None,
        )
        payload = body.model_dump(
            mode="json",
            exclude={
                "client_event_id",
                "target_type",
                "target_id",
                "feedback_type",
                "citation_ref",
            },
            exclude_none=True,
        )
        if body.target_type == "suggestion" and body.feedback_type in TIMING:
            # The zone it was binned in, so the nightly rebuild bins it the same way.
            payload["timezone"] = user_timezone(session, ctx.user_id)
        session.add(
            FeedbackEvent(
                id=event_id,
                user_id=ctx.user_id,
                client_event_id=key,
                target_type=body.target_type,
                target_id=body.target_id,
                citation_ref=body.citation_ref,
                feedback_type=body.feedback_type,
                payload=payload,
                handler_status=status,
                response=out.model_dump(mode="json"),
                created_at=now,
            )
        )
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
            raise ProblemError(404, ErrorCode.NOT_FOUND, "no such feedback")
        lock_feedback(session, ctx.user_id)
        earlier = session.scalar(
            select(FeedbackEvent).where(
                FeedbackEvent.user_id == ctx.user_id, FeedbackEvent.client_event_id == key
            )
        )
        if earlier is not None:
            return FeedbackOut.model_validate({**earlier.response, "replayed": True})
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
