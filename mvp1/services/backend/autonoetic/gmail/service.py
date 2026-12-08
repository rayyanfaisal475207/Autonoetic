"""Gmail sync orchestration: connector construction and one sync run per mailbox.

Runs in the sync worker (``autonoetic_sync``), the only role that can read OAuth tokens. The
Google token is the Calendar one: Gmail was added to the same grant (MVP2 5).

* **Full sync** (first selection, a newly selected label, attachments turned on, hourly
  reconciliation, or after a history 404): the selected labels listed, new messages read.
* **Poll** (every 15 min): the history since the stored ``historyId``, label by label.
* **Budget.** A history 404 during a poll means a full resync; at most one per mailbox within
  ``resync_every`` (provisional: a day). Beyond it the run is ``delayed`` with
  ``resync_budget`` and the next one after the window resyncs.
* Failures follow the shared runner: auth → ``reauth_required`` (data and selection kept);
  retries exhausted → ``delayed``.
"""

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

import httpx
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from autonoetic.clock import Clock
from autonoetic.connectors.gmail.connector import (
    GmailConfig,
    GmailConnector,
    classify_gmail,
)
from autonoetic.connectors.gmail.policy import GmailPolicy
from autonoetic.connectors.sdk.crypto import Keyring
from autonoetic.connectors.sdk.http import ProviderHttp, TokenSource
from autonoetic.connectors.sdk.oauth import OAuthClientConfig
from autonoetic.connectors.sdk.runner import SourceNotSyncableError, SyncOutcome, run_sync
from autonoetic.connectors.sdk.tokens import StoredTokenSource
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import (
    GmailLabel,
    GmailMailbox,
    GmailMessage,
    Source,
    SourceItem,
    SyncCursor,
    SyncJob,
    User,
)
from autonoetic.gmail.sink import GmailSink
from autonoetic.ingestion.objects import ObjectStore

SYNC_KINDS = frozenset({"initial", "poll", "reconcile", "manual"})


@dataclass
class GmailRuntime:
    """Everything needed to talk to Gmail for one deployment."""

    keyring: Keyring
    oauth: OAuthClientConfig
    http: httpx.Client
    api_base: str = "https://gmail.googleapis.com/gmail/v1"
    policy: GmailPolicy = field(default_factory=GmailPolicy)
    sleep: Callable[[float], None] = field(default=time.sleep)

    def connector(
        self,
        tokens: TokenSource,
        clock: Clock,
        *,
        labels: tuple[str, ...],
        known: frozenset[str],
        attachments: bool,
        resync_allowed: bool,
        account_id: UUID | None = None,
    ) -> GmailConnector:
        http = ProviderHttp(
            self.http, tokens, now=clock.now, sleep=self.sleep, classify=classify_gmail
        )
        return GmailConnector(
            http,
            GmailConfig(api_base=self.api_base),
            labels=labels,
            known=known,
            policy=self.policy,
            attachments=attachments,
            resync_allowed=resync_allowed,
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
    labels: tuple[str, ...]
    known: frozenset[str]
    attachments: bool
    resync_allowed: bool


def _plan(
    session: Session, user_id: UUID, source_id: UUID, policy: GmailPolicy, now: datetime
) -> _Plan | None:
    source = session.get(Source, source_id)
    if source is None or source.source_type != "gmail_mailbox":
        return None
    mailbox = session.get(GmailMailbox, source_id)
    if source.connected_account_id is None or mailbox is None:
        return None
    labels = tuple(
        session.scalars(
            select(GmailLabel.label_id)
            .where(
                GmailLabel.account_id == mailbox.account_id,
                GmailLabel.selected.is_(True),
                GmailLabel.gone.is_(False),
            )
            .order_by(GmailLabel.label_id)
        )
    )
    known = frozenset(
        session.scalars(
            select(GmailMessage.message_id)
            .join(SourceItem, SourceItem.id == GmailMessage.source_item_id)
            .where(GmailMessage.source_id == source_id, SourceItem.status != "deleted")
        )
    )
    cursor = session.get(SyncCursor, source_id)
    cursor_valid = cursor is not None and bool(cursor.value) and not cursor.full_sync_required
    # A full sync only follows a valid cursor when Gmail refused it (history 404): budget it.
    recent = (
        mailbox.last_full_sync_at is not None
        and now - mailbox.last_full_sync_at < policy.resync_every
    )
    user = session.get(User, user_id)
    return _Plan(
        account_id=source.connected_account_id,
        data_class=user.data_class if user is not None else "synthetic",
        sensitivity=source.default_sensitivity,
        labels=labels,
        known=known,
        attachments=mailbox.attachments_enabled,
        resync_allowed=not (cursor_valid and recent),
    )


def sync_source(
    engine: Engine,
    runtime: GmailRuntime,
    objects: ObjectStore,
    clock: Clock,
    *,
    user_id: UUID,
    source_id: UUID,
    kind: str = "poll",
) -> SyncOutcome | None:
    """One sync run for a mailbox. Returns None when there is nothing to sync."""
    if kind not in SYNC_KINDS:
        raise ValueError(f"unknown sync kind {kind!r}")
    now = clock.now()
    with tenant_transaction(engine, user_id) as session:
        plan = _plan(session, user_id, source_id, runtime.policy, now)
        if plan is None or not plan.labels:
            return None
        if kind == "reconcile":
            cursor = session.get(SyncCursor, source_id)
            if cursor is not None:
                cursor.full_sync_required = True
    tokens = runtime.stored_tokens(engine, clock, user_id=user_id, account_id=plan.account_id)
    connector = runtime.connector(
        tokens,
        clock,
        labels=plan.labels,
        known=plan.known,
        attachments=plan.attachments,
        resync_allowed=plan.resync_allowed or kind == "reconcile",
        account_id=plan.account_id,
    )
    sink = GmailSink(
        user_id=user_id,
        source_id=source_id,
        data_class=plan.data_class,
        sensitivity=plan.sensitivity,
        objects=objects,
        messages=connector.messages,
        selected=frozenset(plan.labels),
        now=now,
        grace=runtime.policy.label_grace,
    )
    try:
        outcome = run_sync(
            engine, connector, user_id=user_id, source_id=source_id, sink=sink, clock=clock
        )
    except SourceNotSyncableError:
        return None
    with tenant_transaction(engine, user_id) as session:
        job = session.get(SyncJob, outcome.job_id)
        full = job is not None and (job.kind == "initial" or outcome.resynced)
        if job is not None and kind == "reconcile":
            job.kind = "reconcile"
        if full and outcome.status in ("succeeded", "partial"):
            mailbox = session.get(GmailMailbox, source_id)
            if mailbox is not None:
                mailbox.last_full_sync_at = now
                mailbox.capped = connector.capped
                mailbox.updated_at, mailbox.row_version = now, mailbox.row_version + 1
    return outcome
