"""Internal event envelope (outbox → queue) and the event catalogue.

The canonical change and its outbox event are written in the same PostgreSQL transaction.
Payloads carry IDs and small enum values only, never content text.
"""

from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

from autonoetic_contracts.compat import SchemaVersion

EVENT_SCHEMA_VERSION = "1.0"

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


class _ConflictPayload(BaseModel):
    """IDs, the claim key (a SHA-256), the predicate and codes only: no value or excerpt
    text. The values involved are named by their fact version IDs."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    group_id: UUID
    fact_id: UUID
    claim_key: ClaimKey
    predicate: PredicateName
    kind: ConflictGroupKind
    version_ids: ConflictVersionIds

    def to_payload(self) -> dict[str, PayloadValue]:
        """The envelope's payload: UUIDs as strings, enums as their values."""
        data: dict[str, PayloadValue] = self.model_dump(mode="json")
        return data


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


EVENT_PAYLOADS: dict[EventType, type[_ConflictPayload]] = {
    EventType.CONFLICT_OPENED: ConflictOpenedPayload,
    EventType.CONFLICT_RESOLVED: ConflictResolvedPayload,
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
