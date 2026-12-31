"""Suggestion delivery: detect → gate → score → time → show at most one in-app card.

``Detection`` selects the Need Detector, and ``timing`` the timing stage: ``v0`` (the default
until the full pipeline is in, REQ-4.15-13) is MVP 1's fixed lead windows in the detector and
delivers the top eligible need now; ``v1`` is the Timing Engine (``timing/``, MVP3 M3-12),
which decides deliver_now, schedule_at, bundle_into, in_app_only or suppress for every
candidate and stores each decision with its timing confidence. The app shows the card of a
``deliver_now`` or ``in_app_only`` decision; a later or bundled one is not shown now, and the
pass's reason is ``timing``. "Suggest now" bypasses timing only, never a gate. A snoozed item
re-enters the timing stage when its snooze ends (:func:`reenter`, REQ-4.16-05).

With Need Detector v1 (``needs/``) the pass records every need v1 evaluated, and the needs MVP 1
has a card for go on to the gates; the others are recorded only, until the generator of M3-11.

Each stage of a pass is recorded on its own, linked by IDs and to the pass's run
(REQ-4.15-17): a ``need_predictions`` row per need detected, a ``suggestion_candidates`` row
with its score and the first gate it failed, and a ``timing_decisions`` row that delivers it
now or suppresses it with the reason. So need, suggestion and timing can be evaluated apart.

The card is pulled when the app asks for it (``current``), so delivery is in-app only and
needs no worker. A card that was shown is **revalidated every time it is read**: the need is
derived again and the gates that protect correctness run again (authorization, freshness,
conflict, unresolved). A card that no longer holds is withdrawn and its text redacted.
Deleting a source item withdraws every card that cites it (``withdraw_item``).
"""

import time
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any, Protocol
from uuid import UUID

from autonoetic_contracts.events import EventEnvelope, EventType
from autonoetic_contracts.ids import uuid7
from autonoetic_contracts.notifications import DeliveryGate, DeliveryLevel
from autonoetic_contracts.proactive import NeedStatus, TimingKind
from autonoetic_contracts.proactive import TimingDecision as TimingRecord
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.orm import Session

from autonoetic.db.models import (
    NeedPrediction,
    Notification,
    ScheduledNotification,
    Snooze,
    Suggestion,
    SuggestionCandidate,
    SuggestionEvidence,
    TimingDecision,
    User,
    UserProfile,
)
from autonoetic.db.outbox import add_event
from autonoetic.notifications import policy
from autonoetic.notifications import schedule as notification_schedule
from autonoetic.notifications.service import acted, forget_item, notify, withdraw_for
from autonoetic.runs.config import config_version, register
from autonoetic.runs.record import RunSpec, Steps, record_run
from autonoetic.suggestions.detector import HORIZON, LEAD, RULES, V0, Detection, Need, detect
from autonoetic.suggestions.gates import (
    GATES,
    MINIMAL_WITHIN,
    NO_SESSION,
    PER_DAY,
    PER_SESSION,
    REASON_OF_GATE,
    SAME_TOPIC,
    SILENT_BELOW,
    UNSCHEDULED_GATES,
    V1_GATES,
    V1_OF_V0,
    WEIGHTS,
    Delivery,
    Gate,
    Scheduled,
    eligible,
    first_failure,
    first_failure_v1,
    gate_facts,
    score,
)
from autonoetic.suggestions.generator import GeneratorConfig, GeneratorVersion, generate
from autonoetic.suggestions.generator import default_config as generator_config
from autonoetic.suggestions.package import Packed, need_of, pack
from autonoetic.suggestions.ranker import Bands, Ranked, band, candidate_set, duplicate_risk, rank
from autonoetic.timing import store as timing_store
from autonoetic.timing.config import TimingConfig, TimingVersion
from autonoetic.timing.config import default_config as timing_config
from autonoetic.timing.engine import (
    SHOWN_NOW,
    SNOOZE_ENDED,
    TimingItem,
    decide,
    suppressed,
)

if TYPE_CHECKING:
    from autonoetic.suggestions.needs.engine import Evaluated
    from autonoetic.timing.reentry import Reentry

LOWER_RANK = "LOWER_RANK"
BELOW_INSIGHT_BAND = "BELOW_INSIGHT_BAND"
REVALIDATE_GATE = "GATE_REVALIDATE_AT_DELIVERY"
SHOWN_LOOKBACK = timedelta(days=7)  # what duplicate risk compares with

WITHDRAWN_TEXT = {
    "evidence_deleted": "A source it cited was deleted.",
    "evidence_unavailable": "A source it cited can no longer be used.",
    "out_of_date": "Its evidence may be out of date.",
    "conflict": "Its sources now disagree.",
    "resolved": "What it was about is no longer open.",
    "changed": "What it was about has changed.",
}
REVALIDATE: tuple[Gate, ...] = ("authorization", "freshness", "conflict", "unresolved")
REVALIDATE_V1: tuple[DeliveryGate, ...] = tuple(V1_OF_V0[g] for g in REVALIDATE)
# At a snooze's end the item is gated again, without the signed-in session's one-card budget
# (there is no session); the timing stage then applies the interruption budget.
REENTRY_GATES: tuple[Gate, ...] = (*REVALIDATE, "duplicate")
# At a snooze's end, generator v1 gates the item with every gate but the session budget, and
# revalidates it against the card that was snoozed (REVALIDATE_AT_DELIVERY).
REENTRY_V1: tuple[DeliveryGate, ...] = tuple(g for g in V1_GATES if g is not DeliveryGate.BUDGET)
FAILURE_REASON = {
    "authorization": "evidence_unavailable",
    "freshness": "out_of_date",
    "conflict": "conflict",
    "unresolved": "resolved",
}
HISTORY_LIMIT = 50
LIMITS = {"per_session": PER_SESSION, "per_day": PER_DAY}


def suggestion_config(needs_version: str | None = None) -> tuple[str, dict[str, Any]]:
    """The configuration version of a suggestion run (QUAL-06); with Need Detector v1, also
    the version of its configuration."""
    return config_version(
        "suggestion",
        {
            **({"needs": needs_version} if needs_version else {}),
            "rules": sorted(RULES),
            "gates": list(GATES),
            "weights": WEIGHTS,
            "thresholds": {
                "silent_below": SILENT_BELOW,
                "same_topic_s": SAME_TOPIC.total_seconds(),
                "minimal_within_s": MINIMAL_WITHIN.total_seconds(),
            },
            "lead_s": {k: v.total_seconds() for k, v in sorted(LEAD.items())},
            "horizon_s": {k: v.total_seconds() for k, v in sorted(HORIZON.items())},
            "limits": LIMITS,
        },
    )


@dataclass(frozen=True)
class Gated:
    """One need through the gates: the first gate it failed, if any, and its score."""

    need: Need
    gate: Gate | None
    value: float

    @property
    def status(self) -> str:
        if self.gate is not None:
            return "suppressed"
        return "below_threshold" if self.value < SILENT_BELOW else "eligible"


class _Gateable(Protocol):
    """A need through the gates, as the timing stage reads it (v0's ``Gated``, v1's ``_Gen``)."""

    @property
    def need(self) -> Need: ...  # pragma: no cover - a protocol

    @property
    def gate(self) -> str | None: ...  # pragma: no cover

    @property
    def value(self) -> float: ...  # pragma: no cover

    @property
    def status(self) -> str: ...  # pragma: no cover


@dataclass(frozen=True)
class _Gen:
    """One need through generator v1, the ranker and the v1 gates: its ranked candidates (the
    winner first), their IDs, the first gate the winner failed and its delivery band."""

    packed: Packed
    ranked: list[Ranked]
    ids: list[UUID]
    v1_gate: DeliveryGate | None
    band: DeliveryLevel
    delivery_of: UUID | None = None  # the scheduled decision revalidated at delivery
    reasons: tuple[str, ...] = ()

    @property
    def need(self) -> Need:
        return self.packed.need

    @property
    def gate(self) -> str | None:
        return self.v1_gate.value if self.v1_gate is not None else None

    @property
    def value(self) -> float:
        return self.ranked[0].p_score

    @property
    def winner(self) -> Ranked:
        return self.ranked[0]

    @property
    def status(self) -> str:
        if self.v1_gate is not None:
            return "suppressed"
        return "below_threshold" if self.band is DeliveryLevel.SILENT else "eligible"


@dataclass(frozen=True)
class Decision:
    suggestion: Suggestion | None
    reason: str  # shown | off | budget | nothing_due | <gate> | low_score | timing


@dataclass(frozen=True)
class _Timed:
    """The timing stage (v1) of one pass: a decision per gated need, in the same order."""

    candidate_ids: list[UUID]
    decisions: list[TimingRecord]
    chosen: "_Gateable | None"  # the need whose card is shown now
    config: TimingConfig
    reentry_keys: list[str | None]


def _timing_item(
    g: _Gateable,
    candidate_id: UUID,
    *,
    requested: bool,
    evaluated: "dict[str, Evaluated] | None",
    extra: tuple[str, ...] = (),
) -> TimingItem:
    ev = evaluated.get(g.need.topic_key) if evaluated is not None else None
    if isinstance(g, _Gen):
        ev = g.packed.evaluated
    return TimingItem(
        candidate_id=candidate_id,
        need_type=g.need.rule,
        due_at=g.need.due_at,
        p_score=g.value,
        urgency=float(g.need.components.get("urgency", 0.0)),
        impact=float(g.need.components.get("impact", 0.0)),
        need_confidence=ev.scored.need_confidence if ev is not None else 1.0,
        check_in_only=ev.finding.check_in_only if ev is not None else False,
        evidence_sufficient=g.winner.sufficient if isinstance(g, _Gen) else True,
        requested=requested,
        extra_reasons=extra,
    )


def _time(
    session: Session,
    gated: Sequence[_Gateable],
    *,
    user_id: UUID,
    now: datetime,
    requested: bool,
    evaluated: "dict[str, Evaluated] | None",
    choose: bool = True,
    reentry_keys: Sequence[str | None] | None = None,
) -> _Timed:
    """Every gated need through the Timing Engine. A need that failed a gate or scored below
    the insight band is suppressed with that reason. With ``choose``, the best-scoring need
    whose decision shows it now is the card, and any other that would show now is suppressed
    as lower-ranked (one card per session)."""
    config = timing_config()
    ctx = timing_store.context(session, user_id, now)
    keys: list[str | None] = (
        list(reentry_keys) if reentry_keys is not None else [None for _ in gated]
    )
    ids = [g.ids[0] if isinstance(g, _Gen) else uuid7(now) for g in gated]
    items = [
        _timing_item(
            g,
            cid,
            requested=requested,
            evaluated=evaluated,
            extra=(SNOOZE_ENDED,) if keys[i] else (),
        )
        for i, (g, cid) in enumerate(zip(gated, ids, strict=True))
    ]
    decisions: list[TimingRecord] = []
    for g, item in zip(gated, items, strict=True):
        if g.gate is not None:
            decisions.append(suppressed(item, ctx, config, f"GATE_{g.gate.upper()}"))
        elif g.status == "below_threshold":
            decisions.append(suppressed(item, ctx, config, BELOW_INSIGHT_BAND))
        elif not policy.score_allowed(ctx.mode.value, g.value):
            # Minimal shows only P ≥ 0.65 (REQ-4.16-02, M3-13).
            decisions.append(suppressed(item, ctx, config, policy.MINIMAL_LOW_SCORE))
        else:
            decisions.append(decide(item, ctx, config))
    chosen: _Gateable | None = None
    if choose:
        order = sorted(
            (i for i, g in enumerate(gated) if g.status == "eligible"),
            key=lambda i: (-gated[i].value, gated[i].need.due_at, gated[i].need.topic_key),
        )
        for i in order:
            if decisions[i].kind not in SHOWN_NOW:
                continue
            if chosen is None:
                chosen = gated[i]
            else:
                decisions[i] = suppressed(items[i], ctx, config, LOWER_RANK)
    return _Timed(ids, decisions, chosen, config, keys)


def _settings(session: Session, user_id: UUID) -> tuple[str, str]:
    profile = session.get(UserProfile, user_id)
    user = session.get(User, user_id)
    mode = profile.notification_mode if profile else "balanced"
    return mode, (user.timezone if user else "UTC")


def _event(event_type: EventType, s: Suggestion, now: datetime) -> EventEnvelope:
    return EventEnvelope.create(
        event_id=uuid7(now),
        event_type=event_type,
        user_id=s.user_id,
        aggregate_type="suggestion",
        aggregate_id=s.id,
        aggregate_version=s.row_version,
        occurred_at=now,
        payload={"suggestion_id": str(s.id), "rule": s.rule, "status": s.status},
    )


def _set_status(
    session: Session, s: Suggestion, status: str, now: datetime, reason: str | None = None
) -> None:
    s.status = status
    s.status_reason = reason
    s.updated_at = now
    s.row_version += 1
    add_event(session, _event(EventType.SUGGESTION_OUTCOME, s, now), created_at=now)


def withdraw(session: Session, s: Suggestion, reason: str, now: datetime) -> None:
    """Withdraw a card and redact everything derived from its sources."""
    s.title = "Withdrawn suggestion"
    s.body = WITHDRAWN_TEXT.get(reason, WITHDRAWN_TEXT["changed"])
    s.why_now = "It is no longer shown."
    s.action_label = None
    s.action_href = None
    session.execute(delete(SuggestionEvidence).where(SuggestionEvidence.suggestion_id == s.id))
    if s.candidate_id is not None:
        _redact_set(session, s.candidate_id, now)
    _set_status(session, s, "withdrawn", now, reason)
    withdraw_for(session, s.id, s.body, now)  # the feed item goes the same way


def _redact(session: Session, where: Any, now: datetime) -> None:
    session.execute(
        update(SuggestionCandidate)
        .where(where, SuggestionCandidate.redacted_at.is_(None))
        .values(fields=[], component_evidence={}, source_item_ids=[], redacted_at=now)
    )


def _redact_set(session: Session, candidate_id: UUID, now: datetime) -> None:
    """A withdrawn card's candidates (the winner and its runner-ups) keep no text either."""
    row = session.get(SuggestionCandidate, candidate_id)
    if row is None:
        return
    _redact(
        session,
        (SuggestionCandidate.run_id == row.run_id) & (SuggestionCandidate.need_id == row.need_id),
        now,
    )


def _find(session: Session, s: Suggestion, now: datetime, timezone: str) -> Need | None:
    for need in detect(session, now, timezone, requested=True):
        if need.topic_key == s.topic_key:
            return need
    return None


def _made_by_v1(session: Session, s: Suggestion) -> bool:
    """Whether Need Detector v1 found the card's need (its candidate's ``need_predictions``)."""
    if s.candidate_id is None:
        return False
    detector = session.scalar(
        select(NeedPrediction.detector)
        .join(SuggestionCandidate, SuggestionCandidate.need_id == NeedPrediction.id)
        .where(SuggestionCandidate.id == s.candidate_id)
    )
    return detector == "v1"


def _find_v1(session: Session, s: Suggestion, now: datetime, timezone: str) -> Packed | None:
    """A generator v1 card's need, derived again by the detector that found it: MVP 1's rule
    for the types it had a card for, unless Need Detector v1 found it, otherwise Need Detector
    v1's rule for the type (its PostgreSQL reads). v1's rules differ from v0's (a meeting is
    linked by its participants too), so v0 would close a need v1 still finds."""
    if s.rule in RULES and not _made_by_v1(session, s):
        need = _find(session, s, now, timezone)
        return pack(session, need, now) if need is not None else None
    from autonoetic_contracts.proactive import NeedType

    from autonoetic.suggestions.needs import engine

    ctx = engine.context(session, user_id=s.user_id, now=now, timezone=timezone, requested=True)
    for e in engine.evaluate(ctx, {NeedType(s.rule)}):
        if e.finding.topic_key == s.topic_key and e.scored.status is not NeedStatus.NO_NEED:
            return need_of(session, e, now, timezone, generator_config())
    return None


def revalidate(session: Session, s: Suggestion, now: datetime, timezone: str, mode: str) -> bool:
    """True if the shown card still holds; otherwise it is expired or withdrawn here."""
    if s.status != "shown":
        return False
    if s.due_at <= now:
        _set_status(session, s, "expired", now)
        return False
    if s.generator == "v1":
        found = _find_v1(session, s, now, timezone)
        if found is None:
            withdraw(session, s, "resolved", now)
            return False
        need = found.need
        facts = gate_facts(
            session,
            need,
            Delivery(now, mode, s.auth_session_id),
            permitted=found.permitted,
            history_refs=need.history_refs,
            gates=REVALIDATE_V1,
        )
        v1_gate = first_failure_v1(facts, REVALIDATE_V1)
        if v1_gate is not None:
            v0_gate = next(k for k, v in V1_OF_V0.items() if v is v1_gate)
            withdraw(session, s, FAILURE_REASON[v0_gate], now)
            return False
    else:
        v0_need = _find(session, s, now, timezone)
        if v0_need is None:
            withdraw(session, s, "resolved", now)
            return False
        need = v0_need
        gate = first_failure(
            session, need, Delivery(now, mode, s.auth_session_id), gates=REVALIDATE
        )
        if gate is not None:
            withdraw(session, s, FAILURE_REASON[gate], now)
            return False
    if need.state_hash != s.state_hash:
        withdraw(session, s, "changed", now)
        return False
    return True


ACTION_LABEL = {
    "draft_task": "Draft a task",
    "draft_calendar_event": "Draft a calendar event",
    "accept_plan": "Review the plan",
}


def _deliver(
    session: Session,
    need: Need,
    *,
    user_id: UUID,
    d: Delivery,
    value: float,
    gen: "_Gen | None" = None,
    suggestion_id: UUID | None = None,
    scheduled_for: datetime | None = None,
    interrupt: bool = False,
    shown: bool = True,
    reasons: Sequence[str] = (),
) -> Suggestion:
    """The card, delivered now. With generator v1 its text is the winning candidate's fields and
    it links the candidate, whose stored components its Why is built from. A scheduled item is
    delivered under the suggestion ID and the time it was scheduled with (M3-13), so its feed
    item's ID is the one derived when it was scheduled; ``shown``: an open session shows it now
    (else it waits in the feed); ``interrupt``: delivered as an interruption."""
    title, body, why_now = need.title, need.body, need.why_now
    components = {k: round(v, 4) for k, v in need.components.items()}
    label = need.action_label
    if gen is not None:
        w = gen.winner.draft
        title, body, why_now = w.text("title"), w.text("body"), w.text("why_now")
        components = dict(gen.winner.components)
        label = ACTION_LABEL.get(w.action.value, need.action_label)
    s = Suggestion(
        id=suggestion_id or uuid7(d.now),
        user_id=user_id,
        auth_session_id=d.auth_session_id,
        rule=need.rule,
        topic_key=need.topic_key,
        state_hash=need.state_hash,
        title=title[:300],
        body=body[:1000],
        why_now=why_now[:300],
        action_label=label,
        action_href=need.action_href,
        score=value,
        components=components,
        requested=d.requested,
        status="shown",
        status_reason=None,
        due_at=need.due_at,
        snoozed_until=None,
        delivered_at=d.now,
        updated_at=d.now,
        row_version=1,
        candidate_id=gen.ids[0] if gen is not None else None,
        generator="v1" if gen is not None else "v0",
        delivery_band=gen.band.value if gen is not None else None,
        action_affordance=gen.winner.draft.action.value if gen is not None else None,
        as_question=gen.winner.draft.as_question if gen is not None else False,
    )
    session.add(s)
    session.flush()
    for ordinal, item in enumerate(need.evidence):
        session.add(
            SuggestionEvidence(
                suggestion_id=s.id,
                ordinal=ordinal,
                evidence_kind=item.kind,
                evidence_ref=item.ref,
                source_item_id=item.source_item_id,
                label=item.label[:300],
                user_id=user_id,
            )
        )
    add_event(session, _event(EventType.SUGGESTION_DELIVERED, s, d.now), created_at=d.now)
    notify(
        session,
        s,
        d.now,
        scheduled_for=scheduled_for,
        interrupt=interrupt,
        shown=shown,
        reasons=reasons,
    )
    return s


def current(
    session: Session,
    *,
    user_id: UUID,
    auth_session_id: UUID,
    now: datetime,
    requested: bool,
    detection: Detection = V0,
    timing: TimingVersion = "v0",
    generator: GeneratorVersion = "v0",
) -> Decision:
    """The card for this session: the one already shown (revalidated), or a new one.
    ``generator`` v1 makes the card from generator v1's top candidate (:func:`_current_v1`)."""
    mode, timezone = _settings(session, user_id)
    if mode == "off":
        return Decision(None, "off")
    shown = session.scalars(
        select(Suggestion)
        .where(Suggestion.auth_session_id == auth_session_id)
        .order_by(Suggestion.delivered_at.desc(), Suggestion.id)
    ).all()
    for s in shown:
        if s.status == "shown" and revalidate(session, s, now, timezone, mode):
            return Decision(s, "shown")
    if shown:
        return Decision(None, "budget")
    d = Delivery(now=now, mode=mode, auth_session_id=auth_session_id, requested=requested)
    if generator == "v1":
        return _current_v1(
            session, user_id=user_id, d=d, timezone=timezone, detection=detection, timing=timing
        )
    started = time.perf_counter()
    steps = Steps()
    with steps.step("detect"):
        v1 = (
            _V1Pass(session, detection, user_id=user_id, timezone=timezone, d=d)
            if detection.v1
            else None
        )
        needs = v1.cards if v1 else detect(session, now, timezone, requested=requested)
    with steps.step("gate"):
        gated = [Gated(need, first_failure(session, need, d), score(need)) for need in needs]
    failures = [g.gate or "low_score" for g in gated if g.status != "eligible"]
    candidates = sorted(
        (g for g in gated if g.status == "eligible"),
        key=lambda g: (-g.value, g.need.due_at, g.need.topic_key),
    )
    timed: _Timed | None = None
    if timing == "v1":
        with steps.step("time"):
            timed = _time(
                session,
                gated,
                user_id=user_id,
                now=now,
                requested=requested,
                evaluated=v1.by_topic if v1 else None,
            )
        chosen = timed.chosen
    else:
        chosen = candidates[0] if candidates else None
    delivered: Suggestion | None = None
    if not needs:
        reason = "nothing_due"
    elif not candidates:
        reason = "budget" if "budget" in failures else failures[0]
    elif chosen is None:
        reason = "timing"  # eligible, but the Timing Engine shows nothing now
    else:
        with steps.step("deliver"):
            delivered = _deliver(session, chosen.need, user_id=user_id, d=d, value=chosen.value)
        reason = "shown"
    version, config = suggestion_config(v1.config_version if v1 else None)
    run = record_run(
        session,
        RunSpec(
            run_id=uuid7(now),
            user_id=user_id,
            workflow="suggestion",
            trigger="user" if requested else "system",
            config_version=version,
            config=config,
            limits=LIMITS,
        ),
        status="succeeded",
        termination_reason=reason,
        steps=steps.items,
        usage=None,
        latency_ms=round((time.perf_counter() - started) * 1000, 3),
        trace={
            "requested": requested,
            "needs": dict(sorted(Counter(n.rule for n in needs).items())),
            "gate_failures": dict(sorted(Counter(failures).items())),
            "candidates": len(candidates),
            "suggestion_id": str(delivered.id) if delivered else None,
            "rule": delivered.rule if delivered else None,
            **({"timing": _kinds(timed)} if timed else {}),
        },
        started_at=now,
        now=now,
    )
    if delivered is not None:
        delivered.run_id = run.id
    _record_stages(
        session,
        gated,
        run_id=run.id,
        user_id=user_id,
        chosen=chosen if delivered else None,
        delivered=delivered,
        now=now,
        need_ids=v1.record(session, run.id) if v1 else None,
        timed=timed,
    )
    return Decision(delivered, reason)


def _kinds(timed: _Timed) -> dict[str, int]:
    return dict(sorted(Counter(d.kind.value for d in timed.decisions).items()))


def _matches(need: Need, r: "Reentry") -> bool:
    if r.scope == "topic":
        return need.topic_key == r.target
    if r.scope == "need_type":
        return need.rule == r.target
    return any(str(e.source_item_id) == r.target for e in need.evidence if e.source_item_id)


def reenter(
    session: Session,
    *,
    user_id: UUID,
    now: datetime,
    detection: Detection = V0,
    generator: GeneratorVersion = "v0",
) -> str:
    """Snoozes that ended: the needs they held back re-enter the timing stage, gated again
    first (REQ-4.16-05). Each decision is recorded with the snooze's key, so it re-enters once.
    Nothing is shown here (no session is open): the app's next pass shows what may be shown,
    and M3-13 turns scheduled decisions into notifications. Under the user's tenant."""
    from autonoetic.timing.reentry import due as due_reentries

    due = due_reentries(session, now)
    if not due:
        return "none_due"
    mode, timezone = _settings(session, user_id)
    started = time.perf_counter()
    steps = Steps()
    with steps.step("detect"):
        # Detection looks as far as each rule's horizon, as revalidation does: whether it is
        # time yet is this stage's question, not the detector's.
        look = Delivery(now=now, mode=mode, auth_session_id=NO_SESSION, requested=True)
        v1 = (
            _V1Pass(session, detection, user_id=user_id, timezone=timezone, d=look)
            if detection.v1
            else None
        )
        if generator == "v1":
            packs = _packs(session, v1=v1, d=look, timezone=timezone, config=generator_config())
        else:
            needs = v1.cards if v1 else detect(session, now, timezone, requested=True)
    if generator == "v1":
        return _reenter_v1(
            session, due, packs, v1=v1, user_id=user_id, look=look, steps=steps, started=started
        )
    matched: list[tuple[Need, str]] = []
    for r in due:
        matched.extend((need, r.key) for need in needs if _matches(need, r))
    if not matched:
        return "no_need"
    d = Delivery(now=now, mode=mode, auth_session_id=NO_SESSION)
    with steps.step("gate"):
        gated = [
            Gated(need, first_failure(session, need, d, gates=REENTRY_GATES), score(need))
            for need, _ in matched
        ]
    with steps.step("time"):
        timed = _time(
            session,
            gated,
            user_id=user_id,
            now=now,
            requested=False,
            evaluated=v1.by_topic if v1 else None,
            choose=False,
            reentry_keys=[key for _, key in matched],
        )
    version, config = suggestion_config(v1.config_version if v1 else None)
    run = record_run(
        session,
        RunSpec(
            run_id=uuid7(now),
            user_id=user_id,
            workflow="suggestion",
            trigger="system",
            config_version=version,
            config=config,
            limits=LIMITS,
        ),
        status="succeeded",
        termination_reason="snooze_reentry",
        steps=steps.items,
        usage=None,
        latency_ms=round((time.perf_counter() - started) * 1000, 3),
        trace={
            "reentries": sorted({key for _, key in matched}),
            "needs": dict(sorted(Counter(n.rule for n, _ in matched).items())),
            "gate_failures": dict(sorted(Counter(g.gate for g in gated if g.gate).items())),
            "timing": _kinds(timed),
        },
        started_at=now,
        now=now,
    )
    _record_stages(
        session,
        gated,
        run_id=run.id,
        user_id=user_id,
        chosen=None,
        delivered=None,
        now=now,
        need_ids=v1.record(session, run.id) if v1 else None,
        timed=timed,
    )
    return f"reentered:{len(gated)}"


class _V1Pass:
    """Need Detector v1 inside a card pass: evaluated first, recorded once the run exists."""

    def __init__(
        self, session: Session, detection: Detection, *, user_id: UUID, timezone: str, d: Delivery
    ) -> None:
        # Imported here: the needs package reads this package's v0 rules and cards.
        from autonoetic.suggestions.needs import engine, store

        self._store = store
        self._d = d
        self._user_id = user_id
        self._types = engine.ALL_TYPES
        store.lock_user(session, user_id)
        self._ctx = engine.context(
            session,
            user_id=user_id,
            now=d.now,
            timezone=timezone,
            graph=detection.graph,
            requested=d.requested,
        )
        self._evaluated = engine.evaluate(self._ctx)
        self.evaluated = list(self._evaluated)
        self.config_version = self._ctx.config.version
        self.cards = [e.card for e in self._evaluated if e.card is not None]
        # What the timing stage reads of each card's need: its confidence and check-in rule.
        self.by_topic = {e.card.topic_key: e for e in self._evaluated if e.card is not None}

    def record(self, session: Session, run_id: UUID) -> dict[str, UUID]:
        """Every evaluated need's open record, by topic."""
        register(session, self.config_version, self._ctx.config.content, self._d.now)
        changes = self._store.compare(
            session,
            self._evaluated,
            types=self._types,
            config_version=self.config_version,
            now=self._d.now,
            requested=self._d.requested,
        )
        return self._store.apply(
            session,
            changes,
            user_id=self._user_id,
            run_id=run_id,
            config_version=self.config_version,
            now=self._d.now,
        )


def _record_stages(
    session: Session,
    gated: list[Gated],
    *,
    run_id: UUID,
    user_id: UUID,
    chosen: _Gateable | None,
    delivered: Suggestion | None,
    now: datetime,
    need_ids: dict[str, UUID] | None = None,
    timed: _Timed | None = None,
) -> None:
    """One record per stage and need: the need, its candidate, and the timing decision.
    ``need_ids``: the needs v1 already recorded, by topic; v0's are recorded here.
    ``timed``: the Timing Engine's decisions (v1), in place of v0's deliver-or-suppress."""
    for i, g in enumerate(gated):
        need_id = need_ids[g.need.topic_key] if need_ids is not None else uuid7(now)
        components = {k: round(v, 4) for k, v in g.need.components.items()}
        need = NeedPrediction(
            id=need_id,
            user_id=user_id,
            run_id=run_id,
            need_type=g.need.rule,
            topic_key=g.need.topic_key,
            state_hash=g.need.state_hash,
            components=components,
            evidence=[
                {
                    "kind": e.kind,
                    "ref": str(e.ref),
                    "source_item_id": str(e.source_item_id) if e.source_item_id else None,
                }
                for e in g.need.evidence
            ],
            due_at=g.need.due_at,
            status="detected",
            created_at=now,
        )
        candidate = SuggestionCandidate(
            id=timed.candidate_ids[i] if timed else uuid7(now),
            user_id=user_id,
            run_id=run_id,
            need_id=need_id,
            score=g.value,
            components=components,
            gate=g.gate,
            status=g.status,
            created_at=now,
        )
        if g is chosen and delivered is not None:
            decision, why, suggestion_id = "deliver_now", "shown", delivered.id
        else:
            why = g.gate or ("low_score" if g.status == "below_threshold" else "lower_rank")
            decision, suggestion_id = "suppress", None
        if need_ids is None:
            session.add(need)
            session.flush()
        session.add(candidate)
        session.flush()
        if timed is not None:
            timing_store.record(
                session,
                timed.decisions[i],
                user_id=user_id,
                run_id=run_id,
                config=timed.config,
                suggestion_id=suggestion_id if g is chosen else None,
                reentry_key=timed.reentry_keys[i],
            )
            continue
        session.add(
            TimingDecision(
                id=uuid7(now),
                user_id=user_id,
                run_id=run_id,
                candidate_id=candidate.id,
                decision=decision,
                reason=why,
                suggestion_id=suggestion_id,
                decided_at=now,
            )
        )
    session.flush()


def history(session: Session, *, user_id: UUID, now: datetime) -> list[Suggestion]:
    """Every card shown, newest first. A card whose evidence is no longer eligible is
    withdrawn as it is listed, so history never shows text from a source that can't be used."""
    mode, timezone = _settings(session, user_id)
    rows = session.scalars(
        select(Suggestion)
        .order_by(Suggestion.delivered_at.desc(), Suggestion.id)
        .limit(HISTORY_LIMIT)
    ).all()
    for s in rows:
        if s.status == "shown":
            revalidate(session, s, now, timezone, mode)
        elif s.status != "withdrawn":
            refs = [(e.evidence_kind, e.evidence_ref) for e in evidence_of(session, s.id)]
            if not eligible(session, refs, now, include_history=True):
                withdraw(session, s, "evidence_unavailable", now)
    return list(rows)


def evidence_of(session: Session, suggestion_id: UUID) -> list[SuggestionEvidence]:
    return list(
        session.scalars(
            select(SuggestionEvidence)
            .where(SuggestionEvidence.suggestion_id == suggestion_id)
            .order_by(SuggestionEvidence.ordinal)
        )
    )


NOT_NOW = timedelta(hours=3)  # PROPOSED (M3-15): "not now" puts a card off for one timing bin


class SuggestionClosedError(Exception):
    """The card was withdrawn or expired; it can't be accepted, snoozed or dismissed."""


def record_outcome(
    session: Session,
    s: Suggestion,
    outcome: str,
    now: datetime,
    *,
    snooze_hours: int | None = None,
    reason: str | None = None,
) -> dict[str, object]:
    """accept, reject (not useful: closed, the topic stays open), snooze (default 24 h), not
    now (put off for :data:`NOT_NOW`, then back through the timing stage like a snooze) or
    dismiss ("Don't suggest this": the topic is blocked). Dismissing because there are too many
    suggestions also switches to Minimal mode."""
    if s.status in ("withdrawn", "expired"):
        raise SuggestionClosedError(str(s.id))
    result: dict[str, object] = {}
    if outcome == "accept":
        _set_status(session, s, "accepted", now)
        acted(session, s.id, now)  # its feed item's ``acted`` receipt (REQ-4.16-07)
    elif outcome == "reject":
        _set_status(session, s, "rejected", now, reason)
    elif outcome in ("snooze", "not_now"):
        wait = timedelta(hours=snooze_hours or 24) if outcome == "snooze" else NOT_NOW
        s.snoozed_until = now + wait
        _set_status(session, s, "snoozed", now, "not_now" if outcome == "not_now" else None)
        result["snoozed_until"] = s.snoozed_until.isoformat()
    else:
        _set_status(session, s, "dismissed", now, reason)
        if reason == "too_many":
            result["notification_mode"] = fewer(session, s.user_id)
    result["status"] = s.status
    return result


def fewer(session: Session, user_id: UUID) -> str:
    """ "Fewer suggestions": Balanced or High becomes Minimal; Off and Minimal stay."""
    profile = session.get(UserProfile, user_id)
    if profile is None:
        return "minimal"
    if profile.notification_mode in ("balanced", "high"):
        profile.notification_mode = "minimal"
        profile.row_version += 1
    return profile.notification_mode


def withdraw_item(session: Session, *, item_id: UUID, now: datetime) -> int:
    """Deletion: every card citing the item is withdrawn and its evidence rows removed."""
    ids = set(
        session.scalars(
            select(SuggestionEvidence.suggestion_id).where(
                SuggestionEvidence.source_item_id == item_id
            )
        )
    )
    for suggestion_id in sorted(ids, key=str):
        s = session.get(Suggestion, suggestion_id)
        if s is not None:
            withdraw(session, s, "evidence_deleted", now)
    # Candidates that cite it keep no text and no reference to it.
    _redact(session, SuggestionCandidate.source_item_ids.contains([item_id]), now)
    # Stage records keep only IDs, but no record may still point at a deleted item.
    session.execute(
        update(NeedPrediction)
        .where(_cites_item(item_id))
        .values(
            evidence=[], status="withdrawn", closed_at=func.coalesce(NeedPrediction.closed_at, now)
        )
    )
    forget_item(session, item_id)
    notification_schedule.forget_item(session, item_id, now)
    return len(ids)


def _cites_item(item_id: UUID) -> Any:
    return NeedPrediction.evidence.contains([{"source_item_id": str(item_id)}])


def suggestion_residue(session: Session, item_id: UUID) -> int:
    """Suggestion evidence rows and need records that still cite the item (E12)."""
    cited = session.scalar(
        select(func.count())
        .select_from(SuggestionEvidence)
        .where(SuggestionEvidence.source_item_id == item_id)
    )
    needs = session.scalar(
        select(func.count()).select_from(NeedPrediction).where(_cites_item(item_id))
    )
    snoozes = session.scalar(
        select(func.count())
        .select_from(Snooze)
        .where(Snooze.scope == "item", Snooze.target == str(item_id))
    )
    candidates = session.scalar(
        select(func.count())
        .select_from(SuggestionCandidate)
        .where(SuggestionCandidate.source_item_ids.contains([item_id]))
    )
    scheduled = notification_schedule.item_residue(session, item_id)
    return int(cited or 0) + int(needs or 0) + int(snoozes or 0) + int(candidates or 0) + scheduled


# --- generator v1 (MVP3 M3-11) ---------------------------------------------------------------


@dataclass(frozen=True)
class _Due:
    """A scheduled or re-entered item whose time has come: the latest v1 timing decision of its
    topic is ``schedule_at`` and its slot is not later than now."""

    decision_id: UUID
    candidate_id: UUID
    need_id: UUID
    topic_key: str
    state_hash: str
    need_type: str
    due_at: datetime
    score: float
    evidence: tuple[tuple[str, UUID], ...] = field(default_factory=tuple)


CITABLE = frozenset({"chunk", "fact_version", "calendar_event"})


def due_scheduled(session: Session, now: datetime) -> dict[str, _Due]:
    """The user's scheduled items coming due now, by topic (under the user's tenant)."""
    rows = session.execute(
        text(
            "SELECT DISTINCT ON (n.topic_key) t.id, t.decision, t.scheduled_for, c.id, n.id,"
            " n.topic_key, n.state_hash, n.need_type, n.due_at, c.score, n.evidence"
            " FROM timing_decisions t JOIN suggestion_candidates c ON c.id = t.candidate_id"
            " JOIN need_predictions n ON n.id = c.need_id"
            " WHERE t.engine = 'v1' AND c.generator = 'v1'"
            " ORDER BY n.topic_key, t.decided_at DESC, t.id DESC"
        )
    ).all()
    out: dict[str, _Due] = {}
    for did, kind, at, cid, nid, topic, state, need_type, due_at, value, evidence in rows:
        if kind != "schedule_at" or at is None or at > now:
            continue
        cited = tuple(
            (str(e["kind"]), UUID(str(e["ref"])))
            for e in evidence or []
            if e.get("kind") in CITABLE
        )
        out[topic] = _Due(did, cid, nid, topic, state, need_type, due_at, float(value), cited)
    return out


def _packs(
    session: Session,
    *,
    v1: "_V1Pass | None",
    d: Delivery,
    timezone: str,
    config: GeneratorConfig,
) -> list[Packed]:
    """Every need that may get a candidate, with its evidence package: v1's needs that are
    detected or uncertain (pre-filtered ones too: the gates refuse them and say which), or
    v0's needs."""
    if v1 is None:
        return [
            pack(session, n, d.now) for n in detect(session, d.now, timezone, requested=d.requested)
        ]
    out = []
    for e in v1.evaluated:
        if e.scored.status is NeedStatus.NO_NEED:
            continue
        if e.finding.card is not None:
            out.append(pack(session, e.finding.card, d.now, evaluated=e))
            continue
        found = need_of(session, e, d.now, timezone, config)
        if found is not None:
            out.append(found)
    return out


def _shown(session: Session, now: datetime) -> list[tuple[str, str, str, datetime]]:
    rows = session.execute(
        select(
            Suggestion.topic_key, Suggestion.state_hash, Suggestion.rule, Suggestion.delivered_at
        ).where(Suggestion.delivered_at > now - SHOWN_LOOKBACK)
    ).all()
    return [(r[0], r[1], r[2], r[3]) for r in rows]


def _generated(
    session: Session,
    packs: Sequence[Packed],
    *,
    d: Delivery,
    config: GeneratorConfig,
    bands: Bands,
    opt_in: bool,
    due: dict[str, _Due],
    gates: tuple[DeliveryGate, ...] = UNSCHEDULED_GATES,
    held: dict[str, Scheduled] | None = None,
) -> tuple[list[_Gen], list[Packed]]:
    """Each need's candidates, ranked and gated; and the needs no template could be filled for
    (recorded only). An item coming due is revalidated against the state it was scheduled in
    (REVALIDATE_AT_DELIVERY); ``held``: re-entering items, by topic."""
    shown = _shown(session, d.now)
    out: list[_Gen] = []
    empty: list[Packed] = []
    for p in packs:
        drafts = generate(p.package, config)
        if not drafts:
            empty.append(p)
            continue
        risk = duplicate_risk(
            shown,
            topic_key=p.need.topic_key,
            state_hash=p.need.state_hash,
            need_type=p.need.rule,
            now=d.now,
            config=config,
        )
        ranked = rank(drafts, p.package, p.score, duplicate=risk, config=config)
        item = due.get(p.need.topic_key)
        scheduled = (held or {}).get(p.need.topic_key)
        if item is not None and item.state_hash == p.need.state_hash:
            scheduled = Scheduled(item.state_hash, item.evidence)
        use = (*gates, DeliveryGate.REVALIDATE_AT_DELIVERY) if scheduled is not None else gates
        facts = gate_facts(
            session,
            p.need,
            d,
            permitted=p.permitted,
            history_refs=p.need.history_refs,
            scheduled=scheduled,
            gates=use,
        )
        gate = first_failure_v1(facts, use)
        winner = ranked[0]
        level = band(
            winner.p_score,
            urgency=p.score.urgency,
            impact=p.score.impact,
            opt_in=opt_in,
            gates_passed=gate is None,
            sufficient=winner.sufficient,
            bands=bands,
        )
        reasons = [f"GATE_{gate.value}" if gate is not None else "GATES_PASSED"]
        if not winner.sufficient:
            reasons.append("INSUFFICIENT_EVIDENCE")
        if winner.draft.as_question:
            reasons.append("AS_QUESTION")
        if scheduled is not None and gate is not DeliveryGate.REVALIDATE_AT_DELIVERY:
            reasons.append("REVALIDATED_AT_DELIVERY")
        out.append(
            _Gen(
                packed=p,
                ranked=ranked,
                ids=[uuid7(d.now) for _ in ranked],
                v1_gate=gate,
                band=level,
                delivery_of=item.decision_id
                if item is not None and scheduled is not None
                else None,
                reasons=tuple(reasons),
            )
        )
    return out, empty


def _cancelled(
    due: dict[str, _Due], gens: Sequence[_Gen], held: Sequence[str] = ()
) -> list[tuple[_Due, str]]:
    """Items coming due whose need is gone or changed: cancelled at delivery."""
    states = {g.need.topic_key: g.need.state_hash for g in gens}
    out = []
    for topic, item in sorted(due.items()):
        if topic in held:
            continue
        if topic not in states:
            out.append((item, "NEED_GONE"))
        elif states[topic] != item.state_hash:
            out.append((item, "STATE_CHANGED"))
    return out


def _current_v1(
    session: Session,
    *,
    user_id: UUID,
    d: Delivery,
    timezone: str,
    detection: Detection,
    timing: TimingVersion,
) -> Decision:
    """A card pass with generator v1: detect → package → generate 1 to 3 candidates → rank →
    gate the winner → band → time → show at most one card (the session budget)."""
    now, requested = d.now, d.requested
    _lock_pass(session, user_id)
    config = generator_config()
    tconfig = timing_config()
    started = time.perf_counter()
    steps = Steps()
    with steps.step("detect"):
        v1 = (
            _V1Pass(session, detection, user_id=user_id, timezone=timezone, d=d)
            if detection.v1
            else None
        )
        packs = _packs(session, v1=v1, d=d, timezone=timezone, config=config)
    due = due_scheduled(session, now) if timing == "v1" else {}
    opt_in = timing_store.context(session, user_id, now).critical_opt_in
    with steps.step("generate"):
        gens, empty = _generated(
            session, packs, d=d, config=config, bands=Bands.of(tconfig), opt_in=opt_in, due=due
        )
    failures = [g.gate or "low_score" for g in gens if g.status != "eligible"]
    candidates = sorted(
        (g for g in gens if g.status == "eligible"),
        key=lambda g: (-g.value, g.need.due_at, g.need.topic_key),
    )
    timed: _Timed | None = None
    chosen: _Gen | None
    if timing == "v1":
        with steps.step("time"):
            timed = _time(
                session, gens, user_id=user_id, now=now, requested=requested, evaluated=None
            )
        chosen = timed.chosen if isinstance(timed.chosen, _Gen) else None
    else:
        chosen = candidates[0] if candidates else None
    delivered: Suggestion | None = None
    if not packs:
        reason = "nothing_due"
    elif not candidates:
        first = failures[0] if failures else "nothing_due"
        reason = "budget" if "BUDGET" in failures else _api_reason(first)
    elif chosen is None:
        reason = "timing"
    else:
        with steps.step("deliver"):
            kind = timed.decisions[gens.index(chosen)].kind if timed is not None else None
            delivered = _deliver_one(
                session,
                chosen,
                user_id=user_id,
                d=d,
                timezone=timezone,
                interrupt=kind is TimingKind.DELIVER_NOW,
                shown=True,
            )
        reason = "shown"
    version, run_config = suggestion_config(v1.config_version if v1 else None)
    run_config = {**run_config, "generator": config.version}
    run = record_run(
        session,
        RunSpec(
            run_id=uuid7(now),
            user_id=user_id,
            workflow="suggestion",
            trigger="user" if requested else "system",
            config_version=version,
            config=run_config,
            limits=LIMITS,
        ),
        status="succeeded",
        termination_reason=reason,
        steps=steps.items,
        usage=None,
        latency_ms=round((time.perf_counter() - started) * 1000, 3),
        trace={
            "requested": requested,
            "generator": "v1",
            "needs": dict(sorted(Counter(p.need.rule for p in packs).items())),
            "candidates_per_need": {
                str(k): n for k, n in sorted(Counter(len(g.ranked) for g in gens).items())
            },
            "gate_failures": dict(sorted(Counter(failures).items())),
            "bands": dict(sorted(Counter(g.band.value for g in gens).items())),
            "candidates": len(candidates),
            "suggestion_id": str(delivered.id) if delivered else None,
            "rule": delivered.rule if delivered else None,
            **({"timing": _kinds(timed)} if timed else {}),
        },
        started_at=now,
        now=now,
    )
    if delivered is not None:
        delivered.run_id = run.id
    need_ids = v1.record(session, run.id) if v1 else None
    _record_v1(
        session,
        gens,
        empty,
        run_id=run.id,
        user_id=user_id,
        chosen=chosen if delivered else None,
        delivered=delivered,
        now=now,
        need_ids=need_ids,
        timed=timed,
        config=config,
    )
    _record_cancelled(session, _cancelled(due, gens), run_id=run.id, user_id=user_id, now=now)
    return Decision(delivered, reason)


def _api_reason(gate: str) -> str:
    try:
        return REASON_OF_GATE[DeliveryGate(gate)]
    except ValueError:
        return gate


def _need_row(
    g: Packed, *, need_id: UUID, run_id: UUID, user_id: UUID, now: datetime
) -> NeedPrediction:
    return NeedPrediction(
        id=need_id,
        user_id=user_id,
        run_id=run_id,
        need_type=g.need.rule,
        topic_key=g.need.topic_key,
        state_hash=g.need.state_hash,
        components={k: round(v, 4) for k, v in g.need.components.items()},
        evidence=[
            {
                "kind": e.kind,
                "ref": str(e.ref),
                "source_item_id": str(e.source_item_id) if e.source_item_id else None,
            }
            for e in g.need.evidence
        ],
        due_at=g.need.due_at,
        status="detected",
        created_at=now,
    )


def _record_v1(
    session: Session,
    gens: list[_Gen],
    empty: list[Packed],
    *,
    run_id: UUID,
    user_id: UUID,
    chosen: _Gen | None,
    delivered: Suggestion | None,
    now: datetime,
    need_ids: dict[str, UUID] | None,
    timed: _Timed | None,
    config: GeneratorConfig,
    shown: dict[str, UUID] | None = None,
) -> None:
    """One need record, 1 to 3 candidate records (the winner, then its runner-ups) and the
    winner's timing decision per need, each validated against its M3-00 contract. ``shown``:
    the suggestions a background pass delivered, by topic. With the timing stage, each decision
    then keeps the durable schedule in step (:func:`_sync_schedule`, M3-13)."""
    register(session, config.version, config.content, now)
    if need_ids is None:
        for p in empty:  # v0's needs with no candidate: the need alone
            session.add(_need_row(p, need_id=uuid7(now), run_id=run_id, user_id=user_id, now=now))
    for i, g in enumerate(gens):
        if need_ids is not None:
            need_id = need_ids[g.need.topic_key]
        else:
            need_id = uuid7(now)
            session.add(
                _need_row(g.packed, need_id=need_id, run_id=run_id, user_id=user_id, now=now)
            )
            session.flush()
        contract = candidate_set(
            g.ranked,
            need_id=need_id,
            candidate_ids=g.ids,
            created_at=now,
            config_version=config.version,
            target=g.packed.package.target,
        )
        items = sorted({str(e.source_item_id) for e in g.need.evidence if e.source_item_id})
        decision = timed.decisions[i] if timed is not None else None
        for r, c in zip(g.ranked, contract.candidates, strict=True):
            winner = r.rank == 1
            session.add(
                SuggestionCandidate(
                    id=c.candidate_id,
                    user_id=user_id,
                    run_id=run_id,
                    need_id=need_id,
                    score=c.p_score,
                    components=c.p_components.model_dump(),
                    gate=g.gate if winner else None,
                    status=g.status if winner else "runner_up",
                    created_at=now,
                    generator="v1",
                    candidate_type=c.candidate_type.value,
                    fields=[f.model_dump(mode="json") for f in c.fields],
                    action_affordance=c.action_affordance.value,
                    action_target=c.action_target.model_dump(mode="json")
                    if c.action_target
                    else None,
                    rank=c.rank,
                    runner_up_of=c.runner_up_of,
                    losing_factors=dict(c.losing_factors),
                    need_confidence=c.need_confidence,
                    duplicate_risk=c.duplicate_risk,
                    action_safety_confidence=c.action_safety_confidence,
                    timing_confidence=decision.timing_confidence if winner and decision else None,
                    package_status=c.package_status.value,
                    delivery_band=g.band.value if winner else band_of_runner_up(r, g),
                    component_evidence={
                        k: [str(e) for e in v] for k, v in r.component_evidence.items()
                    },
                    source_item_ids=[UUID(i) for i in items],
                    reason_codes=list(g.reasons) if winner else ["RUNNER_UP"],
                    delivery_of=g.delivery_of if winner else None,
                    config_version=config.version,
                )
            )
            session.flush()
        if timed is not None:
            shown_id = (shown or {}).get(g.need.topic_key)
            if g is chosen and delivered is not None:
                shown_id = delivered.id
            timing_store.record(
                session,
                timed.decisions[i],
                user_id=user_id,
                run_id=run_id,
                config=timed.config,
                suggestion_id=shown_id,
                reentry_key=timed.reentry_keys[i],
            )
            session.flush()
            _sync_schedule(
                session,
                g,
                timed.decisions[i],
                need_id=need_id,
                user_id=user_id,
                background=shown is not None,
            )
            continue
        is_shown = g is chosen and delivered is not None
        session.add(
            TimingDecision(
                id=uuid7(now),
                user_id=user_id,
                run_id=run_id,
                candidate_id=g.ids[0],
                decision="deliver_now" if is_shown else "suppress",
                reason="shown"
                if is_shown
                else (g.gate or ("low_score" if g.status == "below_threshold" else "lower_rank")),
                suggestion_id=delivered.id if is_shown and delivered is not None else None,
                decided_at=now,
            )
        )
    session.flush()


def band_of_runner_up(r: Ranked, g: _Gen) -> str:
    """A runner-up's band as its own score maps it (it is never delivered)."""
    found = band(
        r.p_score,
        urgency=g.packed.score.urgency,
        impact=g.packed.score.impact,
        sufficient=r.sufficient,
        bands=Bands.of(timing_config()),
    )
    return found.value


def _record_cancelled(
    session: Session,
    cancelled: Sequence[tuple[_Due, str]],
    *,
    run_id: UUID,
    user_id: UUID,
    now: datetime,
) -> None:
    """A scheduled item whose need is gone or changed is cancelled at delivery: a candidate
    record copied from the scheduled one, failing REVALIDATE_AT_DELIVERY with the cause, and a
    ``suppress`` timing decision, which ends its schedule."""
    if not cancelled:
        return
    tconfig = timing_config()
    ctx = timing_store.context(session, user_id, now)
    for item, cause in cancelled:
        notification_schedule.cancel_decision(
            session, item.decision_id, cause, now, gate=DeliveryGate.REVALIDATE_AT_DELIVERY
        )
        old = session.get(SuggestionCandidate, item.candidate_id)
        if old is None:
            continue
        cid = uuid7(now)
        session.add(
            SuggestionCandidate(
                id=cid,
                user_id=user_id,
                run_id=run_id,
                need_id=item.need_id,
                score=old.score,
                components=old.components,
                gate=DeliveryGate.REVALIDATE_AT_DELIVERY.value,
                status="suppressed",
                created_at=now,
                generator="v1",
                candidate_type=old.candidate_type,
                fields=old.fields,
                action_affordance=old.action_affordance,
                action_target=old.action_target,
                rank=1,
                need_confidence=old.need_confidence,
                duplicate_risk=old.duplicate_risk,
                action_safety_confidence=old.action_safety_confidence,
                package_status=old.package_status,
                delivery_band=DeliveryLevel.SILENT.value,
                component_evidence=old.component_evidence,
                source_item_ids=list(old.source_item_ids),
                reason_codes=[REVALIDATE_GATE, cause],
                delivery_of=item.decision_id,
                config_version=old.config_version,
                redacted_at=old.redacted_at,
            )
        )
        session.flush()
        timing_item = TimingItem(
            candidate_id=cid, need_type=item.need_type, due_at=item.due_at, p_score=item.score
        )
        timing_store.record(
            session,
            suppressed(timing_item, ctx, tconfig, REVALIDATE_GATE),
            user_id=user_id,
            run_id=run_id,
            config=tconfig,
        )
    session.flush()


# --- Notification service v1 (MVP3 M3-13): the durable schedule and background delivery -------


def _lock_pass(session: Session, user_id: UUID) -> None:
    """One suggestion pass per user at a time (the app, a delivery run and an event may
    coincide), so two passes never deliver the same topic twice."""
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"),
        {"k": f"suggestion_pass:{user_id}"},
    )


def _interruptions(session: Session, now: datetime) -> list[policy.Interruption]:
    """The interruptions delivered in the last two days (any local day, the 24 h topic rule)."""
    rows = session.execute(
        select(Notification.topic_key, Suggestion.state_hash, Notification.created_at)
        .join(Suggestion, Suggestion.id == Notification.suggestion_id, isouter=True)
        .where(Notification.interrupt.is_(True), Notification.created_at > now - timedelta(days=2))
    ).all()
    return [policy.Interruption(topic, state, at) for topic, state, at in rows]


def _deliver_one(
    session: Session,
    g: _Gen,
    *,
    user_id: UUID,
    d: Delivery,
    timezone: str,
    interrupt: bool,
    shown: bool,
) -> Suggestion:
    """Deliver one candidate's card. When its topic has a pending scheduled item, the card is
    that item: it takes the item's suggestion ID and scheduled time, and the item is ``sent`` in
    this transaction. An interruption is admitted at the moment of delivery (the mode, one per
    topic in 24 hours unless the state materially changed, the day's budget); one that is not
    becomes a quiet feed item."""
    row = notification_schedule.pending_for(session, g.need.topic_key)
    reasons: list[str] = []
    if interrupt:
        admission = policy.admit(
            topic_key=g.need.topic_key,
            state_hash=g.need.state_hash,
            at=d.now,
            mode=d.mode,
            timezone=timezone,
            history=_interruptions(session, d.now),
        )
        interrupt = admission.interrupt
        reasons.extend(admission.reasons)
    if row is not None:
        reasons.append("SCHEDULED")
    s = _deliver(
        session,
        g.need,
        user_id=user_id,
        d=d,
        value=g.value,
        gen=g,
        suggestion_id=row.suggestion_id if row is not None else None,
        scheduled_for=row.scheduled_for if row is not None else None,
        interrupt=interrupt,
        shown=shown,
        reasons=reasons,
    )
    if row is not None:
        notification_schedule.mark_sent(session, row, d.now)
    return s


def _sync_schedule(
    session: Session,
    g: _Gateable,
    decision: TimingRecord,
    *,
    need_id: UUID,
    user_id: UUID,
    background: bool = False,
) -> None:
    """Keep the topic's durable schedule in step with its newest timing decision: a
    ``schedule_at`` makes, keeps or moves its pending item; a decision that stops the item
    cancels it with the decision's reason. A card shown now consumed the item already
    (:func:`_deliver_one`); losing to another card this session (``LOWER_RANK``) or to the
    session budget leaves it pending, to be gated again when it comes due. In the background
    pass (``background``) there is no session, so a budget failure is the day's insight cap:
    the item is cancelled, never left pending to be retried every minute."""
    now, topic = decision.decided_at, g.need.topic_key
    if decision.kind is TimingKind.SCHEDULE_AT and decision.scheduled_for is not None:
        critical = isinstance(g, _Gen) and g.band is DeliveryLevel.CRITICAL
        notification_schedule.schedule(
            session,
            notification_schedule.Planned(
                decision_id=decision.decision_id,
                need_id=need_id,
                topic_key=topic,
                need_type=g.need.rule,
                state_hash=g.need.state_hash,
                scheduled_for=decision.scheduled_for,
                latest_useful_at=decision.latest_useful_at,
                interrupt=True,
                critical=critical,
            ),
            user_id=user_id,
            now=now,
        )
        return
    if decision.kind in SHOWN_NOW:
        return
    if decision.kind is TimingKind.BUNDLE_INTO:
        notification_schedule.cancel_topic(session, topic, "BUNDLED", now)
        return
    reason = decision.suppress_reason or "SUPPRESSED"
    if reason in notification_schedule.KEEPS_PENDING or (
        reason == "GATE_BUDGET" and not background
    ):
        return
    gate: DeliveryGate | None = None
    if reason.startswith("GATE_"):
        try:
            gate = DeliveryGate(reason.removeprefix("GATE_"))
        except ValueError:
            gate = None
    notification_schedule.cancel_topic(session, topic, reason, now, gate=gate)


def _due_rows(session: Session, rows: Sequence[ScheduledNotification]) -> dict[str, _Due]:
    """The due scheduled items as the gates read them: the decision that scheduled each, its
    candidate and need, and what the need cited then."""
    if not rows:
        return {}
    by_decision = {r.timing_decision_id: r for r in rows}
    found = session.execute(
        text(
            "SELECT t.id, c.id, n.id, n.need_type, n.due_at, c.score, n.evidence"
            " FROM timing_decisions t JOIN suggestion_candidates c ON c.id = t.candidate_id"
            " JOIN need_predictions n ON n.id = c.need_id WHERE t.id = ANY(:ids)"
        ),
        {"ids": list(by_decision)},
    ).all()
    out: dict[str, _Due] = {}
    for did, cid, nid, need_type, due_at, value, evidence in found:
        row = by_decision[did]
        cited = tuple(
            (str(e["kind"]), UUID(str(e["ref"])))
            for e in evidence or []
            if e.get("kind") in CITABLE
        )
        out[row.topic_key] = _Due(
            did, cid, nid, row.topic_key, row.state_hash, need_type, due_at, float(value), cited
        )
    return out


def _insight_room(session: Session, d: Delivery) -> bool:
    """Room for one more feed item in the rolling 24 hours (counted as the pass delivers)."""
    session.flush()
    today = session.scalar(
        select(func.count())
        .select_from(Suggestion)
        .where(Suggestion.delivered_at > d.now - timedelta(days=1))
    )
    return policy.insight_allowed(d.mode, int(today or 0))


def deliver(
    session: Session,
    *,
    user_id: UUID,
    now: datetime,
    detection: Detection = V0,
    timing: TimingVersion = "v0",
    generator: GeneratorVersion = "v0",
) -> str:
    """The background delivery pass (REQ-4.16-04, PERF-05): no session is open, so what is
    delivered waits in the insight feed, an interruption or a quiet item.

    Every need is generated, ranked and gated as in the app's pass, with the scheduled items
    that have come due **revalidated against the state they were scheduled in**
    (``REVALIDATE_AT_DELIVERY``) and every other gate run again (the budget's session limit
    aside: no session). Then the Timing Engine decides again at this moment: an item still due
    now is delivered (``deliver_now`` interrupts, ``in_app_only`` is a feed item); one whose
    moment moved (quiet hours, a busy event) is rescheduled; the rest are suppressed with their
    reason and their scheduled items cancelled. Run by the user's ``notification_delivery``
    job, which the schedule pulls forward to each pending item's time, and after a detection
    pass that changed a need. Only with timing and generator v1. Under the user's tenant."""
    if timing != "v1" or generator != "v1":
        return "pipeline_v0"
    user = session.get(User, user_id)
    if user is None or user.status != "active":
        return "no_user"
    _lock_pass(session, user_id)
    rows = notification_schedule.due(session, now)
    mode, timezone = _settings(session, user_id)
    d = Delivery(now=now, mode=mode, auth_session_id=NO_SESSION)
    config = generator_config()
    tconfig = timing_config()
    started = time.perf_counter()
    steps = Steps()
    with steps.step("detect"):
        v1 = (
            _V1Pass(session, detection, user_id=user_id, timezone=timezone, d=d)
            if detection.v1
            else None
        )
        packs = _packs(session, v1=v1, d=d, timezone=timezone, config=config)
    due = _due_rows(session, rows)
    if not packs and not rows:
        notification_schedule.follow_up(session, user_id=user_id, now=now)
        return "nothing_due"
    opt_in = timing_store.context(session, user_id, now).critical_opt_in
    with steps.step("gate"):
        gens, empty = _generated(
            session, packs, d=d, config=config, bands=Bands.of(tconfig), opt_in=opt_in, due=due
        )
    with steps.step("time"):
        timed = _time(
            session, gens, user_id=user_id, now=now, requested=False, evaluated=None, choose=False
        )
    shown: dict[str, UUID] = {}
    delivered: list[Suggestion] = []
    with steps.step("deliver"):
        for i, g in enumerate(gens):
            decision = timed.decisions[i]
            if g.status != "eligible" or decision.kind not in SHOWN_NOW:
                continue
            if not _insight_room(session, d):
                item = _timing_item(g, timed.candidate_ids[i], requested=False, evaluated=None)
                ctx = timing_store.context(session, user_id, now)
                timed.decisions[i] = suppressed(item, ctx, tconfig, policy.INSIGHT_BUDGET)
                continue
            s = _deliver_one(
                session,
                g,
                user_id=user_id,
                d=d,
                timezone=timezone,
                interrupt=decision.kind is TimingKind.DELIVER_NOW,
                shown=False,
            )
            shown[g.need.topic_key] = s.id
            delivered.append(s)
    version, run_config = suggestion_config(v1.config_version if v1 else None)
    run = record_run(
        session,
        RunSpec(
            run_id=uuid7(now),
            user_id=user_id,
            workflow="suggestion",
            trigger="system",
            config_version=version,
            config={**run_config, "generator": config.version},
            limits=LIMITS,
        ),
        status="succeeded",
        termination_reason="delivered" if delivered else "nothing_shown",
        steps=steps.items,
        usage=None,
        latency_ms=round((time.perf_counter() - started) * 1000, 3),
        trace={
            "generator": "v1",
            "background": True,
            "due": len(rows),
            "needs": dict(sorted(Counter(p.need.rule for p in packs).items())),
            "gate_failures": dict(
                sorted(
                    Counter(g.gate or "low_score" for g in gens if g.status != "eligible").items()
                )
            ),
            "delivered": len(delivered),
            "timing": _kinds(timed),
        },
        started_at=now,
        now=now,
    )
    for s in delivered:
        s.run_id = run.id
    _record_v1(
        session,
        gens,
        empty,
        run_id=run.id,
        user_id=user_id,
        chosen=None,
        delivered=None,
        now=now,
        need_ids=v1.record(session, run.id) if v1 else None,
        timed=timed,
        config=config,
        shown=shown,
    )
    _record_cancelled(session, _cancelled(due, gens), run_id=run.id, user_id=user_id, now=now)
    for row in rows:  # a due item with no decision left to revalidate
        if row.topic_key not in due:
            notification_schedule.cancel(
                session,
                row,
                notification_schedule.NEED_GONE,
                now,
                gate=DeliveryGate.REVALIDATE_AT_DELIVERY,
            )
    notification_schedule.follow_up(session, user_id=user_id, now=now)
    interrupts = sum(1 for s in delivered if _is_interrupt(session, s.id))
    return f"delivered_{len(delivered)}.interrupts_{interrupts}"


def _is_interrupt(session: Session, suggestion_id: UUID) -> bool:
    return bool(
        session.scalar(
            select(Notification.interrupt).where(Notification.suggestion_id == suggestion_id)
        )
    )


# --- Why and Why-not (REQ-4.10-04, -05) --------------------------------------------------------

COMPONENT_LABELS = {
    "evidence": "Evidence",
    "context": "Context",
    "relevance": "Relevance",
    "usefulness": "Usefulness",
    "actionability": "Actionability",
    "urgency": "Urgency",
    "impact": "Impact",
}


def why(session: Session, s: Suggestion, now: datetime) -> dict[str, Any]:
    """The Why of a card, from its stored score components and the top evidence behind each,
    with information-type labels (REQ-4.10-04). Generator v1 cards read their candidate's
    components and the evidence linked to each; MVP 1's cards their stored components, each
    with the card's first citation. Nothing here is generated text."""
    from autonoetic.answers.labels import labels

    cited = evidence_of(session, s.id)
    by_ref = {e.evidence_ref: e for e in cited}
    found = labels(session, [(e.evidence_kind, e.evidence_ref) for e in cited], now)
    candidate = session.get(SuggestionCandidate, s.candidate_id) if s.candidate_id else None
    components = dict(candidate.components if candidate else s.components)
    linked = (candidate.component_evidence if candidate else {}) or {}
    timing = None
    if candidate is not None:
        timing = candidate.timing_confidence
        if timing is None:
            timing = session.scalar(
                select(TimingDecision.timing_confidence).where(
                    TimingDecision.candidate_id == candidate.id
                )
            )
    out: list[dict[str, Any]] = []
    for name, weight in WEIGHTS.items():
        value = float(components.get(name, 0.0))
        refs = [UUID(str(r)) for r in linked.get(name, [])] or [e.evidence_ref for e in cited[:1]]
        top = []
        for ref in refs:
            e = by_ref.get(ref)
            if e is None:
                continue
            label = found.get((e.evidence_kind, e.evidence_ref))
            top.append(
                {
                    "label": e.label,
                    "evidence_kind": e.evidence_kind,
                    "evidence_ref": e.evidence_ref,
                    "info_type": label.info_type if label else None,
                    "markers": list(label.markers) if label else [],
                }
            )
            break
        out.append(
            {
                "name": name,
                "label": COMPONENT_LABELS[name],
                "weight": weight,
                "value": round(value, 4),
                "contribution": round(weight * value, 4),
                "evidence": top,
            }
        )
    out.sort(key=lambda c: (-c["contribution"], c["name"]))
    return {
        "score": s.score,
        "components": out,
        "need_confidence": candidate.need_confidence if candidate else None,
        "timing_confidence": timing,
        "duplicate_risk": candidate.duplicate_risk if candidate else None,
        "action_safety_confidence": candidate.action_safety_confidence if candidate else None,
        "delivery_band": s.delivery_band,
    }


def why_not(session: Session, s: Suggestion) -> dict[str, Any] | None:
    """The runner-up and the recorded component differences it lost by (REQ-4.10-05); None
    when there is none, or once the card was withdrawn. Never free text: the runner-up's title
    is its stored field, filled from the same evidence package."""
    if s.candidate_id is None or s.status == "withdrawn":
        return None
    winner = session.get(SuggestionCandidate, s.candidate_id)
    if winner is None:
        return None
    runner = session.scalars(
        select(SuggestionCandidate)
        .where(SuggestionCandidate.runner_up_of == winner.id)
        .order_by(SuggestionCandidate.rank)
        .limit(1)
    ).first()
    if runner is None or runner.redacted_at is not None:
        return None
    title = next((f["text"] for f in runner.fields if f.get("name") == "title"), None)
    factors = sorted(runner.losing_factors.items(), key=lambda kv: (-float(kv[1]), kv[0]))
    return {
        "candidate_type": runner.candidate_type,
        "action_affordance": runner.action_affordance,
        "score": runner.score,
        "title": title,
        "losing_factors": [{"factor": k, "difference": float(v)} for k, v in factors],
    }


def _reenter_v1(
    session: Session,
    due: "list[Reentry]",
    packs: list[Packed],
    *,
    v1: "_V1Pass | None",
    user_id: UUID,
    look: Delivery,
    steps: Steps,
    started: float,
) -> str:
    """Re-entry with generator v1: the needs the ended snoozes held back get their candidates
    again and are gated with every gate but the session budget; a snoozed card is revalidated
    against the state it was snoozed in (REVALIDATE_AT_DELIVERY). Then the timing stage."""
    now = look.now
    config = generator_config()
    key_of: dict[str, str] = {}
    matched: list[Packed] = []
    for r in due:
        for p in packs:
            if _matches(p.need, r) and p.need.topic_key not in key_of:
                key_of[p.need.topic_key] = r.key
                matched.append(p)
    if not matched:
        return "no_need"
    held: dict[str, Scheduled] = {}
    for topic, key in key_of.items():
        if key.startswith("suggestion:"):
            card = session.get(Suggestion, UUID(key.split(":", 1)[1]))
            if card is not None:
                cited = tuple(
                    (e.evidence_kind, e.evidence_ref) for e in evidence_of(session, card.id)
                )
                held[topic] = Scheduled(card.state_hash, cited)
    d = Delivery(now=now, mode=look.mode, auth_session_id=NO_SESSION)
    gates = tuple(g for g in UNSCHEDULED_GATES if g is not DeliveryGate.BUDGET)
    opt_in = timing_store.context(session, user_id, now).critical_opt_in
    with steps.step("gate"):
        gens, empty = _generated(
            session,
            matched,
            d=d,
            config=config,
            bands=Bands.of(timing_config()),
            opt_in=opt_in,
            due={},
            gates=gates,
            held=held,
        )
    with steps.step("time"):
        timed = _time(
            session,
            gens,
            user_id=user_id,
            now=now,
            requested=False,
            evaluated=None,
            choose=False,
            reentry_keys=[key_of[g.need.topic_key] for g in gens],
        )
    version, run_config = suggestion_config(v1.config_version if v1 else None)
    run = record_run(
        session,
        RunSpec(
            run_id=uuid7(now),
            user_id=user_id,
            workflow="suggestion",
            trigger="system",
            config_version=version,
            config={**run_config, "generator": config.version},
            limits=LIMITS,
        ),
        status="succeeded",
        termination_reason="snooze_reentry",
        steps=steps.items,
        usage=None,
        latency_ms=round((time.perf_counter() - started) * 1000, 3),
        trace={
            "generator": "v1",
            "reentries": sorted(set(key_of.values())),
            "needs": dict(sorted(Counter(p.need.rule for p in matched).items())),
            "gate_failures": dict(sorted(Counter(g.gate for g in gens if g.gate).items())),
            "timing": _kinds(timed),
        },
        started_at=now,
        now=now,
    )
    _record_v1(
        session,
        gens,
        [],
        run_id=run.id,
        user_id=user_id,
        chosen=None,
        delivered=None,
        now=now,
        need_ids=v1.record(session, run.id) if v1 else None,
        timed=timed,
        config=config,
    )
    return f"reentered:{len(gens)}"
