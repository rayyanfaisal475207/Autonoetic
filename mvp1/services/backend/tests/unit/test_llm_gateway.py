"""Model gateway (F5): routing, structured output with one repair, the data-class policy, the
hosted opt-in and spend cap, accounting, and the adapters' wire formats.

No test reaches a real model: the stub runs in-process and the HTTP adapters talk to mock
transports.
"""

import json
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

import anthropic
import httpx
import httpx2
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
    Outcome,
    PolicyBlockedError,
    ProviderError,
    ProviderKind,
    ProviderPolicy,
    RecordingAuditSink,
    SpendCap,
    StructuredOutputError,
    UnknownRouteError,
    UnsupportedOperationError,
    UsageLog,
    build_gateway,
)
from autonoetic.llm_gateway.adapters.anthropic_hosted import AnthropicAdapter, closed_schema
from autonoetic.llm_gateway.adapters.openai_compatible import OpenAICompatibleAdapter
from autonoetic.llm_gateway.adapters.stub import StubAdapter, minimal_instance
from autonoetic.llm_gateway.types import Completion, EmbeddingBatch

NOW = datetime(2026, 3, 2, 9, 0, tzinfo=UTC)
SYNTHETIC = CallContext.synthetic(purpose="test", prompt_id="unit", prompt_version="1")
REAL = CallContext(
    data_class=DataClass.REAL, purpose="extraction", prompt_id="extract", prompt_version="3"
)
ASK = [Message("user", "When is the CS-401 midterm?")]


class DeadlineClaim(BaseModel):
    subject: str
    date: str
    confidence: float
    evidence: list[str]


class FakeHosted:
    """A hosted adapter that counts calls; the gateway must refuse before reaching it."""

    kind = ProviderKind.HOSTED

    def __init__(self, reply: str = "hosted reply", output_tokens: int = 50) -> None:
        self.name = "anthropic"
        self.calls = 0
        self.reply = reply
        self.output_tokens = output_tokens

    def complete(
        self,
        model: str,
        messages: Sequence[Message],
        params: GenerationParams,
        json_schema: dict[str, Any] | None = None,
    ) -> Completion:
        self.calls += 1
        return Completion(self.reply, 1000, self.output_tokens, model, "end_turn")

    def embed(self, model: str, texts: Sequence[str]) -> EmbeddingBatch:
        raise UnsupportedOperationError("no embeddings")


def _gateway(
    *,
    stub: StubAdapter | None = None,
    hosted: FakeHosted | None = None,
    hosted_enabled: bool = False,
    cap: float = 0.0,
) -> tuple[LlmGateway, UsageLog, RecordingAuditSink]:
    usage, audit = UsageLog(), RecordingAuditSink()
    adapters: dict[str, Any] = {"stub": stub or StubAdapter()}
    if hosted is not None:
        adapters["anthropic"] = hosted
    gateway = LlmGateway(
        adapters=adapters,
        routes={
            "answer": ModelRoute("stub", "stub-v1"),
            "embedding": ModelRoute("stub", "hash-64"),
            "hosted": ModelRoute("anthropic", "claude-opus-5-5", GenerationParams(max_tokens=500)),
        },
        clock=SimulatedClock(NOW),
        policy=ProviderPolicy(hosted_enabled=hosted_enabled),
        spend_cap=SpendCap(cap),
        usage=usage,
        audit=audit,
    )
    return gateway, usage, audit


# --- the stub and routing -------------------------------------------------------------------------


def test_stub_generation_is_deterministic_and_records_provenance() -> None:
    gateway, usage, _ = _gateway()
    first = gateway.generate(SYNTHETIC, "answer", ASK)
    second = gateway.generate(SYNTHETIC, "answer", ASK)
    assert first.text == second.text and first.text.startswith("stub reply ")
    assert gateway.generate(SYNTHETIC, "answer", [Message("user", "other")]).text != first.text
    assert first.provenance.model == "stub-v1" and first.provenance.prompt_version == "1"
    assert first.provenance.provider_kind is ProviderKind.STUB
    record = first.usage
    assert record.outcome is Outcome.OK and record.attempts == 1 and record.cost_usd == 0.0
    assert record.input_tokens > 0 and record.at == NOW
    assert len(usage.records) == 3


def test_unknown_routes_are_rejected() -> None:
    gateway, _, _ = _gateway()
    with pytest.raises(UnknownRouteError):
        gateway.generate(SYNTHETIC, "nowhere", ASK)
    with pytest.raises(UnknownRouteError, match="not configured"):
        gateway.generate(SYNTHETIC, "hosted", ASK)  # no hosted adapter registered


def test_stub_embeddings_are_deterministic() -> None:
    gateway, _, _ = _gateway()
    result = gateway.embed(SYNTHETIC, "embedding", ["midterm", "final exam"])
    assert len(result.vectors) == 2 and len(result.vectors[0]) == 64
    assert (
        result.vectors == gateway.embed(SYNTHETIC, "embedding", ["midterm", "final exam"]).vectors
    )


def test_minimal_instance_follows_refs_enums_and_nullables() -> None:
    class Inner(BaseModel):
        kind: str = "date"
        value: int

    class Outer(BaseModel):
        items: list[Inner]
        inner: Inner
        note: str | None
        status: bool

    instance = minimal_instance(Outer.model_json_schema())
    assert Outer.model_validate(instance) == Outer(
        items=[], inner=Inner(value=0), note=None, status=False
    )


# --- structured output and the one repair (E03) -------------------------------------------------


def test_structured_output_is_validated() -> None:
    reply = {"subject": "CS-401 midterm", "date": "2026-03-14", "confidence": 0.9, "evidence": []}
    stub = StubAdapter(replies=[f"```json\n{json.dumps(reply)}\n```"])
    gateway, _, _ = _gateway(stub=stub)
    result = gateway.generate_structured(SYNTHETIC, "answer", ASK, DeadlineClaim)
    assert result.value.date == "2026-03-14" and not result.repaired
    assert result.usage.outcome is Outcome.OK
    assert result.provenance.params["output_type"] == "DeadlineClaim"
    model, sent, schema = stub.requests[0]
    assert schema == DeadlineClaim.model_json_schema()
    assert sent[0].role == "system" and "JSON Schema" in sent[0].content


def test_an_invalid_reply_gets_exactly_one_repair() -> None:
    good = {"subject": "midterm", "date": "2026-03-14", "confidence": 0.8, "evidence": ["p1"]}
    stub = StubAdapter(replies=['{"subject": "midterm", "date": 14}', json.dumps(good)])
    gateway, usage, _ = _gateway(stub=stub)
    result = gateway.generate_structured(SYNTHETIC, "answer", ASK, DeadlineClaim)
    assert result.repaired and result.value.evidence == ["p1"]
    assert result.usage.outcome is Outcome.REPAIRED and result.usage.attempts == 2
    repair_turn = stub.requests[1][1]
    assert repair_turn[-2].role == "assistant" and repair_turn[-2].content.endswith("14}")
    assert "date: Input should be a valid string" in repair_turn[-1].content
    assert "confidence: Field required" in repair_turn[-1].content
    assert [r.outcome for r in usage.records] == [Outcome.REPAIRED]


def test_still_invalid_after_the_repair_raises() -> None:
    stub = StubAdapter(replies=["not json", '{"subject": "x"}'])
    gateway, usage, _ = _gateway(stub=stub)
    with pytest.raises(StructuredOutputError) as caught:
        gateway.generate_structured(SYNTHETIC, "answer", ASK, DeadlineClaim)
    assert caught.value.raw_text == '{"subject": "x"}' and "date" in caught.value.errors
    assert len(stub.requests) == 2  # never a third attempt
    assert usage.records[-1].outcome is Outcome.INVALID and usage.records[-1].attempts == 2


# --- data-class policy and the hosted opt-in --------------------------------------------------------


def test_real_data_to_a_hosted_model_is_blocked_and_audited() -> None:
    hosted = FakeHosted()
    gateway, usage, audit = _gateway(hosted=hosted, hosted_enabled=True, cap=100.0)
    with pytest.raises(PolicyBlockedError) as caught:
        gateway.generate(REAL, "hosted", ASK)
    assert caught.value.reason == "real_data_to_unapproved_provider"
    assert hosted.calls == 0  # nothing was sent
    [blocked] = audit.records
    assert blocked.outcome is Outcome.BLOCKED and blocked.reason == caught.value.reason
    assert blocked.data_class is DataClass.REAL and blocked.prompt_id == "extract"
    assert usage.records == [blocked]


def test_real_data_may_use_the_stub_and_local_models() -> None:
    gateway, _, audit = _gateway()
    assert gateway.generate(REAL, "answer", ASK).usage.outcome is Outcome.OK
    assert audit.records == []


def test_hosted_models_are_off_unless_enabled() -> None:
    hosted = FakeHosted()
    gateway, _, audit = _gateway(hosted=hosted, hosted_enabled=False, cap=100.0)
    with pytest.raises(PolicyBlockedError) as caught:
        gateway.generate(SYNTHETIC, "hosted", ASK)
    assert caught.value.reason == "hosted_disabled" and hosted.calls == 0
    assert audit.records[0].reason == "hosted_disabled"


# --- spend cap ------------------------------------------------------------------------------------


def test_the_spend_cap_stops_a_call_before_it_is_sent() -> None:
    hosted = FakeHosted()
    gateway, _, audit = _gateway(hosted=hosted, hosted_enabled=True, cap=0.0)
    with pytest.raises(BudgetExceededError):
        gateway.generate(SYNTHETIC, "hosted", ASK)
    assert hosted.calls == 0
    assert audit.records[0].outcome is Outcome.OVER_BUDGET


def test_hosted_calls_are_charged_until_the_cap_is_reached() -> None:
    hosted = FakeHosted(output_tokens=50)
    # Each call: worst case 500 output tokens; actual 1000 in + 50 out = $0.005 at $4/$20.
    gateway, usage, _ = _gateway(hosted=hosted, hosted_enabled=True, cap=0.03)
    for _ in range(4):
        gateway.generate(SYNTHETIC, "hosted", ASK)
    assert usage.records[0].cost_usd == pytest.approx(0.005)
    assert gateway.spend_cap.spent_usd == pytest.approx(0.02)
    with pytest.raises(BudgetExceededError):  # 0.02 spent + up to 0.01 more passes 0.03
        gateway.generate(SYNTHETIC, "hosted", ASK)
    assert hosted.calls == 4
    assert usage.summary()["cost_usd"] == pytest.approx(0.02)


def test_a_hosted_model_without_a_price_is_refused() -> None:
    cap = SpendCap(100.0)
    with pytest.raises(BudgetExceededError, match="no price"):
        cap.check("claude-unknown", 10, 10)


def test_long_prompt_pricing() -> None:
    price = SpendCap(1.0).price("claude-haiku-5-5")
    assert price.cost(100_000, 1000) == pytest.approx(0.0105)
    assert price.cost(100_001, 1000) == pytest.approx(0.0525005)


# --- provider failures ----------------------------------------------------------------------------


def test_provider_failures_are_wrapped_and_recorded() -> None:
    def broken(model: str, messages: Sequence[Message], schema: Any) -> str:
        raise RuntimeError("connection reset")

    gateway, usage, _ = _gateway(stub=StubAdapter(responder=broken))
    with pytest.raises(ProviderError, match="RuntimeError"):
        gateway.generate(SYNTHETIC, "answer", ASK)
    assert usage.records[-1].outcome is Outcome.ERROR
    assert usage.records[-1].reason == "RuntimeError"


# --- the hosted Claude adapter (official SDK against a mock transport) ------------------------------


def _claude(handler: Any) -> AnthropicAdapter:
    client = anthropic.Anthropic(
        api_key="test-key-not-real",
        base_url="http://anthropic.test",
        max_retries=0,
        http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(handler)),
    )
    return AnthropicAdapter(client=client)


def _message(text: str, stop_reason: str = "end_turn") -> dict[str, Any]:
    return {
        "id": "msg_test",
        "type": "message",
        "role": "assistant",
        "model": "claude-opus-5-5",
        "content": [{"type": "text", "text": text}],
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {"input_tokens": 120, "output_tokens": 30},
    }


def test_claude_adapter_sends_schema_and_no_sampling_settings() -> None:
    sent: list[dict[str, Any]] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        sent.append(json.loads(request.content))
        assert request.url.path == "/v1/messages"
        return httpx2.Response(200, json=_message('{"ok": true}'))

    adapter = _claude(handler)
    params = GenerationParams(max_tokens=300, temperature=0.2, seed=7)
    messages = [Message("system", "Be brief."), Message("user", "Hello")]
    completion = adapter.complete("claude-opus-5-5", messages, params, {"type": "object"})
    body = sent[0]
    assert body["model"] == "claude-opus-5-5" and body["max_tokens"] == 300
    assert body["system"] == "Be brief."
    assert body["messages"] == [{"role": "user", "content": "Hello"}]
    assert body["output_config"]["format"]["schema"]["additionalProperties"] is False
    assert "temperature" not in body and "seed" not in body
    assert completion.text == '{"ok": true}'
    assert (completion.input_tokens, completion.output_tokens) == (120, 30)
    assert completion.model_revision == "claude-opus-5-5"


def test_claude_adapter_refusals_and_errors_become_provider_errors() -> None:
    refusing = _claude(lambda r: httpx2.Response(200, json=_message("", "refusal")))
    with pytest.raises(ProviderError, match="declined"):
        refusing.complete("claude-opus-5-5", ASK, GenerationParams())
    failing = _claude(
        lambda r: httpx2.Response(
            500, json={"type": "error", "error": {"type": "api_error", "message": "x"}}
        )
    )
    with pytest.raises(ProviderError, match="InternalServerError"):
        failing.complete("claude-opus-5-5", ASK, GenerationParams())
    with pytest.raises(UnsupportedOperationError):
        failing.embed("claude-opus-5-5", ["x"])


def test_closed_schema_closes_nested_objects() -> None:
    schema = closed_schema(DeadlineClaim.model_json_schema() | {"$defs": {"X": {"properties": {}}}})
    assert schema["additionalProperties"] is False
    assert schema["$defs"]["X"]["additionalProperties"] is False


# --- the local OpenAI-compatible adapter --------------------------------------------------------------


def test_local_adapter_chat_and_embeddings() -> None:
    sent: list[tuple[str, dict[str, Any]]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        sent.append((request.url.path, body))
        if request.url.path == "/v1/chat/completions":
            return httpx.Response(
                200,
                json={
                    "model": "qwen3:8b",
                    "choices": [{"message": {"content": "Saturday"}, "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 12, "completion_tokens": 2},
                },
            )
        return httpx.Response(
            200,
            json={
                "model": "bge-m3",
                "data": [
                    {"index": 1, "embedding": [0.0, 1.0]},
                    {"index": 0, "embedding": [1.0, 0.0]},
                ],
                "usage": {"prompt_tokens": 4},
            },
        )

    adapter = OpenAICompatibleAdapter(
        "http://localhost:11434/",
        api_key=SecretStr("local"),
        transport=httpx.MockTransport(handler),
    )
    params = GenerationParams(max_tokens=50, temperature=0.0, seed=3)
    completion = adapter.complete("qwen3:8b", ASK, params, {"type": "object"})
    path, body = sent[0]
    assert path == "/v1/chat/completions" and body["temperature"] == 0.0 and body["seed"] == 3
    assert body["response_format"]["json_schema"]["schema"] == {"type": "object"}
    assert completion.text == "Saturday" and completion.output_tokens == 2
    batch = adapter.embed("bge-m3", ["a", "b"])
    assert batch.vectors == [[1.0, 0.0], [0.0, 1.0]] and batch.input_tokens == 4


def test_local_adapter_errors_become_provider_errors() -> None:
    adapter = OpenAICompatibleAdapter(
        "http://localhost:1", transport=httpx.MockTransport(lambda r: httpx.Response(503))
    )
    with pytest.raises(ProviderError, match="HTTPStatusError"):
        adapter.complete("m", ASK, GenerationParams())


# --- building from settings ----------------------------------------------------------------------


def test_default_settings_route_everything_to_the_stub() -> None:
    gateway = build_gateway(Settings(), clock=SimulatedClock(NOW))
    assert {r.adapter for r in gateway.routes.values()} == {"stub"}
    assert set(gateway.routes) >= {"extraction", "answer", "judge", "embedding"}
    assert gateway.policy.hosted_enabled is False


def test_routes_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(
        "AUTONOETIC_LLM_ROUTES",
        '{"extraction": {"adapter": "local", "model": "qwen3:8b", "max_tokens": 4096}}',
    )
    monkeypatch.setenv("AUTONOETIC_LLM_LOCAL_BASE_URL", "http://localhost:11434")
    gateway = build_gateway(Settings(), clock=SimulatedClock(NOW))
    route = gateway.routes["extraction"]
    assert (route.adapter, route.model, route.params.max_tokens) == ("local", "qwen3:8b", 4096)


def test_a_hosted_route_needs_the_opt_in() -> None:
    routes = {"answer": {"adapter": "anthropic", "model": "claude-opus-5-5"}}
    with pytest.raises(ValueError, match="AUTONOETIC_LLM_HOSTED_ENABLED"):
        build_gateway(Settings(llm_routes=routes), clock=SimulatedClock(NOW))
    gateway = build_gateway(  # builds without a key: the client is created on first use
        Settings(llm_routes=routes, llm_hosted_enabled=True), clock=SimulatedClock(NOW)
    )
    assert gateway.policy.hosted_enabled and gateway.spend_cap.limit_usd == 2.0
