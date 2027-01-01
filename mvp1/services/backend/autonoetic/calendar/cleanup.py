"""The deletion cascade for calendar events (REQ-4.21-01, REQ-4.2-14): a deleted item takes
its event with it.

``deletion.service`` calls :func:`remove_item_calendar` while it deletes the item's rows (the
event points at the item, so it goes first), and :func:`calendar_residue` when it checks that
nothing is left (E12). The event's meeting briefs go with it (``ON DELETE CASCADE``); a brief
that only cited the item is redacted by the brief cleanup before this runs.
"""

from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from autonoetic.db.models import CalendarEvent, MeetingBriefRow


def remove_item_calendar(session: Session, *, item_id: UUID) -> int:
    ids = list(
        session.scalars(select(CalendarEvent.id).where(CalendarEvent.source_item_id == item_id))
    )
    if not ids:
        return 0
    briefs = session.scalar(
        select(func.count())
        .select_from(MeetingBriefRow)
        .where(MeetingBriefRow.calendar_event_id.in_(ids))
    )
    session.execute(delete(CalendarEvent).where(CalendarEvent.id.in_(ids)))
    return len(ids) + int(briefs or 0)


def calendar_residue(session: Session, item_id: UUID) -> int:
    events = session.scalar(
        select(func.count())
        .select_from(CalendarEvent)
        .where(CalendarEvent.source_item_id == item_id)
    )
    briefs = session.scalar(
        select(func.count())
        .select_from(MeetingBriefRow)
        .join(CalendarEvent, CalendarEvent.id == MeetingBriefRow.calendar_event_id)
        .where(CalendarEvent.source_item_id == item_id)
    )
    return int(events or 0) + int(briefs or 0)
