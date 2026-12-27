"""Build the gateway from settings.

With no model settings at all, every route uses the stub adapter, so nothing is sent anywhere
and nothing costs money. Each route (``extraction``, ``answer``, ``judge``, ``embedding``) is
pointed at a model with ``AUTONOETIC_LLM_ROUTES``, independently, so models can be swapped in
settings without code changes. For example, the evaluation PC's Ollama::

    AUTONOETIC_LLM_OLLAMA_BASE_URL=http://localhost:11434
    AUTONOETIC_LLM_ROUTES={"answer": {"adapter": "ollama", "model": "qwen3.5:4b",
        "temperature": 0, "seed": 42, "num_ctx": 16384, "think": false}}

Adapters, each present only when configured:

* ``stub``: in-process and deterministic; always present.
* ``ollama``: an Ollama server on our machines, native API (``AUTONOETIC_LLM_OLLAMA_BASE_URL``).
* ``local``: an OpenAI-compatible server on our machines (``AUTONOETIC_LLM_LOCAL_BASE_URL``).
* ``hosted``: any OpenAI-compatible hosted API, such as Gemini, Groq or OpenRouter
  (``AUTONOETIC_LLM_HOSTED_ENABLED`` and ``AUTONOETIC_LLM_HOSTED_BASE_URL``).
* ``anthropic``: Claude (``AUTONOETIC_LLM_HOSTED_ENABLED``).

Hosted adapters take synthetic data only, and their spending is capped by
``AUTONOETIC_LLM_HOSTED_SPEND_CAP_USD`` per gateway; ``AUTONOETIC_LLM_HOSTED_PRICES`` adds prices
for models the built-in table doesn't know (0 on a free tier).
"""

from sqlalchemy import Engine

from autonoetic.clock import Clock
from autonoetic.config import Settings
from autonoetic.llm_gateway.adapters.anthropic_hosted import AnthropicAdapter
from autonoetic.llm_gateway.adapters.base import ModelAdapter
from autonoetic.llm_gateway.adapters.ollama import OllamaAdapter
from autonoetic.llm_gateway.adapters.openai_compatible import OpenAICompatibleAdapter
from autonoetic.llm_gateway.adapters.stub import StubAdapter
from autonoetic.llm_gateway.gateway import LlmGateway, ModelRoute
from autonoetic.llm_gateway.policy import ProviderPolicy, SpendCap
from autonoetic.llm_gateway.pricing import HOSTED_PRICES, Price
from autonoetic.llm_gateway.sinks import METRICS, AuditSink, DatabaseAuditSink, UsageSink
from autonoetic.llm_gateway.types import GenerationParams, ProviderKind

# Routes every MVP 1 feature asks for. Each defaults to the stub until configured.
DEFAULT_ROUTES: dict[str, ModelRoute] = {
    "extraction": ModelRoute("stub", "stub-v1", GenerationParams(max_tokens=2048)),
    "answer": ModelRoute("stub", "stub-v1", GenerationParams(max_tokens=1024)),
    "judge": ModelRoute("stub", "stub-v1", GenerationParams(max_tokens=512)),
    "embedding": ModelRoute("stub", "hash-256"),
    # MVP 2 briefs (MVP2 8, M12): generation (R8's pipeline; prompt brief v2 by default) at the
    # registry's 2048 tokens, and the brief judge (judge_brief v1) used by the eval.
    "brief": ModelRoute("stub", "stub-v1", GenerationParams(max_tokens=2048)),
    "brief_judge": ModelRoute("stub", "stub-v1", GenerationParams(max_tokens=1024)),
    # MVP 3 Planning Agent (M3-08): milestone proposals (prompt planning-milestones v1). On the
    # stub the agent plans and proposes no milestones (``plans.decompose.planning_model``).
    "planning": ModelRoute("stub", "stub-v1", GenerationParams(max_tokens=1024)),
}


def build_adapters(settings: Settings) -> dict[str, ModelAdapter]:
    adapters: dict[str, ModelAdapter] = {"stub": StubAdapter()}
    if settings.llm_ollama_base_url:
        adapters["ollama"] = OllamaAdapter(
            settings.llm_ollama_base_url,
            api_key=settings.llm_ollama_api_key,
            timeout_s=settings.llm_timeout_s,
        )
    if settings.llm_local_base_url:
        adapters["local"] = OpenAICompatibleAdapter(
            settings.llm_local_base_url,
            api_key=settings.llm_local_api_key,
            timeout_s=settings.llm_timeout_s,
        )
    if settings.llm_hosted_enabled:
        adapters["anthropic"] = AnthropicAdapter(
            api_key=settings.llm_anthropic_api_key, timeout_s=settings.llm_timeout_s
        )
        if settings.llm_hosted_base_url:
            adapters["hosted"] = OpenAICompatibleAdapter(
                settings.llm_hosted_base_url,
                name="hosted",
                kind=ProviderKind.HOSTED,
                api_prefix="",
                api_key=settings.llm_hosted_api_key,
                timeout_s=settings.llm_timeout_s,
                min_interval_s=settings.llm_hosted_min_interval_s,
                max_retries=settings.llm_hosted_max_retries,
            )
    return adapters


def hosted_prices(settings: Settings) -> dict[str, Price]:
    """The built-in price table plus the configured prices (which win for the same model)."""
    prices = dict(HOSTED_PRICES)
    for model, price in settings.llm_hosted_prices.items():
        prices[model] = Price(float(price["input_per_mtok"]), float(price["output_per_mtok"]))
    return prices


def build_routes(settings: Settings) -> dict[str, ModelRoute]:
    routes = dict(DEFAULT_ROUTES)
    for name, route in settings.llm_routes.items():
        routes[name] = ModelRoute(
            route.adapter,
            route.model,
            GenerationParams(
                max_tokens=route.max_tokens,
                temperature=route.temperature,
                seed=route.seed,
                num_ctx=route.num_ctx,
                think=route.think,
                reasoning_effort=route.reasoning_effort,
            ),
        )
    return routes


def build_gateway(
    settings: Settings,
    *,
    clock: Clock,
    engine: Engine | None = None,
    usage: UsageSink | None = None,
    audit: AuditSink | None = None,
) -> LlmGateway:
    """``engine`` (the application role) enables database auditing of refused calls."""
    adapters = build_adapters(settings)
    routes = build_routes(settings)
    for name, route in routes.items():
        if route.adapter not in adapters:
            hint = {
                "anthropic": " (set AUTONOETIC_LLM_HOSTED_ENABLED=true)",
                "hosted": (
                    " (set AUTONOETIC_LLM_HOSTED_ENABLED=true and AUTONOETIC_LLM_HOSTED_BASE_URL)"
                ),
                "local": " (set AUTONOETIC_LLM_LOCAL_BASE_URL)",
                "ollama": " (set AUTONOETIC_LLM_OLLAMA_BASE_URL)",
            }.get(route.adapter, "")
            raise ValueError(f"route {name!r} uses adapter {route.adapter!r}, not configured{hint}")
    gateway = LlmGateway(
        adapters=adapters,
        routes=routes,
        clock=clock,
        policy=ProviderPolicy(hosted_enabled=settings.llm_hosted_enabled),
        spend_cap=SpendCap(settings.llm_hosted_spend_cap_usd, hosted_prices(settings)),
        usage=usage,
        audit=audit if audit is not None else DatabaseAuditSink(engine) if engine else None,
    )
    gateway.add_usage_sink(METRICS)  # Prometheus: model latency, calls and tokens (MC6)
    return gateway
