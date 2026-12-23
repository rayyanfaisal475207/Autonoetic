"""Whole values: extend a claim's value to the whole phrase the DS2 rules span.

The DS2 annotation rules (docs/evidence/ds2-coverage.md, item 1 and the review notes) span a
value whole: the status phrase, "10% per day", "£2,400 a month", a scope item. Small models
often copy one word of it ("amber" for "amber: design freeze at risk"). These rules extend the
value inside the claim's own quote, by phrase boundaries only; nothing outside the quote is
added, and the verifier still checks the value against the quote.

* **Status phrase** (``project_status``, ``milestone_status``): after a short label ending in
  a colon ("Status:", "Current status:", a project code), the phrase runs to the end of the
  sentence, or to a clause that gives a reason or consequence (", so", ", because").
* **Status by its agent** (``project_status``, ``milestone_status``): a status followed by
  "by <agent>" runs to the end of that phrase ("approved by the programme director"), before
  the next clause ("and filed with ...").
* **Rate**: an amount or percentage followed by "per <unit>", "a <unit>" or "an <unit>" of
  time or count ("per day", "a month", "per person").
* **Counted place**: a place after "<number> <things> in|at" ("three clinics in X").
* **List item** (``topic_of``, words only): a value inside a bulleted item extends to the
  whole item, after its label ("- Supplementary: ...").
* **Title and subtitle** (``project_title``): "Name: subtitle" to the end of the line.
* **A qualifier is not the value again** (any predicate, after the value is extended): a
  qualifier whose words all appear in the claim's own value only restates it ("design
  freeze" on "amber: design freeze at risk"), and a status qualifier that only names a period
  ("week 14", "this month", "March") says when, not what. Either is dropped, so the statuses
  of one project share one key and a newer one is seen against the older (E11; DEV-02 x006,
  x007, x012, x013). A qualifier naming an aspect ("accessibility fixes") stays. Claims with
  a date are left alone: a dated status is moved to its deadline or event by its qualifier.
* **A weight is its percentage** (``assessment_weight``): "10%" of "10% of the final grade",
  the DS2 span ("the percentage").
"""

import re
from collections.abc import Sequence

from autonoetic_contracts.extraction import Predicate

from autonoetic.extraction.draft import DraftClaim, DraftExtraction
from autonoetic.extraction.verify import ChunkText, locate

_STATUS = frozenset({Predicate.PROJECT_STATUS, Predicate.MILESTONE_STATUS})
_TITLE_DOT = re.compile(r"\b(?:Dr|Prof|Mr|Mrs|Ms|St|No|approx|e\.g|i\.e)\.", re.I)
_SENTENCE_END = re.compile(r"\n|[.!?](?=\s|$)")
_LABEL = re.compile(r"^\s*(?:[-*•]\s*)?((?:[\w'&/-]+\s+){0,3}[\w'&/-]+):\s+")
_CONSEQUENCE = re.compile(r",\s+(?:so|because|which|but|as|since)\b", re.I)
_UNITS = (
    r"day|working\s+day|week|month|year|hour|night|person|head|page|item|session|student|"
    r"participant|seat|user|licen[cs]e"
)
_RATE = re.compile(rf"^\s+(?:per|a|an)\s+(?:{_UNITS})s?\b", re.I)
_AMOUNT_END = re.compile(r"(?:[£$€]\s?\d[\d,.]*|\d[\d,.]*\s?%|\d[\d,.]*)$")
_NUMBER_WORD = (
    r"\d+|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|several|both|all"
)
_COUNTED = re.compile(rf"\b(?:{_NUMBER_WORD})\s+[a-z][\w-]*s\s+(?:in|at)\s+$", re.I)
_BULLET = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+")
_HAS_DIGIT = re.compile(r"\d")
_PERCENT = re.compile(r"\d+(?:\.\d+)?\s?%")


def _masked(text: str) -> str:
    return _TITLE_DOT.sub(lambda m: m.group(0).replace(".", "_"), text)


def _sentence_around(text: str, start: int, end: int) -> tuple[int, int]:
    masked = _masked(text)
    s = 0
    for m in _SENTENCE_END.finditer(masked[:start]):
        s = m.end()
    stop = _SENTENCE_END.search(masked, end)
    e = stop.start() if stop else len(text)
    while s < e and text[s].isspace():
        s += 1
    return s, e


def _status_phrase(quote: str, start: int, end: int) -> tuple[int, int] | None:
    s, e = _sentence_around(quote, start, end)
    label = _LABEL.match(quote[s:e])
    if label is None or s + label.end() > start:
        return None
    s += label.end()
    cut = _CONSEQUENCE.search(quote, end, e)
    if cut is not None:
        e = cut.start()
    while e > s and quote[e - 1] in " .;:,":
        e -= 1
    return (s, e) if e >= end else None


# "approved" in "The plan is approved by the programme director and filed ...": the agent is
# part of the status, up to the clause's end.
_AGENT = re.compile(r"^\s+by\s+[^,;.\n]{2,60}?(?=\s+and\s|[,;.\n]|$)", re.I)


def _by_agent(quote: str, start: int, end: int) -> tuple[int, int] | None:
    tail = _AGENT.match(quote[end:])
    return (start, end + tail.end()) if tail else None


def _rate(quote: str, start: int, end: int) -> tuple[int, int] | None:
    if not _AMOUNT_END.search(quote[start:end]):
        return None
    tail = _RATE.match(quote[end:])
    return (start, end + tail.end()) if tail else None


def _counted(quote: str, start: int, end: int) -> tuple[int, int] | None:
    if not quote[start:end][:1].isupper():
        return None
    lead = _COUNTED.search(quote[:start])
    return (lead.start(), end) if lead else None


def _list_item(quote: str, start: int, end: int) -> tuple[int, int] | None:
    line_start = quote.rfind("\n", 0, start) + 1
    line_end = quote.find("\n", end)
    line_end = len(quote) if line_end < 0 else line_end
    line = quote[line_start:line_end]
    bullet = _BULLET.match(line)
    if bullet is None:
        return None
    s = line_start + bullet.end()
    label = _LABEL.match(quote[s:line_end])
    if label is not None and s + label.end() <= start:
        s += label.end()
    e = line_end
    while e > s and quote[e - 1] in " .;,":
        e -= 1
    return (s, e) if s <= start and e >= end else None


def _title(quote: str, start: int, end: int) -> tuple[int, int] | None:
    line_end = quote.find("\n", end)
    line_end = len(quote) if line_end < 0 else line_end
    rest = quote[end:line_end]
    if not re.match(r"^:\s+\S", rest):
        return None
    e = line_end
    while e > end and quote[e - 1] in " .":
        e -= 1
    return start, e


def whole_value(claim: DraftClaim) -> str | None:
    """The claim's value extended to its whole phrase, or ``None`` when it stays as it is."""
    if not claim.value or claim.date_text or claim.object is not None:
        return None
    quote = claim.quote
    start = quote.find(claim.value)
    if start < 0:
        return None
    end = start + len(claim.value)
    spans = []
    if claim.predicate in _STATUS:
        spans.append(_status_phrase(quote, start, end))
        spans.append(_by_agent(quote, start, end))
    spans.append(_rate(quote, start, end))
    if claim.predicate in (Predicate.TOPIC_OF, Predicate.EVENT_LOCATION):
        spans.append(_counted(quote, start, end))
    if claim.predicate is Predicate.TOPIC_OF and not _HAS_DIGIT.search(claim.value):
        spans.append(_list_item(quote, start, end))
    if claim.predicate is Predicate.PROJECT_TITLE:
        spans.append(_title(quote, start, end))
    if claim.predicate is Predicate.ASSESSMENT_WEIGHT:
        # The weight is the percentage itself ("10%" of "10% of the final grade").
        percent = _PERCENT.match(claim.value)
        if percent is not None and percent.group(0) != claim.value:
            return percent.group(0)
    found = [s for s in spans if s is not None]
    if not found:
        return None
    s = min(a for a, _ in found)
    e = max(b for _, b in found)
    value = quote[s:e].strip()
    return value if value != claim.value and len(value) <= 300 else None


def extend_values(draft: DraftExtraction) -> DraftExtraction:
    """Each value extended to its whole phrase. Two parts of one phrase ("amber" and "design
    freeze at risk") become one claim."""
    claims: list[DraftClaim] = []
    seen: set[tuple[object, ...]] = set()
    changed = False
    for claim in draft.claims:
        value = whole_value(claim)
        if value is not None:
            claim = claim.model_copy(update={"value": value})
            changed = True
            key = (claim.subject, claim.predicate, value.lower(), claim.chunk, claim.quote)
            if key in seen:
                continue
            seen.add(key)
        elif claim.value:
            seen.add(
                (claim.subject, claim.predicate, claim.value.lower(), claim.chunk, claim.quote)
            )
        claims.append(claim)
    return draft.model_copy(update={"claims": claims}) if changed else draft


def drop_repeated_values(draft: DraftExtraction, chunks: Sequence[ChunkText]) -> DraftExtraction:
    """One statement, one claim (AUTONOETIC_EXTRACTION_STEPS "dedupe"): a later claim whose
    text value is the same as, or a part of, an earlier claim's value, where the two quotes
    overlap in the chunk, repeats that claim and is dropped. Dates and people are left alone;
    the same value stated in two places of the document stays two claims."""
    kept: list[DraftClaim] = []
    seen: list[tuple[str, str, int, int]] = []  # (chunk, value, quote start, quote end)
    changed = False
    by_label = {c.label: c for c in chunks}
    for claim in draft.claims:
        chunk = by_label.get(claim.chunk)
        where = locate(claim.quote, chunk.text) if chunk is not None and claim.value else None
        if where is None or claim.date_text or claim.object is not None or not claim.value:
            kept.append(claim)
            continue
        value = claim.value.strip().lower()
        if any(
            label == claim.chunk and value in earlier and start < where[1] and where[0] < end
            for label, earlier, start, end in seen
        ):
            changed = True
            continue
        seen.append((claim.chunk, value, where[0], where[1]))
        kept.append(claim)
    return draft.model_copy(update={"claims": kept}) if changed else draft


_WORD = re.compile(r"[a-z0-9]+")
_PERIOD = re.compile(
    r"^(?:(?:week|wk|month|quarter|q|day|term|semester)\s*\d{1,2}"
    r"|(?:this|next|last)\s+(?:week|month|quarter|year|term|semester)"
    r"|january|february|march|april|may|june|july|august|september|october|november|december)$",
    re.I,
)


def drop_value_qualifiers(draft: DraftExtraction) -> DraftExtraction:
    """Qualifiers that only restate the claim's value, or a status qualifier that only names a
    period, are dropped (module docstring)."""
    claims = []
    changed = False
    for claim in draft.claims:
        qualifier = (claim.qualifier or "").strip()
        if qualifier and claim.value and not claim.date_text and not claim.date_iso:
            words = set(_WORD.findall(qualifier.lower()))
            restates = bool(words) and words <= set(_WORD.findall(claim.value.lower()))
            period = claim.predicate in _STATUS and _PERIOD.match(qualifier) is not None
            if restates or period:
                claim = claim.model_copy(update={"qualifier": None})
                changed = True
        claims.append(claim)
    return draft.model_copy(update={"claims": claims}) if changed else draft
