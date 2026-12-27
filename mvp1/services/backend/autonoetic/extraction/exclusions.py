"""Claims the DS2 rules exclude: dropped after extraction where the rule is mechanical.

The DS2 annotation rules (docs/evidence/ds2-coverage.md, item 5 and the audit's
clarifications) say these are not facts. Each check is a fixed pattern over the claim's own
value and quote; a claim it doesn't clearly match is kept.

* **Policy wording** as the value ("... rules apply to all assessed work", "... need sign-off
  from ..."), and an authority role given only inside policy wording ("not accepted without
  approval from X").
* **A change between versions** as the value ("moved one week", "extended by two weeks"):
  the new value is the fact, not the description of the change.
* **Names that only refer**: a person claim whose nearest cue is authorship, an issuer, a
  greeting, an address or attendance list, or an instruction with no role word.
* **Fragments with no value**: a value that is a single lowercase word with no digit
  ("faster", "moves"), or that starts with a modal verb ("could slip") or a preposition
  ("before the final review").
* **Checklist items that don't say they are done**, in a document that calls itself a
  checklist (the item's own line is read, so a quote without its bullet still counts).
* **A deadline or due date given as text that states no day or time** ("certification
  delay" as a ``has_deadline``): a fragment, not a date.
* **A date as the value of a word predicate** ("Monday 6 April 2026, 09:00" as a
  ``project_status``): the value's type is wrong, whatever the document.
* **A detail of a to-do as a claim of its own** ("Seminar Room B" as an ``event_location`` from
  "Book Seminar Room B for the midterm demo"): the commitment holds it. Dates are kept, as an
  email's commitment due dates are also due-date claims (M11).

Email addresses and dates are never dropped here.

``drop_task_and_person_values`` (step "values", M3-21, off by default) adds two more:

* **A task as the value of a word predicate** ("Revise linear models before quiz 2" as a
  ``topic_of``): the value is a commitment's own description in the same draft, or holds it,
  so the commitment is the fact.
* **A sentence about a person as a topic** ("Zara Hussain will build the web client"): a
  ``topic_of`` whose value starts with a person's name and goes on states a role, which the
  role predicates carry. A value that is only the name is kept for the roles step.
"""

import re
from collections.abc import Sequence

from autonoetic_contracts.extraction import EntityType, Predicate

from autonoetic.extraction.draft import DraftClaim, DraftExtraction
from autonoetic.extraction.roles import POLICY, cue_before_name, opens_with_excluded_cue
from autonoetic.extraction.verify import ChunkText, locate

_CHANGE = re.compile(
    r"\b(?:moved|moves|postponed|brought\s+forward|extended|delayed|rescheduled|slipped|"
    r"pushed\s+back|changed\s+from|replaced\s+by)\b",
    re.I,
)
_MODAL = re.compile(r"^(?:could|would|might|may|should|will|can|must|shall)\b", re.I)
_PREPOSITION = re.compile(
    r"^(?:before|after|in|on|at|by|with|for|from|during|until|within|into|to)\s", re.I
)
_DONE = re.compile(r"\[[xX✓]\]|✓|✔|\b(?:done|complete|completed|finished)\b", re.I)
_BULLET = re.compile(r"^\s*(?:[-*•]|\d+[.)]|\[\s?\])\s+")
_NEVER = frozenset({Predicate.EMAIL_OF, Predicate.HANDLE_OF, Predicate.COURSE_CODE})
_WORDS = frozenset(
    {
        Predicate.TOPIC_OF,
        Predicate.PROJECT_STATUS,
        Predicate.MILESTONE_STATUS,
        Predicate.PROJECT_TITLE,
        Predicate.PREFERS_FORMAT,
        Predicate.PREFERS_NOTIFICATION_STYLE,
        Predicate.WORKS_ON,
        Predicate.MEMBER_OF,
    }
)
# A deadline or due date given as text must still state a day or a time.
_DATE_PREDICATES = frozenset({Predicate.HAS_DEADLINE, Predicate.DUE_DATE})
_STATES_TIME = re.compile(
    r"\d|\b(?:mon|tues|wednes|thurs|fri|satur|sun)day\b|\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|"
    r"oct|nov|dec)[a-z]*\b|\b(?:today|tomorrow|tonight|week|month|year|noon|midnight)\b",
    re.I,
)

# A value made only of a date and a time: weekday, day, month, year, clock time.
_DATE_WORD = re.compile(
    r"(?:mon|tues|wednes|thurs|fri|satur|sun)day|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov"
    r"|dec)[a-z]*|\d{1,2}(?:st|nd|rd|th)?|\d{4}|\d{1,2}[:.]\d{2}|[ap]\.?m\.?|at|noon|midnight",
    re.I,
)
_NAMED_DAY = re.compile(
    r"\b(?:(?:mon|tues|wednes|thurs|fri|satur|sun)day|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct"
    r"|nov|dec)[a-z]*)\b|\d{4}-\d{2}-\d{2}",
    re.I,
)
# Predicates whose value can't be one of a to-do's details: words, and where an event is.
_NOT_IN_TODO = _WORDS | {Predicate.EVENT_LOCATION}


def only_a_date(value: str) -> bool:
    """``value`` is a date or a time and nothing else ("Friday 13 March 2026, 12:00")."""
    words = [w for w in re.split(r"[\s,]+", value.strip()) if w]
    return (
        bool(words)
        and bool(_NAMED_DAY.search(value))
        and all(_DATE_WORD.fullmatch(w) or re.fullmatch(r"\d{4}-\d{2}-\d{2}\S*", w) for w in words)
    )


def _in_a_todo(claim: DraftClaim, draft: DraftExtraction, chunks: Sequence[ChunkText]) -> bool:
    """The claim's quote lies inside a commitment's quote in the same chunk."""
    if claim.predicate not in _NOT_IN_TODO:
        return False
    chunk = next((c for c in chunks if c.label == claim.chunk), None)
    where = locate(claim.quote, chunk.text) if chunk is not None else None
    if chunk is None or where is None:
        return False
    for commitment in draft.commitments:
        if commitment.chunk != claim.chunk:
            continue
        span = locate(commitment.quote, chunk.text)
        if span is not None and span[0] <= where[0] and where[1] <= span[1]:
            return True
    return False


def excluded(
    claim: DraftClaim, names: dict[str, str], *, checklist: bool = False, line: str | None = None
) -> str | None:
    """Why the DS2 rules exclude this claim, or ``None`` to keep it. ``names``: entity ref ->
    name, for the people a claim names."""
    if claim.predicate in _NEVER or claim.date_text:
        return None
    value = (claim.value or "").strip()
    if claim.predicate in _WORDS and only_a_date(value):
        return "date_as_words"
    if value and POLICY.search(value):
        return "policy_wording"
    if value and _CHANGE.search(value):
        return "change_description"
    if claim.object is not None and claim.object in names:
        cue = cue_before_name(claim.quote, names[claim.object], list(names.values()))
        if cue == "x" or opens_with_excluded_cue(claim.quote, names[claim.object]):
            return "name_only_refers"
        if claim.predicate is Predicate.SUPERVISED_BY and POLICY.search(claim.quote):
            return "policy_wording"
    if value and claim.predicate in _WORDS:
        words = value.split()
        if len(words) == 1 and value.islower() and not re.search(r"\d", value):
            return "fragment"
        if _MODAL.match(value) or _PREPOSITION.match(value):
            return "fragment"
    if value and claim.predicate in _DATE_PREDICATES and not _STATES_TIME.search(value):
        return "fragment"
    if checklist and claim.object is None:
        item = (line if line is not None else claim.quote).strip()
        if _BULLET.match(item) and not _DONE.search(item):
            return "checklist_not_done"
    return None


_WORD_RUN = re.compile(r"[\w%£$€]+")
_TITLES = frozenset({"dr", "prof", "mr", "mrs", "ms", "sir"})


def _norm(text: str) -> str:
    return " ".join(_WORD_RUN.findall(text.lower()))


def _starts_with_person(value: str, people: Sequence[str]) -> bool:
    """``value`` is a sentence about one of ``people``: it opens with their full or first name,
    as whole words, and goes on for two words or more. A value that is only the name stays: the
    roles step reads it ("Sponsor: Grace Liu")."""
    for name in people:
        parts = [p for p in name.split() if p]
        # A title ("Dr.", "Prof.") is not the name's first word.
        while parts and parts[0].rstrip(".").lower() in _TITLES:
            parts = parts[1:]
        if not parts:
            continue
        for head in (" ".join(parts), parts[0]):
            match = re.match(rf"{re.escape(head)}\b", value) if len(head) >= 3 else None
            if match is not None and len(value[match.end() :].split()) >= 2:
                return True
    return False


def drop_task_and_person_values(draft: DraftExtraction) -> DraftExtraction:
    """Step "values" (module docstring): a word claim that restates a commitment, or a topic
    that opens with a person's name, is dropped."""
    tasks = {_norm(c.description) for c in draft.commitments} - {""}
    people = [e.name for e in draft.entities if e.type is EntityType.PERSON and e.name.strip()]
    kept = []
    for claim in draft.claims:
        value = (claim.value or "").strip()
        if value and claim.object is None and not claim.date_text and claim.predicate in _WORDS:
            norm = _norm(value)
            if norm and any(norm == t or (len(t.split()) >= 3 and t in norm) for t in tasks):
                continue
            if claim.predicate is Predicate.TOPIC_OF and _starts_with_person(value, people):
                continue
        kept.append(claim)
    if len(kept) == len(draft.claims):
        return draft
    return draft.model_copy(update={"claims": kept})


def _line_of(claim: DraftClaim, chunks: Sequence[ChunkText]) -> str | None:
    """The whole line of the chunk the claim's quote starts in (a list item's bullet with it)."""
    chunk = next((c for c in chunks if c.label == claim.chunk), None)
    where = locate(claim.quote, chunk.text) if chunk is not None else None
    if chunk is None or where is None:
        return None
    start = chunk.text.rfind("\n", 0, where[0]) + 1
    end = chunk.text.find("\n", where[0])
    return chunk.text[start : end if end >= 0 else len(chunk.text)]


def drop_excluded(
    draft: DraftExtraction, chunks: Sequence[ChunkText] = (), *, title: str = ""
) -> DraftExtraction:
    names = {e.ref: e.name.strip() for e in draft.entities if e.name.strip()}
    checklist = "checklist" in title.lower()
    kept = [
        c
        for c in draft.claims
        if excluded(c, names, checklist=checklist, line=_line_of(c, chunks)) is None
        and not _in_a_todo(c, draft, chunks)
    ]
    if len(kept) == len(draft.claims):
        return draft
    return draft.model_copy(update={"claims": kept})
