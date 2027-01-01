"""Shared sync lifecycle: jobs, cursors, dead letters and status for every connector.

One run:

1. Record a ``sync_jobs`` row and read the cursor (short transaction).
2. Call the connector outside any transaction: incremental if a valid cursor exists, otherwise
   a full initial sync. A rejected cursor triggers exactly one full resync.
3. Hand every item to the sink, record item failures as dead letters, and advance the cursor
   only if the run completed (short transaction).

Failures never broaden access or invent data:

* auth → ``reauth_required``, cursor and synced data untouched, no retries;
* permission loss or a deleted container → source blocked as ``permission_lost``;
* retries exhausted → a dead-lettered failure, status ``delayed``, cursor untouched;
* the source stopped during a retry wait (``CollectionStoppedError``, REQ-4.2-09) → the run
  ends ``failed`` with ``collection_stopped``: no further request, no dead letter, the source's
  state as the user left it.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from autonoetic_contracts.connectors import SourceItemEnvelope
from autonoetic_contracts.ids import uuid7
from sqlalchemy import Engine, text, update
from sqlalchemy.orm import Session

from autonoetic.clock import Clock
from autonoetic.connectors.sdk.accounts import mark_reauth_required
from autonoetic.connectors.sdk.errors import (
    AuthProviderError,
    CollectionStoppedError,
    CursorInvalidError,
    MalformedResponseError,
    NotFoundProviderError,
    PermissionProviderError,
    ProviderError,
    RetriesExhaustedError,
)
from autonoetic.connectors.sdk.protocol import Connector
from autonoetic.connectors.sdk.retry import retry_guard
from autonoetic.connectors.sdk.status import SyncEvent, SyncState, connection_status_for, transition
from autonoetic.connectors.sdk.types import Cursor, ItemFailure, SourceRef, SyncBudget, SyncResult
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import Source, SyncCursor, SyncFailure, SyncJob

# Writes one item into canonical storage inside the run's transaction. Returns True if the item
# was new or changed; the sink must be idempotent (same provider item + version → no change).
Sink = Callable[[Session, SourceItemEnvelope], bool]


class SourceNotSyncableError(Exception):
    """The source needs reauthorization or was disconnected; the user must act first."""


# May the source be read now? Product consent held, the source's own consent not withdrawn,
# and the source neither disconnected, excluded nor being deleted (REQ-4.2-09). A source that
# lost permission at the provider may still be asked: that is how access comes back.
_COLLECTABLE = text(
    "SELECT product_consent_active() AND NOT source_consent_withdrawn(s.id)"
    " AND s.connection_status NOT IN ('reauth_required', 'disconnected')"
    " AND s.retained_data_policy = 'usable'"
    " AND s.retrieval_blocked_reason NOT IN ('excluded', 'deleting', 'consent_withdrawn')"
    " FROM sources s WHERE s.id = :s"
)


def collectable(engine: Engine, user_id: UUID, source_id: UUID) -> bool:
    with tenant_transaction(engine, user_id) as session:
        return bool(session.execute(_COLLECTABLE, {"s": source_id}).scalar())


def _guard(engine: Engine, user_id: UUID, source_id: UUID) -> Callable[[], None]:
    def check() -> None:
        if not collectable(engine, user_id, source_id):
            raise CollectionStoppedError("collection_stopped", "the source may not be read now")

    return check


@dataclass(frozen=True)
class SyncOutcome:
    job_id: UUID
    status: str  # sync_jobs.status: succeeded | partial | failed
    state: SyncState
    error_code: str | None
    items_seen: int
    items_changed: int
    items_deleted: int
    resynced: bool


def _failure_class(error: ProviderError) -> str:
    if isinstance(error, AuthProviderError):
        return "auth"
    if isinstance(error, RetriesExhaustedError):
        return "rate_limited" if error.last.code in ("http_429", "rate_limited") else "retryable"
    if isinstance(error, MalformedResponseError):
        return "malformed"
    return "non_retryable"


def run_sync(
    engine: Engine,
    connector: Connector,
    *,
    user_id: UUID,
    source_id: UUID,
    sink: Sink,
    clock: Clock,
    budget: SyncBudget | None = None,
) -> SyncOutcome:
    budget = budget or SyncBudget()
    started = clock.now()
    job_id = uuid7(started)

    with tenant_transaction(engine, user_id) as session:
        source = session.get(Source, source_id)
        if source is None:
            raise LookupError("source not found")  # RLS: also raised for another user's source
        if source.connection_status in ("reauth_required", "disconnected"):
            raise SourceNotSyncableError(source.connection_status)
        ref = SourceRef(source_id, user_id, source.provider_container_id)
        cursor_row = session.get(SyncCursor, source_id)
        if cursor_row is None:
            cursor_row = SyncCursor(
                source_id=source_id,
                user_id=user_id,
                cursor_type=connector.cursor_type,
                full_sync_required=True,
            )
            session.add(cursor_row)
        cursor = (
            Cursor(cursor_row.cursor_type, cursor_row.value)
            if cursor_row.value and not cursor_row.full_sync_required
            else None
        )
        account_id = source.connected_account_id
        session.add(
            SyncJob(
                id=job_id,
                user_id=user_id,
                source_id=source_id,
                kind="incremental" if cursor else "initial",
                status="running",
                items_seen=0,
                items_changed=0,
                items_deleted=0,
                cursor_before=cursor.value if cursor else None,
                started_at=started,
            )
        )
    state = transition(SyncState.CONNECTED, SyncEvent.START)

    resynced = False
    error: ProviderError | None = None
    result: SyncResult | None = None
    try:
        with retry_guard(_guard(engine, user_id, source_id)):
            if cursor is not None:
                try:
                    result = connector.incremental_sync(ref, cursor, budget)
                except CursorInvalidError:
                    resynced = True
                    _require_full_sync(engine, user_id, source_id)
                    result = connector.initial_sync(ref, budget)
            else:
                result = connector.initial_sync(ref, budget)
    except ProviderError as exc:
        error = exc

    finished = clock.now()
    with tenant_transaction(engine, user_id) as session:
        job = session.get(SyncJob, job_id)
        if job is None:
            raise LookupError("sync job disappeared")
        job.finished_at = finished
        if isinstance(error, CollectionStoppedError):
            job.status, job.error_code = "failed", error.code
            return SyncOutcome(job.id, "failed", state, error.code, 0, 0, 0, resynced)
        if error is not None:
            return _record_failure(
                session,
                job,
                error,
                account_id=account_id,
                source_id=source_id,
                state=state,
                resynced=resynced,
                now=finished,
            )
        if result is None:
            raise RuntimeError("connector returned no result")
        seen = changed = deleted = 0
        for item in result.items:
            seen += 1
            if sink(session, item):
                changed += 1
                deleted += int(item.deleted)
        for failure in result.item_failures:
            _dead_letter(session, job, failure, now=finished)
        cursor_row = session.get(SyncCursor, source_id)
        if cursor_row is None:
            raise LookupError("sync cursor disappeared")
        if result.complete and result.next_cursor is not None:
            cursor_row.cursor_type = result.next_cursor.cursor_type
            cursor_row.value = result.next_cursor.value
            cursor_row.obtained_at = finished
            cursor_row.full_sync_required = False
            job.cursor_after = result.next_cursor.value
        partial = not result.complete or bool(result.item_failures)
        job.status = "partial" if partial else "succeeded"
        job.items_seen, job.items_changed, job.items_deleted = seen, changed, deleted
        job.error_code = "cursor_invalid" if resynced else None
        state = transition(state, SyncEvent.PARTIAL if partial else SyncEvent.SUCCEEDED)
        _set_source_state(session, source_id, state, blocked=None)
        return SyncOutcome(
            job_id, job.status, state, job.error_code, seen, changed, deleted, resynced
        )


def _require_full_sync(engine: Engine, user_id: UUID, source_id: UUID) -> None:
    with tenant_transaction(engine, user_id) as session:
        row = session.get(SyncCursor, source_id)
        if row is not None:
            row.value = None
            row.full_sync_required = True


def _dead_letter(session: Session, job: SyncJob, failure: ItemFailure, *, now: datetime) -> None:
    session.add(
        SyncFailure(
            id=uuid7(now),
            user_id=job.user_id,
            sync_job_id=job.id,
            provider_item_id=failure.provider_item_id,
            error_class=failure.error_class,
            error_code=failure.error_code[:64],
            attempts=1,
            dead_lettered_at=now,
            created_at=now,
        )
    )


def _record_failure(
    session: Session,
    job: SyncJob,
    error: ProviderError,
    *,
    account_id: UUID | None,
    source_id: UUID,
    state: SyncState,
    resynced: bool,
    now: datetime,
) -> SyncOutcome:
    if isinstance(error, AuthProviderError):
        event, blocked = SyncEvent.AUTH_FAILED, None
        if account_id is not None:
            mark_reauth_required(
                session, user_id=job.user_id, account_id=account_id, code=error.code, now=now
            )
    elif isinstance(error, PermissionProviderError | NotFoundProviderError):
        event, blocked = SyncEvent.PERMISSION_LOST, "permission_lost"
    elif isinstance(error, RetriesExhaustedError):
        event, blocked = SyncEvent.RETRYABLE_FAILURE, None
    else:
        event, blocked = SyncEvent.FAILED, None
    attempts = error.attempts if isinstance(error, RetriesExhaustedError) else 1
    session.add(
        SyncFailure(
            id=uuid7(now),
            user_id=job.user_id,
            sync_job_id=job.id,
            provider_item_id=None,
            error_class=_failure_class(error),
            error_code=error.code[:64],
            attempts=attempts,
            dead_lettered_at=now,
            created_at=now,
        )
    )
    job.status = "failed"
    job.error_code = error.code[:64]
    new_state = transition(state, event)
    _set_source_state(session, source_id, new_state, blocked=blocked)
    return SyncOutcome(job.id, "failed", new_state, job.error_code, 0, 0, 0, resynced)


def _set_source_state(
    session: Session, source_id: UUID, state: SyncState, *, blocked: str | None
) -> None:
    values: dict[str, str] = {"connection_status": connection_status_for(state).value}
    if blocked is not None:
        values["retrieval_blocked_reason"] = blocked
    session.execute(update(Source).where(Source.id == source_id).values(**values))


def mark_push_job(engine: Engine, user_id: UUID, job_id: UUID) -> None:
    """A sync a push notification asked for (MVP2 11) is recorded as a ``webhook`` job when it
    ran incrementally (a full resync keeps its ``initial`` kind)."""
    with tenant_transaction(engine, user_id) as session:
        job = session.get(SyncJob, job_id)
        if job is not None and job.kind == "incremental":
            job.kind = "webhook"
