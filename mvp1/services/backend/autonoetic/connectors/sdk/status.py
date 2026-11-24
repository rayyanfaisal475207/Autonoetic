"""User-visible sync status and its state machine.

Status (implementation plan, "Sync status"): connected, syncing, up_to_date, delayed,
reauth_required, error, disconnected. Only the transitions below are allowed, so a failure can
never silently turn back into "up to date", and a source that needs reauthorization cannot sync
until the user reconnects.
"""

from enum import StrEnum

from autonoetic_contracts.enums import ConnectionStatus


class SyncState(StrEnum):
    CONNECTED = "connected"
    SYNCING = "syncing"
    UP_TO_DATE = "up_to_date"
    DELAYED = "delayed"
    REAUTH_REQUIRED = "reauth_required"
    ERROR = "error"
    DISCONNECTED = "disconnected"


class SyncEvent(StrEnum):
    START = "start"
    SUCCEEDED = "succeeded"
    PARTIAL = "partial"  # budget reached or some items dead-lettered
    RETRYABLE_FAILURE = "retryable_failure"  # retries exhausted; try again later
    AUTH_FAILED = "auth_failed"
    PERMISSION_LOST = "permission_lost"
    FAILED = "failed"
    REAUTHORIZED = "reauthorized"
    DISCONNECT = "disconnect"


class InvalidTransitionError(ValueError):
    pass


_SYNCABLE = (SyncState.CONNECTED, SyncState.UP_TO_DATE, SyncState.DELAYED, SyncState.ERROR)

TRANSITIONS: dict[tuple[SyncState, SyncEvent], SyncState] = {
    **{(state, SyncEvent.START): SyncState.SYNCING for state in _SYNCABLE},
    (SyncState.SYNCING, SyncEvent.SUCCEEDED): SyncState.UP_TO_DATE,
    (SyncState.SYNCING, SyncEvent.PARTIAL): SyncState.DELAYED,
    (SyncState.SYNCING, SyncEvent.RETRYABLE_FAILURE): SyncState.DELAYED,
    (SyncState.SYNCING, SyncEvent.AUTH_FAILED): SyncState.REAUTH_REQUIRED,
    (SyncState.SYNCING, SyncEvent.PERMISSION_LOST): SyncState.ERROR,
    (SyncState.SYNCING, SyncEvent.FAILED): SyncState.ERROR,
    (SyncState.REAUTH_REQUIRED, SyncEvent.REAUTHORIZED): SyncState.CONNECTED,
    (SyncState.DISCONNECTED, SyncEvent.REAUTHORIZED): SyncState.CONNECTED,
    **{
        (state, SyncEvent.DISCONNECT): SyncState.DISCONNECTED
        for state in SyncState
        if state is not SyncState.DISCONNECTED
    },
}


def transition(state: SyncState, event: SyncEvent) -> SyncState:
    try:
        return TRANSITIONS[(state, event)]
    except KeyError:
        raise InvalidTransitionError(
            f"cannot apply {event.value!r} in state {state.value!r}"
        ) from None


def connection_status_for(state: SyncState) -> ConnectionStatus:
    """The stored ``sources.connection_status`` for a sync state."""
    if state is SyncState.REAUTH_REQUIRED:
        return ConnectionStatus.REAUTH_REQUIRED
    if state is SyncState.DISCONNECTED:
        return ConnectionStatus.DISCONNECTED
    return ConnectionStatus.CONNECTED
