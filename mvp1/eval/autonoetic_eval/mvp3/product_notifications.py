"""The product's Notification service v1 (M3-13, on ``main``) on the Timing Engine's records.

The service's budget rules are pure (``autonoetic.notifications.policy``), so the replay runs
them with no database: after the Timing Engine decides a case (``product_timing``), the
delivery the notification service would make is applied at the moment it reaches the user:

* an interruption (``deliver_now``, or ``schedule_at`` at its slot) is **admitted** by the
  mode's rules: none in a mode that never interrupts, one per topic in 24 hours unless the
  state materially changed (here: the need's due time moved, the gold's ``valid_until``), and
  at most the mode's interruptions in the local day. One refused becomes a feed item
  (``in_app_only`` with the refusal's reason), as the product writes it;
* Minimal shows only what scores P ≥ 0.65 (``score_allowed``); anything shown that is past the
  mode's feed items in the rolling 24 hours is suppressed (``INSIGHT_BUDGET``).

What the replay cannot do is wait: a ``schedule_at`` is admitted when the case is asked, with
the stream so far (which holds the earlier cases' scheduled slots too), not re-run at its slot
with the cases that come between (the product re-runs every gate and the Timing Engine at the
slot). So E20 here is the policy's burden on the Timing Engine's decisions, and the delivery
pass's revalidation is measured on the database (``tests/integration/test_notifications_v1``).
Counterfactual cases are variants off the main timeline: decided, never counted.
"""

import json
from datetime import datetime, timedelta

from autonoetic.notifications import policy
from autonoetic.notifications.config import NotificationConfig, default_config
from autonoetic_contracts.notifications import DeliveryLevel

from autonoetic_eval.mvp3.product_timing import ProductTimingSystem, band_score
from autonoetic_eval.mvp3.records import INTERRUPTING, Row, topic_of
from autonoetic_eval.mvp3.replay import ReplayContext
from autonoetic_eval.mvp3.world import Mvp3World, at
from autonoetic_eval.scorers import timing

SHOWN = frozenset({"deliver_now", "schedule_at", "in_app_only"})
DAY = timedelta(days=1)


def state_of(row: Row) -> str:
    """The need's state for the same-topic rule: its type and due time."""
    need = row["need"]
    return json.dumps([need.get("type"), need.get("valid_until")], separators=(",", ":"))


class ProductNotificationSystem(ProductTimingSystem):
    """Condition D's records with the Timing Engine's decisions delivered by the product's
    notification policy (mode budgets, same topic, insight cap)."""

    def __init__(self, world: Mvp3World, notifications: NotificationConfig | None = None) -> None:
        super().__init__(world)
        self.notifications = notifications or default_config()
        self.name = "product:notifications-v1+timing-v1"
        self.states: dict[str, str] = {}  # case → the state it interrupted with
        self.shown: list[datetime] = []  # feed items delivered so far (main timeline)

    def history(self, context: ReplayContext) -> list[policy.Interruption]:
        return [
            policy.Interruption(str(i["topic"]), self.states.get(str(i["case_id"])), at(i["at"]))
            for i in context.stream
        ]

    def case(self, row: Row, now: datetime, context: ReplayContext) -> Row:
        record = super().case(row, now, context)
        decided = record.get("timing") or {}
        kind = decided.get("kind")
        if kind not in SHOWN:
            return record
        moment = timing.delivered_at(row, record) or now
        mode = self.world.mode_at(moment)
        main = not row.get("counterfactual_of")
        level = decided.get("level")
        score = 0.0 if level is None else self.score_of(level)
        reasons: list[str] = []
        if not policy.score_allowed(mode, score, self.notifications):
            return self.suppress(record, policy.MINIMAL_LOW_SCORE)
        recent = sum(1 for t in self.shown if moment - DAY < t <= moment)
        if not policy.insight_allowed(mode, recent, self.notifications):
            return self.suppress(record, policy.INSIGHT_BUDGET)
        if kind in INTERRUPTING:
            admission = policy.admit(
                topic_key=topic_of(row["subject"]),
                state_hash=state_of(row),
                at=moment,
                mode=mode,
                timezone=self.world.timezone,
                history=self.history(context),
                config=self.notifications,
            )
            reasons = list(admission.reasons)
            if admission.interrupt:
                if main:
                    self.states[row["case_id"]] = state_of(row)
            else:
                record["timing"] = {**decided, "kind": "in_app_only", "at": None}
                moment = now
        record["timing"]["reason_codes"] = [*decided.get("reason_codes", []), *reasons]
        record["notification"] = {"at": moment.isoformat(), "mode": mode, "reasons": reasons}
        if main:
            self.shown.append(moment)
        return record

    def score_of(self, level: str) -> float:
        return band_score(self.config, level if level != DeliveryLevel.SILENT.value else "normal")

    @staticmethod
    def suppress(record: Row, reason: str) -> Row:
        decided = record["timing"]
        record["timing"] = {
            **decided,
            "kind": "suppress",
            "at": None,
            "level": DeliveryLevel.SILENT.value,
            "reason_codes": [*decided.get("reason_codes", []), reason],
            "suppress_reason": reason,
        }
        record["notification"] = {"suppressed": reason}
        return record


__all__ = ["ProductNotificationSystem", "state_of"]
