"""Local model servers that speak the OpenAI-compatible HTTP API.

Ollama, llama.cpp's ``llama-server`` and vLLM all serve ``POST /v1/chat/completions`` and
``POST /v1/embeddings``. The server runs on our own machines, so the data class policy treats
it as local. Running it costs nothing beyond the machine.
"""

from collections.abc import Sequence
from typing import Any

import httpx
from pydantic import SecretStr

from autonoetic.llm_gateway.adapters.base import approx_tokens
from autonoetic.llm_gateway.errors import ProviderError
from autonoetic.llm_gateway.types import (
    Completion,
    EmbeddingBatch,
    GenerationParams,
    Message,
    ProviderKind,
)


class OpenAICompatibleAdapter:
    kind = ProviderKind.LOCAL

    def __init__(
        self,
        base_url: str,
        *,
        name: str = "local",
        api_key: SecretStr | None = None,
        timeout_s: float = 120.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.name = name
        headers = {"Authorization": f"Bearer {api_key.get_secret_value()}"} if api_key else {}
        self._client = httpx.Client(
            base_url=base_url.rstrip("/"), headers=headers, timeout=timeout_s, transport=transport
        )

    def _post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        try:
            response = self._client.post(path, json=body)
            response.raise_for_status()
            data: dict[str, Any] = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise ProviderError(f"{self.name}: {type(exc).__name__}") from exc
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
        if json_schema is not None:
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "output", "schema": json_schema, "strict": True},
            }
        data = self._post("/v1/chat/completions", body)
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
        data = self._post("/v1/embeddings", {"model": model, "input": list(texts)})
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
