"""One active embedding version per deployment (REQ-4.3-13).

``embedding_versions`` (migration 0060) records every embedding model the deployment has used:

* ``active``: exactly one. Retrieval embeds the question with it and reads its collections
  (``ActiveEmbedder``), and a document version is searchable once all its chunks are embedded
  with it (``projection/searchable.py``).
* ``building``: a new model being filled in. New chunks are embedded with every live model
  (active and building), so a re-embed that finishes has every chunk, including the ones
  uploaded while it ran.
* ``retired``: no longer read or written; its collections and records are dropped.

The first projection registers the configured model as active. Changing the configured model
does not move retrieval: ``autonoetic-admin backfill --store chroma --reembed`` registers it
as building, re-embeds every user, checks that every user's chunks are complete for it, and
only then switches (``activate``), retiring the old model and dropping its collections.

A model change keeps the embedder kind (an Ollama model for an Ollama model, and so on): the
active model is reached through the configured embedder's server with the old model's name.
"""

import copy
import logging
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Connection, Engine, text

from autonoetic.projection.embeddings import (
    Embedder,
    HashingEmbedder,
    HttpEmbedder,
    OllamaEmbedder,
    OpenAIEmbedder,
)

log = logging.getLogger(__name__)

ACTIVE, BUILDING, RETIRED = "active", "building", "retired"


@dataclass(frozen=True)
class EmbeddingVersion:
    model_version: str
    embedder: str
    dimension: int
    status: str


class EmbedderUnavailableError(RuntimeError):
    """The active model needs an embedder of another kind than the configured one."""


def kind_of(embedder: Embedder) -> str:
    inner = getattr(embedder, "inner", embedder)  # a timing or other wrapper
    for cls, kind in (
        (HashingEmbedder, "hash"),
        (HttpEmbedder, "http"),
        (OllamaEmbedder, "ollama"),
        (OpenAIEmbedder, "openai"),
    ):
        if isinstance(inner, cls):
            return kind
    return "http"  # a test double: recorded as a generic embedding server


_SELECT = text(
    "SELECT model_version, embedder, dimension, status FROM embedding_versions"
    " ORDER BY created_at, model_version"
)


def versions(conn: Connection) -> list[EmbeddingVersion]:
    return [EmbeddingVersion(*row) for row in conn.execute(_SELECT).all()]


def active_version(conn: Connection) -> EmbeddingVersion | None:
    return next((v for v in versions(conn) if v.status == ACTIVE), None)


def register(conn: Connection, embedder: Embedder, now: datetime) -> EmbeddingVersion:
    """Record the configured model: active when the deployment has none yet, else building.
    A model already recorded keeps its status."""
    conn.execute(
        text(
            "INSERT INTO embedding_versions (model_version, embedder, dimension, status,"
            " created_at, activated_at)"
            " SELECT :m, :k, :d, s.status, :now, CASE s.status WHEN 'active' THEN :now END"
            " FROM (SELECT CASE WHEN EXISTS (SELECT 1 FROM embedding_versions"
            "  WHERE status = 'active') THEN 'building' ELSE 'active' END AS status) s"
            " ON CONFLICT DO NOTHING"
        ),
        {"m": embedder.model_version, "k": kind_of(embedder), "d": embedder.dimension, "now": now},
    )
    found = next((v for v in versions(conn) if v.model_version == embedder.model_version), None)
    if found is None:  # another process made its own model active first: this one builds
        return register(conn, embedder, now)
    return found


def start_building(conn: Connection, embedder: Embedder, now: datetime) -> EmbeddingVersion:
    """Make ``embedder``'s model the one being built (a retired model is built again)."""
    found = register(conn, embedder, now)
    if found.status == RETIRED:
        conn.execute(
            text(
                "UPDATE embedding_versions SET status = 'building', retired_at = NULL"
                " WHERE model_version = :m"
            ),
            {"m": found.model_version},
        )
        return EmbeddingVersion(found.model_version, found.embedder, found.dimension, BUILDING)
    return found


def activate(conn: Connection, model_version: str, now: datetime) -> str | None:
    """Switch retrieval to ``model_version`` (building or already active). Returns the model
    it replaced, now retired (``None`` when there was none, or it was already active)."""
    current = active_version(conn)
    if current is not None and current.model_version == model_version:
        return None
    row = next((v for v in versions(conn) if v.model_version == model_version), None)
    if row is None or row.status != BUILDING:
        raise ValueError(f"{model_version} is not being built")
    conn.execute(
        text(
            "UPDATE embedding_versions SET status = 'retired', retired_at = :now"
            " WHERE status = 'active'"
        ),
        {"now": now},
    )
    conn.execute(
        text(
            "UPDATE embedding_versions SET status = 'active', activated_at = :now"
            " WHERE model_version = :m"
        ),
        {"m": model_version, "now": now},
    )
    return current.model_version if current is not None else None


def embedder_for(version: EmbeddingVersion, configured: Embedder) -> Embedder:
    """An embedder for ``version``: the configured one, or a copy of it naming the model."""
    if version.model_version == configured.model_version:
        return configured
    if version.embedder == "hash":
        return HashingEmbedder(version.dimension)
    if version.embedder != kind_of(configured):
        raise EmbedderUnavailableError(
            f"the active model {version.model_version} needs a {version.embedder} embedder;"
            f" this process is configured with {kind_of(configured)}"
        )
    sibling = copy.copy(configured)
    sibling.model_version = version.model_version
    sibling.dimension = version.dimension
    return sibling


def live_embedders(engine: Engine, configured: Embedder, now: datetime) -> list[Embedder]:
    """Every model new chunks are embedded with: the active one first, then any being built.
    The configured model is registered on the way (active on a new deployment)."""
    with engine.begin() as conn:
        register(conn, configured, now)
        live = [v for v in versions(conn) if v.status in (ACTIVE, BUILDING)]
    live.sort(key=lambda v: v.status != ACTIVE)
    out: list[Embedder] = []
    for version in live:
        try:
            out.append(embedder_for(version, configured))
        except EmbedderUnavailableError:
            log.warning("cannot embed with %s from this process", version.model_version)
    return out


def live_model_versions(engine: Engine, configured: Embedder) -> list[str]:
    """Every model whose collections may hold a user's vectors (deletion clears them all)."""
    with engine.begin() as conn:
        recorded = [v.model_version for v in versions(conn) if v.status != RETIRED]
    return sorted(set(recorded) | {configured.model_version})


class ActiveEmbedder:
    """Embeds with the deployment's active model (REQ-4.3-13), wherever the configuration
    points: a configured model that is still being built is never read. The pointer is read
    again every ``ttl_s`` seconds, so a switch reaches running servers without a restart.
    With no version recorded yet (a new deployment), it is the configured embedder."""

    def __init__(
        self,
        engine: Engine,
        configured: Embedder,
        *,
        ttl_s: float = 30.0,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self._engine = engine
        self.configured = configured
        self._ttl = ttl_s
        self._monotonic = monotonic
        self._current: Embedder = configured
        self._checked: float | None = None

    def current(self) -> Embedder:
        now = self._monotonic()
        if self._checked is None or now - self._checked >= self._ttl:
            self._checked = now
            try:
                with self._engine.connect() as conn:
                    active = active_version(conn)
                self._current = (
                    self.configured if active is None else embedder_for(active, self.configured)
                )
            except EmbedderUnavailableError:
                log.exception("the active embedding model is unreachable from this process")
                self._current = self.configured
        return self._current

    @property
    def model_version(self) -> str:
        return self.current().model_version

    @model_version.setter
    def model_version(self, value: str) -> None:
        raise AttributeError("the active model is chosen by embedding_versions, not set here")

    @property
    def dimension(self) -> int:
        return self.current().dimension

    @dimension.setter
    def dimension(self, value: int) -> None:
        raise AttributeError("the active model is chosen by embedding_versions, not set here")

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        return self.current().embed(texts)
