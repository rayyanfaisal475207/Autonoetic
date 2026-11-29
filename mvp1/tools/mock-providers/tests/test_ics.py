import json
from datetime import date, datetime, timedelta
from pathlib import Path

from autonoetic_mock_providers import SMOKE_WORLD
from autonoetic_mock_providers.ics import _fold, export_world, weeks_to_today

KARACHI = "Asia/Karachi"


def _world(root: Path) -> Path:
    cal = root / "w" / "calendar"
    (cal / "events").mkdir(parents=True)
    calendars = [
        {"id": "me@example.edu", "summary": "me@example.edu", "timeZone": KARACHI, "primary": True},
        {"id": "fam@example.com", "summary": "Family (not selected)", "timeZone": KARACHI},
    ]
    (cal / "calendar_list.json").write_text(json.dumps({"items": calendars}), "utf-8")
    (cal / "selection.json").write_text(
        json.dumps({"me@example.edu": True, "fam@example.com": False}), "utf-8"
    )
    mine = [
        {
            "id": "lecture",
            "summary": "CS-401 lecture, weekly; room 2",
            "location": "Room 2.14",
            "start": {"dateTime": "2026-01-12T09:00:00+05:00", "timeZone": KARACHI},
            "end": {"dateTime": "2026-01-12T10:30:00+05:00", "timeZone": KARACHI},
            "recurrence": ["RRULE:FREQ=WEEKLY;COUNT=16;BYDAY=MO"],
            "organizer": {"email": "me@example.edu", "self": True},
        },
        {
            "id": "meeting",
            "summary": "Supervisor meeting",
            "description": "Bring the charter.\nAnd the plan.",
            "start": {"dateTime": "2026-02-05T14:00:00+05:00", "timeZone": KARACHI},
            "end": {"dateTime": "2026-02-05T14:45:00+05:00", "timeZone": KARACHI},
            "attendees": [{"email": "someone@example.edu"}],
        },
    ]
    (cal / "events" / "me@example.edu.json").write_text(json.dumps(mine), "utf-8")
    family = [
        {
            "id": "dinner",
            "summary": "Family dinner",
            "start": {"date": "2026-03-20"},
            "end": {"date": "2026-03-21"},
        }
    ]
    (cal / "events" / "fam@example.com.json").write_text(json.dumps(family), "utf-8")
    changes = [
        {
            "calendar_id": "me@example.edu",
            "event": {
                "id": "meeting",
                "start": {"dateTime": "2026-02-05T15:30:00+05:00", "timeZone": KARACHI},
                "end": {"dateTime": "2026-02-05T16:15:00+05:00", "timeZone": KARACHI},
            },
        },
        {
            "calendar_id": "me@example.edu",
            "event": {
                "id": "lecture_20260302T040000Z",
                "recurringEventId": "lecture",
                "originalStartTime": {"dateTime": "2026-03-02T09:00:00+05:00", "timeZone": KARACHI},
                "status": "cancelled",
            },
        },
    ]
    (cal / "changes.jsonl").write_text("\n".join(json.dumps(c) for c in changes), "utf-8")
    return root / "w"


def _unfold(text: str) -> list[str]:
    return text.replace("\r\n ", "").split("\r\n")


def test_shift_is_whole_weeks_and_lands_before_today() -> None:
    earliest = datetime.fromisoformat("2026-01-12T09:00:00+05:00")
    weeks = weeks_to_today(earliest, date(2026, 11, 29))
    moved = earliest + timedelta(weeks=weeks)
    assert moved.weekday() == earliest.weekday()
    assert timedelta(weeks=2) <= datetime(2026, 11, 29, tzinfo=moved.tzinfo) - moved
    assert datetime(2026, 11, 29, tzinfo=moved.tzinfo) - moved < timedelta(weeks=3)
    assert weeks_to_today(earliest, date(2026, 1, 1)) == 0


def test_export_writes_valid_calendars_and_the_change_sheet(tmp_path: Path) -> None:
    result = export_world(_world(tmp_path), tmp_path / "out", date(2026, 11, 29))
    assert result.shift_weeks == 43
    primary, family = (p.read_bytes().decode("utf-8") for p in result.files)

    assert "\n" not in primary.replace("\r\n", "")  # CRLF line endings only
    assert all(len(line.encode()) <= 75 for line in primary.split("\r\n"))
    lines = _unfold(primary)
    assert lines[0] == "BEGIN:VCALENDAR" and lines[-2] == "END:VCALENDAR"
    assert lines.count("BEGIN:VEVENT") == 2 and "TZID:Asia/Karachi" in lines
    # 12 Jan 2026 + 43 weeks = Monday 9 Nov 2026, same local time; the rule is kept.
    assert "DTSTART;TZID=Asia/Karachi:20261109T090000" in lines
    assert "RRULE:FREQ=WEEKLY;COUNT=16;BYDAY=MO" in lines
    assert "SUMMARY:CS-401 lecture\\, weekly\\; room 2" in lines
    assert "DESCRIPTION:Bring the charter.\\nAnd the plan." in lines
    assert not any(line.startswith(("ATTENDEE", "ORGANIZER")) for line in lines)
    assert "DTSTART;VALUE=DATE:20270115" in _unfold(family)

    sheet = result.changes.read_text("utf-8")
    assert "**leave it unselected**" in sheet
    assert "move *Supervisor meeting* to **Thu 03 Dec 2026, 15:30–16:15**" in sheet
    assert "delete the **Mon 28 Dec 2026, 09:00** occurrence of *CS-401 lecture" in sheet


def test_fold_never_splits_a_multibyte_character() -> None:
    parts = _fold("SUMMARY:" + "é" * 80)
    assert all(len(p.encode()) <= 75 for p in parts)
    assert "".join(p.removeprefix(" ") if i else p for i, p in enumerate(parts)).endswith("é")


def test_smoke_world_without_selection_or_changes(tmp_path: Path) -> None:
    result = export_world(SMOKE_WORLD, tmp_path, date(2026, 11, 29))
    assert len(result.files) == 3
    assert "## After the first sync" in result.changes.read_text("utf-8")
