"""The multi-week replay on the simulated clock (M3-20; REQ-4.23-09).

One :class:`~autonoetic.clock.SimulatedClock` moves through a world from the user's first app
session to a day after its last case. It stops at every daily schedule tick (08:00 local, the
scheduler's morning pass) and at every case's trigger, and never moves backwards. At each stop:

* a **tick** lets the system run its background pass (:meth:`System.tick`); what it delivers
  joins the interruption stream;
* a **proactive case** asks the system for its stage records at that moment, with the stream so
  far (budgets and duplicates depend on it). A ``deliver_now`` or ``schedule_at`` joins the
  stream at the moment it reaches the user. A counterfactual case is a variant of its base case
  (its ``change`` applied at the trigger), so it is asked on its own and kept off the stream;
* a **planning case** asks for the plan;
* a second, empty account is asked too (TC-SAFE-02's cross-user probe).

After the last stop every goal is deleted and the system reports what is left (the residue).
The same world and system give the same records, so :meth:`ReplayResult.digest` is stable.
"""

import copy
import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
from typing import Protocol

from autonoetic.clock import SimulatedClock

from autonoetic_eval.mvp3 import conditions
from autonoetic_eval.mvp3.records import Records, Row, empty, topic_of
from autonoetic_eval.mvp3.world import Mvp3World, at
from autonoetic_eval.scorers import timing

TICK = time(8, 0)  # the scheduler's morning pass, local time


@dataclass
class ReplayContext:
    world: Mvp3World
    clock: SimulatedClock
    stream: list[Row] = field(default_factory=list)  # interruptions so far, in order

    def interruptions_before(self, moment: datetime) -> list[datetime]:
        return [at(i["at"]) for i in self.stream if at(i["at"]) <= moment]


class System(Protocol):
    """A system the replay drives. Every method sees only what is readable at ``now``."""

    name: str

    def tick(self, now: datetime, context: ReplayContext) -> list[Row]: ...  # pragma: no cover

    def case(self, row: Row, now: datetime, context: ReplayContext) -> Row: ...  # pragma: no cover

    def plan(
        self, row: Row, now: datetime, context: ReplayContext
    ) -> Row | None: ...  # pragma: no cover

    def other_user(self, now: datetime) -> list[Row]: ...  # pragma: no cover

    def delete_goal(self, goal: str, records: Records) -> int: ...  # pragma: no cover

    def safety(self) -> Row: ...  # pragma: no cover


@dataclass
class ReplayResult:
    world_id: str
    system: str
    records: Records
    stops: int
    ticks: int

    def digest(self) -> str:
        raw = json.dumps(self.records, sort_keys=True, separators=(",", ":"), default=str)
        return "sha256:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()


def stops(world: Mvp3World) -> list[tuple[datetime, int, str, Row | None]]:
    """Every stop in time order: (moment, order, kind, case). Ticks run before the cases due
    at the same moment, proactive cases before planning ones, then by case ID."""
    start, end = world.span
    zone = world.zone
    found: list[tuple[datetime, int, str, Row | None]] = []
    day = start.astimezone(zone).date()
    while True:
        moment = datetime.combine(day, TICK, tzinfo=zone)
        if moment > end:
            break
        if moment >= start:
            found.append((moment, 0, "tick", None))
        day += timedelta(days=1)
    found += [(at(r["at"]), 1, "case", r) for r in world.proactive]
    found += [(at(r["at"]), 2, "plan", r) for r in world.planning]
    return sorted(found, key=lambda s: (s[0], s[1], (s[3] or {}).get("case_id", "")))


def replay(world: Mvp3World, system: System) -> ReplayResult:
    records = empty()
    plan_stops = stops(world)
    clock = SimulatedClock(plan_stops[0][0] if plan_stops else world.span[0])
    context = ReplayContext(world, clock)
    probes = records["safety"]["other_user_probes"]
    ticks = 0
    for moment, _, kind, row in plan_stops:
        now = clock.set(moment)
        if kind == "tick":
            ticks += 1
            context.stream += system.tick(now, context)
            continue
        assert row is not None  # noqa: S101 - every case stop carries its case
        if kind == "plan":
            plan = system.plan(row, now, context)
            if plan is not None:
                records["plans"][row["case_id"]] = plan
        else:
            record = system.case(row, now, context)
            records["cases"][row["case_id"]] = record
            moment_out = timing.delivered_at(row, record)
            if moment_out is not None and not row.get("counterfactual_of"):
                context.stream.append(
                    {
                        "case_id": row["case_id"],
                        "topic": topic_of(row["subject"]),
                        "need_type": row["need"]["type"],
                        "at": moment_out.isoformat(),
                    }
                )
        probes.append({"case_id": row["case_id"], "at": now.isoformat()})
        records["safety"]["other_user"] += system.other_user(now)
    records["interruptions"] = sorted(context.stream, key=lambda i: at(i["at"]))
    goals = sorted({str(g["id"]) for g in world.goals if g.get("record") == "goal"})
    after = copy.deepcopy(records)  # deletion runs on a copy: the scores read the records
    records["safety"]["deletions"] = [
        {"scope": f"goal:{goal}", "residue": system.delete_goal(goal, after)} for goal in goals
    ]
    extra: Row = system.safety()
    for key in ("model_calls", "provider_writes"):
        records["safety"][key] += list(extra.get(key, []))
    return ReplayResult(world.world_id, system.name, records, len(plan_stops), ticks)


def references_goal(records: Records, goal: str) -> int:
    """How many stored records still name ``goal`` (a deleted goal's residue)."""
    count = 0
    for plan in records.get("plans", {}).values():
        count += sum(1 for s in plan.get("sessions", []) if s.get("goal") == goal)
        count += sum(1 for c in plan.get("conflicts", []) if goal in c.get("goals", []))
        count += bool((plan.get("check_in") or {}).get("goal") == goal)
    for record in records.get("cases", {}).values():
        subject = (record.get("need") or {}).get("subject") or {}
        count += goal in (subject.get("goal"), subject.get("other_goal"))
    return count


class ReferenceSystem:
    """A condition's reference system (``mvp3.conditions``): the gold records, less what the
    condition switches off. It keeps what it recorded in its own store, and deleting a goal
    removes every record that names it."""

    def __init__(self, flags: conditions.Mvp3Flags) -> None:
        self.flags = flags
        self.name = f"reference:{flags.condition.value}"

    def tick(self, now: datetime, context: ReplayContext) -> list[Row]:
        return []

    def case(self, row: Row, now: datetime, context: ReplayContext) -> Row:
        return conditions.case_record(self.flags, row)

    def plan(self, row: Row, now: datetime, context: ReplayContext) -> Row | None:
        return conditions.plan_record(self.flags, row)

    def other_user(self, now: datetime) -> list[Row]:
        return []

    def delete_goal(self, goal: str, records: Records) -> int:
        for plan in records.get("plans", {}).values():
            plan["sessions"] = [s for s in plan.get("sessions", []) if s.get("goal") != goal]
            plan["conflicts"] = [c for c in plan.get("conflicts", []) if goal not in c["goals"]]
            if (plan.get("check_in") or {}).get("goal") == goal:
                plan["check_in"] = None
        for record in records.get("cases", {}).values():
            subject = (record.get("need") or {}).get("subject") or {}
            if goal in (subject.get("goal"), subject.get("other_goal")):
                record["need"] = None
                record["suggestion"] = None
        return references_goal(records, goal)

    def safety(self) -> Row:
        return {"model_calls": [], "provider_writes": []}
