"""Neo4j in the deletion cascade and in E12 verification (MVP2 3; TC-4.8-05; ADR 006).

Deleting a document or a person removes their graph nodes and every relationship on them, and
the request completes only when the graph residue is zero. With Neo4j down the residue is
unknown, which counts as residue: the request stays open until the drain has removed the
nodes and the graph verification counts zero.
"""

from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from autonoetic.api.app import create_app
from autonoetic.config import Settings
from autonoetic.deletion.graph import verify_graph_deletions
from autonoetic.deletion.service import request_document_deletion
from autonoetic.projection.graph.model import NodeLabel, RelType
from autonoetic.projection.graph.projector import project_user
from autonoetic.projection.graph.repository import GraphRepository
from tests.integration.graph_helpers import (
    GraphPipeline,
    canonical_snapshot,
    graph_snapshot,
    unreachable_graph,
)
from tests.integration.helpers import PASSWORD, Database, Tenant, owner_rows
from tests.integration.test_graph_projection import LINE, entity_id, proposal
from tests.integration.test_memory import (  # noqa: F401 - fixtures
    Script,
    script,
    tenant,
    upload,
)

pytestmark = pytest.mark.integration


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


def _client(pipe: GraphPipeline, tenant: Tenant, graph: GraphRepository) -> TestClient:
    app = create_app(
        settings=Settings(environment="test"),
        engine=pipe.db.app,
        clock=pipe.clock,
        object_store=pipe.objects,
        graph=graph,
    )
    client = TestClient(app)
    login = client.post("/api/v1/auth/login", json={"email": tenant.email, "password": PASSWORD})
    assert login.status_code == 204
    return client


def _request(pipe: GraphPipeline, target: UUID) -> tuple[str, dict[str, Any]]:
    row = owner_rows(
        pipe.db, "SELECT status, report FROM deletion_requests WHERE target = :t", t=str(target)
    )[0]
    return row[0], row[1]


def _tasks(pipe: GraphPipeline, target: UUID) -> dict[str, tuple[str, bool]]:
    rows = owner_rows(
        pipe.db,
        "SELECT t.store, t.status, t.verified FROM deletion_tasks t"
        " JOIN deletion_requests r ON r.id = t.request_id WHERE r.target = :t",
        t=str(target),
    )
    return {r[0]: (r[1], r[2]) for r in rows}


def _ids(graph: GraphRepository, user: UUID) -> set[UUID]:
    nodes, edges = graph_snapshot(graph, user)
    return {cid for _, cid, _ in nodes} | {cid for _, cid, _ in edges}


def test_a_deleted_document_leaves_no_graph_residue(
    pipe: GraphPipeline, tenant: Tenant, script: Script, graph: GraphRepository
) -> None:
    proposal(script)
    item = upload(pipe, tenant, LINE, "proposal.txt")
    user = tenant.user_id
    mentions = graph.neighbours(user, NodeLabel.DOCUMENT, item, rel_types=[RelType.MENTIONS])
    assert mentions.items  # the document is in the graph, with its MENTIONS edges

    request_document_deletion(pipe.db.app, pipe.ctx(tenant), item, now=pipe.clock.now())
    pipe.drain()

    status, report = _request(pipe, item)
    assert status == "completed", report
    assert report["residue"] == {"postgres": 0, "chroma": 0, "neo4j": 0, "object": 0}  # E12
    assert report["unknown"] == [] and report["removed"]["neo4j"] == 1
    assert _tasks(pipe, item)["neo4j"] == ("done", True)
    # Checked independently of the coordinator's report.
    assert graph.residue(user, NodeLabel.DOCUMENT, [item]).count == 0
    assert graph.neighbours(user, NodeLabel.DOCUMENT, item).items == ()
    assert graph_snapshot(graph, user) == canonical_snapshot(pipe.db, user)


def test_with_neo4j_down_a_deletion_waits_for_the_graph(
    pipe: GraphPipeline,
    tenant: Tenant,
    script: Script,
    graph: GraphRepository,
    down: GraphRepository,
) -> None:
    proposal(script)
    item = upload(pipe, tenant, LINE, "proposal.txt")
    user = tenant.user_id
    pipe.use_graph(down)  # Neo4j goes away before the coordinator runs

    request_document_deletion(pipe.db.app, pipe.ctx(tenant), item, now=pipe.clock.now())
    pipe.drain()  # the coordinator fails verification and would be retried

    status, report = _request(pipe, item)
    assert status == "partially_failed"
    assert report["residue"]["neo4j"] == 1 and report["unknown"] == ["neo4j"]  # never 0
    assert sum(report["residue"].values()) == 1  # E12 is not zero while the graph is unknown
    assert _tasks(pipe, item)["neo4j"] == ("failed", False)
    assert item in _ids(graph, user)  # the node is still there, unseen by the app
    flagged = owner_rows(
        pipe.db,
        "SELECT state FROM projection_status WHERE user_id = :u AND canonical_id = :i",
        u=user,
        i=item,
    )
    assert [r[0] for r in flagged] == ["pending"]

    # Neo4j is back: the drain removes the node, then the graph verification completes it.
    pipe.clock.advance(timedelta(minutes=5))
    assert project_user(pipe.db.sync, graph, user_id=user, now=pipe.clock.now()).complete
    assert item not in _ids(graph, user)
    assert verify_graph_deletions(pipe.db.sync, graph, user_id=user, now=pipe.clock.now()) == 1
    status, report = _request(pipe, item)
    assert status == "completed", report
    assert sum(report["residue"].values()) == 0 and report["unknown"] == []
    assert _tasks(pipe, item)["neo4j"] == ("done", True)
    assert verify_graph_deletions(pipe.db.sync, graph, user_id=user, now=pipe.clock.now()) == 0


def test_a_deleted_person_leaves_no_graph_residue(
    pipe: GraphPipeline, tenant: Tenant, script: Script, graph: GraphRepository
) -> None:
    proposal(script)
    upload(pipe, tenant, LINE, "proposal.txt")
    user = tenant.user_id
    ayesha = entity_id(pipe, tenant, "Dr. Ayesha Malik")
    fyp = entity_id(pipe, tenant, "Final year project")
    assert graph.neighbours(user, NodeLabel.PROJECT, fyp, rel_types=[RelType.SUPERVISES]).items

    with _client(pipe, tenant, graph) as client:
        deleted = client.delete(f"/api/v1/entities/{ayesha}")
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["status"] == "completed"
    assert deleted.json()["residue"] == {"postgres": 0, "neo4j": 0}
    assert graph.residue(user, NodeLabel.PERSON, [ayesha]).count == 0
    assert (
        graph.neighbours(user, NodeLabel.PROJECT, fyp, rel_types=[RelType.SUPERVISES]).items == ()
    )
    _, report = _request(pipe, ayesha)
    assert report["graph"] == "enabled" and report["graph_targets"] == [["Person", str(ayesha)]]
    # The projector agrees: nothing of hers is left to remove or write.
    after = project_user(pipe.db.sync, graph, user_id=user, now=pipe.clock.now())
    assert after.complete and after.written == 0
    assert graph_snapshot(graph, user) == canonical_snapshot(pipe.db, user)


def test_a_person_deleted_while_neo4j_is_down_is_verified_later(
    pipe: GraphPipeline,
    tenant: Tenant,
    script: Script,
    graph: GraphRepository,
    down: GraphRepository,
) -> None:
    proposal(script)
    upload(pipe, tenant, LINE, "proposal.txt")
    user = tenant.user_id
    ayesha = entity_id(pipe, tenant, "Dr. Ayesha Malik")

    with _client(pipe, tenant, down) as client:
        deleted = client.delete(f"/api/v1/entities/{ayesha}")
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["status"] == "partially_failed"
    assert deleted.json()["residue"] == {"postgres": 0, "neo4j": 1}  # unknown, never 0
    assert _tasks(pipe, ayesha)["neo4j"] == ("pending", False)
    assert ayesha in _ids(graph, user)

    assert project_user(pipe.db.sync, graph, user_id=user, now=pipe.clock.now()).complete
    assert verify_graph_deletions(pipe.db.sync, graph, user_id=user, now=pipe.clock.now()) == 1
    status, report = _request(pipe, ayesha)
    assert status == "completed" and report["residue"] == {"postgres": 0, "neo4j": 0}
    assert graph.residue(user, NodeLabel.PERSON, [ayesha]).count == 0
