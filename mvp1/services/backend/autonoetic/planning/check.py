"""The hard constraints of REQ-4.13-08, checked on a finished plan without the placement code.

The Planning Agent (M3-08) runs :func:`violations` before it stores a proposal, and the
property tests run it on every generated case: the count must be 0. Quiet hours are read with
the Timing Engine's own rule (``timing.windows.QuietHours``), minute by minute, so the check
does not share the scheduler's interval arithmetic.
"""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from autonoetic.planning.config import PlanningConfig, default_config
from autonoetic.planning.model import PlannedSession, PlanningRequest
from autonoetic.planning.state import CLOSED, OPEN, current_deadline, deadline_instant
from autonoetic.timing.windows import QuietHours

MINUTE = timedelta(minutes=1)


@dataclass(frozen=True)
class Violation:
    code: str
    session_id: UUID | None
    detail: str


def _quiet(request: PlanningRequest) -> QuietHours | None:
    if request.quiet is None:
        return None
    raw = {"start": f"{request.quiet.start:%H:%M}", "end": f"{request.quiet.end:%H:%M}"}
    return QuietHours.from_profile(raw, request.timezone)


def violations(
    request: PlanningRequest,
    sessions: Sequence[PlannedSession],
    config: PlanningConfig | None = None,
) -> list[Violation]:
    """Every hard constraint a set of sessions breaks; empty when they keep them all."""
    config = config or default_config()
    zone = ZoneInfo(request.timezone)
    quiet = _quiet(request)
    goals = {g.goal_id: g for g in request.goals}
    milestones = {m.milestone_id: (g, m) for g in request.goals for m in g.milestones}
    out: list[Violation] = []

    def add(code: str, session: PlannedSession | None, detail: str = "") -> None:
        out.append(Violation(code, session.session_id if session else None, detail))

    per_day: dict[tuple[UUID, date], int] = defaultdict(int)
    ordered = sorted(sessions, key=lambda s: s.start)
    for s in ordered:
        minutes = s.end - s.start
        if not config.min_session <= minutes <= config.max_session:
            add("SESSION_LENGTH", s, f"{minutes}")
        if s.start < request.now or s.end > request.horizon_end:
            add("OUTSIDE_HORIZON", s)
        local_start, local_last = s.start.astimezone(zone), (s.end - MINUTE).astimezone(zone)
        if local_start.date() != local_last.date():
            add("CROSSES_MIDNIGHT", s)
        per_day[(s.goal_id, local_start.date())] += 1
        if quiet is not None:
            moment = s.start
            while moment < s.end:
                if quiet.contains(moment):
                    add("QUIET_HOURS", s, moment.isoformat())
                    break
                moment += MINUTE
        for block in request.busy:
            if block.start - config.buffer < s.end and s.start < block.end + config.buffer:
                add("BUSY_OR_NO_BUFFER", s, f"{block.start.isoformat()}")
                break
        if request.work_windows:
            local_end = s.end.astimezone(zone)
            inside = any(
                local_start.weekday() in w.days
                and w.start <= local_start.time()
                and local_end.time() <= w.end
                and local_start.date() == local_end.date()
                for w in request.work_windows
            )
            if not inside:
                add("OUTSIDE_PLANNING_HOURS", s)
        goal = goals.get(s.goal_id)
        found = milestones.get(s.milestone_id)
        if goal is None or found is None or found[0].goal_id != s.goal_id:
            add("UNKNOWN_GOAL_OR_MILESTONE", s)
            continue
        if goal.status.value != "active":
            add("GOAL_NOT_ACTIVE", s, goal.status.value)
        milestone = found[1]
        if milestone.status not in OPEN:
            add("MILESTONE_NOT_OPEN", s, milestone.status.value)
        for deadline in (current_deadline(milestone.deadlines), current_deadline(goal.deadlines)):
            if deadline is not None and s.end > deadline_instant(deadline.due, zone):
                add("AFTER_DEADLINE", s)
        if not s.reason_codes:
            add("NO_REASON", s)
        if not s.evidence_ids:
            add("NO_EVIDENCE", s)
        for dep in milestone.depends_on:
            dep_found = milestones.get(dep)
            if dep_found is not None and dep_found[1].status in CLOSED:
                continue
            if any(o.milestone_id == dep and o.end > s.start for o in sessions):
                add("DEPENDENCY_ORDER", s, str(dep))
    for (goal_id, day), count in per_day.items():
        if count > config.max_per_goal_per_day:
            add("SESSIONS_PER_DAY", None, f"{goal_id} {day}: {count}")
    for before, after in zip(ordered, ordered[1:], strict=False):
        if after.start < before.end + config.buffer:
            add("NO_BUFFER", after, before.session_id.hex)
    return out
