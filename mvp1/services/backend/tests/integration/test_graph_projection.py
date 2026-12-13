"""The Neo4j projector end to end (MVP2 3; mvp2/README.md §7.4, §8 MVP2 3).

Uploads go through the real pipeline (parse, extraction on the scripted stub, Chroma) and the
graph consumer; the graph is then compared with what PostgreSQL says it should hold.
"""

from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from prometheus_client import REGISTRY
from sqlalchemy import text

from autonoetic.projection.graph.drain import GraphDrainSchedule, drain_user, pending_listing
from autonoetic.projection.graph.model import NodeLabel, RelType
from autonoetic.projection.graph.projector import project_user
from autonoetic.projection.graph.repository import GraphRepository
from tests.integration.graph_helpers import (
    GraphPipeline,
    canonical_snapshot,
    graph_snapshot,
    unreachable_graph,
)
from tests.integration.helpers import Database, Tenant, owner_rows
from tests.integration.test_memory import (  # noqa: F401 - fixtures
    Script,
    claim,
    client,
    entity,
    script,
    tenant,
    upload,
)

pytestmark = pytest.mark.integration

LINE = (
    "FYP proposal: Bilal Ahmed works on the final year project, which is supervised by"
    " Dr. Ayesha Malik."
)


@pytest.fixture
def pipe(
    database: Database, chroma_url: str, tmp_path: Path, script: Script, graph: GraphRepository
) -> GraphPipeline:
    with database.owner.begin() as conn:
        conn.execute(
            text("UPDATE outbox_events SET published_at = now() WHERE published_at IS NULL")
        )
    return GraphPipeline(database, chroma_url, tmp_path / "objects", graph, script)


def proposal(script: Script) -> None:
    script.on(
        "FYP proposal",
        {
            "document_kind": "participant",
            "entities": [
                entity("e1", "Final year project", "project", LINE),
                entity("e2", "Dr. Ayesha Malik", "person", LINE),
                entity("e3", "Bilal Ahmed", "person", LINE),
            ],
            "claims": [
                claim("e1", "supervised_by", LINE, object="e2"),
                claim("e3", "works_on", LINE, object="e1"),
            ],
        },
    )


def entity_id(pipe: GraphPipeline, tenant: Tenant, name: str) -> UUID:
    rows = owner_rows(
        pipe.db,
        "SELECT id FROM entities WHERE user_id = :u AND display_name = :n AND status = 'active'",
        u=tenant.user_id,
        n=name,
    )
    return UUID(str(rows[0][0]))


def pending(pipe: GraphPipeline, tenant: Tenant) -> int:
    return int(
        owner_rows(
            pipe.db,
            "SELECT count(*) FROM projection_status WHERE user_id = :u AND state = 'pending'",
            u=tenant.user_id,
        )[0][0]
    )


def test_the_graph_follows_postgresql_writing_only_what_changed(
    pipe: GraphPipeline, tenant: Tenant, script: Script, client: TestClient, graph: GraphRepository
) -> None:
    proposal(script)
    item = upload(pipe, tenant, LINE, "proposal.txt")
    assert "graph_projector" in pipe.ran
    snapshot = graph_snapshot(graph, tenant.user_id)
    assert snapshot == canonical_snapshot(pipe.db, tenant.user_id)
    nodes, edges = snapshot
    assert {(label, cid) for label, cid, _ in nodes} >= {
        (NodeLabel.PROJECT.value, entity_id(pipe, tenant, "Final year project")),
        (NodeLabel.PERSON.value, entity_id(pipe, tenant, "Dr. Ayesha Malik")),
        (NodeLabel.PERSON.value, entity_id(pipe, tenant, "Bilal Ahmed")),
        (NodeLabel.DOCUMENT.value, item),
    }
    assert {rel for rel, _, _ in edges} >= {"SUPERVISES", "WORKS_ON", "MENTIONS"}

    # Nothing changed in PostgreSQL: every item is skipped by its projection_status row.
    again = project_user(pipe.db.sync, graph, user_id=tenant.user_id, now=pipe.clock.now())
    assert (again.status, again.written, again.removed, again.pending) == ("ok", 0, 0, 0)
    assert again.unchanged == len(nodes) + len(edges)

    # A correction: a new supervisor. The old relationship version is kept, superseded.
    fyp = entity_id(pipe, tenant, "Final year project")
    fact = next(
        f for f in client.get("/api/v1/memory/facts").json() if f["predicate"] == "supervised_by"
    )
    pipe.clock.advance(timedelta(minutes=1))
    corrected = client.post(
        f"/api/v1/memory/facts/{fact['id']}/corrections", json={"value": "Dr. Imran Shah"}
    )
    assert corrected.status_code == 200, corrected.text
    pipe.drain()
    assert graph_snapshot(graph, tenant.user_id) == canonical_snapshot(pipe.db, tenant.user_id)
    imran, ayesha = (entity_id(pipe, tenant, n) for n in ("Dr. Imran Shah", "Dr. Ayesha Malik"))
    current = graph.neighbours(
        tenant.user_id, NodeLabel.PROJECT, fyp, rel_types=[RelType.SUPERVISES]
    )
    assert [r.canonical_id for r in current.items] == [imran]
    history = graph.neighbours(
        tenant.user_id,
        NodeLabel.PROJECT,
        fyp,
        rel_types=[RelType.SUPERVISES],
        include_superseded=True,
    )
    assert {r.canonical_id for r in history.items} == {imran, ayesha}
    statuses = owner_rows(
        pipe.db,
        "SELECT DISTINCT state FROM projection_status WHERE user_id = :u",
        u=tenant.user_id,
    )
    assert [r[0] for r in statuses] == ["projected"]


@pytest.fixture
def down() -> Iterator[GraphRepository]:
    repository = unreachable_graph()
    try:
        yield repository
    finally:
        repository.close()


def test_ingestion_works_with_neo4j_down_and_the_backlog_drains(
    pipe: GraphPipeline,
    tenant: Tenant,
    script: Script,
    graph: GraphRepository,
    down: GraphRepository,
) -> None:
    proposal(script)
    pipe.use_graph(down)
    item = upload(pipe, tenant, LINE, "proposal.txt")
    # Parse, extraction and Chroma ran; the graph consumer returned without failing.
    assert {"parser", "extractor", "chroma_projector", "graph_projector"} <= set(pipe.ran)
    assert (
        owner_rows(
            pipe.db,
            "SELECT parse_status FROM document_versions WHERE source_item_id = :i",
            i=item,
        )[0][0]
        == "parsed"
    )
    assert pending(pipe, tenant) > 0  # the backlog, in PostgreSQL
    assert graph_snapshot(graph, tenant.user_id) == (frozenset(), frozenset())

    # The scheduler finds the backlog through the sync role's functions (migration 0032).
    asked: list[UUID] = []
    schedule = GraphDrainSchedule(pending_listing(pipe.db.sync), asked.append, limit=10_000)
    assert schedule.tick(pipe.clock.now()) >= 1 and tenant.user_id in asked
    assert (REGISTRY.get_sample_value("autonoetic_graph_projection_backlog") or 0) >= pending(
        pipe, tenant
    )

    # Neo4j is back: the drain projects the backlog.
    result, residue = drain_user(pipe.db.sync, graph, user_id=tenant.user_id, now=pipe.clock.now())
    assert result.complete and result.written > 0 and residue == 0
    assert pending(pipe, tenant) == 0
    users, _ = pending_listing(pipe.db.sync)(10_000)
    assert tenant.user_id not in users
    assert graph_snapshot(graph, tenant.user_id) == canonical_snapshot(pipe.db, tenant.user_id)


def test_with_the_capability_off_nothing_is_written_or_recorded(
    pipe: GraphPipeline, tenant: Tenant, script: Script
) -> None:
    proposal(script)
    pipe.use_graph(GraphRepository(None))
    upload(pipe, tenant, LINE, "proposal.txt")
    off = project_user(
        pipe.db.sync, GraphRepository(None), user_id=tenant.user_id, now=pipe.clock.now()
    )
    assert off.status == "disabled"
    assert (
        owner_rows(
            pipe.db, "SELECT count(*) FROM projection_status WHERE user_id = :u", u=tenant.user_id
        )[0][0]
        == 0
    )
