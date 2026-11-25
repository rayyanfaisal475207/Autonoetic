"""Check the model's draft against the chunk text. **No fact without evidence.**

For every item the quote must be found in a chunk of the batch (exactly, or with whitespace,
quote marks and dashes normalised). Then:

* an entity's name must be inside its quote;
* a claim's value, date text or object name must be inside its quote, and its subject must be
  a verified entity;
* a commitment or goal only needs its quote; a due date or owner that cannot be checked is
  dropped rather than invented.

Anything that fails is rejected with a reason and kept for the audit trail. Offsets come from
the backend, never from the model.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from uuid import UUID

from autonoetic_contracts.extraction import (
    EntityType,
    Predicate,
    TemporalValue,
)

from autonoetic.extraction import dates
from autonoetic.extraction.draft import DocumentKind, DraftExtraction

_FOLD = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-", " ": " "})
_TITLES = re.compile(r"^(?:dr|prof|mr|mrs|ms|miss|sir|madam)\.?\s+", re.I)
_STOP = {"the", "a", "an", "of", "for"}
HEARSAY_FACTOR = 0.9
DEFAULT_ENTITY_CONFIDENCE = 0.9


@dataclass(frozen=True)
class ChunkText:
    id: UUID
    label: str  # "C<ordinal>"
    text: str
    doc_start: int  # where the chunk starts in the canonical document text
    token_count: int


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


@dataclass(frozen=True)
class VerifiedGoal:
    description: str
    owner_ref: str | None
    target: TemporalValue | None
    evidence: Span
    confidence: float


@dataclass(frozen=True)
class Rejection:
    kind: str  # entity_mention | claim | commitment | goal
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

    def find_inside(self, quote: Span, needle: str, *, fold_case: bool) -> Span | None:
        chunk = next(c for c in self.chunks if c.id == quote.chunk_id)
        found = locate(needle, chunk.text[quote.start : quote.end], fold_case=fold_case)
        if found is None:
            return None
        return self.span(chunk, quote.start + found[0], quote.start + found[1])


# --- verification ---------------------------------------------------------------------------------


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
        if quote is None:
            result.rejections.append(Rejection("entity_mention", "quote_not_found", payload))
            continue
        name = batch.find_inside(quote, item.name, fold_case=True)
        if name is None:
            result.rejections.append(Rejection("entity_mention", "name_not_in_evidence", payload))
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
            item.ref, item.name.strip(), item.type, email, is_self, name, DEFAULT_ENTITY_CONFIDENCE
        )
    result.entities = list(entities.values())

    for claim in draft.claims:
        payload = claim.model_dump(mode="json")
        quote = batch.find_quote(claim.chunk, claim.quote, "claim")
        if quote is None:
            result.rejections.append(Rejection("claim", "quote_not_found", payload))
            continue
        if claim.subject not in entities:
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
        elif claim.object is not None:
            target = entities.get(claim.object)
            span = batch.find_inside(quote, target.name, fold_case=True) if target else None
            if target is None or span is None:
                result.rejections.append(Rejection("claim", "object_not_in_evidence", payload))
                continue
            object_ref = claim.object
            value = {"type": "entity", "ref": claim.object, "name": target.name}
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
                subject_ref=claim.subject,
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
            )
        )

    for commitment in draft.commitments:
        payload = commitment.model_dump(mode="json")
        quote = batch.find_quote(commitment.chunk, commitment.quote, "commitment")
        if quote is None:
            result.rejections.append(Rejection("commitment", "quote_not_found", payload))
            continue
        components = {"model": commitment.confidence, "span": 1.0}
        owner = commitment.owner if commitment.owner in entities else None
        owner_confidence = commitment.owner_confidence if owner else 0.0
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
            )
        )

    for goal in draft.goals:
        payload = goal.model_dump(mode="json")
        quote = batch.find_quote(goal.chunk, goal.quote, "goal")
        if quote is None:
            result.rejections.append(Rejection("goal", "quote_not_found", payload))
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
