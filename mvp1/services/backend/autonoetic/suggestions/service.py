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
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any
from uuid import UUID

from autonoetic_contracts.events import EventEnvelope, EventType
from autonoetic_contracts.ids import uuid7
from autonoetic_contracts.proactive import TimingDecision as TimingRecord
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from autonoetic.db.models import (
    NeedPrediction,
    Snooze,
    Suggestion,
    SuggestionCandidate,
    SuggestionEvidence,
    TimingDecision,
    User,
    UserProfile,
)
from autonoetic.db.outbox import add_event
from autonoetic.notifications.service import forget_item, notify, withdraw_for
from autonoetic.runs.config import config_version, register
from autonoetic.runs.record import RunSpec, Steps, record_run
from autonoetic.suggestions.detector import HORIZON, LEAD, RULES, V0, Detection, Need, detect
from autonoetic.suggestions.gates import (
    GATES,
    MINIMAL_WITHIN,
    PER_DAY,
    PER_SESSION,
    SAME_TOPIC,
    SILENT_BELOW,
    WEIGHTS,
    Delivery,
    Gate,
    eligible,
    first_failure,
    score,
)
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

NO_SESSION = UUID(int=0)  # a re-entry pass belongs to no signed-in session
LOWER_RANK = "LOWER_RANK"
BELOW_INSIGHT_BAND = "BELOW_INSIGHT_BAND"

WITHDRAWN_TEXT = {
    "evidence_deleted": "A source it cited was deleted.",
    "evidence_unavailable": "A source it cited can no longer be used.",
    "out_of_date": "Its evidence may be out of date.",
    "conflict": "Its sources now disagree.",
    "resolved": "What it was about is no longer open.",
    "changed": "What it was about has changed.",
}
REVALIDATE: tuple[Gate, ...] = ("authorization", "freshness", "conflict", "unresolved")
# At a snooze's end the item is gated again, without the signed-in session's one-card budget
# (there is no session); the timing stage then applies the interruption budget.
REENTRY_GATES: tuple[Gate, ...] = (*REVALIDATE, "duplicate")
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


@dataclass(frozen=True)
class Decision:
    suggestion: Suggestion | None
    reason: str  # shown | off | budget | nothing_due | <gate> | low_score | timing


@dataclass(frozen=True)
class _Timed:
    """The timing stage (v1) of one pass: a decision per gated need, in the same order."""

    candidate_ids: list[UUID]
    decisions: list[TimingRecord]
    chosen: Gated | None  # the need whose card is shown now
    config: TimingConfig
    reentry_keys: list[str | None]


def _timing_item(
    g: Gated,
    candidate_id: UUID,
    *,
    requested: bool,
    evaluated: "dict[str, Evaluated] | None",
    extra: tuple[str, ...] = (),
) -> TimingItem:
    ev = evaluated.get(g.need.topic_key) if evaluated is not None else None
    return TimingItem(
        candidate_id=candidate_id,
        need_type=g.need.rule,
        due_at=g.need.due_at,
        p_score=g.value,
        urgency=float(g.need.components.get("urgency", 0.0)),
        impact=float(g.need.components.get("impact", 0.0)),
        need_confidence=ev.scored.need_confidence if ev is not None else 1.0,
        check_in_only=ev.finding.check_in_only if ev is not None else False,
        requested=requested,
        extra_reasons=extra,
    )


def _time(
    session: Session,
    gated: Sequence[Gated],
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
    ids = [uuid7(now) for _ in gated]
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
        else:
            decisions.append(decide(item, ctx, config))
    chosen: Gated | None = None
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
    _set_status(session, s, "withdrawn", now, reason)
    withdraw_for(session, s.id, s.body, now)  # the feed item goes the same way


def _find(session: Session, s: Suggestion, now: datetime, timezone: str) -> Need | None:
    for need in detect(session, now, timezone, requested=True):
        if need.topic_key == s.topic_key:
            return need
    return None


def revalidate(session: Session, s: Suggestion, now: datetime, timezone: str, mode: str) -> bool:
    """True if the shown card still holds; otherwise it is expired or withdrawn here."""
    if s.status != "shown":
        return False
    if s.due_at <= now:
        _set_status(session, s, "expired", now)
        return False
    need = _find(session, s, now, timezone)
    if need is None:
        withdraw(session, s, "resolved", now)
        return False
    gate = first_failure(session, need, Delivery(now, mode, s.auth_session_id), gates=REVALIDATE)
    if gate is not None:
        withdraw(session, s, FAILURE_REASON[gate], now)
        return False
    if need.state_hash != s.state_hash:
        withdraw(session, s, "changed", now)
        return False
    return True


def _deliver(
    session: Session, need: Need, *, user_id: UUID, d: Delivery, value: float
) -> Suggestion:
    s = Suggestion(
        id=uuid7(d.now),
        user_id=user_id,
        auth_session_id=d.auth_session_id,
        rule=need.rule,
        topic_key=need.topic_key,
        state_hash=need.state_hash,
        title=need.title[:300],
        body=need.body[:1000],
        why_now=need.why_now[:300],
        action_label=need.action_label,
        action_href=need.action_href,
        score=value,
        components={k: round(v, 4) for k, v in need.components.items()},
        requested=d.requested,
        status="shown",
        status_reason=None,
        due_at=need.due_at,
        snoozed_until=None,
        delivered_at=d.now,
        updated_at=d.now,
        row_version=1,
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
    notify(session, s, d.now)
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
) -> Decision:
    """The card for this session: the one already shown (revalidated), or a new one."""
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


def reenter(session: Session, *, user_id: UUID, now: datetime, detection: Detection = V0) -> str:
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
        needs = v1.cards if v1 else detect(session, now, timezone, requested=True)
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
    chosen: Gated | None,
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
    """accept, snooze (default 24 h) or dismiss ("Don't suggest this": the topic is blocked).
    Dismissing because there are too many suggestions also switches to Minimal mode."""
    if s.status in ("withdrawn", "expired"):
        raise SuggestionClosedError(str(s.id))
    result: dict[str, object] = {}
    if outcome == "accept":
        _set_status(session, s, "accepted", now)
    elif outcome == "snooze":
        s.snoozed_until = now + timedelta(hours=snooze_hours or 24)
        _set_status(session, s, "snoozed", now)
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
    # Stage records keep only IDs, but no record may still point at a deleted item.
    session.execute(
        update(NeedPrediction)
        .where(_cites_item(item_id))
        .values(
            evidence=[], status="withdrawn", closed_at=func.coalesce(NeedPrediction.closed_at, now)
        )
    )
    forget_item(session, item_id)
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
    return int(cited or 0) + int(needs or 0) + int(snoozes or 0)
