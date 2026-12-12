"""Origin fingerprints for email evidence (MVP2 2, C12: origin independence).

Two pieces of evidence are independent only when they come from different origins. For email,
the origin of a statement is the message that first wrote it: a forwarded copy, or the same
text sent again, is the same origin and must not count as corroboration (main plan, "origin
independence"; quoted replies never become evidence at all, see ``quotes.py``).

The email's canonical text (``document.py``) is cut at each "Forwarded message" marker. Each
part's fingerprint is the hash of its own text, whitespace-normalized, without header lines
(From, To, Cc, Date, Subject, ...), the subject heading (the canonical text's first line; an
upload's title is its file name, so the title is not used) or the marker:

* the message's own new text → the fingerprint of that text;
* a forwarded block → the fingerprint of the forwarded message's text, which is the same as the
  fingerprint the original message got when it arrived itself.

So "Sara forwarded the registrar's email" and the registrar's email share one origin. An email
with no text of its own in a part keeps the item's fingerprint for that part.
"""

import hashlib
import re
from collections.abc import Sequence
from dataclasses import dataclass

PREFIX = "email-origin:sha256:"
_FORWARDED = re.compile(r"^[ \t]*-{2,}\s*Forwarded message\s*-{2,}[ \t]*$", re.IGNORECASE | re.M)
_HEADER = re.compile(r"^\s*(From|To|Cc|Bcc|Date|Sent|Subject|Reply-To):\s", re.IGNORECASE)


@dataclass(frozen=True)
class OriginRange:
    start: int  # canonical-text offsets, end exclusive
    end: int
    fingerprint: str
    forwarded: bool


def fingerprint(text: str) -> str:
    return PREFIX + hashlib.sha256(" ".join(text.split()).encode("utf-8")).hexdigest()


def _own_text(part: str, *, first: bool) -> str:
    lines = part.split("\n")
    if first and lines and not _HEADER.match(lines[0]):
        lines = lines[1:]  # the subject heading (document.py puts it first)
    kept = [line for line in lines if not _HEADER.match(line) and not _FORWARDED.match(line)]
    return "\n".join(kept)


def origin_ranges(canonical: str) -> tuple[OriginRange, ...]:
    """The parts of an email's canonical text and the origin of each."""
    starts = [m.start() for m in _FORWARDED.finditer(canonical)]
    bounds = [0, *starts, len(canonical)]
    ranges = []
    for index in range(len(bounds) - 1):
        part = canonical[bounds[index] : bounds[index + 1]]
        own = _own_text(part, first=index == 0)
        if own.strip():
            start, end = bounds[index], bounds[index + 1]
            ranges.append(OriginRange(start, end, fingerprint(own), index > 0))
    return tuple(ranges)


def origin_at(ranges: Sequence[OriginRange], position: int, default: str) -> str:
    for r in ranges:
        if r.start <= position < r.end:
            return r.fingerprint
    return default


def canonical_from_chunks(chunks: Sequence[tuple[int, str]]) -> str:
    """The canonical text rebuilt from (char_start, text) chunks; gaps (block separators) are
    newlines, so line-based rules still see line starts."""
    end = max((start + len(text) for start, text in chunks), default=0)
    buffer = ["\n"] * end
    for start, text in sorted(chunks):
        buffer[start : start + len(text)] = list(text)
    return "".join(buffer)
