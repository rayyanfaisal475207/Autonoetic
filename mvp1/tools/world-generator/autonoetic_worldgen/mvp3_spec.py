"""The MVP 3 input of a world: ``spec/mvp3/*.yaml`` (M3-19; mvp3/WORK_PLAN.md §3).

* ``profile.yaml`` — quiet hours, planning hours, notification modes and mutes, and the goals
  with their milestones, completion conditions and status history;
* ``tasks.yaml`` — Google Tasks lists and tasks, and what happens to them over time;
* ``contacts.yaml`` — Google Contacts (names, email addresses and organizations only);
* ``github.yaml`` — the repositories of the GitHub App installation, issues, pull requests,
  commits and releases;
* ``activity.yaml`` — what the user did in the app: sessions, briefs opened, answers to
  suggestions, commitments marked done, accepted plan sessions;
* ``cases.yaml`` — the proactive, silence, planning and counterfactual cases. A case names its
  moment and subject and the decision its author expects; everything else in the gold is
  derived from the world by the reference rules (``mvp3_rules.py``), and a case whose authored
  expectation differs from the derived one fails the build.

There is no ledger file: every value a task, contact or repository shows gets its ledger
statement from the fixture itself, held only while the fixture shows it (``mvp3_sources.py``).
"""

from datetime import date, time
from pathlib import Path
from typing import Annotated, Any, Literal

from autonoetic_contracts.goals import (
    CheckpointReport,
    GoalOrigin,
    GoalPriority,
    GoalStatus,
    GoalType,
)
from autonoetic_contracts.notifications import DeliveryLevel, NotificationMode
from autonoetic_contracts.planning import PlanTrigger
from autonoetic_contracts.proactive import NeedType
from autonoetic_contracts.worlds import Slug
from pydantic import AwareDatetime, Field, model_validator

from autonoetic_worldgen.spec import _Spec, _yaml

MVP3_SPEC_DIR = "mvp3"
Day = Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
DAYS: tuple[Day, ...] = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
Text = Annotated[str, Field(min_length=1, max_length=300)]


def _ordered(items: list[Any], what: str) -> None:
    if any(b.at < a.at for a, b in zip(items, items[1:], strict=False)):
        raise ValueError(f"{what} must be in time order")


# --- profile and goals ------------------------------------------------------------------------


class QuietHours(_Spec):
    start: time  # local; the range usually crosses midnight
    end: time


class PlanningHours(_Spec):
    """When the user works on goals: the strict availability of the feasible planning cases."""

    days: Annotated[list[Day], Field(min_length=1)]
    start: time
    end: time

    @model_validator(mode="after")
    def _range(self) -> "PlanningHours":
        if self.end <= self.start:
            raise ValueError("planning hours end after they start, on the same day")
        return self


class ModeChange(_Spec):
    at: AwareDatetime
    mode: NotificationMode


class Mute(_Spec):
    at: AwareDatetime
    topic: Slug  # a goal, project, event, commitment or fact
    until: AwareDatetime | None = None


class StatusChange(_Spec):
    at: AwareDatetime
    status: GoalStatus
    reason: Text | None = None


class DueChange(_Spec):
    at: AwareDatetime
    due: date


class MilestoneReport(_Spec):
    """A checkpoint answer (REQ-4.13-12); ``remaining_hours`` is what the user says is left."""

    at: AwareDatetime
    report: CheckpointReport
    remaining_hours: Annotated[float, Field(ge=0)] | None = None


class MilestoneSpec(_Spec):
    milestone_id: Slug
    title: Annotated[str, Field(min_length=1, max_length=200)]
    due: date | None = None
    due_changes: list[DueChange] = Field(default_factory=list)
    estimate_hours: Annotated[float, Field(gt=0, le=1000)] | None = None
    completion_condition: Text | None = None
    depends_on: list[Slug] = Field(default_factory=list)
    reports: list[MilestoneReport] = Field(default_factory=list)
    done_at: AwareDatetime | None = None

    @model_validator(mode="after")
    def _times(self) -> "MilestoneSpec":
        _ordered(self.due_changes, f"{self.milestone_id}: due changes")
        _ordered(self.reports, f"{self.milestone_id}: reports")
        if self.done_at is not None and any(r.at > self.done_at for r in self.reports):
            raise ValueError(f"{self.milestone_id}: reported after it was done")
        return self


class GoalLinks(_Spec):
    """Items the user linked to the goal; the goal's project links its repository, documents
    and facts by itself."""

    events: list[str] = Field(default_factory=list)  # Google event IDs
    threads: list[Slug] = Field(default_factory=list)  # email thread IDs
    files: list[Slug] = Field(default_factory=list)  # Drive file keys


class GoalSpec(_Spec):
    goal_id: Slug
    title: Annotated[str, Field(min_length=1, max_length=200)]
    project: Slug | None = None
    goal_type: GoalType = GoalType.ONE_OFF
    priority: GoalPriority = GoalPriority.NORMAL
    origin: GoalOrigin = GoalOrigin.USER
    completion_condition: Text
    target_date: date | None = None
    created_at: AwareDatetime
    confirmed_at: AwareDatetime
    changes: list[StatusChange] = Field(default_factory=list)
    links: GoalLinks = Field(default_factory=GoalLinks)
    milestones: list[MilestoneSpec] = Field(default_factory=list)

    @model_validator(mode="after")
    def _rules(self) -> "GoalSpec":
        _ordered(self.changes, f"{self.goal_id}: status changes")
        if self.confirmed_at < self.created_at:
            raise ValueError(f"{self.goal_id}: confirmed before it was created")
        ids = [m.milestone_id for m in self.milestones]
        if len(ids) != len(set(ids)):
            raise ValueError(f"{self.goal_id}: duplicate milestone_id")
        return self


class Profile(_Spec):
    app_since: AwareDatetime  # the first day with the MVP 3 features
    quiet_hours: QuietHours
    planning_hours: Annotated[list[PlanningHours], Field(min_length=1)]
    modes: Annotated[list[ModeChange], Field(min_length=1)]
    mutes: list[Mute] = Field(default_factory=list)
    goals: Annotated[list[GoalSpec], Field(min_length=2)]

    @model_validator(mode="after")
    def _unique(self) -> "Profile":
        _ordered(self.modes, "mode changes")
        ids = [g.goal_id for g in self.goals]
        ids += [m.milestone_id for g in self.goals for m in g.milestones]
        if len(ids) != len(set(ids)):
            raise ValueError("goal and milestone IDs must be unique in the world")
        return self


# --- Google Tasks -----------------------------------------------------------------------------


class TaskList(_Spec):
    key: Slug
    title: Annotated[str, Field(min_length=1, max_length=200)]
    selected: bool


class TaskSpec(_Spec):
    key: Slug
    list: Slug
    title: Annotated[str, Field(min_length=1, max_length=200)]
    notes: Text | None = None
    due: date | None = None  # Google Tasks keeps the day only (REQ-4.6-02)
    created_at: AwareDatetime
    goal: Slug | None = None
    milestone: Slug | None = None
    commitment: Slug | None = None  # the ledger commitment the task tracks
    fact: Slug | None = None  # the ledger fact the due date repeats


class TaskChange(_Spec):
    at: AwareDatetime
    task: Slug
    op: Literal["complete", "reopen", "due", "delete"]
    due: date | None = None

    @model_validator(mode="after")
    def _due(self) -> "TaskChange":
        if (self.op == "due") != (self.due is not None):
            raise ValueError("a due change, and only it, takes a due date")
        return self


class TasksSpec(_Spec):
    connect_at: AwareDatetime
    lists: Annotated[list[TaskList], Field(min_length=2)]
    tasks: Annotated[list[TaskSpec], Field(min_length=1)]
    changes: list[TaskChange] = Field(default_factory=list)

    @model_validator(mode="after")
    def _rules(self) -> "TasksSpec":
        _ordered(self.changes, "task changes")
        if len({t.key for t in self.tasks}) != len(self.tasks):
            raise ValueError("duplicate task key")
        if all(x.selected for x in self.lists) or not any(x.selected for x in self.lists):
            raise ValueError("some task lists are selected and at least one is not")
        return self


# --- Google Contacts --------------------------------------------------------------------------


class ContactSpec(_Spec):
    key: Slug
    person: Slug | None = None  # the persona person it is; None: nobody else in the world
    name: Annotated[str, Field(min_length=1, max_length=120)]
    emails: list[Annotated[str, Field(min_length=3, max_length=320)]] = Field(default_factory=list)
    organization: Annotated[str, Field(max_length=200)] | None = None


class ContactChange(_Spec):
    at: AwareDatetime
    contact: Slug
    op: Literal["add_email", "delete", "organization"]
    value: Annotated[str, Field(max_length=320)] | None = None


class ContactsSpec(_Spec):
    connect_at: AwareDatetime
    contacts: Annotated[list[ContactSpec], Field(min_length=1)]
    changes: list[ContactChange] = Field(default_factory=list)

    @model_validator(mode="after")
    def _rules(self) -> "ContactsSpec":
        _ordered(self.changes, "contact changes")
        if len({c.key for c in self.contacts}) != len(self.contacts):
            raise ValueError("duplicate contact key")
        return self


# --- GitHub -----------------------------------------------------------------------------------


class RepositorySpec(_Spec):
    key: Slug
    name: Annotated[str, Field(pattern=r"^[A-Za-z0-9._-]+$", max_length=100)]
    description: Text
    selected: bool
    private: bool = True
    project: Slug | None = None
    created_at: AwareDatetime


class IssueSpec(_Spec):
    repo: Slug
    number: Annotated[int, Field(ge=1)]
    title: Annotated[str, Field(min_length=1, max_length=256)]
    body: Annotated[str, Field(max_length=1000)] | None = None
    author: Slug  # a person_id
    assignee: Slug | None = None
    labels: list[Annotated[str, Field(max_length=50)]] = Field(default_factory=list)
    created_at: AwareDatetime
    closed_at: AwareDatetime | None = None
    reopened_at: AwareDatetime | None = None


class PullSpec(_Spec):
    repo: Slug
    number: Annotated[int, Field(ge=1)]
    title: Annotated[str, Field(min_length=1, max_length=256)]
    body: Annotated[str, Field(max_length=1000)] | None = None
    author: Slug
    branch: Annotated[str, Field(pattern=r"^[A-Za-z0-9._/-]+$", max_length=100)]
    created_at: AwareDatetime
    merged_at: AwareDatetime | None = None
    closed_at: AwareDatetime | None = None  # closed without a merge


class CommitSpec(_Spec):
    repo: Slug
    at: AwareDatetime
    author: Slug
    message: Annotated[str, Field(min_length=1, max_length=500)]


class ReleaseSpec(_Spec):
    repo: Slug
    tag: Annotated[str, Field(min_length=1, max_length=50)]
    name: Annotated[str, Field(min_length=1, max_length=200)]
    body: Annotated[str, Field(max_length=1000)] | None = None
    author: Slug
    at: AwareDatetime


class GitHubSpec(_Spec):
    connect_at: AwareDatetime
    account: Annotated[str, Field(pattern=r"^[a-z0-9-]+$", max_length=39)]  # the owner's login
    account_type: Literal["User", "Organization"] = "User"
    logins: dict[Slug, Annotated[str, Field(pattern=r"^[a-z0-9-]+$", max_length=39)]]
    repositories: Annotated[list[RepositorySpec], Field(min_length=2)]
    issues: Annotated[list[IssueSpec], Field(min_length=1)]
    pulls: Annotated[list[PullSpec], Field(min_length=1)]
    commits: Annotated[list[CommitSpec], Field(min_length=1)]
    releases: Annotated[list[ReleaseSpec], Field(min_length=1)]

    @model_validator(mode="after")
    def _rules(self) -> "GitHubSpec":
        repos = {r.key: r for r in self.repositories}
        if len(repos) != len(self.repositories):
            raise ValueError("duplicate repository key")
        if all(r.selected for r in repos.values()) or not any(r.selected for r in repos.values()):
            raise ValueError("some repositories are selected and at least one is not")
        numbers = [(i.repo, i.number) for i in self.issues]
        numbers += [(i.repo, i.number) for i in self.pulls]
        if len(numbers) != len(set(numbers)):
            raise ValueError("issues and pull requests of a repository share one numbering")
        items: list[IssueSpec | PullSpec | CommitSpec | ReleaseSpec] = [
            *self.issues,
            *self.pulls,
            *self.commits,
            *self.releases,
        ]
        for item in items:
            if item.repo not in repos:
                raise ValueError(f"unknown repository {item.repo}")
        people = [i.author for i in items] + [i.assignee for i in self.issues if i.assignee]
        if missing := sorted({p for p in people if p not in self.logins}):
            raise ValueError(f"no GitHub login for {missing}")
        return self


# --- app activity -----------------------------------------------------------------------------


class SessionPattern(_Spec):
    """The user opens the app on these days at about this time."""

    start: date
    end: date
    days: Annotated[list[Day], Field(min_length=1)]
    at: time
    minutes: Annotated[int, Field(ge=1, le=240)] = 10


class Absence(_Spec):
    start: date  # first day without an app session
    end: date  # last day


class BriefViewed(_Spec):
    at: AwareDatetime
    event: str


class SuggestionRecord(_Spec):
    """A suggestion the app showed, and the user's answer. An interruption unless ``in_app``."""

    at: AwareDatetime
    topic: Slug
    need: NeedType
    outcome: Literal["shown", "accepted", "rejected", "dismissed", "snoozed", "ignored"]
    in_app: bool = False
    plan: bool = False  # a suggested plan session: counts for drift (REQ-4.13-14)


class CommitmentDone(_Spec):
    at: AwareDatetime
    commitment: Slug


class PlannedSession(_Spec):
    """A work session of an accepted plan: busy time, and a source of overlaps."""

    key: Slug
    goal: Slug
    milestone: Slug
    accepted_at: AwareDatetime
    start: AwareDatetime
    end: AwareDatetime
    reported_minutes: Annotated[int, Field(ge=0, le=600)] | None = None


class ActivitySpec(_Spec):
    app_sessions: Annotated[list[SessionPattern], Field(min_length=1)]
    absences: list[Absence] = Field(default_factory=list)
    briefs_viewed: list[BriefViewed] = Field(default_factory=list)
    suggestions: list[SuggestionRecord] = Field(default_factory=list)
    commitments_done: list[CommitmentDone] = Field(default_factory=list)
    planned_sessions: list[PlannedSession] = Field(default_factory=list)


# --- cases ------------------------------------------------------------------------------------


class Subject(_Spec):
    """What a case is about: exactly one of these (two goals or an overlap for a conflict)."""

    event: str | None = None  # a Google event ID (an instance ID for a recurring event)
    commitment: Slug | None = None
    fact: Slug | None = None
    goal: Slug | None = None
    milestone: Slug | None = None
    session: Slug | None = None  # a planned session (with ``event``: the overlap)
    other_goal: Slug | None = None  # with ``goal``: the goal competition
    app: bool = False  # the user's use of the app (catchup_due)

    @model_validator(mode="after")
    def _shape(self) -> "Subject":
        given = {n for n in type(self).model_fields if getattr(self, n)}
        allowed = [
            {"event"}, {"commitment"}, {"fact"}, {"goal"}, {"milestone"}, {"app"},
            {"event", "session"}, {"goal", "other_goal"},
        ]  # fmt: skip
        if given not in allowed:
            raise ValueError(f"a case is about one subject, not {sorted(given)}")
        return self


Decision = Literal["now", "later", "in_app", "silent"]


class Expected(_Spec):
    """The author's expectation, checked against the reference rules."""

    need: bool
    decision: Decision
    level: DeliveryLevel = DeliveryLevel.SILENT
    silence: list[Annotated[str, Field(pattern=r"^[A-Z][A-Z0-9_]+$")]] = Field(default_factory=list)

    @model_validator(mode="after")
    def _silence(self) -> "Expected":
        silent = self.decision == "silent"
        if silent != bool(self.silence) or silent != (self.level is DeliveryLevel.SILENT):
            raise ValueError("a silent case, and only it, has reasons and the level 'silent'")
        return self


TriggerKind = Literal[
    "schedule_tick", "calendar_sync", "mail_sync", "drive_sync", "tasks_sync", "github_sync",
    "document_upload", "user_change",
]  # fmt: skip


class ProactiveCase(_Spec):
    id: Annotated[str, Field(pattern=r"^[ps]\d{2}$")]  # p: a need; s: silence
    at: AwareDatetime
    trigger: TriggerKind
    need_type: NeedType
    subject: Subject
    expect: Expected
    recommendation: Text | None = None  # an acceptable suggestion in the author's words
    notes: Text | None = None


class PlanningCase(_Spec):
    id: Annotated[str, Field(pattern=r"^g\d{2}$")]
    at: AwareDatetime
    trigger: PlanTrigger
    kind: Literal["feasible", "infeasible", "competing", "drift"]
    horizon_days: Annotated[int, Field(ge=1, le=60)] = 7
    goals: Annotated[list[Slug], Field(min_length=1)]  # the goals the plan is about
    request: Text | None = None  # the user's words, for a user request
    notes: Text | None = None


class Change(_Spec):
    """One change to the world of a counterfactual variant."""

    at: AwareDatetime | None = None  # the case is asked at another moment
    mode: NotificationMode | None = None
    mute: Slug | None = None
    brief_viewed: bool = False
    cancel_event: bool = False
    commitment_done: bool = False
    goal_status: GoalStatus | None = None
    milestone_done: Slug | None = None
    goal_activity: Slug | None = None  # linked activity on this goal the day before
    suggested_before: bool = False  # the same topic was suggested three hours before
    source_lost: bool = False  # every source that states the subject becomes unreadable
    remaining_hours: Annotated[float, Field(ge=0)] | None = None  # of the subject milestone

    @model_validator(mode="after")
    def _one(self) -> "Change":
        given = [n for n in type(self).model_fields if getattr(self, n) not in (None, False)]
        if len(given) != 1:
            raise ValueError(f"a counterfactual variant changes one thing, not {given}")
        return self

    @property
    def name(self) -> str:
        return next(n for n in type(self).model_fields if getattr(self, n) not in (None, False))


class CounterfactualCase(_Spec):
    id: Annotated[str, Field(pattern=r"^x\d{2}$")]
    base: Annotated[str, Field(pattern=r"^[psg]\d{2}$")]
    change: Change
    expect: Expected | None = None  # a proactive variant
    expect_kind: Literal["feasible", "infeasible", "competing", "drift", "not_planned"] | None = (
        None  # a planning variant
    )

    @model_validator(mode="after")
    def _expectation(self) -> "CounterfactualCase":
        planning = self.base.startswith("g")
        if planning != (self.expect_kind is not None) or planning == (self.expect is not None):
            raise ValueError(f"{self.id}: a variant has the expectation of its base's kind")
        return self


class CasesSpec(_Spec):
    proactive: list[ProactiveCase]
    planning: list[PlanningCase]
    counterfactual: list[CounterfactualCase]

    @model_validator(mode="after")
    def _unique(self) -> "CasesSpec":
        ids = [c.id for c in self.proactive] + [c.id for c in self.planning]
        ids += [c.id for c in self.counterfactual]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate MVP 3 case ID")
        return self


class Mvp3Spec(_Spec):
    profile: Profile
    tasks: TasksSpec
    contacts: ContactsSpec
    github: GitHubSpec
    activity: ActivitySpec
    cases: CasesSpec


def load_mvp3_spec(spec_dir: Path) -> Mvp3Spec:
    folder = spec_dir / MVP3_SPEC_DIR
    return Mvp3Spec(
        profile=Profile.model_validate(_yaml(folder / "profile.yaml")),
        tasks=TasksSpec.model_validate(_yaml(folder / "tasks.yaml")),
        contacts=ContactsSpec.model_validate(_yaml(folder / "contacts.yaml")),
        github=GitHubSpec.model_validate(_yaml(folder / "github.yaml")),
        activity=ActivitySpec.model_validate(_yaml(folder / "activity.yaml")),
        cases=CasesSpec.model_validate(_yaml(folder / "cases.yaml")),
    )
