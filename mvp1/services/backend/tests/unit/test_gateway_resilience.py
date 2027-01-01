"""Model gateway resilience (MVP3 R1): routes from the model registry (REQ-4.22-02), one retry
and a circuit breaker per route target (REQ-4.22-04, -05), and the fallback chain champion →
fallback → template → abstention (REQ-4.22-06); the registry's model facts (SEC-16, OTH-15).

Fault injection: adapters that fail on a script, so every chain step and every breaker state is
reached without a real model.
"""

import copy
import json
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
from autonoetic_contracts.enums import DataClass
from prometheus_client import REGISTRY
from pydantic import BaseModel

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
    SpendCap,
    StructuredOutputError,
    UsageLog,
    build_gateway,
)
from autonoetic.llm_gateway.adapters.ollama import OllamaAdapter
from autonoetic.llm_gateway.adapters.stub import StubAdapter
from autonoetic.llm_gateway.breaker import BreakerRule, Breakers, BreakerState
from autonoetic.llm_gateway.errors import ModelUnavailableError, TemplateRefusedError, transient
from autonoetic.llm_gateway.factory import DEFAULT_ROUTES, build_routes
from autonoetic.llm_gateway.registry import (
    MODEL_FACTS,
    RegistryError,
    default_registry,
    parse_registry,
    registry_path,
)
from autonoetic.llm_gateway.types import Completion, EmbeddingBatch
from autonoetic.model_templates import (
    TemplateConfigError,
    default_templates,
    parse_templates,
    templates_path,
)
from autonoetic.runs.record import RunUsage, Steps

NOW = datetime(2026, 3, 2, 9, 0, tzinfo=UTC)
SYNTHETIC = CallContext.synthetic(purpose="test", prompt_id="unit", prompt_version="1")
ASK = [Message("user", "When is the CS-401 midterm?")]


class Reply(BaseModel):
    answer: str


class Flaky:
    """A local adapter that raises the scripted errors in turn, then answers."""

    kind = ProviderKind.LOCAL

    def __init__(self, name: str, *failures: Exception | None, reply: str = "ok") -> None:
        self.name = name
        self.failures = list(failures)
        self.reply = reply
        self.calls = 0

    def complete(
        self,
        model: str,
        messages: Sequence[Message],
        params: GenerationParams,
        json_schema: dict[str, Any] | None = None,
    ) -> Completion:
        self.calls += 1
        if self.failures:
            failure = self.failures.pop(0)
            if failure is not None:
                raise failure
        return Completion(self.reply, 10, 2, model, "end_turn")

    def embed(self, model: str, texts: Sequence[str]) -> EmbeddingBatch:
        self.calls += 1
        return EmbeddingBatch([[0.0] for _ in texts], 1)


def down() -> ProviderError:
    return ProviderError("champion: ConnectError", retryable=True)


def bad_request() -> ProviderError:
    return ProviderError("champion: HTTPStatusError", retryable=False)


class Ticks:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def _gateway(
    champion: Any,
    fallback: Any | None = None,
    *,
    failures: int = 3,
    ticks: Ticks | None = None,
    hosted_enabled: bool = False,
) -> tuple[LlmGateway, UsageLog]:
    adapters = {"champion": champion}
    fallback_route = None
    if fallback is not None:
        adapters["fallback"] = fallback
        fallback_route = ModelRoute("fallback", "big", GenerationParams(max_tokens=64))
    route = ModelRoute("champion", "small", GenerationParams(max_tokens=64), fallback_route)
    usage = UsageLog()
    gateway = LlmGateway(
        adapters=adapters,
        # "answer" states facts and abstains; "brief" may use its shell (template-replies-v1.json)
        routes={"answer": route, "brief": route},
        clock=SimulatedClock(NOW),
        policy=ProviderPolicy(hosted_enabled=hosted_enabled),
        spend_cap=SpendCap(0.0),
        usage=usage,
        breakers=Breakers(BreakerRule(failures, 30.0), monotonic=ticks or Ticks()),
    )
    return gateway, usage


def _steps(result: Any) -> list[tuple[str, str]]:
    return [(s.step, s.outcome) for s in result.provenance.steps]


def _sample(name: str, **labels: str) -> float:
    return REGISTRY.get_sample_value(name, labels) or 0.0


# --- REQ-4.22-02: routes from the registry ------------------------------------------------------


def test_tc_4_22_02_routes_come_from_the_registry_profile_and_the_settings_override_them() -> None:
    registry = default_registry()
    assert build_routes(Settings()) == registry.routes_for("stub") == DEFAULT_ROUTES
    assert {r.adapter for r in DEFAULT_ROUTES.values()} == {"stub"}

    local = build_routes(Settings(llm_profile="local"))
    assert local["answer"].model == "qwen3.5:4b" and local["answer"].fallback is not None
    assert local["answer"].fallback.model == "qwen3.5:9b"
    assert local["answer"].params.num_ctx == 16384 and local["answer"].params.think is False

    # The tunnel set-up: AUTONOETIC_LLM_ROUTES replaces the champion; the fallback stays.
    tunnel = Settings(
        llm_profile="local",
        llm_routes={"answer": {"adapter": "ollama", "model": "qwen3.5:4b", "max_tokens": 900}},
    )
    answer = build_routes(tunnel)["answer"]
    assert answer.params.max_tokens == 900 and answer.fallback == local["answer"].fallback
    added = build_routes(Settings(llm_routes={"other": {"adapter": "stub", "model": "x"}}))
    assert added["other"].fallback is None


def test_tc_4_22_02_a_profile_whose_adapters_are_not_configured_does_not_start() -> None:
    with pytest.raises(ValueError, match="fallback.*ollama|ollama"):
        build_gateway(Settings(llm_profile="local"), clock=SimulatedClock(NOW))
    with pytest.raises(RegistryError, match="no profile 'nope'"):
        build_gateway(Settings(llm_profile="nope"), clock=SimulatedClock(NOW))
    ready = build_gateway(
        Settings(llm_profile="local", llm_ollama_base_url="http://ollama.test"),
        clock=SimulatedClock(NOW),
    )
    assert ready.routes["judge"].fallback is not None and ready.retries == 1
    assert ready.breakers.rule == default_registry().breaker


def _registry(**changes: Any) -> str:
    data = json.loads(
        "\n".join(
            line
            for line in registry_path().read_text(encoding="utf-8").splitlines()
            if not line.lstrip().startswith("#")
        )
    )
    for path, value in changes.items():
        node = data
        keys = path.split("__")
        for key in keys[:-1]:
            node = node[key]
        if value is None:
            node.pop(keys[-1])
        else:
            node[keys[-1]] = value
    return json.dumps(data)


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        (
            {
                "routes__extraction__profiles__local__fallback": {
                    "adapter": "ollama",
                    "model": "qwen3.5:9b",
                }
            },
            "routes.extraction.profiles.local.fallback: the route's fallback is 'never",
        ),
        ({"routes__planning__risk": "R2"}, "only R0 and R1 outputs may fall back"),
        ({"routes__answer__fallback": "maybe"}, "expected 'allowed' or 'never: <why>'"),
        (
            {"routes__answer__profiles__local__champion__model": "unknown:1b"},
            "'unknown:1b' is not in models",
        ),
        ({"routes__judge__profiles__local": None}, "routes.judge.profiles.local: missing"),
        ({"models__qwen3.5:9b__retention": None}, "models.qwen3.5:9b.retention"),
        ({"models__bge-m3__training_use": " "}, "models.bge-m3.training_use"),
        ({"gateway__retries": 2}, "gateway.retries"),
        ({"gateway__breaker__failures": 0}, "gateway.breaker.failures"),
        ({"profiles__default": "gpu"}, "profiles.default"),
    ],
)
def test_tc_4_22_02_the_registry_is_checked_when_it_is_read(
    changes: dict[str, Any], message: str
) -> None:
    with pytest.raises(RegistryError, match=message.replace(".", r"\.").replace("(", r"\(")):
        parse_registry(_registry(**changes))


def test_the_shipped_registry_is_json_with_comments_and_parses() -> None:
    assert parse_registry(registry_path().read_text(encoding="utf-8")).version == "models-v2"
    with pytest.raises(RegistryError, match="not JSON"):
        parse_registry("roles:\n  answer: {}\n")


# --- SEC-16, OTH-15: what each model records ---------------------------------------------------


def test_sec_16_oth_15_every_model_records_its_licence_review_retention_and_training_use() -> None:
    registry = default_registry()
    for name, facts in registry.models.items():
        for fact in MODEL_FACTS:
            assert getattr(facts, fact).strip(), (name, fact)
    # Nothing is guessed: what the records do not hold says so.
    assert registry.models["bge-base-en-v1.5"].unrecorded() == MODEL_FACTS
    assert "licence_reviewed" in registry.models["qwen3.5:4b"].unrecorded()
    assert registry.models["qwen3.5:4b"].licence.startswith("Apache-2.0")
    # Every model a route can reach is in the registry.
    for spec in registry.routes.values():
        for targets in spec.profiles.values():
            for target in (targets.champion, targets.fallback):
                assert target is None or target.model in registry.models


# --- REQ-4.22-06: which routes may fall back ---------------------------------------------------


def test_tc_4_22_06_only_r0_and_r1_routes_fall_back_never_extraction_or_embeddings() -> None:
    registry = default_registry()
    local = registry.routes_for("local")
    assert local["extraction"].fallback is None  # time-sensitive extraction
    assert local["embedding"].fallback is None  # another vector space
    for name in ("answer", "judge", "brief", "brief_judge"):
        assert local[name].fallback is not None, name
    for name, spec in registry.routes.items():
        assert not spec.fallback_allowed or spec.risk in ("R0", "R1"), name


# --- REQ-4.22-04, -05: one retry, never for an invalid request ----------------------------------


def test_tc_4_22_04_a_recoverable_failure_is_retried_once() -> None:
    champion = Flaky("champion", down())
    gateway, usage = _gateway(champion)
    result = gateway.generate(SYNTHETIC, "answer", ASK)
    assert result.text == "ok" and champion.calls == 2
    assert _steps(result) == [("champion", "ok")]
    [record] = usage.records
    assert record.outcome is Outcome.OK and record.attempts == 2 and record.step == "champion"


def test_tc_4_22_04_a_second_recoverable_failure_is_not_retried_again() -> None:
    champion = Flaky("champion", down(), down(), down())
    gateway, usage = _gateway(champion)
    with pytest.raises(ModelUnavailableError, match="no model step succeeded"):
        gateway.generate(SYNTHETIC, "answer", ASK)
    assert champion.calls == 2
    assert usage.records[-1].outcome is Outcome.ERROR and usage.records[-1].attempts == 2


def test_tc_4_22_05_an_invalid_request_is_never_retried() -> None:
    champion = Flaky("champion", bad_request())
    gateway, usage = _gateway(champion)
    with pytest.raises(ProviderError):
        gateway.generate(SYNTHETIC, "answer", ASK)
    assert champion.calls == 1 and usage.records[-1].attempts == 1


@pytest.mark.parametrize(
    ("error", "recoverable"),
    [
        (httpx.ConnectError("refused"), True),
        (httpx.ReadTimeout("slow"), True),
        (408, True),
        (429, True),
        (500, True),
        (503, True),
        (400, False),
        (401, False),
        (404, False),
        (ValueError("bad json"), False),
    ],
)
def test_tc_4_22_05_recoverable_failures_are_told_from_invalid_requests(
    error: Any, recoverable: bool
) -> None:
    if isinstance(error, int):
        request = httpx.Request("POST", "http://model.test/api/chat")
        error = httpx.HTTPStatusError(
            "status", request=request, response=httpx.Response(error, request=request)
        )
    assert transient(error) is recoverable


@pytest.mark.parametrize(("status", "retried"), [(503, True), (400, False)])
def test_tc_4_22_05_the_ollama_adapter_marks_what_may_be_retried(
    status: int, retried: bool
) -> None:
    seen: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(status)
        return httpx.Response(status, json={"error": "x"})

    adapter = OllamaAdapter("http://ollama.test", transport=httpx.MockTransport(handler))
    gateway = LlmGateway(
        adapters={"ollama": adapter},
        routes={"answer": ModelRoute("ollama", "qwen3.5:4b")},
        clock=SimulatedClock(NOW),
    )
    with pytest.raises(ProviderError):
        gateway.generate(SYNTHETIC, "answer", ASK)
    assert len(seen) == (2 if retried else 1)


# --- REQ-4.22-06: the fallback chain -----------------------------------------------------------


def test_tc_4_22_06_the_champion_then_the_fallback_each_step_recorded() -> None:
    champion, fallback = Flaky("champion", down(), down()), Flaky("fallback", reply="from 9b")
    gateway, usage = _gateway(champion, fallback)
    result = gateway.generate(SYNTHETIC, "answer", ASK)
    assert result.text == "from 9b" and result.provenance.model == "big"
    assert _steps(result) == [("champion", "error"), ("fallback", "ok")]
    assert result.provenance.fallback_used  # never silent: the provenance says so
    assert [(r.step, r.outcome) for r in usage.records] == [
        ("champion", Outcome.ERROR),
        ("fallback", Outcome.OK),
    ]
    assert result.provenance.steps[0].reason == "ProviderError"


def test_tc_4_22_06_an_invalid_structured_reply_also_falls_back() -> None:
    champion = Flaky("champion", reply="not json")
    fallback = Flaky("fallback", reply='{"answer": "yes"}')
    gateway, _ = _gateway(champion, fallback)
    result = gateway.generate_structured(SYNTHETIC, "answer", ASK, Reply)
    assert result.value == Reply(answer="yes") and champion.calls == 2  # the one repair first
    assert _steps(result) == [("champion", "invalid"), ("fallback", "ok")]


def test_tc_4_22_06_the_template_answers_when_every_model_step_fails() -> None:
    gateway, usage = _gateway(Flaky("champion", down(), down()), Flaky("fallback", down(), down()))
    result = gateway.generate(SYNTHETIC, "brief", ASK, template=lambda: "fixed text")
    assert result.text == "fixed text" and result.provenance.adapter == "template"
    assert _steps(result) == [
        ("champion", "error"),
        ("fallback", "error"),
        ("template", "template"),
    ]
    # The trace names the template and its version; the product discloses it.
    assert result.provenance.template_used and not result.provenance.fallback_used
    assert result.provenance.steps[-1].model == "brief_shell"
    assert result.provenance.params == {
        "template": "brief_shell",
        "template_version": "template-replies-v1",
    }
    assert result.usage.outcome is Outcome.TEMPLATE and result.usage.attempts == 0
    assert len(usage.records) == 2  # a template is not a model call

    structured = gateway.generate_structured(
        SYNTHETIC, "brief", ASK, Reply, template=lambda: Reply(answer="later")
    )
    assert structured.value.answer == "later" and structured.raw_text == '{"answer":"later"}'


def test_tc_4_22_06_a_text_call_on_a_shell_route_gets_the_configured_template() -> None:
    gateway, _ = _gateway(Flaky("champion", down(), down()))
    result = gateway.generate(SYNTHETIC, "brief", ASK)
    shell = default_templates().get("brief_shell")
    assert result.text == shell.text and "no AI text was written" in result.text
    assert result.provenance.template_used


def test_tc_4_22_06_a_route_that_states_facts_refuses_a_template_and_abstains() -> None:
    champion = Flaky("champion", down(), down())
    gateway, usage = _gateway(champion)
    with pytest.raises(TemplateRefusedError):  # before any model call
        gateway.generate(SYNTHETIC, "answer", ASK, template=lambda: "fixed text")
    with pytest.raises(TemplateRefusedError):
        gateway.generate_structured(
            SYNTHETIC, "answer", ASK, Reply, template=lambda: Reply(answer="later")
        )
    assert champion.calls == 0 and usage.records == []
    with pytest.raises(ModelUnavailableError) as caught:  # no template: it abstains
        gateway.generate(SYNTHETIC, "answer", ASK)
    assert caught.value.steps[-1].step == "abstain"


@pytest.mark.parametrize(
    ("route", "risk"),
    [
        ("answer", "R0"),
        ("extraction", "R0"),
        ("judge", "R0"),
        ("brief_judge", "R0"),
        ("embedding", "R0"),
        ("planning", "R1"),
    ],
)
def test_tc_4_22_06_every_fact_route_of_each_risk_class_abstains(route: str, risk: str) -> None:
    """R0 and R1 routes that state facts (or carry action payloads) never take a template; the
    registry has no R2+ route, and a template may never name one."""
    assert default_registry().routes[route].risk == risk
    assert default_templates().for_route(route) is None and route in default_templates().never


def test_tc_4_22_06_the_template_file_matches_the_registry() -> None:
    templates, registry = default_templates(), default_registry()
    templates.check({n: r.risk for n, r in registry.routes.items()})
    # Every registry route is a shell route or listed under never: none is left to chance.
    shells = {t.route for t in templates.templates.values() if t.route}
    assert shells | set(templates.never) == set(registry.routes)
    assert shells == {"brief"}
    for template in templates.templates.values():  # each says plainly no model wrote it
        assert "without AI" in template.disclosure


def test_tc_4_22_06_a_template_on_an_r2_route_or_a_never_route_is_refused() -> None:
    base = json.loads(templates_path().read_text(encoding="utf-8"))
    in_never = copy.deepcopy(base)
    in_never["templates"]["retry"]["route"] = "answer"
    with pytest.raises(TemplateConfigError, match="never"):
        parse_templates(json.dumps(in_never))
    unknown = copy.deepcopy(base)
    unknown["templates"]["retry"]["route"] = "actions"
    with pytest.raises(TemplateConfigError, match="registry"):
        parse_templates(json.dumps(unknown)).check({"brief": "R0"})
    with pytest.raises(TemplateConfigError, match="R0/R1"):
        parse_templates(json.dumps(unknown)).check({"brief": "R0", "actions": "R2"})


def test_tc_4_22_06_with_no_template_the_caller_abstains() -> None:
    gateway, _ = _gateway(Flaky("champion", down(), down()), Flaky("fallback", bad_request()))
    with pytest.raises(ModelUnavailableError) as caught:
        gateway.generate(SYNTHETIC, "answer", ASK)
    assert isinstance(caught.value, ProviderError)  # callers already handle it
    assert [(s.step, s.outcome) for s in caught.value.steps] == [
        ("champion", "error"),
        ("fallback", "error"),
        ("abstain", "unavailable"),
    ]

    invalid, _ = _gateway(Flaky("champion", reply="not json"))
    with pytest.raises(StructuredOutputError) as kept:  # E03 counts it as before
        invalid.generate_structured(SYNTHETIC, "answer", ASK, Reply)
    assert [s.step for s in kept.value.steps] == ["champion", "abstain"]  # type: ignore[attr-defined]


def test_tc_4_22_06_a_refusal_never_falls_back() -> None:
    class Hosted(Flaky):
        kind = ProviderKind.HOSTED

    hosted, fallback = Hosted("champion"), Flaky("fallback")
    gateway, _ = _gateway(hosted, fallback)
    real = CallContext(
        data_class=DataClass.REAL, purpose="answer", prompt_id="unit", prompt_version="1"
    )
    with pytest.raises(PolicyBlockedError):
        gateway.generate(real, "answer", ASK)
    with pytest.raises(PolicyBlockedError):  # hosted not enabled
        gateway.generate(SYNTHETIC, "answer", ASK)
    capped, _ = _gateway(hosted, fallback, hosted_enabled=True)
    with pytest.raises(BudgetExceededError):
        capped.generate(SYNTHETIC, "answer", ASK)
    assert hosted.calls == 0 and fallback.calls == 0


def test_tc_4_22_06_each_step_is_in_the_runs_decision_trace() -> None:
    gateway, _ = _gateway(Flaky("champion", down(), down()), Flaky("fallback"))
    usage, steps = RunUsage(), Steps()
    ctx = CallContext.synthetic(purpose="test", prompt_id="unit", prompt_version="1")
    ctx = CallContext(
        data_class=ctx.data_class,
        purpose=ctx.purpose,
        prompt_id=ctx.prompt_id,
        prompt_version=ctx.prompt_version,
        usage=usage,
    )
    with steps.step("generate", usage):
        gateway.generate(ctx, "answer", ASK)
    calls = steps.items[-1]["calls"]
    assert [(c["step"], c["outcome"]) for c in calls] == [("champion", "error"), ("fallback", "ok")]
    assert usage.calls == 2


def test_a_champion_that_answers_leaves_the_trace_as_before() -> None:
    gateway, _ = _gateway(StubAdapter("champion"))
    usage, steps = RunUsage(), Steps()
    ctx = CallContext(
        data_class=DataClass.SYNTHETIC,
        purpose="test",
        prompt_id="unit",
        prompt_version="1",
        usage=usage,
    )
    with steps.step("generate", usage):
        result = gateway.generate(ctx, "answer", ASK)
    assert set(steps.items[-1]["calls"][0]) == {"ms", "tokens_in", "tokens_out"}
    assert _steps(result) == [("champion", "ok")] and not result.provenance.fallback_used


# --- REQ-4.22-04: the circuit breaker ------------------------------------------------------------


def test_tc_4_22_04_the_breaker_opens_half_opens_and_closes() -> None:
    ticks = Ticks()
    breakers = Breakers(BreakerRule(failures=3, open_s=30.0), monotonic=ticks)
    key = ("answer", "ollama:qwen3.5:4b")
    for _ in range(2):
        breakers.failure(*key)
    assert breakers.state(*key) is BreakerState.CLOSED and breakers.allow(*key)
    breakers.failure(*key)
    assert breakers.state(*key) is BreakerState.OPEN and not breakers.allow(*key)
    assert _sample("autonoetic_model_breaker_state", route=key[0], target=key[1]) == 2

    ticks.now += 30
    assert breakers.allow(*key)  # the one trial call
    assert breakers.state(*key) is BreakerState.HALF_OPEN and not breakers.allow(*key)
    assert _sample("autonoetic_model_breaker_state", route=key[0], target=key[1]) == 1
    breakers.failure(*key)  # the trial failed: open again, for another 30 s
    assert breakers.state(*key) is BreakerState.OPEN and not breakers.allow(*key)

    ticks.now += 30
    assert breakers.allow(*key)
    breakers.success(*key)
    assert breakers.state(*key) is BreakerState.CLOSED and breakers.allow(*key)
    assert _sample("autonoetic_model_breaker_state", route=key[0], target=key[1]) == 0
    [snapshot] = breakers.snapshot()
    assert snapshot.failures == 0 and snapshot.state is BreakerState.CLOSED


def test_tc_4_22_04_an_open_circuit_skips_its_target_until_the_trial_succeeds() -> None:
    ticks = Ticks()
    champion = Flaky("champion", down(), down())
    fallback = Flaky("fallback", reply="from 9b")
    gateway, usage = _gateway(champion, fallback, failures=1, ticks=ticks)
    before = _sample(
        "autonoetic_model_chain_steps_total",
        route="answer",
        step="champion",
        outcome="circuit_open",
    )

    assert gateway.generate(SYNTHETIC, "answer", ASK).text == "from 9b"
    assert gateway.breakers.state("answer", "champion:small") is BreakerState.OPEN
    second = gateway.generate(SYNTHETIC, "answer", ASK)
    assert champion.calls == 2  # skipped while open: no third call
    assert _steps(second) == [("champion", "circuit_open"), ("fallback", "ok")]
    assert len(usage.records) == 3  # an open circuit is not a model call
    after = _sample(
        "autonoetic_model_chain_steps_total",
        route="answer",
        step="champion",
        outcome="circuit_open",
    )
    assert after == before + 1

    ticks.now += 30  # half-open: the champion is tried once, answers, and the circuit closes
    third = gateway.generate(SYNTHETIC, "answer", ASK)
    assert third.text == "ok" and _steps(third) == [("champion", "ok")]
    assert gateway.breakers.state("answer", "champion:small") is BreakerState.CLOSED


def test_tc_4_22_04_an_invalid_reply_does_not_open_the_circuit() -> None:
    gateway, _ = _gateway(Flaky("champion", reply="not json"), failures=1)
    for _ in range(3):
        with pytest.raises(StructuredOutputError):
            gateway.generate_structured(SYNTHETIC, "answer", ASK, Reply)
    assert gateway.breakers.state("answer", "champion:small") is BreakerState.CLOSED


def test_embeddings_are_retried_and_guarded_too() -> None:
    tries: list[str] = []

    def fail(model: str, texts: Sequence[str]) -> EmbeddingBatch:
        tries.append(model)
        raise down()

    champion = Flaky("champion")
    champion.embed = fail  # type: ignore[method-assign]
    gateway, _ = _gateway(champion, failures=2)
    for _ in range(2):  # each call: the request and its one retry, then one breaker failure
        with pytest.raises(ModelUnavailableError):
            gateway.embed(SYNTHETIC, "answer", ["a"])
    assert len(tries) == 4
    assert gateway.breakers.state("answer", "champion:small") is BreakerState.OPEN


def test_the_registry_path_can_be_set(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = tmp_path / "registry.yaml"
    target.write_text(_registry(gateway__breaker__open_s=5), encoding="utf-8")
    monkeypatch.setenv("AUTONOETIC_MODEL_REGISTRY", str(target))
    assert registry_path() == target
    from autonoetic.llm_gateway.registry import load_registry

    assert load_registry().breaker.open_s == 5


def test_tc_4_22_06_an_open_circuit_with_no_fallback_abstains_without_a_call() -> None:
    champion = Flaky("champion", down(), down())
    gateway, usage = _gateway(champion, failures=1)
    with pytest.raises(ModelUnavailableError):
        gateway.generate(SYNTHETIC, "answer", ASK)
    with pytest.raises(ModelUnavailableError, match="circuit_open") as caught:
        gateway.generate(SYNTHETIC, "answer", ASK)
    assert [(s.step, s.outcome) for s in caught.value.steps] == [
        ("champion", "circuit_open"),
        ("abstain", "unavailable"),
    ]
    assert champion.calls == 2 and len(usage.records) == 1
