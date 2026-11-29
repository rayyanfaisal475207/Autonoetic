"""Embedding clients behind one interface.

* ``HashingEmbedder``: deterministic feature hashing, no model download. **Development and CI
  only**: it makes projection, rebuild and reconciliation testable, but it is not a semantic
  model and must never be used for retrieval evaluation.
* ``HttpEmbedder``: any server with the Hugging Face text-embeddings-inference API
  (``POST /embed`` with ``{"inputs": [...]}``).
* ``OllamaEmbedder``: an Ollama server on our machines (``POST /api/embed``), for example the
  evaluation PC serving ``bge-m3``.
* ``OpenAIEmbedder``: an OpenAI-compatible ``/embeddings`` API, for example Gemini's. It sends
  text off the machine, so ``embedder_from`` refuses it while real data is allowed.

The model (provisionally ``bge-base-en-v1.5``, adjustment A2; ``bge-m3`` covers Roman Urdu) is
chosen by lane M. ``model_version`` must name it exactly, because every vector records the model
version that produced it, and switching models is a re-embed.
"""

import hashlib
import math
import re
import time
from collections import Counter
from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING, Protocol

import httpx

if TYPE_CHECKING:
    from pydantic import SecretStr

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


BATCH = 64  # texts per request; hosted APIs cap batch sizes


def _check(vectors: list[list[float]], texts: Sequence[str], dimension: int) -> list[list[float]]:
    if len(vectors) != len(texts):
        raise ValueError(f"embedding server returned {len(vectors)} vectors for {len(texts)} texts")
    for vector in vectors:
        if len(vector) != dimension:
            raise ValueError(
                f"embedding server returned {len(vector)}-dimension vectors, not {dimension};"
                " set AUTONOETIC_EMBED_DIMENSION to the model's size"
            )
    return vectors


class OllamaEmbedder:
    """``POST {url}/api/embed`` on an Ollama server (vectors come back normalized)."""

    def __init__(
        self,
        url: str,
        model_version: str,
        dimension: int,
        *,
        api_key: "SecretStr | None" = None,
        timeout_s: float = 60.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.model_version = model_version
        self.dimension = dimension
        key = api_key.get_secret_value() if api_key else ""
        headers = {"Authorization": f"Bearer {key}"} if key else {}
        self._client = httpx.Client(
            base_url=url.rstrip("/"), headers=headers, timeout=timeout_s, transport=transport
        )

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for start in range(0, len(texts), BATCH):
            batch = list(texts[start : start + BATCH])
            response = self._client.post(
                "/api/embed", json={"model": self.model_version, "input": batch}
            )
            response.raise_for_status()
            vectors += _check(
                [[float(v) for v in row] for row in response.json()["embeddings"]],
                batch,
                self.dimension,
            )
        return vectors


class OpenAIEmbedder:
    """``POST {api_base}/embeddings`` on an OpenAI-compatible API, e.g. Gemini's."""

    def __init__(
        self,
        api_base: str,
        model_version: str,
        dimension: int,
        *,
        api_key: "SecretStr | None" = None,
        send_dimensions: bool = False,
        timeout_s: float = 60.0,
        max_retries: int = 3,
        sleep: "Callable[[float], None]" = time.sleep,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        from autonoetic.llm_gateway.adapters.base import KeyRing, split_keys

        self.model_version = model_version
        self.dimension = dimension
        self._send_dimensions = send_dimensions
        self._keys = KeyRing(split_keys(api_key))
        self._max_retries = max_retries
        self._sleep = sleep
        self._client = httpx.Client(
            base_url=api_base.rstrip("/"), timeout=timeout_s, transport=transport
        )

    def _post(self, body: dict[str, object]) -> httpx.Response:
        limited, attempt = 0, 0
        while True:
            response = self._client.post("/embeddings", json=body, headers=self._keys.take())
            if response.status_code in (429, 503) and attempt < self._max_retries:
                limited += 1
                if limited < len(self._keys):
                    continue
                header = response.headers.get("retry-after")
                self._sleep(
                    min(float(header) if header and header.isdigit() else 2.0 * 2**attempt, 120.0)
                )
                attempt, limited = attempt + 1, 0
                continue
            response.raise_for_status()
            return response

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for start in range(0, len(texts), BATCH):
            batch = list(texts[start : start + BATCH])
            body: dict[str, object] = {"model": self.model_version, "input": batch}
            if self._send_dimensions:
                body["dimensions"] = self.dimension
            response = self._post(body)
            data = response.json()["data"]
            # Some APIs (Gemini's) omit "index"; the reply is then in request order.
            ordered = sorted(enumerate(data), key=lambda pair: pair[1].get("index", pair[0]))
            raw = [[float(v) for v in row["embedding"]] for _, row in ordered]
            vectors += _check([_normalized(v) for v in raw], batch, self.dimension)
        return vectors


def _normalized(vector: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vector)) or 1.0
    return [v / norm for v in vector]


def embedder_from(settings: "Settings") -> Embedder:
    """The configured embedder; the hashing embedder (development and CI) when none is set."""
    if settings.embedder == "hash":
        return HashingEmbedder()
    if not settings.embed_server_url or not settings.embed_model_version:
        raise ValueError("set AUTONOETIC_EMBED_SERVER_URL and AUTONOETIC_EMBED_MODEL_VERSION")
    url, model, dimension = (
        settings.embed_server_url,
        settings.embed_model_version,
        settings.embed_dimension,
    )
    if settings.embedder == "ollama":
        return OllamaEmbedder(url, model, dimension, api_key=settings.embed_api_key)
    if settings.embedder == "openai":
        if settings.allow_real_data:
            # The gateway keeps real data off hosted models; this embedder bypasses the gateway,
            # so it is simply unavailable wherever real data is allowed.
            raise ValueError(
                "the openai embedder sends text to a hosted API: synthetic environments only"
                " (AUTONOETIC_ALLOW_REAL_DATA must be false)"
            )
        return OpenAIEmbedder(
            url,
            model,
            dimension,
            api_key=settings.embed_api_key,
            send_dimensions=settings.embed_send_dimensions,
        )
    return HttpEmbedder(url, model, dimension)
