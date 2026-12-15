"""Reconcile the vector index with PostgreSQL, or rebuild it (MVP1 3; nightly since MVP2 3).

* ``reconcile_user``: compare canonical chunks with the index. Re-project missing or stale
  vectors (content hash or model mismatch) and delete orphans (vectors with no canonical chunk).
  Each run is recorded in ``reconciliation_runs`` and observed in Prometheus (``record_run``).
* ``rebuild_user``: drop the user's collection and project every chunk again from PostgreSQL.
* ``reembed_user`` (REQ-4.8-11, TC-4.3-06; ``autonoetic-admin backfill --store chroma
  --reembed``): after an embedding model change, project every chunk into the new model's
  collection, then drop the collections and ``embedding_refs`` of every other model version.
  Each vector records its model version (ADR 007); retrieval reads only the current one.

**Drift** (REQ-4.8-10) is the share of IDs, in either store, that disagreed:
``(missing + stale + orphaned) / (checked + orphaned)``, from the run's own columns
(:func:`drift_ratio`, :func:`run_drift`). An orphan **of deleted data** is a vector whose source
item is deleted (by the user or at the provider) or gone: deletion should already have removed
it (E12), so any such orphan raises the ``ReconciliationDrift`` alert. Orphans of excluded
items (Stop and Exclude) are removed too but are not deleted data.
"""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from autonoetic_contracts.ids import uuid7
from sqlalchemy import Engine, delete, select
from sqlalchemy.orm import Session

from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import EmbeddingRef, ReconciliationRun, SourceItem
from autonoetic.metrics import (
    RECONCILIATION_DELETED_ORPHANS,
    RECONCILIATION_DRIFT,
    RECONCILIATION_RUNS,
)
from autonoetic.projection.chunks import load_items, project_items
from autonoetic.projection.embeddings import Embedder
from autonoetic.projection.vector_store import VectorStore, chunk_collection

DELETED_ITEM_STATUSES = frozenset({"deleted", "deleted_at_provider"})


def drift_ratio(checked: int, missing: int, stale: int, orphaned: int) -> float:
    """Disagreeing IDs over all IDs seen in either store; 0 when both are empty."""
    seen = checked + orphaned
    return (missing + stale + orphaned) / seen if seen else 0.0


@dataclass(frozen=True)
class ReconcileResult:
    checked: int  # canonical items in PostgreSQL
    missing: int  # canonical, not in the store
    stale: int  # in the store with an older version, hash or model
    orphaned: int  # in the store, not canonical (removed)
    repaired: int  # re-projected plus removed
    deleted_orphans: int = 0  # orphans whose data was deleted: deletion left residue

    @property
    def drift(self) -> float:
        return drift_ratio(self.checked, self.missing, self.stale, self.orphaned)


def run_drift(run: ReconciliationRun) -> float:
    return drift_ratio(run.checked, run.missing, run.stale, run.orphaned)


def latest_drift(session: Session, store: str) -> float | None:
    """The tenant's latest recorded drift for a store (``session`` is a tenant transaction)."""
    run = session.scalars(
        select(ReconciliationRun)
        .where(ReconciliationRun.store == store)
        .order_by(ReconciliationRun.started_at.desc(), ReconciliationRun.id.desc())
        .limit(1)
    ).first()
    return run_drift(run) if run is not None else None


def record_run(
    engine: Engine,
    *,
    user_id: UUID,
    store: str,
    result: ReconcileResult,
    started_at: datetime,
    finished_at: datetime,
) -> None:
    """Record one reconciliation in ``reconciliation_runs`` and in Prometheus (drift per
    store, deleted-data orphans). Every store's reconciler ends here (chroma, neo4j)."""
    with tenant_transaction(engine, user_id) as session:
        session.add(
            ReconciliationRun(
                id=uuid7(started_at),
                user_id=user_id,
                store=store,
                checked=result.checked,
                missing=result.missing,
                stale=result.stale,
                orphaned=result.orphaned,
                repaired=result.repaired,
                started_at=started_at,
                finished_at=finished_at,
            )
        )
    RECONCILIATION_RUNS.labels(store, "succeeded").inc()
    RECONCILIATION_DRIFT.labels(store).observe(result.drift)
    if result.deleted_orphans:
        RECONCILIATION_DELETED_ORPHANS.labels(store).inc(result.deleted_orphans)


def _deleted_orphans(
    engine: Engine, store: VectorStore, collection: str, user_id: UUID, orphans: list[str]
) -> int:
    """Orphans whose source item is deleted or no longer exists (read before removal)."""
    if not orphans:
        return 0
    stored = store.get(collection, orphans)
    item_of: dict[str, UUID | None] = {}
    for vector_id in orphans:
        meta = stored.get(vector_id, ([], {}))[1]
        try:
            item_of[vector_id] = UUID(str(meta.get("source_item_id")))
        except ValueError:
            item_of[vector_id] = None  # no provenance left: treated as deleted data
    item_ids = {i for i in item_of.values() if i is not None}
    with tenant_transaction(engine, user_id) as session:
        rows = session.execute(
            select(SourceItem.id, SourceItem.status).where(SourceItem.id.in_(item_ids))
        )
        status = {row.id: row.status for row in rows}
    return sum(
        1
        for item_id in item_of.values()
        if item_id is None or status.get(item_id, "deleted") in DELETED_ITEM_STATUSES
    )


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
    deleted_orphans = _deleted_orphans(engine, store, collection, user_id, orphans)
    store.delete(collection, orphans)
    repaired = (
        project_items(engine, store, embedder, user_id, missing + stale, now)
        if (missing or stale)
        else 0
    )
    result = ReconcileResult(
        len(canonical),
        len(missing),
        len(stale),
        len(orphans),
        repaired + len(orphans),
        deleted_orphans,
    )
    record_run(
        engine, user_id=user_id, store="chroma", result=result, started_at=now, finished_at=now
    )
    return result


def rebuild_user(
    engine: Engine, store: VectorStore, embedder: Embedder, *, user_id: UUID, now: datetime
) -> int:
    store.drop(chunk_collection(user_id, embedder.model_version))
    with tenant_transaction(engine, user_id) as session:
        items = load_items(session, None, embedder.model_version)
    return project_items(engine, store, embedder, user_id, items, now)


@dataclass(frozen=True)
class ReembedResult:
    projected: int  # chunks embedded with the current model
    dropped_collections: tuple[str, ...]  # other model versions' collections
    removed_refs: int  # their embedding_refs rows


def reembed_user(
    engine: Engine, store: VectorStore, embedder: Embedder, *, user_id: UUID, now: datetime
) -> ReembedResult:
    """Re-embed the user's chunks with ``embedder`` and retire every other model version.
    The new collection is complete before the old ones go, so retrieval on the new model
    never sees a half-built index; a failure part-way leaves the old collections in place."""
    projected = rebuild_user(engine, store, embedder, user_id=user_id, now=now)
    current = chunk_collection(user_id, embedder.model_version)
    with tenant_transaction(engine, user_id) as session:
        old = {
            c
            for c in session.scalars(
                select(EmbeddingRef.collection).where(
                    EmbeddingRef.owner_type == "chunk",
                    EmbeddingRef.embedding_model_version != embedder.model_version,
                )
            )
            if c != current
        }
        removed = session.execute(
            delete(EmbeddingRef).where(
                EmbeddingRef.owner_type == "chunk",
                EmbeddingRef.embedding_model_version != embedder.model_version,
            )
        )
    for collection in sorted(old):
        store.drop(collection)
    return ReembedResult(projected, tuple(sorted(old)), int(getattr(removed, "rowcount", 0) or 0))
