"""Build the gateway from the model registry and settings.

Routes come from the model registry (``config/models/registry.yaml``, REQ-4.22-02), for the
profile ``AUTONOETIC_LLM_PROFILE`` names. The default profile, ``stub``, puts every route on the
stub adapter, so nothing is sent anywhere and nothing costs money; ``local`` uses the
evaluation PC's Ollama with the recorded champions and fallbacks. ``AUTONOETIC_LLM_ROUTES``
still overrides any route's champion, independently, so models can be swapped in settings
without code changes (the route keeps the profile's fallback). For example::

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

import logging
from collections.abc import Mapping

from sqlalchemy import Engine

from autonoetic.clock import Clock
from autonoetic.config import Settings
from autonoetic.llm_gateway.adapters.anthropic_hosted import AnthropicAdapter
from autonoetic.llm_gateway.adapters.base import ModelAdapter
from autonoetic.llm_gateway.adapters.ollama import OllamaAdapter
from autonoetic.llm_gateway.adapters.openai_compatible import OpenAICompatibleAdapter
from autonoetic.llm_gateway.adapters.stub import StubAdapter
from autonoetic.llm_gateway.breaker import shared_breakers
from autonoetic.llm_gateway.gateway import LlmGateway, ModelRoute
from autonoetic.llm_gateway.policy import ProviderPolicy, SpendCap
from autonoetic.llm_gateway.pricing import HOSTED_PRICES, Price
from autonoetic.llm_gateway.registry import ModelRegistry, default_registry, params_of
from autonoetic.llm_gateway.sinks import METRICS, AuditSink, DatabaseAuditSink, UsageSink
from autonoetic.llm_gateway.types import ProviderKind
from autonoetic.model_templates import default_templates

log = logging.getLogger(__name__)

# Every route on the stub (the registry's ``stub`` profile): tests and the model-free
# evaluation build gateways from these directly.
DEFAULT_ROUTES: dict[str, ModelRoute] = default_registry().routes_for("stub")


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


def build_routes(
    settings: Settings, registry: ModelRegistry | None = None
) -> dict[str, ModelRoute]:
    """The profile's routes, each champion overridden by ``AUTONOETIC_LLM_ROUTES`` where set.
    A route the registry does not have may be added that way; it has no fallback."""
    registry = registry or default_registry()
    routes = registry.routes_for(settings.llm_profile)
    for name, route in settings.llm_routes.items():
        if route.model not in registry.models:
            # SEC-16 / OTH-15: the model's licence and data terms are not in the registry.
            log.warning("model_not_in_registry", extra={"route": name, "model": route.model})
        before = routes.get(name)
        routes[name] = ModelRoute(
            route.adapter,
            route.model,
            params_of(route),
            fallback=before.fallback if before is not None else None,
        )
    return routes


def build_gateway(
    settings: Settings,
    *,
    clock: Clock,
    engine: Engine | None = None,
    usage: UsageSink | None = None,
    audit: AuditSink | None = None,
    adapters: Mapping[str, ModelAdapter] | None = None,
) -> LlmGateway:
    """``engine`` (the application role) enables database auditing of refused calls. The
    registry is read and checked here, so a gateway never starts from an invalid one.
    ``adapters`` replaces the configured adapters of the same names (tests)."""
    registry = default_registry()
    templates = default_templates()
    templates.check(
        {n: r.risk for n, r in registry.routes.items()}
    )  # REQ-4.22-06: templates only on known R0/R1 routes
    adapters = {**build_adapters(settings), **(adapters or {})}
    routes = build_routes(settings, registry)
    targets = [(n, r) for n, r in routes.items()]
    targets += [(f"{n} (fallback)", r.fallback) for n, r in routes.items() if r.fallback]
    for name, route in targets:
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
        retries=registry.retries,
        breakers=shared_breakers(registry.breaker),
        secrets=settings.secret_values(),
        templates=templates,
    )
    gateway.add_usage_sink(METRICS)  # Prometheus: model latency, calls and tokens (MC6)
    return gateway
