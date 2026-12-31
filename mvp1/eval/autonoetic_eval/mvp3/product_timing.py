"""The product's Timing Engine (M3-12, on ``main``) on gold upstream records.

The stages are separate so each can be scored on its own (REQ-4.15-17). The Timing Engine is
pure (``autonoetic.timing.engine.decide``), so the replay can run it with no database and no
model. Its upstream is not built yet (the generator and ranker are M3-11, the gates' MVP 3
version too), so this system feeds it the **gold upstream**: the gold's need, the gold's
delivery band as the candidate's score, and the gold's gate. What it measures is the timing
stage alone: given the right need and band, does it pick the right moment?

* a case without a need, or one the gold stops at a gate before timing (``AUTH``,
  ``NOT_DUPLICATE``, ``NOT_BLOCKED``), is recorded as the engine's ``suppress`` with that reason
  (``timing.engine.suppressed``), as the pipeline records every stopped candidate;
* any other case goes to ``decide``: the need type, its due time (the gold's ``valid_until``),
  a score in the middle of the gold level's band (``timing-v1.yaml``), and the user's state at
  the trigger, read from the world: the mode in force, quiet hours, the busy calendar blocks as
  the calendar shows them then, and the interruptions so far (the world's own earlier pushed
  suggestions and this replay's stream, for the daily budget).

Need and suggestion records are the gold's (they are not this system's to score), so only E18,
E20 and the timing dimensions of E14 are product numbers here.
"""

import uuid
from datetime import datetime
from functools import cached_property

from autonoetic.timing.config import TimingConfig, default_config
from autonoetic.timing.engine import TimingContext, TimingItem, decide, level_of, suppressed
from autonoetic.timing.windows import Busy, QuietHours
from autonoetic_contracts.notifications import DeliveryLevel, NotificationMode

from autonoetic_eval.mvp3 import adapters, conditions
from autonoetic_eval.mvp3.records import Row
from autonoetic_eval.mvp3.replay import ReferenceSystem, ReplayContext
from autonoetic_eval.mvp3.world import Mvp3World, at

UPSTREAM_GATES = frozenset({"AUTH", "NOT_DUPLICATE", "NOT_BLOCKED"})
NO_NEED = "NO_NEED"
_NAMESPACE = uuid.UUID("6f3b2a0e-8d0c-5c11-9d8e-5d3c9e6a2b20")


def band_score(config: TimingConfig, level: str) -> float:
    """A score in the middle of a delivery band (REQ-4.15-08)."""
    bands = {
        DeliveryLevel.SILENT.value: (0.0, config.band_insight),
        DeliveryLevel.INSIGHT.value: (config.band_insight, config.band_normal),
        DeliveryLevel.NORMAL.value: (config.band_normal, config.band_high),
        DeliveryLevel.HIGH.value: (config.band_high, 1.0),
        DeliveryLevel.CRITICAL.value: (config.band_high, 1.0),
    }
    low, high = bands[level]
    return round((low + high) / 2, 4)


class ProductTimingSystem(ReferenceSystem):
    """Condition D's reference records with the timing stage replaced by the product's."""

    def __init__(self, world: Mvp3World, config: TimingConfig | None = None) -> None:
        super().__init__(conditions.flags_for(conditions.Mvp3Condition.D))
        self.world = world
        self.config = config or default_config()
        self.name = "product:timing-v1"

    @cached_property
    def quiet(self) -> QuietHours | None:
        return QuietHours.from_profile(self.world.profile.get("quiet_hours"), self.world.timezone)

    @cached_property
    def earlier(self) -> list[datetime]:
        """The world's own pushed suggestions before the replay started (app records)."""
        return [
            at(r["at"])
            for r in self.world.app_records
            if r.get("record") == "suggestion" and r.get("in_app") is False
        ]

    def context(self, now: datetime, replay: ReplayContext) -> TimingContext:
        before = [t for t in self.earlier if t <= now] + replay.interruptions_before(now)
        return TimingContext(
            now=now,
            timezone=self.world.timezone,
            mode=NotificationMode(self.world.mode_at(now)),
            quiet=self.quiet,
            busy=Busy.of(self.world.busy_at(now)),
            interruptions=tuple(sorted(before)),
        )

    def item(self, row: Row) -> TimingItem:
        need = row["need"]
        # P comes from the need's own band, not the delivered one: Minimal lowers a normal need to
        # an in-app insight, and scoring that would fail Minimal's own P >= 0.65 (p14). Gold built
        # before need_level existed falls back to the delivered level.
        delivery = row["delivery"]
        level = delivery.get("need_level") or delivery["level"]
        due = need.get("valid_until") or row["at"]
        return TimingItem(
            candidate_id=uuid.uuid5(_NAMESPACE, row["case_id"]),
            need_type=str(need["type"]),
            due_at=at(due),
            p_score=band_score(self.config, level if level != "silent" else "normal"),
        )

    def case(self, row: Row, now: datetime, context: ReplayContext) -> Row:
        record = super().case(row, now, context)
        item, ctx = self.item(row), self.context(now, context)
        gate = row["delivery"].get("gate")
        if not row["need"]["expected"]:
            decision = suppressed(item, ctx, self.config, NO_NEED)
        elif gate in UPSTREAM_GATES:
            decision = suppressed(item, ctx, self.config, str(gate))
        else:
            decision = decide(item, ctx, self.config)
        record["timing"] = adapters.timing_record(decision, level_of(item, ctx, self.config))
        if decision.kind.value == "suppress":
            record["timing"]["level"] = DeliveryLevel.SILENT.value
        record["timing_upstream"] = "gold"
        return record
