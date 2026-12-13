"""The graph as PostgreSQL says it should be (MVP2 3; mvp2/README.md §7.4; ADR 006).

PostgreSQL is the only truth, so the graph is a function of canonical rows. This module reads
them, in a tenant transaction (RLS), and returns node and edge specifications: the projector
writes them to Neo4j, reconciliation compares Neo4j with them, and the PostgreSQL fallback
traversal walks them when Neo4j is off or down. One reader for all three keeps the incremental
graph, a full rebuild and the fallback identical by construction.

**Nodes** (only live rows; IDs and enum properties only, never names or content):

* Person, Organization, Project, Topic: ``entities`` with ``status = 'active'`` (a merged
  entity is not a node: its edges move to the entity it was merged into); ``row_version``.
* Event: ``calendar_events`` whose source item is active; ``row_version``.
* Document: active ``source_items`` other than calendar events; ``row_version``.
* Commitment: ``commitments`` not rejected by the user; ``row_version``.

**Edges** (endpoints followed through ``entity_redirects``; both endpoints must be nodes):

* WORKS_ON, MEMBER_OF, SUPERVISES: one edge per ``relationships`` **version**, its row ID as
  canonical ID (``works_on`` and ``member_of`` from subject to object; ``supervised_by``
  becomes object SUPERVISES subject). ``claim_status`` is the version's ``rel_status`` while it
  is the latest version, else ``superseded`` (kept for history, not followed by default);
  ``row_version`` 1 while latest, 2 once superseded.
* ATTENDS, ORGANIZES: a person's alias observed on a calendar event's item with that role.
* MENTIONS (ABOUT_TOPIC for a topic): a document that is evidence for a current or historical
  fact about the entity (as subject or value), or on which the entity's alias was observed.
* EVIDENCED_BY: a commitment and the documents of its evidence.
* OWES: the owner OWES the commitment, and the commitment OWES its counterparty.

Derived edges (all but the relationship versions) have a deterministic ID, a UUID5 of their
type and endpoints, and ``row_version`` 1. The user's own entity is a node and keeps its
relationships and commitments, but is not linked by MENTIONS, ABOUT_TOPIC, ATTENDS or
ORGANIZES: it would join every document and event within two hops.

Not projected yet, for want of canonical rows: Course (no entity type), HAS_DEADLINE and
SUPERSEDES between nodes (relationship history is carried by superseded edges instead).
"""

import contextlib
import hashlib
import json
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID, uuid5

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from autonoetic.db.models import (
    CalendarEvent,
    Commitment,
    CommitmentEvidence,
    Entity,
    EntityAlias,
    EntityRedirect,
    Evidence,
    Fact,
    FactVersion,
    FactVersionEvidence,
    Relationship,
    SourceItem,
)
from autonoetic.projection.graph.model import CURRENT, NodeLabel, PropertyValue, RelType

ENTITY_LABEL = {
    "person": NodeLabel.PERSON,
    "organization": NodeLabel.ORGANIZATION,
    "project": NodeLabel.PROJECT,
    "topic": NodeLabel.TOPIC,
}
CALENDAR_ITEM = "calendar_event"
REL_TYPE = {
    "works_on": RelType.WORKS_ON,
    "member_of": RelType.MEMBER_OF,
    "supervised_by": RelType.SUPERVISES,
}
REVERSED = frozenset({"supervised_by"})  # "X supervised_by Y" is Y SUPERVISES X
SUPERSEDED = "superseded"
EVENT_ROLES = {"attendee": RelType.ATTENDS, "organizer": RelType.ORGANIZES}
# Derived edge IDs: UUID5 of type and endpoints in this namespace (fixed forever: changing it
# would orphan every derived edge until the next reconciliation).
EDGE_NAMESPACE = UUID("6f1b2a4e-3c7d-5e8f-9a0b-1c2d3e4f5a6b")
REDIRECT_DEPTH = 32

# ("node" | "edge", label or relationship type, canonical ID): the projection_status key.
ItemKey = tuple[str, str, UUID]


def _fingerprint(parts: list[Any]) -> str:
    return hashlib.sha256(
        json.dumps(parts, sort_keys=True, separators=(",", ":"), default=str).encode()
    ).hexdigest()


@dataclass(frozen=True)
class NodeSpec:
    label: NodeLabel
    canonical_id: UUID
    row_version: int
    claim_status: str = CURRENT
    properties: dict[str, PropertyValue] = field(default_factory=dict)

    @property
    def key(self) -> ItemKey:
        return ("node", self.label.value, self.canonical_id)

    @property
    def fingerprint(self) -> str:
        return _fingerprint(
            ["node", self.label.value, self.row_version, self.claim_status, self.properties]
        )


@dataclass(frozen=True)
class EdgeSpec:
    rel_type: RelType
    canonical_id: UUID
    source: tuple[NodeLabel, UUID]
    target: tuple[NodeLabel, UUID]
    row_version: int = 1
    claim_status: str = CURRENT
    properties: dict[str, PropertyValue] = field(default_factory=dict)

    @property
    def key(self) -> ItemKey:
        return ("edge", self.rel_type.value, self.canonical_id)

    @property
    def endpoint_keys(self) -> tuple[ItemKey, ItemKey]:
        return (
            ("node", self.source[0].value, self.source[1]),
            ("node", self.target[0].value, self.target[1]),
        )

    @property
    def fingerprint(self) -> str:
        return _fingerprint(
            [
                "edge",
                self.rel_type.value,
                self.row_version,
                self.claim_status,
                [self.source[0].value, str(self.source[1])],
                [self.target[0].value, str(self.target[1])],
                self.properties,
            ]
        )


@dataclass(frozen=True)
class CanonicalGraph:
    nodes: dict[ItemKey, NodeSpec]
    edges: dict[ItemKey, EdgeSpec]

    @property
    def keys(self) -> set[ItemKey]:
        return set(self.nodes) | set(self.edges)

    def spec(self, key: ItemKey) -> NodeSpec | EdgeSpec | None:
        return self.nodes.get(key) or self.edges.get(key)


def derived_edge_id(rel_type: RelType, source: UUID, target: UUID) -> UUID:
    return uuid5(EDGE_NAMESPACE, f"{rel_type.value}:{source}:{target}")


@dataclass
class _Entities:
    """Active entities of a projected type and the redirect map, for one user."""

    label: dict[UUID, NodeLabel]
    version: dict[UUID, int]
    is_self: set[UUID]
    redirect: dict[UUID, UUID]

    def canonical(self, entity_id: UUID | None) -> UUID | None:
        current, depth = entity_id, 0
        while current is not None and current in self.redirect and depth < REDIRECT_DEPTH:
            current, depth = self.redirect[current], depth + 1
        return current if current in self.label else None

    def members(self, ids: Iterable[UUID]) -> set[UUID]:
        """The entities and every entity merged into them (reads follow redirects)."""
        wanted = set(ids)
        return {e for e in set(self.redirect) | set(self.label) if self.canonical(e) in wanted}

    def node(self, entity_id: UUID) -> NodeSpec:
        label = self.label[entity_id]
        return NodeSpec(label, entity_id, self.version[entity_id], CURRENT, {"kind": label.lower()})


def _entities(session: Session) -> _Entities:
    rows = session.execute(
        select(Entity.id, Entity.entity_type, Entity.row_version, Entity.is_self).where(
            Entity.status == "active", Entity.entity_type.in_(list(ENTITY_LABEL))
        )
    ).all()
    redirects = session.execute(select(EntityRedirect.from_entity_id, EntityRedirect.to_entity_id))
    return _Entities(
        label={r.id: ENTITY_LABEL[r.entity_type] for r in rows},
        version={r.id: r.row_version for r in rows},
        is_self={r.id for r in rows if r.is_self},
        redirect={r.from_entity_id: r.to_entity_id for r in redirects},
    )


def _event_nodes(session: Session, ids: set[UUID] | None) -> dict[UUID, NodeSpec]:
    query = (
        select(CalendarEvent.id, CalendarEvent.status, CalendarEvent.row_version)
        .join(SourceItem, SourceItem.id == CalendarEvent.source_item_id)
        .where(SourceItem.status == "active")
    )
    if ids is not None:
        query = query.where(CalendarEvent.id.in_(ids))
    return {
        r.id: NodeSpec(NodeLabel.EVENT, r.id, r.row_version, CURRENT, {"status": r.status})
        for r in session.execute(query)
    }


def _document_nodes(session: Session, ids: set[UUID] | None) -> dict[UUID, NodeSpec]:
    query = select(SourceItem.id, SourceItem.item_kind, SourceItem.row_version).where(
        SourceItem.status == "active", SourceItem.item_kind != CALENDAR_ITEM
    )
    if ids is not None:
        query = query.where(SourceItem.id.in_(ids))
    return {
        r.id: NodeSpec(NodeLabel.DOCUMENT, r.id, r.row_version, CURRENT, {"kind": r.item_kind})
        for r in session.execute(query)
    }


def _commitment_nodes(session: Session, ids: set[UUID] | None) -> dict[UUID, NodeSpec]:
    query = select(Commitment.id, Commitment.status, Commitment.row_version).where(
        Commitment.confirmation != "rejected"
    )
    if ids is not None:
        query = query.where(Commitment.id.in_(ids))
    return {
        r.id: NodeSpec(NodeLabel.COMMITMENT, r.id, r.row_version, CURRENT, {"status": r.status})
        for r in session.execute(query)
    }


def _relationship_edges(
    session: Session, entities: _Entities, focus: set[UUID] | None
) -> list[EdgeSpec]:
    query = select(Relationship)
    if focus is not None:
        members = list(entities.members(focus))
        query = query.where(
            or_(
                Relationship.subject_entity_id.in_(members),
                Relationship.object_entity_id.in_(members),
            )
        )
    edges = []
    for row in session.scalars(query):
        subject = entities.canonical(row.subject_entity_id)
        obj = entities.canonical(row.object_entity_id)
        if subject is None or obj is None or subject == obj or row.predicate not in REL_TYPE:
            continue
        src, dst = (obj, subject) if row.predicate in REVERSED else (subject, obj)
        edges.append(
            EdgeSpec(
                REL_TYPE[row.predicate],
                row.id,
                (entities.label[src], src),
                (entities.label[dst], dst),
                1 if row.is_latest else 2,
                row.rel_status if row.is_latest else SUPERSEDED,
                {"predicate": row.predicate, "version_no": row.version_no},
            )
        )
    return edges


def _event_edges(session: Session, entities: _Entities, focus: set[UUID] | None) -> list[EdgeSpec]:
    query = (
        select(EntityAlias.entity_id, EntityAlias.role, CalendarEvent.id)
        .join(CalendarEvent, CalendarEvent.source_item_id == EntityAlias.source_item_id)
        .where(EntityAlias.role.in_(list(EVENT_ROLES)))
        .distinct()
    )
    if focus is not None:
        query = query.where(
            or_(
                EntityAlias.entity_id.in_(list(entities.members(focus))),
                CalendarEvent.id.in_(focus),
            )
        )
    edges = []
    for entity_id, role, event_id in session.execute(query):
        if role not in EVENT_ROLES:
            continue
        person = entities.canonical(entity_id)
        if person is None or person in entities.is_self:
            continue
        if entities.label[person] is not NodeLabel.PERSON:
            continue
        rel = EVENT_ROLES[role]
        edges.append(
            EdgeSpec(
                rel,
                derived_edge_id(rel, person, event_id),
                (NodeLabel.PERSON, person),
                (NodeLabel.EVENT, event_id),
            )
        )
    return edges


def _mention_pairs(
    session: Session, entities: _Entities, focus: set[UUID] | None
) -> set[tuple[UUID, UUID | None]]:
    """(source item, entity as written) pairs: fact evidence and observed aliases."""
    members = list(entities.members(focus)) if focus is not None else []
    focus_ids = list(focus) if focus is not None else []
    facts = (
        select(Evidence.source_item_id, Fact.subject_entity_id, FactVersion.value)
        .join(FactVersionEvidence, FactVersionEvidence.evidence_id == Evidence.id)
        .join(FactVersion, FactVersion.id == FactVersionEvidence.fact_version_id)
        .join(Fact, Fact.id == FactVersion.fact_id)
        .where(FactVersionEvidence.role == "supports", FactVersion.claim_status != "deleted")
    )
    aliases = select(EntityAlias.source_item_id, EntityAlias.entity_id).where(
        EntityAlias.source_item_id.is_not(None),
        or_(EntityAlias.role.is_(None), EntityAlias.role.not_in(list(EVENT_ROLES))),
    )
    if focus is not None:
        facts = facts.where(
            or_(
                Fact.subject_entity_id.in_(members),
                FactVersion.value["entity_id"].astext.in_([str(m) for m in members]),
                Evidence.source_item_id.in_(focus_ids),
            )
        )
        aliases = aliases.where(
            or_(
                EntityAlias.entity_id.in_(members),
                EntityAlias.source_item_id.in_(focus_ids),
            )
        )
    pairs: set[tuple[UUID, UUID | None]] = set()
    for item_id, subject, value in session.execute(facts.distinct()):
        pairs.add((item_id, subject))
        named = value.get("entity_id") if isinstance(value, dict) else None
        if isinstance(named, str):
            with contextlib.suppress(ValueError):
                pairs.add((item_id, UUID(named)))
    pairs.update(
        (item_id, entity_id)
        for item_id, entity_id in session.execute(aliases.distinct())
        if item_id is not None
    )
    return pairs


def _mention_edges(
    session: Session, entities: _Entities, focus: set[UUID] | None
) -> tuple[list[EdgeSpec], set[UUID]]:
    edges, documents = [], set()
    for item_id, written in _mention_pairs(session, entities, focus):
        entity = entities.canonical(written)
        if entity is None or entity in entities.is_self:
            continue
        label = entities.label[entity]
        rel = RelType.ABOUT_TOPIC if label is NodeLabel.TOPIC else RelType.MENTIONS
        documents.add(item_id)
        edges.append(
            EdgeSpec(
                rel,
                derived_edge_id(rel, item_id, entity),
                (NodeLabel.DOCUMENT, item_id),
                (label, entity),
            )
        )
    return edges, documents


def _commitment_edges(
    session: Session, entities: _Entities, focus: set[UUID] | None
) -> tuple[list[EdgeSpec], set[UUID], set[UUID]]:
    """OWES and EVIDENCED_BY edges, the commitments and the documents they name."""
    members = list(entities.members(focus)) if focus is not None else []
    focus_ids = list(focus) if focus is not None else []
    parties = select(
        Commitment.id, Commitment.owner_entity_id, Commitment.counterparty_entity_id
    ).where(Commitment.confirmation != "rejected")
    evidence = (
        select(CommitmentEvidence.commitment_id, Evidence.source_item_id)
        .join(Evidence, Evidence.id == CommitmentEvidence.evidence_id)
        .join(Commitment, Commitment.id == CommitmentEvidence.commitment_id)
        .where(Commitment.confirmation != "rejected")
        .distinct()
    )
    if focus is not None:
        parties = parties.where(
            or_(
                Commitment.id.in_(focus_ids),
                Commitment.owner_entity_id.in_(members),
                Commitment.counterparty_entity_id.in_(members),
            )
        )
        evidence = evidence.where(
            or_(
                CommitmentEvidence.commitment_id.in_(focus_ids),
                Evidence.source_item_id.in_(focus_ids),
            )
        )
    edges: list[EdgeSpec] = []
    commitments: set[UUID] = set()
    documents: set[UUID] = set()
    for commitment_id, owner, counterparty in session.execute(parties):
        commitments.add(commitment_id)
        node = (NodeLabel.COMMITMENT, commitment_id)
        for written, role in ((owner, "owner"), (counterparty, "counterparty")):
            party = entities.canonical(written)
            if party is None:
                continue
            ends = ((entities.label[party], party), node)
            src, dst = ends if role == "owner" else (ends[1], ends[0])
            edges.append(
                EdgeSpec(
                    RelType.OWES,
                    derived_edge_id(RelType.OWES, src[1], dst[1]),
                    src,
                    dst,
                    properties={"role": role},
                )
            )
    for commitment_id, item_id in session.execute(evidence):
        commitments.add(commitment_id)
        documents.add(item_id)
        edges.append(
            EdgeSpec(
                RelType.EVIDENCED_BY,
                derived_edge_id(RelType.EVIDENCED_BY, commitment_id, item_id),
                (NodeLabel.COMMITMENT, commitment_id),
                (NodeLabel.DOCUMENT, item_id),
            )
        )
    return edges, commitments, documents


def load_graph(session: Session, focus: set[UUID] | None = None) -> CanonicalGraph:
    """The user's canonical graph (``session`` is a tenant transaction). With ``focus``, only
    the edges touching those node IDs and their endpoints: one hop of the fallback traversal.
    Edges whose endpoints are not live nodes are dropped."""
    entities = _entities(session)
    edges = _relationship_edges(session, entities, focus) + _event_edges(session, entities, focus)
    mentions, mentioned_docs = _mention_edges(session, entities, focus)
    owed, commitment_ids, evidence_docs = _commitment_edges(session, entities, focus)
    edges += mentions + owed

    if focus is None:
        events = _event_nodes(session, None)
        documents = _document_nodes(session, None)
        commitments = _commitment_nodes(session, None)
        entity_nodes = {e: entities.node(e) for e in entities.label}
    else:
        wanted = set(focus) | {end for e in edges for end in (e.source[1], e.target[1])}
        events = _event_nodes(session, wanted)
        documents = _document_nodes(session, wanted | mentioned_docs | evidence_docs)
        commitments = _commitment_nodes(session, wanted | commitment_ids)
        entity_nodes = {e: entities.node(e) for e in wanted if e in entities.label}
    nodes: dict[ItemKey, NodeSpec] = {}
    for group in (entity_nodes, events, documents, commitments):
        nodes.update((spec.key, spec) for spec in group.values())
    live = {(spec.label, spec.canonical_id) for spec in nodes.values()}
    kept = {e.key: e for e in edges if e.source in live and e.target in live}
    return CanonicalGraph(nodes, kept)


def deleted_ids(session: Session, keys: Iterable[ItemKey]) -> set[UUID]:
    """Of these graph items, the canonical IDs whose data was **deleted** (row gone, entity or
    document deleted): an orphan of one of these in the graph is deletion residue. Merged
    entities, excluded documents and edges of live rows are not deleted data."""
    by_label: dict[str, set[UUID]] = {}
    for kind, item_type, canonical in keys:
        if kind == "node":
            by_label.setdefault(item_type, set()).add(canonical)
    gone: set[UUID] = set()
    for label, ids in by_label.items():
        if NodeLabel(label) in set(ENTITY_LABEL.values()):
            found = dict(
                session.execute(select(Entity.id, Entity.status).where(Entity.id.in_(ids))).all()
            )
            gone |= {i for i in ids if found.get(i, "deleted") == "deleted"}
        elif label == NodeLabel.DOCUMENT:
            found = dict(
                session.execute(
                    select(SourceItem.id, SourceItem.status).where(SourceItem.id.in_(ids))
                ).all()
            )
            gone |= {
                i for i in ids if found.get(i, "deleted") in ("deleted", "deleted_at_provider")
            }
        elif label == NodeLabel.EVENT:
            found_ids = set(
                session.scalars(select(CalendarEvent.id).where(CalendarEvent.id.in_(ids)))
            )
            gone |= ids - found_ids
        elif label == NodeLabel.COMMITMENT:
            found_ids = set(session.scalars(select(Commitment.id).where(Commitment.id.in_(ids))))
            gone |= ids - found_ids
    return gone


__all__ = [
    "CanonicalGraph",
    "EdgeSpec",
    "ItemKey",
    "NodeSpec",
    "deleted_ids",
    "derived_edge_id",
    "load_graph",
]
