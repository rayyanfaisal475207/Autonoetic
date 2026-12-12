"""Drive sync orchestration: connector construction and one sync run per picked file.

Runs in the sync worker (``autonoetic_sync``), the only role that can read OAuth tokens. The
Google token is the Calendar one: Drive was added to the same grant (MVP2 4).

* **First sync** (on pick): the file whole, and a change token taken before it.
* **Poll** (every 15 min, like Calendar): the changes since the stored token; the file is
  read again only if it changed, was trashed or restored, or was removed.
* **Reconcile** (hourly): the file whole again. The sink stores a new version only if the
  content changed, so an unchanged file costs a metadata read and a download.
* Failures follow the shared runner: auth → ``reauth_required``; 403/404 on the file →
  the source is blocked as ``permission_lost``; retries exhausted → ``delayed``.
"""

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from uuid import UUID

import httpx
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from autonoetic.clock import Clock
from autonoetic.connectors.google_drive.connector import (
    GoogleDriveConfig,
    GoogleDriveConnector,
    classify_drive,
)
from autonoetic.connectors.sdk.crypto import Keyring
from autonoetic.connectors.sdk.http import ProviderHttp, TokenSource
from autonoetic.connectors.sdk.oauth import OAuthClientConfig
from autonoetic.connectors.sdk.runner import (
    SourceNotSyncableError,
    SyncOutcome,
    mark_push_job,
    run_sync,
)
from autonoetic.connectors.sdk.tokens import StoredTokenSource
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import DriveFile, Source, SyncCursor, SyncJob, User
from autonoetic.drive.sink import DriveSink
from autonoetic.ingestion.objects import ObjectStore

# "push": a push notification asked for it (MVP2 11); it runs as a poll does.
SYNC_KINDS = frozenset({"initial", "poll", "reconcile", "manual", "push"})


@dataclass
class DriveRuntime:
    """Everything needed to talk to Google Drive for one deployment."""

    keyring: Keyring
    oauth: OAuthClientConfig
    http: httpx.Client
    api_base: str = "https://www.googleapis.com/drive/v3"
    page_size: int = 1000
    sleep: Callable[[float], None] = field(default=time.sleep)

    def connector(self, tokens: TokenSource, clock: Clock) -> GoogleDriveConnector:
        http = ProviderHttp(
            self.http, tokens, now=clock.now, sleep=self.sleep, classify=classify_drive
        )
        return GoogleDriveConnector(
            http, GoogleDriveConfig(api_base=self.api_base, page_size=self.page_size)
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
    if source is None or source.source_type != "gdrive_file":
        return None
    if source.connected_account_id is None or session.get(DriveFile, source_id) is None:
        return None
    user = session.get(User, user_id)
    return _Plan(
        account_id=source.connected_account_id,
        data_class=user.data_class if user is not None else "synthetic",
        sensitivity=source.default_sensitivity,
    )


def sync_source(
    engine: Engine,
    runtime: DriveRuntime,
    objects: ObjectStore,
    clock: Clock,
    *,
    user_id: UUID,
    source_id: UUID,
    kind: str = "poll",
) -> SyncOutcome | None:
    """One sync run for a picked file. Returns None when the source can't be synced."""
    if kind not in SYNC_KINDS:
        raise ValueError(f"unknown sync kind {kind!r}")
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
    sink = DriveSink(
        user_id=user_id,
        source_id=source_id,
        data_class=plan.data_class,
        sensitivity=plan.sensitivity,
        objects=objects,
        contents=connector.contents,
        removed=connector.removed,
        now=clock.now(),
    )
    try:
        outcome = run_sync(
            engine, connector, user_id=user_id, source_id=source_id, sink=sink, clock=clock
        )
    except SourceNotSyncableError:
        return None
    if kind == "reconcile":
        with tenant_transaction(engine, user_id) as session:
            job = session.get(SyncJob, outcome.job_id)
            if job is not None:
                job.kind = "reconcile"
    if kind == "push":
        mark_push_job(engine, user_id, outcome.job_id)
    return outcome


def source_type(engine: Engine, user_id: UUID, source_id: UUID) -> str | None:
    """Which connector a sync request is for (None for an unknown or foreign source)."""
    with tenant_transaction(engine, user_id) as session:
        source = session.get(Source, source_id)
        return source.source_type if source is not None else None
