"""The notification modes' budgets as pure rules (REQ-4.16-02, -03; SAFE-09).

Pure: every function reads only its arguments, so the delivery pass (``suggestions.service``),
the BUDGET gate and the evaluation (``autonoetic_eval.mvp3.product_notifications``) apply the
same rules.

* :func:`score_allowed`: Minimal shows only what scores P ≥ 0.65 (and never interrupts); Off
  shows nothing.
* :func:`insight_allowed`: new feed items per rolling 24 hours (Balanced 10, Minimal 5, High
  15). An item past the cap is not delivered at all.
* :func:`admit`: may this delivery **interrupt**, at the moment it reaches the user? Not in a
  mode that never interrupts, not a second time on one topic within 24 hours unless the state
  materially changed (a new state hash), and not past the local day's interruption budget.
  An interruption refused here becomes a feed item: "excess items become feed items".

Quiet hours are a timing rule (``timing.engine``, REQ-4.16-03): an interruption that would fall
in them is rescheduled to their end, or, with no slot left before its latest useful time,
converted to a feed item. At delivery the Timing Engine runs again, so an item whose slot has
moved into quiet hours (the user changed them) is handled the same way.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

from autonoetic.notifications.config import NotificationConfig, default_config

# Reason codes (upper snake case), recorded with the feed item.
MODE_IN_APP_ONLY = "MODE_IN_APP_ONLY"
SAME_TOPIC = "SAME_TOPIC_WITHIN_24H"
INTERRUPTION_BUDGET = "INTERRUPTION_BUDGET"
INSIGHT_BUDGET = "INSIGHT_BUDGET"
MINIMAL_LOW_SCORE = "MODE_MINIMAL_LOW_SCORE"
STATE_MATERIALLY_CHANGED = "STATE_MATERIALLY_CHANGED"


@dataclass(frozen=True)
class Interruption:
    """An interruption already delivered (or, in the evaluation, one already scheduled)."""

    topic_key: str
    state_hash: str | None
    at: datetime


@dataclass(frozen=True)
class Admission:
    interrupt: bool
    reasons: tuple[str, ...] = ()


def score_allowed(mode: str, p_score: float, config: NotificationConfig | None = None) -> bool:
    """Does the mode show a candidate with this score at all?"""
    return p_score >= (config or default_config()).budget(mode).min_score


def insight_allowed(
    mode: str, delivered_last_24h: int, config: NotificationConfig | None = None
) -> bool:
    """Is there room for one more feed item in the rolling 24 hours?"""
    return delivered_last_24h < (config or default_config()).budget(mode).insights_per_day


def admit(
    *,
    topic_key: str,
    state_hash: str | None,
    at: datetime,
    mode: str,
    timezone: str,
    history: Sequence[Interruption],
    config: NotificationConfig | None = None,
) -> Admission:
    """May a delivery at ``at`` interrupt? ``history``: the interruptions before it."""
    chosen = config or default_config()
    budget = chosen.budget(mode)
    if budget.interruptions_per_day == 0:
        return Admission(False, (MODE_IN_APP_ONLY,))
    earlier = [h for h in history if h.at <= at]
    reasons: list[str] = []
    same = [h for h in earlier if h.topic_key == topic_key and at - h.at < chosen.same_topic]
    if same:
        if state_hash is None or any(h.state_hash in (None, state_hash) for h in same):
            return Admission(False, (SAME_TOPIC,))
        reasons.append(STATE_MATERIALLY_CHANGED)
    zone = ZoneInfo(timezone)
    day = at.astimezone(zone).date()
    used = sum(1 for h in earlier if h.at.astimezone(zone).date() == day)
    if used >= budget.interruptions_per_day:
        return Admission(False, (INTERRUPTION_BUDGET,))
    return Admission(True, tuple(reasons))
