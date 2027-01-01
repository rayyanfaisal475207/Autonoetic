"""Status lines the model missed: a deterministic complement, by layout (G13).

The DS2 rules make a project's status a ``project_status`` claim, the whole status phrase as
its value. Small models skip short status reports altogether (DEV-03: 0 of 6 found) or split
a status into ``works_on`` items. What marks a status is the layout, not the words of any one
document:

* a line labelled as a status ("Status: map layer delayed; data feed ready.", "Current
  status:", "Overall status:", "RAG status:") gives the status of the document's subject: the
  one project, organization or event its title or first line names. When the model listed
  none and the title reads "<Name> Status Report" or "<Name> Status Update", the step adds
  "<Name>" as a project, quoted from the text;
* in a status report or update (so named in its title or first line), a line that starts
  with a project's name and a colon ("Dashboard: pilot live at two depots; feedback
  collected.", "Dissertation with Dr. X: literature review drafted") gives that project's
  status: a listed project, organization or event of that name, or whose name ends with it,
  else a short capitalised label that is no role cue or report header ("Risks:", "Next
  steps:") is a project the model did not list.

The value is the phrase after the colon, without its final full stop; the line is the quote.
Nothing is added where a status claim of the model already quotes the line, or the phrase is
a date (the date steps handle dates). Added claims go through the same verification as the
model's own.
"""

import re
from collections.abc import Sequence

from autonoetic_contracts.extraction import EntityType, Predicate

from autonoetic.extraction.draft import DraftClaim, DraftEntity, DraftExtraction
from autonoetic.extraction.roles import ROLE_CUE, SUBJECT_TYPES, document_subject
from autonoetic.extraction.verify import ChunkText, locate

CONFIDENCE = 0.8
_LINE = re.compile(
    r"^[ \t]*(?:[-*•][ \t]+)?(?P<label>[^:\n]{1,80}?)[ \t]*:[ \t]*(?P<value>\S[^\n]*)$"
)
_STATUS_LABEL = re.compile(r"^(?:(?:current|overall|project|rag)\s+)?status$", re.I)
_REPORT = re.compile(r"\bstatus\s+(?:report|update)\b", re.I)
_TITLED = re.compile(r"^\s*#*\s*(?P<name>.+?)\s+status\s+(?:report|update)\b", re.I)
_WITH = re.compile(r"^(.+?)\s+with\s+(.+)$", re.I)
# Labels a report uses for its own parts, not for a project.
_HEADER = re.compile(
    r"^(?:date|time|when|where|next(?:\s+\w+)?|agenda|actions?|action\s+items|notes?|"
    r"summary|risks?|blockers?|issues?|decisions?|attendees|present|apologies|period|week|"
    r"subject|re|from|to|cc|update|report|highlights|lowlights|budget)$",
    re.I,
)
_DATE_ONLY = re.compile(
    r"^(?:(?:mon|tues|wednes|thurs|fri|satur|sun)day,?\s+)?\d{1,2}\s+[a-z]+(?:\s+\d{4})?"
    r"(?:,?\s+\d{1,2}:\d{2})?$",
    re.I,
)


def add_status_claims(
    draft: DraftExtraction, chunks: Sequence[ChunkText], *, title: str = ""
) -> DraftExtraction:
    entities = list(draft.entities)
    refs = {e.ref for e in entities}
    added: list[DraftClaim] = []
    for chunk in chunks:
        text = chunk.text
        first_line = next((ln for ln in text.split("\n") if ln.strip()), "")
        report = bool(_REPORT.search(f"{title}\n{first_line}"))
        current = draft.model_copy(update={"entities": entities})
        subject = document_subject(current, title, first_line)
        quoted = _status_quotes(draft, chunk)
        for line in text.split("\n"):
            found = _LINE.match(line)
            if found is None:
                continue
            label, value = found.group("label").strip(), found.group("value").strip()
            value = value[:-1].rstrip() if value.endswith(".") else value
            if not value or _DATE_ONLY.match(value) or line.strip() in quoted:
                continue
            if _STATUS_LABEL.match(label):
                if subject is None:
                    subject = _titled_project(title, first_line, text, chunk, refs)
                    if subject is not None:
                        entities.append(subject)
                        refs.add(subject.ref)
                target = subject
            elif report:
                target = _named_project(label, line, entities, chunk, refs)
                if target is not None and target.ref not in {e.ref for e in entities}:
                    entities.append(target)
                    refs.add(target.ref)
            else:
                target = None
            if target is None:
                continue
            added.append(
                DraftClaim(
                    origin="deterministic",
                    subject=target.ref,
                    predicate=Predicate.PROJECT_STATUS,
                    value=value[:200],
                    chunk=chunk.label,
                    quote=line.strip(),
                    confidence=CONFIDENCE,
                )
            )
            quoted.add(line.strip())
    if not added:
        return draft
    return draft.model_copy(update={"entities": entities, "claims": [*draft.claims, *added][:200]})


def _named_project(
    label: str, line: str, entities: list[DraftEntity], chunk: ChunkText, refs: set[str]
) -> DraftEntity | None:
    """In a status report, the project a line's label names: "Dashboard: ...", "Dissertation
    with Dr. X: ..." (the person it is with is left out). A listed project, organization or
    event of that name, or whose name ends with it, is the one; else a short capitalised
    label that is no role or header word is a project the model did not list."""
    name = label
    with_person = _WITH.match(label)
    if with_person is not None and any(
        e.type is EntityType.PERSON and e.name.strip().lower() == with_person.group(2).lower()
        for e in entities
    ):
        name = with_person.group(1).strip()
    words = name.split()
    if not 1 <= len(words) <= 3 or not name[:1].isupper() or len(name) < 3:
        return None
    if ROLE_CUE.search(name) or _HEADER.match(name):
        return None
    key = name.lower()
    listed = [
        e
        for e in entities
        if e.type in SUBJECT_TYPES
        and (e.name.strip().lower() == key or e.name.strip().lower().endswith(" " + key))
    ]
    if len(listed) == 1:
        return listed[0]
    if listed:
        return None
    start = line.find(name)
    if start < 0:
        return None
    ref = "s1"
    while ref in refs:
        ref += "x"
    return DraftEntity(ref=ref, name=name, type=EntityType.PROJECT, chunk=chunk.label, quote=name)


def _status_quotes(draft: DraftExtraction, chunk: ChunkText) -> set[str]:
    """The lines a status claim of the model already quotes."""
    out = set()
    for claim in draft.claims:
        if claim.chunk != chunk.label or claim.predicate not in (
            Predicate.PROJECT_STATUS,
            Predicate.MILESTONE_STATUS,
        ):
            continue
        where = locate(claim.quote, chunk.text)
        if where is None:
            continue
        start = chunk.text.rfind("\n", 0, where[0]) + 1
        end = chunk.text.find("\n", where[0])
        out.add(chunk.text[start : end if end >= 0 else len(chunk.text)].strip())
    return out


def _titled_project(
    title: str, first_line: str, text: str, chunk: ChunkText, refs: set[str]
) -> DraftEntity | None:
    """The project a "<Name> Status Report" title names, when the text writes the name."""
    for heading in (first_line, title):
        found = _TITLED.match(heading)
        if found is None:
            continue
        name = found.group("name").strip(" -:#")
        if len(name) < 2 or name.lower() not in text.lower():
            continue
        start = text.lower().index(name.lower())
        ref = "s1"
        while ref in refs:
            ref += "x"
        return DraftEntity(
            ref=ref,
            name=text[start : start + len(name)],
            type=EntityType.PROJECT,
            chunk=chunk.label,
            quote=text[start : start + len(name)],
        )
    return None
