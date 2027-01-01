"""Dates in table rows the model missed: a deterministic, precision-first complement.

Small models skip the rows of a table such as::

    Milestone | Date
    Design freeze | Friday 13 March 2026, 12:00

Only tables whose header names a date column ("Date", "Due", "When", "Deadline", "Time") are
read. For each row whose date cell the model's answer doesn't already cover, this adds one
claim: the row's label as the qualifier, the date cell as written as ``date_text`` (the
verifier parses it; nothing is guessed here), and the row itself as the quote. A "Where",
"Place", "Location" or "Venue" column gives an ``event_location`` claim the same way.

The subject is the row's own entity when the model listed one by that name, or else the one
project or organization the document names in its first line. With no such subject the row
is left alone. Added claims go through the same verification as the model's own.
"""

import re
from collections.abc import Sequence

from autonoetic_contracts.extraction import EntityType, Predicate

from autonoetic.extraction.draft import DraftClaim, DraftEntity, DraftExtraction
from autonoetic.extraction.verify import ChunkText

_DATE_HEADERS = {
    "date": Predicate.HAS_DEADLINE,
    "deadline": Predicate.HAS_DEADLINE,
    "due": Predicate.DUE_DATE,
    "when": Predicate.EVENT_TIME,
    "time": Predicate.EVENT_TIME,
}
_PLACE_HEADERS = {"where", "place", "location", "venue"}
_HAS_DATE = re.compile(
    r"\b(\d{1,2}\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*|"
    r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+\d{1,2})\b",
    re.I,
)
_DOCUMENT_SUBJECTS = (EntityType.PROJECT, EntityType.ORGANIZATION)
CONFIDENCE = 0.8


def _cells(line: str) -> list[str]:
    return [c.strip() for c in line.split("|")]


def _document_subject(draft: DraftExtraction, first_line: str) -> DraftEntity | None:
    named = [
        e
        for e in draft.entities
        if e.type in _DOCUMENT_SUBJECTS
        and e.name.strip()
        and e.name.strip().lower() in first_line.lower()
    ]
    if not named:
        return None
    # "Brightline" and "Brightline portal rebuild" are one subject: take the most specific name,
    # but only when every other match is part of it.
    longest = max(named, key=lambda e: len(e.name.strip()))
    key = longest.name.strip().lower()
    if all(e.name.strip().lower() in key for e in named):
        return longest
    return None


def add_table_dates(draft: DraftExtraction, chunks: Sequence[ChunkText]) -> DraftExtraction:
    covered = {(c.date_text or "").strip().lower() for c in draft.claims if c.date_text}
    covered |= {(c.value or "").strip().lower() for c in draft.claims if c.value}
    by_name = {e.name.strip().lower(): e for e in draft.entities if e.name.strip()}
    added: list[DraftClaim] = []
    for chunk in chunks:
        lines = chunk.text.split("\n")
        first = next((ln for ln in lines if ln.strip()), "")
        fallback = _document_subject(draft, first)
        header: list[str] | None = None
        for line in lines:
            if "|" not in line:
                if line.strip():
                    header = None  # a table ends at the first line that is not a row
                continue
            cells = _cells(line)
            if header is None:
                lowered = [c.lower() for c in cells]
                if any(c in _DATE_HEADERS for c in lowered):
                    header = lowered
                continue
            if len(cells) != len(header) or not cells[0]:
                continue
            label = cells[0]
            subject = by_name.get(label.lower()) or fallback
            if subject is None:
                continue
            for name, cell in zip(header[1:], cells[1:], strict=True):
                if not cell or cell.lower() in covered:
                    continue
                if name in _DATE_HEADERS and _HAS_DATE.search(cell):
                    added.append(
                        DraftClaim(
                            origin="deterministic",
                            subject=subject.ref,
                            predicate=_DATE_HEADERS[name],
                            qualifier=None if subject is not fallback else label.lower()[:100],
                            date_text=cell,
                            chunk=chunk.label,
                            quote=line.strip(),
                            confidence=CONFIDENCE,
                        )
                    )
                    covered.add(cell.lower())
                elif name in _PLACE_HEADERS:
                    added.append(
                        DraftClaim(
                            origin="deterministic",
                            subject=subject.ref,
                            predicate=Predicate.EVENT_LOCATION,
                            qualifier=None if subject is not fallback else label.lower()[:100],
                            value=cell,
                            chunk=chunk.label,
                            quote=line.strip(),
                            confidence=CONFIDENCE,
                        )
                    )
                    covered.add(cell.lower())
    if not added:
        return draft
    return draft.model_copy(update={"claims": [*draft.claims, *added][:200]})


def add_row_events(draft: DraftExtraction, chunks: Sequence[ChunkText]) -> DraftExtraction:
    """Rows of a table that says when and where things happen (a date column and a place
    column, as in an itinerary or a timetable) are events. A row whose label the model listed
    no entity for gets an ``event`` entity named by the label, quoting the row, so that
    ``add_table_dates`` can give its date and place a subject (AUTONOETIC_EXTRACTION_STEPS
    "tables")."""
    names = {e.name.strip().lower() for e in draft.entities if e.name.strip()}
    refs = {e.ref for e in draft.entities}
    added: list[DraftEntity] = []
    for chunk in chunks:
        header: list[str] | None = None
        for line in chunk.text.split("\n"):
            if "|" not in line:
                if line.strip():
                    header = None
                continue
            cells = _cells(line)
            if header is None:
                lowered = [c.lower() for c in cells]
                if any(c in _DATE_HEADERS for c in lowered) and any(
                    c in _PLACE_HEADERS for c in lowered
                ):
                    header = lowered
                continue
            if len(cells) != len(header) or not cells[0] or cells[0].lower() in names:
                continue
            ref = f"t{len(added) + 1}"
            while ref in refs:
                ref += "x"
            refs.add(ref)
            names.add(cells[0].lower())
            added.append(
                DraftEntity(
                    ref=ref,
                    name=cells[0],
                    type=EntityType.EVENT,
                    chunk=chunk.label,
                    quote=line.strip(),
                )
            )
    if not added:
        return draft
    return draft.model_copy(update={"entities": [*draft.entities, *added][:200]})
