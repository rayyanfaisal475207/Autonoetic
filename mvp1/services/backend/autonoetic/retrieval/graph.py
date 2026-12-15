"""Graph traversal with a PostgreSQL fallback (MVP2 3; mvp2/README.md §7.4; REQ-4.8-09;
TC-4.8-04).

:func:`neighbours` is what graph features call (the graph retriever, briefs, agents). It asks
Neo4j through ``GraphRepository``; when the capability is off or Neo4j is down it walks the
same graph in PostgreSQL instead. Either way:

* the result has one shape (:class:`GraphNeighbours`, a tuple of ``GraphRef``), and the same
  nodes at the same depths, because the fallback walks the canonical graph the projector
  writes (:func:`autonoetic.projection.graph.source.load_graph`), one bounded hop at a time
  (at most :data:`MAX_HOPS`, like Neo4j);
* **every returned ID is revalidated** in PostgreSQL under the caller's RLS tenant
  (:func:`~autonoetic.projection.graph.revalidate.revalidate_refs`), also on the fallback path,
  so nothing deleted, stale or another user's is ever returned;
* a fallback result carries the flag ``graph_unavailable``; the evidence package shows it
  (SDS §5.1.5) and answers go on without the graph store.

The fallback reads only rows RLS shows the tenant transaction, so a start ID of another user
reaches nothing.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from sqlalchemy.orm import Session

from autonoetic.metrics import GRAPH_FALLBACKS
from autonoetic.projection.graph.model import (
    CURRENT,
    MAX_HOPS,
    GraphRef,
    GraphStatus,
    NodeLabel,
    RelType,
)
from autonoetic.projection.graph.repository import DEFAULT_LIMIT, MAX_LIMIT, GraphRepository
from autonoetic.projection.graph.revalidate import revalidate_refs
from autonoetic.projection.graph.source import load_graph

GRAPH_UNAVAILABLE = "graph_unavailable"  # evidence-package flag on a fallback result


@dataclass(frozen=True)
class GraphNeighbours:
    refs: tuple[GraphRef, ...]  # revalidated in PostgreSQL, nearest first
    source: Literal["neo4j", "postgres"]
    graph_status: GraphStatus  # Neo4j's answer: ok, or why the fallback ran
    dropped: int  # refs PostgreSQL did not confirm

    @property
    def degraded(self) -> bool:
        return self.source != "neo4j"

    @property
    def flags(self) -> tuple[str, ...]:
        return (GRAPH_UNAVAILABLE,) if self.degraded else ()


def postgres_neighbours(
    session: Session,
    label: NodeLabel,
    canonical_id: UUID,
    *,
    hops: int = 1,
    rel_types: Sequence[RelType] | None = None,
    include_superseded: bool = False,
    limit: int = DEFAULT_LIMIT,
) -> tuple[GraphRef, ...]:
    """Nodes within ``hops`` of the start in the canonical graph, nearest first (by depth,
    then canonical ID, as Neo4j orders them). ``session`` is a tenant transaction. The refs
    still go through :func:`revalidate_refs` like Neo4j's."""
    if not 1 <= hops <= MAX_HOPS:
        raise ValueError(f"hops must be between 1 and {MAX_HOPS}")
    allowed = {RelType(t) for t in rel_types} if rel_types else None
    start = (NodeLabel(label), canonical_id)
    found: dict[tuple[NodeLabel, UUID], GraphRef] = {}
    frontier: dict[tuple[NodeLabel, UUID], tuple[str, ...]] = {start: ()}
    for depth in range(1, hops + 1):
        if not frontier:
            break
        graph = load_graph(session, focus={node_id for _, node_id in frontier})
        if depth == 1 and ("node", start[0].value, start[1]) not in graph.nodes:
            return ()  # no such live node for this tenant
        versions = {(s.label, s.canonical_id): s for s in graph.nodes.values()}
        following: dict[tuple[NodeLabel, UUID], tuple[str, ...]] = {}
        for edge in sorted(
            graph.edges.values(), key=lambda e: (e.rel_type.value, str(e.canonical_id))
        ):
            if allowed is not None and edge.rel_type not in allowed:
                continue
            if not include_superseded and edge.claim_status != CURRENT:
                continue
            for here, there in ((edge.source, edge.target), (edge.target, edge.source)):
                if here not in frontier or there == start or there in found:
                    continue
                if there in following or there not in versions:
                    continue
                following[there] = (*frontier[here], edge.rel_type.value)
        for node, via in following.items():
            spec = versions[node]
            found[node] = GraphRef(
                spec.label, spec.canonical_id, spec.row_version, spec.claim_status, depth, via
            )
        frontier = following
    ordered = sorted(found.values(), key=lambda r: (r.depth, str(r.canonical_id)))
    return tuple(ordered[: max(1, min(int(limit), MAX_LIMIT))])


def neighbours(
    session: Session,
    graph: GraphRepository | None,
    user_id: UUID,
    label: NodeLabel,
    canonical_id: UUID,
    *,
    hops: int = 1,
    rel_types: Sequence[RelType] | None = None,
    include_superseded: bool = False,
    limit: int = DEFAULT_LIMIT,
) -> GraphNeighbours:
    """The start node's neighbours from Neo4j, or from PostgreSQL when Neo4j is off or down;
    revalidated either way. ``session`` is a tenant transaction for ``user_id``."""
    status: GraphStatus = "disabled"
    if graph is not None:
        read = graph.neighbours(
            user_id,
            label,
            canonical_id,
            hops=hops,
            rel_types=rel_types,
            include_superseded=include_superseded,
            limit=limit,
        )
        status = read.status
        if status == "ok":
            checked = revalidate_refs(session, read.items)
            return GraphNeighbours(checked.refs, "neo4j", "ok", checked.dropped)
    refs = postgres_neighbours(
        session,
        label,
        canonical_id,
        hops=hops,
        rel_types=rel_types,
        include_superseded=include_superseded,
        limit=limit,
    )
    GRAPH_FALLBACKS.labels(status).inc()
    checked = revalidate_refs(session, refs)
    return GraphNeighbours(checked.refs, "postgres", status, checked.dropped)
