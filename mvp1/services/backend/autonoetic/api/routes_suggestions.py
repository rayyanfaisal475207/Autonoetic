"""Suggestion v0 API (MVP1 10): the session's card, "Suggest now", "Fewer suggestions" and
history. Outcomes (accept, snooze, dismiss) and trust ("Was this convincing?") are typed
feedback: ``POST /api/v1/feedback`` with ``target_type: "suggestion"``."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy.orm import Session

from autonoetic.api.deps import ClockDep, ConsentedDep, DetectionDep, EngineDep, TimingDep
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import Suggestion
from autonoetic.suggestions.detector import Detection
from autonoetic.suggestions.service import Decision, current, evidence_of, fewer, history
from autonoetic.timing.config import TimingVersion

router = APIRouter(prefix="/api/v1/suggestions")

Reason = Literal[
    "shown",
    "off",
    "budget",
    "nothing_due",
    "low_score",
    "authorization",
    "freshness",
    "conflict",
    "unresolved",
    "duplicate",
    "timing",  # eligible, but the Timing Engine (v1) shows nothing now: later or bundled
]


class SuggestionCitationOut(BaseModel):
    label: str
    evidence_kind: Literal["chunk", "fact_version", "calendar_event"]
    evidence_ref: UUID


class SuggestionOut(BaseModel):
    id: UUID
    rule: Literal["meeting_prep_due", "deadline_at_risk", "commitment_due"]
    title: str
    body: str
    why_now: str
    action_label: str | None
    action_href: str | None
    status: Literal["shown", "accepted", "snoozed", "dismissed", "withdrawn", "expired"]
    status_reason: str | None
    score: float
    components: dict[str, float]
    requested: bool
    due_at: datetime
    delivered_at: datetime
    snoozed_until: datetime | None
    citations: list[SuggestionCitationOut]


class CurrentSuggestionOut(BaseModel):
    suggestion: SuggestionOut | None
    reason: Reason  # why there is no card, when there is none


class ModeOut(BaseModel):
    notification_mode: Literal["off", "minimal", "balanced", "high"]


def _out(session: Session, s: Suggestion) -> SuggestionOut:
    return SuggestionOut(
        id=s.id,
        rule=s.rule,
        title=s.title,
        body=s.body,
        why_now=s.why_now,
        action_label=s.action_label,
        action_href=s.action_href,
        status=s.status,
        status_reason=s.status_reason,
        score=s.score,
        components=s.components,
        requested=s.requested,
        due_at=s.due_at,
        delivered_at=s.delivered_at,
        snoozed_until=s.snoozed_until,
        citations=[
            SuggestionCitationOut(
                label=e.label,
                evidence_kind=e.evidence_kind,
                evidence_ref=e.evidence_ref,
            )
            for e in evidence_of(session, s.id)
        ],
    )


def _decide(
    ctx: ConsentedDep,
    engine: EngineDep,
    clock: ClockDep,
    detection: Detection,
    timing: TimingVersion,
    *,
    requested: bool,
) -> CurrentSuggestionOut:
    now = clock.now()
    with tenant_transaction(engine, ctx.user_id) as session:
        decision: Decision = current(
            session,
            user_id=ctx.user_id,
            auth_session_id=ctx.session_id,
            now=now,
            requested=requested,
            detection=detection,
            timing=timing,
        )
        card = _out(session, decision.suggestion) if decision.suggestion else None
    return CurrentSuggestionOut(suggestion=card, reason=decision.reason)


@router.get("/current", response_model=CurrentSuggestionOut)
def current_suggestion(
    ctx: ConsentedDep,
    engine: EngineDep,
    clock: ClockDep,
    detection: DetectionDep,
    timing: TimingDep,
) -> CurrentSuggestionOut:
    """At most one card per signed-in session, shown only when its timing allows (v0: inside
    its rule's lead window; v1: the Timing Engine, else ``reason`` is ``timing``) and only if
    every gate passes. A card already shown is revalidated on every read; if it no
    longer holds it is withdrawn and ``suggestion`` is null."""
    return _decide(ctx, engine, clock, detection, timing, requested=False)


@router.post("/suggest-now", response_model=CurrentSuggestionOut)
def suggest_now(
    ctx: ConsentedDep,
    engine: EngineDep,
    clock: ClockDep,
    detection: DetectionDep,
    timing: TimingDep,
) -> CurrentSuggestionOut:
    """Look further ahead now: bypasses timing, never a gate (the session budget included)."""
    return _decide(ctx, engine, clock, detection, timing, requested=True)


@router.post("/fewer", response_model=ModeOut)
def fewer_suggestions(ctx: ConsentedDep, engine: EngineDep) -> ModeOut:
    """Balanced or High becomes Minimal (only what is due within 24 h)."""
    with tenant_transaction(engine, ctx.user_id) as session:
        mode = fewer(session, ctx.user_id)
    return ModeOut(notification_mode=mode)


@router.get("", response_model=list[SuggestionOut])
def suggestion_history(
    ctx: ConsentedDep, engine: EngineDep, clock: ClockDep
) -> list[SuggestionOut]:
    """Every card shown, newest first (at most 50). Withdrawn cards keep no source text."""
    now = clock.now()
    with tenant_transaction(engine, ctx.user_id) as session:
        return [_out(session, s) for s in history(session, user_id=ctx.user_id, now=now)]
