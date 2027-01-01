"""``PlanProposal v1`` and its sessions: the secondary workflow's plan (SRS 4.13, MVP 3).

The Planning Agent and the constraint scheduler (C22) produce a proposal; it is stored as
``proposed`` until the user decides (REQ-4.13-17), session by session (REQ-4.13-11). The shape
follows the main plan's *Output — PlanProposal v1*.

Rules the schema enforces:

* every session carries at least one reason code and one evidence ID (REQ-4.13-09), lies
  inside the horizon, belongs to a goal the proposal considered, and does not overlap another
  session of the same plan;
* an infeasible milestone has a positive shortfall in hours and only the options extend,
  reduce scope and defer other (REQ-4.13-10);
* a goal-competition conflict names at least two goals, and every conflict comes with a
  suggested resolution (REQ-4.13-15);
* the runner-up keeps its losing factors (REQ-4.13-08, for "Why not X");
* ``accepted`` and ``partially_accepted`` follow from the sessions' decisions.

What the schema cannot check, the scheduler does: busy and quiet time, the 45–120 minute
session length (P), at most two sessions per goal per day (P) and the 15-minute buffers
(REQ-4.13-08), and that the Planning Agent created no provider object (REQ-4.13-16): a session
reaches a calendar only through a separate confirmed action (MVP 4).
"""

from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, Field, model_validator

from autonoetic_contracts._common import (
    ConfigVersion,
    EvidenceIds,
    FactorName,
    OptionalEvidenceIds,
    ReasonCodes,
    Record,
    ShortText,
    check_window,
)

PLAN_PROPOSAL_SCHEMA_VERSION: Literal["1.0"] = "1.0"

Hours = Annotated[float, Field(gt=0.0, le=10000.0)]


class PlanTrigger(StrEnum):
    """What started the planning run (REQ-4.13-05)."""

    WEEKLY_WINDOW = "weekly_window"
    DAILY_CHECK = "daily_check"
    DEADLINE_CHANGED = "deadline_changed"
    GOAL_STALLED = "goal_stalled"
    MISSING_MILESTONE = "missing_milestone"
    SCHEDULE_CONFLICT = "schedule_conflict"
    FREE_TIME = "free_time"  # at least 2 hours newly free within 48 hours
    USER_REQUEST = "user_request"  # "Plan my week"
    # A fact the open plan cites was corrected, replaced or deleted (REQ-4.7-16): the plan is
    # made again from the current state.
    EVIDENCE_CHANGED = "evidence_changed"


class PlanStatus(StrEnum):
    PROPOSED = "proposed"
    ACCEPTED = "accepted"
    PARTIALLY_ACCEPTED = "partially_accepted"
    REJECTED = "rejected"
    SUPERSEDED = "superseded"  # state changed and the plan was refreshed (REQ-4.13-12)
    EXPIRED = "expired"


class SessionDecision(StrEnum):
    """The user's decision on one session (REQ-4.13-11)."""

    ACCEPT = "accept"
    EDIT = "edit"  # accepted with the user's own times
    REJECT = "reject"


class PlanSessionStatus(StrEnum):
    PROPOSED = "proposed"
    SCHEDULED = "scheduled"  # accepted or edited: only these are scheduled
    REJECTED = "rejected"
    DONE = "done"
    MISSED = "missed"
    CANCELLED = "cancelled"


class ResolutionOption(StrEnum):
    EXTEND = "extend"
    REDUCE_SCOPE = "reduce_scope"
    DEFER_OTHER = "defer_other"
    MOVE_SESSION = "move_session"  # for an overlap with an event or another session


INFEASIBLE_OPTIONS: frozenset[ResolutionOption] = frozenset(
    {ResolutionOption.EXTEND, ResolutionOption.REDUCE_SCOPE, ResolutionOption.DEFER_OTHER}
)
"""The options REQ-4.13-10 offers for a milestone that cannot be scheduled."""


class PlanConflictKind(StrEnum):
    GOAL_COMPETITION = "goal_competition"  # remaining effort exceeds the shared free time
    SESSION_OVERLAP = "session_overlap"  # a session overlaps an event or another session


class PlanSession(Record):
    """``plan_sessions``: one proposed work session (REQ-4.13-08, -09, -11)."""

    session_id: UUID
    goal_id: UUID
    milestone_id: UUID | None = None
    start: AwareDatetime
    end: AwareDatetime
    reason_codes: ReasonCodes  # e.g. DEADLINE_RISK, PREFERRED_WINDOW
    evidence_ids: EvidenceIds
    observation_ids: Annotated[list[UUID], Field(max_length=20)] = Field(default_factory=list)
    status: PlanSessionStatus = PlanSessionStatus.PROPOSED
    decision: SessionDecision | None = None
    decided_at: AwareDatetime | None = None

    @model_validator(mode="after")
    def _rules(self) -> "PlanSession":
        check_window(self.start, self.end, "a session")
        if (self.decision is None) != (self.decided_at is None):
            raise ValueError("decision and decided_at are set together")
        if self.decision is None:
            if self.status is not PlanSessionStatus.PROPOSED:
                raise ValueError("an undecided session is 'proposed'")
        elif self.decision is SessionDecision.REJECT:
            if self.status is not PlanSessionStatus.REJECTED:
                raise ValueError("a rejected session has status 'rejected'")
        elif self.status in (PlanSessionStatus.PROPOSED, PlanSessionStatus.REJECTED):
            raise ValueError("an accepted or edited session is scheduled or later")
        return self

    @property
    def minutes(self) -> float:
        return (self.end - self.start).total_seconds() / 60


class PlanConflict(Record):
    kind: PlanConflictKind
    goal_ids: Annotated[list[UUID], Field(min_length=1, max_length=20)]
    session_ids: Annotated[list[UUID], Field(max_length=50)] = Field(default_factory=list)
    calendar_event_ids: Annotated[list[UUID], Field(max_length=50)] = Field(default_factory=list)
    shortfall_hours: Hours | None = None
    suggested_resolution: ResolutionOption
    evidence_ids: EvidenceIds

    @model_validator(mode="after")
    def _rules(self) -> "PlanConflict":
        if self.kind is PlanConflictKind.GOAL_COMPETITION and len(set(self.goal_ids)) < 2:
            raise ValueError("a goal competition names at least two goals")
        if self.kind is PlanConflictKind.SESSION_OVERLAP and not (
            self.session_ids or self.calendar_event_ids
        ):
            raise ValueError("an overlap names the sessions or events involved")
        return self


class InfeasibleMilestone(Record):
    """A milestone the scheduler could not fit before its due date (REQ-4.13-10)."""

    milestone_id: UUID
    goal_id: UUID
    shortfall_hours: Hours
    options: Annotated[list[ResolutionOption], Field(min_length=1, max_length=3)]
    evidence_ids: OptionalEvidenceIds = Field(default_factory=list)

    @model_validator(mode="after")
    def _options(self) -> "InfeasibleMilestone":
        if not set(self.options) <= INFEASIBLE_OPTIONS:
            raise ValueError("options are extend, reduce_scope and defer_other only")
        if len(set(self.options)) != len(self.options):
            raise ValueError("each option is listed once")
        return self


class PlanRunnerUp(Record):
    """The second-best plan, kept for "Why not X" (REQ-4.13-08, REQ-4.10-05)."""

    summary: ShortText  # e.g. "Defer milestone 'Chapter 3' to next week"
    sessions: Annotated[list[PlanSession], Field(max_length=100)] = Field(default_factory=list)
    losing_factors: Annotated[dict[FactorName, float], Field(min_length=1, max_length=20)]


class PlanAssumption(Record):
    text: ShortText  # e.g. "Estimate for 'Chapter 3' is user-provided"
    evidence_ids: OptionalEvidenceIds = Field(default_factory=list)


class PlanProposal(Record):
    """``PlanProposal v1`` (REQ-4.13-17), stored in ``plan_proposals``."""

    schema_version: Literal["1.0"] = PLAN_PROPOSAL_SCHEMA_VERSION
    proposal_id: UUID
    status: PlanStatus = PlanStatus.PROPOSED
    trigger: PlanTrigger
    horizon: tuple[AwareDatetime, AwareDatetime]
    goals_considered: Annotated[list[UUID], Field(min_length=1, max_length=50)]
    sessions: Annotated[list[PlanSession], Field(max_length=100)] = Field(default_factory=list)
    conflicts: Annotated[list[PlanConflict], Field(max_length=50)] = Field(default_factory=list)
    infeasible: Annotated[list[InfeasibleMilestone], Field(max_length=100)] = Field(
        default_factory=list
    )
    runner_up: PlanRunnerUp | None = None
    assumptions: Annotated[list[PlanAssumption], Field(max_length=20)] = Field(default_factory=list)
    generated_at: AwareDatetime
    agent_run_id: UUID | None = None
    config_version: ConfigVersion

    @model_validator(mode="after")
    def _rules(self) -> "PlanProposal":
        start, end = self.horizon
        check_window(start, end, "the horizon")
        goals = set(self.goals_considered)
        if len(goals) != len(self.goals_considered):
            raise ValueError("goals_considered lists each goal once")
        _check_sessions(self.sessions, goals, start, end)
        if self.runner_up is not None:
            _check_sessions(self.runner_up.sessions, goals, start, end)
        for item in self.infeasible:
            if item.goal_id not in goals:
                raise ValueError("an infeasible milestone belongs to a goal considered")
        if len({i.milestone_id for i in self.infeasible}) != len(self.infeasible):
            raise ValueError("each infeasible milestone is listed once")
        for conflict in self.conflicts:
            if not set(conflict.goal_ids) <= goals:
                raise ValueError("a conflict names goals the proposal considered")
        self._status_matches_decisions()
        return self

    def _status_matches_decisions(self) -> None:
        decided = [s for s in self.sessions if s.decision is not None]
        taken = [s for s in decided if s.decision is not SessionDecision.REJECT]
        if self.status is PlanStatus.ACCEPTED and (
            not self.sessions or len(taken) != len(self.sessions)
        ):
            raise ValueError("an accepted plan has every session accepted or edited")
        if self.status is PlanStatus.PARTIALLY_ACCEPTED and not (
            taken and len(taken) < len(self.sessions)
        ):
            raise ValueError("a partially accepted plan has some sessions taken, not all")
        if self.status is PlanStatus.REJECTED and taken:
            raise ValueError("a rejected plan has no accepted session")

    def evidence_ids(self) -> set[UUID]:
        """Every evidence ID the proposal cites (for the grounding and permission checks)."""
        found: set[UUID] = set()
        groups: list[list[PlanSession] | list[PlanConflict] | list[InfeasibleMilestone]] = [
            self.sessions,
            self.conflicts,
            self.infeasible,
        ]
        if self.runner_up is not None:
            groups.append(self.runner_up.sessions)
        for group in groups:
            for item in group:
                found.update(item.evidence_ids)
        for assumption in self.assumptions:
            found.update(assumption.evidence_ids)
        return found


def _check_sessions(
    sessions: list[PlanSession], goals: set[UUID], start: datetime, end: datetime
) -> None:
    ids = [s.session_id for s in sessions]
    if len(set(ids)) != len(ids):
        raise ValueError("session IDs are unique within a plan")
    for session in sessions:
        if session.goal_id not in goals:
            raise ValueError("a session belongs to a goal the proposal considered")
        if session.start < start or session.end > end:
            raise ValueError("a session lies inside the horizon")
    live = sorted(
        (s for s in sessions if s.status is not PlanSessionStatus.REJECTED),
        key=lambda s: s.start,
    )
    for before, after in zip(live, live[1:], strict=False):
        if after.start < before.end:
            raise ValueError("sessions of one plan do not overlap")
