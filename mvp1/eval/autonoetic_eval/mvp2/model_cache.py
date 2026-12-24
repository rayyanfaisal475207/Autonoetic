"""Record and replay model calls for the Z4 real-model runs.

A real-model world replay (:mod:`autonoetic_eval.mvp2.real_model`) calls the extraction model
for every source the app reads. Each Z4 target that needs the world replayed again (E11 and
commitments first, then identity, briefs and answers) would otherwise extract the same sources
again, and the model's answers are not exactly the same from run to run on the model host
(temperature 0 and a fixed seed notwithstanding), so later targets would measure a different
extraction. So:

* :class:`CachedAdapter` wraps the real adapter. A call whose request (model, messages,
  generation parameters, JSON schema) was recorded before gets the recorded completion; any
  other call goes to the model and is recorded. Only the routes a run names (the extraction
  route) use it, so brief, answer and judge calls always reach the model and their latency is
  measured, never replayed;
* :class:`CachedEmbedder` does the same for the embedding model.

The tunnel to the model host sometimes answers a request with a gateway error (HTTP 503)
while the host itself is up. :class:`Retrying` sends such a request again, unchanged, after
a wait (5, 20, then 60 s), as the worker retries an extraction that failed at the provider.
``retries`` goes into the report, and a call still failing after the last wait fails as
before.

A cache is a JSONL file, one call per line, kept outside git. ``hits`` and ``misses`` go into
the run's report, so a report says how many answers were recorded in an earlier run of the same
world and settings.
"""

import hashlib
import json
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import asdict
from pathlib import Path
from typing import Any

import httpx
from autonoetic.llm_gateway.adapters.base import ModelAdapter
from autonoetic.llm_gateway.types import (
    Completion,
    EmbeddingBatch,
    GenerationParams,
    Message,
    ProviderKind,
)
from autonoetic.projection.embeddings import Embedder


def request_key(
    model: str,
    messages: Sequence[Message],
    params: GenerationParams,
    json_schema: dict[str, Any] | None,
) -> str:
    """A stable hash of everything that decides the model's reply."""
    body = {
        "model": model,
        "messages": [[m.role, m.content] for m in messages],
        "params": params.as_dict(),
        "schema": json_schema,
    }
    raw = json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class _Store:
    """A JSONL file of ``{"key": ..., "value": ...}`` lines, read once and appended to."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.values: dict[str, Any] = {}
        self.lock = threading.Lock()
        if path.exists():
            for line in path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    row = json.loads(line)
                    self.values[row["key"]] = row["value"]
        path.parent.mkdir(parents=True, exist_ok=True)

    def get(self, key: str) -> Any | None:
        return self.values.get(key)

    def put(self, key: str, value: Any) -> None:
        with self.lock:
            self.values[key] = value
            with self.path.open("a", encoding="utf-8") as out:
                out.write(json.dumps({"key": key, "value": value}, ensure_ascii=False) + "\n")


# The model host's tunnel drops for a minute or two at a time (host README §6: retry with
# growing waits adding up to at least two minutes). 230 s in all.
RETRY_WAIT_S = (5.0, 15.0, 30.0, 60.0, 120.0)


def _refused(exc: BaseException) -> bool:
    """The host refused the request (401 or 403: a missing or wrong key). Sending it again
    won't help, and a wrong key must stop the run at once."""
    seen: BaseException | None = exc
    while seen is not None:
        if isinstance(seen, httpx.HTTPStatusError) and seen.response.status_code in (401, 403):
            return True
        seen = seen.__cause__
    return False


class Retrying:
    """A :class:`ModelAdapter` that sends a request again when the transport fails."""

    def __init__(
        self,
        inner: ModelAdapter,
        *,
        waits: Sequence[float] = RETRY_WAIT_S,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.inner = inner
        self.name = inner.name
        self.kind: ProviderKind = inner.kind
        self.waits = tuple(waits)
        self.sleep = sleep
        self.retries = 0

    def _again[T](self, call: Callable[[], T]) -> T:
        for wait in self.waits:
            try:
                return call()
            except Exception as exc:  # noqa: BLE001 - a transport failure: wait and send again
                if "num_ctx" in str(exc) or _refused(exc):
                    raise  # too long a prompt, or a wrong key: sending it again will not help
                self.retries += 1
                self.sleep(wait)
        return call()

    def complete(
        self,
        model: str,
        messages: Sequence[Message],
        params: GenerationParams,
        json_schema: dict[str, Any] | None = None,
    ) -> Completion:
        return self._again(lambda: self.inner.complete(model, messages, params, json_schema))

    def embed(self, model: str, texts: Sequence[str]) -> EmbeddingBatch:
        return self._again(lambda: self.inner.embed(model, texts))


class CachedAdapter:
    """A :class:`ModelAdapter` that answers recorded requests from the cache."""

    def __init__(self, inner: ModelAdapter, path: Path, *, name: str) -> None:
        self.inner = inner
        self.name = name
        self.kind: ProviderKind = inner.kind
        self.store = _Store(path)
        self.hits = 0
        self.misses = 0

    def complete(
        self,
        model: str,
        messages: Sequence[Message],
        params: GenerationParams,
        json_schema: dict[str, Any] | None = None,
    ) -> Completion:
        key = request_key(model, messages, params, json_schema)
        found = self.store.get(key)
        if found is not None:
            self.hits += 1
            return Completion(**found)
        completion = self.inner.complete(model, messages, params, json_schema)
        self.misses += 1
        self.store.put(key, asdict(completion))
        return completion

    def embed(self, model: str, texts: Sequence[str]) -> EmbeddingBatch:
        return self.inner.embed(model, texts)


class RecordingAdapter:
    """A :class:`ModelAdapter` that writes every request and its reply to a JSONL file and
    never replays one, so the route's latency is still measured. For reading why a model
    answered as it did (``AUTONOETIC_EVAL_RECORD_DIR``); the file stays outside git."""

    def __init__(self, inner: ModelAdapter, path: Path, *, name: str) -> None:
        self.inner = inner
        self.name = name
        self.kind: ProviderKind = inner.kind
        self.path = path
        self.lock = threading.Lock()
        path.parent.mkdir(parents=True, exist_ok=True)

    def complete(
        self,
        model: str,
        messages: Sequence[Message],
        params: GenerationParams,
        json_schema: dict[str, Any] | None = None,
    ) -> Completion:
        completion = self.inner.complete(model, messages, params, json_schema)
        row = {
            "model": model,
            "messages": [[m.role, m.content] for m in messages],
            "completion": asdict(completion),
        }
        with self.lock, self.path.open("a", encoding="utf-8") as out:
            out.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
        return completion

    def embed(self, model: str, texts: Sequence[str]) -> EmbeddingBatch:
        return self.inner.embed(model, texts)


class CachedEmbedder:
    """An :class:`Embedder` that answers texts it embedded before from the cache."""

    def __init__(
        self,
        inner: Embedder,
        path: Path,
        *,
        waits: Sequence[float] = RETRY_WAIT_S,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.inner = inner
        self.waits = tuple(waits)
        self.sleep = sleep
        self.retries = 0
        self.model_version = inner.model_version
        self.dimension = inner.dimension
        self.store = _Store(path)
        self.hits = 0
        self.misses = 0

    def _key(self, text: str) -> str:
        raw = f"{self.model_version}\n{self.dimension}\n{text}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        keys = [self._key(t) for t in texts]
        missing = [i for i, k in enumerate(keys) if self.store.get(k) is None]
        if missing:
            batch = [texts[i] for i in missing]
            vectors: list[list[float]] | None = None
            for wait in self.waits:
                try:
                    vectors = self.inner.embed(batch)
                    break
                except Exception:  # noqa: BLE001 - a transport failure: wait and send again
                    self.retries += 1
                    self.sleep(wait)
            if vectors is None:
                vectors = self.inner.embed(batch)
            for i, vector in zip(missing, vectors, strict=True):
                self.store.put(keys[i], vector)
        self.misses += len(missing)
        self.hits += len(texts) - len(missing)
        return [[float(v) for v in self.store.get(k) or []] for k in keys]

    def stats(self) -> dict[str, int]:
        return {"hits": self.hits, "misses": self.misses, "retries": self.retries}
