"""The Ollama and hosted OpenAI-compatible adapters, the configurable routes, and the
embedders, against mocked HTTP (no model server is needed)."""

import json
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
from autonoetic_contracts.enums import DataClass
from pydantic import BaseModel, SecretStr

from autonoetic.clock import SimulatedClock
from autonoetic.config import Settings
from autonoetic.llm_gateway import (
    BudgetExceededError,
    CallContext,
    GenerationParams,
    LlmGateway,
    Message,
    ModelRoute,
    PolicyBlockedError,
    ProviderError,
    ProviderKind,
    build_gateway,
)
from autonoetic.llm_gateway.adapters.ollama import OllamaAdapter
from autonoetic.llm_gateway.adapters.openai_compatible import OpenAICompatibleAdapter
from autonoetic.llm_gateway.factory import hosted_prices
from autonoetic.projection.embeddings import (
    HashingEmbedder,
    OllamaEmbedder,
    OpenAIEmbedder,
    embedder_from,
)
from autonoetic.runs.record import RunUsage, Steps

NOW = datetime(2026, 3, 2, 9, 0, tzinfo=UTC)
ASK = [Message("user", "When is the CS-401 midterm?")]
SYNTHETIC = CallContext.synthetic(purpose="test", prompt_id="unit", prompt_version="1")
REAL = CallContext(
    purpose="test",
    prompt_id="unit",
    prompt_version="1",
    data_class=DataClass.REAL,
    user_id=None,
)
QWEN = GenerationParams(max_tokens=64, temperature=0.0, seed=42, num_ctx=16384, think=False)


class Answer(BaseModel):
    when: str


def recorder(reply: Any) -> tuple[list[tuple[str, dict[str, Any], dict[str, str]]], Any]:
    sent: list[tuple[str, dict[str, Any], dict[str, str]]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append((request.url.path, json.loads(request.content), dict(request.headers)))
        result = reply(request) if callable(reply) else reply
        return result if isinstance(result, httpx.Response) else httpx.Response(200, json=result)

    return sent, handler


# --- Ollama, native API ---------------------------------------------------------------------


def test_ollama_sends_thinking_off_sampling_context_and_schema() -> None:
    sent, handler = recorder(
        {
            "model": "qwen3.5:4b",
            "message": {"role": "assistant", "content": '{"when": "Saturday"}', "thinking": ""},
            "done_reason": "stop",
            "prompt_eval_count": 85,
            "eval_count": 9,
        }
    )
    adapter = OllamaAdapter("https://pc.example/", transport=httpx.MockTransport(handler))
    completion = adapter.complete("qwen3.5:4b", ASK, QWEN, {"type": "object"})
    path, body, headers = sent[0]
    assert path == "/api/chat" and "authorization" not in headers
    assert body["think"] is False and body["stream"] is False
    assert body["options"] == {"num_predict": 64, "temperature": 0.0, "seed": 42, "num_ctx": 16384}
    assert body["format"] == {"type": "object"}
    assert (completion.text, completion.input_tokens, completion.output_tokens) == (
        '{"when": "Saturday"}',
        85,
        9,
    )
    assert completion.stop_reason == "stop" and completion.model_revision == "qwen3.5:4b"


def test_ollama_leaves_unset_options_to_the_server() -> None:
    sent, handler = recorder({"message": {"content": "ok"}})
    OllamaAdapter("http://x", transport=httpx.MockTransport(handler)).complete(
        "m", ASK, GenerationParams(max_tokens=10)
    )
    body = sent[0][1]
    assert body["options"] == {"num_predict": 10} and "think" not in body and "format" not in body


def test_ollama_refuses_a_prompt_that_would_be_cut() -> None:
    sent, handler = recorder({"message": {"content": "ok"}})
    adapter = OllamaAdapter("http://x", transport=httpx.MockTransport(handler))
    long = [Message("user", "word " * 3000)]  # about 3,750 tokens
    with pytest.raises(ProviderError, match="does not fit num_ctx 2048"):
        adapter.complete("m", long, GenerationParams(num_ctx=2048))
    assert sent == []  # never sent
    # The server's own count catches what the estimate misses.
    _, full = recorder({"message": {"content": "ok"}, "prompt_eval_count": 2048})
    with pytest.raises(ProviderError, match="filled the 2048-token context window"):
        OllamaAdapter("http://x", transport=httpx.MockTransport(full)).complete(
            "m", ASK, GenerationParams(num_ctx=2048)
        )


def test_ollama_errors_and_embeddings() -> None:
    _, failing = recorder({"error": "model 'nope' not found"})
    with pytest.raises(ProviderError, match="not found"):
        OllamaAdapter("http://x", transport=httpx.MockTransport(failing)).complete(
            "nope", ASK, GenerationParams()
        )
    sent, handler = recorder({"model": "bge-m3", "embeddings": [[1.0, 0.0], [0.0, 1.0]]})
    batch = OllamaAdapter("http://x", transport=httpx.MockTransport(handler)).embed(
        "bge-m3", ["a", "b"]
    )
    assert sent[0][0] == "/api/embed" and sent[0][1] == {"model": "bge-m3", "input": ["a", "b"]}
    assert batch.vectors == [[1.0, 0.0], [0.0, 1.0]]


def test_ollama_is_local_so_real_data_may_use_it() -> None:
    _, handler = recorder({"message": {"content": '{"when": "Saturday"}'}})
    gateway = LlmGateway(
        adapters={"ollama": OllamaAdapter("http://x", transport=httpx.MockTransport(handler))},
        routes={"answer": ModelRoute("ollama", "qwen3.5:4b", QWEN)},
        clock=SimulatedClock(NOW),
    )
    result = gateway.generate_structured(REAL, "answer", ASK, Answer)
    assert result.value.when == "Saturday" and result.provenance.params["think"] is False


def test_ollama_reports_the_servers_own_time_per_call() -> None:
    reply = {
        "message": {"content": '{"when": "Saturday"}'},
        "prompt_eval_count": 1200,
        "eval_count": 40,
        "load_duration": 5_000_000,
        "prompt_eval_duration": 600_000_000,
        "eval_duration": 430_000_000,
        "total_duration": 1_050_000_000,
    }
    _, handler = recorder(reply)
    usage = RunUsage()
    gateway = LlmGateway(
        adapters={"ollama": OllamaAdapter("http://x", transport=httpx.MockTransport(handler))},
        routes={"answer": ModelRoute("ollama", "qwen3.5:4b", QWEN)},
        clock=SimulatedClock(NOW),
    )
    steps = Steps()
    with steps.step("generate", usage):
        gateway.generate_structured(replace(REAL, usage=usage), "answer", ASK, Answer)
    [call] = steps.items[0]["calls"]
    assert call["load_ms"] == 5.0 and call["prefill_ms"] == 600.0 and call["decode_ms"] == 430.0
    assert call["prefill_tokens"] == 1200 and call["decode_tokens"] == 40
    assert call["server_ms"] == 1050.0 and call["tokens_in"] == 1200 and call["ms"] >= 0
    with steps.step("no_calls", usage):
        pass
    assert "calls" not in steps.items[1]
    _, bare = recorder({"message": {"content": "ok"}})
    plain = OllamaAdapter("http://x", transport=httpx.MockTransport(bare))
    assert plain.complete("m", ASK, GenerationParams()).timings is None


# --- hosted OpenAI-compatible API -----------------------------------------------------------


def chat_reply(text: str = "Saturday") -> dict[str, Any]:
    return {
        "model": "gemini-2.5-flash",
        "choices": [{"message": {"content": text}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 12, "completion_tokens": 3},
    }


def test_hosted_adapter_uses_the_api_base_and_reasoning_effort() -> None:
    sent, handler = recorder(chat_reply())
    adapter = OpenAICompatibleAdapter(
        "https://generativelanguage.googleapis.com/v1beta/openai/",
        name="hosted",
        kind=ProviderKind.HOSTED,
        api_prefix="",
        api_key=SecretStr("k"),
        transport=httpx.MockTransport(handler),
    )
    params = GenerationParams(max_tokens=50, temperature=0.0, reasoning_effort="none")
    assert adapter.complete("gemini-2.5-flash", ASK, params).text == "Saturday"
    path, body, headers = sent[0]
    assert path == "/v1beta/openai/chat/completions"
    assert body["reasoning_effort"] == "none" and headers["authorization"] == "Bearer k"
    assert adapter.kind is ProviderKind.HOSTED


def test_hosted_adapter_spaces_requests_and_retries_rate_limits() -> None:
    clock = {"t": 100.0}
    slept: list[float] = []

    def sleep(seconds: float) -> None:
        slept.append(seconds)
        clock["t"] += seconds

    replies = iter(
        [
            httpx.Response(429, headers={"retry-after": "7"}),
            httpx.Response(503),
            httpx.Response(200, json=chat_reply()),
            httpx.Response(200, json=chat_reply()),
        ]
    )
    _, handler = recorder(lambda request: next(replies))
    adapter = OpenAICompatibleAdapter(
        "https://api.example/v1",
        kind=ProviderKind.HOSTED,
        api_prefix="",
        min_interval_s=6.0,
        max_retries=3,
        transport=httpx.MockTransport(handler),
        sleep=sleep,
        monotonic=lambda: clock["t"],
    )
    adapter.complete("m", ASK, GenerationParams())
    # Retry-After honoured (7 s), exponential back-off (4 s), then pacing tops the gap up to 6 s.
    assert slept == [7.0, 4.0, 2.0]
    adapter.complete("m", ASK, GenerationParams())
    assert slept[-1] == pytest.approx(6.0)  # the next call waits out the interval
    give_up = iter([httpx.Response(429)] * 2)
    _, limited = recorder(lambda request: next(give_up))
    stubborn = OpenAICompatibleAdapter(
        "https://api.example/v1",
        api_prefix="",
        max_retries=1,
        transport=httpx.MockTransport(limited),
        sleep=lambda s: None,
    )
    with pytest.raises(ProviderError, match="HTTPStatusError"):
        stubborn.complete("m", ASK, GenerationParams())


def test_an_empty_api_key_sends_no_authorization_header() -> None:
    sent, handler = recorder(chat_reply())
    OpenAICompatibleAdapter(
        "http://x", api_key=SecretStr(""), transport=httpx.MockTransport(handler)
    ).complete("m", ASK, GenerationParams())
    assert "authorization" not in sent[0][2] and sent[0][0] == "/v1/chat/completions"


# --- routes and adapters from settings ------------------------------------------------------


def test_routes_carry_their_generation_settings() -> None:
    settings = Settings(
        llm_ollama_base_url="https://dollar.example",
        llm_routes={
            "answer": {
                "adapter": "ollama",
                "model": "qwen3.5:4b",
                "max_tokens": 1024,
                "temperature": 0,
                "seed": 42,
                "num_ctx": 16384,
                "think": False,
            }
        },
    )
    gateway = build_gateway(settings, clock=SimulatedClock(NOW))
    params = gateway.routes["answer"].params
    assert (params.temperature, params.seed, params.num_ctx, params.think) == (0, 42, 16384, False)
    assert gateway.routes["extraction"].adapter == "stub"  # unconfigured routes stay stubs


def test_the_hosted_adapter_needs_the_opt_in_and_a_base_url() -> None:
    routes = {"answer": {"adapter": "hosted", "model": "gemini-2.5-flash"}}
    with pytest.raises(ValueError, match="AUTONOETIC_LLM_HOSTED_BASE_URL"):
        build_gateway(
            Settings(llm_routes=routes, llm_hosted_enabled=True), clock=SimulatedClock(NOW)
        )
    with pytest.raises(ValueError, match="AUTONOETIC_LLM_HOSTED_ENABLED"):
        build_gateway(
            Settings(llm_routes=routes, llm_hosted_base_url="https://api.example/v1"),
            clock=SimulatedClock(NOW),
        )


def hosted_gateway(handler: Any, **extra: Any) -> LlmGateway:
    settings = Settings(
        llm_hosted_enabled=True,
        llm_hosted_base_url="https://api.example/v1",
        llm_routes={"answer": {"adapter": "hosted", "model": "gemini-2.5-flash", "max_tokens": 50}},
        **extra,
    )
    gateway = build_gateway(settings, clock=SimulatedClock(NOW))
    gateway._adapters["hosted"]._client = httpx.Client(  # type: ignore[attr-defined]
        base_url="https://api.example/v1", transport=httpx.MockTransport(handler)
    )
    return gateway


def test_a_hosted_model_needs_a_price_and_real_data_never_reaches_it() -> None:
    _, handler = recorder(chat_reply())
    unpriced = hosted_gateway(handler)
    with pytest.raises(BudgetExceededError, match="no price"):
        unpriced.generate(SYNTHETIC, "answer", ASK)
    free = hosted_gateway(
        handler, llm_hosted_prices={"gemini-2.5-flash": {"input_per_mtok": 0, "output_per_mtok": 0}}
    )
    result = free.generate(SYNTHETIC, "answer", ASK)
    assert result.text == "Saturday" and result.usage.cost_usd == 0.0
    with pytest.raises(PolicyBlockedError):
        free.generate(REAL, "answer", ASK)


def test_configured_prices_extend_the_built_in_table() -> None:
    prices = hosted_prices(
        Settings(
            llm_hosted_prices={"llama-3.3-70b": {"input_per_mtok": 0.59, "output_per_mtok": 0.79}}
        )
    )
    assert prices["llama-3.3-70b"].cost(1_000_000, 1_000_000) == pytest.approx(1.38)
    assert "claude-opus-5-5" in prices


# --- embedders ------------------------------------------------------------------------------


def test_ollama_embedder_batches_and_checks_the_dimension() -> None:
    sent, handler = recorder(
        lambda request: {"embeddings": [[1.0, 0.0]] * len(json.loads(request.content)["input"])}
    )
    embedder = OllamaEmbedder("http://pc", "bge-m3", 2, transport=httpx.MockTransport(handler))
    assert len(embedder.embed([f"t{i}" for i in range(70)])) == 70
    assert [len(body["input"]) for _, body, _ in sent] == [64, 6]
    wrong = OllamaEmbedder("http://pc", "bge-m3", 1024, transport=httpx.MockTransport(handler))
    with pytest.raises(ValueError, match="AUTONOETIC_EMBED_DIMENSION"):
        wrong.embed(["a"])


def test_openai_embedder_orders_normalizes_and_can_ask_for_a_dimension() -> None:
    sent, handler = recorder(
        {"data": [{"index": 1, "embedding": [0.0, 2.0]}, {"index": 0, "embedding": [3.0, 4.0]}]}
    )
    embedder = OpenAIEmbedder(
        "https://api.example/v1",
        "gemini-embedding-001",
        2,
        api_key=SecretStr("k"),
        send_dimensions=True,
        transport=httpx.MockTransport(handler),
    )
    assert embedder.embed(["a", "b"]) == [[0.6, 0.8], [0.0, 1.0]]
    assert sent[0][0] == "/v1/embeddings" and sent[0][1]["dimensions"] == 2


def test_embedder_from_settings() -> None:
    assert isinstance(embedder_from(Settings()), HashingEmbedder)
    ollama = embedder_from(
        Settings(
            embedder="ollama",
            embed_server_url="http://pc",
            embed_model_version="bge-m3",
            embed_dimension=1024,
        )
    )
    assert isinstance(ollama, OllamaEmbedder) and ollama.model_version == "bge-m3"
    with pytest.raises(ValueError, match="EMBED_SERVER_URL"):
        embedder_from(Settings(embedder="ollama"))
    hosted = {
        "embedder": "openai",
        "embed_server_url": "https://api.example/v1",
        "embed_model_version": "e",
    }
    assert isinstance(embedder_from(Settings(**hosted)), OpenAIEmbedder)
    with pytest.raises(ValueError, match="synthetic environments only"):
        embedder_from(Settings(**hosted, allow_real_data=True))


def test_the_decoding_schema_requires_every_field_but_still_allows_empty_and_null() -> None:
    from autonoetic.extraction.draft import DraftExtraction
    from autonoetic.llm_gateway.adapters.base import strict_schema

    schema = strict_schema(DraftExtraction.model_json_schema())
    assert set(schema["required"]) == {
        "document_kind",
        "entities",
        "claims",
        "commitments",
        "goals",
    }
    assert schema["additionalProperties"] is False
    claim = schema["$defs"]["DraftClaim"]
    assert "qualifier" in claim["required"] and claim["additionalProperties"] is False
    # The application still accepts replies that leave optional parts out.
    assert DraftExtraction.model_validate({"document_kind": "personal"}).entities == []
    assert DraftExtraction.model_json_schema()["required"] == ["document_kind"]  # unchanged


def test_several_keys_are_used_in_turn_and_a_rate_limit_moves_to_the_next() -> None:
    used: list[str] = []
    replies = iter(
        [httpx.Response(200, json=chat_reply())] * 2
        + [httpx.Response(429), httpx.Response(200, json=chat_reply())]
        + [httpx.Response(429)] * 3
        + [httpx.Response(200, json=chat_reply())]
    )

    def handler(request: httpx.Request) -> httpx.Response:
        used.append(request.headers.get("authorization", ""))
        return next(replies)

    slept: list[float] = []
    adapter = OpenAICompatibleAdapter(
        "https://api.example/v1",
        kind=ProviderKind.HOSTED,
        api_prefix="",
        api_key=SecretStr(" k1, k2 ,k3 "),
        max_retries=2,
        transport=httpx.MockTransport(handler),
        sleep=slept.append,
    )
    for _ in range(4):
        adapter.complete("m", ASK, GenerationParams())
    keys = [u.removeprefix("Bearer ") for u in used]
    assert keys[:2] == ["k1", "k2"]  # in turn
    assert keys[2:4] == ["k3", "k1"]  # k3 limited: straight to k1
    # all three limited: one wait, then k2 again. That is the only wait in the whole run, so
    # the earlier single rate limit moved on without waiting.
    assert keys[4:] == ["k2", "k3", "k1", "k2"] and len(slept) == 1


def test_the_embedder_rotates_keys_too() -> None:
    used: list[str] = []
    replies = iter(
        [
            httpx.Response(429),
            httpx.Response(200, json={"data": [{"index": 0, "embedding": [1.0]}]}),
        ]
    )

    def handler(request: httpx.Request) -> httpx.Response:
        used.append(request.headers["authorization"])
        return next(replies)

    embedder = OpenAIEmbedder(
        "https://api.example/v1",
        "e",
        1,
        api_key=SecretStr("a,b"),
        transport=httpx.MockTransport(handler),
    )
    assert embedder.embed(["x"]) == [[1.0]] and used == ["Bearer a", "Bearer b"]


def test_an_embedding_reply_without_indexes_keeps_request_order() -> None:
    _, handler = recorder({"data": [{"embedding": [1.0, 0.0]}, {"embedding": [0.0, 1.0]}]})
    embedder = OpenAIEmbedder(
        "https://api.example/v1", "e", 2, transport=httpx.MockTransport(handler)
    )
    assert embedder.embed(["a", "b"]) == [[1.0, 0.0], [0.0, 1.0]]
