"""What goes when a source item is deleted (REQ-4.14-11, REQ-4.21-02; called by the deletion
coordinator before the item's rows are removed).

The item's activity events go, with every feature's link to them. The user's features are then
recomputed without them, and every observation is brought up to date: one that falls below its
minimum support or distinct periods returns to candidate, with the counts and confidence of
what is left. Nothing about the item remains (E12, :func:`behaviour_residue`).
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from autonoetic.behaviour.service import recompute
from autonoetic.db.models import ActivityEventRow, FeatureSupport


def remove_item_activity(session: Session, *, user_id: UUID, item_id: UUID, now: datetime) -> int:
    """Rows removed. Safe to repeat. Recomputes only when something was removed."""
    gone = session.execute(
        delete(ActivityEventRow).where(ActivityEventRow.source_item_id == item_id)
    )
    removed = int(getattr(gone, "rowcount", 0) or 0)
    links = session.execute(delete(FeatureSupport).where(FeatureSupport.source_item_id == item_id))
    removed += int(getattr(links, "rowcount", 0) or 0)
    if removed:
        recompute(session, user_id=user_id, now=now)
    return removed


def behaviour_residue(session: Session, item_id: UUID) -> int:
    """Rows still resting on the deleted item (part of E12's PostgreSQL count)."""
    events = session.scalar(
        select(func.count())
        .select_from(ActivityEventRow)
        .where(ActivityEventRow.source_item_id == item_id)
    )
    links = session.scalar(
        select(func.count())
        .select_from(FeatureSupport)
        .where(FeatureSupport.source_item_id == item_id)
    )
    # A feature still naming an event that is gone was not recomputed without it.
    orphaned = session.execute(
        text(
            "SELECT count(*) FROM behaviour_features f WHERE EXISTS ("
            " SELECT 1 FROM unnest(f.source_event_ids) AS e (id)"
            " WHERE NOT EXISTS (SELECT 1 FROM activity_events a WHERE a.id = e.id))"
        )
    ).scalar_one()
    return int(events or 0) + int(links or 0) + int(orphaned or 0)
