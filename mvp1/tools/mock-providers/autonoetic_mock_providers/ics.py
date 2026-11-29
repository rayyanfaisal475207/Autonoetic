"""Turn a world's calendar fixtures into iCalendar files for the Google Calendar staging proof.

The staging proof (docs/connectors/google-calendar-checklist.md) needs the world's calendars in
a synthetic Google account. Google Calendar imports ``.ics`` files (Settings → Import & export),
so this writes one file per calendar and a sheet of the timeline changes to make by hand.

Dates move by whole weeks, so weekly rules keep their weekdays, to land around today: the 90-day
minimization window would otherwise drop a world set early in 2026, and the changes must happen
after the first sync. Organizers and attendees are left out. Imported events then belong to the
test account, so it can move and cancel them, and the import never involves another address.

    python -m autonoetic_mock_providers.ics datasets/worlds/dev-01 --out .local/google-calendar
"""

from __future__ import annotations

import argparse
import json
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

PRODID = "-//Autonoetic//world calendar export//EN"
UID_DOMAIN = "autonoetic.test"
LEAD_WEEKS = 2  # the earliest event lands this many weeks before today


def _escape(text: str) -> str:
    """RFC 5545 TEXT escaping."""
    return (
        text.replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\r\n", "\\n")
        .replace("\n", "\\n")
    )


def _fold(line: str) -> list[str]:
    """Fold a content line at 75 octets (RFC 5545 §3.1), never inside a UTF-8 sequence."""
    out: list[str] = []
    current, size, limit = "", 0, 75
    for char in line:
        width = len(char.encode("utf-8"))
        if size + width > limit:
            out.append(current)
            current, size, limit = " ", 1, 75
        current += char
        size += width
    out.append(current)
    return out


def _when(value: dict[str, Any], shift: timedelta) -> tuple[datetime | date, str | None]:
    if "date" in value:
        return date.fromisoformat(value["date"]) + shift, None
    return datetime.fromisoformat(value["dateTime"]) + shift, value.get("timeZone")


def _stamp(name: str, moment: datetime | date, tz: str | None) -> str:
    if isinstance(moment, datetime):
        if tz:
            return f"{name};TZID={tz}:{_local(moment, tz):%Y%m%dT%H%M%S}"
        return f"{name}:{moment.astimezone(UTC):%Y%m%dT%H%M%SZ}"
    return f"{name};VALUE=DATE:{moment:%Y%m%d}"


def _local(moment: datetime, tz: str) -> datetime:
    from zoneinfo import ZoneInfo

    return moment.astimezone(ZoneInfo(tz))


def _shift_rule(rule: str, shift: timedelta) -> str:
    """Move an RRULE's UNTIL with the events (COUNT and BYDAY need no change)."""

    def move(match: re.Match[str]) -> str:
        raw = match.group(1)
        if "T" in raw:
            fmt = "%Y%m%dT%H%M%SZ" if raw.endswith("Z") else "%Y%m%dT%H%M%S"
            moved = datetime.strptime(raw, fmt) + shift
            return "UNTIL=" + moved.strftime(fmt)
        return "UNTIL=" + (datetime.strptime(raw, "%Y%m%d") + shift).strftime("%Y%m%d")

    return re.sub(r"UNTIL=([0-9TZ]+)", move, rule)


def _vtimezones(zones: set[str], around: datetime) -> list[str]:
    """A VTIMEZONE per zone with its offset at ``around`` (enough for zones without DST, such
    as Asia/Karachi; Google resolves TZID by its IANA name anyway)."""
    from zoneinfo import ZoneInfo

    lines: list[str] = []
    for zone in sorted(zones):
        offset = around.astimezone(ZoneInfo(zone)).utcoffset() or timedelta(0)
        minutes = int(offset.total_seconds() // 60)
        sign = "+" if minutes >= 0 else "-"
        hhmm = f"{sign}{abs(minutes) // 60:02d}{abs(minutes) % 60:02d}"
        lines += [
            "BEGIN:VTIMEZONE",
            f"TZID:{zone}",
            "BEGIN:STANDARD",
            "DTSTART:19700101T000000",
            f"TZOFFSETFROM:{hhmm}",
            f"TZOFFSETTO:{hhmm}",
            "END:STANDARD",
            "END:VTIMEZONE",
        ]
    return lines


def calendar_ics(
    name: str, zone: str | None, events: list[dict[str, Any]], shift: timedelta, stamp: datetime
) -> str:
    """One VCALENDAR with the calendar's events, moved by ``shift``."""
    body: list[str] = []
    zones: set[str] = {zone} if zone else set()
    for event in events:
        if event.get("status") == "cancelled":
            continue
        start, start_tz = _when(event["start"], shift)
        end, end_tz = _when(event["end"], shift)
        zones |= {z for z in (start_tz, end_tz) if z}
        body += [
            "BEGIN:VEVENT",
            f"UID:{event['id']}@{UID_DOMAIN}",
            f"DTSTAMP:{stamp:%Y%m%dT%H%M%SZ}",
            _stamp("DTSTART", start, start_tz),
            _stamp("DTEND", end, end_tz),
            f"SUMMARY:{_escape(event.get('summary', ''))}",
        ]
        if event.get("location"):
            body.append(f"LOCATION:{_escape(event['location'])}")
        if event.get("description"):
            body.append(f"DESCRIPTION:{_escape(event['description'])}")
        body += [_shift_rule(rule, shift) for rule in event.get("recurrence", [])]
        body.append("END:VEVENT")
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        f"PRODID:{PRODID}",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"X-WR-CALNAME:{_escape(name)}",
    ]
    if zone:
        lines.append(f"X-WR-TIMEZONE:{zone}")
    lines += _vtimezones(zones, stamp) + body + ["END:VCALENDAR"]
    return "".join(part + "\r\n" for line in lines for part in _fold(line))


def _starts(events: list[dict[str, Any]]) -> list[datetime]:
    found = []
    for event in events:
        start = event.get("start", {})
        if "dateTime" in start:
            found.append(datetime.fromisoformat(start["dateTime"]))
        elif "date" in start:
            found.append(datetime.fromisoformat(start["date"] + "T00:00:00+00:00"))
    return found


def weeks_to_today(earliest: datetime, today: date, lead_weeks: int = LEAD_WEEKS) -> int:
    """Whole weeks that put the earliest event ``lead_weeks`` before ``today``."""
    days = (today - earliest.date()).days
    return max(0, days // 7 - lead_weeks)


@dataclass(frozen=True)
class Export:
    shift_weeks: int
    files: list[Path]
    changes: Path


def _label(calendar: dict[str, Any]) -> str:
    if calendar.get("primary"):
        return "primary"
    return re.sub(r"[^a-z0-9]+", "-", calendar.get("summary", calendar["id"]).lower()).strip("-")


def _format(moment: datetime | date, tz: str | None) -> str:
    if isinstance(moment, datetime):
        local = _local(moment, tz) if tz else moment
        return f"{local:%a %d %b %Y, %H:%M}"
    return f"{moment:%a %d %b %Y}"


def _change_line(
    change: dict[str, Any],
    by_id: dict[str, dict[str, Any]],
    names: dict[str, str],
    shift: timedelta,
) -> str:
    event = change["event"]
    calendar = names.get(change["calendar_id"], change["calendar_id"])
    series_id = event.get("recurringEventId")
    if series_id:
        series = by_id.get(series_id, {})
        original, tz = _when(event["originalStartTime"], shift)
        what = f"the **{_format(original, tz)}** occurrence of *{series.get('summary', series_id)}*"
        if event.get("status") == "cancelled":
            return f"In **{calendar}**, delete {what} only (choose *This event*)."
        start, tz = _when(event["start"], shift)
        end, _ = _when(event["end"], shift)
        extra = f", location **{event['location']}**" if event.get("location") else ""
        title = f", title **{event['summary']}**" if event.get("summary") else ""
        return (
            f"In **{calendar}**, edit {what} only (choose *This event*): "
            f"**{_format(start, tz)}–{end:%H:%M}**{extra}{title}."
        )
    target = by_id.get(event["id"], {})
    what = f"*{target.get('summary', event['id'])}*"
    if event.get("status") == "cancelled":
        return f"In **{calendar}**, delete {what}."
    start, tz = _when(event["start"], shift)
    end, _ = _when(event["end"], shift)
    return f"In **{calendar}**, move {what} to **{_format(start, tz)}–{end:%H:%M}**."


def export_world(world: Path, out: Path, today: date | None = None) -> Export:
    calendar_dir = world / "calendar"
    calendars = json.loads((calendar_dir / "calendar_list.json").read_text("utf-8"))["items"]
    selection_file = calendar_dir / "selection.json"
    selection: dict[str, bool] = (
        json.loads(selection_file.read_text("utf-8")) if selection_file.exists() else {}
    )
    events = {
        c["id"]: json.loads((calendar_dir / "events" / f"{c['id']}.json").read_text("utf-8"))
        for c in calendars
    }
    every = [e for evs in events.values() for e in evs]
    stamp = datetime.now(UTC).replace(microsecond=0)
    weeks = weeks_to_today(min(_starts(every)), today or stamp.date())
    shift = timedelta(weeks=weeks)

    out.mkdir(parents=True, exist_ok=True)
    files: list[Path] = []
    names: dict[str, str] = {}
    rows: list[str] = []
    for n, calendar in enumerate(calendars, 1):
        label = _label(calendar)
        display = "your main calendar" if calendar.get("primary") else calendar["summary"]
        names[calendar["id"]] = display
        path = out / f"{n}-{label}.ics"
        path.write_bytes(
            calendar_ics(
                calendar.get("summary", label),
                calendar.get("timeZone"),
                events[calendar["id"]],
                shift,
                stamp,
            ).encode("utf-8")
        )
        files.append(path)
        target = (
            "your main (primary) calendar"
            if calendar.get("primary")
            else f'a new calendar named "{calendar["summary"]}"'
        )
        chosen = "select it" if selection.get(calendar["id"], True) else "**leave it unselected**"
        rows.append(f"| `{path.name}` | {len(events[calendar['id']])} | {target} | {chosen} |")

    by_id = {e["id"]: e for e in every}
    changes_file = calendar_dir / "changes.jsonl"
    lines = changes_file.read_text("utf-8").splitlines() if changes_file.exists() else []
    changes = [json.loads(line) for line in lines if line.strip()]
    steps = [f"{i}. {_change_line(c, by_id, names, shift)}" for i, c in enumerate(changes, 1)]
    sheet = out / "CHANGES.md"
    sheet.write_text(
        "\n".join(
            [
                f"# Google Calendar staging proof — {world.name}",
                "",
                f"Generated {stamp:%Y-%m-%d %H:%M} UTC. Dates are the world's, moved forward "
                f"**{weeks} weeks** so they sit around today (weekdays are unchanged). "
                "Organizers and attendees are left out: the test account owns every event.",
                "",
                "## Import (once, before connecting)",
                "",
                "In Google Calendar, create the extra calendars first (Settings → Add calendar → "
                "Create new calendar), then Settings → Import & export → Import: pick the file "
                "and the calendar it goes into.",
                "",
                "| File | Events | Import into | In Autonoetic |",
                "|---|---|---|---|",
                *rows,
                "",
                "## After the first sync: the timeline changes (checklist step 6)",
                "",
                *steps,
                "",
                "Then press **Sync now** in Autonoetic (or wait up to 15 minutes) and check the "
                "stored events.",
                "",
            ]
        ),
        encoding="utf-8",
    )
    return Export(weeks, files, sheet)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("world", type=Path, help="a built world, e.g. datasets/worlds/dev-01")
    parser.add_argument("--out", type=Path, default=Path(".local/google-calendar"))
    parser.add_argument("--today", type=date.fromisoformat, help="YYYY-MM-DD (default: today)")
    args = parser.parse_args(argv)
    result = export_world(args.world, args.out / args.world.name, args.today)
    print(f"shifted {result.shift_weeks} weeks")
    for path in [*result.files, result.changes]:
        print(path)


if __name__ == "__main__":
    main()
