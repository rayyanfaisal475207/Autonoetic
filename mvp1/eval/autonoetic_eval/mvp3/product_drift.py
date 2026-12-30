"""The product's drift rules and goal competitions (M3-09) on the world (E22, E23).

``autonoetic.planning.drift`` is pure, so the replay runs it with no database: the world's goal
and milestone versions up to a moment become the rules' ``GoalState`` values, the world's linked
activity is the goal's last activity (the app's own doings, such as opening the app or showing a
suggestion, are no work on a goal: ``goals.drift.NOT_ACTIVITY``), and the plan suggestions about
a goal that the user snoozed, dismissed or rejected are its deferrals. A counterfactual case's
``change`` is part of its world (linked activity the day before, a milestone done), so it is
applied too. Nothing comes from the gold.

* A planning case's ``check_in`` is the product's drift check-in for a goal the case plans
  (the most idle one when several drift), with the options ``check_in_options`` offers; its
  ``conflicts`` are ``competitions`` on the request the planning engine gets.
* A proactive ``goal_stalled`` case's need is the drift of its goal, and a proactive
  ``schedule_conflict`` between two goals is a competition on a request built from the world
  (the profile's planning and quiet hours, the calendar as it stood). Only the need record
  changes; the timing and suggestion stages still run on the gold need.
"""

from collections.abc import Mapping
from datetime import date, datetime, time, timedelta
from uuid import UUID

from autonoetic.goals.drift import NOT_ACTIVITY
from autonoetic.planning.config import PlanningConfig
from autonoetic.planning.config import default_config as planning_config
from autonoetic.planning.drift import (
    GOAL_DATE_PASSED,
    Drift,
    DriftConfig,
    GoalState,
    MilestoneState,
    check_in_options,
    competitions,
    default_config,
    drift,
)
from autonoetic.planning.model import (
    BusyBlock,
    Deadline,
    GoalInput,
    MilestoneInput,
    PlanningRequest,
    QuietWindow,
    WorkWindow,
)
from autonoetic_contracts.goals import GoalPriority, GoalStatus, MilestoneStatus
from autonoetic_contracts.proactive import SubjectKind

from autonoetic_eval.mvp3.product_planning import (
    _DAYS,
    ProductPlanningSystem,
    _id,
    record_for,
    request_for,
)
from autonoetic_eval.mvp3.records import Row
from autonoetic_eval.mvp3.replay import ReplayContext
from autonoetic_eval.mvp3.world import Mvp3World, at

REFUSED = ("snoozed", "dismissed", "rejected")
HORIZON = timedelta(days=14)  # how far ahead a proactive competition looks (schedule_conflict)


def _versions(rows: list[Row], record: str, moment: datetime) -> dict[str, list[Row]]:
    out: dict[str, list[Row]] = {}
    for row in sorted(rows, key=lambda r: (at(r["at"]), r.get("version", 0))):
        if row["record"] == record and at(row["at"]) <= moment:
            out.setdefault(str(row["id"]), []).append(row)
    return out


def _since(versions: list[Row]) -> datetime:
    """When the goal took its current status: the first of the last run of versions with it."""
    status = versions[-1]["status"]
    since = at(versions[-1]["at"])
    for row in reversed(versions):
        if row["status"] != status:
            break
        since = at(row["at"])
    return since


def _last_activity(world: Mvp3World, goal: str, moment: datetime, change: Row) -> datetime | None:
    found = [moment - timedelta(days=1)] if change.get("goal_activity") == goal else []
    found += [
        at(a["occurred_at"])
        for a in world.activity
        if goal in a.get("goals", ())
        and at(a["occurred_at"]) <= moment
        and not str(a["event_type"]).startswith(NOT_ACTIVITY)
    ]
    return max(found, default=None)


def _deferrals(world: Mvp3World, topics: set[str], moment: datetime, config: DriftConfig) -> int:
    return sum(
        1
        for s in world.app_records
        if s["record"] == "suggestion"
        and s.get("plan")
        and str(s["id"]) in topics
        and s.get("outcome") in REFUSED
        and moment - config.deferrals_window <= at(s["at"]) <= moment
    )


def _date(value: str | None) -> date | None:
    return date.fromisoformat(value) if value else None


def _milestones(milestones: dict[str, list[Row]], goal: str, change: Row) -> list[Row]:
    own = [m[-1] for m in milestones.values() if m[-1]["goal"] == goal]
    done = change.get("milestone_done")
    own = [{**m, "status": "done", "remaining_hours": 0.0} if m["id"] == done else m for m in own]
    return sorted(own, key=lambda m: (m.get("order_index", 0), str(m["id"])))


def _remaining(milestone: Row) -> float | None:
    value = milestone.get("remaining_hours", milestone.get("estimate_hours"))
    return float(value) if value is not None else None


def goal_states(
    world: Mvp3World,
    moment: datetime,
    statuses: dict[str, str] | None = None,
    config: DriftConfig | None = None,
    change: Row | None = None,
) -> dict[str, GoalState]:
    """Every goal the world has at ``moment``, by name, as the drift rules read it.
    ``statuses``: a case's own goal statuses (its ``world_state.goals``), when it gives them;
    ``change``: a counterfactual case's change."""
    config = config or default_config()
    change = change or {}
    milestones = _versions(world.goals, "milestone", moment)
    out: dict[str, GoalState] = {}
    for name, versions in _versions(world.goals, "goal", moment).items():
        latest = versions[-1]
        status = GoalStatus(str((statuses or {}).get(name, latest["status"])))
        own = _milestones(milestones, name, change)
        out[name] = GoalState(
            goal_id=_id("goal", name),
            status=status,
            since=_since(versions) if status.value == latest["status"] else at(latest["at"]),
            target_date=_date(latest.get("target_date")),
            milestones=tuple(
                MilestoneState(
                    milestone_id=_id("milestone", m["id"]),
                    status=MilestoneStatus(m["status"]),
                    due=_date(m.get("due")),
                    estimate_hours=_remaining(m),
                )
                for m in own
            ),
            last_activity=_last_activity(world, name, moment, change),
            deferrals=_deferrals(world, {name, *(str(m["id"]) for m in own)}, moment, config),
        )
    return out


def raised(found: Drift | None) -> bool:
    """Whether the product raises a drift check-in for this drift (``goals.drift``): the goal's
    own date passing alone is M3-05's overdue check-in, not a drift one."""
    return found is not None and found.reasons != (GOAL_DATE_PASSED,)


def check_in(world: Mvp3World, row: Row, config: DriftConfig | None = None) -> Row | None:
    """The drift check-in for one planning case, or None."""
    config = config or default_config()
    moment = at(row["at"])
    statuses = dict(row["world_state"].get("goals", {}))
    states = goal_states(world, moment, statuses, config, row.get("change"))
    found: list[tuple[float, str, GoalState, Drift]] = []
    for entry in row["goals"]:
        state = states.get(entry["goal"])
        if state is None:
            continue
        result = drift(state, now=moment, timezone=world.timezone, config=config)
        if result is not None and raised(result):
            found.append((result.idle_days, entry["goal"], state, result))
    if not found:
        return None
    _, name, state, result = max(found, key=lambda f: (f[0], f[1]))
    return {
        "goal": name,
        "options": [o.value for o in check_in_options(state, config)],
        "signals": list(result.signals),
    }


def conflicts(
    request: PlanningRequest,
    names: Mapping[tuple[SubjectKind, UUID], str],
    planning: PlanningConfig | None = None,
    config: DriftConfig | None = None,
) -> list[Row]:
    """The goal competitions of a planning request, as E22 and E23 read them."""
    found = competitions(
        request, planning or planning_config(), until=request.horizon_end, config=config
    )
    return [
        {
            "kind": "goal_competition",
            "goals": [names.get((SubjectKind.GOAL, g), str(g)) for g in c.goal_ids],
            "resolution": c.resolution.value,
            "shortfall_hours": c.shortfall_hours,
        }
        for c in found
    ]


def stalled(world: Mvp3World, row: Row) -> bool:
    """Whether the product raises ``goal_stalled`` for the case's goal (a check-in-only drift,
    such as a changed goal's, is recorded but never raised as a need)."""
    moment, goal = at(row["at"]), str(row["subject"]["goal"])
    statuses = dict(row["world_state"].get("goals", {}))
    state = goal_states(world, moment, statuses, change=row.get("change")).get(goal)
    if state is None:
        return False
    found = drift(state, now=moment, timezone=world.timezone)
    return found is not None and raised(found) and not found.check_in_only


def _time(value: str) -> time:
    return time.fromisoformat(value)


def profile_windows(profile: Row) -> tuple[QuietWindow | None, tuple[WorkWindow, ...]]:
    quiet = profile.get("quiet_hours")
    windows = tuple(
        WorkWindow(frozenset(_DAYS.index(d) for d in w["days"]), _time(w["start"]), _time(w["end"]))
        for w in profile.get("planning_hours", [])
    )
    return (QuietWindow(_time(quiet["start"]), _time(quiet["end"])) if quiet else None), windows


def goal_inputs(world: Mvp3World, moment: datetime, row: Row) -> list[GoalInput]:
    """The world's goals at ``moment`` as the planning engine reads them. Each cites its own
    record (the product cites a stated goal's confirmation)."""
    milestones = _versions(world.goals, "milestone", moment)
    statuses = dict(row["world_state"].get("goals", {}))
    change = row.get("change") or {}
    out = []
    for name, versions in _versions(world.goals, "goal", moment).items():
        latest = versions[-1]
        out.append(
            GoalInput(
                goal_id=_id("goal", name),
                title=str(latest["title"]),
                status=GoalStatus(str(statuses.get(name, latest["status"]))),
                evidence_ids=(_id("evidence", "app", "goal", name),),
                priority=GoalPriority(latest.get("priority", "normal")),
                milestones=tuple(
                    MilestoneInput(
                        milestone_id=_id("milestone", m["id"]),
                        title=str(m["title"]),
                        status=MilestoneStatus(m["status"]),
                        order_index=int(m.get("order_index", 0)),
                        estimate_hours=_remaining(m),
                        deadlines=(Deadline(due, moment),) if (due := _date(m.get("due"))) else (),
                        evidence_ids=(_id("evidence", "app", "milestone", m["id"]),),
                    )
                    for m in _milestones(milestones, name, change)
                ),
            )
        )
    return out


def world_request(world: Mvp3World, row: Row) -> PlanningRequest:
    """The planning request the product builds from the world at the case's moment."""
    moment = at(row["at"])
    quiet, windows = profile_windows(world.profile)
    return PlanningRequest(
        now=moment,
        horizon_end=moment + HORIZON,
        timezone=world.timezone,
        goals=tuple(goal_inputs(world, moment, row)),
        busy=tuple(BusyBlock(s, e) for s, e in world.busy_at(moment)),
        quiet=quiet,
        work_windows=windows,
    )


def competing(world: Mvp3World, row: Row) -> bool:
    """Whether the product finds the case's two goals competing."""
    request = world_request(world, row)
    pair = {_id("goal", row["subject"]["goal"]), _id("goal", row["subject"]["other_goal"])}
    found = competitions(request, planning_config(), until=request.horizon_end)
    return any(set(c.goal_ids) == pair for c in found)


def need_for(world: Mvp3World, row: Row) -> Row | None:
    """The product's need record for a proactive drift or goal-pair conflict case, else None."""
    kind, subject = row["need"]["type"], row["subject"]
    if kind == "goal_stalled" and "goal" in subject:
        found = stalled(world, row)
    elif kind == "schedule_conflict" and "other_goal" in subject:
        found = competing(world, row)
    else:
        return None
    return {
        "status": "detected" if found else "no_need",
        "need_type": kind,
        "subject": dict(subject),
        "sources": [],
    }


class ProductDriftSystem(ProductPlanningSystem):
    """The product planning system, with the check-ins and conflicts from M3-09's rules."""

    def __init__(self, world: Mvp3World) -> None:
        super().__init__(world)
        self.drift = default_config()
        self.name = f"{self.name}+{self.drift.name}"

    def plan(self, row: Row, now: datetime, context: ReplayContext) -> Row | None:
        del now, context
        record = record_for(row, self.planning)
        request, refs = request_for(row)
        record["conflicts"] = conflicts(request, refs.names, self.planning, self.drift)
        record["check_in"] = check_in(self.world, row, self.drift)
        record["upstream"] = {"conflicts": "product", "check_in": "product", "sessions": "product"}
        return record

    def case(self, row: Row, now: datetime, context: ReplayContext) -> Row:
        record = super().case(row, now, context)
        need = need_for(self.world, row)
        if need is not None:
            record["need"] = need
            record["need_upstream"] = "product"
        return record
