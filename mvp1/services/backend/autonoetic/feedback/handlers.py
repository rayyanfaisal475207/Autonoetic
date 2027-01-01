"""Typed feedback handlers, applied outside the feedback event's transaction (SRS 4.17; SDS
5.1.15, C27; REQ-4.17-02, -03, -04, -07).

**The path.** ``POST /feedback`` validates the owner, the target and the type, then stores the
event: invalid feedback as ``rejected`` with a :class:`FeedbackRejectReason` (REQ-4.17-04),
valid feedback as ``pending`` together with a ``feedback.accepted`` outbox event, in one
transaction. The typed handler then runs in a transaction of its own (:func:`attempt`): the
request makes the first attempt at once, and the worker, delivered the outbox event, makes the
others. Each attempt locks the event, applies its handler and marks it ``applied`` in the same
transaction, so an event is applied at most once whoever gets there first.

**Failure.** A handler that refuses the event (the fact changed or was deleted, the suggestion
was withdrawn, the target is gone) marks it ``rejected`` with the reason; that is never retried.
Any other failure leaves it ``pending``, counts the attempt and keeps the exception's class name
(never its text); the worker retries with backoff. After :data:`FEEDBACK_HANDLER_ATTEMPTS`
attempts (the first and 5 retries) the event is ``dead``: dead-lettered, counted in
``autonoetic_feedback_dead_letters_total`` (alert ``FeedbackDeadLetters``) and shown to the
user as not saved, with a retry (``POST /feedback/{id}/retry``), which makes it ``pending``
again for a new round. Nothing is ever half-applied.

**Each type updates only its subsystem** (REQ-4.17-03):

| Type | Target | Handler |
|---|---|---|
| ``correct``, ``confirm``, ``save`` (confirm's synonym), ``delete`` | fact | the memory service |
| ``relevant``, ``not_relevant`` | citation | the item's relevance weight (MVP2 10) |
| ``relevant``, ``not_relevant`` | message | stored only |
| ``convincing``, ``partial``, ``not_convincing`` | message, suggestion | trust only |
| ``accept``, ``reject``, ``dismiss`` | suggestion | its status; acceptance statistics |
| ``snooze``, ``not_now`` | suggestion | its status; timing statistics |
| ``ignore`` | suggestion | its engagement; the behaviour input ``app.suggestion_ignored`` |
| ``acted``, ``completed``, ``not_completed`` | suggestion | its engagement; the behaviour input |
|   |   | ``app.suggestion_<type>`` (until MVP 4's actions) |

Any outcome of a suggestion about a goal also counts in that goal's plan-suggestion counts.

**The latest by creation time wins** (REQ-4.17-05): an event applied after a later event of the
same target and type family was applied changes nothing (``superseded_by`` in its result), so a
retried old event never overrides a newer one, and the nightly rebuild, which replays applied
events in the order they were stored, agrees with what was applied.
"""

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from autonoetic_contracts.behaviour import ActivityEvent, ActivitySource, ActivityType
from autonoetic_contracts.enums import PrivacyLevel
from autonoetic_contracts.errors import ErrorCode
from autonoetic_contracts.events import EventEnvelope, EventType, FeedbackAcceptedPayload
from autonoetic_contracts.feedback import (
    FEEDBACK_HANDLER_ATTEMPTS,
    FeedbackHandlerStatus,
    FeedbackRejectReason,
    FeedbackTargetType,
    FeedbackType,
)
from autonoetic_contracts.ids import uuid7
from sqlalchemy import Engine, select, text
from sqlalchemy.orm import Session

from autonoetic.behaviour.config import default_config as behaviour_config
from autonoetic.behaviour.ingest import SourceNotApprovedError
from autonoetic.behaviour.ingest import record as record_activity
from autonoetic.behaviour.normalize import event_id as activity_event_id
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import ChatMessage, Fact, FeedbackEvent, MessageCitation, Suggestion
from autonoetic.db.outbox import add_event
from autonoetic.feedback.model import ACCEPTANCE, OUTCOMES, RELEVANCE, TIMING, TRUST
from autonoetic.feedback.store import (
    lock_feedback,
    record_acceptance,
    record_plan,
    record_relevance,
    record_timing,
    record_trust,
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
from autonoetic.metrics import FEEDBACK_DEAD_LETTERS
from autonoetic.projection.embeddings import Embedder
from autonoetic.scheduling.config import default_config as scheduling_config
from autonoetic.suggestions.service import SuggestionClosedError, record_outcome
from autonoetic.timing import reentry

log = logging.getLogger(__name__)

FACT_TYPES = frozenset({"correct", "confirm", "save", "delete"})
CONFIRMS = frozenset({"confirm", "save"})  # "confirm or save" (REQ-4.17-02)
ENGAGEMENT: Mapping[str, str] = {  # feedback type -> suggestions.engagement
    "ignore": "ignored",
    "acted": "acted",
    "completed": "completed",
    "not_completed": "not_completed",
}
ACTIVITY: Mapping[str, ActivityType] = {  # the behaviour input each engagement type writes
    "ignore": ActivityType.APP_SUGGESTION_IGNORED,
    "acted": ActivityType.APP_SUGGESTION_ACTED,
    "completed": ActivityType.APP_SUGGESTION_COMPLETED,
    "not_completed": ActivityType.APP_SUGGESTION_NOT_COMPLETED,
}
SNOOZES = frozenset({"snooze", "not_now"})  # back through the timing stage when they end
ALLOWED: Mapping[str, frozenset[str]] = {
    "fact": FACT_TYPES,
    "message": frozenset(RELEVANCE) | frozenset(TRUST),
    "citation": frozenset(RELEVANCE),
    "suggestion": frozenset(OUTCOMES) | frozenset(TRUST) | frozenset(ENGAGEMENT),
}
"""The types each target type takes (REQ-4.17-02)."""

MAX_ERROR = 100  # ``feedback_events.last_error``: an exception class name, never its text


def family(feedback_type: str) -> frozenset[str]:
    """The types whose events on one target supersede each other (the latest wins)."""
    for group in (FACT_TYPES, frozenset(RELEVANCE), frozenset(TRUST), frozenset(OUTCOMES)):
        if feedback_type in group:
            return group
    if feedback_type in ENGAGEMENT:
        return frozenset(ENGAGEMENT)
    return frozenset({feedback_type})


# --- refusals -----------------------------------------------------------------------------------

_NOT_FOUND = {
    "fact": "This fact doesn't exist or was deleted. Reload the page.",
    "suggestion": "This suggestion doesn't exist or was deleted. Reload the page.",
    "message": "This answer doesn't exist or was deleted. Reload the page.",
    "citation": "This answer doesn't cite that evidence. Reload the page.",
}
REFUSALS: Mapping[FeedbackRejectReason, tuple[int, ErrorCode, str]] = {
    FeedbackRejectReason.TYPE_NOT_ALLOWED: (422, ErrorCode.VALIDATION_FAILED, ""),
    FeedbackRejectReason.CITATION_REF_MISMATCH: (
        422,
        ErrorCode.VALIDATION_FAILED,
        "citation feedback needs citation_ref",
    ),
    FeedbackRejectReason.VALUE_REQUIRED: (
        422,
        ErrorCode.VALIDATION_FAILED,
        "a correction needs a value",
    ),
    FeedbackRejectReason.TARGET_NOT_FOUND: (404, ErrorCode.NOT_FOUND, ""),
    FeedbackRejectReason.TARGET_CLOSED: (
        409,
        ErrorCode.CONFLICT,
        "this suggestion is no longer available",
    ),
    FeedbackRejectReason.TARGET_CHANGED: (
        412,
        ErrorCode.PRECONDITION_FAILED,
        "the fact changed; reload it",
    ),
    FeedbackRejectReason.TARGET_DELETED: (409, ErrorCode.CONFLICT, "this fact was deleted"),
    FeedbackRejectReason.NOTHING_TO_CONFIRM: (
        409,
        ErrorCode.CONFLICT,
        "this fact has no current version",
    ),
}


class FeedbackRefusedError(Exception):
    """The event is invalid or no longer applies: stored as rejected, never retried."""

    def __init__(self, reason: FeedbackRejectReason, detail: str | None = None) -> None:
        status, code, default = REFUSALS[reason]
        self.reason = reason
        self.status = status
        self.code = code
        self.detail = detail or default
        super().__init__(reason.value)

    def problem(self) -> dict[str, Any]:
        return {"status": self.status, "code": self.code.value, "detail": self.detail}


def not_found(target_type: str) -> FeedbackRefusedError:
    return FeedbackRefusedError(FeedbackRejectReason.TARGET_NOT_FOUND, _NOT_FOUND[target_type])


def check_request(
    target_type: str, feedback_type: str, citation_ref: UUID | None, value: str | None
) -> None:
    """The checks that need nothing but the request, after the target was found."""
    if feedback_type not in ALLOWED[target_type]:
        raise FeedbackRefusedError(
            FeedbackRejectReason.TYPE_NOT_ALLOWED,
            f"{feedback_type} does not apply to a {target_type}",
        )
    if (target_type == "citation") != (citation_ref is not None):
        raise FeedbackRefusedError(FeedbackRejectReason.CITATION_REF_MISMATCH)
    if feedback_type == "correct" and value is None:
        raise FeedbackRefusedError(FeedbackRejectReason.VALUE_REQUIRED)


def find_target(
    session: Session,
    target_type: str,
    target_id: UUID,
    citation_ref: UUID | None,
    *,
    lock: bool = False,
) -> Fact | Suggestion | ChatMessage:
    """The caller's target (RLS hides everyone else's), or a refusal: missing."""
    if target_type == "fact":
        query = select(Fact).where(Fact.id == target_id)
        fact = session.scalar(query.with_for_update() if lock else query)
        if fact is None:
            raise not_found(target_type)
        return fact
    if target_type == "suggestion":
        query_s = select(Suggestion).where(Suggestion.id == target_id)
        suggestion = session.scalar(query_s.with_for_update() if lock else query_s)
        if suggestion is None:
            raise not_found(target_type)
        return suggestion
    message = session.get(ChatMessage, target_id)
    if message is None or message.role != "assistant":
        raise not_found("message")
    if target_type == "citation" and citation_ref is not None:
        cited = session.scalar(
            select(MessageCitation.message_id).where(
                MessageCitation.message_id == target_id,
                MessageCitation.evidence_ref == citation_ref,
            )
        )
        if cited is None:
            raise not_found(target_type)
    return message


def foreign_target(session: Session, target_type: str, target_id: UUID) -> bool:
    """Whether the target exists and is another user's (a boolean only; migration 0058)."""
    return bool(
        session.execute(
            text("SELECT feedback_target_foreign(:k, :i)"), {"k": target_type, "i": target_id}
        ).scalar_one()
    )


# --- the handlers -------------------------------------------------------------------------------


@dataclass(frozen=True)
class HandlerContext:
    """What the handlers need from the process they run in (the API's or the worker's)."""

    # Called only by a citation's relevance (the reranking weights need the query embedding), so
    # every other type never builds the answers service or opens the vector store.
    embedder: Callable[[], Embedder]
    timing_engine: str = "v0"  # AUTONOETIC_TIMING_ENGINE: "v1" puts snoozes back through timing


def _superseded_by(session: Session, event: FeedbackEvent) -> UUID | None:
    """A later applied event of the same target and type family, if any (it wins)."""
    found = session.scalar(
        text(
            "SELECT l.id FROM feedback_events l, feedback_events e"
            " WHERE e.id = :id AND l.user_id = e.user_id AND l.target_type = e.target_type"
            " AND l.target_id = e.target_id"
            " AND l.citation_ref IS NOT DISTINCT FROM e.citation_ref"
            " AND l.feedback_type = ANY(:family) AND l.handler_status = 'applied'"
            " AND l.seq > e.seq"
            " AND NOT EXISTS (SELECT 1 FROM feedback_events u WHERE u.user_id = l.user_id"
            " AND u.undoes = l.id) ORDER BY l.seq DESC LIMIT 1"
        ),
        {"id": event.id, "family": sorted(family(event.feedback_type))},
    )
    return found if isinstance(found, UUID) else None


def apply(
    session: Session, event: FeedbackEvent, ctx: HandlerContext, now: datetime
) -> dict[str, Any]:
    """Apply one stored event's typed handler (in the caller's transaction, which also marks
    it applied). Raises :class:`FeedbackRefusedError` when it no longer applies."""
    lock_feedback(session, event.user_id)
    target = find_target(session, event.target_type, event.target_id, event.citation_ref, lock=True)
    later = _superseded_by(session, event)
    if later is not None:
        return {"superseded_by": str(later)}
    kind = event.feedback_type
    payload: Mapping[str, Any] = event.payload or {}
    if event.target_type == "citation" and event.citation_ref is not None:
        # Relevance of a cited item: the reranking weights (MVP2 10); never fact truth or trust.
        return record_relevance(
            session,
            event.user_id,
            ctx.embedder(),
            answer_id=event.target_id,
            ref=event.citation_ref,
            label=kind,
            now=now,
        )
    if kind in TRUST:
        # A convincing rating is a trust measurement only (MVP2 10): never weights or truth.
        return record_trust(
            session,
            event.user_id,
            target_type=event.target_type,
            target_id=event.target_id,
            label=kind,
            now=now,
        )
    if isinstance(target, Suggestion):
        if kind in ENGAGEMENT:
            return _engagement(session, target, kind, event.id, now)
        return _outcome(session, target, kind, payload, ctx, now)
    if isinstance(target, Fact):
        return _fact(session, target, kind, payload, now)
    return {}  # a whole answer's relevance: stored only


def _outcome(
    session: Session,
    target: Suggestion,
    kind: str,
    payload: Mapping[str, Any],
    ctx: HandlerContext,
    now: datetime,
) -> dict[str, Any]:
    try:
        result = record_outcome(
            session,
            target,
            kind,
            now,
            snooze_hours=payload.get("snooze_hours"),
            reason=payload.get("reason"),
        )
    except SuggestionClosedError as exc:
        raise FeedbackRefusedError(FeedbackRejectReason.TARGET_CLOSED) from exc
    if kind in SNOOZES and target.snoozed_until is not None and ctx.timing_engine == "v1":
        # REQ-4.16-05: back to the timing stage when the snooze ends.
        reentry.schedule(
            session, scheduling_config(), user_id=target.user_id, at=target.snoozed_until, now=now
        )
    # Each kind of outcome updates only its own aggregate (REQ-4.17-03, M3-15).
    if kind in ACCEPTANCE:  # accept or reject: the acceptance statistics
        record_acceptance(
            session,
            target.user_id,
            suggestion_id=target.id,
            rule=target.rule,
            outcome=kind,
            now=now,
        )
    elif kind in TIMING:  # timing: the Timing Engine's statistics
        record_timing(
            session,
            target.user_id,
            suggestion_id=target.id,
            rule=target.rule,
            label=kind,
            timezone=str(payload.get("timezone") or user_timezone(session, target.user_id)),
            now=now,
        )
    # A suggestion about a goal: that goal's plan-suggestion counts (drift, REQ-4.13-14).
    record_plan(session, target.user_id, suggestion_id=target.id, label=kind, now=now)
    return result


def _engagement(
    session: Session, target: Suggestion, kind: str, feedback_id: UUID, now: datetime
) -> dict[str, Any]:
    """``ignore`` and the action outcomes: the suggestion's engagement and one behaviour input,
    nothing else (not its status, the acceptance or timing statistics, a need label, a fact or
    a weight). Until MVP 4's actions a reported outcome is the user's word for it."""
    if target.status == "withdrawn":
        raise FeedbackRefusedError(FeedbackRejectReason.TARGET_CLOSED)
    target.engagement = ENGAGEMENT[kind]
    target.engagement_at = now
    target.updated_at = now
    target.row_version += 1
    activity = _behaviour_input(session, target, kind, feedback_id, now)
    return {"engagement": target.engagement, "activity_recorded": activity}


def _behaviour_input(
    session: Session, target: Suggestion, kind: str, feedback_id: UUID, now: datetime
) -> bool:
    config = behaviour_config()
    if ActivitySource.APP not in config.approved_sources:
        return False
    dedup_key = f"{ACTIVITY[kind].value}:{feedback_id}"
    event = ActivityEvent(
        activity_event_id=activity_event_id(target.user_id, dedup_key),
        source_type=ActivitySource.APP,
        event_type=ACTIVITY[kind],
        occurred_at=now,
        observed_at=now,
        user_tz=user_timezone(session, target.user_id),
        attributes={"rule": target.rule[:64]},
        privacy_level=PrivacyLevel.METADATA_ONLY,
        evidence_id=target.id,
        dedup_key=dedup_key,
        config_version=config.version,
    )
    try:
        return record_activity(session, event, user_id=target.user_id, now=now, config=config)
    except SourceNotApprovedError:
        return False  # no product-use consent: the engagement is kept, the input isn't


def _when(value: object) -> datetime | None:
    """A stored payload time (ISO 8601 with an offset), or None."""
    return datetime.fromisoformat(value) if isinstance(value, str) else None


def _fact(
    session: Session, fact: Fact, kind: str, payload: Mapping[str, Any], now: datetime
) -> dict[str, Any]:
    if kind == "delete":
        return {"versions_deleted": forget(session, user_id=fact.user_id, fact=fact, now=now)}
    expected = payload.get("expected_row_version")
    try:
        if kind in CONFIRMS:
            applied = confirm(
                session, user_id=fact.user_id, fact=fact, now=now, expected_row_version=expected
            )
        else:
            applied = correct(
                session,
                user_id=fact.user_id,
                fact=fact,
                value=str(payload.get("value")),
                note=payload.get("note"),
                now=now,
                expected_row_version=expected,
                valid_from=_when(payload.get("valid_from")),
                valid_until=_when(payload.get("valid_until")),
            )
    except NothingToConfirmError as exc:
        raise FeedbackRefusedError(FeedbackRejectReason.NOTHING_TO_CONFIRM) from exc
    except StaleFactError as exc:
        raise FeedbackRefusedError(FeedbackRejectReason.TARGET_CHANGED) from exc
    except FactDeletedError as exc:
        raise FeedbackRefusedError(FeedbackRejectReason.TARGET_DELETED) from exc
    return {"fact_version_id": str(applied.version.id), "row_version": fact.row_version}


# --- attempts -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class Attempt:
    """What an attempt left: the event's status and its stored response, and the refusal when
    it was rejected."""

    status: FeedbackHandlerStatus
    response: dict[str, Any]
    refusal: dict[str, Any] | None = None


def next_status(
    current: FeedbackHandlerStatus, outcome: str, attempts: int
) -> FeedbackHandlerStatus:
    """The status after an attempt's ``outcome`` (``applied``, ``refused`` or ``failed``) with
    ``attempts`` made in this round, or after the user's ``retry``. Pure: the moves of
    ``FEEDBACK_STATUS_MOVES``, which the database enforces too."""
    if current is FeedbackHandlerStatus.DEAD and outcome == "retry":
        return FeedbackHandlerStatus.PENDING
    if current is not FeedbackHandlerStatus.PENDING:
        raise ValueError(f"no attempt is made on a {current.value} event")
    if outcome == "applied":
        return FeedbackHandlerStatus.APPLIED
    if outcome == "refused":
        return FeedbackHandlerStatus.REJECTED
    if outcome == "failed":
        if attempts >= FEEDBACK_HANDLER_ATTEMPTS:
            return FeedbackHandlerStatus.DEAD
        return FeedbackHandlerStatus.PENDING
    raise ValueError(f"unknown attempt outcome: {outcome}")


def _lock(session: Session, feedback_id: UUID) -> FeedbackEvent | None:
    return session.scalar(
        select(FeedbackEvent).where(FeedbackEvent.id == feedback_id).with_for_update()
    )


def _respond(event: FeedbackEvent, **changes: Any) -> dict[str, Any]:
    return {**(event.response or {}), "handler_status": event.handler_status, **changes}


class MissingFeedbackError(Exception):
    """No such feedback event (deleted with its conversation, or never stored)."""


def attempt(
    engine: Engine,
    user_id: UUID,
    feedback_id: UUID,
    ctx: HandlerContext,
    now: datetime,
    *,
    handler: Any = None,
) -> Attempt:
    """One attempt at a pending event, in transactions of its own. A refusal rejects it; any
    other failure counts the attempt and, at the last, dead-letters it. Never raises for the
    handler's failure: the result says what happened. ``handler`` replaces :func:`apply`
    (tests make it fail)."""
    run = handler or apply
    try:
        with tenant_transaction(engine, user_id) as session:
            event = _lock(session, feedback_id)
            if event is None:
                raise MissingFeedbackError(str(feedback_id))
            if event.handler_status != FeedbackHandlerStatus.PENDING:
                return Attempt(FeedbackHandlerStatus(event.handler_status), dict(event.response))
            result = run(session, event, ctx, now)
            event.attempts += 1
            event.handler_status = next_status(
                FeedbackHandlerStatus.PENDING, "applied", event.attempts
            ).value
            event.handled_at = now
            event.response = _respond(event, result=result)
            return Attempt(FeedbackHandlerStatus.APPLIED, dict(event.response))
    except FeedbackRefusedError as refusal:
        with tenant_transaction(engine, user_id) as session:
            event = _lock(session, feedback_id)
            if event is None or event.handler_status != FeedbackHandlerStatus.PENDING:
                raise
            event.attempts += 1
            event.handler_status = next_status(
                FeedbackHandlerStatus.PENDING, "refused", event.attempts
            ).value
            event.reject_reason = refusal.reason.value
            event.handled_at = now
            event.response = _respond(
                event, reason=refusal.reason.value, result={}, problem=refusal.problem()
            )
            return Attempt(FeedbackHandlerStatus.REJECTED, dict(event.response), refusal.problem())
    except MissingFeedbackError:
        raise
    except Exception as exc:  # noqa: BLE001 - every other failure is retried, then dead-lettered
        error = type(exc).__name__[:MAX_ERROR] or "Exception"
        log.warning("feedback handler failed (%s)", error)  # the class only, never the text
        with tenant_transaction(engine, user_id) as session:
            event = _lock(session, feedback_id)
            if event is None or event.handler_status != FeedbackHandlerStatus.PENDING:
                raise
            event.attempts += 1
            event.last_error = error
            status = next_status(FeedbackHandlerStatus.PENDING, "failed", event.attempts)
            event.handler_status = status.value
            if status is FeedbackHandlerStatus.DEAD:
                event.handled_at = now
                FEEDBACK_DEAD_LETTERS.labels(event.feedback_type).inc()
                log.error("feedback dead-lettered after %d attempts (%s)", event.attempts, error)
            event.response = _respond(event)
            return Attempt(status, dict(event.response))


def accepted_event(event: FeedbackEvent, now: datetime) -> EventEnvelope:
    """``feedback.accepted`` for the event's current round: the worker's delivery."""
    payload = FeedbackAcceptedPayload(
        feedback_id=event.id,
        target_type=FeedbackTargetType(event.target_type),
        target_id=event.target_id,
        feedback_type=FeedbackType(event.feedback_type),
        handler_status=FeedbackHandlerStatus.PENDING,
        round=event.round,
    )
    return EventEnvelope.create(
        event_id=uuid7(now),
        event_type=EventType.FEEDBACK_ACCEPTED,
        user_id=event.user_id,
        aggregate_type="feedback_event",
        aggregate_id=event.id,
        aggregate_version=event.round,
        occurred_at=now,
        payload=payload.to_payload(),
    )


def queue(session: Session, event: FeedbackEvent, now: datetime) -> None:
    """Queue the event's handler: the outbox event, in the caller's transaction."""
    add_event(session, accepted_event(event, now), created_at=now)


class NotRetryableError(Exception):
    """Only a dead-lettered event can be retried."""


def retry(session: Session, feedback_id: UUID, now: datetime) -> FeedbackEvent | None:
    """The user's retry of a dead event: pending again, for a new round of attempts, and
    queued. None when there is no such event (RLS: never another user's)."""
    event = _lock(session, feedback_id)
    if event is None:
        return None
    if event.handler_status != FeedbackHandlerStatus.DEAD:
        raise NotRetryableError(event.handler_status)
    event.handler_status = next_status(FeedbackHandlerStatus.DEAD, "retry", 0).value
    event.round += 1
    event.attempts = 0
    event.handled_at = None
    event.response = _respond(event)
    queue(session, event, now)
    return event
