"""Outbox relay skeleton (implementation plan, "Outbox, projection, reconciliation").

Connects as a member of ``outbox_relay``, which can read and mark outbox rows for every user
but nothing else. Each batch locks unpublished rows with ``FOR UPDATE SKIP LOCKED`` so several
relays can run safely. Delivery is at-least-once: consumers must be idempotent.

The publisher is injected; MVP1 3 plugs in the Celery publisher and LISTEN/NOTIFY wake-up.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from autonoetic_contracts.events import EventEnvelope
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from autonoetic.db.models import OutboxEvent

Publisher = Callable[[EventEnvelope], None]
MAX_ERROR_LENGTH = 200


@dataclass(frozen=True)
class RelayResult:
    published: int
    failed: int


def _envelope(row: OutboxEvent) -> EventEnvelope:
    return EventEnvelope.model_validate(
        {
            "event_id": row.event_id,
            "event_type": row.event_type,
            "schema_version": row.schema_version,
            "user_id": row.user_id,
            "aggregate_type": row.aggregate_type,
            "aggregate_id": row.aggregate_id,
            "aggregate_version": row.aggregate_version,
            "occurred_at": row.occurred_at,
            "trace_id": row.trace_id,
            "idempotency_key": row.idempotency_key,
            "payload": row.payload,
        }
    )


def relay_once(
    engine: Engine, publish: Publisher, *, now: datetime, limit: int = 100
) -> RelayResult:
    """Publish one batch of unpublished events in sequence order."""
    published = failed = 0
    with Session(engine, expire_on_commit=False) as session, session.begin():
        rows = session.scalars(
            select(OutboxEvent)
            .where(OutboxEvent.published_at.is_(None))
            .order_by(OutboxEvent.seq)
            .limit(limit)
            .with_for_update(skip_locked=True)
        ).all()
        for row in rows:
            try:
                publish(_envelope(row))
            except Exception as exc:  # noqa: BLE001 - one bad event must not stop the batch
                row.publish_attempts += 1
                row.last_error = f"{type(exc).__name__}: {exc}"[:MAX_ERROR_LENGTH]
                failed += 1
            else:
                row.published_at = now
                row.publish_attempts += 1
                published += 1
    return RelayResult(published=published, failed=failed)
