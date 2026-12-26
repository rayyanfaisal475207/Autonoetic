"""E22 secondary workflow (planning): feasibility, constraint satisfaction and checkpoint
linkage (QUAL-04; TC-4.13-07).

Gold: ``mvp3/gold/planning.jsonl``: each case's ``kind`` (feasible, infeasible, competing,
drift, not_planned), the goals and milestones considered with their remaining hours, the
``constraints`` (planning hours, quiet hours, session length, sessions and hours per goal per
day, the buffer), the ``busy`` blocks, the ``horizon``, the excluded goals, and ``expected``
with a ``witness`` schedule. The witness proves a plan exists; it is not the only right plan,
so a session is judged by the constraints, never by matching the witness.

Per case, from its ``plans`` record (``PlanProposal`` v1 as JSON):

* **feasibility**: the outcome is the gold's: sessions that cover every milestone's remaining
  hours for ``feasible``; each gold milestone flagged infeasible with a shortfall inside the
  gold's range and only REQ-4.13-10's options for ``infeasible``; a goal competition naming the
  gold's goals for ``competing``; a check-in on the gold's goal for ``drift``; nothing proposed
  for ``not_planned``;
* **constraint satisfaction**: every proposed session lies in the horizon and before its
  milestone's due day, inside planning hours and outside quiet hours and busy blocks, lasts
  45–120 minutes, keeps the buffer from the others, belongs to a goal the case considers (not
  an excluded one), and the goal's sessions and hours per local day stay within the limits;
* **checkpoint linkage**: every session names a goal and a milestone of that goal from the case,
  and the checkpoint its end will ask about is that milestone (REQ-4.13-06).

The headline ``score`` is the share of cases right on all three. A missing record fails all.
"""

from collections import defaultdict
from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from autonoetic_eval.mvp3.records import Records, empty
from autonoetic_eval.scorers import ratio

METRIC = "E22"
GOLD = "mvp3/gold/planning.jsonl"
INFEASIBLE_OPTIONS = frozenset({"extend", "reduce_scope", "defer_other"})
_DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")

Row = dict[str, Any]


def gold(world: Any) -> list[Row]:
    return list(world.planning)


def _t(value: str) -> time:
    return time.fromisoformat(value if value.count(":") == 2 else f"{value}:00")  # noqa: PLR2004


def _zone(row: Row) -> ZoneInfo:
    return ZoneInfo(str(row["world_state"]["timezone"]))


def _quiet(row: Row, moment: datetime) -> bool:
    quiet = row["constraints"]["quiet_hours"]
    start, end = _t(quiet["start"]), _t(quiet["end"])
    wall = moment.astimezone(_zone(row)).time()
    return (start <= wall < end) if start < end else (wall >= start or wall < end)


def _in_planning_hours(row: Row, start: datetime, end: datetime) -> bool:
    zone = _zone(row)
    local_start, local_end = start.astimezone(zone), end.astimezone(zone)
    if local_start.date() != local_end.date() and local_end.time() != time(0):
        return False
    day = _DAYS[local_start.weekday()]
    for window in row["constraints"]["planning_hours"]:
        if day in window["days"] and (
            _t(window["start"]) <= local_start.time() and local_end.time() <= _t(window["end"])
        ):
            return True
    return False


def _span(raw: Row) -> tuple[datetime, datetime]:
    return datetime.fromisoformat(raw["start"]), datetime.fromisoformat(raw["end"])


def _due_end(row: Row, due: str | None) -> datetime | None:
    if not due:
        return None
    day = date.fromisoformat(due) + timedelta(days=1)
    return datetime.combine(day, time(0), tzinfo=_zone(row))


def session_problems(row: Row, sessions: list[Row]) -> list[list[str]]:
    """For each session, the constraints it breaks (empty when it keeps them all)."""
    c = row["constraints"]
    low, high = (timedelta(minutes=m) for m in c["session_minutes"])
    buffer = timedelta(minutes=int(c["buffer_minutes"]))
    horizon = (
        datetime.fromisoformat(row["horizon"]["from"]),
        datetime.fromisoformat(row["horizon"]["until"]),
    )
    busy = [
        (datetime.fromisoformat(b["from"]), datetime.fromisoformat(b["until"]))
        for b in row.get("busy", [])
    ]
    considered = {g["goal"] for g in row["goals"]}
    excluded = {g["goal"] for g in row.get("excluded_goals", [])}
    due = {g["milestone"]: _due_end(row, g.get("due")) for g in row["goals"]}
    spans = [_span(s) for s in sessions]
    per_day: dict[tuple[str, date], list[timedelta]] = defaultdict(list)
    zone = _zone(row)
    for raw, (start, end) in zip(sessions, spans, strict=True):
        per_day[(str(raw.get("goal")), start.astimezone(zone).date())].append(end - start)
    out = []
    for index, (raw, (start, end)) in enumerate(zip(sessions, spans, strict=True)):
        problems = []
        if not (horizon[0] <= start and end <= horizon[1]):
            problems.append("OUTSIDE_HORIZON")
        limit = due.get(str(raw.get("milestone")))
        if limit is not None and end > limit:
            problems.append("AFTER_DUE")
        if not _in_planning_hours(row, start, end):
            problems.append("OUTSIDE_PLANNING_HOURS")
        if _quiet(row, start) or _quiet(row, end - timedelta(minutes=1)):
            problems.append("QUIET_HOURS")
        if any(s < end and start < e for s, e in busy):
            problems.append("BUSY")
        if not low <= end - start <= high:
            problems.append("SESSION_LENGTH")
        for other, (s, e) in enumerate(spans):
            if other != index and s < end + buffer and start < e + buffer:
                problems.append("NO_BUFFER")
                break
        goal = str(raw.get("goal"))
        if goal in excluded or goal not in considered:
            problems.append("GOAL_NOT_CONSIDERED")
        day = per_day[(goal, start.astimezone(zone).date())]
        if len(day) > int(c["sessions_per_goal_per_day"]):
            problems.append("SESSIONS_PER_DAY")
        if sum(day, timedelta()) > timedelta(hours=float(c["hours_per_goal_per_day"])):
            problems.append("HOURS_PER_DAY")
        out.append(problems)
    return out


def outcome_of(plan: Row) -> str:
    if plan.get("check_in"):
        return "drift"
    if plan.get("conflicts"):
        return "competing"
    if plan.get("infeasible"):
        return "infeasible"
    if plan.get("sessions"):
        return "feasible"
    return "not_planned"


def feasibility_right(row: Row, plan: Row) -> bool:
    kind, expected = row["kind"], row["expected"]
    if outcome_of(plan) != kind:
        return False
    if kind == "feasible":
        hours: dict[str, float] = defaultdict(float)
        for s in plan["sessions"]:
            start, end = _span(s)
            hours[str(s.get("milestone"))] += (end - start) / timedelta(hours=1)
        return all(hours[g["milestone"]] + 1e-9 >= g["remaining_hours"] for g in row["goals"])
    if kind == "infeasible":
        got = {str(i["milestone"]): i for i in plan["infeasible"]}
        for want in expected["infeasible"]:
            item = got.get(want["milestone"])
            if item is None or not set(item.get("options", [])) <= INFEASIBLE_OPTIONS:
                return False
            bounds, shortfall = want.get("shortfall_hours"), item.get("shortfall_hours")
            if (
                bounds
                and shortfall is not None
                and not (bounds["min"] <= float(shortfall) <= bounds["max"])
            ):
                return False
        return len(got) == len(expected["infeasible"])
    if kind == "competing":
        wanted = [frozenset(c["goals"]) for c in expected["conflicts"]]
        found = [frozenset(c.get("goals", [])) for c in plan["conflicts"]]
        return sorted(map(sorted, wanted)) == sorted(map(sorted, found))
    if kind == "drift":
        return str(plan["check_in"].get("goal")) == str(expected["check_in"]["goal"])
    return True


def linked(row: Row, sessions: list[Row]) -> bool:
    milestones = {g["milestone"]: g["goal"] for g in row["goals"]}
    return all(
        s.get("milestone") in milestones
        and milestones[str(s["milestone"])] == s.get("goal")
        and s.get("checkpoint") == s.get("milestone")
        for s in sessions
    )


def score(gold: list[Row], records: Records) -> dict[str, Any]:
    plans = records.get("plans", {})
    feasible = constrained = linkage = right = sessions_ok = sessions_n = 0
    broken: dict[str, int] = defaultdict(int)
    by_kind: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    details = []
    for row in gold:
        plan = plans.get(row["case_id"])
        by_kind[row["kind"]][1] += 1
        if plan is None:
            details.append({"case_id": row["case_id"], "missing": True})
            continue
        sessions = list(plan.get("sessions", []))
        problems = session_problems(row, sessions)
        for found in problems:
            sessions_n += 1
            sessions_ok += not found
            for code in found:
                broken[code] += 1
        f, c, k = feasibility_right(row, plan), not any(problems), linked(row, sessions)
        feasible, constrained, linkage = feasible + f, constrained + c, linkage + k
        right += f and c and k
        by_kind[row["kind"]][0] += f and c and k
        details.append(
            {"case_id": row["case_id"], "feasibility": f, "constraints": c, "linkage": k}
        )
    return {
        "score": ratio(right, len(gold)),
        "feasibility_accuracy": ratio(feasible, len(gold)),
        "constraint_satisfaction": ratio(constrained, len(gold)),
        "session_constraint_rate": ratio(sessions_ok, sessions_n) if sessions_n else None,
        "checkpoint_linkage": ratio(linkage, len(gold)),
        "cases": len(gold),
        "broken_constraints": dict(sorted(broken.items())),
        "by_kind": {k: {"right": v[0], "cases": v[1]} for k, v in sorted(by_kind.items())},
        "details": details,
    }


def record_for(row: Row) -> Row:
    expected = row["expected"]
    return {
        "sessions": [
            {**s, "checkpoint": s["milestone"], "sources": []} for s in expected["witness"]
        ],
        "infeasible": [
            {
                "milestone": i["milestone"],
                "options": list(i["options"]),
                "shortfall_hours": i["shortfall_hours"]["max"],
            }
            for i in expected["infeasible"]
        ],
        "conflicts": [
            {"kind": c["kind"], "goals": list(c["goals"]), "resolution": c["resolutions"][0]}
            for c in expected["conflicts"]
        ],
        "check_in": dict(expected["check_in"]) if expected["check_in"] else None,
    }


def oracle(gold: list[Row]) -> Records:
    out = empty()
    for row in gold:
        out["plans"][row["case_id"]] = record_for(row)
    return out


def stub(gold: list[Row]) -> Records:
    return empty()
