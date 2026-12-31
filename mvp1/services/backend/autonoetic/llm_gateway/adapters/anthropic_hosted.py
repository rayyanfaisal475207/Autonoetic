"""Hosted Claude models through the official Anthropic SDK. **Synthetic data only** (D-04).

The gateway sends nothing here unless the hosted adapter is switched on
(``AUTONOETIC_LLM_HOSTED_ENABLED=true``), the call is about synthetic data, and the spend cap
allows it. The SDK reads the key from ``ANTHROPIC_API_KEY`` unless one is passed in.

Current Claude models reject sampling settings (temperature and so on), so they are not sent.
Claude has no embedding API, so ``embed`` is unsupported.
"""

import copy
from collections.abc import Sequence
from typing import Any

import anthropic
from pydantic import SecretStr

from autonoetic.llm_gateway.errors import ProviderError, UnsupportedOperationError, transient
from autonoetic.llm_gateway.types import (
    Completion,
    EmbeddingBatch,
    GenerationParams,
    Message,
    ProviderKind,
)


def closed_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """Structured outputs need ``additionalProperties: false`` on every object."""
    result = copy.deepcopy(schema)

    def visit(node: Any) -> None:
        if isinstance(node, dict):
            if node.get("type") == "object" or "properties" in node:
                node.setdefault("additionalProperties", False)
            for value in node.values():
                visit(value)
        elif isinstance(node, list):
            for item in node:
                visit(item)

    visit(result)
    return result


class AnthropicAdapter:
    kind = ProviderKind.HOSTED

    def __init__(
        self,
        *,
        name: str = "anthropic",
        api_key: SecretStr | None = None,
        timeout_s: float = 120.0,
        max_retries: int = 2,
        client: anthropic.Anthropic | None = None,
    ) -> None:
        self.name = name
        self._api_key = api_key
        self._timeout = timeout_s
        self._max_retries = max_retries
        self._client = client

    def _messages_client(self) -> anthropic.Anthropic:
        if self._client is None:  # created on first use, so building a gateway needs no key
            key = self._api_key.get_secret_value() if self._api_key else None
            self._client = anthropic.Anthropic(
                api_key=key, timeout=self._timeout, max_retries=self._max_retries
            )
        return self._client

    def complete(
        self,
        model: str,
        messages: Sequence[Message],
        params: GenerationParams,
        json_schema: dict[str, Any] | None = None,
    ) -> Completion:
        system = "\n\n".join(m.content for m in messages if m.role == "system")
        turns = [{"role": m.role, "content": m.content} for m in messages if m.role != "system"]
        request: dict[str, Any] = {
            "model": model,
            "max_tokens": params.max_tokens,
            "messages": turns,
        }
        if system:
            request["system"] = system
        if json_schema is not None:
            request["output_config"] = {
                "format": {"type": "json_schema", "schema": closed_schema(json_schema)}
            }
        try:
            response = self._messages_client().messages.create(**request)
        except anthropic.APIError as exc:
            raise ProviderError(
                f"{self.name}: {type(exc).__name__}", retryable=transient(exc)
            ) from exc
        if response.stop_reason == "refusal":
            raise ProviderError(f"{self.name}: the model declined the request")
        text = "".join(block.text for block in response.content if block.type == "text")
        return Completion(
            text=text,
            input_tokens=response.usage.input_tokens,
            output_tokens=response.usage.output_tokens,
            model_revision=response.model,
            stop_reason=response.stop_reason,
        )

    def embed(self, model: str, texts: Sequence[str]) -> EmbeddingBatch:
        raise UnsupportedOperationError(f"{self.name}: hosted Claude models have no embedding API")
