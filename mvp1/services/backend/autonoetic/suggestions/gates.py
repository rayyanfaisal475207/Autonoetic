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
* **budget**: at most one card per signed-in session and ten per day; Minimal mode shows only
  what is due within 24 h.

"Suggest now" bypasses timing (the lead windows in ``detector.py``) but never a gate.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal
from uuid import UUID

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from autonoetic.db.models import Suggestion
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
PER_SESSION = 1
PER_DAY = 10  # the insight feed's daily maximum (spec §8.5)
MINIMAL_WITHIN = timedelta(hours=24)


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
            s.status == "accepted" or d.now - s.delivered_at < SAME_TOPIC
        ):
            return False
    return True


def _budget(session: Session, need: Need, d: Delivery) -> bool:
    if d.mode == "minimal" and need.due_at - d.now > MINIMAL_WITHIN:
        return False
    this_session = session.scalar(
        select(func.count())
        .select_from(Suggestion)
        .where(Suggestion.auth_session_id == d.auth_session_id)
    )
    if (this_session or 0) >= PER_SESSION:
        return False
    today = session.scalar(
        select(func.count())
        .select_from(Suggestion)
        .where(Suggestion.delivered_at > d.now - timedelta(days=1))
    )
    return (today or 0) < PER_DAY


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
