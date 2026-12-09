"""Push channels: when one is wanted, opening, renewal and stopping (MVP2 11).

Push only ever **asks for a sync**: a notification enqueues the source's existing incremental
sync, nothing more. Polling (15 min) and hourly reconciliation stay on beside it, so a lost
push, a failed renewal or an expired channel costs latency, never data. Push is off unless the
public webhook base URL is configured (``Settings.push_enabled``): local and CI poll.

* **What is watched.** A Calendar channel per selected calendar; one Drive channel per Google
  account (``changes.watch`` covers every picked file of the account; a notification asks
  each picked file to poll its own change token); a Gmail watch per mailbox on its selected
  labels only (``users.watch`` with ``labelFilterBehavior: include``), watched again when
  the selection changes. Gmail pushes through Pub/Sub, so it also needs the topic and the
  push service account (``PushConfig.gmail_ready``); without them the mailbox polls.
* **When.** ``ensure_push_channel`` runs after each sync of a source (and on request): it opens
  the channel if the source wants one and has none, and stops a channel nobody wants any more.
  The renewal scan (``claim_and_request_renewals``, on the scheduler) hands each channel to
  ``maintain_channel`` before it expires.
* **Renewal** opens the replacement first. Only once Google has granted it does the old channel
  become ``stopping`` and get stopped at Google; a failed renewal leaves the old channel as it
  was, records the error code and is retried with backoff (5 min doubling to 1 h). Both
  channels' notifications are accepted during the overlap.
* **Tokens.** Each channel gets a fresh random token; only its SHA-256 is stored. The webhook
  compares hashes in constant time (``autonoetic.push.inbound``).

Every function runs in the sync worker (``autonoetic_sync``), the only role that can read the
OAuth tokens needed to call Google. Logs carry provider and error codes only.
"""

import hashlib
import logging
import secrets
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Protocol, cast
from uuid import UUID

from autonoetic_contracts.ids import uuid7
from sqlalchemy import Engine, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from autonoetic.calendar.schedule import connector_request
from autonoetic.calendar.service import CalendarRuntime
from autonoetic.clock import Clock
from autonoetic.config import Settings
from autonoetic.connectors.gmail.connector import GmailConnector
from autonoetic.connectors.sdk.errors import NotFoundProviderError, ProviderError
from autonoetic.connectors.sdk.types import ChannelRequest, OpenedChannel, SourceRef
from autonoetic.db.engine import set_tenant, tenant_transaction
from autonoetic.db.models import ConnectedAccount, GmailLabel, PushChannel, Source
from autonoetic.drive.service import DriveRuntime
from autonoetic.gmail.service import GmailRuntime
from autonoetic.metrics import PUSH_CHANNEL_OPS

log = logging.getLogger(__name__)

WEBHOOK_GOOGLE_PATH = "/api/v1/webhooks/google"
WEBHOOK_PUBSUB_PATH = "/api/v1/webhooks/pubsub"
PROVIDER_OF_SOURCE = {
    "gcal_calendar": "google_calendar",
    "gdrive_file": "google_drive",
    "gmail_mailbox": "gmail",
}
LIVE_STATES = ("active", "stopping")
OPENING_ABANDONED_AFTER = timedelta(minutes=10)  # a worker died between asking and recording
RENEWAL_LEASE = timedelta(minutes=10)  # a claimed renewal is claimable again after this
RETRY_FIRST = timedelta(minutes=5)
RETRY_LONGEST = timedelta(hours=1)
DELIVERY_RETENTION = timedelta(days=8)  # Pub/Sub retries for up to 7 days


@dataclass(frozen=True)
class PushConfig:
    """Push settings of one deployment; None (from ``from_settings``) when push is off."""

    base_url: str
    channel_ttl: timedelta = timedelta(days=7)
    renew_before: timedelta = timedelta(hours=24)
    # Gmail through Pub/Sub: the topic Gmail publishes to, and the push subscription's
    # service account and audience that every push token must carry.
    gmail_topic: str | None = None
    pubsub_service_account: str | None = None
    pubsub_audience_override: str | None = None
    jwks_url: str = "https://www.googleapis.com/oauth2/v3/certs"

    @property
    def google_address(self) -> str:
        return self.base_url.rstrip("/") + WEBHOOK_GOOGLE_PATH

    @property
    def pubsub_address(self) -> str:
        return self.base_url.rstrip("/") + WEBHOOK_PUBSUB_PATH

    @property
    def pubsub_audience(self) -> str:
        return self.pubsub_audience_override or self.pubsub_address

    @property
    def gmail_ready(self) -> bool:
        """Gmail pushes only with a topic to watch into and a push identity to verify."""
        return bool(self.gmail_topic and self.pubsub_service_account)

    @classmethod
    def from_settings(cls, settings: Settings) -> "PushConfig | None":
        if not settings.push_webhook_base_url:
            return None
        return cls(
            base_url=settings.push_webhook_base_url,
            channel_ttl=timedelta(hours=settings.push_channel_ttl_hours),
            renew_before=timedelta(hours=settings.push_renew_before_hours),
            gmail_topic=settings.gmail_pubsub_topic,
            pubsub_service_account=settings.pubsub_push_service_account,
            pubsub_audience_override=settings.pubsub_audience,
            jwks_url=settings.google_jwks_url,
        )


class PushConnector(Protocol):
    def open_push_channel(self, source: SourceRef, request: ChannelRequest) -> OpenedChannel: ...

    def stop_push_channel(self, channel_id: str, resource_id: str | None) -> None: ...


@dataclass
class PushRuntimes:
    """The push config and the connectors' runtimes (the worker's, from its settings)."""

    config: PushConfig | None
    calendar: CalendarRuntime | None = None
    drive: DriveRuntime | None = None
    gmail: GmailRuntime | None = None

    def connector(
        self, provider: str, engine: Engine, clock: Clock, *, user_id: UUID, account_id: UUID
    ) -> PushConnector | None:
        if provider == "google_calendar" and self.calendar is not None:
            tokens = self.calendar.stored_tokens(
                engine, clock, user_id=user_id, account_id=account_id
            )
            return self.calendar.connector(tokens, clock)
        if provider == "google_drive" and self.drive is not None:
            tokens = self.drive.stored_tokens(engine, clock, user_id=user_id, account_id=account_id)
            return self.drive.connector(tokens, clock)
        if provider == "gmail" and self.gmail is not None:
            tokens = self.gmail.stored_tokens(engine, clock, user_id=user_id, account_id=account_id)
            return self.gmail.connector(
                tokens,
                clock,
                labels=(),
                known=frozenset(),
                attachments=False,
                resync_allowed=False,
                account_id=account_id,
            )
        return None


@dataclass(frozen=True)
class Target:
    """What one channel watches: a calendar, an account's Drive change list, or a mailbox's
    selected labels."""

    provider: str
    user_id: UUID
    account_id: UUID
    source_id: UUID | None  # None: Drive (one channel per account)
    source_ref: SourceRef | None  # what the connector is given; None: nothing to watch
    label_ids: tuple[str, ...] = ()


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def hash_address(address: str) -> str:
    """How a mailbox address is kept: Pub/Sub names the mailbox by address in each push."""
    return hashlib.sha256(address.strip().lower().encode("utf-8")).hexdigest()


def retry_after(failures: int) -> timedelta:
    """Backoff after ``failures`` failed attempts: 5 min, doubling, at most 1 h."""
    return min(RETRY_FIRST * (1 << min(max(failures - 1, 0), 8)), RETRY_LONGEST)


def renew_at(config: PushConfig, now: datetime, expires_at: datetime) -> datetime:
    """When the renewal scan should replace a channel: ``renew_before`` ahead of expiry, or
    half-way through a channel granted for less than twice that."""
    return expires_at - min(config.renew_before, (expires_at - now) / 2)


# --- what is wanted -----------------------------------------------------------------------------


def _syncable(source: Source) -> bool:
    return (
        source.connection_status == "connected"
        and source.retrieval_blocked_reason != "permission_lost"
    )


def picked_files(session: Session, account_id: UUID) -> list[Source]:
    """The account's picked Drive files that still sync (one channel serves them all)."""
    return [
        s
        for s in session.scalars(
            select(Source)
            .where(Source.connected_account_id == account_id, Source.source_type == "gdrive_file")
            .order_by(Source.id)
        )
        if _syncable(s)
    ]


def _ref(source: Source) -> SourceRef:
    return SourceRef(source.id, source.user_id, source.provider_container_id)


def selected_labels(session: Session, account_id: UUID) -> tuple[str, ...]:
    """The mailbox's selected labels, in a stable order (what the Gmail watch filters on)."""
    return tuple(
        session.scalars(
            select(GmailLabel.label_id)
            .where(
                GmailLabel.account_id == account_id,
                GmailLabel.selected.is_(True),
                GmailLabel.gone.is_(False),
            )
            .order_by(GmailLabel.label_id)
        )
    )


def target_of(
    session: Session, provider: str, user_id: UUID, account_id: UUID, source_id: UUID | None
) -> Target:
    """The target for a channel of ``provider``; ``source_ref`` is None when nothing there
    wants push any more (source or account disconnected, blocked, no picked file or no
    selected label left)."""
    account = session.get(ConnectedAccount, account_id)
    if account is None or account.status != "connected":
        return Target(provider, user_id, account_id, source_id, None)
    if provider == "google_drive":
        files = picked_files(session, account_id)
        return Target(provider, user_id, account_id, None, _ref(files[0]) if files else None)
    source = session.get(Source, source_id) if source_id is not None else None
    if source is None or not _syncable(source):
        return Target(provider, user_id, account_id, source_id, None)
    if provider == "gmail":
        labels = selected_labels(session, account_id)
        ref = _ref(source) if labels else None
        return Target(provider, user_id, account_id, source_id, ref, labels)
    return Target(provider, user_id, account_id, source_id, _ref(source))


def _usable(config: PushConfig, target: Target) -> Target:
    """Without its Pub/Sub settings a mailbox wants no watch (it polls)."""
    if target.provider == "gmail" and not config.gmail_ready:
        return replace(target, source_ref=None)
    return target


def target_for_source(session: Session, user_id: UUID, source_id: UUID) -> Target | None:
    """The channel target a source belongs to; None for a source push doesn't cover."""
    source = session.get(Source, source_id)
    if source is None or source.connected_account_id is None:
        return None
    provider = PROVIDER_OF_SOURCE.get(source.source_type)
    if provider is None:
        return None
    keyed = None if provider == "google_drive" else source.id
    return target_of(session, provider, user_id, source.connected_account_id, keyed)


def target_for_row(session: Session, row: PushChannel) -> Target:
    return target_of(session, row.provider, row.user_id, row.account_id, row.source_id)


def active_channel(session: Session, target: Target) -> PushChannel | None:
    query = select(PushChannel).where(
        PushChannel.provider == target.provider,
        PushChannel.account_id == target.account_id,
        PushChannel.state == "active",
    )
    if target.source_id is None:
        query = query.where(PushChannel.source_id.is_(None))
    else:
        query = query.where(PushChannel.source_id == target.source_id)
    return session.scalars(query).first()


def channel_live(session: Session, row: PushChannel, now: datetime) -> bool:
    """A notification on this channel is wanted: the channel is active (or being replaced),
    unexpired, and what it watches still syncs. A channel still being opened counts too:
    Google sends its first message as soon as it grants the channel, which can be before the
    worker records it."""
    opening = row.state == "opening" and row.created_at > now - OPENING_ABANDONED_AFTER
    if not opening and (
        row.state not in LIVE_STATES or row.expires_at is None or row.expires_at <= now
    ):
        return False
    return target_for_row(session, row).source_ref is not None


# --- requests through the outbox ---------------------------------------------------------------


def request_watch(session: Session, user_id: UUID, source_id: UUID, now: datetime) -> None:
    """Ask the worker to bring the source's channel in line (open, re-watch or stop)."""
    connector_request(session, user_id, now, {"action": "watch", "source_id": str(source_id)})


def request_channel_check(
    session: Session, user_id: UUID, channel_row_id: UUID, now: datetime
) -> None:
    """Ask the worker to renew the channel, or stop it if it isn't wanted any more."""
    payload = {"action": "push_channel", "channel_row_id": str(channel_row_id)}
    connector_request(session, user_id, now, payload)


def request_channel_stop(
    session: Session, user_id: UUID, channel_row_id: UUID, resource_id: str, now: datetime
) -> None:
    """Ask the worker to stop the channel at Google: a verified notification arrived on a
    channel nobody wants. ``resource_id`` is the one the notification named (a channel whose
    opening was recorded as failed has none stored)."""
    payload = {
        "action": "stop_channel",
        "channel_row_id": str(channel_row_id),
        "resource_id": resource_id,
    }
    connector_request(session, user_id, now, payload)


def claim_and_request_renewals(engine: Engine, *, now: datetime, limit: int = 200) -> int:
    """The renewal scan (scheduler, sync role): claim channels due for renewal or a retried
    stop and ask the worker to handle each; prune delivery IDs too old to be replayed."""
    with Session(engine, expire_on_commit=False) as session, session.begin():
        rows = session.execute(
            text(
                "SELECT user_id, channel_row_id FROM claim_due_push_renewals(:now, :lease, :limit)"
            ),
            {"now": now, "lease": RENEWAL_LEASE, "limit": limit},
        ).all()
        for row in rows:
            set_tenant(session, row.user_id)  # each outbox row under its own tenant
            request_channel_check(session, row.user_id, row.channel_row_id, now)
        session.execute(
            text("SELECT prune_push_deliveries(:before)"), {"before": now - DELIVERY_RETENTION}
        )
    return len(rows)


# --- opening, renewal and stopping ---------------------------------------------------------------


def ensure_push_channel(
    engine: Engine, runtimes: PushRuntimes, clock: Clock, *, user_id: UUID, source_id: UUID
) -> str:
    """Bring the source's channel in line: open one if it is wanted and missing (or expired),
    stop it if it isn't wanted. A live channel is left to the renewal scan. Returns what was
    done: disabled, unsupported, not_wanted, current, opened, renewed, stopped, busy or failed.
    """
    if runtimes.config is None:
        return "disabled"
    now = clock.now()
    with tenant_transaction(engine, user_id) as session:
        found = target_for_source(session, user_id, source_id)
        if found is None:
            return "unsupported"
        target = _usable(runtimes.config, found)
        active = active_channel(session, target)
        active_id = active.id if active is not None else None
        current = (
            active is not None
            and active.expires_at is not None
            and active.expires_at > now
            and tuple(active.label_ids) == target.label_ids
        )
    if target.source_ref is None:
        if active_id is None:
            return "not_wanted"
        return stop_channel(engine, runtimes, clock, user_id=user_id, channel_row_id=active_id)
    if current:
        return "current"
    return open_channel(engine, runtimes, clock, target, replacing=active_id)


def maintain_channel(
    engine: Engine, runtimes: PushRuntimes, clock: Clock, *, user_id: UUID, channel_row_id: UUID
) -> str:
    """The renewal scan's step for one channel: renew it if still wanted, else stop it; a
    ``stopping`` channel is stopped again (its earlier stop failed)."""
    if runtimes.config is None:
        return "disabled"
    with tenant_transaction(engine, user_id) as session:
        row = session.get(PushChannel, channel_row_id)
        if row is None or row.state not in LIVE_STATES:
            return "gone"
        target = _usable(runtimes.config, target_for_row(session, row))
        stopping = row.state == "stopping"
    if stopping or target.source_ref is None:
        return stop_channel(engine, runtimes, clock, user_id=user_id, channel_row_id=channel_row_id)
    return open_channel(engine, runtimes, clock, target, replacing=channel_row_id)


def _abandon_stale_openings(engine: Engine, target: Target, now: datetime) -> None:
    with tenant_transaction(engine, target.user_id) as session:
        for row in session.scalars(
            select(PushChannel).where(
                PushChannel.provider == target.provider,
                PushChannel.account_id == target.account_id,
                PushChannel.state == "opening",
                PushChannel.created_at < now - OPENING_ABANDONED_AFTER,
            )
        ):
            if row.source_id == target.source_id:
                _set(row, now, state="failed", last_error_code="abandoned")


def _set(row: PushChannel, now: datetime, **values: object) -> None:
    for name, value in values.items():
        setattr(row, name, value)
    row.updated_at, row.row_version = now, row.row_version + 1


def open_channel(
    engine: Engine,
    runtimes: PushRuntimes,
    clock: Clock,
    target: Target,
    *,
    replacing: UUID | None = None,
) -> str:
    """Open a channel for ``target`` and make it the active one. The active channel it
    replaces (if any) is stopped at Google only after the new one was granted. A Gmail watch
    replaces the previous one at Google by itself (``users.stop`` would end the new one too),
    so a replaced Gmail row is only recorded stopped."""
    config = runtimes.config
    if config is None or target.source_ref is None:
        return "disabled" if config is None else "not_wanted"
    now = clock.now()
    operation = "renew" if replacing else "open"
    gmail = target.provider == "gmail"

    def failed(code: str, new_id: UUID | None = None) -> str:
        _open_failed(engine, target.user_id, new_id, replacing, code, now)
        PUSH_CHANNEL_OPS.labels(target.provider, operation, code).inc()
        log.warning("push channel %s failed for %s: %s", operation, target.provider, code)
        return "failed"

    connector = runtimes.connector(
        target.provider, engine, clock, user_id=target.user_id, account_id=target.account_id
    )
    if connector is None:
        return failed("not_configured")
    address_hash: str | None = None
    if gmail:
        try:  # Pub/Sub names the mailbox by address: keep its hash to find the watch
            address_hash = hash_address(cast(GmailConnector, connector).profile_address())
        except ProviderError as exc:
            return failed(exc.code)
    _abandon_stale_openings(engine, target, now)
    token = secrets.token_urlsafe(32)
    new_id, channel_id = uuid7(now), str(uuid7(now))
    try:
        with tenant_transaction(engine, target.user_id) as session:
            session.add(
                PushChannel(
                    id=new_id,
                    user_id=target.user_id,
                    account_id=target.account_id,
                    source_id=target.source_id,
                    provider=target.provider,
                    channel_id=channel_id,
                    token_hash=None if gmail else hash_token(token),
                    address_hash=address_hash,
                    label_ids=list(target.label_ids),
                    state="opening",
                    renew_failures=0,
                    created_at=now,
                    updated_at=now,
                    row_version=1,
                )
            )
            session.flush()
    except IntegrityError:
        return "busy"  # another worker is opening this target's channel right now
    request = ChannelRequest(
        channel_id=channel_id,
        address=config.pubsub_address if gmail else config.google_address,
        token="" if gmail else token,
        expires_at=now + config.channel_ttl,
        topic=config.gmail_topic if gmail else None,
        label_ids=target.label_ids,
    )
    try:
        opened = connector.open_push_channel(target.source_ref, request)
    except ProviderError as exc:
        return failed(exc.code, new_id)
    stop_old: UUID | None = None
    with tenant_transaction(engine, target.user_id) as session:
        old = active_channel(session, target)
        if old is not None:
            # Out of the way first: one active channel per target (unique index).
            done = gmail or old.expires_at is None or old.expires_at <= now
            _set(old, now, state="stopped" if done else "stopping", replaced_by=new_id)
            old.renew_at = None if done else now
            session.flush()
            stop_old = None if done else old.id
        new = session.get(PushChannel, new_id)
        if new is None:  # written above; never missing
            raise LookupError("push channel row vanished")
        _set(
            new,
            now,
            state="active",
            resource_id=opened.resource_id,
            expires_at=opened.expires_at,
            renew_at=renew_at(config, now, opened.expires_at),
        )
    PUSH_CHANNEL_OPS.labels(target.provider, operation, "ok").inc()
    if stop_old is not None:
        stop_channel(engine, runtimes, clock, user_id=target.user_id, channel_row_id=stop_old)
    return "renewed" if replacing else "opened"


def _open_failed(
    engine: Engine,
    user_id: UUID,
    new_id: UUID | None,
    replacing: UUID | None,
    code: str,
    now: datetime,
) -> None:
    with tenant_transaction(engine, user_id) as session:
        new = session.get(PushChannel, new_id) if new_id else None
        if new is not None:
            _set(new, now, state="failed", last_error_code=code[:100])
        old = session.get(PushChannel, replacing) if replacing else None
        if old is not None and old.state == "active":
            # The old channel keeps serving until it expires; polling covers the rest.
            failures = old.renew_failures + 1
            _set(
                old,
                now,
                renew_failures=failures,
                renew_at=now + retry_after(failures),
                last_error_code=code[:100],
            )


def stop_channel(
    engine: Engine,
    runtimes: PushRuntimes,
    clock: Clock,
    *,
    user_id: UUID,
    channel_row_id: UUID,
    resource_id: str | None = None,
    force: bool = False,
) -> str:
    """Stop a channel at Google and record it ``stopped`` (also when Google no longer knows
    it). A failure keeps it ``stopping`` and is retried by the renewal scan with backoff; an
    expired channel is recorded stopped without asking Google. ``force`` (a notification
    arrived on it) asks Google even for a channel recorded stopped or failed."""
    now = clock.now()
    with tenant_transaction(engine, user_id) as session:
        row = session.get(PushChannel, channel_row_id)
        if row is None:
            return "gone"
        if row.expires_at is not None and row.expires_at <= now:
            if row.state in LIVE_STATES:
                _set(row, now, state="stopped", renew_at=None)
            return "expired"
        if row.state not in LIVE_STATES and not force:
            return "gone"
        if row.state == "active":
            _set(row, now, state="stopping")
        provider, account_id, channel_id = row.provider, row.account_id, row.channel_id
        resource_id = resource_id or row.resource_id
    connector = runtimes.connector(provider, engine, clock, user_id=user_id, account_id=account_id)
    try:
        if connector is None:
            raise ProviderError("not_configured", "no runtime for this provider")
        connector.stop_push_channel(channel_id, resource_id)
    except NotFoundProviderError:
        pass  # Google no longer has it: stopped all the same
    except ProviderError as exc:
        with tenant_transaction(engine, user_id) as session:
            row = session.get(PushChannel, channel_row_id)
            if row is not None and row.state in LIVE_STATES:
                failures = row.renew_failures + 1
                _set(
                    row,
                    now,
                    renew_failures=failures,
                    renew_at=now + retry_after(failures),
                    last_error_code=exc.code[:100],
                )
        PUSH_CHANNEL_OPS.labels(provider, "stop", exc.code).inc()
        log.warning("push channel stop failed for %s: %s", provider, exc.code)
        return "failed"
    with tenant_transaction(engine, user_id) as session:
        row = session.get(PushChannel, channel_row_id)
        if row is not None and row.state in LIVE_STATES:
            _set(row, now, state="stopped", renew_at=None)
    PUSH_CHANNEL_OPS.labels(provider, "stop", "ok").inc()
    return "stopped"


def stop_account_channels(
    engine: Engine, runtimes: PushRuntimes, clock: Clock, *, user_id: UUID, account_id: UUID
) -> int:
    """Disconnect: stop every live channel of the account while its grant still works."""
    with tenant_transaction(engine, user_id) as session:
        ids = list(
            session.scalars(
                select(PushChannel.id).where(
                    PushChannel.account_id == account_id, PushChannel.state.in_(LIVE_STATES)
                )
            )
        )
    stopped = 0
    for channel_row_id in ids:
        outcome = stop_channel(
            engine, runtimes, clock, user_id=user_id, channel_row_id=channel_row_id
        )
        stopped += outcome in ("stopped", "expired")
    return stopped
