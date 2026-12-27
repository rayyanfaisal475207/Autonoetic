"""Suggestion API (MVP1 10; generator v1, MVP3 M3-11): the session's card, "Suggest now",
"Fewer suggestions" and history. Every card carries its Why, built from its stored score
components and the top evidence per component (REQ-4.10-04), and, when generator v1 kept a
runner-up, its Why-not (REQ-4.10-05). Outcomes (accept, reject, snooze, not now, dismiss) and
trust ("Was this convincing?") are typed feedback: ``POST /api/v1/feedback`` with ``target_type:
"suggestion"``."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy.orm import Session

from autonoetic.api.deps import (
    ClockDep,
    ConsentedDep,
    DetectionDep,
    EngineDep,
    GeneratorDep,
    TimingDep,
)
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import Suggestion
from autonoetic.suggestions.detector import Detection
from autonoetic.suggestions.generator import GeneratorVersion
from autonoetic.suggestions.service import (
    Decision,
    current,
    evidence_of,
    fewer,
    history,
    why,
    why_not,
)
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
    "blocked",  # generator v1: NOT_BLOCKED, a dismissed topic or a snooze holds it
    "changed",  # generator v1: REVALIDATE_AT_DELIVERY, a scheduled item no longer holds
]
NeedTypeOut = Literal[
    "meeting_prep_due",
    "deadline_at_risk",
    "commitment_due",
    "deadline_changed",
    "contradiction_detected",
    "goal_stalled",
    "missing_milestone",
    "schedule_conflict",
    "catchup_due",
]
EvidenceKindOut = Literal["chunk", "fact_version", "calendar_event"]
Affordance = Literal["none", "open_brief", "accept_plan", "draft_calendar_event", "draft_task"]
Band = Literal["silent", "insight", "normal", "high", "critical"]


class SuggestionCitationOut(BaseModel):
    label: str
    evidence_kind: EvidenceKindOut
    evidence_ref: UUID


class SuggestionWhyEvidenceOut(BaseModel):
    label: str
    evidence_kind: EvidenceKindOut
    evidence_ref: UUID
    info_type: str | None  # observation, asserted_fact, inference, preference, prediction
    markers: list[str]  # uncertain, conflict, stale, superseded, cancelled


class SuggestionWhyComponentOut(BaseModel):
    name: Literal[
        "evidence", "context", "relevance", "usefulness", "actionability", "urgency", "impact"
    ]
    label: str
    weight: float
    value: float
    contribution: float  # weight × value: its share of the score
    evidence: list[SuggestionWhyEvidenceOut]  # the top evidence behind it (none once withdrawn)


class SuggestionWhyOut(BaseModel):
    """Why this card: its stored score and components, most contributing first."""

    score: float
    components: list[SuggestionWhyComponentOut]
    need_confidence: float | None  # generator v1
    timing_confidence: float | None
    duplicate_risk: float | None
    action_safety_confidence: float | None
    delivery_band: Band | None


class SuggestionLosingFactorOut(BaseModel):
    factor: str
    difference: float  # the weighted component gap by which it lost


class SuggestionWhyNotOut(BaseModel):
    """The runner-up and the recorded differences it lost by (never generated text)."""

    candidate_type: str
    action_affordance: Affordance
    score: float
    title: str | None
    losing_factors: list[SuggestionLosingFactorOut]


class SuggestionOut(BaseModel):
    id: UUID
    rule: NeedTypeOut
    title: str
    body: str
    why_now: str
    action_label: str | None
    action_href: str | None
    status: Literal["shown", "accepted", "rejected", "snoozed", "dismissed", "withdrawn", "expired"]
    status_reason: str | None
    score: float
    components: dict[str, float]
    requested: bool
    due_at: datetime
    delivered_at: datetime
    snoozed_until: datetime | None
    citations: list[SuggestionCitationOut]
    action_affordance: Affordance | None  # generator v1; drafts open a draft only (until MVP 4)
    delivery_band: Band | None  # generator v1
    as_question: bool  # an insight phrased as a question: the evidence is not sufficient
    why: SuggestionWhyOut
    why_not: SuggestionWhyNotOut | None


class CurrentSuggestionOut(BaseModel):
    suggestion: SuggestionOut | None
    reason: Reason  # why there is no card, when there is none


class ModeOut(BaseModel):
    notification_mode: Literal["off", "minimal", "balanced", "high"]


def _out(session: Session, s: Suggestion, now: datetime) -> SuggestionOut:
    reasons = why_not(session, s)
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
        action_affordance=s.action_affordance,
        delivery_band=s.delivery_band,
        as_question=s.as_question,
        why=SuggestionWhyOut.model_validate(why(session, s, now)),
        why_not=SuggestionWhyNotOut.model_validate(reasons) if reasons else None,
    )


def _decide(
    ctx: ConsentedDep,
    engine: EngineDep,
    clock: ClockDep,
    detection: Detection,
    timing: TimingVersion,
    generator: GeneratorVersion,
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
            generator=generator,
        )
        card = _out(session, decision.suggestion, now) if decision.suggestion else None
    return CurrentSuggestionOut(suggestion=card, reason=decision.reason)


@router.get("/current", response_model=CurrentSuggestionOut)
def current_suggestion(
    ctx: ConsentedDep,
    engine: EngineDep,
    clock: ClockDep,
    detection: DetectionDep,
    timing: TimingDep,
    generator: GeneratorDep,
) -> CurrentSuggestionOut:
    """At most one card per signed-in session, shown only when its timing allows (v0: inside
    its rule's lead window; v1: the Timing Engine, else ``reason`` is ``timing``) and only if
    every gate passes. A card already shown is revalidated on every read; if it no
    longer holds it is withdrawn and ``suggestion`` is null."""
    return _decide(ctx, engine, clock, detection, timing, generator, requested=False)


@router.post("/suggest-now", response_model=CurrentSuggestionOut)
def suggest_now(
    ctx: ConsentedDep,
    engine: EngineDep,
    clock: ClockDep,
    detection: DetectionDep,
    timing: TimingDep,
    generator: GeneratorDep,
) -> CurrentSuggestionOut:
    """Look further ahead now: bypasses timing, never a gate (the session budget included)."""
    return _decide(ctx, engine, clock, detection, timing, generator, requested=True)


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
        return [_out(session, s, now) for s in history(session, user_id=ctx.user_id, now=now)]
