"""Available time: free/busy minus quiet hours, as UTC interval lists (REQ-4.13-07).

Everything is an ordered list of disjoint ``[start, end)`` intervals of aware datetimes. Local
wall-clock rules (quiet hours, planning hours, the local day) are turned into instants per
local day in the user's zone, and every conversion leans to the safe side around a DST change:

* a quiet window starts at the earlier and ends at the later reading of an ambiguous or
  missing wall-clock time, so a session never touches a moment whose wall clock is quiet;
* a planning-hours window starts at the later and ends at the earlier reading;
* local days are split at local midnight, so no session crosses into the next local day and
  "per goal per day" always means the local day the session is on.
"""

from collections.abc import Iterable, Sequence
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from autonoetic.planning.model import Interval, QuietWindow, WorkWindow

ZERO = timedelta(0)


def normalize(intervals: Iterable[Interval]) -> list[Interval]:
    """Sorted, overlaps merged, without empty intervals. Intervals that only touch stay apart,
    so a list split at local midnight keeps its splits."""
    out: list[Interval] = []
    for start, end in sorted((s, e) for s, e in intervals if e > s):
        if out and start < out[-1][1]:
            if end > out[-1][1]:
                out[-1] = (out[-1][0], end)
        else:
            out.append((start, end))
    return out


def subtract(base: Sequence[Interval], cuts: Iterable[Interval]) -> list[Interval]:
    """``base`` without any part of ``cuts``."""
    holes = normalize(cuts)
    out: list[Interval] = []
    for start, end in normalize(base):
        cursor = start
        for cut_start, cut_end in holes:
            if cut_end <= cursor:
                continue
            if cut_start >= end:
                break
            if cut_start > cursor:
                out.append((cursor, cut_start))
            cursor = max(cursor, cut_end)
            if cursor >= end:
                break
        if cursor < end:
            out.append((cursor, end))
    return out


def intersect(a: Sequence[Interval], b: Sequence[Interval]) -> list[Interval]:
    left, right = normalize(a), normalize(b)
    out: list[Interval] = []
    i = j = 0
    while i < len(left) and j < len(right):
        start = max(left[i][0], right[j][0])
        end = min(left[i][1], right[j][1])
        if start < end:
            out.append((start, end))
        if left[i][1] < right[j][1]:
            i += 1
        else:
            j += 1
    return out


def clip(intervals: Sequence[Interval], start: datetime, end: datetime) -> list[Interval]:
    return intersect(intervals, [(start, end)])


def hours(intervals: Iterable[Interval]) -> float:
    return sum(((e - s) for s, e in intervals), ZERO) / timedelta(hours=1)


# --- local wall clock ----------------------------------------------------------------------


def _readings(day: date, at: time, zone: ZoneInfo) -> tuple[datetime, datetime]:
    """Both UTC readings of a local wall-clock time (they differ only at a DST change)."""
    a = datetime.combine(day, at, tzinfo=zone).replace(fold=0).astimezone(UTC)
    b = datetime.combine(day, at, tzinfo=zone).replace(fold=1).astimezone(UTC)
    return (a, b) if a <= b else (b, a)


def midnight(day: date, zone: ZoneInfo) -> datetime:
    """The first instant of a local day (fold 0, so consecutive days always meet)."""
    return datetime.combine(day, time(0), tzinfo=zone).replace(fold=0).astimezone(UTC)


def local_days(start: datetime, end: datetime, zone: ZoneInfo) -> list[date]:
    """Every local date that ``[start, end)`` touches, with one day of margin on each side."""
    first = start.astimezone(zone).date() - timedelta(days=1)
    last = end.astimezone(zone).date() + timedelta(days=1)
    return [first + timedelta(days=n) for n in range((last - first).days + 1)]


def day_of(moment: datetime, zone: ZoneInfo) -> date:
    return moment.astimezone(zone).date()


def quiet_intervals(
    quiet: QuietWindow | None, zone: ZoneInfo, start: datetime, end: datetime
) -> list[Interval]:
    """Quiet hours over ``[start, end)``, widened at DST changes (see the module notes)."""
    if quiet is None or quiet.start == quiet.end:
        return []
    out = []
    for day in local_days(start, end, zone):
        begin = _readings(day, quiet.start, zone)[0]
        finish_day = day if quiet.start < quiet.end else day + timedelta(days=1)
        finish = _readings(finish_day, quiet.end, zone)[1]
        out.append((begin, finish))
    return clip(normalize(out), start, end)


def _work_intervals(
    windows: Sequence[WorkWindow], zone: ZoneInfo, start: datetime, end: datetime
) -> list[Interval]:
    out = []
    for day in local_days(start, end, zone):
        for window in windows:
            if day.weekday() not in window.days or window.end <= window.start:
                continue
            out.append((_readings(day, window.start, zone)[1], _readings(day, window.end, zone)[0]))
    return clip(normalize(out), start, end)


def split_at_midnight(intervals: Sequence[Interval], zone: ZoneInfo) -> list[Interval]:
    """Each interval cut at every local midnight inside it."""
    out: list[Interval] = []
    for start, end in intervals:
        cursor = start
        day = day_of(start, zone)
        while cursor < end:
            day = day + timedelta(days=1)
            cut = midnight(day, zone)
            if cut <= cursor:
                continue
            out.append((cursor, min(cut, end)))
            cursor = min(cut, end)
    return out


def allowed(
    *,
    zone: ZoneInfo,
    start: datetime,
    end: datetime,
    quiet: QuietWindow | None,
    work_windows: Sequence[WorkWindow] = (),
) -> list[Interval]:
    """Time a session may use before busy blocks are taken out: planning hours (or the whole
    day) minus quiet hours, split at local midnight."""
    base = _work_intervals(work_windows, zone, start, end) if work_windows else [(start, end)]
    return split_at_midnight(subtract(base, quiet_intervals(quiet, zone, start, end)), zone)


def part_of_day_intervals(
    parts: Iterable[str],
    parts_of_day: dict[str, tuple[int, int]],
    zone: ZoneInfo,
    start: datetime,
    end: datetime,
) -> list[Interval]:
    """The local hours of the named parts of the day (``morning``: 5 to 12, ...), which may
    wrap past midnight, over ``[start, end)``. Narrowed at DST changes."""
    out = []
    for name in sorted(set(parts)):
        if name not in parts_of_day:
            continue
        first, last = parts_of_day[name]
        for day in local_days(start, end, zone):
            begin = _readings(day, time(first), zone)[1]
            finish_day = day if first < last else day + timedelta(days=1)
            finish = _readings(finish_day, time(last), zone)[0]
            out.append((begin, finish))
    return clip(normalize(out), start, end)
