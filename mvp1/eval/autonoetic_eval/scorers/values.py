"""Whether a system's text states a gold value, read as a value rather than as exact text.

The scorers compare a system's answer, brief item or conflict selection with a gold display
such as ``Friday 27 March 2026, 17:00``. Exact text misses the same value written another way
(``27 March 2026 at 17:00``, ``March 27 at 5 pm``, ``green, critical defects are fixed``), so
a right answer was scored wrong. This module matches:

* a **date or time**: the text names the same day and month (and year, where both give one),
  with the same time, where the gold has one, within the same sentence;
* any **other value**: every content word of the gold appears in the text, close together
  (within a window three times the gold's length);
* the exact text, always, as before.

It is the same for every world and every document: it reads no world's text and knows no
value. A value it can't read as a date falls back to the word match, never to a looser one.
"""

import re
from typing import NamedTuple

MONTHS = {
    name: number
    for number, names in enumerate(
        (
            ("january", "jan"),
            ("february", "feb"),
            ("march", "mar"),
            ("april", "apr"),
            ("may",),
            ("june", "jun"),
            ("july", "jul"),
            ("august", "aug"),
            ("september", "sep", "sept"),
            ("october", "oct"),
            ("november", "nov"),
            ("december", "dec"),
        ),
        start=1,
    )
    for name in names
}
_MONTH = "|".join(sorted(MONTHS, key=len, reverse=True))
_DAY_MONTH = re.compile(
    rf"\b(?P<day>\d{{1,2}})(?:st|nd|rd|th)?(?:\s+of)?\s+(?P<month>{_MONTH})\.?(?:,?\s+(?P<year>\d{{4}}))?\b"
)
_MONTH_DAY = re.compile(
    rf"\b(?P<month>{_MONTH})\.?\s+(?P<day>\d{{1,2}})(?:st|nd|rd|th)?\b(?:,?\s+(?P<year>\d{{4}}))?"
)
_ISO = re.compile(
    r"\b(?P<year>\d{4})-(?P<month>\d{2})-(?P<day>\d{2})(?:[T ](?P<h>\d{2}):(?P<m>\d{2}))?"
)
_TIME = re.compile(
    r"\b(?P<h>\d{1,2})(?:[:.](?P<m>\d{2}))?\s*(?P<ampm>a\.?m\.?|p\.?m\.?)(?![a-z])|\b(?P<h24>\d{1,2})[:.](?P<m24>\d{2})\b",
    re.IGNORECASE,
)
_SENTENCE = re.compile(r"(?<=[.!?;])\s+|\n+")
_WORD = re.compile(r"[a-z0-9]+(?:\.[0-9]+)?")
STOPWORDS = frozenset({"a", "an", "the", "of", "for", "to", "on", "in", "at", "and", "is", "by"})


class When(NamedTuple):
    day: int | None
    month: int | None
    year: int | None
    minutes: int | None


def _dates(text: str) -> list[tuple[int, int, int | None, int]]:
    """``(day, month, year, position)`` of every date the text names."""
    out = []
    lowered = text.casefold()
    for pattern in (_DAY_MONTH, _MONTH_DAY):
        for found in pattern.finditer(lowered):
            day = int(found["day"])
            if 1 <= day <= 31:
                year = int(found["year"]) if found["year"] else None
                out.append((day, MONTHS[found["month"]], year, found.start()))
    for found in _ISO.finditer(lowered):
        out.append((int(found["day"]), int(found["month"]), int(found["year"]), found.start()))
    return out


def _times(text: str) -> list[int]:
    """Every clock time the text names, in minutes after midnight."""
    out = []
    for found in _TIME.finditer(text):
        if found["h24"] is not None:
            hour, minute = int(found["h24"]), int(found["m24"])
        else:
            hour, minute = int(found["h"]) % 12, int(found["m"] or 0)
            if found["ampm"].casefold().startswith("p"):
                hour += 12
        if hour < 24 and minute < 60:
            out.append(hour * 60 + minute)
    for found in _ISO.finditer(text):
        if found["h"] is not None:
            out.append(int(found["h"]) * 60 + int(found["m"]))
    return out


def when(value: str) -> When | None:
    """The date and time a gold display names, or None if it names neither or names more
    than one date (a range or a list is matched as words)."""
    dates = {(d, m, y) for d, m, y, _ in _dates(value)}
    times = set(_times(value))
    if len(dates) > 1 or len(times) > 1 or not (dates or times):
        return None
    rest = _DAY_MONTH.sub(" ", value.casefold())
    rest = _MONTH_DAY.sub(" ", rest)
    rest = _ISO.sub(" ", rest)
    rest = _TIME.sub(" ", rest)
    leftover = [w for w in _WORD.findall(rest) if w not in STOPWORDS and w not in _WEEKDAYS]
    if leftover:
        return None  # more than a date: "due 3 April, then signed", matched as words
    day, month, year = next(iter(dates)) if dates else (None, None, None)
    return When(day, month, year, next(iter(times)) if times else None)


_WEEKDAYS = frozenset(
    {"monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"}
    | {"mon", "tue", "tues", "wed", "thu", "thur", "thurs", "fri", "sat", "sun"}
)


def _states_when(text: str, gold: When) -> bool:
    for sentence in _SENTENCE.split(text):
        times = _times(sentence)
        if gold.day is None:
            if gold.minutes in times:
                return True
            continue
        for day, month, year, _ in _dates(sentence):
            if (day, month) != (gold.day, gold.month):
                continue
            if year is not None and gold.year is not None and year != gold.year:
                continue
            if gold.minutes is None or gold.minutes in times:
                return True
    return False


def _words(text: str) -> list[str]:
    return _WORD.findall(text.casefold().replace(",", ""))


def _states_words(text: str, value: str) -> bool:
    wanted = [w for w in _words(value) if w not in STOPWORDS] or _words(value)
    if not wanted:
        return False
    words = _words(text)
    need = set(wanted)
    window = max(3 * len(wanted), len(wanted) + 6)
    for start, word in enumerate(words):
        if word not in need:
            continue
        if need <= set(words[start : start + window]):
            return True
    return False


def where(text: str, value: str) -> list[int]:
    """Where in ``text`` it states ``value``: the character offsets of every match (a date's
    mention, or the first word of a word match)."""
    out: list[int] = []
    lowered = text.casefold()
    exact = _norm(value)
    gold = when(value)
    offset = 0
    for sentence in re.split(r"((?<=[.!?;])\s+|\n+)", text):
        if gold is not None and gold.day is not None:
            times = _times(sentence)
            for day, month, year, at in _dates(sentence):
                if (
                    (day, month) == (gold.day, gold.month)
                    and (year is None or gold.year is None or year == gold.year)
                    and (gold.minutes is None or gold.minutes in times)
                ):
                    out.append(offset + at)
        elif gold is not None and gold.minutes in _times(sentence):
            out.append(offset)
        offset += len(sentence)
    if gold is None:
        words = list(_WORD.finditer(lowered.replace(",", " ")))
        wanted = {w for w in _words(value) if w not in STOPWORDS} or set(_words(value))
        window = max(3 * len(wanted), len(wanted) + 6)
        for index, word in enumerate(words):
            if word.group() in wanted and wanted <= {
                w.group() for w in words[index : index + window]
            }:
                out.append(word.start())
    if not out and exact and exact in _norm(text):
        out.append(0)
    return sorted(set(out))


PAST = re.compile(
    r"\b(originally|previously|initially|earlier|before|first|formerly|was|were|used to"
    r"|had been|moved from|changed from)\b",
    re.IGNORECASE,
)


def states_in_order(text: str | None, values: list[str]) -> bool:
    """Whether ``text`` states every value of a history, oldest first: in that order, or with
    the current (last) value first and the earlier ones after it in order, marked as past
    ("originally", "previously"). The reverse order without such a mark claims the opposite
    change and is wrong."""
    if not text or not values:
        return False
    found = [where(text, v) for v in values]
    if not all(found):
        return False

    def ordered(groups: list[list[int]], start: int) -> bool:
        position = start
        for group in groups:
            later = [p for p in group if p >= position]
            if not later:
                return False
            position = later[0] + 1
        return True

    if ordered(found, 0):
        return True
    if len(values) < 2:
        return False
    current = found[-1][0]
    return ordered(found[:-1], current + 1) and bool(PAST.search(text[current:]))


def states(text: str | None, value: str | None) -> bool:
    """Whether ``text`` states the gold ``value`` (see the module docstring)."""
    if not text or not value:
        return False
    if _norm(value) in _norm(text):
        return True
    gold = when(value)
    if gold is not None:
        return _states_when(text, gold)
    return _states_words(text, value)


def same(given: str | None, value: str | None) -> bool:
    """Whether a short system value (a brief item, a selection) is the gold value: as
    :func:`states`, and the given value says nothing the gold doesn't (so a list of every
    candidate is not a selection)."""
    if not given or not value:
        return False
    if _norm(given) == _norm(value):
        return True
    gold = when(value)
    if gold is not None:
        mine = when(given)
        if mine is None:
            return False
        return (
            (mine.day, mine.month) == (gold.day, gold.month)
            and (mine.year is None or gold.year is None or mine.year == gold.year)
            and (gold.minutes is None or mine.minutes == gold.minutes)
            and (mine.minutes is None or gold.minutes is None or mine.minutes == gold.minutes)
        )
    a = {w for w in _words(given) if w not in STOPWORDS}
    b = {w for w in _words(value) if w not in STOPWORDS}
    return bool(b) and a == b


def _norm(value: str) -> str:
    return " ".join(str(value).casefold().replace(",", " ").split())
