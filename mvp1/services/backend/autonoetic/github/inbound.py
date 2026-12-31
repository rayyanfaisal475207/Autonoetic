"""Inbound GitHub webhooks: verification, deduplication, and a sync request (MVP3 M3-04).

``POST /api/v1/webhooks/github`` (on only where GitHub can reach the deployment and the App's
webhook secret is set; TBD1, D-13). One delivery is handled in one transaction:

1. The ``X-Hub-Signature-256`` header is checked first, before anything in the body is used:
   HMAC-SHA256 of the raw body with the App's webhook secret, compared in constant time. A
   missing or wrong signature answers **401** with a security audit event (Table 26 row 3;
   REQ-4.2-18).
2. The body names the installation (``installation.id``); ``github_installation_lookup``
   finds who connected it (no tenant is known yet). An installation nobody here connected, and
   GitHub's ``ping``, are acknowledged (204) and nothing else happens.
3. The delivery ID (``X-GitHub-Delivery``) is recorded per installation; a delivery already
   seen does nothing (Table 26 row 4: a redelivery is processed once).
4. The repository's incremental sync is enqueued, or every collected repository's for an
   event about the installation itself (repositories added or removed, suspended). Nothing in
   the payload is stored or used beyond the repository's name: the sync reads GitHub from the
   REST cursor, exactly as a poll does, so a dropped delivery is recovered by the next poll or
   reconciliation (REQ-4.6-07).

Responses carry no detail beyond the status; audit rows and logs carry IDs and codes only.
"""

import hashlib
import hmac
import json
import logging
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import Engine, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from autonoetic.calendar.schedule import request_sync
from autonoetic.connectors.github.connector import SOURCE_TYPE
from autonoetic.db.engine import anonymous_transaction, set_tenant
from autonoetic.db.models import GitHubDelivery, GitHubInstallation, Source
from autonoetic.github.service import request_installation_syncs
from autonoetic.metrics import WEBHOOK_DELIVERIES
from autonoetic.policy.audit import Actor, write_audit
from autonoetic.push.inbound import Outcome

log = logging.getLogger(__name__)

DELIVERY_ID = re.compile(r"^[A-Za-z0-9-]{1,64}$")
EVENT = re.compile(r"^[a-z_]{1,64}$")
SIGNATURE = re.compile(r"^sha256=([0-9a-f]{64})$")
# Events about the records the product reads, and about the installation's reach.
REPOSITORY_EVENTS = frozenset({"issues", "pull_request", "push", "release", "repository"})
INSTALLATION_EVENTS = frozenset({"installation", "installation_repositories"})
WEBHOOK = "github"


@dataclass(frozen=True)
class Delivery:
    event: str
    delivery_id: str
    installation_id: int | None
    repository: str | None  # owner/repo

    def __repr__(self) -> str:
        return f"Delivery(event={self.event!r}, delivery_id={self.delivery_id!r})"


def signature_valid(secret: str, body: bytes, header: str | None) -> bool:
    """``X-Hub-Signature-256`` against HMAC-SHA256 of the raw body, in constant time. A
    missing or malformed header still costs one comparison."""
    expected = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    match = SIGNATURE.match(header or "")
    given = match.group(1) if match else "0" * 64
    return hmac.compare_digest(expected, given) and match is not None


def parse_delivery(headers: Mapping[str, str], body: bytes) -> Delivery | None:
    """The delivery's event, ID, installation and repository; None when it isn't one."""
    event = headers.get("x-github-event") or ""
    delivery_id = headers.get("x-github-delivery") or ""
    if not EVENT.match(event) or not DELIVERY_ID.match(delivery_id):
        return None
    try:
        payload: Any = json.loads(body)
    except ValueError:
        return None
    if not isinstance(payload, dict):
        return None
    installation = payload.get("installation")
    installation_id = installation.get("id") if isinstance(installation, dict) else None
    if not isinstance(installation_id, int) or isinstance(installation_id, bool):
        installation_id = None
    repository = payload.get("repository")
    full_name = repository.get("full_name") if isinstance(repository, dict) else None
    return Delivery(
        event=event,
        delivery_id=delivery_id,
        installation_id=installation_id,
        repository=full_name if isinstance(full_name, str) and len(full_name) <= 200 else None,
    )


def receive_delivery(
    engine: Engine,
    *,
    secret: str,
    headers: Mapping[str, str],
    body: bytes,
    now: datetime,
    ip_hash: str | None,
) -> Outcome:
    outcome = _receive(engine, secret=secret, headers=headers, body=body, now=now, ip_hash=ip_hash)
    WEBHOOK_DELIVERIES.labels(WEBHOOK, outcome.value).inc()
    if outcome in (Outcome.REJECTED, Outcome.INVALID):
        log.warning("github webhook %s", outcome.value)
    return outcome


def _receive(
    engine: Engine,
    *,
    secret: str,
    headers: Mapping[str, str],
    body: bytes,
    now: datetime,
    ip_hash: str | None,
) -> Outcome:
    if not signature_valid(secret, body, headers.get("x-hub-signature-256")):
        with anonymous_transaction(engine) as session:
            signed = bool(headers.get("x-hub-signature-256"))
            reason = "bad_signature" if signed else "missing_signature"
            _audit(session, now, "webhook.rejected", user_id=None, reason=reason, ip_hash=ip_hash)
        return Outcome.REJECTED
    delivery = parse_delivery(headers, body)
    if delivery is None:
        return Outcome.INVALID
    if delivery.installation_id is None or delivery.event == "ping":
        return Outcome.IGNORED
    requested = False
    with anonymous_transaction(engine) as session:
        owners = session.execute(
            text("SELECT id, user_id FROM github_installation_lookup(:installation_id)"),
            {"installation_id": delivery.installation_id},
        ).all()
        if not owners:
            return Outcome.IGNORED
        duplicate = True
        for row_id, user_id in owners:  # one installation may be connected by several users
            set_tenant(session, user_id)
            if not _record(session, row_id, user_id, delivery, now):
                continue
            duplicate = False
            installation = session.get(GitHubInstallation, row_id)
            if installation is None:
                continue
            requested = _request(session, installation, delivery, now) > 0 or requested
    if duplicate:
        return Outcome.DUPLICATE
    return Outcome.SYNC_REQUESTED if requested else Outcome.ACCEPTED


def _record(session: Session, row_id: Any, user_id: Any, delivery: Delivery, now: datetime) -> bool:
    """Record the delivery; False when this installation already had it."""
    result = session.execute(
        insert(GitHubDelivery)
        .values(
            installation_row_id=row_id,
            delivery_id=delivery.delivery_id,
            user_id=user_id,
            event=delivery.event,
            received_at=now,
        )
        .on_conflict_do_nothing(index_elements=["installation_row_id", "delivery_id"])
        .returning(GitHubDelivery.delivery_id)
    )
    return result.first() is not None  # nothing returned: a redelivery


def _request(
    session: Session, installation: GitHubInstallation, delivery: Delivery, now: datetime
) -> int:
    if delivery.event in INSTALLATION_EVENTS:
        # Repositories added or removed, suspended or unsuspended: every collected repository
        # syncs, and a repository the installation lost is found by that sync's access check.
        return request_installation_syncs(session, installation.user_id, installation, "push", now)
    if delivery.event not in REPOSITORY_EVENTS or delivery.repository is None:
        return 0
    source_id = session.scalar(
        select(Source.id).where(
            Source.connected_account_id == installation.account_id,
            Source.source_type == SOURCE_TYPE,
            Source.provider_container_id == delivery.repository,
            Source.connection_status == "connected",
        )
    )
    if source_id is None:
        return 0  # a repository the user doesn't collect from
    request_sync(session, installation.user_id, source_id, "push", now)
    return 1


def _audit(
    session: Session,
    now: datetime,
    action: str,
    *,
    user_id: Any,
    reason: str,
    ip_hash: str | None,
) -> None:
    write_audit(
        session,
        at=now,
        actor=Actor.SYSTEM,
        action=action,
        user_id=user_id,
        details={"webhook": WEBHOOK, "reason": reason},
        ip_hash=ip_hash,
    )
