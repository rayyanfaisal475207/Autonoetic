"""Quiet hours and busy blocks: the hard constraints the slot search steps over.

Quiet hours are a wall-clock window in the user's IANA zone (REQ-4.16-03), for example 22:00
to 07:00, which wraps past midnight. A moment is quiet when its local wall-clock time is in
the window, so the rule holds the same on both sides of a DST change:

* a quiet end that does not exist on a spring-forward day (02:30 when 02:00 jumps to 03:00)
  ends quiet hours at the jump, the first instant whose wall clock is past the end;
* a wall-clock hour that happens twice on a fall-back day is quiet both times when it is in
  the window.

Every instant here is timezone-aware; the engine works in UTC and converts only to read the
wall clock.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

_RESOLUTION = timedelta(minutes=1)


def local_instant(day: date, at: time, zone: ZoneInfo, fold: int = 0) -> datetime:
    """The UTC instant of a local date and wall-clock time. A time that does not exist (a
    spring-forward gap) is moved past the gap, as the zone database reads it with ``fold``."""
    return datetime.combine(day, at, tzinfo=zone).replace(fold=fold).astimezone(UTC)


def _hhmm(raw: Any) -> time | None:
    if not isinstance(raw, str):
        return None
    try:
        hours, minutes = raw.split(":")
        return time(int(hours), int(minutes))
    except ValueError:
        return None


@dataclass(frozen=True)
class QuietHours:
    start: time
    end: time
    zone: ZoneInfo

    @classmethod
    def from_profile(cls, raw: Mapping[str, Any] | None, timezone: str) -> "QuietHours | None":
        """The profile's ``{"start": "HH:MM", "end": "HH:MM"}``; none set (or start equal to
        end) means no quiet hours."""
        if not raw:
            return None
        start, end = _hhmm(raw.get("start")), _hhmm(raw.get("end"))
        if start is None or end is None or start == end:
            return None
        return cls(start, end, ZoneInfo(timezone))

    def contains(self, at: datetime) -> bool:
        wall = at.astimezone(self.zone).time().replace(tzinfo=None)
        if self.start < self.end:
            return self.start <= wall < self.end
        return wall >= self.start or wall < self.end

    def end_after(self, at: datetime) -> datetime:
        """The first instant after ``at`` (inside quiet hours) that is outside them."""
        day = at.astimezone(self.zone).date()
        candidates = [
            local_instant(d, self.end, self.zone, fold)
            for d in (day, day + timedelta(days=1))
            for fold in (0, 1)
        ]
        clear = [c for c in candidates if c > at and not self.contains(c)]
        if not clear:  # pragma: no cover - a quiet window always ends within a day
            return at + timedelta(days=1)
        return self._first_clear(at, min(clear))

    def start_before(self, at: datetime) -> datetime:
        """The latest start of quiet hours at or before ``at``."""
        day = at.astimezone(self.zone).date()
        starts = [
            local_instant(d, self.start, self.zone, fold)
            for d in (day, day - timedelta(days=1))
            for fold in (0, 1)
        ]
        return max(s for s in starts if s <= at)

    def _first_clear(self, quiet: datetime, clear: datetime) -> datetime:
        """Between a quiet instant and the clear one after it, the first clear minute: the
        quiet end itself, or the end of a spring-forward gap that skipped over it."""
        lo, hi = quiet, clear
        while hi - lo > _RESOLUTION:
            mid = lo + (hi - lo) / 2
            if self.contains(mid):
                lo = mid
            else:
                hi = mid
        return hi.replace(second=0, microsecond=0) + (
            _RESOLUTION if self.contains(hi.replace(second=0, microsecond=0)) else timedelta(0)
        )


@dataclass(frozen=True)
class Busy:
    """The user's busy calendar blocks, as UTC intervals [start, end)."""

    blocks: tuple[tuple[datetime, datetime], ...] = ()

    @classmethod
    def of(cls, blocks: Iterable[tuple[datetime, datetime]]) -> "Busy":
        return cls(tuple(sorted((s, e) for s, e in blocks if e > s)))

    def at(self, moment: datetime) -> bool:
        return any(s <= moment < e for s, e in self.blocks)

    def end_after(self, moment: datetime) -> datetime:
        """The end of the busy block holding ``moment`` (back-to-back blocks chain later)."""
        return max(e for s, e in self.blocks if s <= moment < e)

    def near(self, moment: datetime, margin: timedelta) -> bool:
        """Inside a busy block or within ``margin`` of one: next to a busy block."""
        return any(s - margin <= moment < e + margin for s, e in self.blocks)

    def clear_after(self, moment: datetime, margin: timedelta) -> datetime:
        """The first instant at or after ``moment`` not within ``margin`` of a busy block."""
        current = moment
        for _ in range(len(self.blocks) + 1):
            near = [e + margin for s, e in self.blocks if s - margin <= current < e + margin]
            if not near:
                return current
            current = max(near)
        return current
