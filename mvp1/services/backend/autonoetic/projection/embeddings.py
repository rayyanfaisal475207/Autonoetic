"""Embedding clients behind one interface.

* ``HashingEmbedder``: deterministic feature hashing, no model download. **Development and CI
  only**: it makes projection, rebuild and reconciliation testable, but it is not a semantic
  model and must never be used for retrieval evaluation.
* ``HttpEmbedder``: any server with the Hugging Face text-embeddings-inference API
  (``POST /embed`` with ``{"inputs": [...]}``). The served model (provisionally
  ``bge-base-en-v1.5``, adjustment A2) is chosen by lane M. ``model_version`` must name it
  exactly, because every vector records the model version that produced it.
"""

import hashlib
import math
import re
from collections import Counter
from collections.abc import Sequence
from typing import TYPE_CHECKING, Protocol

import httpx

if TYPE_CHECKING:
    from autonoetic.config import Settings

_WORD = re.compile(r"[a-z0-9]+")


class Embedder(Protocol):
    model_version: str
    dimension: int

    def embed(self, texts: Sequence[str]) -> list[list[float]]: ...


class HashingEmbedder:
    def __init__(self, dimension: int = 256) -> None:
        self.dimension = dimension
        self.model_version = f"hash-v1-{dimension}"

    def _features(self, text: str) -> Counter[str]:
        words = _WORD.findall(text.lower())
        return Counter(words + [f"{a}_{b}" for a, b in zip(words, words[1:], strict=False)])

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        vectors = []
        for text in texts:
            vector = [0.0] * self.dimension
            for feature, count in self._features(text).items():
                digest = hashlib.sha256(feature.encode("utf-8")).digest()
                index = int.from_bytes(digest[:4], "big") % self.dimension
                sign = 1.0 if digest[4] & 1 else -1.0
                vector[index] += sign * (1.0 + math.log(count))
            norm = math.sqrt(sum(v * v for v in vector)) or 1.0
            vectors.append([v / norm for v in vector])
        return vectors


class HttpEmbedder:
    def __init__(
        self, url: str, model_version: str, dimension: int, *, timeout_s: float = 30.0
    ) -> None:
        self._url = url.rstrip("/")
        self.model_version = model_version
        self.dimension = dimension
        self._timeout = timeout_s

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        response = httpx.post(
            f"{self._url}/embed",
            json={"inputs": list(texts), "normalize": True},
            timeout=self._timeout,
        )
        response.raise_for_status()
        vectors: list[list[float]] = response.json()
        if len(vectors) != len(texts) or any(len(v) != self.dimension for v in vectors):
            raise ValueError("embedding server returned an unexpected shape")
        return vectors


def embedder_from(settings: "Settings") -> Embedder:
    """The configured embedder: the HTTP model server, or the hashing embedder (dev and CI)."""
    if settings.embedder == "http":
        if not settings.embed_server_url or not settings.embed_model_version:
            raise ValueError("set AUTONOETIC_EMBED_SERVER_URL and AUTONOETIC_EMBED_MODEL_VERSION")
        return HttpEmbedder(
            settings.embed_server_url, settings.embed_model_version, settings.embed_dimension
        )
    return HashingEmbedder()
