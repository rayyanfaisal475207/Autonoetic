"""A calendar's occurrences in a window: recurring series expanded (RFC 5545 RRULE).

A synced series is one ``calendar_events`` row, its first occurrence with its ``recurrence``
lines; an occurrence that was moved, changed or cancelled is its own row (``recurring_event_id``
the series' provider ID, ``original_start_at`` / ``original_start_date`` the slot it replaces).
Whatever reasons about when the user is busy or what comes next reads occurrences from here,
never a row's own times:

* a series yields one occurrence per RRULE / RDATE instance overlapping the window, minus its
  EXDATEs and the slots its exceptions replace;
* an exception yields its own new time (a cancelled one yields nothing: it only removes its
  slot);
* a one-off event yields itself.

Times are expanded in the event's own time zone, so a weekly 09:00 stays 09:00 across a DST
change; the instants returned are aware (UTC for timed, none for all-day).
"""

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from dateutil.rrule import rrule, rruleset, rrulestr
from sqlalchemy import ColumnElement, and_, func, or_, select
from sqlalchemy.orm import Session

from autonoetic.db.models import CalendarEvent

MAX_PER_SERIES = 1000  # no window a caller asks for comes near this
MAX_ROWS = 2000
# An exception that moved its occurrence out of the window still removes the original slot,
# so exceptions are read by their original time too, this far before the window.
EXCEPTION_PAD = timedelta(days=1)
_UNTIL = re.compile(r"UNTIL=(\d{8})(?:T(\d{6}))?(Z)?", re.IGNORECASE)


@dataclass(frozen=True)
class Occurrence:
    """One occurrence. ``event_id`` is the row it comes from: the series for a generated
    occurrence, the exception for a moved or changed one."""

    event_id: UUID
    source_id: UUID
    source_item_id: UUID
    provider_event_id: str
    title: str | None
    location: str | None
    status: str
    transparency: str | None
    all_day: bool
    start_at: datetime | None  # timed
    end_at: datetime | None
    start_date: date | None  # all-day (end exclusive)
    end_date: date | None
    recurring: bool  # part of a series: generated from it, or an exception of it
    row_version: int

    @property
    def busy(self) -> bool:
        return self.transparency != "transparent"

    @property
    def sort_key(self) -> tuple[datetime, str]:
        if self.start_at is not None:
            return self.start_at, str(self.event_id)
        day = self.start_date or date.min
        return datetime.combine(day, time.min, UTC), str(self.event_id)


def _zone(name: str | None) -> ZoneInfo:
    if name:
        try:
            return ZoneInfo(name)
        except (ZoneInfoNotFoundError, ValueError):
            pass
    return ZoneInfo("UTC")


def _of(row: CalendarEvent, **times: Any) -> Occurrence:
    values = {
        "start_at": row.start_at,
        "end_at": row.end_at,
        "start_date": row.start_date,
        "end_date": row.end_date,
        **times,
    }
    return Occurrence(
        event_id=row.id,
        source_id=row.source_id,
        source_item_id=row.source_item_id,
        provider_event_id=row.provider_event_id,
        title=row.title,
        location=row.location,
        status=row.status,
        transparency=row.transparency,
        all_day=row.all_day,
        recurring=bool(row.recurrence) or row.recurring_event_id is not None,
        row_version=row.row_version,
        **values,
    )


def _timed(row: CalendarEvent) -> datetime | None:
    """A timed event's start; None for an all-day one."""
    return None if row.all_day else row.start_at


def _overlaps(row: CalendarEvent, start: datetime, end: datetime) -> bool:
    begin = _timed(row)
    if begin is not None:
        stop = row.end_at or begin
        if stop == begin:  # a moment: in the window if it falls in it
            return start <= begin < end
        return begin < end and stop > start
    if row.start_date is None:
        return False
    last = row.end_date or row.start_date + timedelta(days=1)
    return row.start_date < _day_after(end) and last > start.date()


def _day_after(moment: datetime) -> date:
    """The first day not touched by [.., moment)."""
    day = moment.date()
    return day if moment.time() == time.min else day + timedelta(days=1)


def _moment(value: str, zone: ZoneInfo, all_day: bool) -> datetime:
    """An RFC 5545 DATE or DATE-TIME value, in ``zone`` unless it ends in Z."""
    value = value.strip()
    if "T" not in value:
        day = datetime.strptime(value, "%Y%m%d")  # noqa: DTZ007 - a DATE, zoned below
        return day if all_day else day.replace(tzinfo=zone)
    utc = value.upper().endswith("Z")
    moment = datetime.strptime(value.rstrip("Zz"), "%Y%m%dT%H%M%S")  # noqa: DTZ007
    if all_day:
        return moment
    return moment.replace(tzinfo=UTC).astimezone(zone) if utc else moment.replace(tzinfo=zone)


def _dates(line: str, zone: ZoneInfo, all_day: bool) -> list[datetime]:
    """An EXDATE or RDATE line's values (``NAME;TZID=..;VALUE=..:v1,v2``)."""
    head, _, values = line.partition(":")
    params = dict(p.split("=", 1) for p in head.split(";")[1:] if "=" in p)
    if "TZID" in params:
        zone = _zone(params["TZID"])
    return [_moment(v, zone, all_day) for v in values.split(",") if v.strip()]


def _rule(line: str, dtstart: datetime, zone: ZoneInfo, all_day: bool) -> rrule:
    """An RRULE line; a floating or date-only UNTIL is read in the event's zone (dateutil wants
    UNTIL in UTC when DTSTART has a zone)."""
    body = line.split(":", 1)[1] if ":" in line else line

    def utc_until(match: re.Match[str]) -> str:
        if all_day:
            return f"UNTIL={match[1]}T{match[2] or '235959'}"
        clock = match[2] or "235959"
        if match[3]:
            return f"UNTIL={match[1]}T{clock}Z"
        local = datetime.strptime(match[1] + clock, "%Y%m%d%H%M%S").replace(tzinfo=zone)  # noqa: DTZ007
        return f"UNTIL={local.astimezone(UTC):%Y%m%dT%H%M%S}Z"

    rule: rrule = rrulestr(_UNTIL.sub(utc_until, body), dtstart=dtstart)
    return rule


def _series(row: CalendarEvent) -> tuple[rruleset, datetime, timedelta, ZoneInfo] | None:
    zone = _zone(row.time_zone)
    begin = _timed(row)
    if begin is not None:
        dtstart = begin.astimezone(zone)
        length = (row.end_at or begin) - begin
    elif row.start_date is not None:
        dtstart = datetime.combine(row.start_date, time.min)
        length = (row.end_date or row.start_date + timedelta(days=1)) - row.start_date
    else:
        return None
    rules = rruleset()
    rules.rdate(dtstart)  # the first occurrence is the row's own, rule or no rule
    for line in row.recurrence:
        name = line.split(":", 1)[0].split(";", 1)[0].upper()
        try:
            if name == "RRULE":
                rules.rrule(_rule(line, dtstart, zone, row.all_day))
            elif name == "EXRULE":
                rules.exrule(_rule(line, dtstart, zone, row.all_day))
            elif name == "RDATE":
                for moment in _dates(line, zone, row.all_day):
                    rules.rdate(moment)
            elif name == "EXDATE":
                for moment in _dates(line, zone, row.all_day):
                    rules.exdate(moment)
        except (ValueError, TypeError):
            continue  # a line we cannot read adds or removes nothing
    return rules, dtstart, length, zone


def expand(
    row: CalendarEvent,
    start: datetime,
    end: datetime,
    exceptions: Iterable[CalendarEvent] = (),
) -> list[Occurrence]:
    """The occurrences of one event overlapping [start, end): a series expanded, with the
    slots its ``exceptions`` (rows of the same series) replace left out. The exceptions'
    own occurrences are not included; :func:`occurrences` adds them."""
    if not row.recurrence:
        return [_of(row)] if _overlaps(row, start, end) else []
    series = _series(row)
    if series is None:
        return []
    rules, _, length, zone = series
    replaced_at = {e.original_start_at for e in exceptions if e.original_start_at is not None}
    replaced_on = {e.original_start_date for e in exceptions if e.original_start_date is not None}
    out: list[Occurrence] = []
    if _timed(row) is not None:
        after, before = (start - length).astimezone(zone), end.astimezone(zone)
        if length == timedelta(0):
            after -= timedelta(microseconds=1)
        for moment in rules.between(after, before, inc=False)[:MAX_PER_SERIES]:
            instant = moment.astimezone(UTC)
            if instant in replaced_at:
                continue
            out.append(_of(row, start_at=instant, end_at=instant + length))
    else:
        first, last = start.date() - length, _day_after(end)
        after = datetime.combine(first, time.min)
        before = datetime.combine(last, time.min)
        for moment in rules.between(after, before, inc=False)[:MAX_PER_SERIES]:
            day = moment.date()
            if day in replaced_on or day + length <= start.date():
                continue
            out.append(_of(row, start_date=day, end_date=day + length))
    return out


def occurrences(
    session: Session,
    start: datetime,
    end: datetime,
    *,
    where: Sequence[ColumnElement[bool]] = (),
    include_all_day: bool = True,
    include_cancelled: bool = False,
) -> list[Occurrence]:
    """Every occurrence overlapping [start, end) of the events matching ``where`` (conditions
    on :class:`CalendarEvent`), soonest first. Cancelled ones are left out unless asked for."""
    e = CalendarEvent
    first, last = start.date(), _day_after(end)
    overlaps = or_(
        and_(e.start_at < end, func.coalesce(e.end_at, e.start_at) >= start),
        and_(e.start_date < last, func.coalesce(e.end_date, e.start_date) >= first),
    )
    series = func.cardinality(e.recurrence) > 0
    replaced = or_(
        and_(e.original_start_at >= start - EXCEPTION_PAD, e.original_start_at < end),
        and_(e.original_start_date >= first - EXCEPTION_PAD, e.original_start_date < last),
    )
    rows = list(
        session.scalars(
            select(e)
            .where(
                *where,
                or_(
                    and_(series, or_(e.start_at < end, e.start_date < last)),
                    and_(~series, overlaps),
                    and_(e.recurring_event_id.is_not(None), replaced),
                ),
            )
            .order_by(e.start_at, e.start_date, e.id)
            .limit(MAX_ROWS)
        )
    )
    exceptions: dict[tuple[UUID, str], list[CalendarEvent]] = {}
    for row in rows:
        if row.recurring_event_id is not None:
            exceptions.setdefault((row.source_id, row.recurring_event_id), []).append(row)
    out: list[Occurrence] = []
    for row in rows:
        if row.recurrence:
            if row.status == "cancelled":
                continue  # the whole series is gone
            mine = exceptions.get((row.source_id, row.provider_event_id), [])
            out += expand(row, start, end, mine)
        elif _overlaps(row, start, end) and (include_cancelled or row.status != "cancelled"):
            out.append(_of(row))
    if not include_all_day:
        out = [o for o in out if not o.all_day]
    return sorted(out, key=lambda o: o.sort_key)


def next_of_each(found: Iterable[Occurrence]) -> list[Occurrence]:
    """The soonest occurrence of each event (one per series), soonest first."""
    seen: dict[UUID, Occurrence] = {}
    for occurrence in sorted(found, key=lambda o: o.sort_key):
        seen.setdefault(occurrence.event_id, occurrence)
    return sorted(seen.values(), key=lambda o: o.sort_key)
