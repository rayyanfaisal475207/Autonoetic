"""What the planning engine reads and what it returns: plain, frozen values, no database rows.

The caller (the Planning Agent, M3-08) reads the user's current goals, milestones, free/busy,
quiet hours and active observations and hands them over as a :class:`PlanningRequest`. The
engine never reads or writes storage, never calls a model and never reads the clock: the
request's ``now`` is the only time it knows. The same request gives the same result
(QUAL-06), whatever order its lists are in.
"""

from dataclasses import dataclass, field
from datetime import date, datetime, time
from uuid import UUID

from autonoetic_contracts.behaviour import Observation
from autonoetic_contracts.goals import GoalPriority, GoalStatus, MilestoneStatus
from autonoetic_contracts.planning import ResolutionOption

Interval = tuple[datetime, datetime]  # [start, end), timezone-aware


@dataclass(frozen=True)
class Deadline:
    """One recorded deadline. A deadline that was replaced is ``superseded`` and is never
    planned against (REQ-4.13-06); of the current ones, the latest recorded wins.

    A date-only deadline (``date``) means the end of that day in the user's zone."""

    due: datetime | date
    recorded_at: datetime
    superseded: bool = False
    evidence_ids: tuple[UUID, ...] = ()


@dataclass(frozen=True)
class MilestoneInput:
    milestone_id: UUID
    title: str
    status: MilestoneStatus
    order_index: int = 0
    estimate_hours: float | None = None
    done_hours: float = 0.0  # effort already reported at checkpoints
    depends_on: tuple[UUID, ...] = ()
    deadlines: tuple[Deadline, ...] = ()
    evidence_ids: tuple[UUID, ...] = ()


@dataclass(frozen=True)
class GoalInput:
    """A goal with its milestones. ``evidence_ids`` are what the plan cites for the goal: the
    evidence of an extracted goal, or, for a goal the user stated, the ``goal_events`` record of
    its confirmation. A milestone with nothing to cite is not planned (REQ-4.13-09)."""

    goal_id: UUID
    title: str
    status: GoalStatus
    milestones: tuple[MilestoneInput, ...] = ()
    priority: GoalPriority = GoalPriority.NORMAL
    project_entity_id: UUID | None = None
    deadlines: tuple[Deadline, ...] = ()  # the goal's target date and its history
    evidence_ids: tuple[UUID, ...] = ()


@dataclass(frozen=True)
class BusyBlock:
    """A busy calendar block from free/busy, [start, end)."""

    start: datetime
    end: datetime
    event_id: UUID | None = None


@dataclass(frozen=True)
class QuietWindow:
    """Quiet hours as a local wall-clock window, which may wrap past midnight (22:00–07:00)."""

    start: time
    end: time


@dataclass(frozen=True)
class WorkWindow:
    """Optional planning hours: on these weekdays (0 is Monday), from ``start`` to ``end``."""

    days: frozenset[int]
    start: time
    end: time


@dataclass(frozen=True)
class PlanningRequest:
    now: datetime
    horizon_end: datetime
    timezone: str  # IANA zone of the user
    goals: tuple[GoalInput, ...]
    busy: tuple[BusyBlock, ...] = ()
    quiet: QuietWindow | None = None
    work_windows: tuple[WorkWindow, ...] = ()  # none: any time outside quiet hours
    observations: tuple[Observation, ...] = ()  # only active ones are read (REQ-4.14-05)
    stated_work_times: tuple[str, ...] = ()  # parts of the day the user stated: they win
    parts_of_day: dict[str, tuple[int, int]] = field(default_factory=dict)  # behaviour config


# --- results -------------------------------------------------------------------------------


@dataclass(frozen=True)
class Excluded:
    """A goal or milestone left out of the plan, and why (``GOAL_COMPLETED``, ``NO_ESTIMATE``,
    ``DEPENDENCY_NOT_PLANNABLE`` and so on)."""

    goal_id: UUID
    milestone_id: UUID | None
    reason: str


@dataclass(frozen=True)
class GoalSlack:
    """REQ-4.13-07 for one goal: hours up to its deadline (or the planning lookahead)."""

    goal_id: UUID
    deadline: datetime | None
    remaining_hours: float
    available_hours: float
    slack_hours: float
    observation_ids: tuple[UUID, ...] = ()


@dataclass(frozen=True)
class PlannedSession:
    session_id: UUID
    goal_id: UUID
    milestone_id: UUID
    start: datetime
    end: datetime
    reason_codes: tuple[str, ...]
    evidence_ids: tuple[UUID, ...]
    observation_ids: tuple[UUID, ...] = ()

    @property
    def minutes(self) -> float:
        return (self.end - self.start).total_seconds() / 60


@dataclass(frozen=True)
class InfeasibleItem:
    """A milestone that cannot be fitted before its deadline (REQ-4.13-10)."""

    milestone_id: UUID
    goal_id: UUID
    deadline: datetime
    remaining_hours: float
    placed_hours: float
    available_hours: float
    shortfall_hours: float
    reason: str  # NOT_ENOUGH_TIME, OVERDUE or DEPENDENCY_SHORTFALL
    options: tuple[ResolutionOption, ...]
    evidence_ids: tuple[UUID, ...]


@dataclass(frozen=True)
class Unscheduled:
    """Remaining effort left for later without being infeasible: no deadline, or a deadline
    past the lookahead."""

    milestone_id: UUID
    goal_id: UUID
    hours: float
    reason: str  # NO_DEADLINE or BEYOND_LOOKAHEAD


@dataclass(frozen=True)
class Plan:
    strategy: str
    summary: str
    sessions: tuple[PlannedSession, ...]  # inside the horizon: what is proposed
    infeasible: tuple[InfeasibleItem, ...]
    unscheduled: tuple[Unscheduled, ...]
    factors: dict[str, float]
    score: float
    lookahead_sessions: int  # sessions placed after the horizon (feasibility only)


@dataclass(frozen=True)
class PlanResult:
    best: Plan
    runner_up: Plan | None  # None only when no distinct plan exists
    losing_factors: dict[str, float]  # runner-up minus best, for "Why not X"
    slack: tuple[GoalSlack, ...]
    excluded: tuple[Excluded, ...]
    horizon: Interval
    config_version: str
    placement_order: tuple[UUID, ...]  # milestones in the order they were placed
