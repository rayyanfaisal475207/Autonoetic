"""An Ollama server on our own machines, through Ollama's native API.

The native API is used instead of Ollama's OpenAI-compatible one because only it sets, per
request, what the evaluation fixed for every model (model-eval/report/FINAL_REPORT.md):

* ``think: false`` turns a reasoning model's thinking off. Through ``/v1`` a reasoning model
  can spend the whole output budget thinking and return an empty answer;
* ``options.num_ctx`` sets the context window. Ollama silently cuts a prompt longer than it,
  so a prompt that cannot fit is refused here instead;
* ``options.temperature`` and ``options.seed``, and ``format`` with a JSON schema for
  structured output.

``POST /api/chat`` generates and ``POST /api/embed`` embeds. The server runs on our machines
(the evaluation PC, possibly behind a tunnel), so the data-class policy treats it as local.
"""

from collections.abc import Sequence
from typing import Any

import httpx
from pydantic import SecretStr

from autonoetic.llm_gateway.adapters.base import approx_tokens, strict_schema
from autonoetic.llm_gateway.errors import ProviderError, transient
from autonoetic.llm_gateway.types import (
    Completion,
    EmbeddingBatch,
    GenerationParams,
    Message,
    ProviderKind,
)

_TIMINGS = (
    ("load_ms", "load_duration", 1e6),
    ("prefill_ms", "prompt_eval_duration", 1e6),
    ("prefill_tokens", "prompt_eval_count", 1),
    ("decode_ms", "eval_duration", 1e6),
    ("decode_tokens", "eval_count", 1),
    ("server_ms", "total_duration", 1e6),
)


def timings(data: dict[str, Any]) -> dict[str, float] | None:
    """Ollama's own account of a request (nanoseconds) in ms, with its token counts: the
    request's time minus ``server_ms`` is the network and the queue."""
    out = {
        key: round(float(data[field]) / scale, 3) for key, field, scale in _TIMINGS if field in data
    }
    return out or None


class OllamaAdapter:
    kind = ProviderKind.LOCAL

    def __init__(
        self,
        base_url: str,
        *,
        name: str = "ollama",
        api_key: SecretStr | None = None,
        timeout_s: float = 120.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.name = name
        key = api_key.get_secret_value() if api_key else ""
        headers = {"Authorization": f"Bearer {key}"} if key else {}
        self._client = httpx.Client(
            base_url=base_url.rstrip("/"), headers=headers, timeout=timeout_s, transport=transport
        )

    def _post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        try:
            response = self._client.post(path, json=body)
            response.raise_for_status()
            data: dict[str, Any] = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise ProviderError(
                f"{self.name}: {type(exc).__name__}", retryable=transient(exc)
            ) from exc
        if "error" in data:
            raise ProviderError(f"{self.name}: {str(data['error'])[:200]}")
        return data

    def complete(
        self,
        model: str,
        messages: Sequence[Message],
        params: GenerationParams,
        json_schema: dict[str, Any] | None = None,
    ) -> Completion:
        prompt = "\n".join(m.content for m in messages)
        if params.num_ctx is not None and approx_tokens(prompt) >= params.num_ctx:
            # Ollama would keep only the end of the prompt and answer anyway.
            raise ProviderError(
                f"{self.name}: the prompt (about {approx_tokens(prompt)} tokens) does not fit "
                f"num_ctx {params.num_ctx}; raise num_ctx for this route"
            )
        options: dict[str, Any] = {"num_predict": params.max_tokens}
        if params.temperature is not None:
            options["temperature"] = params.temperature
        if params.seed is not None:
            options["seed"] = params.seed
        if params.num_ctx is not None:
            options["num_ctx"] = params.num_ctx
        body: dict[str, Any] = {
            "model": model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "stream": False,
            "options": options,
        }
        if params.think is not None:
            body["think"] = params.think
        if json_schema is not None:
            body["format"] = strict_schema(json_schema)
        data = self._post("/api/chat", body)
        try:
            text = data["message"]["content"] or ""
        except (KeyError, TypeError) as exc:
            raise ProviderError(f"{self.name}: unexpected response shape") from exc
        evaluated = int(data.get("prompt_eval_count") or 0)
        if params.num_ctx is not None and evaluated >= params.num_ctx * 0.98:
            # The estimate above can be low (JSON, Roman Urdu); this is the server's own count.
            raise ProviderError(
                f"{self.name}: the prompt filled the {params.num_ctx}-token context window and "
                "was probably cut; raise num_ctx for this route"
            )
        return Completion(
            text=text,
            input_tokens=int(data.get("prompt_eval_count") or approx_tokens(prompt)),
            output_tokens=int(data.get("eval_count") or approx_tokens(text)),
            model_revision=data.get("model") or model,
            stop_reason=data.get("done_reason"),
            timings=timings(data),
        )

    def embed(self, model: str, texts: Sequence[str]) -> EmbeddingBatch:
        data = self._post("/api/embed", {"model": model, "input": list(texts)})
        try:
            vectors = [[float(v) for v in row] for row in data["embeddings"]]
        except (KeyError, TypeError) as exc:
            raise ProviderError(f"{self.name}: unexpected embedding response") from exc
        if len(vectors) != len(texts):
            raise ProviderError(f"{self.name}: {len(vectors)} vectors for {len(texts)} texts")
        return EmbeddingBatch(
            vectors=vectors,
            input_tokens=int(data.get("prompt_eval_count") or sum(approx_tokens(t) for t in texts)),
            model_revision=data.get("model") or model,
        )
