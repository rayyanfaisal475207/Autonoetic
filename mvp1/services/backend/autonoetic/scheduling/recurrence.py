"""When a scheduled job fires next: local wall-clock times in the user's IANA zone.

Times are stored and compared in UTC (OTH-03); a daily or weekly job is defined by a local
time, so its UTC instant moves when the zone's offset changes (AS-12, TC-OTH-03).

* **Daily / weekly**: the first local date (on the given ISO weekday, for weekly) whose
  ``local_time`` is strictly after ``after``. A run therefore fires at the same wall-clock
  time on both sides of a DST change.
* **A time that does not exist** (it falls in the spring-forward gap, such as 02:30 on the
  night clocks go from 02:00 to 03:00) fires at the instant the offset *before* the change
  gives it, which is the same distance past the gap's end (02:30 → 03:30). It fires once.
* **A time that happens twice** (fall-back, 01:30 when clocks go from 02:00 back to 01:00)
  fires at its first occurrence only: the next run is computed from the instant after it.
* **Interval**: every ``interval`` from the previous scheduled time, skipping the slots that
  passed while the scheduler was down (one catch-up run, never a burst).
* An unknown zone name falls back to UTC; ``users.timezone`` is validated as IANA on write.
"""

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


@dataclass(frozen=True)
class Recurrence:
    kind: str  # daily | weekly | interval
    local_time: time | None = None
    weekday: int | None = None  # ISO: 1 = Monday ... 7 = Sunday
    interval: timedelta | None = None

    @classmethod
    def daily(cls, at: time) -> "Recurrence":
        return cls("daily", local_time=at)

    @classmethod
    def weekly(cls, weekday: int, at: time) -> "Recurrence":
        if not 1 <= weekday <= 7:
            raise ValueError("weekday is ISO: 1 (Monday) to 7 (Sunday)")
        return cls("weekly", local_time=at, weekday=weekday)

    @classmethod
    def every(cls, interval: timedelta) -> "Recurrence":
        if interval < timedelta(minutes=1):
            raise ValueError("an interval job runs at most once a minute")
        return cls("interval", interval=interval)

    def __post_init__(self) -> None:
        if self.kind not in ("daily", "weekly", "interval"):
            raise ValueError(f"unknown recurrence {self.kind!r}")
        if (self.kind == "interval") != (self.interval is not None):
            raise ValueError("an interval job, and only one, has an interval")
        if (self.kind == "interval") == (self.local_time is not None):
            raise ValueError("a daily or weekly job, and only one, has a local time")
        if (self.kind == "weekly") != (self.weekday is not None):
            raise ValueError("a weekly job, and only one, has a weekday")


def zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def at_local(day: date, at: time, tz: ZoneInfo) -> datetime:
    """The UTC instant of ``day`` ``at`` in ``tz``; a gap time with the pre-change offset."""
    return datetime.combine(day, at, tzinfo=tz).astimezone(UTC)  # fold=0


def next_run(
    rule: Recurrence,
    *,
    after: datetime,
    time_zone: str,
    previous: datetime | None = None,
) -> datetime:
    """The first scheduled instant strictly after ``after`` (UTC, aware)."""
    if after.tzinfo is None:
        raise ValueError("times must be timezone-aware")
    if rule.interval is not None:
        if previous is None or previous > after:
            return (after + rule.interval).astimezone(UTC)
        steps = (after - previous) // rule.interval + 1
        return (previous + steps * rule.interval).astimezone(UTC)
    if rule.local_time is None:  # pragma: no cover - __post_init__ forbids it
        raise ValueError("a daily or weekly job needs a local time")
    tz = zone(time_zone)
    day = after.astimezone(tz).date() - timedelta(days=1)  # a gap time may land after midnight
    for _ in range(16):
        if rule.weekday is None or day.isoweekday() == rule.weekday:
            candidate = at_local(day, rule.local_time, tz)
            if candidate > after:
                return candidate
        day += timedelta(days=1)
    raise AssertionError("no run within 16 days")  # pragma: no cover - a week always has one
