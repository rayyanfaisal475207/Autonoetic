"""Value types shared by every connector."""

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from autonoetic_contracts.connectors import SourceItemEnvelope


class Capability(StrEnum):
    READ = "read"
    WRITE = "write"


class DisconnectChoice(StrEnum):
    """Three disconnect choices (implementation plan, "Shared lifecycle mechanics")."""

    STOP_COLLECTION = "stop_collection"
    STOP_AND_EXCLUDE = "stop_and_exclude"
    STOP_AND_DELETE = "stop_and_delete"


@dataclass(frozen=True)
class AuthRedirect:
    url: str
    state: str


@dataclass(frozen=True)
class TokenSet:
    access_token: str
    refresh_token: str | None
    expires_at: datetime | None
    scopes: tuple[str, ...]
    refresh_expiry_hint: datetime | None = None

    def __repr__(self) -> str:  # never print tokens
        return f"TokenSet(scopes={self.scopes!r}, expires_at={self.expires_at!r})"


@dataclass(frozen=True)
class SelectableSource:
    provider_container_id: str
    display_name: str
    source_type: str
    primary: bool = False
    access_role: str | None = None
    time_zone: str | None = None


@dataclass(frozen=True)
class SourceRef:
    """What a connector needs to know about a selected source."""

    source_id: UUID
    user_id: UUID
    provider_container_id: str


@dataclass(frozen=True)
class SyncBudget:
    """Bounds one sync run. A run that hits the budget is marked partial and resumes later."""

    max_pages: int = 50
    max_items: int = 5000


@dataclass(frozen=True)
class Cursor:
    cursor_type: str
    value: str


@dataclass(frozen=True)
class ItemFailure:
    provider_item_id: str | None
    error_class: str  # retryable | non_retryable | auth | rate_limited | malformed
    error_code: str


@dataclass
class SyncResult:
    items: list[SourceItemEnvelope] = field(default_factory=list)
    next_cursor: Cursor | None = None
    complete: bool = True
    item_failures: list[ItemFailure] = field(default_factory=list)


@dataclass(frozen=True)
class ChannelRequest:
    """A push channel to open at the provider (MVP2 11).

    Calendar and Drive deliver to ``address`` with ``token`` echoed back, until
    ``expires_at`` (asked for; the provider may grant less). Gmail publishes to the Pub/Sub
    ``topic`` for the mailbox's ``label_ids`` only, and ignores the rest."""

    channel_id: str
    address: str
    token: str
    expires_at: datetime
    topic: str | None = None
    label_ids: tuple[str, ...] = ()

    def __repr__(self) -> str:  # never print the channel token
        return f"ChannelRequest(channel_id={self.channel_id!r}, expires_at={self.expires_at!r})"


@dataclass(frozen=True)
class OpenedChannel:
    """What the provider granted: its resource ID (None for Gmail) and the expiry."""

    resource_id: str | None
    expires_at: datetime
