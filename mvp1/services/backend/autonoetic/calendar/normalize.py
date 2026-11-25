"""Google event resource → canonical calendar event fields.

* Timed events keep the provider's instant (``dateTime`` with its offset). A ``dateTime``
  without an offset is read in the event's ``timeZone``, else the calendar's, else UTC, so an
  event next to a DST change lands on the right instant.
* All-day events keep their dates (``end`` is exclusive, as in Google) and no instant.
* Recurring masters keep their RRULE lines; exceptions keep the master ID and original start.
  Occurrences are never expanded here.
* Descriptions are reduced to plain text (Google may send HTML) for chunking.
"""

import html
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

STATUSES = frozenset({"confirmed", "tentative", "cancelled"})
_BREAKS = re.compile(r"<\s*(br|/p|/div|/li|/h[1-6])\s*/?\s*>", re.IGNORECASE)
_TAGS = re.compile(r"<[^>]+>")
_BLANK_RUNS = re.compile(r"\n{3,}")


class EventFormatError(ValueError):
    """The event's time fields cannot be read."""


@dataclass(frozen=True)
class EventTime:
    instant: datetime | None  # timed events (UTC)
    day: date | None  # all-day events
    time_zone: str | None


@dataclass(frozen=True)
class EventFields:
    provider_event_id: str
    status: str
    title: str | None
    location: str | None
    description: str
    start: EventTime | None
    end: EventTime | None
    recurrence: tuple[str, ...]
    recurring_event_id: str | None
    original_start: EventTime | None
    ical_uid: str | None
    transparency: str | None
    visibility: str | None
    updated: datetime | None

    @property
    def all_day(self) -> bool:
        return self.start is not None and self.start.day is not None

    def ends_before(self, moment: datetime) -> bool:
        """True for a one-off event that ended before ``moment`` (outside the window)."""
        if self.recurrence or self.end is None:
            return False  # a series may still have occurrences; keep it
        if self.end.instant is not None:
            return self.end.instant <= moment
        if self.end.day is not None:
            return datetime.combine(self.end.day, time.min, UTC) <= moment
        return False


def _zone(name: str | None) -> ZoneInfo | None:
    if not name:
        return None
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return None


def parse_time(value: Any, default_tz: str | None) -> EventTime | None:
    if not isinstance(value, Mapping):
        return None
    zone_name = value.get("timeZone") if isinstance(value.get("timeZone"), str) else None
    if isinstance(value.get("date"), str):
        try:
            return EventTime(None, date.fromisoformat(value["date"]), zone_name)
        except ValueError as exc:
            raise EventFormatError(f"bad date {value['date']!r}") from exc
    raw = value.get("dateTime")
    if not isinstance(raw, str):
        return None
    try:
        moment = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError as exc:
        raise EventFormatError(f"bad dateTime {raw!r}") from exc
    if moment.tzinfo is None:
        zone = _zone(zone_name) or _zone(default_tz) or UTC
        moment = moment.replace(tzinfo=zone)
    return EventTime(moment.astimezone(UTC), None, zone_name or default_tz)


def plain_text(description: Any) -> str:
    if not isinstance(description, str):
        return ""
    text = _BREAKS.sub("\n", description) if "<" in description else description
    text = html.unescape(_TAGS.sub("", text)) if "<" in text or "&" in text else text
    lines = [" ".join(line.split()) for line in text.replace("\r\n", "\n").split("\n")]
    return _BLANK_RUNS.sub("\n\n", "\n".join(lines)).strip()


def _text(raw: Mapping[str, Any], key: str, limit: int) -> str | None:
    value = raw.get(key)
    return value.strip()[:limit] or None if isinstance(value, str) else None


def normalize_event(raw: Mapping[str, Any], default_tz: str | None) -> EventFields:
    status = raw.get("status") if raw.get("status") in STATUSES else "confirmed"
    recurrence = raw.get("recurrence") or []
    updated = raw.get("updated")
    return EventFields(
        provider_event_id=str(raw["id"]),
        status=str(status),
        title=_text(raw, "summary", 500),
        location=_text(raw, "location", 500),
        description=plain_text(raw.get("description")),
        start=parse_time(raw.get("start"), default_tz),
        end=parse_time(raw.get("end"), default_tz),
        recurrence=tuple(r for r in recurrence if isinstance(r, str)),
        recurring_event_id=raw.get("recurringEventId")
        if isinstance(raw.get("recurringEventId"), str)
        else None,
        original_start=parse_time(raw.get("originalStartTime"), default_tz),
        ical_uid=_text(raw, "iCalUID", 1024),
        transparency=_text(raw, "transparency", 32),
        visibility=_text(raw, "visibility", 32),
        updated=datetime.fromisoformat(updated.replace("Z", "+00:00"))
        if isinstance(updated, str)
        else None,
    )
