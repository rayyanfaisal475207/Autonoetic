"""The connector interface (implementation plan, "Connector SDK interface").

A connector is provider-specific translation only. Authorization state, token storage, retries,
cursors, sync jobs, dead letters and status are shared SDK mechanics, so every connector
behaves the same way under failure.

Authorization (``begin_authorization`` / ``complete_authorization``) and token refresh are
handled by ``autonoetic.connectors.sdk.oauth`` from each connector's OAuth configuration.
"""

from collections.abc import Mapping
from typing import Any, Protocol

from autonoetic_contracts.connectors import Provider, SourceItemEnvelope

from autonoetic.connectors.sdk.types import (
    Capability,
    Cursor,
    DisconnectChoice,
    SelectableSource,
    SourceRef,
    SyncBudget,
    SyncResult,
    WebhookVerification,
)


class Connector(Protocol):
    provider: Provider
    cursor_type: str

    def required_scopes(self, capability: Capability) -> list[str]: ...

    def list_selectable_sources(self) -> list[SelectableSource]: ...

    def initial_sync(self, source: SourceRef, budget: SyncBudget) -> SyncResult:
        """Full listing. Returns the provider cursor for the next incremental sync."""
        ...

    def incremental_sync(self, source: SourceRef, cursor: Cursor, budget: SyncBudget) -> SyncResult:
        """Changes since ``cursor``. Raises ``CursorInvalidError`` if the provider rejects it."""
        ...

    def reconcile(self, source: SourceRef) -> SyncResult:
        """Periodic full comparison that catches missed changes and provider deletions."""
        ...

    def normalize(self, raw: Mapping[str, Any], source: SourceRef) -> SourceItemEnvelope:
        """Provider record → canonical envelope. Raises ``MalformedResponseError`` on bad input."""
        ...

    def ensure_push_channel(self, source: SourceRef) -> None:
        """Create or renew a push channel. MVP 1 connectors poll and do nothing here (A5)."""
        ...

    def verify_webhook(self, headers: Mapping[str, str], body: bytes) -> WebhookVerification: ...

    def on_disconnect(self, source: SourceRef, choice: DisconnectChoice) -> None:
        """Provider-side cleanup on disconnect (for example stopping a channel)."""
        ...
