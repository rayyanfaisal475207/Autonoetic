"""Activity events, behaviour features and observations (SRS 4.14, SAFE-05, MVP 3).

The main plan's *Canonical activity event schema*, *Feature schema and catalogue* and
*Observation schema*. Deterministic services (C20 normalization, C21 features, C22/C37
observations) write these; no model writes observation text.

Rules the schema enforces:

* an activity event's type is on the allow-list and belongs to its source (REQ-4.14-01); its
  attributes are short scalars under allow-listed key names, never content text; it is never
  ``private`` (private data does not reach the backend);
* the duration kind and the duration agree, and ``none`` carries no duration; a feature
  names the one duration kind it used, so kinds never mix (REQ-4.14-02);
* a feature or observation is about the user, or the user's own goal or project, never a
  third party (REQ-4.14-09);
* observation confidence is ``support × consistency × recency``, each component stored
  (REQ-4.14-04); observation types are an allow-list (REQ-4.14-08) and observations are
  ``behavioural`` claims, ``unverified`` or ``user_confirmed`` only;
* a ``user_corrected`` observation records until when passive evidence may not reactivate it
  (REQ-4.14-07).
"""

from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, Field, model_validator

from autonoetic_contracts._common import (
    ConfigVersion,
    Record,
    Score,
    ShortText,
    TimeZoneName,
    check_product,
    check_window,
)
from autonoetic_contracts.enums import ClaimStability, PrivacyLevel, RetentionTier, Verification

KeyName = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")]
ShortScalar = Annotated[str, Field(max_length=128)] | int | float | bool | None
TemplateId = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,63}/v[0-9]{1,3}$")]
Count = Annotated[int, Field(ge=0)]


class ActivitySource(StrEnum):
    CALENDAR = "calendar"
    TASKS = "tasks"
    DRIVE = "drive"
    GMAIL = "gmail"
    GITHUB = "github"
    JIRA = "jira"
    UPLOAD = "upload"
    APP = "app"
    EXTENSION = "extension"


class ActivityType(StrEnum):
    """The initial allow-list of activity event types (main plan)."""

    CALENDAR_EVENT_SCHEDULED = "calendar.event_scheduled"
    CALENDAR_EVENT_RESCHEDULED = "calendar.event_rescheduled"
    CALENDAR_EVENT_CANCELLED = "calendar.event_cancelled"
    CALENDAR_EVENT_ELAPSED = "calendar.event_elapsed"  # the time passed; attendance unknown
    TASK_CREATED = "task.created"
    TASK_DUE_CHANGED = "task.due_changed"
    TASK_COMPLETED = "task.completed"
    TASK_REOPENED = "task.reopened"
    DOC_REVISED = "doc.revised"
    MAIL_THREAD_ACTIVE = "mail.thread_active"
    MAIL_SENT_REPLY = "mail.sent_reply"
    CODE_COMMIT_PUSHED = "code.commit_pushed"
    CODE_PR_OPENED = "code.pr_opened"
    CODE_PR_MERGED = "code.pr_merged"
    CODE_ISSUE_CLOSED = "code.issue_closed"
    APP_SESSION = "app.session"
    APP_GOAL_UPDATED = "app.goal_updated"
    APP_CHECKPOINT_REPORTED = "app.checkpoint_reported"
    APP_WORK_SESSION_REPORTED = "app.work_session_reported"  # user-reported actual duration
    APP_SUGGESTION_SHOWN = "app.suggestion_shown"
    APP_SUGGESTION_ACCEPTED = "app.suggestion_accepted"
    APP_SUGGESTION_REJECTED = "app.suggestion_rejected"
    APP_SUGGESTION_DISMISSED = "app.suggestion_dismissed"
    APP_SUGGESTION_SNOOZED = "app.suggestion_snoozed"
    APP_SUGGESTION_IGNORED = "app.suggestion_ignored"
    # 1.10.0: the action outcomes of a suggestion the user reports (REQ-4.17-02).
    APP_SUGGESTION_ACTED = "app.suggestion_acted"
    APP_SUGGESTION_COMPLETED = "app.suggestion_completed"
    APP_SUGGESTION_NOT_COMPLETED = "app.suggestion_not_completed"
    APP_NOTIFICATION_DELIVERED = "app.notification_delivered"
    APP_NOTIFICATION_OPENED = "app.notification_opened"
    APP_FORMAT_PREFERENCE_STATED = "app.format_preference_stated"
    BROWSER_VISIT_SESSION = "browser.visit_session"


_SOURCE_PREFIXES: dict[ActivitySource, tuple[str, ...]] = {
    ActivitySource.CALENDAR: ("calendar.",),
    ActivitySource.TASKS: ("task.",),
    ActivitySource.DRIVE: ("doc.",),
    ActivitySource.UPLOAD: (),  # no upload activity type is allow-listed yet
    ActivitySource.GMAIL: ("mail.",),
    ActivitySource.GITHUB: ("code.",),
    ActivitySource.JIRA: (),  # Jira arrives in MVP 4 (REQ-4.6-08) with its own types
    ActivitySource.APP: ("app.",),
    ActivitySource.EXTENSION: ("browser.",),
}


def activity_type_allowed(source: ActivitySource, activity_type: ActivityType) -> bool:
    """True if ``activity_type`` may come from ``source``."""
    return activity_type.value.startswith(_SOURCE_PREFIXES[source])


class DurationKind(StrEnum):
    SCHEDULED = "scheduled"
    MEASURED_ACTIVE = "measured_active"
    USER_REPORTED = "user_reported"
    NONE = "none"


class BehaviourSubjectKind(StrEnum):
    """What a feature or observation may be about: the user (no subject), or the user's own
    goal or project. Never a person (REQ-4.14-09)."""

    GOAL = "goal"
    PROJECT = "project"


class BehaviourSubject(Record):
    kind: BehaviourSubjectKind
    id: UUID


class ActivityEvent(Record):
    """``activity_events``: one normalized activity, without content text (REQ-4.14-01)."""

    activity_event_id: UUID
    source_type: ActivitySource
    source_id: UUID | None = None
    source_item_id: UUID | None = None
    event_type: ActivityType
    occurred_at: AwareDatetime
    occurred_until: AwareDatetime | None = None
    observed_at: AwareDatetime
    user_tz: TimeZoneName
    duration_s: Annotated[int, Field(ge=0, le=7 * 24 * 3600)] | None = None
    duration_kind: DurationKind = DurationKind.NONE
    project_entity_id: UUID | None = None
    goal_id: UUID | None = None
    task_id: UUID | None = None
    attributes: Annotated[dict[KeyName, ShortScalar], Field(max_length=20)] = Field(
        default_factory=dict
    )
    privacy_level: Literal[PrivacyLevel.METADATA_ONLY, PrivacyLevel.FULL]
    evidence_id: UUID
    dedup_key: Annotated[str, Field(min_length=1, max_length=128)]
    config_version: ConfigVersion

    @model_validator(mode="after")
    def _rules(self) -> "ActivityEvent":
        if not activity_type_allowed(self.source_type, self.event_type):
            raise ValueError(
                f"{self.event_type.value!r} is not an allowed {self.source_type.value!r} event"
            )
        if self.occurred_until is not None and self.occurred_until < self.occurred_at:
            raise ValueError("occurred_until cannot be before occurred_at")
        if (self.duration_kind is DurationKind.NONE) != (self.duration_s is None):
            raise ValueError("duration_s is set exactly when duration_kind is not 'none'")
        return self


class FeatureKey(StrEnum):
    """The feature catalogue (main plan, *Feature schema and catalogue*)."""

    WORK_WINDOW_HIST = "work_window_hist"
    PROJECT_SESSION_COUNT = "project_session_count"
    PROJECT_INACTIVITY_DAYS = "project_inactivity_days"
    TASK_COMPLETION_LEAD = "task_completion_lead"
    DEADLINE_START_LEAD = "deadline_start_lead"
    PLANNED_VS_ACTUAL_RATIO = "planned_vs_actual_ratio"
    REVISIT_PROJECTS = "revisit_projects"
    SUGGESTION_OUTCOME_RATE = "suggestion_outcome_rate"
    NOTIFICATION_RECEPTIVENESS = "notification_receptiveness"
    FORMAT_PREFERENCE = "format_preference"
    CALENDAR_LOAD = "calendar_load"
    OPEN_COMMITMENTS = "open_commitments"
    CHECKPOINT_PROGRESS = "checkpoint_progress"


FeatureValue = (
    Annotated[str, Field(max_length=64)]
    | int
    | float
    | bool
    | None
    | Annotated[list[float], Field(max_length=168)]  # e.g. 168 hour-of-week bins
)

MAX_FEATURE_SOURCE_EVENTS = 200
"""``source_event_ids`` is capped; the full set is in ``feature_support``."""


class BehaviourFeature(Record):
    """``behaviour_features``: one windowed feature value (REQ-4.14-02)."""

    feature_id: UUID
    feature_key: FeatureKey
    subject: BehaviourSubject | None = None
    window_start: AwareDatetime
    window_end: AwareDatetime
    value: Annotated[dict[KeyName, FeatureValue], Field(max_length=50)]
    support_count: Count
    duration_kind: DurationKind | None = None  # the one kind a duration feature used
    source_event_ids: Annotated[list[UUID], Field(max_length=MAX_FEATURE_SOURCE_EVENTS)] = Field(
        default_factory=list
    )
    computed_at: AwareDatetime
    config_version: ConfigVersion

    @model_validator(mode="after")
    def _rules(self) -> "BehaviourFeature":
        check_window(self.window_start, self.window_end)
        if self.duration_kind is DurationKind.NONE:
            raise ValueError("a feature names the duration kind it used, or none at all")
        return self


class ObservationType(StrEnum):
    """The observation allow-list (REQ-4.14-08; a CHECK constraint in the database)."""

    PREFERRED_WORK_WINDOW = "preferred_work_window"
    RECURRING_PROJECT_SESSIONS = "recurring_project_sessions"
    DEADLINE_START_PATTERN = "deadline_start_pattern"
    TASK_COMPLETION_PATTERN = "task_completion_pattern"
    SESSION_DURATION_CALIBRATION = "session_duration_calibration"
    PROJECT_INACTIVITY = "project_inactivity"
    PROJECT_REVISIT = "project_revisit"
    SUGGESTION_TYPE_RECEPTIVENESS = "suggestion_type_receptiveness"
    NOTIFICATION_RECEPTIVE_WINDOW = "notification_receptive_window"
    EXPLICIT_FORMAT_PREFERENCE = "explicit_format_preference"
    BROWSER_INTEREST = "browser_interest"


class ObservationStatus(StrEnum):
    """REQ-4.14-05: only ``active`` observations are used for scheduling."""

    CANDIDATE = "candidate"
    ACTIVE = "active"
    WEAKENING = "weakening"
    STALE = "stale"
    EXPIRED = "expired"
    USER_CORRECTED = "user_corrected"
    DELETED = "deleted"


SCHEDULING_OBSERVATION_STATUSES: frozenset[ObservationStatus] = frozenset(
    {ObservationStatus.ACTIVE}
)


class ObservationConfidence(Record):
    support: Score  # 1 − exp(−support_count / k_type)
    consistency: Score  # distinct periods with the pattern / periods in the window
    recency: Score  # exp(−days since last reinforced / τ)


class Observation(Record):
    """``behaviour_observations``: a neutral, time-bounded description of a pattern."""

    observation_id: UUID
    observation_type: ObservationType
    subject: BehaviourSubject | None = None
    statement_template_id: TemplateId  # e.g. "preferred_work_window/v1"
    parameters: Annotated[dict[KeyName, ShortScalar], Field(max_length=20)] = Field(
        default_factory=dict
    )
    display_text: ShortText  # rendered from the template, never by a model (REQ-4.14-06)
    support_count: Count
    distinct_periods: Count
    window_start: AwareDatetime
    window_end: AwareDatetime
    feature_ids: Annotated[list[UUID], Field(max_length=50)] = Field(default_factory=list)
    confidence: Score
    confidence_components: ObservationConfidence
    first_observed_at: AwareDatetime
    last_reinforced_at: AwareDatetime
    status: ObservationStatus = ObservationStatus.CANDIDATE
    retention_tier: RetentionTier = RetentionTier.DURABLE
    claim_stability: Literal[ClaimStability.BEHAVIOURAL] = ClaimStability.BEHAVIOURAL
    verification: Literal[Verification.UNVERIFIED, Verification.USER_CONFIRMED] = (
        Verification.UNVERIFIED
    )
    reactivation_blocked_until: AwareDatetime | None = None
    supersedes_observation_id: UUID | None = None
    config_version: ConfigVersion

    @model_validator(mode="after")
    def _rules(self) -> "Observation":
        check_window(self.window_start, self.window_end)
        c = self.confidence_components
        check_product("confidence", self.confidence, c.support, c.consistency, c.recency)
        if self.last_reinforced_at < self.first_observed_at:
            raise ValueError("last_reinforced_at cannot be before first_observed_at")
        corrected = self.status is ObservationStatus.USER_CORRECTED
        if corrected != (self.reactivation_blocked_until is not None):
            raise ValueError("reactivation_blocked_until is set exactly when the user corrected it")
        if self.supersedes_observation_id == self.observation_id:
            raise ValueError("an observation cannot supersede itself")
        return self

    def usable_for_scheduling(self) -> bool:
        return self.status in SCHEDULING_OBSERVATION_STATUSES

    def reactivation_blocked(self, now: datetime) -> bool:
        """Passive evidence may not reactivate a corrected observation before this time."""
        return self.reactivation_blocked_until is not None and now < self.reactivation_blocked_until
