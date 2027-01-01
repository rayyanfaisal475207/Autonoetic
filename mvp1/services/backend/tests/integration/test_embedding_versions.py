"""A version is searchable only once every chunk is embedded (REQ-4.3-12), and one embedding
model is active per deployment, switched only when the re-embed is complete (REQ-4.3-13)."""

import dataclasses
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import text

from autonoetic.deletion.service import request_document_deletion
from autonoetic.ingestion.service import upload_document
from autonoetic.projection.embedding_versions import (
    ActiveEmbedder,
    active_version,
    start_building,
    versions,
)
from autonoetic.projection.embeddings import HashingEmbedder
from autonoetic.projection.reconcile import (
    rebuild_user,
    reembed_deployment,
    unembedded_chunks,
)
from autonoetic.projection.vector_store import ChromaVectorStore, chunk_collection
from autonoetic.retrieval.query import plan_query
from autonoetic.retrieval.retrievers import semantic_chunks
from tests import docs_fixtures as f
from tests.integration.helpers import START, Database, Tenant, make_tenant, owner_rows
from tests.integration.test_pipeline import SYLLABUS_V1, Pipeline

pytestmark = pytest.mark.integration

NOTE = b"The supervisor meeting moved to Thursday at 3pm in room B-12.\n"


@pytest.fixture
def pipe(database: Database, chroma_url: str, tmp_path: Path) -> Iterator[Pipeline]:
    with database.owner.begin() as conn:  # ignore events left by other modules
        conn.execute(
            text("UPDATE outbox_events SET published_at = now() WHERE published_at IS NULL")
        )
        saved = conn.execute(text("SELECT * FROM embedding_versions")).mappings().all()
    yield Pipeline(database, chroma_url, tmp_path / "objects")
    # The database is shared by the session: put the deployment's models back as they were.
    with database.owner.begin() as conn:
        conn.execute(text("DELETE FROM embedding_versions"))
        for row in saved:
            conn.execute(
                text(
                    "INSERT INTO embedding_versions VALUES (:model_version, :embedder,"
                    " :dimension, :server_url, :status, :created_at, :activated_at, :retired_at)"
                ),
                dict(row),
            )


@pytest.fixture
def tenant(database: Database) -> Tenant:
    return make_tenant(database.app, START, label="embed")


class DownVectors:
    """A vector store whose writes fail (the projector can't embed anything)."""

    def __init__(self, inner: ChromaVectorStore) -> None:
        self.inner = inner

    def upsert(self, *args: Any, **kwargs: Any) -> None:
        raise ConnectionError("chroma unavailable")

    def __getattr__(self, name: str) -> Any:
        return getattr(self.inner, name)


def _version(pipe: Pipeline, item_id: UUID) -> Any:
    return owner_rows(
        pipe.db,
        "SELECT v.id, v.parse_status, v.searchable, (SELECT count(*) FROM chunks c"
        " WHERE c.document_version_id = v.id) AS chunks FROM document_versions v"
        " WHERE v.source_item_id = :i",
        i=item_id,
    )[0]


def _eligible(pipe: Pipeline, tenant: Tenant, version_id: UUID) -> bool:
    rows = owner_rows(
        pipe.db,
        "SELECT 1 FROM document_versions v WHERE v.id = :v AND v.searchable",
        v=version_id,
    )
    return bool(rows)


def test_a_version_is_searchable_only_once_every_chunk_is_embedded(
    pipe: Pipeline, tenant: Tenant
) -> None:
    """REQ-4.3-12, with a delayed projector: parsing alone never makes a version searchable."""
    real = pipe.deps
    pipe.deps = dataclasses.replace(real, vectors=DownVectors(pipe.vectors))
    item = upload_document(
        pipe.db.app, pipe.objects, pipe.ctx(tenant), f.pdf_lines(SYLLABUS_V1), "s.pdf", now=START
    )
    pipe.drain()  # parsed; the projection fails and stays queued
    version = _version(pipe, item.item_id)
    assert version.parse_status == "parsed" and version.chunks > 0
    assert version.searchable is False
    assert not _eligible(pipe, tenant, version.id)
    refs = owner_rows(
        pipe.db,
        "SELECT DISTINCT status FROM embedding_refs WHERE user_id = :u",
        u=tenant.user_id,
    )
    assert [r.status for r in refs] == ["failed"]

    pipe.deps = real  # the vector store is back: the queued projection completes
    pipe.drain()
    version = _version(pipe, item.item_id)
    assert version.searchable is True
    unembedded = unembedded_chunks(
        pipe.db.sync, user_id=tenant.user_id, model_version=pipe.embedder.model_version
    )
    assert unembedded == 0


def test_a_version_without_text_never_becomes_searchable(pipe: Pipeline, tenant: Tenant) -> None:
    item = upload_document(
        pipe.db.app, pipe.objects, pipe.ctx(tenant), b"   \n", "empty.txt", now=START
    )
    pipe.drain()
    version = _version(pipe, item.item_id)
    assert version.chunks == 0 and version.searchable is False


def _hits(pipe: Pipeline, embedder: Any, tenant: Tenant, question: str) -> set[str]:
    plan = plan_query(question, now=pipe.clock.now(), timezone="UTC")
    return {str(h.id) for h in semantic_chunks(pipe.vectors, embedder, tenant.user_id, plan, k=5)}


def _chunks(pipe: Pipeline, tenant: Tenant) -> set[str]:
    return {
        str(r[0])
        for r in owner_rows(pipe.db, "SELECT id FROM chunks WHERE user_id = :u", u=tenant.user_id)
    }


def test_the_active_model_switches_only_when_every_user_is_re_embedded(
    pipe: Pipeline, tenant: Tenant, database: Database
) -> None:
    """REQ-4.3-13: configuring a new model never moves retrieval onto a part-built index."""
    other = make_tenant(database.app, START, label="embed2")
    for who, name in ((tenant, "a.txt"), (other, "b.txt")):
        upload_document(pipe.db.app, pipe.objects, pipe.ctx(who), NOTE, name, now=START)
    pipe.drain()
    old = pipe.embedder.model_version
    with pipe.db.sync.begin() as conn:
        assert (active := active_version(conn)) is not None and active.model_version == old

    # The operator configures a new model and starts the re-embed.
    new = HashingEmbedder(128)
    with pipe.db.sync.begin() as conn:
        start_building(conn, new, pipe.clock.now())
    reading = ActiveEmbedder(pipe.db.app, new, ttl_s=0)
    assert reading.model_version == old  # retrieval keeps the complete index
    before = _chunks(pipe, tenant)
    assert _hits(pipe, reading, tenant, "when is the supervisor meeting?") <= before

    # Uploaded while the new model is built: embedded with both, searchable on the active one.
    pipe.deps = dataclasses.replace(pipe.deps, embedder=new)
    during = upload_document(
        pipe.db.app,
        pipe.objects,
        pipe.ctx(tenant),
        b"Room B-12 has a projector.\n",
        "c.txt",
        now=START,
    )
    pipe.drain()
    version = _version(pipe, during.item_id)
    assert version.searchable is True
    models = owner_rows(
        pipe.db,
        "SELECT DISTINCT r.embedding_model_version FROM embedding_refs r JOIN chunks c"
        " ON c.id = r.owner_id WHERE c.document_version_id = :v AND r.status = 'projected'",
        v=version.id,
    )
    assert sorted(m[0] for m in models) == sorted([old, new.model_version])

    # Re-embedding one user of two switches nothing.
    partial = reembed_deployment(
        pipe.db.sync, pipe.vectors, new, users=[tenant.user_id],
        every_user=[tenant.user_id, other.user_id], now=pipe.clock.now(),
    )  # fmt: skip
    assert partial.switched is False and partial.incomplete == (other.user_id,)
    assert reading.model_version == old
    assert pipe.vectors.list_ids(chunk_collection(tenant.user_id, old)) == _chunks(pipe, tenant)

    # The last user is done: now retrieval switches, and the old model is retired and dropped.
    done = reembed_deployment(
        pipe.db.sync, pipe.vectors, new, users=[other.user_id],
        every_user=[tenant.user_id, other.user_id], now=pipe.clock.now(),
    )  # fmt: skip
    assert done.switched is True and done.retired == old and done.dropped_collections == 2
    assert reading.model_version == new.model_version
    with pipe.db.sync.begin() as conn:
        statuses = {v.model_version: v.status for v in versions(conn)}
    assert statuses[old] == "retired" and statuses[new.model_version] == "active"
    assert pipe.vectors.list_ids(chunk_collection(tenant.user_id, old)) == set()
    hits = _hits(pipe, reading, tenant, "when is the supervisor meeting?")
    assert hits and hits <= _chunks(pipe, tenant)


def test_deletion_during_a_model_change_clears_both_models(pipe: Pipeline, tenant: Tenant) -> None:
    item = upload_document(pipe.db.app, pipe.objects, pipe.ctx(tenant), NOTE, "n.txt", now=START)
    pipe.drain()
    new = HashingEmbedder(64)
    with pipe.db.sync.begin() as conn:
        start_building(conn, new, pipe.clock.now())
    # The user's chunks are embedded with the new model; the switch has not happened yet.
    rebuild_user(pipe.db.sync, pipe.vectors, new, user_id=tenant.user_id, now=pipe.clock.now())
    chunks: Sequence[str] = sorted(_chunks(pipe, tenant))
    assert set(pipe.vectors.get(chunk_collection(tenant.user_id, new.model_version), chunks))
    request_document_deletion(pipe.db.app, pipe.ctx(tenant), item.item_id, now=START)
    pipe.drain()
    for model in (pipe.embedder.model_version, new.model_version):
        collection = chunk_collection(tenant.user_id, model)
        assert pipe.vectors.list_ids(collection) == set(), model
    with pipe.db.sync.begin() as conn:
        statuses = {v.model_version: v.status for v in versions(conn)}
    assert statuses[new.model_version] == "building"  # still mid-change
    request = owner_rows(
        pipe.db,
        "SELECT status, report FROM deletion_requests WHERE user_id = :u",
        u=tenant.user_id,
    )
    assert [r.status for r in request] == ["completed"]
    assert sum(request[0].report["residue"].values()) == 0  # E12
