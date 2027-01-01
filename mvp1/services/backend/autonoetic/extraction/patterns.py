"""URLs, course codes and durations the model missed: deterministic, precision-first
complements (REQ-4.7-01), merged like the stated email addresses (``emails.py``).

Each value is found by its shape, never by a list of known values:

* a **URL**: ``http(s)://…`` or ``www.…``, without trailing punctuation;
* a **course code**: a group of 2 to 5 capital letters and a number of 3 or 4 digits, with an
  optional letter ("CS-401", "MATH 1010", "EE305L"). A 4-digit number from 1900 to 2099 after
  a space is a year ("Spring 2026"), not a code. A code already in a project's name adds
  nothing: the project is known by it;
* a **duration**: a number (in digits or words) and a unit of time, when the text says how
  long something lasts: "lasts 90 minutes", "takes three weeks", "2 hours long",
  "Duration: 45 minutes", or as a modifier, "a 2-hour exam". A span of time that places a
  date ("in one week", "two days before", "a week later") is not a duration.

A value becomes a claim only about one of the model's own entities named in the same
sentence (up to a line break), and only when exactly one such entity fits; a course code only
for a project. Nothing is added where the model already states the
value, and every added claim is marked deterministic and goes through the same verification
as the model's own.
"""

import re
from collections.abc import Sequence

from autonoetic_contracts.extraction import EntityType, Predicate

from autonoetic.extraction.draft import DraftClaim, DraftEntity, DraftExtraction
from autonoetic.extraction.verify import ChunkText

CONFIDENCE = 0.85
MAX_CLAIMS = 200
MAX_QUOTE = 1000
_TIMED = (EntityType.EVENT, EntityType.PROJECT, EntityType.TASK)
_PREDICATES = (Predicate.URL_OF, Predicate.COURSE_CODE, Predicate.DURATION_OF)

# Not inside an email address ("team@www.example.com") or another URL.
URL = re.compile(r"(?<![\w@./-])(?:https?://|www\.)[^\s<>()\[\]{}\"']+", re.I)
_URL_TRAIL = ".,;:!?'\""
CODE = re.compile(r"(?<![A-Za-z0-9-])([A-Z]{2,5})([- ]?)(\d{3,4}[A-Z]?)(?![A-Za-z0-9-])")
_YEAR = re.compile(r"^(?:19|20)\d\d$")

_NUMBER = (
    r"(?:\d+(?:\.\d+)?|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|"
    r"fifteen|twenty|thirty|forty|forty-five|fifty|sixty|ninety|a|an|half an?|a half)"
)
_UNIT = r"(?:minutes?|mins?|hours?|hrs?|days?|weeks?|months?)"
# "lasts 90 minutes", "takes three weeks", "Duration: 45 min", "runs for two hours".
_LEAD_IN = re.compile(
    rf"\b(?:lasts?|lasting|takes?|taking|runs? for|running for|duration(?: of)?:?|length:?)\s+"
    rf"(?:about |around |roughly |approximately |up to |at most |at least )?"
    rf"({_NUMBER}(?: and a half)?[ -](?:working |business )?{_UNIT})\b",
    re.I,
)
# "2 hours long", "three weeks long".
_LONG = re.compile(rf"\b({_NUMBER}(?: and a half)?[ -]{_UNIT})\s+long\b", re.I)
# "a 2-hour exam", "a 90-minute session", "a three-week sprint".
_MODIFIER = re.compile(
    r"\b(?:a|an|the|one)\s+((?:\d+(?:\.\d+)?|one|two|three|four|five|six|seven|eight|nine|ten|"
    r"twelve|fifteen|twenty|thirty|forty-five|sixty|ninety)-(?:minute|min|hour|day|week|month))"
    r"\s+[a-z]",
    re.I,
)
# A sentence ends at ".", "!" or "?" before a space or the end, or at a line break: a dot
# inside a URL, an address or a decimal does not end it.
_SENTENCE_END = re.compile(r"[.!?](?=\s|$)|\n")


def _entity_named(entity: DraftEntity, text: str) -> bool:
    name = entity.name.strip()
    return bool(name) and re.search(rf"(?<!\w){re.escape(name)}(?!\w)", text, re.I) is not None


def _sentence_at(text: str, start: int, end: int) -> tuple[int, int]:
    """The sentence holding ``text[start:end]`` (its end mark included)."""
    begin = 0
    for match in _SENTENCE_END.finditer(text, 0, start):
        begin = match.end()
    after = _SENTENCE_END.search(text, end)
    if after is None:
        return begin, len(text)
    return begin, after.end() if after.group(0) != "\n" else after.start()


def _only(entities: Sequence[DraftEntity], text: str) -> DraftEntity | None:
    named = [e for e in entities if _entity_named(e, text)]
    refs = {e.ref for e in named}
    return named[0] if len(refs) == 1 else None


def _quote(text: str, a: int, b: int) -> str:
    return text[a:b].strip()


def urls(text: str) -> list[tuple[int, int, str]]:
    """Every URL in ``text``: (start, end, the URL without trailing punctuation)."""
    found = []
    for match in URL.finditer(text):
        value = match.group(0).rstrip(_URL_TRAIL)
        if value.endswith(")") and "(" not in value:
            value = value[:-1]
        if "@" in value.split("//")[-1].split("/")[0]:
            continue  # credentials in the address, or an email address
        found.append((match.start(), match.start() + len(value), value))
    return found


def course_codes(text: str) -> list[tuple[int, int, str]]:
    """Every course-code shaped value: (start, end, the code as written)."""
    found = []
    for match in CODE.finditer(text):
        letters, gap, number = match.groups()
        if gap == " " and _YEAR.match(number):
            continue
        found.append((match.start(), match.end(), match.group(0)))
    return found


def durations(text: str) -> list[tuple[int, int, str]]:
    """Every stated length of time: (start, end, the duration as written)."""
    found: dict[int, tuple[int, int, str]] = {}
    for pattern in (_LEAD_IN, _LONG, _MODIFIER):
        for match in pattern.finditer(text):
            start, end = match.span(1)
            found.setdefault(start, (start, end, match.group(1)))
    return [found[k] for k in sorted(found)]


def _same_code(code: str, name: str) -> bool:
    key = re.sub(r"[- ]", "", code).casefold()
    return any(key == re.sub(r"[- ]", "", found).casefold() for _, _, found in course_codes(name))


def _have(draft: DraftExtraction, predicate: Predicate) -> set[str]:
    return {
        (c.value or "").strip().casefold()
        for c in draft.claims
        if c.predicate is predicate and c.value
    }


def add_stated_patterns(draft: DraftExtraction, chunks: Sequence[ChunkText]) -> DraftExtraction:
    """The URL, course-code and duration claims the model missed (see the module docstring)."""
    entities = [e for e in draft.entities if e.name.strip()]
    projects = [e for e in entities if e.type is EntityType.PROJECT]
    timed = [e for e in entities if e.type in _TIMED]
    have = {p: _have(draft, p) for p in _PREDICATES}
    added: list[DraftClaim] = []

    def add(subject: DraftEntity, predicate: Predicate, value: str, chunk: str, quote: str) -> None:
        key = value.strip().casefold()
        if key in have[predicate] or not quote or len(quote) > MAX_QUOTE:
            return
        have[predicate].add(key)
        added.append(
            DraftClaim(
                origin="deterministic",
                subject=subject.ref,
                predicate=predicate,
                value=value,
                chunk=chunk,
                quote=quote,
                confidence=CONFIDENCE,
            )
        )

    for chunk in chunks:
        text = chunk.text
        for start, end, value in urls(text):
            a, b = _sentence_at(text, start, end)
            around = text[a:start] + " " + text[end:b]
            owner = _only(entities, around)
            if owner is not None:
                add(owner, Predicate.URL_OF, value, chunk.label, _quote(text, a, b))
        for start, end, value in course_codes(text):
            a, b = _sentence_at(text, start, end)
            line = text[a:b]
            # A code in a project's own name is already how that project is known (the entity
            # resolver reads it from the name), so it adds nothing. Otherwise: the one
            # project named on the code's line.
            if any(_same_code(value, p.name) for p in projects):
                continue
            owner = _only(projects, line)
            if owner is not None:
                add(owner, Predicate.COURSE_CODE, value, chunk.label, _quote(text, a, b))
        for start, end, value in durations(text):
            a, b = _sentence_at(text, start, end)
            sentence = text[a:start] + " " + text[end:b]
            owner = _only(timed, sentence)
            if owner is not None:
                add(owner, Predicate.DURATION_OF, value, chunk.label, _quote(text, a, b))
    if not added:
        return draft
    return draft.model_copy(update={"claims": [*draft.claims, *added][:MAX_CLAIMS]})
