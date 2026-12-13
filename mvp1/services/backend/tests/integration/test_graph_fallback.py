"""The PostgreSQL fallback traversal (MVP2 3; mvp2/README.md §7.4; REQ-4.8-09; TC-4.8-04).

The fallback returns the same nodes at the same depths as Neo4j, in the same shape, with the
``graph_unavailable`` flag; every ID either path returns is revalidated in PostgreSQL under
RLS, and another tenant's start ID reaches nothing.
"""

from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from autonoetic.db.engine import tenant_transaction
from autonoetic.projection.graph.model import NodeLabel, RelType
from autonoetic.projection.graph.repository import GraphRepository
from autonoetic.retrieval.graph import GRAPH_UNAVAILABLE, neighbours, postgres_neighbours
from tests.integration.graph_helpers import GraphPipeline, unreachable_graph
from tests.integration.helpers import START, Database, Tenant, make_tenant
from tests.integration.test_graph_projection import LINE, entity_id
from tests.integration.test_graph_reconciliation import STANDUP, _world
from tests.integration.test_memory import (  # noqa: F401 - fixtures
    Script,
    client,
    script,
    tenant,
    upload,
)

pytestmark = pytest.mark.integration

Shape = list[tuple[str, UUID, int]]


@pytest.fixture
def pipe(
    database: Database, chroma_url: str, tmp_path: Path, script: Script, graph: GraphRepository
) -> GraphPipeline:
    with database.owner.begin() as conn:
        conn.execute(
            text("UPDATE outbox_events SET published_at = now() WHERE published_at IS NULL")
        )
    return GraphPipeline(database, chroma_url, tmp_path / "objects", graph, script)


@pytest.fixture
def down() -> Iterator[GraphRepository]:
    repository = unreachable_graph()
    try:
        yield repository
    finally:
        repository.close()


def _shape(refs: object) -> Shape:
    return [(r.label.value, r.canonical_id, r.depth) for r in refs]  # type: ignore[attr-defined]


def _built(pipe: GraphPipeline, tenant: Tenant, script: Script, client: TestClient) -> UUID:
    _world(script)
    item = upload(pipe, tenant, LINE, "proposal.txt")
    upload(pipe, tenant, STANDUP, "standup.txt")
    fact = next(
        f for f in client.get("/api/v1/memory/facts").json() if f["predicate"] == "supervised_by"
    )
    pipe.clock.advance(timedelta(minutes=1))
    corrected = client.post(
        f"/api/v1/memory/facts/{fact['id']}/corrections", json={"value": "Dr. Imran Shah"}
    )
    assert corrected.status_code == 200, corrected.text
    pipe.drain()
    return item


def test_the_fallback_returns_what_neo4j_returns(
    pipe: GraphPipeline, tenant: Tenant, script: Script, client: TestClient, graph: GraphRepository
) -> None:
    item = _built(pipe, tenant, script, client)
    user = tenant.user_id
    starts = [
        (NodeLabel.PROJECT, entity_id(pipe, tenant, "Final year project")),
        (NodeLabel.PERSON, entity_id(pipe, tenant, "Bilal Ahmed")),
        (NodeLabel.DOCUMENT, item),
    ]
    compared = 0
    with tenant_transaction(pipe.db.sync, user) as session:
        for label, start in starts:
            for hops in (1, 2):
                for superseded in (False, True):
                    for types in (None, [RelType.SUPERVISES, RelType.WORKS_ON]):
                        kw = {"hops": hops, "rel_types": types, "include_superseded": superseded}
                        neo = neighbours(session, graph, user, label, start, **kw)  # type: ignore[arg-type]
                        pg = neighbours(session, None, user, label, start, **kw)  # type: ignore[arg-type]
                        assert (neo.source, neo.flags, neo.dropped) == ("neo4j", (), 0)
                        assert (pg.source, pg.flags, pg.graph_status) == (
                            "postgres",
                            (GRAPH_UNAVAILABLE,),
                            "disabled",
                        )
                        assert _shape(pg.refs) == _shape(neo.refs), (label, kw)
                        compared += len(neo.refs)
    assert compared > 20  # the comparisons were not of empty results


def test_neo4j_down_falls_back_with_the_flag(
    pipe: GraphPipeline,
    tenant: Tenant,
    script: Script,
    client: TestClient,
    graph: GraphRepository,
    down: GraphRepository,
) -> None:
    """TC-4.8-04: Neo4j stopped mid-run: traversal answers from PostgreSQL, flagged."""
    _built(pipe, tenant, script, client)
    user = tenant.user_id
    fyp = entity_id(pipe, tenant, "Final year project")
    with tenant_transaction(pipe.db.sync, user) as session:
        live = neighbours(session, graph, user, NodeLabel.PROJECT, fyp, hops=2)
        fallback = neighbours(session, down, user, NodeLabel.PROJECT, fyp, hops=2)
    assert (fallback.source, fallback.graph_status) == ("postgres", "unavailable")
    assert fallback.flags == (GRAPH_UNAVAILABLE,) and fallback.degraded
    assert _shape(fallback.refs) == _shape(live.refs) and live.refs
    # Ingestion goes on while Neo4j is down; the traversal sees the new document at once.
    pipe.use_graph(down)
    later = upload(pipe, tenant, "Lab roster: Sara Iqbal is a member of the AI Lab.", "r.txt")
    sara = entity_id(pipe, tenant, "Sara Iqbal")
    with tenant_transaction(pipe.db.sync, user) as session:
        seen = neighbours(session, down, user, NodeLabel.PERSON, sara)
    assert (NodeLabel.DOCUMENT, later) in {(r.label, r.canonical_id) for r in seen.refs}


def test_every_returned_id_is_revalidated(
    pipe: GraphPipeline,
    tenant: Tenant,
    script: Script,
    client: TestClient,
    graph: GraphRepository,
    database: Database,
) -> None:
    _built(pipe, tenant, script, client)
    user = tenant.user_id
    fyp = entity_id(pipe, tenant, "Final year project")
    # A node PostgreSQL does not have, linked to the project behind the projector's back.
    ghost = uuid4()
    assert graph.upsert_node(user, NodeLabel.PERSON, ghost, row_version=1).applied
    assert graph.upsert_edge(
        user,
        RelType.WORKS_ON,
        uuid4(),
        source=(NodeLabel.PERSON, ghost),
        target=(NodeLabel.PROJECT, fyp),
        row_version=1,
    ).applied
    raw = graph.neighbours(user, NodeLabel.PROJECT, fyp)
    assert ghost in {r.canonical_id for r in raw.items}
    with tenant_transaction(pipe.db.sync, user) as session:
        checked = neighbours(session, graph, user, NodeLabel.PROJECT, fyp)
    assert ghost not in {r.canonical_id for r in checked.refs}
    assert checked.dropped == 1 and len(checked.refs) == len(raw.items) - 1

    # Another tenant asking about this project, on either path, reaches nothing.
    other = make_tenant(database.app, START, label="fallback-other")
    with tenant_transaction(pipe.db.sync, other.user_id) as session:
        assert postgres_neighbours(session, NodeLabel.PROJECT, fyp, hops=2) == ()
        foreign = neighbours(session, graph, other.user_id, NodeLabel.PROJECT, fyp, hops=2)
        assert foreign.refs == () and foreign.source == "neo4j"


def test_hops_are_bounded(pipe: GraphPipeline, tenant: Tenant) -> None:
    with tenant_transaction(pipe.db.sync, tenant.user_id) as session:
        with pytest.raises(ValueError, match="hops"):
            postgres_neighbours(session, NodeLabel.PERSON, uuid4(), hops=3)
