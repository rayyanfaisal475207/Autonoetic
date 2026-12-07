"""Transactional outbox writer.

Call ``add_event`` inside the same transaction as the canonical change it describes: both are
committed together or neither is. The relay publishes committed events later.
"""

from datetime import datetime

from autonoetic_contracts.events import EventEnvelope
from sqlalchemy import insert
from sqlalchemy.orm import Session

from autonoetic.db.models import OutboxEvent
from autonoetic.observability import current_trace_id


def add_event(session: Session, event: EventEnvelope, *, created_at: datetime) -> None:
    # Plain INSERT without RETURNING: the application role may insert but not read outbox rows.
    session.execute(
        insert(OutboxEvent).values(
            event_id=event.event_id,
            user_id=event.user_id,
            aggregate_type=event.aggregate_type,
            aggregate_id=event.aggregate_id,
            aggregate_version=event.aggregate_version,
            event_type=event.event_type.value,
            schema_version=event.schema_version,
            payload=event.payload,
            # The request's or the handling event's trace, so one ID follows the work (MC6).
            trace_id=event.trace_id or current_trace_id(),
            idempotency_key=event.idempotency_key,
            occurred_at=event.occurred_at,
            created_at=created_at,
        )
    )
