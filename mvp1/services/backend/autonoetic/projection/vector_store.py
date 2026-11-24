"""Chroma as a derived, rebuildable vector index (one collection per user and embedding model).

Chroma holds vectors and filter metadata only, never the chunk text: retrieval gets canonical
IDs from Chroma and revalidates them against PostgreSQL, which also supplies the text.
Telemetry is disabled in the client (and the Compose server).
"""

import contextlib
import re
from collections.abc import Mapping, Sequence
from typing import Any, Protocol
from uuid import UUID

Metadata = Mapping[str, str | int | float | bool]
_SLUG = re.compile(r"[^a-z0-9]+")


def chunk_collection(user_id: UUID, model_version: str) -> str:
    """``u<user hex>-chunks-<model slug>``: per-user namespace (isolation item c)."""
    slug = _SLUG.sub("-", model_version.lower()).strip("-")[:40] or "model"
    return f"u{user_id.hex}-chunks-{slug}"


class VectorStore(Protocol):
    def upsert(
        self,
        collection: str,
        ids: Sequence[str],
        embeddings: Sequence[Sequence[float]],
        metadatas: Sequence[Metadata],
    ) -> None: ...

    def delete(self, collection: str, ids: Sequence[str]) -> None: ...

    def list_ids(self, collection: str) -> set[str]: ...

    def get(
        self, collection: str, ids: Sequence[str]
    ) -> dict[str, tuple[list[float], dict[str, Any]]]: ...

    def drop(self, collection: str) -> None: ...

    def query(
        self, collection: str, embedding: Sequence[float], k: int
    ) -> list[tuple[str, float]]: ...


class ChromaVectorStore:
    PAGE = 500

    def __init__(self, url: str) -> None:
        from urllib.parse import urlparse

        import chromadb
        from chromadb.config import Settings as ChromaSettings

        parsed = urlparse(url)
        self._client = chromadb.HttpClient(
            host=parsed.hostname or "localhost",
            port=parsed.port or 8000,
            ssl=parsed.scheme == "https",
            settings=ChromaSettings(anonymized_telemetry=False),
        )

    def _collection(self, name: str) -> Any:
        return self._client.get_or_create_collection(
            name=name, metadata={"hnsw:space": "cosine"}, embedding_function=None
        )

    def upsert(
        self,
        collection: str,
        ids: Sequence[str],
        embeddings: Sequence[Sequence[float]],
        metadatas: Sequence[Metadata],
    ) -> None:
        if ids:
            self._collection(collection).upsert(
                ids=list(ids),
                embeddings=[list(e) for e in embeddings],
                metadatas=[dict(m) for m in metadatas],
            )

    def delete(self, collection: str, ids: Sequence[str]) -> None:
        if ids:
            self._collection(collection).delete(ids=list(ids))

    def list_ids(self, collection: str) -> set[str]:
        target = self._collection(collection)
        ids: set[str] = set()
        offset = 0
        while True:
            page = target.get(include=[], limit=self.PAGE, offset=offset)
            ids.update(page["ids"])
            if len(page["ids"]) < self.PAGE:
                return ids
            offset += self.PAGE

    def get(
        self, collection: str, ids: Sequence[str]
    ) -> dict[str, tuple[list[float], dict[str, Any]]]:
        if not ids:
            return {}
        result = self._collection(collection).get(
            ids=list(ids), include=["embeddings", "metadatas"]
        )
        return {
            id_: ([float(x) for x in emb], dict(meta or {}))
            for id_, emb, meta in zip(
                result["ids"], result["embeddings"], result["metadatas"], strict=True
            )
        }

    def drop(self, collection: str) -> None:
        # Dropping a collection that doesn't exist is fine.
        with contextlib.suppress(Exception):
            self._client.delete_collection(collection)

    def query(self, collection: str, embedding: Sequence[float], k: int) -> list[tuple[str, float]]:
        result = self._collection(collection).query(
            query_embeddings=[list(embedding)], n_results=k, include=["distances"]
        )
        return list(zip(result["ids"][0], result["distances"][0], strict=True))
