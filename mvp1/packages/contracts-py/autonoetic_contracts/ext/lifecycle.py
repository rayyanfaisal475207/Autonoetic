"""Deletion, disconnect, sync status and activity review
(``/deletions``, ``/disconnect``, ``/status``, ``/activity``)."""

from enum import StrEnum
from typing import Annotated
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from autonoetic_contracts.enums import RetainedDataPolicy
from autonoetic_contracts.errors import ErrorCode
from autonoetic_contracts.ext.common import (
    Domain,
    NormalizedUrl,
    Sha256,
    Title,
    UUIDv7,
    WirePrivacyLevel,
)
from autonoetic_contracts.ext.events import Importance
from autonoetic_contracts.ext.sync import DisconnectChoice

_FROZEN = ConfigDict(extra="forbid", frozen=True)


class DeletionScope(StrEnum):
    ITEM = "item"
    SITE = "site"
    PERIOD = "period"
    ALL = "all"


class DeletionRequest(BaseModel):
    """``POST /ext/v1/deletions``. ``request_id`` is the client idempotency key."""

    model_config = _FROZEN

    request_id: UUIDv7
    scope: DeletionScope
    requested_at: AwareDatetime
    url_id: Sha256 | None = None
    content_version_id: Sha256 | None = None
    memory_id: UUID | None = None
    domain: Domain | None = None
    period_start: AwareDatetime | None = None
    period_end: AwareDatetime | None = None

    @model_validator(mode="after")
    def _scope_fields(self) -> "DeletionRequest":
        item = (self.url_id, self.content_version_id, self.memory_id)
        period = (self.period_start, self.period_end)
        if self.scope is DeletionScope.ITEM:
            ok = (self.url_id is not None or self.memory_id is not None) and self.domain is None
            ok = ok and period == (None, None)
        elif self.scope is DeletionScope.SITE:
            ok = self.domain is not None and item == (None, None, None) and period == (None, None)
        elif self.scope is DeletionScope.PERIOD:
            ok = None not in period and item == (None, None, None) and self.domain is None
            if ok and self.period_start is not None and self.period_end is not None:
                ok = self.period_start < self.period_end
        else:
            ok = item == (None, None, None) and self.domain is None and period == (None, None)
        if not ok:
            raise ValueError(f"fields do not match deletion scope {self.scope.value}")
        return self


class DeletionState(StrEnum):
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    PARTIALLY_FAILED = "partially_failed"


class DeletionStatus(BaseModel):
    """``GET /ext/v1/deletions/{id}``. ``failed_stores`` names stores whose cleanup must retry."""

    model_config = _FROZEN

    deletion_id: UUID
    scope: DeletionScope
    state: DeletionState
    requested_at: AwareDatetime
    completed_at: AwareDatetime | None = None
    failed_stores: Annotated[list[str], Field(max_length=10)] = Field(default_factory=list)

    @model_validator(mode="after")
    def _state_rules(self) -> "DeletionStatus":
        if (self.state is DeletionState.COMPLETED) != (self.completed_at is not None):
            raise ValueError("completed_at is set exactly when the state is completed")
        if (self.state is DeletionState.PARTIALLY_FAILED) != bool(self.failed_stores):
            raise ValueError("failed_stores is non-empty exactly when partially_failed")
        return self


DISCONNECT_POLICY: dict[DisconnectChoice, RetainedDataPolicy] = {
    DisconnectChoice.STOP_COLLECTION: RetainedDataPolicy.USABLE,
    DisconnectChoice.STOP_AND_EXCLUDE: RetainedDataPolicy.EXCLUDED,
    DisconnectChoice.STOP_AND_DELETE: RetainedDataPolicy.DELETE_REQUESTED,
}
"""What happens to existing browser memories for each choice (extension spec §17)."""


class DisconnectRequest(BaseModel):
    """``POST /ext/v1/disconnect``."""

    model_config = _FROZEN

    request_id: UUIDv7
    choice: DisconnectChoice
    requested_at: AwareDatetime


class DisconnectResult(BaseModel):
    model_config = _FROZEN

    choice: DisconnectChoice
    retained_data_policy: RetainedDataPolicy
    deletion_id: UUID | None = None

    @model_validator(mode="after")
    def _policy_matches(self) -> "DisconnectResult":
        expected = DISCONNECT_POLICY[self.choice]
        # A finished stop_and_delete may already report the final "deleted" state.
        allowed = (
            {expected, RetainedDataPolicy.DELETED}
            if expected is (RetainedDataPolicy.DELETE_REQUESTED)
            else {expected}
        )
        if self.retained_data_policy not in allowed:
            raise ValueError(f"{self.choice.value} must give retained_data_policy {expected.value}")
        if (self.choice is DisconnectChoice.STOP_AND_DELETE) != (self.deletion_id is not None):
            raise ValueError("deletion_id is set exactly for stop_and_delete")
        return self


class StatusFailure(BaseModel):
    model_config = _FROZEN

    code: ErrorCode
    count: Annotated[int, Field(ge=1)]
    last_at: AwareDatetime


class SyncStatus(BaseModel):
    """``GET /ext/v1/status``: counts and states only, never URLs, titles or text."""

    model_config = _FROZEN

    server_time: AwareDatetime
    last_success_at: AwareDatetime | None = None
    accepted_last_24h: Annotated[int, Field(ge=0)] = 0
    rejected_last_24h: Annotated[int, Field(ge=0)] = 0
    content_processing: Annotated[int, Field(ge=0)] = 0
    content_failed: Annotated[int, Field(ge=0)] = 0
    open_deletions: Annotated[int, Field(ge=0)] = 0
    failures: Annotated[list[StatusFailure], Field(max_length=20)] = Field(default_factory=list)


class ActivityProcessingState(StrEnum):
    METADATA_ONLY = "metadata_only"
    ELIGIBLE = "eligible"
    QUEUED = "queued"
    PROCESSED = "processed"
    FAILED = "failed"


class ItemDeletionState(StrEnum):
    """Deletion state of a collected item (extension spec §20.1, decision D07)."""

    ACTIVE = "active"
    DELETE_REQUESTED = "delete_requested"
    DELETED = "deleted"


class ActivityItem(BaseModel):
    model_config = _FROZEN

    url_id: Sha256
    domain: Domain
    normalized_url: NormalizedUrl | None = None
    title: Title | None = None
    last_observed_at: AwareDatetime
    visit_count: Annotated[int, Field(ge=1)]
    privacy_level: WirePrivacyLevel
    importance: Importance | None = None
    processing_state: ActivityProcessingState
    deletion_state: ItemDeletionState


class ActivityPage(BaseModel):
    """``GET /ext/v1/activity?cursor=&limit=`` (limit at most 100)."""

    model_config = _FROZEN

    items: Annotated[list[ActivityItem], Field(max_length=100)]
    next_cursor: Annotated[str, Field(min_length=1, max_length=512)] | None = None
