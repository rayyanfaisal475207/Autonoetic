"""Build the gateway from settings.

With no model settings at all, every route uses the stub adapter, so nothing is sent anywhere
and nothing costs money. A route is pointed at a real model with ``AUTONOETIC_LLM_ROUTES``,
for example::

    AUTONOETIC_LLM_LOCAL_BASE_URL=http://localhost:11434
    AUTONOETIC_LLM_ROUTES={"extraction": {"adapter": "local", "model": "qwen3:8b"}}

The hosted adapter exists only when ``AUTONOETIC_LLM_HOSTED_ENABLED=true``, and its spending is
capped by ``AUTONOETIC_LLM_HOSTED_SPEND_CAP_USD`` per gateway.
"""

from sqlalchemy import Engine

from autonoetic.clock import Clock
from autonoetic.config import Settings
from autonoetic.llm_gateway.adapters.anthropic_hosted import AnthropicAdapter
from autonoetic.llm_gateway.adapters.base import ModelAdapter
from autonoetic.llm_gateway.adapters.openai_compatible import OpenAICompatibleAdapter
from autonoetic.llm_gateway.adapters.stub import StubAdapter
from autonoetic.llm_gateway.gateway import LlmGateway, ModelRoute
from autonoetic.llm_gateway.policy import ProviderPolicy, SpendCap
from autonoetic.llm_gateway.sinks import AuditSink, DatabaseAuditSink, UsageSink
from autonoetic.llm_gateway.types import GenerationParams

# Routes every MVP 1 feature asks for. Each defaults to the stub until configured.
DEFAULT_ROUTES: dict[str, ModelRoute] = {
    "extraction": ModelRoute("stub", "stub-v1", GenerationParams(max_tokens=2048)),
    "answer": ModelRoute("stub", "stub-v1", GenerationParams(max_tokens=1024)),
    "judge": ModelRoute("stub", "stub-v1", GenerationParams(max_tokens=512)),
    "embedding": ModelRoute("stub", "hash-256"),
}


def build_adapters(settings: Settings) -> dict[str, ModelAdapter]:
    adapters: dict[str, ModelAdapter] = {"stub": StubAdapter()}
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
    return adapters


def build_routes(settings: Settings) -> dict[str, ModelRoute]:
    routes = dict(DEFAULT_ROUTES)
    for name, route in settings.llm_routes.items():
        routes[name] = ModelRoute(
            route.adapter, route.model, GenerationParams(max_tokens=route.max_tokens)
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
            hint = (
                " (set AUTONOETIC_LLM_HOSTED_ENABLED=true)"
                if route.adapter == "anthropic"
                else " (set AUTONOETIC_LLM_LOCAL_BASE_URL)"
                if route.adapter == "local"
                else ""
            )
            raise ValueError(f"route {name!r} uses adapter {route.adapter!r}, not configured{hint}")
    return LlmGateway(
        adapters=adapters,
        routes=routes,
        clock=clock,
        policy=ProviderPolicy(hosted_enabled=settings.llm_hosted_enabled),
        spend_cap=SpendCap(settings.llm_hosted_spend_cap_usd),
        usage=usage,
        audit=audit if audit is not None else DatabaseAuditSink(engine) if engine else None,
    )
