"""The graph retriever (MVP2 6; mvp2/README.md §8 MVP2 6; main plan "Retrieval plan" step 2).

From each entity hint it walks at most two hops of typed relationships and offers what it
reaches as candidates, each with the path that reached it:

* a person, project, organization or topic: its facts (current, or earlier ones for a history
  question), with the overlap score the structured retriever uses;
* a calendar event: the event;
* a document: the chunk of its current version that best matches the question.

The walk is :func:`autonoetic.retrieval.graph.neighbours`: Neo4j when it is on and answering,
otherwise the bounded PostgreSQL traversal, flagged ``graph_unavailable`` (REQ-4.8-09,
SDS §5.1.5, TC-4.8-04). Nothing read from the graph is trusted:

* every node is revalidated in PostgreSQL under RLS (``neighbours`` does it on both paths);
* every **path** is rebuilt from PostgreSQL's canonical graph
  (:func:`autonoetic.projection.graph.source.load_graph`), edge by edge; a node Neo4j reached
  over an edge PostgreSQL does not have is dropped;
* every edge must carry its own citation (REQ-4.10-06): evidence of the relationship, the
  mention, the attendance or the commitment, each passing ``retrieval_eligible``; a path with
  an edge that has none is dropped;
* the candidates themselves go through ``retrieval_eligible`` with every other retriever's.

Paths are recorded with IDs and relationship types only (no names, no text): the decision
trace keeps them (REQ-4.9-14) and the explanation resolves names when it is opened, after
revalidating everything again.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Literal
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from autonoetic.projection.graph.model import CURRENT, MAX_HOPS, GraphStatus, NodeLabel, RelType
from autonoetic.projection.graph.repository import GraphRepository
from autonoetic.projection.graph.revalidate import ENTITY_LABELS
from autonoetic.projection.graph.source import EdgeSpec, load_graph
from autonoetic.retrieval.graph import neighbours
from autonoetic.retrieval.hints import EntityHint
from autonoetic.retrieval.query import QueryPlan
from autonoetic.retrieval.retrievers import (
    Candidate,
    document_chunks,
    entity_facts,
    events_by_id,
)

RETRIEVER = "graph"
GRAPH_HOPS = 2
NEIGHBOUR_LIMIT = 50
FACTS_PER_ENTITY = 3
EVIDENCE_PER_EDGE = 2
RELATIONSHIP_TYPES = frozenset({RelType.WORKS_ON, RelType.MEMBER_OF, RelType.SUPERVISES})
NodeKey = tuple[NodeLabel, UUID]


@dataclass(frozen=True)
class PathStep:
    rel: RelType
    edge_id: UUID
    source: NodeKey
    target: NodeKey
    claim_status: str
    evidence: tuple[tuple[str, UUID], ...]  # (kind, ref): eligible citations of this edge

    def as_json(self) -> dict[str, Any]:
        return {
            "rel": self.rel.value,
            "edge_id": str(self.edge_id),
            "source": {"label": self.source[0].value, "id": str(self.source[1])},
            "target": {"label": self.target[0].value, "id": str(self.target[1])},
            "claim_status": self.claim_status,
            "evidence": [{"kind": k, "ref": str(r)} for k, r in self.evidence],
        }


@dataclass(frozen=True)
class GraphPath:
    start: NodeKey
    end: NodeKey
    steps: tuple[PathStep, ...]
    via: Literal["neo4j", "postgres"]

    def as_json(self) -> dict[str, Any]:
        return {
            "start": {"label": self.start[0].value, "id": str(self.start[1])},
            "end": {"label": self.end[0].value, "id": str(self.end[1])},
            "steps": [s.as_json() for s in self.steps],
            "via": self.via,
        }


@dataclass
class GraphRetrieval:
    candidates: list[Candidate] = field(default_factory=list)
    hints: list[EntityHint] = field(default_factory=list)
    source: Literal["neo4j", "postgres"] | None = None  # None: no hint, nothing walked
    graph_status: GraphStatus | None = None
    flags: tuple[str, ...] = ()
    dropped: int = 0  # nodes PostgreSQL did not confirm, or reached without a cited path

    @property
    def ran(self) -> bool:
        return self.source is not None


def canonical_paths(
    session: Session,
    start: NodeKey,
    *,
    hops: int = GRAPH_HOPS,
    include_superseded: bool = False,
) -> dict[NodeKey, tuple[EdgeSpec, ...]]:
    """The edges from ``start`` to every node within ``hops`` in PostgreSQL's canonical graph
    (the walk :func:`autonoetic.retrieval.graph.postgres_neighbours` makes, keeping the edges
    it crossed). ``session`` is a tenant transaction: RLS shows only the user's rows."""
    if not 1 <= hops <= MAX_HOPS:
        raise ValueError(f"hops must be between 1 and {MAX_HOPS}")
    found: dict[NodeKey, tuple[EdgeSpec, ...]] = {}
    frontier: dict[NodeKey, tuple[EdgeSpec, ...]] = {start: ()}
    for depth in range(1, hops + 1):
        if not frontier:
            break
        graph = load_graph(session, focus={node_id for _, node_id in frontier})
        if depth == 1 and ("node", start[0].value, start[1]) not in graph.nodes:
            return {}
        live = {(s.label, s.canonical_id) for s in graph.nodes.values()}
        following: dict[NodeKey, tuple[EdgeSpec, ...]] = {}
        for edge in sorted(
            graph.edges.values(), key=lambda e: (e.rel_type.value, str(e.canonical_id))
        ):
            if not include_superseded and edge.claim_status != CURRENT:
                continue
            for here, there in ((edge.source, edge.target), (edge.target, edge.source)):
                if here not in frontier or there == start or there in found:
                    continue
                if there in following or there not in live:
                    continue
                following[there] = (*frontier[here], edge)
        found.update(following)
        frontier = following
    return found


def _eligible(
    session: Session, refs: Sequence[tuple[str, UUID]], plan: QueryPlan, include_history: bool
) -> tuple[tuple[str, UUID], ...]:
    kept: list[tuple[str, UUID]] = []
    for kind, ref in dict.fromkeys(refs):
        allowed = session.execute(
            text("SELECT retrieval_eligible(:k, :i, 'chat', :h, :t)"),
            {"k": kind, "i": ref, "h": include_history, "t": plan.time_point},
        ).scalar_one()
        if allowed:
            kept.append((kind, ref))
        if len(kept) >= EVIDENCE_PER_EDGE:
            break
    return tuple(kept)


def _chunks(session: Session, sql: str, params: dict[str, Any]) -> list[tuple[str, UUID]]:
    return [("chunk", row[0]) for row in session.execute(text(sql), params)]


def edge_evidence(
    session: Session, edge: EdgeSpec, plan: QueryPlan, *, include_history: bool
) -> tuple[tuple[str, UUID], ...]:
    """The eligible citations of one edge (at most :data:`EVIDENCE_PER_EDGE`)."""
    refs: list[tuple[str, UUID]] = []
    if edge.rel_type in RELATIONSHIP_TYPES:
        refs += _chunks(
            session,
            "SELECT e.chunk_id FROM relationship_evidence re JOIN evidence e"
            " ON e.id = re.evidence_id WHERE re.relationship_id = :r ORDER BY e.doc_start",
            {"r": edge.canonical_id},
        )
        refs += [
            ("fact_version", row[0])
            for row in session.execute(
                text(
                    "SELECT fact_version_id FROM relationships"
                    " WHERE id = :r AND fact_version_id IS NOT NULL"
                ),
                {"r": edge.canonical_id},
            )
        ]
    elif edge.rel_type in (RelType.MENTIONS, RelType.ABOUT_TOPIC):
        item, entity = edge.source[1], edge.target[1]
        refs += _chunks(
            session,
            "SELECT DISTINCT ev.chunk_id, ev.doc_start FROM evidence ev"
            " WHERE ev.source_item_id = :item AND ("
            "  ev.id IN (SELECT a.evidence_id FROM entity_aliases a"
            "   WHERE a.evidence_id IS NOT NULL AND entity_canonical_id(a.entity_id) = :ent)"
            "  OR ev.id IN (SELECT fe.evidence_id FROM fact_version_evidence fe"
            "   JOIN fact_versions v ON v.id = fe.fact_version_id"
            "   JOIN facts f ON f.id = v.fact_id"
            "   WHERE entity_canonical_id(f.subject_entity_id) = :ent))"
            " ORDER BY ev.doc_start",
            {"item": item, "ent": entity},
        )
        # Observed on the item without a span (a header, an attendee list): the document is
        # the evidence, cited by the start of its current version.
        refs += _chunks(
            session,
            "SELECT c.id FROM chunks c JOIN document_versions v ON v.id = c.document_version_id"
            " WHERE v.source_item_id = :item AND document_version_is_current(v.id)"
            " ORDER BY c.ordinal LIMIT 1",
            {"item": item},
        )
    elif edge.rel_type in (RelType.ATTENDS, RelType.ORGANIZES):
        refs.append(("calendar_event", edge.target[1]))
    elif edge.rel_type in (RelType.OWES, RelType.EVIDENCED_BY):
        commitment = next(
            n for label, n in (edge.source, edge.target) if label is NodeLabel.COMMITMENT
        )
        document = edge.target[1] if edge.rel_type is RelType.EVIDENCED_BY else None
        refs += _chunks(
            session,
            "SELECT e.chunk_id FROM commitment_evidence ce JOIN evidence e"
            " ON e.id = ce.evidence_id WHERE ce.commitment_id = :c"
            " AND (CAST(:item AS uuid) IS NULL OR e.source_item_id = CAST(:item AS uuid))"
            " ORDER BY e.doc_start",
            {"c": commitment, "item": document},
        )
    return _eligible(session, refs, plan, include_history)


def _path(
    session: Session,
    start: NodeKey,
    end: NodeKey,
    edges: tuple[EdgeSpec, ...],
    via: Literal["neo4j", "postgres"],
    plan: QueryPlan,
    include_history: bool,
    cache: dict[UUID, tuple[tuple[str, UUID], ...]],
) -> GraphPath | None:
    """The path as cited steps, or None when an edge has no eligible evidence."""
    steps: list[PathStep] = []
    for edge in edges:
        if edge.canonical_id not in cache:
            cache[edge.canonical_id] = edge_evidence(
                session, edge, plan, include_history=include_history
            )
        evidence = cache[edge.canonical_id]
        if not evidence:
            return None
        steps.append(
            PathStep(
                edge.rel_type,
                edge.canonical_id,
                edge.source,
                edge.target,
                edge.claim_status,
                evidence,
            )
        )
    return GraphPath(start, end, tuple(steps), via)


def graph_retrieve(
    session: Session,
    graph: GraphRepository | None,
    user_id: UUID,
    plan: QueryPlan,
    hints: Sequence[EntityHint],
    *,
    include_history: bool,
    k: int = 20,
) -> GraphRetrieval:
    """Candidates reached from the hints, nearest and best-matching first, each with its path
    (``meta["graph_paths"]``). ``session`` is a tenant transaction for ``user_id``."""
    out = GraphRetrieval(hints=list(hints))
    if not hints:
        return out
    flags: list[str] = []
    reached: list[tuple[int, int, NodeKey, GraphPath | None]] = []  # depth, order, node, path
    seen: set[NodeKey] = set()
    cache: dict[UUID, tuple[tuple[str, UUID], ...]] = {}
    for hint in hints:
        start: NodeKey = (hint.label, hint.entity_id)
        walked = neighbours(
            session,
            graph,
            user_id,
            hint.label,
            hint.entity_id,
            hops=GRAPH_HOPS,
            include_superseded=include_history,
            limit=NEIGHBOUR_LIMIT,
        )
        if out.source != "postgres":  # a fallback anywhere marks the whole retrieval
            out.source, out.graph_status = walked.source, walked.graph_status
        flags += [f for f in walked.flags if f not in flags]
        out.dropped += walked.dropped
        if start not in seen:
            seen.add(start)
            reached.append((0, len(reached), start, None))
        paths = canonical_paths(session, start, include_superseded=include_history)
        for ref in walked.refs:
            node: NodeKey = (ref.label, ref.canonical_id)
            if node in seen:
                continue
            edges = paths.get(node)
            path = (
                _path(session, start, node, edges, walked.source, plan, include_history, cache)
                if edges
                else None
            )
            if path is None:
                out.dropped += 1  # no PostgreSQL path, or an edge without eligible evidence
                continue
            seen.add(node)
            reached.append((ref.depth, len(reached), node, path))
    out.flags = tuple(flags)
    out.candidates = _candidates(session, plan, reached, k)
    return out


def _candidates(
    session: Session,
    plan: QueryPlan,
    reached: list[tuple[int, int, NodeKey, GraphPath | None]],
    k: int,
) -> list[Candidate]:
    entities = [node[1] for _, _, node, _ in reached if node[0] in ENTITY_LABELS]
    events = [node[1] for _, _, node, _ in reached if node[0] is NodeLabel.EVENT]
    documents = [node[1] for _, _, node, _ in reached if node[0] is NodeLabel.DOCUMENT]
    facts = entity_facts(session, plan, entities, RETRIEVER)
    found_events = events_by_id(session, plan, events, RETRIEVER)
    chunks = document_chunks(session, plan, documents)
    scored: list[tuple[int, int, int, Candidate]] = []
    for depth, order, (label, node_id), path in reached:
        offered: list[tuple[int, Candidate]] = []
        if label in ENTITY_LABELS:
            offered = facts.get(node_id, [])[:FACTS_PER_ENTITY]
        elif label is NodeLabel.EVENT and node_id in found_events:
            offered = [found_events[node_id]]
        elif label is NodeLabel.DOCUMENT and node_id in chunks:
            score, chunk_id = chunks[node_id]
            offered = [(score, Candidate("chunk", chunk_id, RETRIEVER, 0, source_item_id=node_id))]
        for score, candidate in offered:
            meta = dict(candidate.meta)
            if path is not None:
                meta["graph_paths"] = [path.as_json()]
            scored.append(
                (
                    score,
                    depth,
                    order,
                    Candidate(
                        candidate.kind,
                        candidate.id,
                        RETRIEVER,
                        0,
                        text=candidate.text,
                        source_item_id=candidate.source_item_id,
                        meta=meta,
                    ),
                )
            )
    scored.sort(key=lambda s: (-s[0], s[1], s[2], s[3].text))
    out: list[Candidate] = []
    taken: set[tuple[str, UUID]] = set()
    for _, _, _, c in scored:
        if (c.kind, c.id) in taken:
            continue
        taken.add((c.kind, c.id))
        out.append(
            Candidate(
                c.kind,
                c.id,
                c.retriever,
                len(out) + 1,
                text=c.text,
                source_item_id=c.source_item_id,
                meta=c.meta,
            )
        )
        if len(out) >= k:
            break
    return out
