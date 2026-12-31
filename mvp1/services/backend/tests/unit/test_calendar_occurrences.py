"""Recurring calendar events expanded into occurrences (``calendar/occurrences.py``)."""

from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from autonoetic.calendar.occurrences import expand, next_of_each
from autonoetic.db.models import CalendarEvent

PKT = ZoneInfo("Asia/Karachi")
NYC = ZoneInfo("America/New_York")
SOURCE = uuid4()


def event(
    start: datetime | None,
    end: datetime | None,
    *,
    recurrence: tuple[str, ...] = (),
    zone: str = "Asia/Karachi",
    provider_id: str = "series",
    **extra: Any,
) -> CalendarEvent:
    return CalendarEvent(
        id=extra.pop("id", uuid4()),
        user_id=uuid4(),
        source_id=SOURCE,
        source_item_id=uuid4(),
        provider_event_id=provider_id,
        status=extra.pop("status", "confirmed"),
        title=extra.pop("title", "CS-401 lecture"),
        location=None,
        all_day=extra.pop("all_day", False),
        start_at=start,
        end_at=end,
        start_date=extra.pop("start_date", None),
        end_date=extra.pop("end_date", None),
        time_zone=zone,
        recurrence=list(recurrence),
        recurring_event_id=extra.pop("recurring_event_id", None),
        original_start_at=extra.pop("original_start_at", None),
        original_start_date=extra.pop("original_start_date", None),
        transparency=None,
        row_version=1,
    )


def at(day: int, hour: int, minute: int = 0, month: int = 4, zone: ZoneInfo = PKT) -> datetime:
    return datetime(2026, month, day, hour, minute, tzinfo=zone)


# The DEV-01 lecture: Mondays 09:00–10:30 PKT, 16 weeks from 12 January.
LECTURE = (at(12, 9, month=1), at(12, 10, 30, month=1))
WEEKLY = ("RRULE:FREQ=WEEKLY;COUNT=16;BYDAY=MO",)


def starts(found: list[Any]) -> list[datetime]:
    return [o.start_at.astimezone(PKT) for o in found]


def test_a_one_off_event_is_itself_when_it_overlaps() -> None:
    row = event(at(9, 15), at(9, 16))
    assert [o.event_id for o in expand(row, at(9, 0), at(10, 0))] == [row.id]
    assert expand(row, at(9, 16), at(10, 0)) == []  # ends as the window starts
    assert expand(row, at(8, 0), at(9, 15)) == []  # starts as the window ends


def test_a_weekly_series_yields_every_occurrence_in_the_window() -> None:
    row = event(*LECTURE, recurrence=WEEKLY)
    week = expand(row, at(6, 0), at(13, 0))
    assert starts(week) == [at(6, 9)]
    found = expand(row, at(1, 0), at(30, 0))
    assert starts(found) == [at(6, 9), at(13, 9), at(20, 9), at(27, 9)]
    assert all(o.end_at - o.start_at == timedelta(minutes=90) for o in found)
    assert all(o.event_id == row.id and o.recurring for o in found)
    # A window that starts during an occurrence includes it.
    assert starts(expand(row, at(6, 10), at(6, 12))) == [at(6, 9)]
    # COUNT=16 ends on 27 April.
    assert starts(expand(row, at(27, 12), at(30, 0, month=6))) == []


def test_until_ends_the_series_also_without_a_zone() -> None:
    utc = event(*LECTURE, recurrence=("RRULE:FREQ=WEEKLY;UNTIL=20260413T040000Z;BYDAY=MO",))
    assert starts(expand(utc, at(1, 0), at(30, 0))) == [at(6, 9), at(13, 9)]
    floating = event(*LECTURE, recurrence=("RRULE:FREQ=WEEKLY;UNTIL=20260413;BYDAY=MO",))
    assert starts(expand(floating, at(1, 0), at(30, 0))) == [at(6, 9), at(13, 9)]


def test_an_exception_replaces_its_occurrence_with_its_own_time() -> None:
    row = event(*LECTURE, recurrence=WEEKLY)
    moved = event(
        at(14, 11), at(14, 12, 30), provider_id="series_20260413T040000Z",
        recurring_event_id="series", original_start_at=at(13, 9).astimezone(UTC),
    )  # fmt: skip
    found = expand(row, at(1, 0), at(30, 0), [moved])
    assert starts(found) == [at(6, 9), at(20, 9), at(27, 9)]
    # The exception's own occurrence is the moved one (occurrences() adds it).
    assert starts(expand(moved, at(1, 0), at(30, 0))) == [at(14, 11)]


def test_a_cancelled_instance_removes_its_occurrence() -> None:
    row = event(*LECTURE, recurrence=WEEKLY)
    cancelled = event(
        None, None, provider_id="series_20260420T040000Z", status="cancelled",
        recurring_event_id="series", original_start_at=at(20, 9).astimezone(UTC),
    )  # fmt: skip
    assert starts(expand(row, at(1, 0), at(30, 0), [cancelled])) == [
        at(6, 9), at(13, 9), at(27, 9)
    ]  # fmt: skip


def test_exdate_removes_occurrences_in_its_zone_or_utc() -> None:
    row = event(
        *LECTURE,
        recurrence=(*WEEKLY, "EXDATE;TZID=Asia/Karachi:20260406T090000", "EXDATE:20260420T040000Z"),
    )
    assert starts(expand(row, at(1, 0), at(30, 0))) == [at(13, 9), at(27, 9)]


def test_a_weekly_time_stays_local_across_a_dst_change() -> None:
    # New York moves to daylight time on Sunday 8 March 2026.
    row = event(
        at(2, 9, month=3, zone=NYC), at(2, 10, month=3, zone=NYC),
        recurrence=("RRULE:FREQ=WEEKLY;COUNT=4;BYDAY=MO",), zone="America/New_York",
    )  # fmt: skip
    found = expand(row, at(1, 0, month=3), at(31, 0, month=3))
    assert [o.start_at.astimezone(NYC).hour for o in found] == [9, 9, 9, 9]
    assert [o.start_at.astimezone(UTC).hour for o in found] == [14, 13, 13, 13]
    assert all(o.end_at - o.start_at == timedelta(hours=1) for o in found)


def test_an_all_day_series_yields_dates() -> None:
    row = event(
        None, None, all_day=True, start_date=date(2026, 4, 3), end_date=date(2026, 4, 4),
        recurrence=("RRULE:FREQ=WEEKLY;COUNT=3;BYDAY=FR",),
    )  # fmt: skip
    found = expand(row, at(1, 0), at(30, 0))
    assert [(o.start_date, o.end_date) for o in found] == [
        (date(2026, 4, d), date(2026, 4, d + 1)) for d in (3, 10, 17)
    ]
    skipped = event(
        None, None, all_day=True, provider_id="series_20260410", status="cancelled",
        recurring_event_id="series", original_start_date=date(2026, 4, 10),
    )  # fmt: skip
    assert [o.start_date for o in expand(row, at(1, 0), at(30, 0), [skipped])] == [
        date(2026, 4, 3), date(2026, 4, 17)
    ]  # fmt: skip
    # The day before an occurrence does not touch it.
    assert expand(row, at(9, 0), at(10, 0)) == []


def test_a_line_it_cannot_read_changes_nothing() -> None:
    row = event(*LECTURE, recurrence=(*WEEKLY, "EXDATE:not-a-date", "X-UNKNOWN:1"))
    assert len(expand(row, at(1, 0), at(30, 0))) == 4


def test_next_of_each_keeps_the_soonest_occurrence_of_a_series() -> None:
    row = event(*LECTURE, recurrence=WEEKLY)
    other = event(at(7, 15), at(7, 16), id=UUID(int=1))
    found = expand(row, at(1, 0), at(30, 0)) + expand(other, at(1, 0), at(30, 0))
    assert [(o.event_id, o.start_at.astimezone(PKT)) for o in next_of_each(found)] == [
        (row.id, at(6, 9)), (other.id, at(7, 15))
    ]  # fmt: skip
