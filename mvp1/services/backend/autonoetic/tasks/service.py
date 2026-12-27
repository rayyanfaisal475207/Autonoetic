"""Google Tasks sync orchestration: connector construction, polls, reconciliation (MVP3 M3-02).

Runs in the sync worker (``autonoetic_sync``), the only role that reads OAuth tokens. The API
only lists task lists with the fresh token of a just-completed authorization.

* **Poll** (every 15 min, A5): the tasks updated since the list's cursor.
* **Reconcile** (hourly): the whole list again. A task Google no longer returns at all
  (purged, or moved to another list) is cancelled as a provider deletion, so a missed
  deletion can't stay open for long. The account's task lists are refreshed then too.
* **Refused cursor**: one budgeted full listing, from the SDK runner (SRS Table 15).

Tasks share the Google connection's OAuth client and token with Calendar, Drive and Gmail; the
disconnect revocation is Calendar's (``calendar.service.revoke_account``).
"""

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from uuid import UUID

import httpx
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from autonoetic.clock import Clock
from autonoetic.connectors.google_tasks.connector import (
    SOURCE_TYPE,
    GoogleTasksConfig,
    GoogleTasksConnector,
    TaskListInfo,
    classify_tasks,
)
from autonoetic.connectors.sdk.crypto import Keyring
from autonoetic.connectors.sdk.errors import ProviderError
from autonoetic.connectors.sdk.http import ProviderHttp, TokenSource
from autonoetic.connectors.sdk.oauth import OAuthClientConfig
from autonoetic.connectors.sdk.runner import (
    SourceNotSyncableError,
    SyncOutcome,
    run_sync,
)
from autonoetic.connectors.sdk.tokens import StoredTokenSource
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import Source, SourceItem, SyncCursor, SyncJob, TaskListCandidate, User
from autonoetic.tasks.sink import TasksSink, cancel

logger = logging.getLogger(__name__)

LIST_REFRESH_AFTER = timedelta(minutes=50)  # once per hourly reconciliation round
SYNC_KINDS = frozenset({"initial", "poll", "reconcile", "manual"})


@dataclass
class TasksRuntime:
    """Everything needed to talk to Google Tasks for one deployment."""

    keyring: Keyring
    oauth: OAuthClientConfig
    http: httpx.Client
    api_base: str = "https://tasks.googleapis.com/tasks/v1"
    page_size: int = 100
    sleep: Callable[[float], None] = field(default=time.sleep)

    def connector(self, tokens: TokenSource, clock: Clock) -> GoogleTasksConnector:
        http = ProviderHttp(
            self.http, tokens, now=clock.now, sleep=self.sleep, classify=classify_tasks
        )
        return GoogleTasksConnector(
            http, GoogleTasksConfig(api_base=self.api_base, page_size=self.page_size)
        )

    def stored_tokens(
        self, engine: Engine, clock: Clock, *, user_id: UUID, account_id: UUID
    ) -> StoredTokenSource:
        return StoredTokenSource(
            engine,
            user_id=user_id,
            account_id=account_id,
            keyring=self.keyring,
            oauth=self.oauth,
            http=self.http,
            clock=clock,
        )


@dataclass(frozen=True)
class _Plan:
    account_id: UUID
    data_class: str
    sensitivity: str


def _plan(session: Session, user_id: UUID, source_id: UUID) -> _Plan | None:
    source = session.get(Source, source_id)
    if source is None or source.source_type != SOURCE_TYPE or source.connected_account_id is None:
        return None
    user = session.get(User, user_id)
    return _Plan(
        account_id=source.connected_account_id,
        data_class=user.data_class if user is not None else "synthetic",
        sensitivity=source.default_sensitivity,
    )


def sync_tasks_source(
    engine: Engine,
    runtime: TasksRuntime,
    clock: Clock,
    *,
    user_id: UUID,
    source_id: UUID,
    kind: str = "poll",
) -> SyncOutcome | None:
    """One sync run for a selected task list. None when the source can't be synced."""
    if kind == "push":
        kind = "poll"  # Tasks has no push channel; a stray request runs as a poll
    if kind not in SYNC_KINDS:
        raise ValueError(f"unknown sync kind {kind!r}")
    now = clock.now()
    with tenant_transaction(engine, user_id) as session:
        plan = _plan(session, user_id, source_id)
        if plan is None:
            return None
        if kind == "reconcile":
            cursor = session.get(SyncCursor, source_id)
            if cursor is not None:
                cursor.full_sync_required = True
    tokens = runtime.stored_tokens(engine, clock, user_id=user_id, account_id=plan.account_id)
    connector = runtime.connector(tokens, clock)
    sink = TasksSink(
        user_id=user_id,
        source_id=source_id,
        data_class=plan.data_class,
        sensitivity=plan.sensitivity,
        now=now,
    )
    try:
        outcome = run_sync(
            engine, connector, user_id=user_id, source_id=source_id, sink=sink, clock=clock
        )
    except SourceNotSyncableError:
        return None
    if outcome.status == "succeeded":
        with tenant_transaction(engine, user_id) as session:
            job = session.get(SyncJob, outcome.job_id)
            listed_whole = job is not None and (job.kind == "initial" or outcome.resynced)
        if listed_whole:
            # Only a complete full listing shows what Google no longer has.
            missing = cancel_missing(engine, user_id, source_id, sink.seen, clock.now())
            with tenant_transaction(engine, user_id) as session:
                job = session.get(SyncJob, outcome.job_id)
                if job is not None:
                    job.items_deleted += missing
                    if kind == "reconcile":
                        job.kind = "reconcile"
            outcome = replace(outcome, items_deleted=outcome.items_deleted + missing)
    if kind == "reconcile" and outcome.status == "succeeded":
        refresh_task_lists(engine, connector, clock, user_id=user_id, account_id=plan.account_id)
    return outcome


def cancel_missing(
    engine: Engine, user_id: UUID, source_id: UUID, seen: set[str], now: datetime
) -> int:
    """After a full listing: active tasks Google no longer returns were removed upstream."""
    removed = 0
    with tenant_transaction(engine, user_id) as session:
        rows = session.scalars(
            select(SourceItem).where(
                SourceItem.source_id == source_id, SourceItem.status == "active"
            )
        ).all()
        for row in rows:
            if row.provider_item_id not in seen and cancel(session, row, now):
                removed += 1
    return removed


def refresh_task_lists(
    engine: Engine,
    connector: GoogleTasksConnector,
    clock: Clock,
    *,
    user_id: UUID,
    account_id: UUID,
) -> bool:
    """Refresh the account's task lists during reconciliation, at most once an hour. A failure
    is logged and skipped: the list is advisory, and the list's own sync already succeeded."""
    now = clock.now()
    with tenant_transaction(engine, user_id) as session:
        last = session.scalar(
            select(func.max(TaskListCandidate.listed_at)).where(
                TaskListCandidate.connected_account_id == account_id
            )
        )
    if last is not None and now - last < LIST_REFRESH_AFTER:
        return False
    try:
        lists = connector.list_task_lists()
    except ProviderError as exc:
        logger.warning("task list refresh skipped: %s", exc.code)
        return False
    with tenant_transaction(engine, user_id) as session:
        store_task_lists(session, user_id=user_id, account_id=account_id, lists=lists, now=now)
    return True


def store_task_lists(
    session: Session,
    *,
    user_id: UUID,
    account_id: UUID,
    lists: list[TaskListInfo],
    now: datetime,
) -> None:
    """Record what the user may select. Listing never syncs anything.

    ``lists`` is Google's whole list for the account. A list it no longer contains is marked
    ``gone`` and can't be selected again; its row stays, so a selected list's state and data
    stay visible."""
    listed = {entry.list_id: entry for entry in lists}
    for stale in session.scalars(
        select(TaskListCandidate).where(TaskListCandidate.connected_account_id == account_id)
    ):
        if stale.provider_container_id not in listed:
            stale.gone = True
    for entry in lists:
        row = session.get(TaskListCandidate, (account_id, entry.list_id))
        if row is None:
            row = TaskListCandidate(
                connected_account_id=account_id,
                provider_container_id=entry.list_id,
                user_id=user_id,
            )
            session.add(row)
        row.title = entry.title[:200]
        row.provider_updated_at = entry.updated
        row.listed_at = now
        row.gone = False
