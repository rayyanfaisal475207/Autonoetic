"""Deterministic stub adapter: no network, no key, no cost.

Tests, CI and development use it, so features can be built before a model is chosen. The
same request always gets the same reply:

* queued ``replies`` are returned first, in order (for scripting a repair, for example);
* then an optional ``responder`` may answer;
* otherwise a text request gets ``stub reply <hash of the prompt>`` and a JSON-schema request
  gets the smallest instance that satisfies the schema.

Embeddings come from the hashing embedder, which is not a semantic model.
"""

import hashlib
import json
from collections import deque
from collections.abc import Callable, Iterable, Sequence
from typing import Any

from autonoetic.llm_gateway.adapters.base import approx_tokens
from autonoetic.llm_gateway.types import (
    Completion,
    EmbeddingBatch,
    GenerationParams,
    Message,
    ProviderKind,
)
from autonoetic.projection.embeddings import HashingEmbedder

Responder = Callable[[str, Sequence[Message], dict[str, Any] | None], str | None]


def _resolve(schema: dict[str, Any], root: dict[str, Any]) -> dict[str, Any]:
    ref = schema.get("$ref")
    if isinstance(ref, str) and ref.startswith("#/"):
        target: Any = root
        for part in ref[2:].split("/"):
            target = target[part]
        return _resolve(target, root)
    return schema


def minimal_instance(schema: dict[str, Any], root: dict[str, Any] | None = None) -> Any:
    """The smallest value that satisfies a (Pydantic-style) JSON Schema."""
    root = root if root is not None else schema
    schema = _resolve(schema, root)
    if "const" in schema:
        return schema["const"]
    if "enum" in schema:
        return schema["enum"][0]
    if "default" in schema:
        return schema["default"]
    for key in ("anyOf", "oneOf"):
        if key in schema:
            options = [_resolve(o, root) for o in schema[key]]
            nullable = [o for o in options if o.get("type") == "null"]
            return None if nullable else minimal_instance(options[0], root)
    kind = schema.get("type")
    if isinstance(kind, list):
        kind = "null" if "null" in kind else kind[0]
    if kind == "object" or "properties" in schema:
        properties = schema.get("properties", {})
        return {
            name: minimal_instance(properties[name], root) for name in schema.get("required", [])
        }
    if kind == "array":
        items = schema.get("items")
        count = int(schema.get("minItems", 0))
        return [minimal_instance(items, root) for _ in range(count)] if items else []
    if kind == "string":
        return "x" * int(schema.get("minLength", 0))
    if kind == "integer":
        return int(schema.get("minimum", 0))
    if kind == "number":
        return float(schema.get("minimum", 0))
    if kind == "boolean":
        return False
    return None


class StubAdapter:
    kind = ProviderKind.STUB

    def __init__(
        self,
        name: str = "stub",
        *,
        replies: Iterable[str] = (),
        responder: Responder | None = None,
    ) -> None:
        self.name = name
        self._replies = deque(replies)
        self._responder = responder
        self.requests: list[tuple[str, list[Message], dict[str, Any] | None]] = []

    def queue(self, *replies: str) -> None:
        self._replies.extend(replies)

    def complete(
        self,
        model: str,
        messages: Sequence[Message],
        params: GenerationParams,
        json_schema: dict[str, Any] | None = None,
    ) -> Completion:
        self.requests.append((model, list(messages), json_schema))
        prompt = "\n".join(f"{m.role}: {m.content}" for m in messages)
        text: str | None = self._replies.popleft() if self._replies else None
        if text is None and self._responder is not None:
            text = self._responder(model, messages, json_schema)
        if text is None:
            if json_schema is not None:
                text = json.dumps(minimal_instance(json_schema), sort_keys=True)
            else:
                text = f"stub reply {hashlib.sha256(prompt.encode('utf-8')).hexdigest()[:12]}"
        return Completion(
            text=text,
            input_tokens=approx_tokens(prompt),
            output_tokens=approx_tokens(text),
            model_revision=model,
            stop_reason="end_turn",
        )

    def embed(self, model: str, texts: Sequence[str]) -> EmbeddingBatch:
        dimension = int(model.rsplit("-", 1)[-1]) if model.rsplit("-", 1)[-1].isdigit() else 256
        embedder = HashingEmbedder(dimension)
        return EmbeddingBatch(
            vectors=embedder.embed(texts),
            input_tokens=sum(approx_tokens(t) for t in texts),
            model_revision=embedder.model_version,
        )
