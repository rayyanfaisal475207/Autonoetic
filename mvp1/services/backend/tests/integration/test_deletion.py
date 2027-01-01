"""MVP1 5 deletion: immediate blocking, cross-store cleanup, E12 verification, tombstones."""

import dataclasses
import hashlib
import statistics
import time
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from autonoetic_contracts.ids import uuid7
from fastapi.testclient import TestClient
from sqlalchemy import text

from autonoetic.api.app import create_app
from autonoetic.config import Settings
from autonoetic.db.engine import tenant_transaction
from autonoetic.deletion.service import residue, run_deletion
from autonoetic.ingestion.service import add_version, upload_document
from autonoetic.projection.vector_store import ChromaVectorStore
from tests import docs_fixtures as f
from tests.integration.helpers import PASSWORD, START, Database, Tenant, make_tenant, owner_rows
from tests.integration.test_documents import upload
from tests.integration.test_pipeline import SYLLABUS_V1, SYLLABUS_V2, Pipeline

pytestmark = pytest.mark.integration


@pytest.fixture
def pipe(database: Database, chroma_url: str, tmp_path: Path) -> Pipeline:
    with database.owner.begin() as conn:  # ignore events left by other modules
        conn.execute(
            text("UPDATE outbox_events SET published_at = now() WHERE published_at IS NULL")
        )
    return Pipeline(database, chroma_url, tmp_path / "objects")


@pytest.fixture
def tenant(database: Database) -> Tenant:
    return make_tenant(database.app, START, label="del")


@pytest.fixture
def client(pipe: Pipeline, tenant: Tenant) -> Iterator[TestClient]:
    app = create_app(
        settings=Settings(environment="test"),
        engine=pipe.db.app,
        clock=pipe.clock,
        object_store=pipe.objects,
    )
    with TestClient(app) as c:
        assert (
            c.post(
                "/api/v1/auth/login", json={"email": tenant.email, "password": PASSWORD}
            ).status_code
            == 204
        )
        yield c


def _chunk_ids(pipe: Pipeline, item_id: object) -> list[str]:
    return [
        str(r[0])
        for r in owner_rows(
            pipe.db,
            "SELECT c.id FROM chunks c JOIN document_versions v ON v.id = c.document_version_id WHERE v.source_item_id = :i",
            i=item_id,
        )
    ]


def _eligible(pipe: Pipeline, tenant: Tenant, chunk_id: str, *, history: bool = False) -> bool:
    with tenant_transaction(pipe.db.app, tenant.user_id) as session:
        return bool(
            session.execute(
                text("SELECT chunk_eligible(:c, 'chat', :h)"), {"c": chunk_id, "h": history}
            ).scalar_one()
        )


def _keys(pipe: Pipeline, item_id: object) -> list[str]:
    return [
        r[0]
        for r in owner_rows(
            pipe.db, "SELECT object_key FROM artifacts WHERE source_item_id = :i", i=item_id
        )
    ]


# --- the full deletion path -------------------------------------------------------------------


def test_delete_blocks_immediately_then_leaves_zero_residue(
    pipe: Pipeline, tenant: Tenant, client: TestClient
) -> None:
    item = upload_document(
        pipe.db.app, pipe.objects, pipe.ctx(tenant), f.pdf_lines(SYLLABUS_V1), "s.pdf", now=START
    )
    pipe.drain()
    chunks, keys = _chunk_ids(pipe, item.item_id), _keys(pipe, item.item_id)
    assert chunks and keys and _eligible(pipe, tenant, chunks[0])

    accepted = client.delete(f"/api/v1/documents/{item.item_id}")
    assert accepted.status_code == 202
    request_id = accepted.json()["deletion_request_id"]
    # Blocked at once, before any cleanup ran.
    assert not _eligible(pipe, tenant, chunks[0]) and not _eligible(
        pipe, tenant, chunks[0], history=True
    )
    for path in (f"/api/v1/documents/{item.item_id}", f"/api/v1/documents/{item.item_id}/status"):
        assert client.get(path).status_code == 404
    assert client.get("/api/v1/documents").json() == []
    assert (
        client.delete(f"/api/v1/documents/{item.item_id}").json()["deletion_request_id"]
        == request_id
    )  # idempotent

    pipe.drain()  # the coordinator runs
    status = client.get(f"/api/v1/deletions/{request_id}").json()
    assert status["status"] == "completed" and status["verified_at"] is not None
    assert status["residue"] == {"postgres": 0, "chroma": 0, "neo4j": 0, "object": 0}
    assert {t["store"]: (t["status"], t["verified"]) for t in status["tasks"]} == {
        "chroma": ("done", True),
        "neo4j": ("done", True),  # the graph capability is off: nothing to remove
        "object": ("done", True),
        "postgres": ("done", True),
    }
    # E12, checked independently of the coordinator's own report.
    assert not (pipe.vectors.list_ids(pipe.collection(tenant)) & set(chunks))
    assert not any(pipe.objects.exists(k) for k in keys)
    for table, column in (
        ("source_items", "id"),
        ("artifacts", "source_item_id"),
        ("document_versions", "source_item_id"),
    ):
        assert (
            owner_rows(
                pipe.db, f"SELECT count(*) FROM {table} WHERE {column} = :i", i=item.item_id
            )[0][0]
            == 0
        )
    assert (
        owner_rows(pipe.db, "SELECT count(*) FROM chunks WHERE id = ANY(:c)", c=chunks)[0][0] == 0
    )
    assert (
        owner_rows(
            pipe.db, "SELECT count(*) FROM embedding_refs WHERE owner_id = ANY(:c)", c=chunks
        )[0][0]
        == 0
    )
    actions = [
        r[0]
        for r in owner_rows(
            pipe.db, "SELECT action FROM audit_log WHERE user_id = :u", u=tenant.user_id
        )
    ]
    assert "document.deletion_requested" in actions and "document.deletion_completed" in actions


def test_tombstone_makes_reupload_ask_first(
    pipe: Pipeline, tenant: Tenant, client: TestClient
) -> None:
    data = f.pdf_lines(SYLLABUS_V1)
    item = client.post(
        "/api/v1/documents", files={"file": ("s.pdf", data, "application/pdf")}
    ).json()
    client.delete(f"/api/v1/documents/{item['item_id']}")
    pipe.drain()
    tombstones = owner_rows(
        pipe.db, "SELECT kind, key_hash FROM tombstones WHERE user_id = :u", u=tenant.user_id
    )
    assert ("content_hash", hashlib.sha256(data).hexdigest()) in [tuple(t) for t in tombstones]
    assert any(t.kind == "provider_item" for t in tombstones)
    again = client.post("/api/v1/documents", files={"file": ("s.pdf", data, "application/pdf")})
    assert again.status_code == 409 and again.json()["code"] == "previously_deleted"
    confirmed = client.post(
        "/api/v1/documents",
        files={"file": ("s.pdf", data, "application/pdf")},
        data={"confirm_reupload": "true"},
    )
    assert confirmed.status_code == 201


def test_every_version_is_deleted(pipe: Pipeline, tenant: Tenant, client: TestClient) -> None:
    v1 = upload_document(
        pipe.db.app, pipe.objects, pipe.ctx(tenant), f.pdf_lines(SYLLABUS_V1), "s.pdf", now=START
    )
    pipe.drain()
    add_version(
        pipe.db.app,
        pipe.objects,
        pipe.ctx(tenant),
        v1.item_id,
        f.pdf_lines(SYLLABUS_V2),
        "s2.pdf",
        now=START,
    )
    pipe.drain()
    chunks, keys = _chunk_ids(pipe, v1.item_id), _keys(pipe, v1.item_id)
    assert len(keys) == 2
    client.delete(f"/api/v1/documents/{v1.item_id}")
    pipe.drain()
    assert not (pipe.vectors.list_ids(pipe.collection(tenant)) & set(chunks))
    assert not any(pipe.objects.exists(k) for k in keys)


def test_deleting_before_parsing_leaves_nothing_behind(
    pipe: Pipeline, tenant: Tenant, client: TestClient
) -> None:
    item = upload_document(
        pipe.db.app, pipe.objects, pipe.ctx(tenant), f.TXT_UTF8, "n.txt", now=START
    )
    request_id = client.delete(f"/api/v1/documents/{item.item_id}").json()["deletion_request_id"]
    pipe.drain()  # parse event and deletion event in the same batch
    assert "parser" in pipe.ran  # the parser saw the event but skipped the deleted item
    assert client.get(f"/api/v1/deletions/{request_id}").json()["status"] == "completed"
    assert (
        owner_rows(pipe.db, "SELECT count(*) FROM chunks WHERE user_id = :u", u=tenant.user_id)[0][
            0
        ]
        == 0
    )


def test_other_documents_are_untouched(pipe: Pipeline, tenant: Tenant, client: TestClient) -> None:
    keep = upload_document(
        pipe.db.app, pipe.objects, pipe.ctx(tenant), f.TXT_UTF8, "keep.txt", now=START
    )
    drop = upload_document(
        pipe.db.app, pipe.objects, pipe.ctx(tenant), f.pdf_lines(SYLLABUS_V1), "drop.pdf", now=START
    )
    pipe.drain()
    kept = _chunk_ids(pipe, keep.item_id)
    client.delete(f"/api/v1/documents/{drop.item_id}")
    pipe.drain()
    assert set(kept) <= pipe.vectors.list_ids(pipe.collection(tenant))
    assert all(_eligible(pipe, tenant, c) for c in kept)
    assert [d["id"] for d in client.get("/api/v1/documents").json()] == [str(keep.item_id)]


# --- eligibility ------------------------------------------------------------------------------


def test_old_versions_are_excluded_from_current_retrieval(pipe: Pipeline, tenant: Tenant) -> None:
    v1 = upload_document(
        pipe.db.app, pipe.objects, pipe.ctx(tenant), f.pdf_lines(SYLLABUS_V1), "s.pdf", now=START
    )
    pipe.drain()
    old = _chunk_ids(pipe, v1.item_id)
    add_version(
        pipe.db.app,
        pipe.objects,
        pipe.ctx(tenant),
        v1.item_id,
        f.pdf_lines(SYLLABUS_V2),
        "s2.pdf",
        now=START,
    )
    pipe.drain()
    new = [c for c in _chunk_ids(pipe, v1.item_id) if c not in old]
    assert all(not _eligible(pipe, tenant, c) for c in old)  # superseded version
    assert all(
        _eligible(pipe, tenant, c, history=True) for c in old
    )  # still answers history questions
    assert new and all(_eligible(pipe, tenant, c) for c in new)


# --- failures are retried until verification passes -------------------------------------------


class FlakyVectors:
    """Fails deletes until told otherwise; delegates everything else."""

    def __init__(self, inner: ChromaVectorStore) -> None:
        self.inner, self.fail = inner, True

    def delete(self, collection: str, ids: Sequence[str]) -> None:
        if self.fail:
            raise ConnectionError("chroma unavailable")
        self.inner.delete(collection, ids)

    def __getattr__(self, name: str) -> Any:
        return getattr(self.inner, name)


def test_a_failed_store_is_reported_and_retried(
    pipe: Pipeline, tenant: Tenant, client: TestClient
) -> None:
    item = upload_document(
        pipe.db.app, pipe.objects, pipe.ctx(tenant), f.pdf_lines(SYLLABUS_V1), "s.pdf", now=START
    )
    pipe.drain()
    chunks = _chunk_ids(pipe, item.item_id)
    request_id = UUID(
        client.delete(f"/api/v1/documents/{item.item_id}").json()["deletion_request_id"]
    )
    flaky = FlakyVectors(pipe.vectors)
    first = run_deletion(
        pipe.db.sync,
        pipe.objects,
        flaky,
        user_id=tenant.user_id,
        request_id=request_id,
        model_versions=[pipe.embedder.model_version],
        now=START,
    )
    assert first.status == "partially_failed" and first.residue["chroma"] == len(chunks)
    status = client.get(f"/api/v1/deletions/{request_id}").json()
    assert status["status"] == "partially_failed"
    assert {t["store"]: t["status"] for t in status["tasks"]}["chroma"] == "failed"
    flaky.fail = False  # Chroma is back; the retry finds the targets recorded in the report
    second = run_deletion(
        pipe.db.sync,
        pipe.objects,
        flaky,
        user_id=tenant.user_id,
        request_id=request_id,
        model_versions=[pipe.embedder.model_version],
        now=START,
    )
    assert second.status == "completed" and second.residue == {
        "postgres": 0,
        "chroma": 0,
        "neo4j": 0,
        "object": 0,
    }
    assert residue(
        pipe.db.sync,
        pipe.objects,
        pipe.vectors,
        user_id=tenant.user_id,
        item_id=item.item_id,
        chunk_ids=chunks,
        object_keys=[],
        collections=[pipe.collection(tenant)],
    ) == {"postgres": 0, "chroma": 0, "neo4j": 0, "object": 0}


def test_deletion_status_is_tenant_scoped(
    pipe: Pipeline, tenant: Tenant, client: TestClient, database: Database
) -> None:
    other = make_tenant(database.app, START, label="del-other")
    theirs = upload_document(
        pipe.db.app, pipe.objects, pipe.ctx(other), f.TXT_UTF8, "t.txt", now=START
    )
    assert client.delete(f"/api/v1/documents/{theirs.item_id}").status_code == 404
    assert (
        owner_rows(pipe.db, "SELECT status FROM source_items WHERE id = :i", i=theirs.item_id)[0][0]
        == "active"
    )
    assert client.get("/api/v1/deletions").json() == []


# --- source scope and the user's retry (REQ-4.21-01, TC-4.21-01) ------------------------------


def _upload_source(pipe: Pipeline, tenant: Tenant) -> UUID:
    rows = owner_rows(
        pipe.db,
        "SELECT id FROM sources WHERE user_id = :u AND source_type = 'upload'",
        u=tenant.user_id,
    )
    return UUID(str(rows[0][0]))


def _uploaded(pipe: Pipeline, tenant: Tenant, count: int) -> list[UUID]:
    items = [
        upload_document(
            pipe.db.app,
            pipe.objects,
            pipe.ctx(tenant),
            f.pdf_lines([[f"Week {i} reading notes."], *SYLLABUS_V1]),
            f"notes-{i}.pdf",
            now=START,
        ).item_id
        for i in range(count)
    ]
    pipe.drain()
    return items


def test_source_deletion_blocks_at_once_then_leaves_zero_residue(
    pipe: Pipeline, tenant: Tenant, client: TestClient, capsys: pytest.CaptureFixture[str]
) -> None:
    """ "Delete this source's data": every item blocked within 1 s (PERF-10), one source request
    over the item requests, completed only at zero residue in every store (E12)."""
    items = _uploaded(pipe, tenant, 3)
    chunks = {i: _chunk_ids(pipe, i) for i in items}
    keys = [k for i in items for k in _keys(pipe, i)]
    assert all(chunks.values()) and keys
    source = _upload_source(pipe, tenant)

    started = time.perf_counter()
    accepted = client.post(f"/api/v1/sources/{source}/deletion")  # blocked when it returns
    block_s = time.perf_counter() - started
    assert accepted.status_code == 202, accepted.text
    assert all(not _eligible(pipe, tenant, c) for cs in chunks.values() for c in cs)
    assert block_s < 1.0  # PERF-10: canonical use blocked within 1 s
    body = accepted.json()
    assert (body["scope"], body["target"], body["status"]) == ("source", str(source), "pending")
    assert body["items"] == 3 and body["items_completed"] == 0 and body["retryable"] is True
    assert client.get("/api/v1/documents").json() == []
    again = client.post(f"/api/v1/sources/{source}/deletion").json()
    assert again["id"] == body["id"]  # asking again while it runs is the same request

    started = time.perf_counter()
    pipe.drain()  # the coordinator runs the source request and its item requests
    lag_s = time.perf_counter() - started
    status = client.get(f"/api/v1/deletions/{body['id']}").json()
    assert status["status"] == "completed" and status["verified_at"] is not None
    assert status["residue"] == {"postgres": 0, "chroma": 0, "neo4j": 0, "object": 0}
    assert status["items_completed"] == 3 and status["retryable"] is False
    assert {t["store"]: t["verified"] for t in status["tasks"]} == dict.fromkeys(
        ("chroma", "neo4j", "object", "postgres"), True
    )
    children = [d for d in client.get("/api/v1/deletions").json() if d["scope"] == "item"]
    assert len(children) == 3 and {d["parent_id"] for d in children} == {body["id"]}
    assert {d["status"] for d in children} == {"completed"}
    # E12, checked independently of the coordinator's report.
    every = {c for cs in chunks.values() for c in cs}
    assert not (pipe.vectors.list_ids(pipe.collection(tenant)) & every)
    assert not any(pipe.objects.exists(k) for k in keys)
    left = owner_rows(pipe.db, "SELECT count(*) FROM source_items WHERE source_id = :s", s=source)
    assert left[0][0] == 0
    assert (
        owner_rows(pipe.db, "SELECT count(*) FROM chunks WHERE id = ANY(:c)", c=list(every))[0][0]
        == 0
    )
    actions = {
        r[0]
        for r in owner_rows(
            pipe.db, "SELECT action FROM audit_log WHERE user_id = :u", u=tenant.user_id
        )
    }
    assert {"source.deletion_requested", "source.deletion_completed"} <= actions
    # The upload source has no connector: it is open again, empty.
    assert upload(client, f.text_pdf("A fresh start."), "fresh.pdf").status_code == 201
    with capsys.disabled():
        print(
            f"\nsource deletion: blocked in {block_s * 1000:.0f} ms;"
            f" cleanup of 3 documents verified in {lag_s:.1f} s"
        )


def test_a_failed_source_deletion_is_retried_by_the_user(
    pipe: Pipeline, tenant: Tenant, client: TestClient
) -> None:
    """REQ-4.21-01: a request that failed shows ``partially_failed`` with a retry; the user's
    retry queues it again (an item request through its source request); a completed request
    cannot be retried."""
    _uploaded(pipe, tenant, 2)
    source = _upload_source(pipe, tenant)
    request = client.post(f"/api/v1/sources/{source}/deletion").json()
    flaky = FlakyVectors(pipe.vectors)
    healthy = pipe.deps
    pipe.deps = dataclasses.replace(healthy, vectors=flaky)
    pipe.drain()  # Chroma is down: the coordinator reports what is left
    status = client.get(f"/api/v1/deletions/{request['id']}").json()
    assert status["status"] == "partially_failed" and status["retryable"] is True
    assert status["residue"]["chroma"] > 0
    assert {t["store"]: t["status"] for t in status["tasks"]}["chroma"] == "failed"
    child = next(d for d in client.get("/api/v1/deletions").json() if d["scope"] == "item")
    assert child["parent_id"] == request["id"] and child["retryable"] is True

    flaky.fail = False  # Chroma is back
    pipe.deps = healthy
    retried = client.post(f"/api/v1/deletions/{child['id']}/retry")
    assert retried.status_code == 202, retried.text
    pipe.drain()
    status = client.get(f"/api/v1/deletions/{request['id']}").json()
    assert status["status"] == "completed"
    assert status["residue"] == {"postgres": 0, "chroma": 0, "neo4j": 0, "object": 0}
    assert client.post(f"/api/v1/deletions/{request['id']}/retry").status_code == 409
    actions = [
        r[0]
        for r in owner_rows(
            pipe.db, "SELECT action FROM audit_log WHERE user_id = :u", u=tenant.user_id
        )
    ]
    assert "source.deletion_incomplete" in actions and "deletion.retry_requested" in actions


def test_source_deletion_is_tenant_scoped(
    pipe: Pipeline, tenant: Tenant, client: TestClient, database: Database
) -> None:
    other = make_tenant(database.app, START, label="del-src-other")
    theirs = _upload_source(pipe, other)
    assert client.post(f"/api/v1/sources/{theirs}/deletion").status_code == 404
    assert client.post(f"/api/v1/deletions/{uuid7(START)}/retry").status_code == 404


def test_deletion_latency(
    pipe: Pipeline, tenant: Tenant, client: TestClient, capsys: pytest.CaptureFixture[str]
) -> None:
    """PERF-10: deletion blocks canonical use within 1 s; derived-store cleanup within 24 h,
    target 15 min (recorded; asserted loosely, like the upload acknowledgement)."""
    items = _uploaded(pipe, tenant, 10)
    blocks, lags = [], []
    for item in items:
        chunk = _chunk_ids(pipe, item)[0]
        started = time.perf_counter()
        assert client.delete(f"/api/v1/documents/{item}").status_code == 202
        blocks.append(time.perf_counter() - started)  # blocked when the request returns
        assert not _eligible(pipe, tenant, chunk)
        pipe.drain()  # the coordinator removes and verifies every store
        lags.append(time.perf_counter() - started)
    statuses = {d["status"] for d in client.get("/api/v1/deletions").json()}
    assert statuses == {"completed"}
    block_p95 = statistics.quantiles(blocks, n=20)[-1]
    lag_p95 = statistics.quantiles(lags, n=20)[-1]
    with capsys.disabled():
        print(
            f"\ndeletion: blocked p95 = {block_p95 * 1000:.0f} ms; cleanup verified p95 ="
            f" {lag_p95:.2f} s over 10 documents"
        )
    assert block_p95 < 1.0
    assert lag_p95 < 15 * 60  # the 15-minute target; the requirement is 24 hours
