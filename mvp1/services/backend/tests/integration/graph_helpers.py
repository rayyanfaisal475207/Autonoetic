"""The ingestion pipeline with the graph worker attached (MVP2 3).

``GraphPipeline.drain`` relays every outbox event to the main consumers and, like the graph
worker on the ``graph`` queue, to the graph consumers. ``graph_snapshot`` reads back what
Neo4j holds, by canonical ID and row version, to compare with PostgreSQL.
"""

import dataclasses
from datetime import timedelta
from pathlib import Path
from uuid import UUID

from autonoetic_contracts.events import EventEnvelope

from autonoetic.config import Settings
from autonoetic.db.engine import tenant_transaction
from autonoetic.llm_gateway import DEFAULT_ROUTES, LlmGateway
from autonoetic.llm_gateway.adapters.stub import Responder, StubAdapter
from autonoetic.projection.graph.model import NodeLabel, RelType
from autonoetic.projection.graph.repository import GraphRepository, graph_repository_from
from autonoetic.projection.graph.source import load_graph
from autonoetic.projections.relay import relay_once
from autonoetic.workers.dispatch import dispatch, dispatch_graph
from tests.integration.helpers import Database
from tests.integration.test_pipeline import Pipeline

Snapshot = tuple[frozenset[tuple[str, UUID, int | None]], frozenset[tuple[str, UUID, int | None]]]


class GraphPipeline(Pipeline):
    def __init__(
        self,
        database: Database,
        chroma_url: str,
        root: Path,
        graph: GraphRepository,
        responder: Responder | None = None,
    ) -> None:
        super().__init__(database, chroma_url, root)
        gateway = LlmGateway(
            adapters={"stub": StubAdapter(responder=responder)},
            routes=DEFAULT_ROUTES,
            clock=self.clock,
        )
        self.deps = dataclasses.replace(self.deps, gateway=gateway, graph=graph)

    def use_graph(self, graph: GraphRepository) -> None:
        self.deps = dataclasses.replace(self.deps, graph=graph)

    def _publish(self, event: EventEnvelope) -> None:
        self.ran.extend(dispatch(self.deps, event))
        self.ran.extend(dispatch_graph(self.deps, event))

    def drain(self) -> None:
        for _ in range(10):
            self.clock.advance(timedelta(seconds=1))
            result = relay_once(self.db.relay, self._publish, now=self.clock.now())
            if result.published == 0:
                return
        raise AssertionError("outbox did not drain")


def unreachable_graph() -> GraphRepository:
    """Enabled, pointing at a port where nothing listens: Neo4j "down"."""
    return graph_repository_from(
        Settings(
            graph_enabled=True,
            neo4j_url="bolt://127.0.0.1:9",
            neo4j_password="unused",  # noqa: S106 - nothing listens there
            neo4j_timeout_s=1.0,
            neo4j_retry_after_s=60.0,
        )
    )


def graph_snapshot(graph: GraphRepository, user_id: UUID) -> Snapshot:
    nodes = set()
    for label in NodeLabel:
        read = graph.node_versions(user_id, label)
        assert read.status == "ok"
        nodes |= {(label.value, v.canonical_id, v.row_version) for v in read.items}
    edges = set()
    for rel in RelType:
        read_e = graph.edge_versions(user_id, rel)
        assert read_e.status == "ok"
        edges |= {(rel.value, v.canonical_id, v.row_version) for v in read_e.items}
    return frozenset(nodes), frozenset(edges)


def canonical_snapshot(database: Database, user_id: UUID) -> Snapshot:
    with tenant_transaction(database.sync, user_id) as session:
        desired = load_graph(session)
    return (
        frozenset((s.label.value, s.canonical_id, s.row_version) for s in desired.nodes.values()),
        frozenset(
            (s.rel_type.value, s.canonical_id, s.row_version) for s in desired.edges.values()
        ),
    )
