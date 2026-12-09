"""Inbound push notifications: verification, deduplication, and a sync request (MVP2 11).

A Calendar or Drive notification (``POST /api/v1/webhooks/google``) carries no data, only
``X-Goog-*`` headers naming the channel. It is handled in one transaction:

1. ``push_channel_lookup`` finds the channel's row and owner (no tenant is known yet). An ID
   the app never issued answers **404**; with no grant to stop it with, it is only audited
   (Google stops sending when the channel expires).
2. The channel token's SHA-256 is compared with the stored hash in constant time, and the
   resource ID with the one Google granted. A mismatch answers **401** with a security audit
   event (REQ-4.2-18).
3. A verified notification on a channel nobody wants any more (stopped, replaced and
   expired, recorded as failed to open, or its calendar, picked files or account
   disconnected) answers **404** and asks the worker to send ``channels.stop`` for the
   resource the notification named (REQ-4.2-18).
4. The delivery's message number is recorded; a delivery already seen does nothing.
5. The first message after a watch (``X-Goog-Resource-State: sync``) is accepted without a
   sync. Any other asks for the existing incremental sync of what the channel watches, and
   nothing more: the sync reads the provider as a poll would.

A Gmail push (``POST /api/v1/webhooks/pubsub``) is a Pub/Sub envelope whose ``data`` names the
mailbox address and its new ``historyId``:

1. The OIDC token is verified first (``autonoetic.push.oidc``); an invalid one answers **401**
   with a security audit event, before anything in the body is used. If Google's keys can't
   be fetched the answer is **503**, so Pub/Sub delivers again later.
2. ``push_mailbox_lookup`` finds the mailbox's watch by the address's SHA-256 (the address
   itself is never stored or logged). A mailbox the app doesn't watch, or no longer wants
   to (labels deselected, disconnected), is acknowledged (204) and audited: any other status
   makes Pub/Sub redeliver for up to a week. For an unwanted watch the worker is asked to
   bring it in line (``users.stop``).
3. The Pub/Sub ``messageId`` is recorded; a redelivery does nothing.
4. The mailbox's incremental history sync is enqueued. The ``historyId`` in the push is not
   used: the sync reads history from the stored cursor, exactly as a poll does.

Responses carry no detail beyond the status; audit rows and logs carry IDs and codes only.
"""

import base64
import binascii
import hmac
import json
import logging
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from sqlalchemy import Engine, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from autonoetic.calendar.schedule import request_sync
from autonoetic.db.engine import anonymous_transaction, set_tenant
from autonoetic.db.models import PushChannel, PushDelivery
from autonoetic.metrics import WEBHOOK_DELIVERIES
from autonoetic.policy.audit import Actor, write_audit
from autonoetic.push.channels import (
    channel_live,
    hash_address,
    hash_token,
    picked_files,
    request_channel_stop,
    request_watch,
    target_for_row,
)
from autonoetic.push.oidc import (
    KeysUnavailableError,
    OidcVerifier,
    TokenRejectedError,
    bearer_token,
)

log = logging.getLogger(__name__)

CHANNEL_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
# A placeholder compared against when a channel has no token hash, so every path does one
# constant-time comparison.
_NO_HASH = "0" * 64


class Outcome(StrEnum):
    SYNC_REQUESTED = "sync_requested"
    ACCEPTED = "accepted"  # verified; nothing to sync (the "sync" message after a watch)
    DUPLICATE = "duplicate"
    UNKNOWN = "unknown"  # 404
    REJECTED = "rejected"  # 401
    INVALID = "invalid"  # 400: not a notification at all
    DISABLED = "disabled"  # 404: push is off in this deployment
    IGNORED = "ignored"  # 204: verified, but for no mailbox the app watches (Pub/Sub acked)
    UNAVAILABLE = "unavailable"  # 503: the token can't be checked now; Pub/Sub retries


@dataclass(frozen=True)
class ChannelNotice:
    """The ``X-Goog-*`` headers of a Calendar or Drive notification."""

    channel_id: str
    token: str
    resource_id: str
    resource_state: str
    message_number: int

    def __repr__(self) -> str:  # never print the channel token
        return f"ChannelNotice(channel_id={self.channel_id!r}, state={self.resource_state!r})"


def channel_notice(headers: Mapping[str, str]) -> ChannelNotice | None:
    """Parse the headers; None when a required one is missing or malformed."""
    channel_id = headers.get("x-goog-channel-id", "")
    resource_id = headers.get("x-goog-resource-id", "")
    state = headers.get("x-goog-resource-state", "")
    number = headers.get("x-goog-message-number", "")
    if not CHANNEL_ID.match(channel_id) or not resource_id or len(resource_id) > 256:
        return None
    if not state or len(state) > 32 or not number.isdigit() or len(number) > 18:
        return None
    return ChannelNotice(
        channel_id=channel_id,
        token=headers.get("x-goog-channel-token", "")[:256],
        resource_id=resource_id,
        resource_state=state,
        message_number=int(number),
    )


def token_matches(presented: str, stored_hash: str | None) -> bool:
    """Constant-time comparison of the presented token's hash with the stored one."""
    matches = hmac.compare_digest(hash_token(presented), stored_hash or _NO_HASH)
    return matches and stored_hash is not None and bool(presented)


def _audit(
    session: Session,
    now: datetime,
    action: str,
    *,
    user_id: UUID | None,
    channel: PushChannel | None,
    reason: str,
    webhook: str,
    ip_hash: str | None,
) -> None:
    write_audit(
        session,
        at=now,
        actor=Actor.SYSTEM,
        action=action,
        user_id=user_id,
        target_type="push_channel" if channel is not None else None,
        target_id=str(channel.id) if channel is not None else None,
        details={
            "webhook": webhook,
            "reason": reason,
            **({"provider": channel.provider} if channel is not None else {}),
        },
        ip_hash=ip_hash,
    )


def record_delivery(
    session: Session, channel: PushChannel, delivery_id: str, now: datetime
) -> bool:
    """Record a delivery ID for the channel; False when it was already recorded (a replay)."""
    inserted = session.execute(
        insert(PushDelivery)
        .values(
            channel_row_id=channel.id,
            delivery_id=delivery_id,
            user_id=channel.user_id,
            received_at=now,
        )
        .on_conflict_do_nothing()
        .returning(PushDelivery.delivery_id)
    ).first()
    return inserted is not None


def request_push_syncs(session: Session, channel: PushChannel, now: datetime) -> int:
    """Ask for the incremental sync of what the channel watches: its calendar or mailbox, or
    every picked Drive file of the account."""
    if channel.provider == "google_drive":
        sources = [s.id for s in picked_files(session, channel.account_id)]
    else:
        target = target_for_row(session, channel)
        sources = [channel.source_id] if target.source_ref and channel.source_id else []
    for source_id in sources:
        request_sync(session, channel.user_id, source_id, "push", now)
    return len(sources)


def receive_channel_notice(
    engine: Engine, notice: ChannelNotice, *, now: datetime, ip_hash: str | None
) -> Outcome:
    outcome = _receive(engine, notice, now=now, ip_hash=ip_hash)
    WEBHOOK_DELIVERIES.labels("google", outcome.value).inc()
    if outcome in (Outcome.REJECTED, Outcome.UNKNOWN):
        log.warning("google webhook %s", outcome.value)
    return outcome


def _receive(
    engine: Engine, notice: ChannelNotice, *, now: datetime, ip_hash: str | None
) -> Outcome:
    with anonymous_transaction(engine) as session:
        found = session.execute(
            text("SELECT id, user_id FROM push_channel_lookup(:channel_id)"),
            {"channel_id": notice.channel_id},
        ).first()
        if found is None:
            token_matches(notice.token, None)  # the same work as a known channel
            _audit(
                session,
                now,
                "webhook.unknown_channel",
                user_id=None,
                channel=None,
                reason="unknown_channel",
                webhook="google",
                ip_hash=ip_hash,
            )
            return Outcome.UNKNOWN
        set_tenant(session, found.user_id)
        channel = session.get(PushChannel, found.id)
        if channel is None:  # the lookup returned it under this tenant
            raise LookupError("push channel row vanished")
        token_ok = token_matches(notice.token, channel.token_hash)
        resource_ok = channel.resource_id is None or hmac.compare_digest(
            notice.resource_id, channel.resource_id
        )
        if not token_ok or not resource_ok:
            _audit(
                session,
                now,
                "webhook.rejected",
                user_id=channel.user_id,
                channel=channel,
                reason="bad_token" if not token_ok else "resource_mismatch",
                webhook="google",
                ip_hash=ip_hash,
            )
            return Outcome.REJECTED
        if not channel_live(session, channel, now):
            _audit(
                session,
                now,
                "webhook.unknown_channel",
                user_id=channel.user_id,
                channel=channel,
                reason=f"channel_{channel.state}",
                webhook="google",
                ip_hash=ip_hash,
            )
            request_channel_stop(session, channel.user_id, channel.id, notice.resource_id, now)
            return Outcome.UNKNOWN
        if not record_delivery(session, channel, str(notice.message_number), now):
            return Outcome.DUPLICATE
        channel.last_message_number = max(channel.last_message_number or 0, notice.message_number)
        channel.last_push_at = now
        if notice.resource_state == "sync":
            return Outcome.ACCEPTED
        request_push_syncs(session, channel, now)
        return Outcome.SYNC_REQUESTED


# --- Gmail through Pub/Sub ---------------------------------------------------------------------


@dataclass(frozen=True)
class PubsubPush:
    """A Gmail push: the Pub/Sub message ID and what Gmail put in ``data``."""

    message_id: str
    email_address: str
    history_id: int

    def __repr__(self) -> str:  # never print the address
        return f"PubsubPush(message_id={self.message_id!r})"


def pubsub_push(body: bytes) -> PubsubPush | None:
    """Parse the push envelope; None when it isn't a Gmail notification."""
    try:
        envelope = json.loads(body)
        message = envelope["message"]
        message_id = message.get("messageId") or message.get("message_id")
        data = json.loads(base64.b64decode(message["data"], validate=False))
        address, history = data["emailAddress"], data["historyId"]
    except (ValueError, KeyError, TypeError, AttributeError, binascii.Error):
        return None
    if not (isinstance(message_id, str) and 0 < len(message_id) <= 128):
        return None
    if not (isinstance(address, str) and "@" in address and len(address) <= 320):
        return None
    try:
        history_id = int(history)
    except (TypeError, ValueError):
        return None
    return PubsubPush(message_id, address, history_id)


def receive_pubsub(
    engine: Engine,
    verifier: OidcVerifier,
    *,
    authorization: str | None,
    body: bytes,
    now: datetime,
    ip_hash: str | None,
) -> Outcome:
    outcome = _receive_pubsub(
        engine, verifier, authorization=authorization, body=body, now=now, ip_hash=ip_hash
    )
    WEBHOOK_DELIVERIES.labels("pubsub", outcome.value).inc()
    if outcome in (Outcome.REJECTED, Outcome.UNAVAILABLE):
        log.warning("pubsub webhook %s", outcome.value)
    return outcome


def _receive_pubsub(
    engine: Engine,
    verifier: OidcVerifier,
    *,
    authorization: str | None,
    body: bytes,
    now: datetime,
    ip_hash: str | None,
) -> Outcome:
    try:
        verifier.verify(bearer_token(authorization), now)
    except TokenRejectedError as exc:
        with anonymous_transaction(engine) as session:
            _audit(
                session,
                now,
                "webhook.rejected",
                user_id=None,
                channel=None,
                reason=exc.code,
                webhook="pubsub",
                ip_hash=ip_hash,
            )
        log.warning("pubsub token rejected: %s", exc.code)
        return Outcome.REJECTED
    except KeysUnavailableError:
        return Outcome.UNAVAILABLE
    push = pubsub_push(body)
    if push is None:
        return Outcome.INVALID
    with anonymous_transaction(engine) as session:
        found = session.execute(
            text("SELECT id, user_id FROM push_mailbox_lookup(:address_hash)"),
            {"address_hash": hash_address(push.email_address)},
        ).first()
        if found is None:
            _audit(
                session,
                now,
                "webhook.unknown_channel",
                user_id=None,
                channel=None,
                reason="unknown_mailbox",
                webhook="pubsub",
                ip_hash=ip_hash,
            )
            return Outcome.IGNORED
        set_tenant(session, found.user_id)
        channel = session.get(PushChannel, found.id)
        if channel is None:  # the lookup returned it under this tenant
            raise LookupError("push channel row vanished")
        if not channel_live(session, channel, now):
            _audit(
                session,
                now,
                "webhook.unknown_channel",
                user_id=channel.user_id,
                channel=channel,
                reason=f"watch_{channel.state}",
                webhook="pubsub",
                ip_hash=ip_hash,
            )
            if channel.source_id is not None:
                request_watch(session, channel.user_id, channel.source_id, now)
            return Outcome.IGNORED
        if not record_delivery(session, channel, push.message_id, now):
            return Outcome.DUPLICATE
        channel.last_push_at = now
        request_push_syncs(session, channel, now)
        return Outcome.SYNC_REQUESTED
