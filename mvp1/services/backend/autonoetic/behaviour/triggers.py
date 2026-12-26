"""Relevant events (REQ-4.14-02: features within 5 minutes of a relevant event).

The worker's ``behaviour_trigger`` consumer (``workers/dispatch.py``) calls :func:`on_event` for
the event types in :data:`RELEVANT`. An event is relevant when it can change the user's
activity: an item of an approved source changed or was deleted (a calendar event or a Drive
file, not an upload or an email), or a task changed. It pulls the user's ``behaviour_refresh``
job forward (``behaviour.jobs.request_refresh``); the job does the work.
"""

from datetime import datetime

from autonoetic_contracts.events import EventEnvelope, EventType
from sqlalchemy import Engine, select

from autonoetic.behaviour.config import default_config
from autonoetic.behaviour.ingest import SOURCE_TYPES
from autonoetic.behaviour.jobs import request_refresh
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import Source, SourceItem

RELEVANT = frozenset(
    {EventType.SOURCE_ITEM_CHANGED, EventType.SOURCE_ITEM_DELETED, EventType.TASK_CHANGED}
)


def on_event(engine: Engine, event: EventEnvelope, *, now: datetime) -> datetime | None:
    """When the user's refresh will run, or None if the event is not relevant."""
    if event.event_type not in RELEVANT:
        return None
    approved = {SOURCE_TYPES[s] for s in default_config().approved_sources if s in SOURCE_TYPES}
    with tenant_transaction(engine, event.user_id) as session:
        if event.aggregate_type == "source_item":
            kind = session.scalar(
                select(Source.source_type)
                .join(SourceItem, SourceItem.source_id == Source.id)
                .where(SourceItem.id == event.aggregate_id)
            )
            # An item already removed by a deletion is recomputed by the deletion itself.
            if kind is None or kind not in approved:
                return None
        return request_refresh(session, user_id=event.user_id, now=now)
