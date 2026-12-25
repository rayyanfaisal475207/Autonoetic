"""Goals, milestones, checkpoints and the canonical task (SRS 4.13, REQ-4.6-02, MVP 3).

The goal lifecycle (main plan, *Goal lifecycle*): a goal starts as a ``draft`` (created by the
user, the onboarding interview or a confirmed extraction) and becomes ``active`` only once the
user confirms it and its completion condition (REQ-4.13-02). Status changes come only from the
user or verified provider state; the Planning Agent never completes anything (REQ-4.13-16).

Rules the schema enforces:

* an active, paused or completed goal has a confirmed completion condition (REQ-4.13-02);
* a milestone has a positive estimate and never depends on itself (REQ-4.13-03); the DAG,
  the goal-window and the unique-title checks across milestones are ``check_milestones``;
* a checkpoint's status follows from its report (done → met, partly → partially_met,
  not done → missed, skip → not_applicable), and a pending checkpoint has no report
  (REQ-4.13-12);
* a task's due value matches its ``due_precision``: a date-only due never gains a time
  (REQ-4.6-02); a task is done only with a completion time, and a passed due date never
  implies completion (REQ-4.13-13): ``overdue`` is computed, never stored.

``GoalMilestone`` is the goal's milestone. It has that name because ``briefs.Milestone`` (a
cited project milestone inside a meeting brief) already exists in the API's schemas.
"""

from datetime import date, datetime
from enum import StrEnum
from typing import Annotated
from uuid import UUID

from pydantic import AwareDatetime, Field, model_validator

from autonoetic_contracts._common import (
    OptionalEvidenceIds,
    Record,
    ShortText,
    Text,
    check_due_precision,
)
from autonoetic_contracts.extraction import TemporalPrecision

Title = Annotated[str, Field(min_length=1, max_length=200)]
RowVersion = Annotated[int, Field(ge=1)]


class GoalStatus(StrEnum):
    """REQ-4.13-01."""

    DRAFT = "draft"
    ACTIVE = "active"
    PAUSED = "paused"
    COMPLETED = "completed"
    CHANGED = "changed"
    ABANDONED = "abandoned"


GOAL_TRANSITIONS: dict[GoalStatus, frozenset[GoalStatus]] = {
    GoalStatus.DRAFT: frozenset({GoalStatus.ACTIVE}),
    GoalStatus.ACTIVE: frozenset(
        {GoalStatus.PAUSED, GoalStatus.COMPLETED, GoalStatus.CHANGED, GoalStatus.ABANDONED}
    ),
    GoalStatus.PAUSED: frozenset({GoalStatus.ACTIVE}),
    GoalStatus.CHANGED: frozenset({GoalStatus.ACTIVE}),
    GoalStatus.COMPLETED: frozenset(),
    GoalStatus.ABANDONED: frozenset(),
}
"""The goal state machine, exactly as the main plan draws it (*Goal lifecycle*). A draft the
user does not want is deleted, not moved to another status."""


def goal_transition_allowed(before: GoalStatus, after: GoalStatus) -> bool:
    return after in GOAL_TRANSITIONS[before]


PLANNABLE_GOAL_STATUSES: frozenset[GoalStatus] = frozenset({GoalStatus.ACTIVE})
"""Planning uses current state only: completed, changed and abandoned goals are excluded
(REQ-4.13-06), and drafts and paused goals are not planned."""


class GoalType(StrEnum):
    ONE_OFF = "one_off"
    RECURRING = "recurring"  # becomes a milestone series


class GoalPriority(StrEnum):
    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"


class GoalOrigin(StrEnum):
    USER = "user"
    ONBOARDING = "onboarding"  # REQ-4.13-04
    EXTRACTION_CONFIRMED = "extraction_confirmed"


class StatusActor(StrEnum):
    """Who may change a goal's or milestone's status (REQ-4.13-02)."""

    USER = "user"
    PROVIDER_VERIFIED = "provider_verified"  # e.g. a Google Task completed at the provider


class Goal(Record):
    """``goals``: a user's goal and its completion condition (REQ-4.13-01, -02)."""

    goal_id: UUID
    title: Title
    description: Text | None = None
    goal_type: GoalType = GoalType.ONE_OFF
    status: GoalStatus = GoalStatus.DRAFT
    target_date: date | None = None
    completion_condition: Text | None = None
    completion_condition_confirmed: bool = False
    project_entity_id: UUID | None = None
    priority: GoalPriority = GoalPriority.NORMAL
    origin: GoalOrigin
    evidence_ids: OptionalEvidenceIds = Field(default_factory=list)  # for an extracted goal
    created_at: AwareDatetime
    updated_at: AwareDatetime
    row_version: RowVersion = 1

    @model_validator(mode="after")
    def _confirmed_before_active(self) -> "Goal":
        if self.completion_condition_confirmed and self.completion_condition is None:
            raise ValueError("a confirmed completion condition needs its text")
        confirmed_statuses = {GoalStatus.ACTIVE, GoalStatus.PAUSED, GoalStatus.COMPLETED}
        if self.status in confirmed_statuses and not self.completion_condition_confirmed:
            raise ValueError(f"a {self.status.value!r} goal needs a confirmed completion condition")
        if self.origin is GoalOrigin.EXTRACTION_CONFIRMED and not self.evidence_ids:
            raise ValueError("a goal confirmed from extraction cites its evidence")
        if self.updated_at < self.created_at:
            raise ValueError("updated_at cannot be before created_at")
        return self


class MilestoneStatus(StrEnum):
    PROPOSED = "proposed"  # from the Planning Agent, until the user confirms (REQ-4.13-03)
    PLANNED = "planned"
    IN_PROGRESS = "in_progress"
    DONE = "done"
    SKIPPED = "skipped"
    OBSOLETE = "obsolete"


class GoalMilestone(Record):
    """``milestones``: one step of a goal (REQ-4.13-03)."""

    milestone_id: UUID
    goal_id: UUID
    order_index: Annotated[int, Field(ge=0)]
    title: Title
    due: AwareDatetime | date | None = None
    due_precision: TemporalPrecision = TemporalPrecision.NONE
    estimate_hours: Annotated[float, Field(gt=0.0, le=1000.0)] | None = None
    completion_condition: Text | None = None
    depends_on: Annotated[list[UUID], Field(max_length=50)] = Field(default_factory=list)
    status: MilestoneStatus = MilestoneStatus.PROPOSED
    status_actor: StatusActor | None = None  # who set a done or skipped status
    row_version: RowVersion = 1

    @model_validator(mode="after")
    def _rules(self) -> "GoalMilestone":
        check_due_precision(self.due, self.due_precision)
        if self.milestone_id in self.depends_on:
            raise ValueError("a milestone cannot depend on itself")
        if len(set(self.depends_on)) != len(self.depends_on):
            raise ValueError("depends_on lists each milestone once")
        closed = {MilestoneStatus.DONE, MilestoneStatus.SKIPPED}
        if (self.status in closed) != (self.status_actor is not None):
            raise ValueError("status_actor is set exactly when the milestone is done or skipped")
        return self


def check_milestones(
    milestones: list[GoalMilestone],
    *,
    window_start: date | None = None,
    window_end: date | None = None,
) -> list[str]:
    """The cross-milestone checks of REQ-4.13-03, as problem codes (empty when valid):
    ``DUPLICATE_TITLE``, ``UNKNOWN_DEPENDENCY``, ``DEPENDENCY_CYCLE``, ``OUTSIDE_GOAL_WINDOW``,
    ``MIXED_GOALS``. Dependencies point at milestones of the same goal in the list."""
    problems: list[str] = []
    if len({m.goal_id for m in milestones}) > 1:
        problems.append("MIXED_GOALS")
    titles = [m.title.casefold().strip() for m in milestones]
    if len(set(titles)) != len(titles):
        problems.append("DUPLICATE_TITLE")
    ids = {m.milestone_id for m in milestones}
    if any(dep not in ids for m in milestones for dep in m.depends_on):
        problems.append("UNKNOWN_DEPENDENCY")
    elif _has_cycle({m.milestone_id: m.depends_on for m in milestones}):
        problems.append("DEPENDENCY_CYCLE")
    for m in milestones:
        if m.due is None:
            continue
        day = m.due.date() if isinstance(m.due, datetime) else m.due
        if (window_start is not None and day < window_start) or (
            window_end is not None and day > window_end
        ):
            problems.append("OUTSIDE_GOAL_WINDOW")
            break
    return problems


def _has_cycle(edges: dict[UUID, list[UUID]]) -> bool:
    visiting: set[UUID] = set()
    done: set[UUID] = set()

    def visit(node: UUID) -> bool:
        if node in done:
            return False
        if node in visiting:
            return True
        visiting.add(node)
        if any(visit(dep) for dep in edges.get(node, [])):
            return True
        visiting.discard(node)
        done.add(node)
        return False

    return any(visit(node) for node in edges)


class CheckpointTrigger(StrEnum):
    SESSION_END = "session_end"
    MILESTONE_DUE = "milestone_due"


class CheckpointReport(StrEnum):
    """The user's answer (REQ-4.13-12): done, partly, not done, skip."""

    DONE = "done"
    PARTLY = "partly"
    NOT_DONE = "not_done"
    SKIP = "skip"


class CheckpointStatus(StrEnum):
    PENDING = "pending"
    MET = "met"
    PARTIALLY_MET = "partially_met"
    MISSED = "missed"
    NOT_APPLICABLE = "not_applicable"


CHECKPOINT_STATUS_FOR_REPORT: dict[CheckpointReport, CheckpointStatus] = {
    CheckpointReport.DONE: CheckpointStatus.MET,
    CheckpointReport.PARTLY: CheckpointStatus.PARTIALLY_MET,
    CheckpointReport.NOT_DONE: CheckpointStatus.MISSED,
    CheckpointReport.SKIP: CheckpointStatus.NOT_APPLICABLE,
}


class CheckpointSource(StrEnum):
    USER = "user"
    PROVIDER_VERIFIED = "provider_verified"  # a linked Google Task completed at the provider


class Checkpoint(Record):
    """``checkpoints``: progress asked at a session end or a milestone due date (REQ-4.13-12)."""

    checkpoint_id: UUID
    goal_id: UUID
    milestone_id: UUID | None = None
    session_id: UUID | None = None
    trigger: CheckpointTrigger
    planned_for: AwareDatetime
    status: CheckpointStatus = CheckpointStatus.PENDING
    report: CheckpointReport | None = None
    report_source: CheckpointSource | None = None
    reported_at: AwareDatetime | None = None
    evidence_id: UUID | None = None  # the provider evidence of a verified completion

    @model_validator(mode="after")
    def _report_matches_status(self) -> "Checkpoint":
        if self.trigger is CheckpointTrigger.SESSION_END and self.session_id is None:
            raise ValueError("a session-end checkpoint names its session")
        if self.trigger is CheckpointTrigger.MILESTONE_DUE and self.milestone_id is None:
            raise ValueError("a milestone-due checkpoint names its milestone")
        reported = (self.report, self.report_source, self.reported_at)
        if self.status is CheckpointStatus.PENDING:
            if any(value is not None for value in reported):
                raise ValueError("a pending checkpoint has no report")
            return self
        if self.report is None or self.report_source is None or self.reported_at is None:
            raise ValueError("a reported checkpoint has its report, source and time")
        if CHECKPOINT_STATUS_FOR_REPORT[self.report] is not self.status:
            raise ValueError(f"report {self.report.value!r} does not give {self.status.value!r}")
        verified = self.report_source is CheckpointSource.PROVIDER_VERIFIED
        if verified and (self.report is not CheckpointReport.DONE or self.evidence_id is None):
            raise ValueError("a provider-verified checkpoint is 'done' and cites evidence")
        return self


class TaskStatus(StrEnum):
    OPEN = "open"
    DONE = "done"
    CANCELLED = "cancelled"  # also a task deleted at the provider (REQ-4.6-03)


class Task(Record):
    """``tasks``: the canonical task, provider-linked when synced from Google Tasks.

    Completion, reopening, cancellation and due changes create new versions (main plan,
    *Temporal tasks*); ``row_version`` counts them.
    """

    task_id: UUID
    title: Title
    status: TaskStatus = TaskStatus.OPEN
    due: AwareDatetime | date | None = None
    due_precision: TemporalPrecision = TemporalPrecision.NONE
    completed_at: AwareDatetime | None = None
    goal_id: UUID | None = None
    milestone_id: UUID | None = None
    source_item_id: UUID | None = None
    provider_task_id: Annotated[str, Field(min_length=1, max_length=128)] | None = None
    notes: ShortText | None = None
    created_at: AwareDatetime
    updated_at: AwareDatetime
    row_version: RowVersion = 1

    @model_validator(mode="after")
    def _rules(self) -> "Task":
        check_due_precision(self.due, self.due_precision)
        if (self.status is TaskStatus.DONE) != (self.completed_at is not None):
            raise ValueError("completed_at is set exactly when the task is done")
        if (self.provider_task_id is None) != (self.source_item_id is None):
            raise ValueError("a provider-linked task has both source_item_id and provider_task_id")
        if self.updated_at < self.created_at:
            raise ValueError("updated_at cannot be before created_at")
        return self

    def is_overdue(self, now: datetime) -> bool:
        """Open and past its due (end of the due day for a date-only due, in UTC unless the
        caller passes ``now`` in the user's zone). Overdue triggers a check-in; it never
        implies completion (REQ-4.13-13)."""
        if self.status is not TaskStatus.OPEN or self.due is None:
            return False
        if isinstance(self.due, datetime):
            return now > self.due
        return now.date() > self.due
