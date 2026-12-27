"""Google Contacts sync orchestration: connector construction, polls, reconciliation (MVP3 M3-03).

Runs in the sync worker (``autonoetic_sync``), the only role that reads OAuth tokens.

* **Poll** (every 15 min, A5): the contacts changed since the People sync token.
* **Reconcile** (hourly): every contact again. A contact Google no longer returns at all is
  removed as a provider deletion, so a missed deletion can't stay in use for long.
* **Expired sync token** (``EXPIRED_SYNC_TOKEN``): one budgeted full listing, from the SDK
  runner (SRS Table 15), followed by the same removal of contacts no longer listed.

Contacts share the Google connection's OAuth client and token with Calendar, Drive, Gmail and
Tasks; the disconnect revocation is Calendar's (``calendar.service.revoke_account``).
"""

import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import datetime
from uuid import UUID

import httpx
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from autonoetic.clock import Clock
from autonoetic.connectors.google_contacts.connector import (
    SOURCE_TYPE,
    GoogleContactsConfig,
    GoogleContactsConnector,
    classify_people,
)
from autonoetic.connectors.sdk.crypto import Keyring
from autonoetic.connectors.sdk.http import ProviderHttp, TokenSource
from autonoetic.connectors.sdk.oauth import OAuthClientConfig
from autonoetic.connectors.sdk.runner import SourceNotSyncableError, SyncOutcome, run_sync
from autonoetic.connectors.sdk.tokens import StoredTokenSource
from autonoetic.contacts.sink import ContactsSink, remove
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import Source, SourceItem, SyncCursor, SyncJob, User

SYNC_KINDS = frozenset({"initial", "poll", "reconcile", "manual"})


@dataclass
class ContactsRuntime:
    """Everything needed to talk to the People API for one deployment."""

    keyring: Keyring
    oauth: OAuthClientConfig
    http: httpx.Client
    api_base: str = "https://people.googleapis.com/v1"
    page_size: int = 1000
    sleep: Callable[[float], None] = field(default=time.sleep)

    def connector(self, tokens: TokenSource, clock: Clock) -> GoogleContactsConnector:
        http = ProviderHttp(
            self.http, tokens, now=clock.now, sleep=self.sleep, classify=classify_people
        )
        return GoogleContactsConnector(
            http, GoogleContactsConfig(api_base=self.api_base, page_size=self.page_size)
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


def sync_contacts_source(
    engine: Engine,
    runtime: ContactsRuntime,
    clock: Clock,
    *,
    user_id: UUID,
    source_id: UUID,
    kind: str = "poll",
) -> SyncOutcome | None:
    """One sync run of the account's contacts. None when the source can't be synced."""
    if kind == "push":
        kind = "poll"  # People has no push channel; a stray request runs as a poll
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
    sink = ContactsSink(
        user_id=user_id,
        source_id=source_id,
        data_class=plan.data_class,
        sensitivity=plan.sensitivity,
        now=now,
    )
    try:
        outcome = run_sync(
            engine,
            runtime.connector(tokens, clock),
            user_id=user_id,
            source_id=source_id,
            sink=sink,
            clock=clock,
        )
    except SourceNotSyncableError:
        return None
    if outcome.status != "succeeded":
        return outcome
    with tenant_transaction(engine, user_id) as session:
        job = session.get(SyncJob, outcome.job_id)
        listed_whole = job is not None and (job.kind == "initial" or outcome.resynced)
    if not listed_whole:
        return outcome
    # Only a complete full listing shows what Google no longer has.
    missing = remove_missing(engine, user_id, source_id, sink.seen, clock.now())
    with tenant_transaction(engine, user_id) as session:
        job = session.get(SyncJob, outcome.job_id)
        if job is not None:
            job.items_deleted += missing
            if kind == "reconcile":
                job.kind = "reconcile"
    return replace(outcome, items_deleted=outcome.items_deleted + missing)


def remove_missing(
    engine: Engine, user_id: UUID, source_id: UUID, seen: set[str], now: datetime
) -> int:
    """After a full listing: active contacts Google no longer returns were deleted there."""
    removed = 0
    with tenant_transaction(engine, user_id) as session:
        rows = session.scalars(
            select(SourceItem).where(
                SourceItem.source_id == source_id, SourceItem.status == "active"
            )
        ).all()
        for row in rows:
            if row.provider_item_id not in seen and remove(session, row, now):
                removed += 1
    return removed
