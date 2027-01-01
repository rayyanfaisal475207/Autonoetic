"""Everything the assistant remembers, as one list (R5; REQ-4.11-01).

Five kinds, each read from where it is kept:

* ``fact``: a fact's current version the user's answers may use (``fact_version_eligible``),
  stated about a person, course, project or anything else;
* ``preference``: a fact of information type ``preference``, and what the user stated when
  correcting an observation (``behaviour_preferences``, which takes precedence over it);
* ``interest``: a fact or an observation held as a possible interest (retention tier
  ``possible_interest``: kept for a while, never acted on until it is confirmed);
* ``observation``: a pattern seen in the user's activity, not expired and not suppressed;
* ``document_summary``: per document, how many of the facts and commitments above came from it.
  The line is counted, not written by a model, so it never states what the document does not.

Filters: ``kind``; ``source_id`` (what came from that source: a fact or commitment through its
supporting evidence, a document through its own source; an observation comes from the user's
activity, and a preference the user stated from no source, so a source filter leaves them out);
``since`` and ``until`` (when it was observed or last reinforced, or when the document was added).
Newest first. Only the user's own rows are read (RLS), under their tenant.
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from autonoetic.behaviour import service as behaviour
from autonoetic.db.models import BehaviourObservationRow

ItemKind = Literal["fact", "preference", "interest", "observation", "document_summary"]
KINDS: tuple[ItemKind, ...] = ("fact", "preference", "interest", "observation", "document_summary")
LIMIT = 500


@dataclass(frozen=True)
class SourceRef:
    source_id: UUID
    name: str
    source_type: str


@dataclass(frozen=True)
class MemoryItem:
    kind: ItemKind
    id: UUID
    text: str
    at: datetime
    info_type: str | None = None
    fact_id: UUID | None = None  # a fact's ID, to open its history
    document_id: UUID | None = None  # a document summary's document
    sources: tuple[SourceRef, ...] = field(default_factory=tuple)


def _sources(session: Session) -> dict[UUID, SourceRef]:
    return {
        r[0]: SourceRef(r[0], r[1], r[2])
        for r in session.execute(text("SELECT id, display_name, source_type FROM sources"))
    }


_FACTS = text(
    "SELECT f.id, v.id, e.display_name, coalesce(f.qualifier_key, ''), f.predicate,"
    " coalesce(v.value_display, ''), v.info_type, v.retention_tier, v.evidence_time,"
    " retrieval_sources('fact_version', v.id)"
    " FROM facts f JOIN fact_versions v ON v.id = f.current_version_id"
    " JOIN entities e ON e.id = entity_canonical_id(f.subject_entity_id)"
    " WHERE retrieval_eligible('fact_version', v.id, 'chat', false, :now)"
    " ORDER BY v.evidence_time DESC, f.id LIMIT :limit"
)


def _fact_kind(info_type: str, tier: str) -> ItemKind:
    if tier == "possible_interest":
        return "interest"
    return "preference" if info_type == "preference" else "fact"


def _facts(session: Session, now: datetime, sources: dict[UUID, SourceRef]) -> list[MemoryItem]:
    out = []
    rows = session.execute(_FACTS, {"now": now, "limit": LIMIT}).all()
    for (
        fact_id,
        version_id,
        subject,
        qualifier,
        predicate,
        value,
        info_type,
        tier,
        at,
        found,
    ) in rows:
        about = " ".join(p for p in (subject, qualifier, predicate.replace("_", " ")) if p)
        out.append(
            MemoryItem(
                kind=_fact_kind(info_type, tier),
                id=version_id,
                text=f"{about}: {value}",
                at=at,
                info_type=info_type,
                fact_id=fact_id,
                sources=tuple(sources[s] for s in found or () if s in sources),
            )
        )
    return out


def _value_text(value: dict[str, Any]) -> str:
    return ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in sorted(value.items()))


def _behaviour(session: Session) -> list[MemoryItem]:
    out = []
    rows = session.scalars(
        select(BehaviourObservationRow)
        .where(BehaviourObservationRow.status != "expired")
        .order_by(BehaviourObservationRow.last_reinforced_at.desc(), BehaviourObservationRow.id)
        .limit(LIMIT)
    )
    for row in rows:
        if behaviour.suppression_of(session, row) is not None:
            continue
        out.append(
            MemoryItem(
                kind="interest" if row.retention_tier == "possible_interest" else "observation",
                id=row.id,
                text=row.display_text,
                at=row.last_reinforced_at,
                info_type="observation",
            )
        )
    for pref in behaviour.preferences(session):
        kind = pref.observation_type.replace("_", " ")
        out.append(
            MemoryItem(
                kind="preference",
                id=pref.id,
                text=f"You said, about {kind}: {_value_text(dict(pref.value))}",
                at=pref.updated_at,
                info_type="preference",
            )
        )
    return out


_DOCUMENTS = text(
    "SELECT i.id, i.title, i.source_id, i.first_seen_at,"
    " (SELECT count(DISTINCT f.id) FROM facts f JOIN fact_version_evidence fe"
    "  ON fe.fact_version_id = f.current_version_id JOIN evidence e ON e.id = fe.evidence_id"
    "  WHERE e.source_item_id = i.id AND fe.role = 'supports'"
    "  AND retrieval_eligible('fact_version', f.current_version_id, 'chat', false, :now)),"
    " (SELECT count(DISTINCT c.id) FROM commitments c JOIN commitment_evidence ce"
    "  ON ce.commitment_id = c.id JOIN evidence e ON e.id = ce.evidence_id"
    "  WHERE e.source_item_id = i.id AND ce.role = 'supports'"
    "  AND commitment_eligible(c.id, 'chat', false))"
    " FROM source_items i WHERE i.status = 'active' AND source_eligible(i.source_id, 'chat')"
    " ORDER BY i.first_seen_at DESC, i.id LIMIT :limit"
)


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def _documents(session: Session, now: datetime, sources: dict[UUID, SourceRef]) -> list[MemoryItem]:
    out = []
    for item_id, title, source_id, added, facts, commitments in session.execute(
        _DOCUMENTS, {"now": now, "limit": LIMIT}
    ):
        if not facts and not commitments:
            continue  # nothing remembered from it
        parts = [_plural(facts, "fact")] if facts else []
        if commitments:
            parts.append(_plural(commitments, "commitment"))
        out.append(
            MemoryItem(
                kind="document_summary",
                id=item_id,
                text=f"'{title}': {' and '.join(parts)} remembered from it",
                at=added,
                document_id=item_id,
                sources=(sources[source_id],) if source_id in sources else (),
            )
        )
    return out


def memory_items(
    session: Session,
    *,
    now: datetime,
    kinds: frozenset[str] = frozenset(KINDS),
    source_id: UUID | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
) -> list[MemoryItem]:
    sources = _sources(session)
    found: list[MemoryItem] = []
    if kinds & {"fact", "preference", "interest"}:
        found += _facts(session, now, sources)
    if kinds & {"observation", "interest", "preference"}:
        found += _behaviour(session)
    if "document_summary" in kinds:
        found += _documents(session, now, sources)
    out = [
        item
        for item in found
        if item.kind in kinds
        and (source_id is None or any(s.source_id == source_id for s in item.sources))
        and (since is None or item.at >= since)
        and (until is None or item.at < until)
    ]
    out.sort(key=lambda i: (i.at, str(i.id)), reverse=True)
    return out[:LIMIT]
