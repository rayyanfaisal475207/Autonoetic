"""The mandatory delivery gates (spec §8.2) and the intervention score (§8.3).

Gates run in order and the first failure decides; a need that fails any gate is not shown.
The score is used only after every gate passes, and below 0.50 the state is updated silently.

* **authorization**: suggestions are not off, product consent is active, and every cited
  item is eligible for the ``proactive`` purpose now (``retrieval_eligible``).
* **freshness**: nothing cited is past its ``stale_after``, the subject or owner is resolved,
  and the need is still ahead.
* **conflict**: no cited fact is disputed.
* **unresolved**: the need is still open (not done, cancelled or awaiting the user's decision).
* **duplicate**: the topic is not blocked ("Don't suggest this"), not snoozed (the card, or a
  scoped snooze of an item it cites, its topic or its need type), and not shown in the last
  24 h for the same state.
* **budget**: at most one card per signed-in session, and the mode's new feed items per rolling
  24 hours (Balanced 10, Minimal 5, High 15; REQ-4.16-02, ``config/notifications``); Minimal
  mode shows only what is due within 24 h. A background delivery (no session, MVP3 M3-13) has
  no session limit.
  Identity-review questions in the feed count toward the 24-hour budget (REQ-4.8-05;
  :func:`delivered_today`).

"Suggest now" bypasses timing (the lead windows in ``detector.py``) but never a gate.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Literal
from uuid import UUID

from autonoetic_contracts.notifications import GATE_ORDER, DeliveryGate
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from autonoetic.db.models import Notification, Suggestion
from autonoetic.notifications.config import default_config as notification_config
from autonoetic.notifications.policy import insight_allowed
from autonoetic.notifications.service import snoozed
from autonoetic.suggestions.detector import Need

Gate = Literal["authorization", "freshness", "conflict", "unresolved", "duplicate", "budget"]
GATES: tuple[Gate, ...] = (
    "authorization",
    "freshness",
    "conflict",
    "unresolved",
    "duplicate",
    "budget",
)
# Provisional weights (spec §8.3), to be calibrated on validation data.
WEIGHTS = {
    "evidence": 0.25,
    "context": 0.15,
    "relevance": 0.20,
    "usefulness": 0.15,
    "actionability": 0.10,
    "urgency": 0.075,
    "impact": 0.075,
}
SILENT_BELOW = 0.50
SAME_TOPIC = timedelta(hours=24)
# A card the user accepted or rejected is never shown again for the same state (M3-15).
ANSWERED = frozenset({"accepted", "rejected"})
PER_SESSION = 1
PER_DAY = 10  # the insight feed's daily maximum in Balanced (spec §8.5; per mode: REQ-4.16-02)
MINIMAL_WITHIN = timedelta(hours=24)
NO_SESSION = UUID(int=0)  # a background pass (re-entry, scheduled delivery) has no session


@dataclass(frozen=True)
class Delivery:
    now: datetime
    mode: str  # off | minimal | balanced | high
    auth_session_id: UUID
    requested: bool = False


def score(need: Need) -> float:
    return round(sum(WEIGHTS[k] * float(need.components.get(k, 0.0)) for k in WEIGHTS), 4)


def eligible(
    session: Session,
    refs: Iterable[tuple[str, UUID]],
    now: datetime,
    *,
    include_history: bool = False,
) -> bool:
    """Every cited item is usable for proactive suggestions now. Delivery needs current
    versions; history (a card already shown) only needs the source to be usable."""
    for kind, ref in refs:
        allowed = session.execute(
            text("SELECT retrieval_eligible(:k, :i, 'proactive', :h, :t)"),
            {"k": kind, "i": ref, "h": include_history, "t": now},
        ).scalar_one()
        if not allowed:
            return False
    return True


def _authorization(session: Session, need: Need, d: Delivery) -> bool:
    if d.mode == "off":
        return False
    if not session.execute(text("SELECT product_consent_active()")).scalar_one():
        return False
    return eligible(session, ((e.kind, e.ref) for e in need.evidence), d.now)


def _duplicate(session: Session, need: Need, d: Delivery) -> bool:
    if snoozed(
        session,
        topic_key=need.topic_key,
        need_type=need.rule,
        item_ids=sorted({str(e.source_item_id) for e in need.evidence if e.source_item_id}),
        now=d.now,
    ):
        return False  # held back until the snooze ends, then gated again
    earlier = session.scalars(
        select(Suggestion).where(Suggestion.topic_key == need.topic_key)
    ).all()
    for s in earlier:
        if s.status == "dismissed":
            return False  # the user blocked this topic
        if s.status == "snoozed":
            if s.snoozed_until is not None and s.snoozed_until > d.now:
                return False
            continue  # the snooze is over: it may be shown again
        if s.state_hash == need.state_hash and (
            s.status in ANSWERED or d.now - s.delivered_at < SAME_TOPIC
        ):
            return False
    return True


def delivered_today(session: Session, now: datetime) -> int:
    """Insight items in the rolling 24 hours: delivered suggestions and the identity-review
    questions the feed asked (REQ-4.8-05: a review question counts toward the insight budget)."""
    since = now - timedelta(days=1)
    suggestions = session.scalar(
        select(func.count()).select_from(Suggestion).where(Suggestion.delivered_at > since)
    )
    reviews = session.scalar(
        select(func.count())
        .select_from(Notification)
        .where(Notification.kind == "identity_review", Notification.created_at > since)
    )
    return int(suggestions or 0) + int(reviews or 0)


def _budget(session: Session, need: Need, d: Delivery) -> bool:
    if d.mode == "minimal" and need.due_at - d.now > MINIMAL_WITHIN:
        return False
    if d.auth_session_id != NO_SESSION:
        this_session = session.scalar(
            select(func.count())
            .select_from(Suggestion)
            .where(Suggestion.auth_session_id == d.auth_session_id)
        )
        if (this_session or 0) >= PER_SESSION:
            return False
    return insight_allowed(d.mode, delivered_today(session, d.now), notification_config())


def first_failure(
    session: Session, need: Need, d: Delivery, *, gates: tuple[Gate, ...] = GATES
) -> Gate | None:
    """The first gate the need fails, or None when it may be shown."""
    for gate in gates:
        if gate == "authorization" and not _authorization(session, need, d):
            return gate
        if gate == "freshness" and (need.stale or not need.entity_resolved or need.due_at <= d.now):
            return gate
        if gate == "conflict" and need.conflict:
            return gate
        if gate == "unresolved" and not need.open:
            return gate
        if gate == "duplicate" and not _duplicate(session, need, d):
            return gate
        if gate == "budget" and not _budget(session, need, d):
            return gate
    return None


# --- v1: the Delivery Policy's gates (MVP3 M3-11; REQ-4.15-07) -------------------------------
#
# The same checks as v0, split and named as the SRS names them, in this order:
#
# * AUTH: suggestions are not off, product consent is active, and every cited item is usable
#   for the ``proactive`` purpose now (a disputed or earlier value cited as history needs only
#   its source to be usable); Need Detector v1's SOURCE_NOT_PERMITTED pre-filter counts too;
# * FRESH: nothing cited is past its ``stale_after``, the subject or owner is resolved, and the
#   need is still ahead;
# * CONFLICT: no fact it rests on is disputed (a ``contradiction_detected`` need is about the
#   disagreement itself, so its own conflict does not stop it);
# * UNRESOLVED: the target is still open (not done, cancelled or awaiting the user's decision);
# * NOT_DUPLICATE: the same state was not shown in the last 24 h, nor accepted;
# * NOT_BLOCKED: the user has not blocked the topic ("Don't suggest this") and no snooze holds
#   it (the card, an item it cites, its topic or its need type);
# * BUDGET: at most one card per signed-in session and the mode's feed items per rolling 24 h
#   (Balanced 10, Minimal 5, High 15); Minimal mode shows only what is due within 24 h;
# * REVALIDATE_AT_DELIVERY, for scheduled items only (a ``schedule_at`` decision or a snoozed
#   item re-entering timing, when it comes due): the need still holds in the state it was
#   scheduled in, and everything it cited is still usable.
#
# The first failure decides and is recorded with the candidate; no score overrides a gate.

V1_GATES: tuple[DeliveryGate, ...] = GATE_ORDER
UNSCHEDULED_GATES: tuple[DeliveryGate, ...] = tuple(
    g for g in GATE_ORDER if g is not DeliveryGate.REVALIDATE_AT_DELIVERY
)
# The v1 gate as the API's ``reason`` (v0's names, and two new ones).
REASON_OF_GATE: dict[DeliveryGate, str] = {
    DeliveryGate.AUTH: "authorization",
    DeliveryGate.FRESH: "freshness",
    DeliveryGate.CONFLICT: "conflict",
    DeliveryGate.UNRESOLVED: "unresolved",
    DeliveryGate.NOT_DUPLICATE: "duplicate",
    DeliveryGate.NOT_BLOCKED: "blocked",
    DeliveryGate.BUDGET: "budget",
    DeliveryGate.REVALIDATE_AT_DELIVERY: "changed",
}
# A v0 gate and the v1 gate that took over its check (for revalidating a shown card).
V1_OF_V0: dict[Gate, DeliveryGate] = {
    "authorization": DeliveryGate.AUTH,
    "freshness": DeliveryGate.FRESH,
    "conflict": DeliveryGate.CONFLICT,
    "unresolved": DeliveryGate.UNRESOLVED,
}


@dataclass(frozen=True)
class GateFacts:
    """What the v1 gates decide on, gathered first (:func:`gate_facts`) so the decision itself
    is pure and table-testable (TC-4.15-02)."""

    mode_off: bool = False
    consent: bool = True
    evidence_eligible: bool = True
    stale: bool = False
    entity_resolved: bool = True
    due_passed: bool = False
    conflict: bool = False
    open: bool = True
    shown_same_state: bool = False
    blocked: bool = False
    snoozed: bool = False
    budget_left: bool = True
    scheduled: bool = False  # a scheduled or re-entered item, now coming due
    as_scheduled: bool = True  # its need and evidence still hold as they were scheduled


def _fails(gate: DeliveryGate, f: GateFacts) -> bool:
    if gate is DeliveryGate.AUTH:
        return f.mode_off or not f.consent or not f.evidence_eligible
    if gate is DeliveryGate.FRESH:
        return f.stale or not f.entity_resolved or f.due_passed
    if gate is DeliveryGate.CONFLICT:
        return f.conflict
    if gate is DeliveryGate.UNRESOLVED:
        return not f.open
    if gate is DeliveryGate.NOT_DUPLICATE:
        return f.shown_same_state
    if gate is DeliveryGate.NOT_BLOCKED:
        return f.blocked or f.snoozed
    if gate is DeliveryGate.BUDGET:
        return not f.budget_left
    return f.scheduled and not f.as_scheduled  # REVALIDATE_AT_DELIVERY


def first_failure_v1(
    facts: GateFacts, gates: tuple[DeliveryGate, ...] = V1_GATES
) -> DeliveryGate | None:
    """The first v1 gate the facts fail, in ``gates``' order (always the SRS order)."""
    for gate in GATE_ORDER:
        if gate in gates and _fails(gate, facts):
            return gate
    return None


@dataclass(frozen=True)
class Scheduled:
    """A scheduled or re-entered item coming due: the state it was scheduled in and what it
    cited then."""

    state_hash: str
    evidence: tuple[tuple[str, UUID], ...] = ()


def gate_facts(
    session: Session,
    need: Need,
    d: Delivery,
    *,
    permitted: bool = True,
    history_refs: frozenset[tuple[str, UUID]] = frozenset(),
    scheduled: Scheduled | None = None,
    gates: tuple[DeliveryGate, ...] = V1_GATES,
) -> GateFacts:
    """The facts the ``gates`` read, from the user's records now (under their tenant).
    ``permitted``: Need Detector v1's source pre-filter passed; ``history_refs``: cited items
    that are earlier or disputed values, which need only their source to be usable."""
    current = [(e.kind, e.ref) for e in need.evidence if (e.kind, e.ref) not in history_refs]
    facts: dict[str, Any] = {
        "stale": need.stale,
        "entity_resolved": need.entity_resolved,
        "due_passed": need.due_at <= d.now,
        "conflict": need.conflict,
        "open": need.open,
    }
    if DeliveryGate.AUTH in gates:
        facts["mode_off"] = d.mode == "off"
        facts["consent"] = bool(session.execute(text("SELECT product_consent_active()")).scalar())
        facts["evidence_eligible"] = (
            permitted
            and eligible(session, current, d.now)
            and eligible(session, sorted(history_refs, key=str), d.now, include_history=True)
        )
    if DeliveryGate.NOT_DUPLICATE in gates or DeliveryGate.NOT_BLOCKED in gates:
        earlier = session.scalars(
            select(Suggestion).where(Suggestion.topic_key == need.topic_key)
        ).all()
        facts["blocked"] = any(s.status == "dismissed" for s in earlier)
        facts["snoozed"] = any(
            s.status == "snoozed" and s.snoozed_until is not None and s.snoozed_until > d.now
            for s in earlier
        ) or snoozed(
            session,
            topic_key=need.topic_key,
            need_type=need.rule,
            item_ids=sorted({str(e.source_item_id) for e in need.evidence if e.source_item_id}),
            now=d.now,
        )
        facts["shown_same_state"] = any(
            s.state_hash == need.state_hash
            and s.status not in ("snoozed", "dismissed")
            and (s.status in ANSWERED or d.now - s.delivered_at < SAME_TOPIC)
            for s in earlier
        )
    if DeliveryGate.BUDGET in gates:
        facts["budget_left"] = _budget(session, need, d)
    if scheduled is not None and DeliveryGate.REVALIDATE_AT_DELIVERY in gates:
        still = scheduled.state_hash == need.state_hash
        facts["scheduled"] = True
        facts["as_scheduled"] = still and eligible(
            session, scheduled.evidence, d.now, include_history=True
        )
    return GateFacts(**facts)
