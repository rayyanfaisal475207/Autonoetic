"""The adapter interface every model provider implements."""

from collections.abc import Sequence
from typing import Any, Protocol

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
