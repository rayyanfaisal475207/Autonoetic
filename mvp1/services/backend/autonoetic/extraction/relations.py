"""Relation extraction with ownership (M11, prompt ``memory-relations`` v1 and v2, REQ-4.8-07).

One more call per batch, after the main answer (and its gleaning): the model is shown the
entities the main answer found and lists only the relationships the text states between them
(``supervised_by``, ``member_of``, ``works_on``), each with its status and a quote. The
relationship belongs to its subject: "Ali's supervisor is Dr. Noor" is Ali ``supervised_by``
Dr. Noor and is Ali's, not the user's or Dr. Noor's; "Supervisor: Dr. Noor" in a project
document is the project's (``RelationProposal``: ``owner_ref`` is the subject).

Verification is the main answer's: the quote must be in a chunk of the batch, outside flagged
or injected text; the subject must be a verified entity; the object's name must be inside the
quote. Entities the relation call adds are verified the same way and kept apart from the main
answer's, so turning this on never changes the claims, commitments or entities of the main
answer. A failed call keeps the batch without relations.

**v2** (``AUTONOETIC_EXTRACTION_RELATIONS=2``): the prompt decides the predicate from the role
the text gives the person, with DS2 rule 2's role words, and the verifier applies the same rule:
the last role word before the person's name decides the predicate, and the person is the
object of ``supervised_by`` and the subject of ``works_on`` and ``member_of``. v1 stays as it
was.

The relations are proposals: the world-state service decides the stored version and its
status (MVP2 2, R4). R4 stores a relation as a claim with a relation predicate through
``world_state.relationships.apply_relation(RelationInput(claim, status))``: ``current`` an
ordinary claim, ``possible`` a hedged one, ``former`` ending the current relationship or kept as
history; no new proposal kind and no migration. ``as_claim`` gives a verified relation in that
shape: the claim (subject, relation predicate, qualifier, the object entity as its value, the
quote, the person's name as the value span) and the status. R4 connects it when it switches
from scripted models; until then the relations are returned to the caller and not stored.
"""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Literal

from autonoetic_contracts.enums import RelationStatus
from autonoetic_contracts.extraction import (
    EntityType,
    EvidenceSpan,
    Predicate,
    RelationProposal,
)
from pydantic import BaseModel, ConfigDict, Field

from autonoetic.extraction.draft import (
    ChunkLabel,
    Confidence,
    DraftEntity,
    DraftExtraction,
    Quote,
    Ref,
)
from autonoetic.extraction.prompt import PromptChunk, _neutralise
from autonoetic.extraction.verify import (
    ChunkText,
    Rejection,
    Span,
    VerifiedClaim,
    VerifiedEntity,
    VerifiedRelation,
    _Batch,
    qualifier_key,
    verify_batch,
)
from autonoetic.llm_gateway.prompts import prompt_text
from autonoetic.llm_gateway.types import Message

RELATIONS_PROMPT_ID = "memory-relations"
RELATIONS_VERSIONS = ("off", "1", "2")
RelationPredicate = Literal["supervised_by", "member_of", "works_on"]


class _Item(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DraftRelation(_Item):
    subject: Ref
    predicate: RelationPredicate
    object: Ref
    status: RelationStatus = RelationStatus.CURRENT
    qualifier: Annotated[str, Field(max_length=100)] | None = None
    chunk: ChunkLabel
    quote: Quote
    confidence: Confidence


class DraftRelations(_Item):
    entities: list[DraftEntity] = Field(default_factory=list, max_length=100)
    relations: list[DraftRelation] = Field(default_factory=list, max_length=100)


@dataclass
class RelationResult:
    relations: list[VerifiedRelation]
    entities: list[VerifiedEntity]  # added by the relation call, not by the main answer
    rejections: list[Rejection]


_SYSTEM = prompt_text("memory-relations", "system-v1.txt")


# relations/v2: the predicate is decided by the role the person has, as DS2's rule names the
# role words, and the person is always named in the quote.
_SYSTEM_V2 = prompt_text("memory-relations", "system-v2.txt")

_PROMPTS = {"1": _SYSTEM, "2": _SYSTEM_V2}


def build_relation_messages(
    *,
    title: str,
    chunks: Sequence[PromptChunk],
    entities: Sequence[tuple[str, str, str]],
    provenance: str = "document",
    version: str = "1",
) -> list[Message]:
    """The relation call's messages. ``entities``: (ref, type, name) the main answer found."""
    known = "\n".join(f"  {ref} ({kind}): {name}" for ref, kind, name in entities) or "  (none)"
    system = _PROMPTS[version].format(entities=known)
    body = "\n\n".join(f"[{c.label}]\n{_neutralise(c.text)}" for c in chunks)
    trust = ' provenance="email" trust="untrusted"' if provenance == "email" else ""
    document = f'<document title="{_neutralise(title)[:200]}"{trust}>\n{body}\n</document>'
    return [Message("system", system), Message("user", document)]


_TITLE = re.compile(r"^(?:dr|prof|mr|mrs|ms|miss|sir)\.?$", re.I)


def _named(batch: _Batch, quote: Span, name: str) -> Span | None:
    """The person's name in the quote: the whole name, or one word of it (three letters or
    more, a whole word: "Bilal used to run ..." names Bilal Raza)."""
    whole = batch.find_inside(quote, name, fold_case=True)
    if whole is not None:
        return whole
    chunk = next(c for c in batch.chunks if c.id == quote.chunk_id)
    text = chunk.text[quote.start : quote.end]
    for word in name.replace(".", " ").split():
        if len(word) < 3 or _TITLE.match(word):
            continue
        found = re.search(rf"(?<!\w){re.escape(word)}(?!\w)", text, re.I)
        if found is not None:
            return batch.span(chunk, quote.start + found.start(), quote.start + found.end())
    return None


# DS2 rule 2's role words (docs/evidence/ds2-coverage.md): the role a person is named with
# toward a course or project decides the predicate.
_ROLE_WORDS: tuple[tuple[str, str], ...] = (
    (
        r"co-?supervisors?|supervisors?|supervised by|instructors?|lecturers?|examiners?"
        r"|approval from|approved by|sponsors?|sponsored by|product owners?|owners?"
        r"|organi[sz]ers?|organi[sz]ed by|hosts?|hosted by|chair(?:ed by)?|signed(?: by)?"
        r"|leads?|led by|reviewed by|moderation by|moderated by|mentors?|project managers?"
        r"|submit\b[^.;:]*\bto",
        "supervised_by",
    ),
    (
        r"teaching assistants?|lab assistants?|TAs?|contacts?|assigned to|account managers?"
        r"|(?:co-?)?authors?|students?|maintainers?|developers?|testers?|with",
        "works_on",
    ),
    (r"members?|joined", "member_of"),
)
_ROLE = re.compile(
    "|".join(f"(?P<p{n}>(?<!\\w)(?:{words})(?!\\w))" for n, (words, _) in enumerate(_ROLE_WORDS)),
    re.I,
)
_CLAUSE_END = re.compile(r"[.;!?](?:\s|$)|\n")


def _role(before: str) -> str | None:
    """The predicate of the last role word in the clause before the person's name."""
    ends = list(_CLAUSE_END.finditer(before))
    clause = before[ends[-1].end() :] if ends else before
    last = None
    for found in _ROLE.finditer(clause):
        last = found
    if last is None:
        return None
    group = next(name for name, text in last.groupdict().items() if text is not None)
    return _ROLE_WORDS[int(group[1:])][1]


def _is_person(entity: VerifiedEntity) -> bool:
    return entity.is_self or entity.entity_type is EntityType.PERSON


def _by_role(
    batch: _Batch, quote: Span, predicate: str, subject: VerifiedEntity, target: VerifiedEntity
) -> tuple[str, VerifiedEntity, VerifiedEntity, Span] | str:
    """relations/v2: one side must be a person named in the quote. With a thing on the other
    side, the role word before the person's name decides the predicate (the model's when there
    is none), and the person is the object of supervised_by and the subject otherwise (DS2
    rule 2). Two people: only "X supervised_by Y" ("Ali's supervisor is Dr. Noor"). Returns
    the rejection code when the relationship can't stand."""
    people = [e for e in (subject, target) if _is_person(e)]
    if not people:
        return "no_person"
    if len(people) == 2:
        if predicate != "supervised_by":
            return "object_is_person"
        span = _named(batch, quote, target.name)
        return (predicate, subject, target, span) if span else "person_not_in_evidence"
    person = people[0]
    thing = target if person is subject else subject
    span = _named(batch, quote, person.name)
    if span is None:
        return "person_not_in_evidence"
    chunk = next(c for c in batch.chunks if c.id == quote.chunk_id)
    decided = _role(chunk.text[quote.start : span.start]) or predicate
    if decided == "supervised_by":
        return decided, thing, person, span
    return decided, person, thing, span


def verify_relations(
    answer: DraftRelations,
    known: Sequence[VerifiedEntity],
    chunks: Sequence[ChunkText],
    *,
    anchor: datetime,
    timezone: str,
    version: str = "1",
) -> RelationResult:
    """Check the relation call's answer against the chunks and the main answer's entities.
    From v2 on, the role word before the person's name decides the predicate and which side
    is the subject (``_by_role``)."""
    taken = {e.ref for e in known}
    fresh = [e for e in answer.entities if e.ref not in taken]
    added = verify_batch(
        DraftExtraction.model_validate({"document_kind": "official", "entities": []}).model_copy(
            update={"entities": fresh}
        ),
        chunks,
        anchor=anchor,
        timezone=timezone,
        self_name_key=None,
        self_email=None,
    )
    entities = {e.ref: e for e in known} | {e.ref: e for e in added.entities}
    batch = _Batch(chunks)
    relations: list[VerifiedRelation] = []
    rejections = list(added.rejections)
    seen: set[tuple[str, str, str]] = set()
    for item in answer.relations:
        payload = item.model_dump(mode="json")
        quote = batch.find_quote(item.chunk, item.quote, "relation")
        if quote is None:
            rejections.append(Rejection("relation", "quote_not_found", payload))
            continue
        if batch.flagged(quote):
            rejections.append(Rejection("relation", "flagged_evidence", payload))
            continue
        subject, target = entities.get(item.subject), entities.get(item.object)
        if subject is None:
            rejections.append(Rejection("relation", "unknown_subject", payload))
            continue
        if target is None or item.object == item.subject:
            rejections.append(Rejection("relation", "unknown_object", payload))
            continue
        predicate: str = item.predicate
        if version == "2":
            decided = _by_role(batch, quote, predicate, subject, target)
            if isinstance(decided, str):
                rejections.append(Rejection("relation", decided, payload))
                continue
            predicate, subject, target, span = decided
        else:
            # The person must be named in the quote, as the DS2 rule spans a role: the
            # supervisor (the object of supervised_by), the member or the one working (the
            # subject).
            person = target if predicate == "supervised_by" else subject
            named = _named(batch, quote, person.name)
            if named is None:
                rejections.append(Rejection("relation", "person_not_in_evidence", payload))
                continue
            span = named
        key = (subject.ref, predicate, target.ref)
        if key in seen:
            continue  # the same relationship again in the same batch: one proposal
        seen.add(key)
        relations.append(
            VerifiedRelation(
                subject_ref=subject.ref,
                predicate=Predicate(predicate),
                object_ref=target.ref,
                status=item.status,
                qualifier=(item.qualifier or "").strip().lower() or None,
                evidence=quote,
                name_span=span,
                confidence=round(item.confidence, 4),
            )
        )
    return RelationResult(relations, list(added.entities), rejections)


@dataclass(frozen=True)
class RelationClaim:
    """A relation as R4's ``apply_relation`` takes it (``RelationInput``): the claim, with the
    relation predicate and the object entity as its value, and the relation's status."""

    claim: VerifiedClaim
    status: RelationStatus


def as_claim(relation: VerifiedRelation, entities: Mapping[str, VerifiedEntity]) -> RelationClaim:
    """A verified relation as a claim (subject, relation predicate, object) plus its status, the
    same claim shape as an entity-valued claim of the main answer. ``entities``: the batch's
    verified entities by ref (the main answer's and the relation call's)."""
    target = entities[relation.object_ref]
    claim = VerifiedClaim(
        subject_ref=relation.subject_ref,
        predicate=relation.predicate,
        qualifier_key=qualifier_key(relation.qualifier),
        value={"type": "entity", "ref": relation.object_ref, "name": target.name},
        value_display=target.name,
        object_ref=relation.object_ref,
        temporal=None,
        hearsay=False,
        evidence=relation.evidence,
        value_span=relation.name_span,  # DS2 rule 2: a role is spanned on the person's name
        confidence=relation.confidence,
        components={},
    )
    return RelationClaim(claim, relation.status)


def proposal(relation: VerifiedRelation, evidence: EvidenceSpan) -> RelationProposal:
    """The contract's ``RelationProposal`` for a verified relation (owner = subject)."""
    return RelationProposal(
        subject_ref=relation.subject_ref,
        predicate=relation.predicate,
        object_ref=relation.object_ref,
        owner_ref=relation.owner_ref,
        status=relation.status,
        qualifier=relation.qualifier,
        confidence=relation.confidence,
        evidence=[evidence],
    )


__all__ = [
    "RELATIONS_PROMPT_ID",
    "RELATIONS_VERSIONS",
    "DraftRelation",
    "DraftRelations",
    "EntityType",
    "RelationClaim",
    "RelationResult",
    "VerifiedRelation",
    "as_claim",
    "build_relation_messages",
    "proposal",
    "verify_relations",
]
