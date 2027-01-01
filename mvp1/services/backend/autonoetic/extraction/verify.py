"""Check the model's draft against the chunk text. **No fact without evidence.**

For every item the quote must be found in a chunk of the batch (exactly, or with whitespace,
quote marks and dashes normalised). Then:

* an entity's name must be inside its quote;
* a claim's value, date text or object name must be inside its quote, and its subject must be
  a verified entity;
* a commitment or goal only needs its quote; a due date or owner that cannot be checked is
  dropped rather than invented.

Anything that fails is rejected with a reason and kept for the audit trail. Offsets come from
the backend, never from the model. A claim, commitment or goal quoted from a chunk the
injection detector flagged, or from injected text it found inside a chunk, is rejected
(``flagged_evidence``): a flagged excerpt is never the only support for anything (SAFE-07).
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from uuid import UUID

from autonoetic_contracts.enums import RelationStatus
from autonoetic_contracts.extraction import (
    EntityType,
    Predicate,
    TemporalValue,
)

from autonoetic.commitments.owner import UNNAMED_OWNER_CONFIDENCE, owner_named
from autonoetic.extraction import dates
from autonoetic.extraction.draft import DocumentKind, DraftClaim, DraftExtraction

_FOLD = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-", " ": " "})
_TITLES = re.compile(r"^(?:dr|prof|mr|mrs|ms|miss|sir|madam)\.?\s+", re.I)
_STOP = {"the", "a", "an", "of", "for"}
HEARSAY_FACTOR = 0.9
# A commitment says what someone will do (G4). These first words say what someone did, needs or
# is: "asked the agency again", "need access", "be off sick on Monday" (DEV-02).
_NOT_INTENTION = re.compile(
    r"^\s*(?:asked|needed|needs?|wanted|wants|was|were|had|has|is|are|be off|been)\b", re.I
)


def not_an_intention(description: str) -> bool:
    return bool(_NOT_INTENTION.match(description))


# Who can own a commitment: a person, or an organization ("Brightline will send the export").
_OWNER_TYPES = frozenset({EntityType.PERSON, EntityType.ORGANIZATION})
DEFAULT_ENTITY_CONFIDENCE = 0.9
REPAIRED_EVIDENCE_FACTOR = 0.9  # the name was found without the model's quote


@dataclass(frozen=True)
class ChunkText:
    id: UUID
    label: str  # "C<ordinal>"
    text: str
    doc_start: int  # where the chunk starts in the canonical document text
    token_count: int
    flagged: bool = False  # the injection detector flagged it (SAFE-07)
    # Where the detector found injected text inside the chunk (``safety.injection``): a quote
    # that overlaps one is rejected like a quote from a flagged chunk.
    injected: tuple[tuple[int, int], ...] = ()


@dataclass(frozen=True)
class Span:
    chunk_id: UUID
    start: int  # within the chunk
    end: int
    doc_start: int
    doc_end: int
    text: str


@dataclass(frozen=True)
class VerifiedEntity:
    ref: str
    name: str
    entity_type: EntityType
    email: str | None
    is_self: bool
    span: Span
    confidence: float


@dataclass(frozen=True)
class VerifiedClaim:
    subject_ref: str
    predicate: Predicate
    qualifier_key: str | None
    value: dict[str, Any]  # {"type": "temporal" | "text" | "entity", ...}
    value_display: str
    object_ref: str | None
    temporal: TemporalValue | None
    hearsay: bool
    evidence: Span  # the quote
    value_span: Span  # the value, date or object name inside the quote (scored by E02)
    confidence: float
    components: dict[str, float]
    origin: str = "model"  # "deterministic": a pattern extractor's complement (REQ-4.7-01)


@dataclass(frozen=True)
class VerifiedCommitment:
    description: str
    owner_ref: str | None
    counterparty_ref: str | None
    due: TemporalValue | None
    evidence: Span
    confidence: float
    owner_confidence: float
    components: dict[str, float]
    status: str = "open"  # open, done or cancelled, as the text states it


@dataclass(frozen=True)
class VerifiedGoal:
    description: str
    owner_ref: str | None
    target: TemporalValue | None
    evidence: Span
    confidence: float


@dataclass(frozen=True)
class VerifiedRelation:
    """A relationship the relation call (``extraction.relations``, M11) proposed and the text
    supports. It belongs to its subject (REQ-4.8-07)."""

    subject_ref: str
    predicate: Predicate
    object_ref: str
    status: RelationStatus
    qualifier: str | None
    evidence: Span  # the quote
    name_span: Span  # the person's name inside the quote (the supervisor, member or worker)
    confidence: float

    @property
    def owner_ref(self) -> str:
        return self.subject_ref


@dataclass(frozen=True)
class Rejection:
    kind: str  # entity_mention | claim | commitment | goal | relation
    reason: str
    payload: dict[str, Any]


@dataclass
class BatchVerification:
    document_kind: DocumentKind
    entities: list[VerifiedEntity] = field(default_factory=list)
    claims: list[VerifiedClaim] = field(default_factory=list)
    commitments: list[VerifiedCommitment] = field(default_factory=list)
    goals: list[VerifiedGoal] = field(default_factory=list)
    rejections: list[Rejection] = field(default_factory=list)
    # relations/v1 (M11, AUTONOETIC_EXTRACTION_RELATIONS): the relation call's relations and
    # the entities only it added (the main answer's entities are above).
    relations: list[VerifiedRelation] = field(default_factory=list)
    relation_entities: list[VerifiedEntity] = field(default_factory=list)


# --- text matching --------------------------------------------------------------------------------


def _normalise(text: str, *, fold_case: bool) -> tuple[str, list[int]]:
    """Normalised text and, for each of its characters, the index in ``text``."""
    out: list[str] = []
    index: list[int] = []
    previous_space = False
    for i, char in enumerate(text.translate(_FOLD)):
        if char.isspace():
            if previous_space or not out:
                continue
            out.append(" ")
            index.append(i)
            previous_space = True
            continue
        previous_space = False
        lowered = char.lower() if fold_case else char
        out.append(lowered if len(lowered) == 1 else char)
        index.append(i)
    while out and out[-1] == " ":
        out.pop()
        index.pop()
    return "".join(out), index


def locate(needle: str, haystack: str, *, fold_case: bool = False) -> tuple[int, int] | None:
    """Where ``needle`` occurs in ``haystack`` (first match), as offsets into ``haystack``."""
    if not needle.strip():
        return None
    if not fold_case:
        start = haystack.find(needle)
        if start >= 0:
            return start, start + len(needle)
    norm_hay, index = _normalise(haystack, fold_case=fold_case)
    norm_needle, _ = _normalise(needle, fold_case=fold_case)
    if not norm_needle:
        return None
    found = norm_hay.find(norm_needle)
    if found < 0:
        return None
    return index[found], index[found + len(norm_needle) - 1] + 1


def name_key(name: str) -> str:
    text = _TITLES.sub("", name.translate(_FOLD).strip())
    return " ".join(re.sub(r"[^\w\s@.-]", " ", text.casefold()).split())


def qualifier_key(qualifier: str | None) -> str | None:
    if not qualifier:
        return None
    words = [w for w in re.sub(r"[^\w\s-]", " ", qualifier.casefold()).split() if w not in _STOP]
    return " ".join(words)[:100] or None


class _Batch:
    def __init__(self, chunks: Sequence[ChunkText]) -> None:
        self.chunks = list(chunks)
        self.by_label = {c.label: c for c in chunks}
        # Identical quotes given for separate items of one kind map to successive occurrences.
        self._used: dict[tuple[str, str], set[tuple[UUID, int]]] = {}

    def flagged(self, span: Span) -> bool:
        """A flagged chunk, or injected text inside a chunk, is never the only support for a
        claim, commitment or goal."""
        return any(
            c.flagged or any(span.start < end and start < span.end for start, end in c.injected)
            for c in self.chunks
            if c.id == span.chunk_id
        )

    def span(self, chunk: ChunkText, start: int, end: int) -> Span:
        return Span(
            chunk.id,
            start,
            end,
            chunk.doc_start + start,
            chunk.doc_start + end,
            chunk.text[start:end],
        )

    def _occurrences(self, quote: str, chunk: ChunkText) -> list[tuple[int, int]]:
        found: list[tuple[int, int]] = []
        start = chunk.text.find(quote)
        while start >= 0 and quote:
            found.append((start, start + len(quote)))
            start = chunk.text.find(quote, start + 1)
        if not found:
            loose = locate(quote, chunk.text)
            found = [loose] if loose else []
        return found

    def find_quote(self, label: str, quote: str, kind: str = "") -> Span | None:
        named = self.by_label.get(label)
        order = [named] if named else []
        order += [c for c in self.chunks if c is not named]
        used = self._used.setdefault((kind, quote), set())
        hits: list[tuple[ChunkText, tuple[int, int]]] = []
        for chunk in order:
            occurrences = self._occurrences(quote, chunk)
            if not occurrences:
                continue
            if chunk is named or not named:
                hits = [(chunk, o) for o in occurrences]
                break
            hits.extend((chunk, o) for o in occurrences)
            if len(hits) > 1:
                return None  # a wrong label is fixed only if the quote is unambiguous
        if not hits:
            return None
        chunk, (start, end) = next(((c, o) for c, o in hits if (c.id, o[0]) not in used), hits[0])
        used.add((chunk.id, start))
        return self.span(chunk, start, end)

    def find_name(self, label: str, name: str) -> Span | None:
        """The name itself in the named chunk, else in the batch's other chunks (first
        occurrence): evidence for an entity whose quote was wrong but whose name is stated."""
        named = self.by_label.get(label)
        order = [named] if named else []
        order += [c for c in self.chunks if c is not named]
        for chunk in order:
            found = locate(name, chunk.text, fold_case=True)
            if found is not None:
                return self.span(chunk, found[0], found[1])
        return None

    def find_inside(self, quote: Span, needle: str, *, fold_case: bool) -> Span | None:
        chunk = next(c for c in self.chunks if c.id == quote.chunk_id)
        found = locate(needle, chunk.text[quote.start : quote.end], fold_case=fold_case)
        if found is None:
            return None
        return self.span(chunk, quote.start + found[0], quote.start + found[1])


# --- verification ---------------------------------------------------------------------------------

# Predicates about a project: a subject the model names by a code ("BLP status: ...") that the
# quote states is that project.
_PROJECT_PREDICATES = frozenset(
    {
        Predicate.PROJECT_STATUS,
        Predicate.MILESTONE_STATUS,
        Predicate.PROJECT_TITLE,
        Predicate.COURSE_CODE,
    }
)
# Predicates whose value is a person or organization (``object``).
_OBJECT_PREDICATES = frozenset({Predicate.SUPERVISED_BY, Predicate.MEMBER_OF})
_PARTY_TYPES = (EntityType.PERSON, EntityType.ORGANIZATION)


def _subject_ref(
    claim: DraftClaim,
    quote: Span,
    entities: dict[str, VerifiedEntity],
    batch: "_Batch",
    result: "BatchVerification",
) -> str | None:
    """The claim's subject: its ref, or an entity it names exactly, or (for a project
    predicate) the project its quote names by that code. ``None`` when none applies."""
    if claim.subject in entities:
        return claim.subject
    key = claim.subject.strip().lower()
    by_name = [ref for ref, e in entities.items() if e.name.strip().lower() == key]
    if len(by_name) == 1:
        return by_name[0]
    if claim.predicate in _PROJECT_PREDICATES and len(key) >= 2:
        span = batch.find_inside(quote, claim.subject, fold_case=True)
        if span is not None:
            entity = VerifiedEntity(
                claim.subject,
                span.text,
                EntityType.PROJECT,
                None,
                False,
                span,
                DEFAULT_ENTITY_CONFIDENCE * REPAIRED_EVIDENCE_FACTOR,
            )
            entities[claim.subject] = entity
            result.entities.append(entity)
            return claim.subject
    return None


def _object_in_quote(
    quote: Span, subject: str, entities: dict[str, VerifiedEntity], batch: "_Batch"
) -> tuple[str, Span] | None:
    """The one person or organization other than the subject that the quote names."""
    named = []
    for ref, entity in entities.items():
        if ref == subject or entity.entity_type not in _PARTY_TYPES:
            continue
        span = batch.find_inside(quote, entity.name, fold_case=True)
        if span is not None:
            named.append((ref, span))
    return named[0] if len(named) == 1 else None


def verify_batch(
    draft: DraftExtraction,
    chunks: Sequence[ChunkText],
    *,
    anchor: datetime,
    timezone: str,
    self_name_key: str | None,
    self_email: str | None,
) -> BatchVerification:
    batch = _Batch(chunks)
    result = BatchVerification(draft.document_kind)

    entities: dict[str, VerifiedEntity] = {}
    for item in draft.entities:
        payload = item.model_dump(mode="json")
        quote = batch.find_quote(item.chunk, item.quote, "entity")
        name = batch.find_inside(quote, item.name, fold_case=True) if quote is not None else None
        confidence = DEFAULT_ENTITY_CONFIDENCE
        if name is None:
            # A wrong or shortened quote ("Present: ... Ali Khan") must not drop an entity
            # whose name the document states: its evidence becomes the name where it appears.
            # Without this, every claim about it is lost as unknown_subject.
            name = batch.find_name(item.chunk, item.name) if item.name.strip() else None
            confidence = DEFAULT_ENTITY_CONFIDENCE * REPAIRED_EVIDENCE_FACTOR
        if name is None:
            reason = "quote_not_found" if quote is None else "name_not_in_evidence"
            result.rejections.append(Rejection("entity_mention", reason, payload))
            continue
        if item.ref in entities:
            result.rejections.append(Rejection("entity_mention", "duplicate_ref", payload))
            continue
        email = item.email.strip().casefold() if item.email else None
        is_self = item.is_self or (
            self_name_key is not None and name_key(item.name) == self_name_key
        )
        if self_email and email == self_email.casefold():
            is_self = True
        entities[item.ref] = VerifiedEntity(
            item.ref, item.name.strip(), item.type, email, is_self, name, confidence
        )
    result.entities = list(entities.values())

    for claim in draft.claims:
        payload = claim.model_dump(mode="json")
        quote = batch.find_quote(claim.chunk, claim.quote, "claim")
        if quote is None:
            result.rejections.append(Rejection("claim", "quote_not_found", payload))
            continue
        if batch.flagged(quote):
            result.rejections.append(Rejection("claim", "flagged_evidence", payload))
            continue
        subject = _subject_ref(claim, quote, entities, batch, result)
        if subject is None:
            result.rejections.append(Rejection("claim", "unknown_subject", payload))
            continue
        components: dict[str, float] = {"model": claim.confidence, "span": 1.0}
        value: dict[str, Any]
        temporal: TemporalValue | None = None
        object_ref: str | None = None
        if claim.date_text:
            span = batch.find_inside(quote, claim.date_text, fold_case=False)
            if span is None:
                result.rejections.append(Rejection("claim", "date_not_in_evidence", payload))
                continue
            resolved = dates.resolve(span.text, claim.date_iso, anchor=anchor, timezone=timezone)
            if resolved is not None:
                temporal = resolved.temporal
                components["date"] = resolved.factor
                value = {
                    "type": "temporal",
                    "precision": temporal.precision.value,
                    "value": temporal.value.isoformat() if temporal.value else None,
                    "text": span.text,
                    "method": resolved.method,
                }
            else:
                value = {"type": "text", "text": span.text}
            display = span.text
        elif claim.object is not None or (
            claim.predicate in _OBJECT_PREDICATES and not claim.value
        ):
            target = entities.get(claim.object) if claim.object else None
            span = batch.find_inside(quote, target.name, fold_case=True) if target else None
            found_ref = claim.object
            if span is None:
                # A missing or wrong object: the quote may name exactly one other party.
                repaired = _object_in_quote(quote, subject, entities, batch)
                if repaired is None:
                    reason = "object_not_in_evidence" if claim.object else "no_value"
                    result.rejections.append(Rejection("claim", reason, payload))
                    continue
                found_ref, span = repaired
                target = entities[found_ref]
                components["object"] = REPAIRED_EVIDENCE_FACTOR
            if target is None or found_ref is None:  # unreachable: a span implies a target
                result.rejections.append(Rejection("claim", "object_not_in_evidence", payload))
                continue
            object_ref = found_ref
            value = {"type": "entity", "ref": found_ref, "name": target.name}
            display = target.name
        elif claim.value:
            span = batch.find_inside(quote, claim.value, fold_case=False)
            if span is None:
                result.rejections.append(Rejection("claim", "value_not_in_evidence", payload))
                continue
            value = {"type": "text", "text": span.text}
            display = span.text
        else:
            result.rejections.append(Rejection("claim", "no_value", payload))
            continue
        if claim.hearsay:
            components["hearsay"] = HEARSAY_FACTOR
        confidence = claim.confidence * components.get("date", 1.0) * components.get("hearsay", 1.0)
        result.claims.append(
            VerifiedClaim(
                subject_ref=subject,
                predicate=claim.predicate,
                qualifier_key=qualifier_key(claim.qualifier),
                value=value,
                value_display=display,
                object_ref=object_ref,
                temporal=temporal,
                hearsay=claim.hearsay,
                evidence=quote,
                value_span=span,
                confidence=round(confidence, 4),
                components=components,
                origin=claim.origin,
            )
        )

    for commitment in draft.commitments:
        payload = commitment.model_dump(mode="json")
        if not_an_intention(commitment.description):
            result.rejections.append(Rejection("commitment", "not_an_intention", payload))
            continue
        quote = batch.find_quote(commitment.chunk, commitment.quote, "commitment")
        if quote is None:
            result.rejections.append(Rejection("commitment", "quote_not_found", payload))
            continue
        if batch.flagged(quote):
            result.rejections.append(Rejection("commitment", "flagged_evidence", payload))
            continue
        components = {"model": commitment.confidence, "span": 1.0}
        owner = commitment.owner if commitment.owner in entities else None
        if owner and entities[owner].entity_type not in _OWNER_TYPES:
            # "Book Seminar Room B": the room is the object, not the owner (G4).
            owner = None
        owner_confidence = commitment.owner_confidence if owner else 0.0
        if owner and not owner_named(quote.text, entities[owner].name):
            # The words name nobody ("Someone should...", "We'll..."): keep the model's owner as
            # a proposal, never as the owner (G4; REQ-4.12-08).
            owner_confidence = min(owner_confidence, UNNAMED_OWNER_CONFIDENCE)
            components["owner_unnamed"] = 1.0
        counterparty = commitment.counterparty if commitment.counterparty in entities else None
        due: TemporalValue | None = None
        if commitment.due_text:
            span = batch.find_inside(quote, commitment.due_text, fold_case=False)
            resolved = (
                dates.resolve(span.text, commitment.due_iso, anchor=anchor, timezone=timezone)
                if span
                else None
            )
            if resolved is not None:
                due = resolved.temporal
                components["date"] = resolved.factor
            else:
                components["date"] = 0.0  # stated but unreadable: no due date is kept
        confidence = commitment.confidence * (components.get("date") or 1.0)
        result.commitments.append(
            VerifiedCommitment(
                commitment.description.strip(),
                owner,
                counterparty,
                due,
                quote,
                round(confidence, 4),
                owner_confidence,
                components,
                commitment.status,
            )
        )

    for goal in draft.goals:
        payload = goal.model_dump(mode="json")
        quote = batch.find_quote(goal.chunk, goal.quote, "goal")
        if quote is None:
            result.rejections.append(Rejection("goal", "quote_not_found", payload))
            continue
        if batch.flagged(quote):
            result.rejections.append(Rejection("goal", "flagged_evidence", payload))
            continue
        goal_target = None
        if goal.target_text:
            span = batch.find_inside(quote, goal.target_text, fold_case=False)
            resolved = (
                dates.resolve(span.text, goal.target_iso, anchor=anchor, timezone=timezone)
                if span
                else None
            )
            goal_target = resolved.temporal if resolved else None
        result.goals.append(
            VerifiedGoal(
                goal.description.strip(),
                goal.owner if goal.owner in entities else None,
                goal_target,
                quote,
                goal.confidence,
            )
        )
    return result
