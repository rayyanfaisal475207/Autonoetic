"""Reconcile the vector index with PostgreSQL, or rebuild it (MVP1 3; nightly since MVP2 3).

* ``reconcile_user``: compare canonical chunks with the index. Re-project missing or stale
  vectors (content hash or model mismatch) and delete orphans (vectors with no canonical chunk).
  Each run is recorded in ``reconciliation_runs`` and observed in Prometheus (``record_run``).
* ``rebuild_user``: drop the user's collection and project every chunk again from PostgreSQL.
* ``reembed_user`` (REQ-4.8-11, TC-4.3-06; ``autonoetic-admin backfill --store chroma
  --reembed``): after an embedding model change, project every chunk into the new model's
  collection, then drop the collections and ``embedding_refs`` of every other model version.
  Each vector records its model version (ADR 007); retrieval reads only the active one.
* ``reembed_deployment`` (REQ-4.3-13): the deployment's model change. The new model is built
  for every user while retrieval keeps the active one, and the switch happens only once every
  user's chunks are embedded with the new model.

**Drift** (REQ-4.8-10) is the share of IDs, in either store, that disagreed:
``(missing + stale + orphaned) / (checked + orphaned)``, from the run's own columns
(:func:`drift_ratio`, :func:`run_drift`). An orphan **of deleted data** is a vector whose source
item is deleted (by the user or at the provider) or gone: deletion should already have removed
it (E12), so any such orphan raises the ``ReconciliationDrift`` alert. Orphans of excluded
items (Stop and Exclude) are removed too but are not deleted data.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from autonoetic_contracts.ids import uuid7
from sqlalchemy import Engine, delete, select, text
from sqlalchemy.orm import Session

from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import DocumentVersion, EmbeddingRef, ReconciliationRun, SourceItem
from autonoetic.metrics import (
    RECONCILIATION_DELETED_ORPHANS,
    RECONCILIATION_DRIFT,
    RECONCILIATION_RUNS,
)
from autonoetic.projection.chunks import load_items, mark_searchable, project_items
from autonoetic.projection.embedding_versions import activate, start_building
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
    """Re-embed one user's chunks with ``embedder`` and retire every other model version.
    The new collection is complete before the old ones go; a failure part-way leaves the old
    collections in place. For a deployment's model change use ``reembed_deployment``, which
    switches retrieval only once every user is complete (REQ-4.3-13)."""
    projected = rebuild_user(engine, store, embedder, user_id=user_id, now=now)
    dropped, removed = retire_other_models(
        engine, store, user_id=user_id, keep=embedder.model_version
    )
    return ReembedResult(projected, dropped, removed)


def retire_other_models(
    engine: Engine, store: VectorStore, *, user_id: UUID, keep: str
) -> tuple[tuple[str, ...], int]:
    """Drop the user's collections and ``embedding_refs`` of every model but ``keep``."""
    current = chunk_collection(user_id, keep)
    with tenant_transaction(engine, user_id) as session:
        old = {
            c
            for c in session.scalars(
                select(EmbeddingRef.collection).where(
                    EmbeddingRef.owner_type == "chunk",
                    EmbeddingRef.embedding_model_version != keep,
                )
            )
            if c != current
        }
        removed = session.execute(
            delete(EmbeddingRef).where(
                EmbeddingRef.owner_type == "chunk",
                EmbeddingRef.embedding_model_version != keep,
            )
        )
    for collection in sorted(old):
        store.drop(collection)
    return tuple(sorted(old)), int(getattr(removed, "rowcount", 0) or 0)


_UNEMBEDDED = text(
    "SELECT count(*) FROM chunks c"
    " JOIN document_versions v ON v.id = c.document_version_id"
    " JOIN source_items i ON i.id = v.source_item_id AND i.status = 'active'"
    " WHERE NOT EXISTS (SELECT 1 FROM embedding_refs r WHERE r.owner_type = 'chunk'"
    "  AND r.owner_id = c.id AND r.embedding_model_version = :m AND r.status = 'projected')"
)


def unembedded_chunks(engine: Engine, *, user_id: UUID, model_version: str) -> int:
    """The user's projectable chunks that have no vector for ``model_version`` yet."""
    with tenant_transaction(engine, user_id) as session:
        return int(session.execute(_UNEMBEDDED, {"m": model_version}).scalar_one())


@dataclass(frozen=True)
class DeploymentReembed:
    model_version: str
    projected: dict[UUID, int]  # chunks embedded per user re-embedded in this run
    incomplete: tuple[UUID, ...]  # users whose chunks are not all embedded with the model
    switched: bool  # retrieval now reads the model
    retired: str | None  # the model it replaced
    dropped_collections: int  # the retired model's collections removed


def reembed_deployment(
    engine: Engine,
    store: VectorStore,
    embedder: Embedder,
    *,
    users: Sequence[UUID],
    every_user: Sequence[UUID],
    now: datetime,
) -> DeploymentReembed:
    """Change the deployment's embedding model (REQ-4.3-13). ``embedder``'s model becomes the
    one being built, ``users`` are re-embedded with it, and retrieval switches to it only when
    every one of ``every_user`` has all chunks embedded with it. Until then retrieval keeps
    reading the active model, and new chunks are embedded with both. After the switch, each
    user's collections of other models are dropped and their versions marked searchable."""
    model = embedder.model_version
    with engine.begin() as conn:
        start_building(conn, embedder, now)
    projected = {
        user_id: rebuild_user(engine, store, embedder, user_id=user_id, now=now)
        for user_id in users
    }
    incomplete = tuple(
        u for u in every_user if unembedded_chunks(engine, user_id=u, model_version=model)
    )
    if incomplete:
        return DeploymentReembed(model, projected, incomplete, False, None, 0)
    with engine.begin() as conn:
        retired = activate(conn, model, now)
    dropped = 0
    for user_id in every_user:
        with tenant_transaction(engine, user_id) as session:
            ids = session.scalars(select(DocumentVersion.id)).all()
            mark_searchable(session, ids, model, now)
        dropped += len(retire_other_models(engine, store, user_id=user_id, keep=model)[0])
    return DeploymentReembed(model, projected, (), True, retired, dropped)
