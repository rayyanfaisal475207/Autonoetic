"""Step 3: the previous-meeting window (REQ-4.12-05).

"Changes since the last meeting" starts at, in order:

1. ``series``: the previous instance of the event's series (same recurring event);
2. ``overlap``: the last event in the 60 days before with at least 50% of this meeting's
   participants and the same project;
3. ``default``: 30 days before the event (or before now, for a brief about a project alone).

Only events the user may use for planning count.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from autonoetic.briefs.context import BriefContext
from autonoetic.briefs.resolve import Event, Meeting, overlap, participants_of, project_for

LOOKBACK = timedelta(days=60)
DEFAULT = timedelta(days=30)
MIN_OVERLAP = 0.5
WindowReason = Literal["series", "overlap", "default"]


@dataclass(frozen=True)
class Window:
    start: datetime
    end: datetime
    reason: WindowReason
    previous_event_id: UUID | None = None


@dataclass(frozen=True)
class EarlierMeeting:
    event_id: UUID
    start_at: datetime
    participants: frozenset[UUID]
    project_id: UUID | None


def choose_window(
    anchor: datetime,
    now: datetime,
    *,
    series_start: tuple[UUID, datetime] | None,
    earlier: Sequence[EarlierMeeting],
    participants: frozenset[UUID],
    project_id: UUID | None,
) -> Window:
    """The window for a meeting at ``anchor`` (or a project brief made ``now``)."""
    end = now
    if series_start is not None:
        return Window(series_start[1], end, "series", series_start[0])
    for meeting in sorted(earlier, key=lambda m: (m.start_at, str(m.event_id)), reverse=True):
        if anchor - meeting.start_at > LOOKBACK or meeting.start_at >= anchor:
            continue
        if (
            project_id is not None
            and meeting.project_id == project_id
            and overlap(set(participants), set(meeting.participants)) >= MIN_OVERLAP
        ):
            return Window(meeting.start_at, end, "overlap", meeting.event_id)
    return Window(anchor - DEFAULT, end, "default")


def _series_start(
    session: Session, ctx: BriefContext, event: Event
) -> tuple[UUID, datetime] | None:
    if not event.recurring_event_id or event.start_at is None:
        return None
    row = session.execute(
        text(
            "SELECT e.id, e.start_at FROM calendar_events e"
            " WHERE e.recurring_event_id = :r AND e.source_id = :s AND e.start_at < :start"
            " AND e.status <> 'cancelled' AND calendar_event_eligible(e.id, :purpose)"
            " ORDER BY e.start_at DESC, e.id LIMIT 1"
        ),
        {
            "r": event.recurring_event_id,
            "s": event.source_id,
            "start": event.start_at,
            "purpose": ctx.purpose.value,
        },
    ).first()
    return (row[0], row[1]) if row is not None else None


def _earlier(session: Session, ctx: BriefContext, event: Event) -> list[EarlierMeeting]:
    if event.start_at is None:
        return []
    rows = session.execute(
        text(
            "SELECT e.id, e.source_item_id, e.source_id, coalesce(e.title, ''), e.start_at,"
            " e.start_date, e.all_day, e.recurring_event_id FROM calendar_events e"
            " WHERE e.id <> :e AND NOT e.all_day AND e.status <> 'cancelled'"
            " AND e.start_at < :start AND e.start_at >= :since"
            " AND calendar_event_eligible(e.id, :purpose)"
            " ORDER BY e.start_at DESC, e.id LIMIT 50"
        ),
        {
            "e": event.id,
            "start": event.start_at,
            "since": event.start_at - LOOKBACK,
            "purpose": ctx.purpose.value,
        },
    ).all()
    found = []
    for row in rows:
        other = Event(*row)
        if other.source_id not in ctx.allowed_source_ids:
            continue
        people = participants_of(session, ctx, other)
        project = project_for(session, ctx, other.title, people)
        found.append(
            EarlierMeeting(
                other.id,
                row[4],
                frozenset(p.entity_id for p in people),
                project.entity_id if project else None,
            )
        )
    return found


def previous_window(session: Session, ctx: BriefContext, meeting: Meeting) -> Window:
    """Step 3."""
    event = meeting.event
    if event is None or event.start_at is None:
        return Window(ctx.now - DEFAULT, ctx.now, "default")
    project_id = meeting.project.entity_id if meeting.project else None
    series = _series_start(session, ctx, event)
    earlier = [] if series is not None or project_id is None else _earlier(session, ctx, event)
    return choose_window(
        event.start_at,
        ctx.now,
        series_start=series,
        earlier=earlier,
        participants=frozenset(p.entity_id for p in meeting.participants),
        project_id=project_id,
    )
