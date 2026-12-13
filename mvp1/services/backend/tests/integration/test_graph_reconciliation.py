"""Graph reconciliation, full rebuild and the re-embed backfill (MVP2 3; REQ-4.8-10, -11;
TC-4.3-06).

* A graph built incrementally through merges, an unmerge, a correction and a document
  deletion equals a full rebuild from PostgreSQL (node and edge sets by canonical ID and row
  version).
* Nightly reconciliation finds missing, stale and orphaned graph items, repairs them, counts
  orphans of deleted data, and records the run for store ``neo4j``.
* ``--store chroma --reembed``: every chunk re-embedded with the new model, the old model's
  collection and records gone, retrieval on the new model working.
"""

from datetime import timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from autonoetic.db.engine import tenant_transaction
from autonoetic.deletion.service import request_document_deletion
from autonoetic.projection.embeddings import HashingEmbedder
from autonoetic.projection.graph.model import NodeLabel
from autonoetic.projection.graph.reconcile import rebuild_graph, reconcile_graph
from autonoetic.projection.graph.repository import GraphRepository
from autonoetic.projection.nightly import nightly_reconcilers, reconcile_nightly
from autonoetic.projection.reconcile import latest_drift, reconcile_user, reembed_user
from autonoetic.projection.vector_store import chunk_collection
from autonoetic.retrieval.query import plan_query
from autonoetic.retrieval.retrievers import semantic_chunks
from tests.integration.graph_helpers import GraphPipeline, canonical_snapshot, graph_snapshot
from tests.integration.helpers import Database, Tenant, owner_rows
from tests.integration.test_graph_projection import LINE, entity_id, proposal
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

ROSTER = "Lab roster: Sara Iqbal is a member of the AI Lab."
STANDUP = "Standup notes: Hamza Riaz works on the final year project."


@pytest.fixture
def pipe(
    database: Database, chroma_url: str, tmp_path: Path, script: Script, graph: GraphRepository
) -> GraphPipeline:
    with database.owner.begin() as conn:
        conn.execute(
            text("UPDATE outbox_events SET published_at = now() WHERE published_at IS NULL")
        )
    return GraphPipeline(database, chroma_url, tmp_path / "objects", graph, script)


def _world(script: Script) -> None:
    proposal(script)
    script.on(
        "Lab roster",
        {
            "document_kind": "participant",
            "entities": [
                entity("e1", "Sara Iqbal", "person", ROSTER),
                entity("e2", "AI Lab", "organization", ROSTER),
            ],
            "claims": [claim("e1", "member_of", ROSTER, object="e2")],
        },
    )
    script.on(
        "Standup notes",
        {
            "document_kind": "participant",
            "entities": [
                entity("e1", "Hamza Riaz", "person", STANDUP),
                entity("e2", "Final year project", "project", STANDUP),
            ],
            "claims": [claim("e1", "works_on", STANDUP, object="e2")],
        },
    )


def test_a_rebuild_equals_the_incremental_graph(
    pipe: GraphPipeline, tenant: Tenant, script: Script, client: TestClient, graph: GraphRepository
) -> None:
    _world(script)
    upload(pipe, tenant, LINE, "proposal.txt")
    roster = upload(pipe, tenant, ROSTER, "roster.txt")
    upload(pipe, tenant, STANDUP, "standup.txt")
    sara, hamza = entity_id(pipe, tenant, "Sara Iqbal"), entity_id(pipe, tenant, "Hamza Riaz")

    # The user says Hamza is Sara: Hamza's WORKS_ON edge moves to Sara ...
    pipe.clock.advance(timedelta(minutes=1))
    merged = client.post(f"/api/v1/entities/{sara}/merge", json={"merge_entity_id": str(hamza)})
    assert merged.status_code == 200, merged.text
    pipe.drain()
    assert graph_snapshot(graph, tenant.user_id) == canonical_snapshot(pipe.db, tenant.user_id)
    assert graph.residue(tenant.user_id, NodeLabel.PERSON, [hamza]).count == 0
    # ... and back again on unmerge (the relationship's endpoints change, its ID does not).
    pipe.clock.advance(timedelta(minutes=1))
    unmerged = client.post(f"/api/v1/entities/{hamza}/unmerge")
    assert unmerged.status_code == 200, unmerged.text
    pipe.drain()
    assert graph.residue(tenant.user_id, NodeLabel.PERSON, [hamza]).count == 1

    # A correction (a superseded relationship version) and a document deletion.
    fact = next(
        f for f in client.get("/api/v1/memory/facts").json() if f["predicate"] == "supervised_by"
    )
    corrected = client.post(
        f"/api/v1/memory/facts/{fact['id']}/corrections", json={"value": "Dr. Imran Shah"}
    )
    assert corrected.status_code == 200, corrected.text
    request_document_deletion(pipe.db.app, pipe.ctx(tenant), roster, now=pipe.clock.now())
    pipe.drain()

    incremental = graph_snapshot(graph, tenant.user_id)
    assert incremental == canonical_snapshot(pipe.db, tenant.user_id)
    assert (NodeLabel.DOCUMENT.value, roster) not in {(lbl, cid) for lbl, cid, _ in incremental[0]}
    assert {v for rel, _, v in incremental[1] if rel == "SUPERVISES"} == {1, 2}

    rebuilt = rebuild_graph(pipe.db.sync, graph, user_id=tenant.user_id, now=pipe.clock.now())
    assert rebuilt.complete
    assert graph_snapshot(graph, tenant.user_id) == incremental
    assert rebuilt.written == len(incremental[0]) + len(incremental[1])


def test_reconciliation_repairs_missing_stale_and_orphaned_items(
    pipe: GraphPipeline, tenant: Tenant, script: Script, client: TestClient, graph: GraphRepository
) -> None:
    _world(script)
    item = upload(pipe, tenant, LINE, "proposal.txt")
    upload(pipe, tenant, STANDUP, "standup.txt")
    user = tenant.user_id
    ayesha = entity_id(pipe, tenant, "Dr. Ayesha Malik")
    fyp = entity_id(pipe, tenant, "Final year project")
    expected = canonical_snapshot(pipe.db, user)

    # Drift by hand, behind the projector's back:
    assert graph.delete_nodes(user, NodeLabel.DOCUMENT, [item]).count == 1  # missing (+ edges)
    assert graph.upsert_node(user, NodeLabel.PROJECT, fyp, row_version=99).applied  # stale
    ghost = uuid4()  # orphan of data PostgreSQL never had (or lost): deleted data
    assert graph.upsert_node(user, NodeLabel.PERSON, ghost, row_version=1).applied
    hamza = entity_id(pipe, tenant, "Hamza Riaz")

    result = reconcile_graph(pipe.db.sync, graph, user_id=user, now=pipe.clock.now())

    mentions = sum(1 for rel, _, _ in expected[1] if rel in ("MENTIONS", "ABOUT_TOPIC"))
    assert result.missing >= 1 + 1  # the document and at least one of its edges
    assert (result.stale, result.orphaned, result.deleted_orphans) == (1, 1, 1)
    assert result.checked == len(expected[0]) + len(expected[1])
    assert result.drift > 0 and mentions > 0
    assert graph_snapshot(graph, user) == expected
    with tenant_transaction(pipe.db.sync, user) as session:
        assert latest_drift(session, "neo4j") == pytest.approx(result.drift)

    # The nightly job reconciles both stores; the graph is clean now.
    reconcilers = nightly_reconcilers(pipe.db.sync, pipe.vectors, pipe.embedder, graph)
    assert [r.store for r in reconcilers] == ["chroma", "neo4j"]
    night = reconcile_nightly(
        pipe.db.sync, reconcilers, user_id=user, now=pipe.clock.now() + timedelta(days=1)
    )
    assert night["neo4j"] is not None and night["neo4j"].drift == 0.0
    assert night["chroma"] is not None and night["chroma"].drift == 0.0
    # An orphan of a merged person is removed but is not deleted data.
    pipe.clock.advance(timedelta(minutes=1))
    other = entity_id(pipe, tenant, "Bilal Ahmed")
    merged = client.post(f"/api/v1/entities/{other}/merge", json={"merge_entity_id": str(hamza)})
    assert merged.status_code == 200, merged.text
    pipe.drain()
    assert graph.upsert_node(user, NodeLabel.PERSON, hamza, row_version=1).applied
    again = reconcile_graph(pipe.db.sync, graph, user_id=user, now=pipe.clock.now())
    assert (again.orphaned, again.deleted_orphans) == (1, 0)
    assert ayesha in {cid for _, cid, _ in graph_snapshot(graph, user)[0]}


@pytest.fixture
def small_embedder() -> HashingEmbedder:
    return HashingEmbedder(dimension=128)


def test_reembed_moves_every_chunk_to_the_new_model_and_retires_the_old(
    pipe: GraphPipeline, tenant: Tenant, script: Script, small_embedder: HashingEmbedder
) -> None:
    """TC-4.3-06: an embedding model change, re-embedded with ``--reembed``."""
    proposal(script)
    upload(pipe, tenant, LINE, "proposal.txt")
    upload(pipe, tenant, STANDUP, "standup.txt")
    user = tenant.user_id
    old_model, new_model = pipe.embedder.model_version, small_embedder.model_version
    assert old_model != new_model
    old = chunk_collection(user, old_model)
    chunks = {
        str(r[0]) for r in owner_rows(pipe.db, "SELECT id FROM chunks WHERE user_id = :u", u=user)
    }
    assert pipe.vectors.list_ids(old) == chunks

    result = reembed_user(
        pipe.db.sync, pipe.vectors, small_embedder, user_id=user, now=pipe.clock.now()
    )

    assert result.projected == len(chunks) and result.dropped_collections == (old,)
    assert result.removed_refs == len(chunks)
    new = chunk_collection(user, new_model)
    stored = pipe.vectors.get(new, sorted(chunks))
    assert set(stored) == chunks
    assert {meta["embedding_model_version"] for _, meta in stored.values()} == {new_model}
    assert all(len(vector) == 128 for vector, _ in stored.values())
    assert pipe.vectors.list_ids(old) == set()  # the old model's collection is gone
    refs = owner_rows(
        pipe.db,
        "SELECT DISTINCT embedding_model_version FROM embedding_refs WHERE user_id = :u",
        u=user,
    )
    assert [r[0] for r in refs] == [new_model]
    plan = plan_query("who supervises the project?", now=pipe.clock.now(), timezone="UTC")
    hits = semantic_chunks(pipe.vectors, small_embedder, user, plan, k=5)
    assert hits and {str(h.id) for h in hits} <= chunks
    # Reconciliation on the new model finds nothing to repair.
    after = reconcile_user(
        pipe.db.sync, pipe.vectors, small_embedder, user_id=user, now=pipe.clock.now()
    )
    assert (after.checked, after.drift) == (len(chunks), 0.0)
