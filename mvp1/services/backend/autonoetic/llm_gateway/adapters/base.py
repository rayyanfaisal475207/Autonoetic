"""The adapter interface every model provider implements."""

import copy
from collections.abc import Sequence
from typing import Any, Protocol

from pydantic import SecretStr

from autonoetic.llm_gateway.types import (
    Completion,
    EmbeddingBatch,
    GenerationParams,
    Message,
    ProviderKind,
)


class ModelAdapter(Protocol):
    name: str
    kind: ProviderKind

    def complete(
        self,
        model: str,
        messages: Sequence[Message],
        params: GenerationParams,
        json_schema: dict[str, Any] | None = None,
    ) -> Completion:
        """Generate one reply. With ``json_schema``, ask for JSON matching it where the
        provider supports that; the gateway validates the reply either way."""
        ...

    def embed(self, model: str, texts: Sequence[str]) -> EmbeddingBatch: ...


def approx_tokens(text: str) -> int:
    """A rough token count (about four characters per token) for providers that report none."""
    return max(1, (len(text) + 3) // 4) if text else 0


def split_keys(api_key: "SecretStr | None") -> list[str]:
    """One key, or several separated by commas (used in turn); empty means none."""
    if api_key is None:
        return []
    return [k.strip() for k in api_key.get_secret_value().split(",") if k.strip()]


class KeyRing:
    """API keys used in turn, one per request. A key the provider rate-limits is skipped
    until the others have also been tried, so a 429 moves to the next key before waiting."""

    def __init__(self, keys: list[str]) -> None:
        self._keys = keys
        self._next = 0

    def __len__(self) -> int:
        return len(self._keys)

    def take(self) -> dict[str, str]:
        if not self._keys:
            return {}
        key = self._keys[self._next % len(self._keys)]
        self._next += 1
        return {"Authorization": f"Bearer {key}"}


def strict_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """The schema sent to a model that decodes against it (Ollama ``format``, OpenAI-style
    ``strict`` output): every object lists all its properties as required and allows no others.

    Without this a small model may skip an optional list it still refers to (for example
    claims about entities it never listed). Optional fields stay nullable and lists may be
    empty, so nothing valid is excluded; the gateway still validates the reply with the
    application's own, more lenient model.
    """
    result = copy.deepcopy(schema)

    def visit(node: Any) -> None:
        if isinstance(node, dict):
            properties = node.get("properties")
            if isinstance(properties, dict):
                node["required"] = list(properties)
                node["additionalProperties"] = False
            for value in node.values():
                visit(value)
        elif isinstance(node, list):
            for item in node:
                visit(item)

    visit(result)
    return result
