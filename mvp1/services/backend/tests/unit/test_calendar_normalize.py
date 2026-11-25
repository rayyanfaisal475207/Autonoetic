"""Calendar event normalization: instants, all-day dates, DST, descriptions, the window."""

from datetime import UTC, date, datetime

import pytest

from autonoetic.calendar.normalize import EventFormatError, normalize_event, plain_text

KARACHI = "Asia/Karachi"


def test_offset_times_become_utc_instants() -> None:
    event = normalize_event(
        {
            "id": "e1",
            "summary": "  Lecture ",
            "start": {"dateTime": "2026-01-05T09:00:00+05:00", "timeZone": KARACHI},
            "end": {"dateTime": "2026-01-05T10:30:00+05:00"},
            "updated": "2026-01-01T00:00:00Z",
        },
        default_tz=None,
    )
    assert event.start is not None and event.end is not None
    assert event.start.instant == datetime(2026, 1, 5, 4, 0, tzinfo=UTC)
    assert event.start.time_zone == KARACHI and event.title == "Lecture"
    assert not event.all_day and event.status == "confirmed"


def test_local_times_use_the_event_zone_then_the_calendar_zone() -> None:
    ny = normalize_event(
        {"id": "e", "start": {"dateTime": "2026-03-08T03:30:00", "timeZone": "America/New_York"}},
        default_tz=KARACHI,
    )
    assert ny.start is not None and ny.start.instant == datetime(2026, 3, 8, 7, 30, tzinfo=UTC)
    fallback = normalize_event({"id": "e", "start": {"dateTime": "2026-03-08T03:30:00"}}, KARACHI)
    assert fallback.start is not None
    assert fallback.start.instant == datetime(2026, 3, 7, 22, 30, tzinfo=UTC)


def test_all_day_events_keep_dates() -> None:
    event = normalize_event(
        {"id": "due", "start": {"date": "2026-01-23"}, "end": {"date": "2026-01-24"}}, KARACHI
    )
    assert event.all_day and event.start is not None and event.start.day == date(2026, 1, 23)
    assert event.start.instant is None


def test_window_drops_only_finished_one_off_events() -> None:
    boundary = datetime(2025, 10, 7, tzinfo=UTC)
    old = normalize_event({"id": "o", "end": {"dateTime": "2025-09-01T11:00:00Z"}}, None)
    old_day = normalize_event({"id": "d", "end": {"date": "2025-09-02"}}, None)
    series = normalize_event(
        {
            "id": "s",
            "end": {"dateTime": "2025-09-01T11:00:00Z"},
            "recurrence": ["RRULE:FREQ=WEEKLY"],
        },
        None,
    )
    recent = normalize_event({"id": "r", "end": {"dateTime": "2025-12-01T11:00:00Z"}}, None)
    assert old.ends_before(boundary) and old_day.ends_before(boundary)
    assert not series.ends_before(boundary) and not recent.ends_before(boundary)


def test_descriptions_become_plain_text() -> None:
    assert plain_text("Bring <b>the</b> charter<br>and the&nbsp;Gantt &amp; plan.") == (
        "Bring the charter\nand the Gantt & plan."  # the no-break space folds to a space
    )
    assert plain_text("line one\r\n\r\n\r\n\r\nline   two") == "line one\n\nline two"
    assert plain_text(None) == ""


def test_unknown_status_and_bad_times() -> None:
    assert normalize_event({"id": "x", "status": "weird"}, None).status == "confirmed"
    with pytest.raises(EventFormatError):
        normalize_event({"id": "x", "start": {"dateTime": "not a time"}}, None)
