"""Sync scheduling (A5: 15-minute polling, hourly reconciliation) and sync requests.

Every sync is requested through the outbox (``source.connection_changed`` with
``action = sync``), whether it comes from the schedule, a calendar selection or the manual
refresh button. The worker's ``calendar_connector`` consumer runs it, so delivery, retries and
exactly-once processing are the same as for every other event.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from autonoetic_contracts.events import EventEnvelope, EventType
from autonoetic_contracts.ids import uuid7
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from autonoetic.calendar.service import POLL_INTERVAL, RECONCILE_INTERVAL
from autonoetic.db.engine import set_tenant
from autonoetic.db.models import SyncSchedule
from autonoetic.db.outbox import add_event


@dataclass(frozen=True)
class Claim:
    user_id: UUID
    source_id: UUID
    kind: str  # poll | reconcile


def _request(user_id: UUID, now: datetime, payload: dict[str, str]) -> EventEnvelope:
    return EventEnvelope.create(
        event_id=uuid7(now),
        event_type=EventType.SOURCE_CONNECTION_CHANGED,
        user_id=user_id,
        aggregate_type="connector_request",
        aggregate_id=uuid7(now),
        aggregate_version=1,
        occurred_at=now,
        payload=payload,  # type: ignore[arg-type]
    )


def connector_request(
    session: Session, user_id: UUID, now: datetime, payload: dict[str, str]
) -> None:
    """Queue work for the worker's connector consumer (sync, revoke, push channels)."""
    add_event(session, _request(user_id, now, payload), created_at=now)


def request_sync(
    session: Session, user_id: UUID, source_id: UUID, kind: str, now: datetime
) -> None:
    payload = {"action": "sync", "source_id": str(source_id), "kind": kind}
    connector_request(session, user_id, now, payload)


def request_revoke(session: Session, user_id: UUID, account_id: UUID, now: datetime) -> None:
    payload = {"action": "revoke", "account_id": str(account_id)}
    connector_request(session, user_id, now, payload)


def ensure_schedule(session: Session, user_id: UUID, source_id: UUID, now: datetime) -> None:
    """A newly selected calendar syncs now (through ``request_sync``), then on the schedule."""
    row = session.get(SyncSchedule, source_id)
    if row is None:
        session.add(
            SyncSchedule(
                source_id=source_id,
                user_id=user_id,
                next_poll_at=now + POLL_INTERVAL,
                next_reconcile_at=now + RECONCILE_INTERVAL,
            )
        )
    else:
        row.next_poll_at = min(row.next_poll_at, now + POLL_INTERVAL)


def claim_and_request(
    engine: Engine,
    *,
    now: datetime,
    poll: timedelta = POLL_INTERVAL,
    reconcile: timedelta = RECONCILE_INTERVAL,
    limit: int = 200,
) -> list[Claim]:
    """Claim due syncs across users and request each one, in one transaction (sync role)."""
    with Session(engine, expire_on_commit=False) as session, session.begin():
        rows = session.execute(
            text("SELECT user_id, source_id, kind FROM claim_due_syncs(:now, :poll, :rec, :limit)"),
            {"now": now, "poll": poll, "rec": reconcile, "limit": limit},
        ).all()
        claims = [Claim(r.user_id, r.source_id, r.kind) for r in rows]
        for claim in claims:
            set_tenant(session, claim.user_id)  # each outbox row under its own tenant
            request_sync(session, claim.user_id, claim.source_id, claim.kind, now)
    return claims
