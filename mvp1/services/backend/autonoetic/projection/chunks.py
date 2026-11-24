"""Project chunks into the vector index (consumer of ``chunks.created``).

PostgreSQL is the source of truth; ``embedding_refs`` records what the index should hold.
``project_version`` embeds a document version's chunks and upserts them. It is idempotent:
chunk IDs are the vector IDs, so a redelivered event rewrites the same vectors.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from autonoetic_contracts.ids import uuid7
from sqlalchemy import Engine, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import (
    ChunkRow,
    DocumentVersion,
    EmbeddingRef,
    SourceItem,
)
from autonoetic.projection.embeddings import Embedder
from autonoetic.projection.vector_store import Metadata, VectorStore, chunk_collection

BATCH = 32


@dataclass(frozen=True)
class _Item:
    chunk_id: UUID
    text: str
    metadata: dict[str, str | int | float | bool]


def load_items(
    session: Session, version_ids: Iterable[UUID] | None, model_version: str
) -> list[_Item]:
    query = (
        select(ChunkRow, DocumentVersion, SourceItem)
        .join(DocumentVersion, DocumentVersion.id == ChunkRow.document_version_id)
        .join(SourceItem, SourceItem.id == DocumentVersion.source_item_id)
        # Deleted or excluded items are never projected; reconciliation treats their vectors
        # as orphans and removes them.
        .where(SourceItem.status == "active")
        .order_by(ChunkRow.document_version_id, ChunkRow.ordinal)
    )
    if version_ids is not None:
        query = query.where(ChunkRow.document_version_id.in_(list(version_ids)))
    items = []
    for chunk, version, item in session.execute(query).all():
        metadata: dict[str, str | int | float | bool] = {
            "canonical_id": str(chunk.id),
            "user_id": str(chunk.user_id),
            "source_id": str(item.source_id),
            "source_item_id": str(item.id),
            "document_version_id": str(version.id),
            "version_no": version.version_no,
            "ordinal": chunk.ordinal,
            "content_hash": chunk.text_hash,
            "embedding_model_version": model_version,
            "language": chunk.language,
            "sensitivity": item.sensitivity,
            "data_class": item.data_class,
            "evidence_time": version.created_at.isoformat(),
            "status": item.status,
        }
        if chunk.page is not None:
            metadata["page"] = chunk.page
        items.append(_Item(chunk.id, chunk.text, metadata))
    return items


def _record_refs(
    session: Session,
    user_id: UUID,
    items: Sequence[_Item],
    collection: str,
    model_version: str,
    *,
    status: str,
    now: datetime,
    error: str | None = None,
) -> None:
    for item in items:
        statement = insert(EmbeddingRef).values(
            id=uuid7(now),
            user_id=user_id,
            owner_type="chunk",
            owner_id=item.chunk_id,
            collection=collection,
            embedding_model_version=model_version,
            projected_version=1,
            status=status,
            last_error=error,
            updated_at=now,
        )
        session.execute(
            statement.on_conflict_do_update(
                index_elements=["owner_type", "owner_id", "embedding_model_version"],
                set_={
                    "status": status,
                    "last_error": error,
                    "updated_at": now,
                    "collection": collection,
                },
            )
        )


def project_items(
    engine: Engine,
    store: VectorStore,
    embedder: Embedder,
    user_id: UUID,
    items: Sequence[_Item],
    now: datetime,
) -> int:
    collection = chunk_collection(user_id, embedder.model_version)
    try:
        for start in range(0, len(items), BATCH):
            batch = items[start : start + BATCH]
            vectors = embedder.embed([i.text for i in batch])
            metadatas: list[Metadata] = [i.metadata for i in batch]
            store.upsert(collection, [str(i.chunk_id) for i in batch], vectors, metadatas)
    except Exception as exc:
        with tenant_transaction(engine, user_id) as session:
            _record_refs(
                session,
                user_id,
                items,
                collection,
                embedder.model_version,
                status="failed",
                now=now,
                error=type(exc).__name__,
            )
        raise
    with tenant_transaction(engine, user_id) as session:
        _record_refs(
            session, user_id, items, collection, embedder.model_version, status="projected", now=now
        )
    return len(items)


def project_version(
    engine: Engine,
    store: VectorStore,
    embedder: Embedder,
    *,
    user_id: UUID,
    document_version_id: UUID,
    now: datetime,
) -> int:
    with tenant_transaction(engine, user_id) as session:
        items = load_items(session, [document_version_id], embedder.model_version)
    return project_items(engine, store, embedder, user_id, items, now)
