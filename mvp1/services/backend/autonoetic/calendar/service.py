"""Calendar sync orchestration: connector construction, polls, reconciliation, revocation.

Runs in the sync worker (``autonoetic_sync`` = ``app_rw`` + ``connector_rw``), the only role
that can read OAuth tokens. The API never calls Google with stored tokens; it only uses the
fresh token of a just-completed authorization to list calendars (``list_calendars``).

* **Poll** (every 15 min, A5): incremental sync from the stored sync token.
* **Reconcile** (hourly): a full listing; items not returned any more are marked
  ``deleted_at_provider``, so a missed cancellation can't stay current for long.
* **Minimization window**: the initial listing asks Google for events from
  ``window_days`` back (``timeMin``). Google forbids ``timeMin`` with a sync token, so the sink
  also drops one-off events that ended before the window.
"""

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from uuid import UUID

import httpx
from autonoetic_contracts.events import EventType
from sqlalchemy import Engine, select, update
from sqlalchemy.orm import Session

from autonoetic.calendar.sink import CalendarSink, emit_item_event
from autonoetic.clock import Clock
from autonoetic.connectors.google_calendar.connector import (
    GoogleCalendarConfig,
    GoogleCalendarConnector,
    classify_google,
)
from autonoetic.connectors.sdk.crypto import DecryptionError, Keyring
from autonoetic.connectors.sdk.errors import AuthProviderError
from autonoetic.connectors.sdk.http import ProviderHttp, TokenSource
from autonoetic.connectors.sdk.oauth import OAuthClientConfig, revoke_token
from autonoetic.connectors.sdk.runner import SourceNotSyncableError, SyncOutcome, run_sync
from autonoetic.connectors.sdk.tokens import StoredTokenSource, delete_tokens, load_tokens
from autonoetic.connectors.sdk.types import SelectableSource
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import (
    CalendarCandidate,
    CalendarEvent,
    Source,
    SourceItem,
    SyncCursor,
    SyncJob,
    User,
)

logger = logging.getLogger(__name__)

POLL_INTERVAL = timedelta(minutes=15)
RECONCILE_INTERVAL = timedelta(hours=1)
DEFAULT_WINDOW_DAYS = 90  # provisional (implementation plan: "provisional minimization window")
SYNC_KINDS = frozenset({"initial", "poll", "reconcile", "manual"})


class StaticTokenSource:
    """The fresh access token of a just-completed authorization (API side, never stored)."""

    def __init__(self, access_token: str) -> None:
        self._token = access_token

    def access_token(self) -> str:
        return self._token

    def refresh(self) -> str:
        raise AuthProviderError("token_rejected", "a freshly issued token was refused")


@dataclass
class CalendarRuntime:
    """Everything needed to talk to Google Calendar for one deployment."""

    keyring: Keyring
    oauth: OAuthClientConfig
    http: httpx.Client
    api_base: str = "https://www.googleapis.com/calendar/v3"
    page_size: int = 250
    window_days: int = DEFAULT_WINDOW_DAYS
    sleep: Callable[[float], None] = field(default=time.sleep)

    def connector(
        self, tokens: TokenSource, clock: Clock, *, time_min: datetime | None = None
    ) -> GoogleCalendarConnector:
        http = ProviderHttp(
            self.http, tokens, now=clock.now, sleep=self.sleep, classify=classify_google
        )
        config = GoogleCalendarConfig(
            api_base=self.api_base,
            page_size=self.page_size,
            time_min=time_min.isoformat().replace("+00:00", "Z") if time_min else None,
        )
        return GoogleCalendarConnector(http, config)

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
    time_zone: str | None


def _plan(session: Session, user_id: UUID, source_id: UUID) -> _Plan | None:
    source = session.get(Source, source_id)
    if source is None or source.source_type != "gcal_calendar":
        return None
    if source.connected_account_id is None:
        return None
    user = session.get(User, user_id)
    candidate = session.get(
        CalendarCandidate, (source.connected_account_id, source.provider_container_id)
    )
    return _Plan(
        account_id=source.connected_account_id,
        data_class=user.data_class if user is not None else "synthetic",
        sensitivity=source.default_sensitivity,
        time_zone=candidate.time_zone if candidate is not None else None,
    )


def sync_source(
    engine: Engine,
    runtime: CalendarRuntime,
    clock: Clock,
    *,
    user_id: UUID,
    source_id: UUID,
    kind: str = "poll",
) -> SyncOutcome | None:
    """One sync run for a selected calendar. Returns None when the source can't be synced."""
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
    window_start = now - timedelta(days=runtime.window_days)
    tokens = runtime.stored_tokens(engine, clock, user_id=user_id, account_id=plan.account_id)
    connector = runtime.connector(tokens, clock, time_min=window_start)
    sink = CalendarSink(
        user_id=user_id,
        source_id=source_id,
        data_class=plan.data_class,
        sensitivity=plan.sensitivity,
        default_tz=plan.time_zone,
        window_start=window_start,
        now=now,
    )
    try:
        outcome = run_sync(
            engine, connector, user_id=user_id, source_id=source_id, sink=sink, clock=clock
        )
    except SourceNotSyncableError:
        return None
    if kind == "reconcile" and outcome.status == "succeeded":
        missing = _mark_missing(engine, user_id, source_id, sink.seen, clock.now())
        with tenant_transaction(engine, user_id) as session:
            job = session.get(SyncJob, outcome.job_id)
            if job is not None:
                job.kind = "reconcile"
                job.items_deleted += missing
    return outcome


def _mark_missing(
    engine: Engine, user_id: UUID, source_id: UUID, seen: set[str], now: datetime
) -> int:
    """Reconciliation: active items the full listing no longer returns were removed upstream."""
    removed = 0
    with tenant_transaction(engine, user_id) as session:
        rows = session.scalars(
            select(SourceItem).where(
                SourceItem.source_id == source_id, SourceItem.status == "active"
            )
        ).all()
        for row in rows:
            if row.provider_item_id in seen:
                continue
            row.status, row.last_seen_at = "deleted_at_provider", now
            row.row_version += 1
            session.execute(
                update(CalendarEvent)
                .where(CalendarEvent.source_item_id == row.id)
                .values(status="cancelled", updated_at=now)
            )
            emit_item_event(session, EventType.SOURCE_ITEM_DELETED, row, now)
            removed += 1
    return removed


def store_calendar_list(
    session: Session,
    *,
    user_id: UUID,
    account_id: UUID,
    calendars: list[SelectableSource],
    now: datetime,
) -> None:
    """Record what the user may select. Listing never syncs anything."""
    for calendar in calendars:
        row = session.get(CalendarCandidate, (account_id, calendar.provider_container_id))
        if row is None:
            row = CalendarCandidate(
                connected_account_id=account_id,
                provider_container_id=calendar.provider_container_id,
                user_id=user_id,
            )
            session.add(row)
        row.display_name = calendar.display_name[:200]
        row.is_primary = calendar.primary
        row.access_role = calendar.access_role
        row.time_zone = calendar.time_zone
        row.listed_at = now


def revoke_account(
    engine: Engine, runtime: CalendarRuntime, *, user_id: UUID, account_id: UUID
) -> bool:
    """Disconnect step in the worker: revoke at Google (best effort), then delete the tokens.

    Tokens that cannot be decrypted cannot be revoked; they are deleted all the same, so a
    disconnect always completes. The grant then lapses at Google (Testing mode: within 7 days)
    or stays until the user removes it in their Google account."""
    try:
        tokens = load_tokens(engine, user_id, account_id, runtime.keyring)
    except DecryptionError:
        logger.warning("disconnect: stored tokens unreadable, deleted without revocation")
        tokens = None
    revoked = False
    if tokens is not None:
        token = tokens.refresh_token or tokens.access_token
        revoked = revoke_token(runtime.http, runtime.oauth, token)
    delete_tokens(engine, user_id, account_id)
    return revoked
