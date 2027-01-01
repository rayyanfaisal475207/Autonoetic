"""Role claims the model missed: a deterministic complement from the DS2 role cue words.

The DS2 annotation rules (docs/evidence/ds2-coverage.md, "Roles") make a person named with a
role word toward a subject a claim. Small models list the person as an entity and stop there.
For each person entity the model found, this looks at every place the chunk names them; when
the nearest cue before the name, in the same clause, is a role cue word, and no claim of the
model's already covers that person there, it adds the claim with the clause as its quote.

* Authority roles (supervisor, instructor, examiner, approver, sponsor, owner, organiser,
  host, chair, lead, reviewed by, "submit ... to", project manager, product owner, ...) give
  ``supervised_by``: the subject is the document's subject, the value is the person.
* Working roles (teaching assistant, contact, assigned to, account manager, maintainer,
  "with" after a role, and any other short label before the name: "Analyst: X") give
  ``works_on``: the person is the subject and the document's subject the value.

Nothing is added where the nearest cue is one the rules exclude (authorship and issuer lines,
greetings, attendance and address lists, "Ask X", "Questions go to X"), or in policy wording
("not accepted without approval from X"). A column headed by a role word ("Owner") counts as
the cue for the people in its cells. Added claims go through the same verification as the
model's own.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass

from autonoetic_contracts.extraction import EntityType, Predicate

from autonoetic.extraction.draft import DraftClaim, DraftEntity, DraftExtraction
from autonoetic.extraction.verify import ChunkText, locate

CONFIDENCE = 0.8

# DS2 "Roles", with their inflections. Longest first, so "product owner" wins over "owner".
_AUTHORITY = (
    r"co-?supervisor",
    r"supervisor",
    r"supervised\s+by",
    r"instructor",
    r"examiner",
    r"examined\s+by",
    r"approval\s+from",
    r"approved\s+by",
    r"approver",
    r"sponsor",
    r"sponsored\s+by",
    r"product\s+owner",
    r"project\s+manager",
    r"owner",
    r"owned\s+by",
    r"organi[sz]er",
    r"organi[sz]ed\s+by",
    r"hosted\s+by",
    r"host",
    r"chaired\s+by",
    r"chair",
    r"signed\s+by",
    r"led\s+by",
    r"lead",
    r"reviewed\s+by",
    r"moderat(?:ion|ed)\s+by",
    r"submit\b[^.;|\n]{0,80}?\bto",
)
_WORKING = (
    r"teaching\s+assistant",
    r"account\s+manager",
    r"contact",
    r"assigned\s+to",
    r"maintainer",
    r"maintained\s+by",
)
# Cues the rules exclude: the name only refers (DS2 rule item 5).
_EXCLUDED = (
    r"prepared\s+by",
    r"issued\s+by",
    r"written\s+by",
    r"present",
    r"attendees",
    r"attendance",
    r"apologies",
    r"from",
    r"to",
    r"cc",
    r"dear",
    r"hi",
    r"hello",
    r"regards",
    r"thanks",
    r"ask",
    r"questions\s+go\s+to",
    r"send\b[^.;|\n]{0,80}?\bto",
    r"forward\b[^.;|\n]{0,80}?\bto",
)
_CUE = re.compile(
    "|".join(
        f"(?P<{group}{n}>\\b{cue}\\b)"
        for group, cues in (("a", _AUTHORITY), ("w", _WORKING), ("x", _EXCLUDED))
        for n, cue in enumerate(cues)
    ),
    re.I,
)
# Policy wording is not a role (DS2, clarified after the audit).
POLICY = re.compile(
    r"\b(?:not\s+(?:be\s+)?(?:accepted|allowed|permitted)|must|shall|without\s+approval|"
    r"appl(?:y|ies)\s+to\s+all|needs?\s+(?:approval|sign-?off)|requires?\s+approval)\b",
    re.I,
)
# A title's full stop is not the end of a sentence.
_TITLE_DOT = re.compile(r"\b(?:Dr|Prof|Mr|Mrs|Ms|St|No)\.", re.I)
# What may stand between a cue and the name it governs: punctuation, an article, a short
# qualifier ending in a colon ("UAT lead for the client side: X"), and other names of the
# same list ("Organised by A (president) and B").
_QUALIFIER = re.compile(r"^\s*(?:for|of)\s+[\w\s'&-]{1,40}?:\s*$", re.I)
_FILLER = re.compile(r"^[\s:,\-–]*(?:(?:the|our|a|an)\s+)?$", re.I)
_LIST = re.compile(r"^[\s:,\-–]*(?:(?:N)(?:\s*\([^)]{0,40}\))?\s*(?:,|and|&)\s*)+$", re.I)
# A role named by any short label before the person: "Analyst: X", "Student: X". The label's
# words are not listed: what marks the role is the layout (a label and a colon at the start
# of its clause), so a role word no rule names still counts. Authority and excluded labels
# are matched by _CUE first; this is only for a label _CUE does not know.
_LABEL = re.compile(r"^[\s\-•*]*[A-Z][\w'&/-]*(?:\s+[\w'&/-]+){0,2}\s*:\s*$")
# A name followed by its role: "X (sponsor)", "X will join as co-supervisor".
_AFTER = re.compile(
    r"^\s*(?:\(|,\s*(?:the\s+|our\s+)?|(?:will\s+)?(?:join|act|serve)s?\s+as\s+"
    r"(?:the\s+|a\s+|an\s+)?)",
    re.I,
)


@dataclass(frozen=True)
class _Clause:
    start: int
    end: int


def _boundaries(text: str) -> list[_Clause]:
    """Clauses: split at line ends, semicolons, table bars and sentence ends."""
    masked = _TITLE_DOT.sub(lambda m: m.group(0)[:-1] + "_", text)
    cuts = [0]
    for m in re.finditer(r"\n|;|\||[.!?](?=\s|$)", masked):
        cuts.append(m.end())
    cuts.append(len(text))
    return [_Clause(a, b) for a, b in zip(cuts, cuts[1:], strict=False) if b > a]


def _sentence(text: str, position: int) -> tuple[int, int]:
    """The sentence or line around ``position`` (a title's full stop doesn't end it)."""
    masked = _TITLE_DOT.sub(lambda m: m.group(0)[:-1] + "_", text)
    start = 0
    for m in re.finditer(r"\n|[.!?](?=\s|$)", masked[:position]):
        start = m.end()
    stop = re.search(r"\n|[.!?](?=\s|$)", masked[position:])
    end = position + stop.end() if stop else len(text)
    while start < end and text[start].isspace():
        start += 1
    while end > start and text[end - 1].isspace():
        end -= 1
    return start, end


def _line(text: str, position: int) -> str:
    start = text.rfind("\n", 0, position) + 1
    end = text.find("\n", position)
    return text[start : end if end >= 0 else len(text)]


def _kind(match: re.Match[str]) -> str:
    return next(name for name, value in match.groupdict().items() if value is not None)[0]


def _cue_before(text: str, start: int, name_start: int, others: Sequence[str]) -> str | None:
    """The kind of the nearest cue before the name in its clause ("a", "w" or "x")."""
    window = text[start:name_start]
    cues = list(_CUE.finditer(window))
    if not cues:
        return None
    cue = cues[-1]
    between = window[cue.end() :]
    if _FILLER.match(between) or _QUALIFIER.match(between):
        return _kind(cue)
    listed = between
    for other in sorted(others, key=len, reverse=True):
        listed = re.sub(re.escape(other), "N", listed, flags=re.I)
    if _LIST.match(listed):
        return _kind(cue)
    return None


def _cue_after(text: str, name_end: int, clause_end: int) -> str | None:
    rest = text[name_end:clause_end]
    lead = _AFTER.match(rest)
    if lead is None:
        return None
    cue = _CUE.match(rest, lead.end())
    return _kind(cue) if cue is not None else None


def _header_cue(lines: list[str], index: int, cell: int) -> str | None:
    """The cue of the column a table cell sits in, when its header is a role word."""
    for line in reversed(lines[:index]):
        if "|" not in line:
            return None
        cells = [c.strip() for c in line.split("|")]
        if len(cells) <= cell:
            continue
        cue = _CUE.fullmatch(cells[cell])
        if cue is not None:
            return _kind(cue)
    return None


def opens_with_excluded_cue(text: str, name: str) -> bool:
    """The clause naming ``name`` is an authorship, issuer, address or attendance line (it
    starts with a cue the rules exclude) and no role cue stands between that cue and the name:
    "Prepared by A for B" names B only to refer to them."""
    found = re.search(re.escape(name), text, re.I)
    if found is None:
        return False
    clause = next(c for c in _boundaries(text) if c.start <= found.start() < c.end)
    window = text[clause.start : found.start()]
    cues = list(_CUE.finditer(window))
    return (
        bool(cues)
        and not window[: cues[0].start()].strip(" -:•*")
        and all(_kind(c) == "x" for c in cues)
        and _kind(cues[0]) == "x"
    )


def cue_before_name(text: str, name: str, others: Sequence[str]) -> str | None:
    """The kind of cue that governs ``name``'s first mention in ``text``: "a" (authority),
    "w" (working role), "x" (a cue the rules exclude) or ``None``."""
    found = re.search(re.escape(name), text, re.I)
    if found is None:
        return None
    clause = next(c for c in _boundaries(text) if c.start <= found.start() < c.end)
    rest = [o for o in others if o.lower() != name.lower()]
    return _cue_before(text, clause.start, found.start(), rest)


_SUBJECT_TYPES = (EntityType.PROJECT, EntityType.ORGANIZATION, EntityType.EVENT)
# Shared with the status step: a role cue is not a project's name, and what a subject can be.
ROLE_CUE = _CUE
SUBJECT_TYPES = _SUBJECT_TYPES


def document_subject(draft: DraftExtraction, title: str, first_line: str) -> DraftEntity | None:
    """The one project, organization or event the document's title or first line names; else
    the document itself, when the model listed it as an entity by that name."""
    where = f"{title}\n{first_line}".lower()
    for types in (_SUBJECT_TYPES, (EntityType.DOCUMENT,)):
        named = [
            e
            for e in draft.entities
            if e.type in types and len(e.name.strip()) >= 2 and e.name.strip().lower() in where
        ]
        if named:
            break
    if not named:
        return None
    longest = max(named, key=lambda e: len(e.name.strip()))
    key = longest.name.strip().lower()
    return longest if all(e.name.strip().lower() in key for e in named) else None


def _covered(draft: DraftExtraction, chunk: ChunkText, people: set[str]) -> set[tuple[str, int]]:
    """(person ref, sentence start) for each claim that already gives the person a role there:
    the value of a ``supervised_by`` claim, or a party to any other claim but an email."""
    out: set[tuple[str, int]] = set()
    for claim in draft.claims:
        if claim.predicate is Predicate.EMAIL_OF or claim.chunk != chunk.label:
            continue
        where = locate(claim.quote, chunk.text)
        if where is None:
            continue
        refs = (
            (claim.object,)
            if claim.predicate is Predicate.SUPERVISED_BY
            else (claim.subject, claim.object)
        )
        for ref in refs:
            if ref is not None and ref in people:
                out.add((ref, _sentence(chunk.text, where[0])[0]))
                out.add((ref, _sentence(chunk.text, max(where[0], where[1] - 1))[0]))
    return out


def orient_roles(draft: DraftExtraction) -> DraftExtraction:
    """A ``supervised_by`` claim written backwards (a person as the subject, a course, project,
    organization, event or document as the value) is turned round: DS2 rule 2 makes the course
    or project the subject and the person the value."""
    types = {e.ref: e.type for e in draft.entities}
    claims = []
    changed = False
    for claim in draft.claims:
        if (
            claim.predicate is Predicate.SUPERVISED_BY
            and claim.object is not None
            and types.get(claim.subject) is EntityType.PERSON
            and types.get(claim.object) in (*_SUBJECT_TYPES, EntityType.DOCUMENT)
        ):
            claim = claim.model_copy(update={"subject": claim.object, "object": claim.subject})
            changed = True
        claims.append(claim)
    return draft.model_copy(update={"claims": claims}) if changed else draft


_RELATIONS = frozenset({Predicate.MEMBER_OF, Predicate.WORKS_ON, Predicate.SUPERVISED_BY})


def _named_in(quote: str, entities: Sequence[DraftEntity]) -> list[DraftEntity]:
    """The entities whose name the quote holds as whole words, in the quote's order."""
    found = []
    for entity in entities:
        name = entity.name.strip()
        if len(name) < 3:
            continue
        match = re.search(rf"(?<!\w){re.escape(name)}(?!\w)", quote, re.I)
        if match is not None:
            found.append((match.start(), entity))
    return [e for _, e in sorted(found, key=lambda pair: pair[0])]


def fill_missing_objects(draft: DraftExtraction) -> DraftExtraction:
    """Step "objects" (M3-21, trial): a relation claim the model gave without its other party
    (``member_of``, ``works_on`` or ``supervised_by`` with no object and no value) takes the
    party its own quote names, so the verifier does not drop it as empty.

    * A project, organization or event as the subject: one claim for each person the quote
      names ("Group members: A, B and C" gives three).
    * A person as the subject: the one project, organization or event the quote names is the
      object; a ``supervised_by`` is turned round (DS2 rule 2: the project supervised by the
      person). With none, or more than one, the claim is left as it is.

    A claim that would repeat one already in the draft is not added."""
    types = {e.ref: e.type for e in draft.entities}
    have: set[tuple[str, Predicate, str | None]] = {
        (c.subject, c.predicate, c.object) for c in draft.claims if c.object is not None
    }
    claims: list[DraftClaim] = []
    changed = False
    for claim in draft.claims:
        if claim.predicate not in _RELATIONS or claim.object is not None or claim.value:
            claims.append(claim)
            continue
        named = [e for e in _named_in(claim.quote, draft.entities) if e.ref != claim.subject]
        subject_type = types.get(claim.subject)
        filled: list[DraftClaim] = []
        if subject_type in _SUBJECT_TYPES:
            filled = [
                claim.model_copy(update={"object": e.ref})
                for e in named
                if e.type is EntityType.PERSON
            ]
        elif subject_type is EntityType.PERSON:
            parties = [e for e in named if e.type in _SUBJECT_TYPES]
            if len(parties) == 1:
                party = parties[0].ref
                if claim.predicate is Predicate.SUPERVISED_BY:
                    update = {"subject": party, "object": claim.subject}
                else:
                    update = {"object": party}
                filled = [claim.model_copy(update=update)]
        new = [c for c in filled if (c.subject, c.predicate, c.object) not in have]
        if not filled:
            claims.append(claim)
            continue
        changed = True
        for c in new:
            have.add((c.subject, c.predicate, c.object))
            claims.append(c)
    return draft.model_copy(update={"claims": claims}) if changed else draft


def add_role_claims(
    draft: DraftExtraction, chunks: Sequence[ChunkText], *, title: str = ""
) -> DraftExtraction:
    draft = orient_roles(draft)
    people = [e for e in draft.entities if e.type is EntityType.PERSON and len(e.name) >= 3]
    if not people:
        return draft
    names = [p.name.strip() for p in people]
    added: list[DraftClaim] = []
    for chunk in chunks:
        text = chunk.text
        first_line = next((ln for ln in text.split("\n") if ln.strip()), "")
        subject = document_subject(draft, title, first_line)
        covered = _covered(draft, chunk, {p.ref for p in people})
        clauses = _boundaries(text)
        lines = text.split("\n")
        for person in people:
            name = person.name.strip()
            for found in re.finditer(re.escape(name), text, re.I):
                n_start, n_end = found.start(), found.end()
                clause = next(c for c in clauses if c.start <= n_start < c.end)
                others = [o for o in names if o.lower() != name.lower()]
                kind = _cue_before(text, clause.start, n_start, others)
                if kind is None:
                    kind = _cue_after(text, n_end, clause.end)
                if kind is None and "|" in _line(text, n_start):
                    index = text.count("\n", 0, n_start)
                    line_start = text.rfind("\n", 0, n_start) + 1
                    kind = _header_cue(lines, index, text.count("|", line_start, n_start))
                if kind is None:
                    # "<role> A with B": B works with A on it.
                    before = text[clause.start : n_start]
                    if before.lower().rstrip().endswith(" with"):
                        lead = before.rstrip()[: -len("with")]
                        for other in others:
                            if lead.rstrip().lower().endswith(other.lower()):
                                o_start = clause.start + len(lead.rstrip()) - len(other)
                                if _cue_before(text, clause.start, o_start, others) in ("a", "w"):
                                    kind = "w"
                lead = text[clause.start : n_start]
                if kind is None and not _CUE.search(lead) and _LABEL.match(lead):
                    kind = "w"
                if kind not in ("a", "w"):
                    continue
                s_start, s_end = _sentence(text, n_start)
                if (person.ref, s_start) in covered:
                    continue
                sentence = text[s_start:s_end]
                if POLICY.search(sentence):
                    continue
                if kind == "a":
                    if subject is None or subject.ref == person.ref:
                        continue
                    claim = DraftClaim(
                        origin="deterministic",
                        subject=subject.ref,
                        predicate=Predicate.SUPERVISED_BY,
                        object=person.ref,
                        chunk=chunk.label,
                        quote=sentence,
                        confidence=CONFIDENCE,
                    )
                else:
                    target = subject
                    line_start = text.rfind("\n", 0, n_start) + 1
                    line_end = text.find("\n", n_end)
                    line = text[line_start : line_end if line_end >= 0 else len(text)].strip()
                    if target is None or target.ref == person.ref:
                        continue  # the document's subject, as for an authority role
                    claim = DraftClaim(
                        origin="deterministic",
                        subject=person.ref,
                        predicate=Predicate.WORKS_ON,
                        object=target.ref,
                        chunk=chunk.label,
                        quote=line,
                        confidence=CONFIDENCE,
                    )
                covered.add((person.ref, s_start))
                added.append(claim)
    claims = [*draft.claims, *added][:200]
    return label_qualifiers(draft.model_copy(update={"claims": claims}))


# "Client sponsor: Oliver Grant", "- UAT lead for the client side: Grace Liu": a label at the
# start of its line, sentence, clause or cell, then a colon, then the person. Up to six words
# on one line, so a sentence is not one.
_ROLE_LABEL = re.compile(
    r"(?:^|\n|[.;|][ \t]+)[ \t\-•*]*"
    r"(?P<label>[A-Za-z][\w'&/-]*(?:[ \t]+[\w'&/-]+){0,5}?)[ \t]*:[ \t]*$"
)
# Labels that name a list or a header line, not a role.
_NOT_ROLES = re.compile(
    r"^(?:attendees|present|apologies|from|to|cc|bcc|subject|date|re|fw|fwd|note|notes|"
    r"agenda|members|team|people|participants)$",
    re.I,
)

# A label that only says what the predicate already says ("Supervisor: X" on supervised_by)
# names no particular role: the claim keeps no qualifier, as for the main role of a subject.
_PLAIN = re.compile(r"^(?:supervisor|supervised\s+by)$", re.I)


def label_qualifiers(draft: DraftExtraction) -> DraftExtraction:
    """A role claim with no qualifier takes the role label its quote writes before the person
    ("Instructor: Dr. Imran Qureshi" gives "instructor"): the label says which role it is, as
    DS2's relations keep it, so two roles of one person on one subject stay apart. A label
    that names a list ("Attendees:") is not a role, and a claim with a qualifier keeps it."""
    names = {e.ref: e.name.strip() for e in draft.entities if e.type is EntityType.PERSON}
    claims = []
    changed = False
    for claim in draft.claims:
        if claim.qualifier is None and claim.predicate in (
            Predicate.SUPERVISED_BY,
            Predicate.WORKS_ON,
        ):
            person = claim.object if claim.predicate is Predicate.SUPERVISED_BY else claim.subject
            name = names.get(person or "")
            label = _label_before(claim.quote, name) if name else None
            if label:
                claim = claim.model_copy(update={"qualifier": label[:100]})
                changed = True
        claims.append(claim)
    return draft.model_copy(update={"claims": claims}) if changed else draft


def _label_before(quote: str, name: str) -> str | None:
    found = re.search(re.escape(name), quote, re.I)
    if found is None:
        return None
    label = _ROLE_LABEL.search(quote[: found.start()])
    if label is None:
        return None
    text = " ".join(label.group("label").split()).strip(" .,-").lower()
    return None if not text or _NOT_ROLES.match(text) or _PLAIN.match(text) else text
