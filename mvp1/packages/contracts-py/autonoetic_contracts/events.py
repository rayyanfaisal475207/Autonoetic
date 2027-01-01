"""Internal event envelope (outbox → queue) and the event catalogue.

The canonical change and its outbox event are written in the same PostgreSQL transaction.
Payloads carry IDs and small enum values only, never content text.

Schema versions (``compat``): the envelope is ``1.1`` since contracts 1.7.0 (MVP 3: new event
types and typed payloads, additive). A consumer accepts its own major and the one before and
refuses any other major (``accept_event``, TC-QUAL-01).
"""

import json
from collections.abc import Mapping
from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

from autonoetic_contracts.behaviour import (
    ActivitySource,
    ActivityType,
    DurationKind,
    ObservationStatus,
    ObservationType,
)
from autonoetic_contracts.compat import SchemaVersion, consumer_accepts
from autonoetic_contracts.feedback import FeedbackHandlerStatus, FeedbackTargetType, FeedbackType
from autonoetic_contracts.goals import (
    CheckpointReport,
    CheckpointSource,
    CheckpointStatus,
    GoalOrigin,
    GoalStatus,
    MilestoneStatus,
    StatusActor,
    TaskStatus,
)
from autonoetic_contracts.notifications import (
    DeliveryGate,
    NotificationChannel,
    ReceiptStatus,
    ScheduleStatus,
)
from autonoetic_contracts.planning import (
    PlanSessionStatus,
    PlanStatus,
    PlanTrigger,
    SessionDecision,
)
from autonoetic_contracts.proactive import TimingKind

EVENT_SCHEMA_VERSION = "1.1"
EVENT_SCHEMA_MAJOR = SchemaVersion.parse(EVENT_SCHEMA_VERSION).major

# Longest string a payload value may hold. Enough for IDs, enum values and reason codes;
# far too short for content text.
MAX_PAYLOAD_STRING = 128
MAX_PAYLOAD_LIST = 1000


class EventType(StrEnum):
    SOURCE_ITEM_CHANGED = "source_item.changed"
    SOURCE_ITEM_DELETED = "source_item.deleted"
    DOCUMENT_VERSION_PARSED = "document_version.parsed"
    CHUNKS_CREATED = "chunks.created"
    CHUNKS_REMOVED = "chunks.removed"
    EXTRACTION_PROPOSED = "extraction.proposed"
    ENTITY_CREATED = "entity.created"
    ENTITY_MERGED = "entity.merged"
    ENTITY_UNMERGED = "entity.unmerged"
    FACT_VERSION_CREATED = "fact.version_created"
    FACT_SUPERSEDED = "fact.superseded"
    FACT_DISPUTED = "fact.disputed"
    FACT_DELETED = "fact.deleted"
    RELATIONSHIP_VERSION_CREATED = "relationship.version_created"
    ACTIVITY_EVENT_CREATED = "activity_event.created"
    OBSERVATION_CHANGED = "observation.changed"
    GOAL_STATUS_CHANGED = "goal.status_changed"
    MILESTONE_CHANGED = "milestone.changed"
    CHECKPOINT_REPORTED = "checkpoint.reported"
    NEED_DETECTED = "need.detected"
    SUGGESTION_DELIVERED = "suggestion.delivered"
    SUGGESTION_OUTCOME = "suggestion.outcome"
    FEEDBACK_ACCEPTED = "feedback.accepted"
    ACTION_SUCCEEDED = "action.succeeded"
    ACTION_FAILED = "action.failed"
    ACTION_REVERTED = "action.reverted"
    SOURCE_CONNECTION_CHANGED = "source.connection_changed"
    DELETION_REQUESTED = "deletion.requested"
    DELETION_COMPLETED = "deletion.completed"
    CONFIG_FROZEN = "config.frozen"
    # 1.6.0 (MVP2 2): a conflict group opened and resolved; payloads below.
    CONFLICT_OPENED = "conflict.opened"
    CONFLICT_RESOLVED = "conflict.resolved"
    # 1.7.0 (MVP 3, M3-00): goals, plans, tasks and notifications; payloads below.
    GOAL_CREATED = "goal.created"
    PLAN_PROPOSED = "plan.proposed"
    PLAN_SESSION_DECIDED = "plan.session_decided"
    PLAN_STATUS_CHANGED = "plan.status_changed"
    TASK_CHANGED = "task.changed"
    NOTIFICATION_SCHEDULED = "notification.scheduled"
    NOTIFICATION_CANCELLED = "notification.cancelled"
    NOTIFICATION_RECEIPT = "notification.receipt"


PayloadScalar = str | int | float | bool | None
PayloadValue = PayloadScalar | list[PayloadScalar]


class ConflictGroupKind(StrEnum):
    """Why a conflict group exists (``conflict_groups.kind``)."""

    VALUE_CONFLICT = "value_conflict"
    CORRECTION_CHALLENGED = "correction_challenged"
    BELOW_USER_CONFIRMED = "below_user_confirmed"
    CORROBORATED_CHALLENGER = "corroborated_challenger"


class ConflictGroupResolution(StrEnum):
    """How a conflict group was closed (``conflict_groups.resolution``)."""

    AUTHORITY = "authority"
    RECENCY = "recency"
    CORROBORATION = "corroboration"
    USER_CORRECTION = "user_correction"
    EVIDENCE_CHANGED = "evidence_changed"
    CORRECTION_UNDONE = "correction_undone"


ReasonCode = Annotated[str, Field(pattern=r"^[A-Z][A-Z0-9_]{0,63}$")]
# ``facts.claim_key``: a SHA-256 hex digest of subject, predicate and qualifier (``facts``).
ClaimKey = Annotated[str, Field(min_length=1, max_length=MAX_PAYLOAD_STRING)]
PredicateName = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")]
ConflictVersionIds = Annotated[list[UUID], Field(min_length=1, max_length=64)]


class _Payload(BaseModel):
    """A typed event payload: IDs, counts, flags and small enums only, never content text."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    def to_payload(self) -> dict[str, PayloadValue]:
        """The envelope's payload: UUIDs as strings, enums as their values."""
        data: dict[str, PayloadValue] = self.model_dump(mode="json")
        return data


class _ConflictPayload(_Payload):
    """IDs, the claim key (a SHA-256), the predicate and codes only: no value or excerpt
    text. The values involved are named by their fact version IDs."""

    group_id: UUID
    fact_id: UUID
    claim_key: ClaimKey
    predicate: PredicateName
    kind: ConflictGroupKind
    version_ids: ConflictVersionIds


class ConflictOpenedPayload(_ConflictPayload):
    """``conflict.opened``: a fact's values disagree and a conflict group started. A group the
    hierarchy decided at once is opened and resolved in the same transaction."""

    reason_code: ReasonCode  # the opening reason (``conflict_groups.opened_reason``)
    needs_review: bool


class ConflictResolvedPayload(_ConflictPayload):
    """``conflict.resolved``: the group closed, with how and why, and what is current now."""

    opened_reason: ReasonCode
    resolution: ConflictGroupResolution
    reason_code: ReasonCode  # the selection reason (``conflict_groups.resolved_reason``)
    selected_version_id: UUID | None


# --- MVP 3 payloads (contracts 1.7.0, M3-00) -------------------------------------------------
# Aggregates: ``goal`` (goal.*), ``milestone``, ``checkpoint``, ``plan`` (plan.*), ``task``,
# ``activity_event``, ``observation`` and ``scheduled_notification`` (notification.*); the
# aggregate version is the row's ``row_version`` (1 for an append-only row).

IdList = Annotated[list[UUID], Field(max_length=MAX_PAYLOAD_LIST)]
Counter = Annotated[int, Field(ge=0)]


class GoalCreatedPayload(_Payload):
    """``goal.created``: a goal was created, as a draft unless the user confirmed it at once."""

    goal_id: UUID
    status: GoalStatus
    origin: GoalOrigin


class GoalStatusChangedPayload(_Payload):
    """``goal.status_changed`` (reserved since 1.0.0, typed in 1.7.0): only the user or
    verified provider state changes a goal's status (REQ-4.13-02). Consumed by the Need
    Detector and by notification cancellation (REQ-4.16-06)."""

    goal_id: UUID
    from_status: GoalStatus
    to_status: GoalStatus
    actor: StatusActor


class MilestoneChange(StrEnum):
    PROPOSED = "proposed"
    CONFIRMED = "confirmed"
    STATUS_CHANGED = "status_changed"
    DUE_CHANGED = "due_changed"
    ESTIMATE_CHANGED = "estimate_changed"
    DEPENDENCIES_CHANGED = "dependencies_changed"


class MilestoneChangedPayload(_Payload):
    """``milestone.changed`` (reserved since 1.0.0, typed in 1.7.0)."""

    milestone_id: UUID
    goal_id: UUID
    change: MilestoneChange
    status: MilestoneStatus
    actor: StatusActor | None = None


class CheckpointReportedPayload(_Payload):
    """``checkpoint.reported`` (reserved since 1.0.0, typed in 1.7.0, REQ-4.13-12)."""

    checkpoint_id: UUID
    goal_id: UUID
    milestone_id: UUID | None = None
    session_id: UUID | None = None
    report: CheckpointReport
    status: CheckpointStatus
    report_source: CheckpointSource


class PlanProposedPayload(_Payload):
    """``plan.proposed``: a ``PlanProposal`` v1 was stored as proposed (REQ-4.13-17)."""

    plan_id: UUID
    trigger: PlanTrigger
    goal_ids: IdList
    session_count: Counter
    conflict_count: Counter
    infeasible_count: Counter
    has_runner_up: bool


class PlanSessionDecidedPayload(_Payload):
    """``plan.session_decided``: the user accepted, edited or rejected one session
    (REQ-4.13-11). Nothing reaches a calendar from this event."""

    plan_id: UUID
    session_id: UUID
    goal_id: UUID
    decision: SessionDecision
    session_status: PlanSessionStatus


class PlanStatusChangedPayload(_Payload):
    """``plan.status_changed``: accepted, partially accepted, rejected, superseded (a state
    change refreshed it) or expired."""

    plan_id: UUID
    from_status: PlanStatus
    to_status: PlanStatus
    superseded_by: UUID | None = None


class TaskChange(StrEnum):
    CREATED = "created"
    COMPLETED = "completed"
    REOPENED = "reopened"
    CANCELLED = "cancelled"  # also deleted at the provider (REQ-4.6-03)
    DUE_CHANGED = "due_changed"
    UPDATED = "updated"


class TaskChangedPayload(_Payload):
    """``task.changed``: a new version of a canonical task. A completion cancels pending
    notifications about it (REQ-4.16-06)."""

    task_id: UUID
    change: TaskChange
    status: TaskStatus
    goal_id: UUID | None = None
    milestone_id: UUID | None = None
    provider_verified: bool


class ActivityEventCreatedPayload(_Payload):
    """``activity_event.created`` (reserved since 1.0.0, typed in 1.7.0): consumed by the
    feature service (C21) to recompute within 5 minutes (REQ-4.14-02)."""

    activity_event_id: UUID
    source_type: ActivitySource
    activity_type: ActivityType
    duration_kind: DurationKind
    goal_id: UUID | None = None
    task_id: UUID | None = None
    project_entity_id: UUID | None = None


class ObservationChange(StrEnum):
    CREATED = "created"
    REINFORCED = "reinforced"
    STATUS_CHANGED = "status_changed"
    CORRECTED = "corrected"
    SUPPRESSED = "suppressed"
    DELETED = "deleted"


class ObservationChangedPayload(_Payload):
    """``observation.changed`` (reserved since 1.0.0, typed in 1.7.0)."""

    observation_id: UUID
    observation_type: ObservationType
    change: ObservationChange
    status: ObservationStatus
    previous_status: ObservationStatus | None = None


class NotificationScheduledPayload(_Payload):
    """``notification.scheduled``: a durable scheduled delivery was stored (REQ-4.16-04)."""

    notification_id: UUID
    suggestion_id: UUID
    timing_decision_id: UUID
    channel: NotificationChannel
    timing_kind: TimingKind


class NotificationCancelledPayload(_Payload):
    """``notification.cancelled``: e.g. ``STATE_CHANGED`` (REQ-4.16-06) or a gate that failed
    at delivery (REQ-4.15-07, ``REVALIDATE_AT_DELIVERY``)."""

    notification_id: UUID
    suggestion_id: UUID
    channel: NotificationChannel
    reason_code: ReasonCode
    failed_gate: DeliveryGate | None = None
    subject_ids: IdList = Field(default_factory=list)


class NotificationReceiptPayload(_Payload):
    """``notification.receipt``: a delivery receipt was recorded (REQ-4.16-07)."""

    notification_id: UUID
    channel: NotificationChannel
    receipt_status: ReceiptStatus
    schedule_status: ScheduleStatus | None = None


class FeedbackAcceptedPayload(_Payload):
    """``feedback.accepted``: a feedback event was stored and accepted, and its typed handler
    is to run outside the event's transaction (REQ-4.17-07). Written with the event, and again
    each time the user retries a dead-lettered one: ``round`` counts them (the envelope's
    aggregate version). IDs and enums only; the event's values stay in ``feedback_events``."""

    feedback_id: UUID
    target_type: FeedbackTargetType
    target_id: UUID
    feedback_type: FeedbackType
    handler_status: FeedbackHandlerStatus
    round: Annotated[int, Field(ge=1)]


EVENT_PAYLOADS: dict[EventType, type[_Payload]] = {
    EventType.CONFLICT_OPENED: ConflictOpenedPayload,
    EventType.CONFLICT_RESOLVED: ConflictResolvedPayload,
    EventType.GOAL_CREATED: GoalCreatedPayload,
    EventType.GOAL_STATUS_CHANGED: GoalStatusChangedPayload,
    EventType.MILESTONE_CHANGED: MilestoneChangedPayload,
    EventType.CHECKPOINT_REPORTED: CheckpointReportedPayload,
    EventType.PLAN_PROPOSED: PlanProposedPayload,
    EventType.PLAN_SESSION_DECIDED: PlanSessionDecidedPayload,
    EventType.PLAN_STATUS_CHANGED: PlanStatusChangedPayload,
    EventType.TASK_CHANGED: TaskChangedPayload,
    EventType.ACTIVITY_EVENT_CREATED: ActivityEventCreatedPayload,
    EventType.OBSERVATION_CHANGED: ObservationChangedPayload,
    EventType.NOTIFICATION_SCHEDULED: NotificationScheduledPayload,
    EventType.NOTIFICATION_CANCELLED: NotificationCancelledPayload,
    EventType.NOTIFICATION_RECEIPT: NotificationReceiptPayload,
    EventType.FEEDBACK_ACCEPTED: FeedbackAcceptedPayload,
}
"""Event types whose payload has a typed model (1.6.0+). The envelope checks these payloads;
every other type keeps the generic IDs-and-enums payload."""


def event_idempotency_key(event_type: EventType, aggregate_id: UUID, aggregate_version: int) -> str:
    return f"{event_type.value}:{aggregate_id}:{aggregate_version}"


class EventEnvelope(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    event_id: UUID
    event_type: EventType
    schema_version: str = EVENT_SCHEMA_VERSION
    user_id: UUID
    aggregate_type: Annotated[str, Field(min_length=1, max_length=64)]
    aggregate_id: UUID
    aggregate_version: Annotated[int, Field(ge=0)]
    occurred_at: AwareDatetime
    trace_id: str | None = None
    idempotency_key: str
    payload: dict[str, PayloadValue] = Field(default_factory=dict)

    @field_validator("schema_version")
    @classmethod
    def _valid_schema_version(cls, value: str) -> str:
        SchemaVersion.parse(value)
        return value

    @field_validator("payload")
    @classmethod
    def _payload_holds_ids_and_enums_only(cls, value: dict[str, Any]) -> dict[str, Any]:
        for key, item in value.items():
            values = item if isinstance(item, list) else [item]
            if isinstance(item, list) and len(item) > MAX_PAYLOAD_LIST:
                raise ValueError(f"payload[{key!r}] has more than {MAX_PAYLOAD_LIST} items")
            for scalar in values:
                if isinstance(scalar, str) and len(scalar) > MAX_PAYLOAD_STRING:
                    raise ValueError(
                        f"payload[{key!r}] is longer than {MAX_PAYLOAD_STRING} characters; "
                        "event payloads carry IDs and enums, never content text"
                    )
        return value

    @model_validator(mode="after")
    def _typed_payload_matches(self) -> "EventEnvelope":
        model = EVENT_PAYLOADS.get(self.event_type)
        if model is not None:
            model.model_validate(self.payload)
        return self

    @model_validator(mode="after")
    def _idempotency_key_matches(self) -> "EventEnvelope":
        expected = event_idempotency_key(self.event_type, self.aggregate_id, self.aggregate_version)
        if self.idempotency_key != expected:
            raise ValueError(f"idempotency_key must be {expected!r}")
        return self

    @classmethod
    def create(
        cls,
        *,
        event_id: UUID,
        event_type: EventType,
        user_id: UUID,
        aggregate_type: str,
        aggregate_id: UUID,
        aggregate_version: int,
        occurred_at: datetime,
        payload: dict[str, PayloadValue] | None = None,
        trace_id: str | None = None,
    ) -> "EventEnvelope":
        return cls(
            event_id=event_id,
            event_type=event_type,
            user_id=user_id,
            aggregate_type=aggregate_type,
            aggregate_id=aggregate_id,
            aggregate_version=aggregate_version,
            occurred_at=occurred_at,
            trace_id=trace_id,
            idempotency_key=event_idempotency_key(event_type, aggregate_id, aggregate_version),
            payload=payload or {},
        )


class UnsupportedSchemaVersionError(ValueError):
    """An event whose major schema version this consumer does not accept (N and N−1 only)."""


def accept_event(
    data: str | bytes | Mapping[str, Any], *, consumer_major: int = EVENT_SCHEMA_MAJOR
) -> EventEnvelope:
    """Parse an event for a consumer built for ``consumer_major`` (SDS 8.4, TC-QUAL-01).

    The version is checked before the body: an event of an unknown major is refused with
    ``UnsupportedSchemaVersionError`` even when its shape is one this consumer cannot read. N and
    N−1 events are then validated as usual.
    """
    raw: Any = json.loads(data) if isinstance(data, str | bytes) else data
    if not isinstance(raw, Mapping):
        raise ValueError("an event is a JSON object")
    version = raw.get("schema_version", EVENT_SCHEMA_VERSION)
    if not isinstance(version, str):
        raise ValueError("schema_version must be a MAJOR.MINOR string")
    if not consumer_accepts(consumer_major, version):
        raise UnsupportedSchemaVersionError(
            f"schema version {version} is not accepted by a major-{consumer_major} consumer "
            f"(accepts {consumer_major} and {consumer_major - 1})"
        )
    return EventEnvelope.model_validate(raw)
