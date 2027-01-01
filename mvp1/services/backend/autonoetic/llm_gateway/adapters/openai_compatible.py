"""Model servers and APIs that speak the OpenAI-compatible HTTP API.

* **Local** (adapter ``local``): llama.cpp's ``llama-server``, vLLM or Ollama's ``/v1`` on our
  own machines. ``base_url`` is the server root and requests go to ``/v1/...``. The data-class
  policy treats it as local, and it costs nothing beyond the machine.
* **Hosted** (adapter ``hosted``): any third-party OpenAI-compatible API, for example Gemini
  (``https://generativelanguage.googleapis.com/v1beta/openai``), Groq or OpenRouter.
  ``base_url`` is the API base including its version path. It is a hosted provider: synthetic
  data only, behind the hosted opt-in and the spend cap. Free tiers limit request rates, so
  requests can be spaced (``min_interval_s``) and a 429 or 503 is retried, honouring
  ``Retry-After``.
"""

import time
from collections.abc import Callable, Sequence
from typing import Any

import httpx
from pydantic import SecretStr

from autonoetic.llm_gateway.adapters.base import KeyRing, approx_tokens, split_keys, strict_schema
from autonoetic.llm_gateway.errors import ProviderError, transient
from autonoetic.llm_gateway.types import (
    Completion,
    EmbeddingBatch,
    GenerationParams,
    Message,
    ProviderKind,
)

RETRY_STATUSES = frozenset({429, 503})
MAX_RETRY_WAIT_S = 120.0


class OpenAICompatibleAdapter:
    def __init__(
        self,
        base_url: str,
        *,
        name: str = "local",
        kind: ProviderKind = ProviderKind.LOCAL,
        api_prefix: str = "/v1",
        api_key: SecretStr | None = None,
        timeout_s: float = 120.0,
        min_interval_s: float = 0.0,
        max_retries: int = 0,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self.name = name
        self.kind = kind
        self._prefix = api_prefix.rstrip("/")
        self._min_interval = min_interval_s
        self._max_retries = max_retries
        self._sleep = sleep
        self._monotonic = monotonic
        self._last_request: float | None = None
        self._keys = KeyRing(split_keys(api_key))
        self._client = httpx.Client(
            base_url=base_url.rstrip("/"), timeout=timeout_s, transport=transport
        )

    def _pace(self) -> None:
        if self._min_interval and self._last_request is not None:
            wait = self._min_interval - (self._monotonic() - self._last_request)
            if wait > 0:
                self._sleep(wait)
        self._last_request = self._monotonic()

    @staticmethod
    def _retry_after(response: httpx.Response, attempt: int) -> float:
        header = response.headers.get("retry-after")
        try:
            wait = float(header) if header else 2.0 * 2**attempt
        except ValueError:
            wait = 2.0 * 2**attempt
        return min(max(wait, 0.0), MAX_RETRY_WAIT_S)

    def _post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        attempt = 0
        limited = 0  # consecutive rate-limited keys since the last wait
        while True:
            self._pace()
            try:
                response = self._client.post(
                    f"{self._prefix}{path}", json=body, headers=self._keys.take()
                )
                if response.status_code in RETRY_STATUSES and attempt < self._max_retries:
                    limited += 1
                    if limited < len(self._keys):
                        continue  # the next key first; wait only once every key was refused
                    self._sleep(self._retry_after(response, attempt))
                    attempt += 1
                    limited = 0
                    continue
                response.raise_for_status()
                data: dict[str, Any] = response.json()
            except (httpx.HTTPError, ValueError) as exc:
                # A rate limit this adapter already waited out is not retried again.
                waited = (
                    isinstance(exc, httpx.HTTPStatusError)
                    and exc.response.status_code in RETRY_STATUSES
                    and self._max_retries > 0
                )
                raise ProviderError(
                    f"{self.name}: {type(exc).__name__}", retryable=transient(exc) and not waited
                ) from exc
            return data

    def complete(
        self,
        model: str,
        messages: Sequence[Message],
        params: GenerationParams,
        json_schema: dict[str, Any] | None = None,
    ) -> Completion:
        body: dict[str, Any] = {
            "model": model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "max_tokens": params.max_tokens,
            "stream": False,
        }
        if params.temperature is not None:
            body["temperature"] = params.temperature
        if params.seed is not None:
            body["seed"] = params.seed
        if params.reasoning_effort is not None:
            body["reasoning_effort"] = params.reasoning_effort
        if json_schema is not None:
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": "output",
                    "schema": strict_schema(json_schema),
                    "strict": True,
                },
            }
        data = self._post("/chat/completions", body)
        try:
            choice = data["choices"][0]
            text = choice["message"]["content"] or ""
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderError(f"{self.name}: unexpected response shape") from exc
        usage = data.get("usage") or {}
        prompt = "\n".join(m.content for m in messages)
        return Completion(
            text=text,
            input_tokens=int(usage.get("prompt_tokens") or approx_tokens(prompt)),
            output_tokens=int(usage.get("completion_tokens") or approx_tokens(text)),
            model_revision=data.get("model") or model,
            stop_reason=choice.get("finish_reason"),
        )

    def embed(self, model: str, texts: Sequence[str]) -> EmbeddingBatch:
        data = self._post("/embeddings", {"model": model, "input": list(texts)})
        try:
            rows = sorted(data["data"], key=lambda row: row["index"])
            vectors = [[float(v) for v in row["embedding"]] for row in rows]
        except (KeyError, TypeError) as exc:
            raise ProviderError(f"{self.name}: unexpected embedding response") from exc
        if len(vectors) != len(texts):
            raise ProviderError(f"{self.name}: {len(vectors)} vectors for {len(texts)} texts")
        usage = data.get("usage") or {}
        return EmbeddingBatch(
            vectors=vectors,
            input_tokens=int(usage.get("prompt_tokens") or sum(approx_tokens(t) for t in texts)),
            model_revision=data.get("model") or model,
        )
