"""In-memory backend state. One synthetic user; one record per extension install."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from autonoetic_contracts.ext.lifecycle import ActivityItem, DeletionStatus
from autonoetic_contracts.ext.review import IdentityReview, MemoryItem
from autonoetic_contracts.ext.sync import Command, ExtConfig, PrivacyRuleSet, ScoringContext

DeviceStatus = Literal["active", "revoked"]
ConsentStatus = Literal["active", "withdrawn"]

ACCOUNT_EMAIL = "test.user@example.org"


@dataclass
class Device:
    device_id: UUID
    install_id: UUID
    ext_version: str
    contract_version: str
    registered_at: datetime
    status: DeviceStatus = "active"
    consent_status: ConsentStatus = "active"
    disconnected: bool = False


@dataclass
class TokenFamily:
    family_id: str
    device_id: UUID
    refresh_token: str
    refresh_expires_at: datetime
    access_token: str
    access_expires_at: datetime
    rotated: set[str] = field(default_factory=set)
    revoked: bool = False


@dataclass
class AuthCode:
    code: str
    code_challenge: str
    redirect_uri: str
    expires_at: datetime
    used: bool = False


@dataclass
class AcceptedMetadata:
    url_id: str | None
    privacy_level: str


@dataclass
class Fault:
    endpoint: str
    fault: str
    times: int
    retry_after_s: int | None = None
    latency_ms: int | None = None


@dataclass
class MockState:
    config: ExtConfig
    scoring_context: ScoringContext
    memory: dict[UUID, MemoryItem]
    identity_reviews: dict[UUID, IdentityReview]

    devices: dict[UUID, Device] = field(default_factory=dict)
    families: dict[str, TokenFamily] = field(default_factory=dict)
    auth_codes: dict[str, AuthCode] = field(default_factory=dict)

    seen_event_ids: set[UUID] = field(default_factory=set)
    accepted_metadata: dict[UUID, AcceptedMetadata] = field(default_factory=dict)
    content_events: dict[UUID, str] = field(default_factory=dict)
    feedback_events: set[UUID] = field(default_factory=set)
    activity: dict[str, ActivityItem] = field(default_factory=dict)
    tombstones: set[str] = field(default_factory=set)

    rules: PrivacyRuleSet | None = None
    commands: dict[UUID, Command] = field(default_factory=dict)
    acked_commands: set[UUID] = field(default_factory=set)

    deletions: dict[UUID, DeletionStatus] = field(default_factory=dict)
    deletion_requests: dict[UUID, UUID] = field(default_factory=dict)
    disconnects: dict[UUID, dict[str, Any]] = field(default_factory=dict)
    memory_actions: dict[UUID, dict[str, Any] | None] = field(default_factory=dict)
    identity_decisions: dict[UUID, str] = field(default_factory=dict)

    idempotency: dict[str, tuple[str, int, Any]] = field(default_factory=dict)
    current_consent_epoch: datetime | None = None
    deletion_outcome: Literal["completed", "partially_failed"] = "completed"
    last_success_at: datetime | None = None
    rejected_events: int = 0
    accepted_events: int = 0

    faults: list[Fault] = field(default_factory=list)
    requests: list[dict[str, Any]] = field(default_factory=list)
    audit: list[dict[str, Any]] = field(default_factory=list)
