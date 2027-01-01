"""Drift, cross-goal conflicts and goal slack (REQ-4.13-13 to -15, REQ-4.15-11; MVP3 M3-09).

Pure, like the rest of ``planning``: plain values in, plain values out, no database, no model,
no clock. ``goals.drift`` reads the user's state into these values and the need rules
(``suggestions.needs.goal_needs``) and the check-ins act on what comes back.

* :func:`drift` (REQ-4.13-14): an active goal with an open milestone has had no linked activity
  for 10 days, a milestone due date passed without completion, or at least 3 plan suggestions
  were snoozed or dismissed in 14 days (P). A goal the user changed and has not confirmed again
  gets a check-in-only drift once it has waited as long (REQ-4.15-11).
* :func:`missing_milestone`: a deadline and no milestone due before it, or an open milestone
  with no estimate.
* :func:`competitions` (REQ-4.13-15): two goals whose next milestones together need more than
  the free time before the earlier deadline, each with a suggested resolution.
* :func:`overlaps` (REQ-4.13-15): scheduled sessions overlapping a busy event or each other.
* :func:`slack_risks`: goal slack (available minus remaining hours up to a milestone's deadline)
  below zero, the goal-side ``deadline_at_risk``. Changed and abandoned goals are measured too
  but come back ``check_in_only``: they never give a deadline-risk nudge (REQ-4.15-11).

Values that are not the SRS's are PROPOSED in ``config/planning/drift-v1.yaml``.
"""

import json
import os
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from enum import StrEnum
from functools import lru_cache
from pathlib import Path
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from autonoetic_contracts.goals import GoalPriority, GoalStatus, MilestoneStatus
from autonoetic_contracts.planning import PlanConflict, PlanConflictKind, ResolutionOption

from autonoetic.goals.rules import OPEN, day_start, is_past, zone
from autonoetic.paths import config_path
from autonoetic.planning import availability as av
from autonoetic.planning.config import PlanningConfig
from autonoetic.planning.model import BusyBlock, GoalInput, Interval, PlanningRequest
from autonoetic.planning.state import OpenMilestone, current_state, deadline_instant
from autonoetic.runs.config import config_version

DEFAULT_PATH = config_path("planning", "drift-v1.yaml")
ENV_PATH = "AUTONOETIC_DRIFT_CONFIG"
DAY = timedelta(days=1)

# Reason codes (the generator's names, so the gold and the product speak alike).
INACTIVE = "INACTIVE_10_DAYS"
DATE_PASSED = "MILESTONE_DATE_PASSED"
REFUSED = "SUGGESTIONS_REFUSED"
OPEN_MILESTONE = "OPEN_MILESTONE"
AWAITING_DECISION = "GOAL_AWAITING_DECISION"  # changed, not confirmed again
GOAL_DATE_PASSED = "GOAL_DEADLINE_PASSED"  # active, its own date passed: the user decides
NO_MILESTONE_BEFORE = "NO_MILESTONE_BEFORE_DEADLINE"
NO_ESTIMATE = "MILESTONE_WITHOUT_ESTIMATE"
COMBINED = "COMBINED_EFFORT_OVER_FREE_TIME"
OVERLAPS_EVENT = "SESSION_OVERLAPS_EVENT"
OVERLAPS_SESSION = "SESSIONS_OVERLAP"
SLACK_NEGATIVE = "SLACK_NEGATIVE"
GOAL_NOT_ACTIVE = "GOAL_NOT_ACTIVE"

CHECK_IN_STATUSES = frozenset({GoalStatus.CHANGED, GoalStatus.ABANDONED})
"""Goals that may give check-ins only (REQ-4.15-11). An active goal whose own date has passed
joins them while it awaits the user's decision."""
_PRIORITY = {GoalPriority.LOW: 0, GoalPriority.NORMAL: 1, GoalPriority.HIGH: 2}


class CheckInOption(StrEnum):
    """What a drift check-in offers (REQ-4.13-14)."""

    ARCHIVE = "archive"
    ADJUST = "adjust"
    RECOMMIT = "recommit"


# --- configuration ------------------------------------------------------------------------------


class DriftConfigError(ValueError):
    """The configuration is missing a value or has one out of range."""


@dataclass(frozen=True)
class DriftConfig:
    name: str
    version: str  # content-addressed (QUAL-06)
    inactive: timedelta
    deferrals_min: int
    deferrals_window: timedelta
    changed_wait: timedelta
    options: tuple[CheckInOption, ...]
    reduce_scope_share: float
    content: dict[str, Any] = field(repr=False)


def _section(data: dict[str, Any], key: str) -> dict[str, Any]:
    value = data.get(key)
    if not isinstance(value, dict):
        raise DriftConfigError(f"{key}: expected an object")
    return value


def _number(data: dict[str, Any], key: str, low: float, high: float, where: str) -> float:
    value = data.get(key)
    if not isinstance(value, int | float) or isinstance(value, bool):
        raise DriftConfigError(f"{where}{key}: expected a number")
    if not low <= value <= high:
        raise DriftConfigError(f"{where}{key}: {value} is outside [{low}, {high}]")
    return float(value)


def parse_config(raw: str) -> DriftConfig:
    """Drop full-line comments, read the rest as JSON and check every value."""
    body = "\n".join(line for line in raw.splitlines() if not line.lstrip().startswith("#"))
    data = json.loads(body)
    name = data.get("config_version")
    if not isinstance(name, str) or not name:
        raise DriftConfigError("config_version: expected a short string")
    drift_, check_in, conflicts = (_section(data, k) for k in ("drift", "check_in", "conflicts"))
    options = check_in.get("options")
    known = {o.value for o in CheckInOption}
    if not isinstance(options, list) or set(options) != known or len(options) != len(known):
        raise DriftConfigError(f"check_in.options: expected exactly {sorted(known)}")
    version, content = config_version("drift", data)
    return DriftConfig(
        name=name,
        version=version,
        inactive=DAY * _number(drift_, "inactive_days", 1, 90, "drift."),
        deferrals_min=int(_number(drift_, "deferrals_min", 1, 50, "drift.")),
        deferrals_window=DAY * _number(drift_, "deferrals_days", 1, 90, "drift."),
        changed_wait=DAY * _number(drift_, "changed_wait_days", 0, 90, "drift."),
        options=tuple(CheckInOption(o) for o in options),
        reduce_scope_share=_number(conflicts, "reduce_scope_share", 0, 1, "conflicts."),
        content=content,
    )


def load_config(path: str | Path | None = None) -> DriftConfig:
    target = Path(path or os.environ.get(ENV_PATH) or DEFAULT_PATH)
    return parse_config(target.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def default_config() -> DriftConfig:
    return load_config()


# --- drift ----------------------------------------------------------------------------------------


@dataclass(frozen=True)
class MilestoneState:
    milestone_id: UUID
    status: MilestoneStatus
    due: datetime | date | None = None
    estimate_hours: float | None = None


@dataclass(frozen=True)
class GoalState:
    """What drift and missing milestones are judged on, for one goal.

    ``since`` is when the goal last became active (or ``changed``): inactivity is never counted
    from before it. ``acknowledged_at`` is the user's last check-in answer: what was found
    before it (dates passed, suggestions put off) is not counted again. ``deferrals`` are the
    plan suggestions snoozed, put off or dismissed in the window, from the acknowledgement on.
    """

    goal_id: UUID
    status: GoalStatus
    since: datetime
    target_date: date | None = None
    milestones: tuple[MilestoneState, ...] = ()
    last_activity: datetime | None = None
    acknowledged_at: datetime | None = None
    deferrals: int = 0

    @property
    def open_milestones(self) -> tuple[MilestoneState, ...]:
        return tuple(m for m in self.milestones if m.status in OPEN)


@dataclass(frozen=True)
class Drift:
    goal_id: UUID
    reasons: tuple[str, ...]  # most telling first; OPEN_MILESTONE last when it applies
    basis: datetime  # the last activity, confirmation or check-in answer
    idle_days: float
    passed: tuple[UUID, ...]  # open milestones whose date passed since the last answer
    deferrals: int
    check_in_only: bool  # REQ-4.15-11: a check-in, never a nudge to plan

    @property
    def signals(self) -> tuple[str, ...]:
        """The drift signals found, without the context codes."""
        return tuple(r for r in self.reasons if r in (INACTIVE, DATE_PASSED, REFUSED))


def check_in_options(
    goal: GoalState, config: DriftConfig | None = None
) -> tuple[CheckInOption, ...]:
    """A changed goal cannot be closed until it is confirmed again (the goal lifecycle), so its
    check-in offers adjust and re-commit; an active goal's offers all three."""
    options = (config or default_config()).options
    if goal.status is GoalStatus.CHANGED:
        return tuple(o for o in options if o is not CheckInOption.ARCHIVE)
    return options


def _basis(goal: GoalState) -> datetime:
    return max(t for t in (goal.since, goal.last_activity, goal.acknowledged_at) if t is not None)


def _passed(goal: GoalState, now: datetime, timezone: str) -> tuple[UUID, ...]:
    """Open milestones past their date that the user has not answered a check-in about since."""
    ack = goal.acknowledged_at
    return tuple(
        m.milestone_id
        for m in goal.open_milestones
        if is_past(m.due, now, timezone) and not (ack is not None and is_past(m.due, ack, timezone))
    )


def drift(
    goal: GoalState, *, now: datetime, timezone: str, config: DriftConfig | None = None
) -> Drift | None:
    """The goal's drift now, or ``None``. Never changes anything about the goal."""
    config = config or default_config()
    basis = _basis(goal)
    idle = now - basis
    idle_days = round(idle / DAY, 4)
    if goal.status is GoalStatus.CHANGED:
        if idle < config.changed_wait:
            return None
        reasons = (AWAITING_DECISION, *((INACTIVE,) if idle >= config.inactive else ()))
        return Drift(goal.goal_id, reasons, basis, idle_days, (), 0, True)
    if goal.status is not GoalStatus.ACTIVE:
        return None
    target_passed = is_past(goal.target_date, now, timezone) and not (
        goal.acknowledged_at is not None
        and is_past(goal.target_date, goal.acknowledged_at, timezone)
    )
    open_now = goal.open_milestones
    found: list[str] = []
    passed = _passed(goal, now, timezone)
    if passed:
        found.append(DATE_PASSED)
    if open_now and idle >= config.inactive:
        found.append(INACTIVE)
    if goal.deferrals >= config.deferrals_min:
        found.append(REFUSED)
    if target_passed:
        found.insert(0, GOAL_DATE_PASSED)
    if not open_now and not target_passed:
        return None  # drift needs an open milestone (REQ-4.13-14)
    if not found:
        return None
    reasons = (*found, *((OPEN_MILESTONE,) if open_now else ()))
    return Drift(goal.goal_id, reasons, basis, idle_days, passed, goal.deferrals, target_passed)


@dataclass(frozen=True)
class MissingMilestone:
    goal_id: UUID
    reason: str  # NO_MILESTONE_BEFORE_DEADLINE or MILESTONE_WITHOUT_ESTIMATE
    milestone_id: UUID | None
    valid_until: datetime | None  # the end of the goal's target day


def missing_milestone(goal: GoalState, *, now: datetime, timezone: str) -> MissingMilestone | None:
    """An active goal that cannot be planned as it stands: a target date with no milestone due
    on or before it, or an open milestone without an estimate."""
    if goal.status is not GoalStatus.ACTIVE:
        return None
    until = None
    if goal.target_date is not None:
        until = day_start(goal.target_date + DAY, timezone)
        if until <= now:
            return None  # past its date: a check-in, not a planning gap
    open_now = goal.open_milestones
    bare = [m for m in open_now if m.estimate_hours is None or m.estimate_hours <= 0]
    if bare:
        return MissingMilestone(goal.goal_id, NO_ESTIMATE, bare[0].milestone_id, until)
    if goal.target_date is None:
        return None
    target = goal.target_date
    before = [
        m
        for m in open_now
        if m.due is not None
        and (m.due.astimezone(zone(timezone)).date() if isinstance(m.due, datetime) else m.due)
        <= target
    ]
    if before:
        return None
    return MissingMilestone(goal.goal_id, NO_MILESTONE_BEFORE, None, until)


# --- conflicts and slack ------------------------------------------------------------------------


@dataclass(frozen=True)
class Competition:
    """Two goals competing for the same free time (REQ-4.13-15)."""

    goal_ids: tuple[UUID, UUID]  # sorted
    milestone_ids: tuple[UUID, UUID]  # each goal's next dated milestone, in goal order
    deadline: datetime  # the earlier of the two deadlines
    remaining_hours: float  # what both need before ``deadline``
    available_hours: float  # the shared free time before ``deadline``
    shortfall_hours: float
    resolution: ResolutionOption
    deferred_goal_id: UUID | None  # the goal that waits, for ``defer_other``
    reasons: tuple[str, ...] = (COMBINED,)


@dataclass(frozen=True)
class ScheduledSession:
    session_id: UUID
    goal_id: UUID
    milestone_id: UUID | None
    start: datetime
    end: datetime


@dataclass(frozen=True)
class Overlap:
    """A scheduled session that collides with a busy event or another session."""

    session_id: UUID
    goal_id: UUID
    event_id: UUID | None
    other_session_id: UUID | None
    other_goal_id: UUID | None
    starts: datetime  # the earlier start: after it the conflict is moot
    reasons: tuple[str, ...]
    resolution: ResolutionOption = ResolutionOption.MOVE_SESSION


@dataclass(frozen=True)
class SlackRisk:
    """Goal slack below zero at one milestone's deadline (``deadline_at_risk``)."""

    goal_id: UUID
    milestone_id: UUID
    deadline: datetime
    remaining_hours: float  # this milestone and the goal's open ones due before it
    available_hours: float
    slack_hours: float
    check_in_only: bool  # a changed or abandoned goal: never a nudge (REQ-4.15-11)
    goal_status: GoalStatus


def _free(request: PlanningRequest, start: datetime, end: datetime) -> list[Interval]:
    """Planning hours (or the whole day) minus quiet hours and busy blocks, in [start, end)."""
    tz = ZoneInfo(request.timezone)
    allowed = av.allowed(
        zone=tz, start=start, end=end, quiet=request.quiet, work_windows=request.work_windows
    )
    return av.subtract(allowed, ((b.start, b.end) for b in request.busy))


def _hours_until(request: PlanningRequest, until: datetime) -> float:
    if until <= request.now:
        return 0.0
    return round(av.hours(_free(request, request.now, until)), 4)


def _dated(milestones: Iterable[OpenMilestone]) -> list[tuple[datetime, OpenMilestone]]:
    """The milestones that have a deadline, with it, earliest first."""
    found = [(m.limit, m) for m in milestones if m.limit is not None]
    return sorted(found, key=lambda x: (x[0], x[1].order_index, str(x[1].milestone_id)))


def _resolution(
    a: GoalInput,
    b: GoalInput,
    limits: tuple[datetime, datetime],
    shortfall: float,
    combined: float,
    config: DriftConfig,
) -> tuple[ResolutionOption, UUID | None]:
    pa, pb = _PRIORITY[a.priority], _PRIORITY[b.priority]
    if pa != pb:
        return ResolutionOption.DEFER_OTHER, (b.goal_id if pa > pb else a.goal_id)
    if limits[0] != limits[1]:
        return ResolutionOption.DEFER_OTHER, (b.goal_id if limits[0] < limits[1] else a.goal_id)
    if shortfall <= config.reduce_scope_share * combined:
        return ResolutionOption.EXTEND, None
    return ResolutionOption.REDUCE_SCOPE, None


def competitions(
    request: PlanningRequest,
    planning: PlanningConfig,
    *,
    until: datetime | None = None,
    config: DriftConfig | None = None,
) -> list[Competition]:
    """Pairs of active goals whose next dated milestones together need more hours than the free
    time before the earlier deadline (REQ-4.13-15). The later milestone needs before that
    deadline only what the free time between the two deadlines cannot hold, and a pair competes
    only when it needs some: otherwise the earlier milestone is short on its own (an infeasible
    milestone, not a conflict). ``until``: only deadlines up to it (a need rule's window)."""
    config = config or default_config()
    tz = ZoneInfo(request.timezone)
    state = current_state(request.goals, request.observations, tz, planning)
    goals = {g.goal_id: g for g in state.goals}
    nexts = []
    for goal_id in sorted(goals, key=str):
        dated = _dated(m for m in state.milestones if m.goal_id == goal_id)
        if dated and dated[0][0] > request.now:
            nexts.append(dated[0])
    out = []
    for i, (la, ma) in enumerate(nexts):
        for lb, mb in nexts[i + 1 :]:
            (deadline, first), (end, later) = sorted(
                ((la, ma), (lb, mb)), key=lambda x: (x[0], str(x[1].goal_id))
            )
            if until is not None and deadline > until:
                continue
            available = _hours_until(request, deadline)
            between = av.hours(_free(request, deadline, end)) if end > deadline else 0.0
            needed = max(0.0, later.remaining_hours - between)
            combined = round(first.remaining_hours + needed, 4)
            if needed <= 0 or combined <= available:
                continue
            shortfall = round(combined - available, 4)
            a, b = goals[ma.goal_id], goals[mb.goal_id]
            resolution, deferred = _resolution(a, b, (la, lb), shortfall, combined, config)
            out.append(
                Competition(
                    goal_ids=(ma.goal_id, mb.goal_id),
                    milestone_ids=(ma.milestone_id, mb.milestone_id),
                    deadline=deadline,
                    remaining_hours=combined,
                    available_hours=available,
                    shortfall_hours=shortfall,
                    resolution=resolution,
                    deferred_goal_id=deferred,
                )
            )
    return out


def plan_conflicts(
    request: PlanningRequest, planning: PlanningConfig, config: DriftConfig | None = None
) -> list[PlanConflict]:
    """The goal competitions of a planning request, as a proposal's ``conflicts`` (REQ-4.13-15):
    each cites both goals' evidence and carries its suggested resolution. A pair with no
    evidence to cite is left out (the contract requires one)."""
    evidence = {g.goal_id: g.evidence_ids for g in request.goals}
    out = []
    for c in competitions(request, planning, until=request.horizon_end, config=config):
        cited = list(dict.fromkeys(e for g in c.goal_ids for e in evidence.get(g, ())))[:20]
        if not cited:
            continue
        out.append(
            PlanConflict(
                kind=PlanConflictKind.GOAL_COMPETITION,
                goal_ids=list(c.goal_ids),
                shortfall_hours=c.shortfall_hours,
                suggested_resolution=c.resolution,
                evidence_ids=cited,
            )
        )
    return out


def overlaps(
    sessions: Sequence[ScheduledSession],
    busy: Sequence[BusyBlock],
    *,
    now: datetime,
    until: datetime,
) -> list[Overlap]:
    """Scheduled sessions that overlap a busy calendar event or another scheduled session, and
    whose earlier start is still ahead (and no later than ``until``)."""
    out = []
    ordered = sorted(sessions, key=lambda s: (s.start, str(s.session_id)))
    for s in ordered:
        for b in sorted(busy, key=lambda b: (b.start, str(b.event_id))):
            first = min(s.start, b.start)
            if b.event_id is None or not (b.start < s.end and s.start < b.end):
                continue
            if now < first <= until:
                out.append(
                    Overlap(
                        s.session_id, s.goal_id, b.event_id, None, None, first, (OVERLAPS_EVENT,)
                    )
                )
    for i, s in enumerate(ordered):
        for o in ordered[i + 1 :]:
            first = min(s.start, o.start)
            if o.start < s.end and s.start < o.end and now < first <= until:
                reasons = (OVERLAPS_SESSION,)
                out.append(
                    Overlap(s.session_id, s.goal_id, None, o.session_id, o.goal_id, first, reasons)
                )
    return out


def slack_risks(
    request: PlanningRequest, planning: PlanningConfig, *, until: datetime | None = None
) -> list[SlackRisk]:
    """Each open milestone where the goal's slack is below zero: the goal's open work due by the
    milestone's deadline needs more hours than are free before it. Active goals are nudged;
    changed and abandoned goals are measured as if active but marked ``check_in_only``
    (REQ-4.15-11), as is an active goal whose own date has passed."""
    tz = ZoneInfo(request.timezone)
    statuses = {g.goal_id: g.status for g in request.goals}
    measured = tuple(
        replace(g, status=GoalStatus.ACTIVE) if g.status in CHECK_IN_STATUSES else g
        for g in request.goals
    )
    state = current_state(measured, request.observations, tz, planning)
    out = []
    for goal in state.goals:
        status = statuses[goal.goal_id]
        own = [d for d in goal.deadlines if not d.superseded]
        goal_passed = any(deadline_instant(d.due, tz) <= request.now for d in own)
        mine = _dated(m for m in state.milestones if m.goal_id == goal.goal_id)
        for limit, m in mine:
            if limit <= request.now or (until is not None and limit > until):
                continue  # overdue is drift's; beyond the window is not looked at
            remaining = round(sum(o.remaining_hours for lo, o in mine if lo <= limit), 4)
            available = _hours_until(request, limit)
            slack = round(available - remaining, 4)
            if slack >= 0:
                continue
            out.append(
                SlackRisk(
                    goal_id=goal.goal_id,
                    milestone_id=m.milestone_id,
                    deadline=limit,
                    remaining_hours=remaining,
                    available_hours=available,
                    slack_hours=slack,
                    check_in_only=status in CHECK_IN_STATUSES or goal_passed,
                    goal_status=status,
                )
            )
    return out
