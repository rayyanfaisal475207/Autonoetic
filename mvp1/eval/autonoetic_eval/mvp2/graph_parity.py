"""Neo4j against its PostgreSQL fallback on a replayed world (MVP 3 rule, `mvp3/SCHEDULE.md`
§1.1; ADR 006, OI-17).

Neo4j is a derived store: everything a graph feature reads from it must be what the PostgreSQL
traversal would have returned. On a world replayed with ``graph_enabled`` this checks both
halves of that promise:

* **store parity**: every node and edge of the canonical graph (``load_graph``) is in Neo4j at
  its row version, and Neo4j holds nothing else for the user (missing, stale, orphaned);
* **read parity**: for every node, ``retrieval.graph.neighbours`` answers from Neo4j (no
  fallback) with the same nodes at the same depths as ``postgres_neighbours``, after both are
  revalidated, at one and two hops.

Nothing is repaired; the counts are the result. A world replayed with the graph off is
reported as skipped.
"""

from typing import Any
from uuid import UUID

from autonoetic.db.engine import tenant_transaction
from autonoetic.projection.graph.reconcile import graph_versions
from autonoetic.projection.graph.repository import MAX_LIMIT, GraphRepository
from autonoetic.projection.graph.revalidate import revalidate_refs
from autonoetic.projection.graph.source import load_graph
from autonoetic.retrieval.graph import neighbours, postgres_neighbours
from sqlalchemy import Engine

HOPS = (1, 2)
EXAMPLES = 5  # mismatches kept per kind, IDs only


def _found(refs: Any) -> set[tuple[str, str, int]]:
    return {(r.label.value, str(r.canonical_id), r.depth) for r in refs}


def graph_parity(engine: Engine, graph: GraphRepository | None, user_id: UUID) -> dict[str, Any]:
    """Store and read parity for one user. ``engine`` is the API's role (RLS applies)."""
    if graph is None or not graph.enabled:
        return {"skipped": "graph_enabled is off"}
    with tenant_transaction(engine, user_id) as session:
        canonical = load_graph(session)
        expected: dict[Any, int | None] = {k: n.row_version for k, n in canonical.nodes.items()}
        expected.update((k, e.row_version) for k, e in canonical.edges.items())
        held = graph_versions(graph, user_id)
        missing = sorted(str(k) for k in expected.keys() - held.keys())
        orphaned = sorted(str(k) for k in held.keys() - expected.keys())
        stale = sorted(str(k) for k in expected.keys() & held.keys() if held[k] != expected[k])

        starts = sorted(
            {(spec.label, spec.canonical_id) for spec in canonical.nodes.values()},
            key=lambda s: (s[0].value, str(s[1])),
        )
        reads = fallbacks = differ = 0
        examples: list[dict[str, Any]] = []
        for hops in HOPS:
            for label, node_id in starts:
                reads += 1
                via_graph = neighbours(
                    session, graph, user_id, label, node_id, hops=hops, limit=MAX_LIMIT
                )
                if via_graph.source != "neo4j":
                    fallbacks += 1
                walked = revalidate_refs(
                    session,
                    postgres_neighbours(session, label, node_id, hops=hops, limit=MAX_LIMIT),
                )
                a, b = _found(via_graph.refs), _found(walked.refs)
                if a != b:
                    differ += 1
                    if len(examples) < EXAMPLES:
                        examples.append(
                            {
                                "start": [label.value, str(node_id)],
                                "hops": hops,
                                "only_neo4j": len(a - b),
                                "only_postgres": len(b - a),
                            }
                        )
    return {
        "store": {
            "canonical_items": len(expected),
            "neo4j_items": len(held),
            "missing": len(missing),
            "stale": len(stale),
            "orphaned": len(orphaned),
            "examples": {
                "missing": missing[:EXAMPLES],
                "stale": stale[:EXAMPLES],
                "orphaned": orphaned[:EXAMPLES],
            },
        },
        "reads": {
            "nodes": len(starts),
            "hops": list(HOPS),
            "calls": reads,
            "fallbacks": fallbacks,
            "differ": differ,
            "examples": examples,
        },
        "parity": not (missing or stale or orphaned or fallbacks or differ),
    }
