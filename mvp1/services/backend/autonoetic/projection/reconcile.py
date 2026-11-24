"""Reconcile the vector index with PostgreSQL, or rebuild it (MVP1 3).

* ``reconcile_user``: compare canonical chunks with the index. Re-project missing or stale
  vectors (content hash or model mismatch) and delete orphans (vectors with no canonical chunk).
  Each run is recorded in ``reconciliation_runs``.
* ``rebuild_user``: drop the user's collection and project every chunk again from PostgreSQL.
"""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from autonoetic_contracts.ids import uuid7
from sqlalchemy import Engine

from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import ReconciliationRun
from autonoetic.projection.chunks import load_items, project_items
from autonoetic.projection.embeddings import Embedder
from autonoetic.projection.vector_store import VectorStore, chunk_collection


@dataclass(frozen=True)
class ReconcileResult:
    checked: int
    missing: int
    stale: int
    orphaned: int
    repaired: int


def reconcile_user(
    engine: Engine, store: VectorStore, embedder: Embedder, *, user_id: UUID, now: datetime
) -> ReconcileResult:
    collection = chunk_collection(user_id, embedder.model_version)
    with tenant_transaction(engine, user_id) as session:
        items = load_items(session, None, embedder.model_version)
    canonical = {str(i.chunk_id): i for i in items}
    present = store.list_ids(collection)
    missing = [canonical[i] for i in canonical.keys() - present]
    stored = store.get(collection, sorted(canonical.keys() & present))
    stale = [
        canonical[i]
        for i, (_, meta) in stored.items()
        if meta.get("content_hash") != canonical[i].metadata["content_hash"]
        or meta.get("embedding_model_version") != embedder.model_version
    ]
    orphans = sorted(present - canonical.keys())
    store.delete(collection, orphans)
    repaired = (
        project_items(engine, store, embedder, user_id, missing + stale, now)
        if (missing or stale)
        else 0
    )
    result = ReconcileResult(
        len(canonical), len(missing), len(stale), len(orphans), repaired + len(orphans)
    )
    with tenant_transaction(engine, user_id) as session:
        session.add(
            ReconciliationRun(
                id=uuid7(now),
                user_id=user_id,
                store="chroma",
                checked=result.checked,
                missing=result.missing,
                stale=result.stale,
                orphaned=result.orphaned,
                repaired=result.repaired,
                started_at=now,
                finished_at=now,
            )
        )
    return result


def rebuild_user(
    engine: Engine, store: VectorStore, embedder: Embedder, *, user_id: UUID, now: datetime
) -> int:
    store.drop(chunk_collection(user_id, embedder.model_version))
    with tenant_transaction(engine, user_id) as session:
        items = load_items(session, None, embedder.model_version)
    return project_items(engine, store, embedder, user_id, items, now)
