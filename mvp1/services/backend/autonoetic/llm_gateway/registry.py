"""The model registry (``config/models/registry.yaml``): models and the routes the gateway reads.

REQ-4.22-02: every route's champion and, where allowed, its fallback come from the registry,
for the profile ``AUTONOETIC_LLM_PROFILE`` names (``stub`` by default). The file is checked
when it is read, so a gateway never starts from a registry that is not valid:

* every route has every profile, and each profile names a champion;
* a fallback only on a route whose ``fallback`` is ``"allowed"``, and only for risk classes
  R0 and R1 (REQ-4.22-06);
* every model a profile names is in ``models``;
* every model records ``licence``, ``licence_reviewed``, ``retention`` and ``training_use``
  (SEC-16, OTH-15), with ``unrecorded`` where the records hold no answer;
* the gateway rules (one retry, the circuit breaker) are in range.

The file is JSON with full-line ``#`` comments, like the other files in ``config/``.
"""

import json
import os
from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from autonoetic.config.settings import LlmRouteSetting
from autonoetic.llm_gateway.breaker import BreakerRule
from autonoetic.llm_gateway.gateway import ModelRoute
from autonoetic.llm_gateway.types import GenerationParams
from autonoetic.paths import config_path

ENV_PATH = "AUTONOETIC_MODEL_REGISTRY"
DEFAULT_PATH = config_path("models", "registry.yaml")
MODEL_FACTS = ("licence", "licence_reviewed", "retention", "training_use")
RISK_CLASSES = ("R0", "R1", "R2", "R3", "R4", "R5")
FALLBACK_RISKS = frozenset({"R0", "R1"})  # REQ-4.22-06
UNRECORDED = "unrecorded"


class RegistryError(ValueError):
    """The model registry is not valid; the gateway does not start from it."""


@dataclass(frozen=True, slots=True)
class ModelFacts:
    """What SEC-16 and OTH-15 need recorded for a model."""

    name: str
    kind: str
    licence: str
    licence_reviewed: str
    retention: str
    training_use: str

    def unrecorded(self) -> tuple[str, ...]:
        """The facts the records do not hold yet."""
        return tuple(fact for fact in MODEL_FACTS if getattr(self, fact).startswith(UNRECORDED))


@dataclass(frozen=True, slots=True)
class RouteTargets:
    champion: ModelRoute
    fallback: ModelRoute | None


@dataclass(frozen=True, slots=True)
class RouteSpec:
    name: str
    risk: str
    fallback_allowed: bool
    profiles: Mapping[str, RouteTargets]


@dataclass(frozen=True, slots=True)
class ModelRegistry:
    version: str
    default_profile: str
    profile_names: tuple[str, ...]
    retries: int
    breaker: BreakerRule
    models: Mapping[str, ModelFacts]
    routes: Mapping[str, RouteSpec]

    def routes_for(self, profile: str | None = None) -> dict[str, ModelRoute]:
        """Each route's champion, with its fallback attached where the route allows one."""
        name = profile or self.default_profile
        if name not in self.profile_names:
            known = ", ".join(self.profile_names)
            raise RegistryError(f"no profile {name!r} in the model registry (known: {known})")
        out: dict[str, ModelRoute] = {}
        for route_name, spec in self.routes.items():
            targets = spec.profiles[name]
            out[route_name] = ModelRoute(
                targets.champion.adapter,
                targets.champion.model,
                targets.champion.params,
                fallback=targets.fallback,
            )
        return out

    def allows_fallback(self, route: str) -> bool:
        spec = self.routes.get(route)
        return spec is not None and spec.fallback_allowed


def _strip_comments(raw: str) -> str:
    return "\n".join(line for line in raw.splitlines() if not line.lstrip().startswith("#"))


def _section(data: Mapping[str, Any], key: str, where: str = "") -> dict[str, Any]:
    value = data.get(key)
    if not isinstance(value, dict):
        raise RegistryError(f"{where}{key}: expected an object")
    return value


def _text(data: Mapping[str, Any], key: str, where: str) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value.strip():
        raise RegistryError(f"{where}{key}: expected a non-empty string")
    return value


def _number(data: Mapping[str, Any], key: str, low: float, high: float, where: str) -> float:
    value = data.get(key)
    if not isinstance(value, int | float) or isinstance(value, bool):
        raise RegistryError(f"{where}{key}: expected a number")
    if not low <= value <= high:
        raise RegistryError(f"{where}{key}: {value} is outside [{low}, {high}]")
    return float(value)


def _target(data: Any, where: str, models: Mapping[str, ModelFacts]) -> ModelRoute:
    if not isinstance(data, dict):
        raise RegistryError(f"{where}: expected an object")
    try:
        setting = LlmRouteSetting.model_validate(data)
    except ValidationError as exc:
        first = exc.errors(include_url=False)[0]
        field = ".".join(str(p) for p in first["loc"])
        raise RegistryError(f"{where}.{field}: {first['msg']}") from exc
    if setting.model not in models:
        raise RegistryError(f"{where}.model: {setting.model!r} is not in models")
    return ModelRoute(setting.adapter, setting.model, params_of(setting))


def params_of(setting: LlmRouteSetting) -> GenerationParams:
    return GenerationParams(
        max_tokens=setting.max_tokens,
        temperature=setting.temperature,
        seed=setting.seed,
        num_ctx=setting.num_ctx,
        think=setting.think,
        reasoning_effort=setting.reasoning_effort,
    )


def _model(name: str, data: Any) -> ModelFacts:
    where = f"models.{name}."
    if not isinstance(data, dict):
        raise RegistryError(f"models.{name}: expected an object")
    facts = {fact: _text(data, fact, where) for fact in MODEL_FACTS}
    return ModelFacts(name=name, kind=_text(data, "kind", where), **facts)


def _route(
    name: str, data: Any, profiles: tuple[str, ...], models: Mapping[str, ModelFacts]
) -> RouteSpec:
    where = f"routes.{name}."
    if not isinstance(data, dict):
        raise RegistryError(f"routes.{name}: expected an object")
    risk = _text(data, "risk", where)
    if risk not in RISK_CLASSES:
        raise RegistryError(f"{where}risk: {risk!r} is not one of {', '.join(RISK_CLASSES)}")
    fallback = _text(data, "fallback", where)
    if fallback != "allowed" and not fallback.startswith("never: "):
        raise RegistryError(f"{where}fallback: expected 'allowed' or 'never: <why>'")
    allowed = fallback == "allowed"
    if allowed and risk not in FALLBACK_RISKS:
        raise RegistryError(f"{where}fallback: only R0 and R1 outputs may fall back (REQ-4.22-06)")
    given = _section(data, "profiles", where)
    unknown = sorted(set(given) - set(profiles))
    if unknown:
        raise RegistryError(f"{where}profiles: unknown profile {unknown[0]!r}")
    targets: dict[str, RouteTargets] = {}
    for profile in profiles:
        if profile not in given:
            raise RegistryError(f"{where}profiles.{profile}: missing")
        entry = given[profile]
        at = f"{where}profiles.{profile}"
        if not isinstance(entry, dict) or "champion" not in entry:
            raise RegistryError(f"{at}.champion: missing")
        extra = sorted(set(entry) - {"champion", "fallback"})
        if extra:
            raise RegistryError(f"{at}.{extra[0]}: not a profile field")
        champion = _target(entry["champion"], f"{at}.champion", models)
        second = entry.get("fallback")
        if second is not None and not allowed:
            raise RegistryError(f"{at}.fallback: the route's fallback is {fallback!r}")
        targets[profile] = RouteTargets(
            champion, _target(second, f"{at}.fallback", models) if second is not None else None
        )
    return RouteSpec(name=name, risk=risk, fallback_allowed=allowed, profiles=targets)


def parse_registry(raw: str) -> ModelRegistry:
    try:
        data = json.loads(_strip_comments(raw))
    except json.JSONDecodeError as exc:
        raise RegistryError(f"not JSON with full-line comments: {exc}") from exc
    if not isinstance(data, dict):
        raise RegistryError("expected an object")
    version = _text(data, "config_version", "")
    profiles_data = _section(data, "profiles")
    default = _text(profiles_data, "default", "profiles.")
    names = tuple(sorted(k for k in profiles_data if k != "default"))
    if default not in names:
        raise RegistryError(f"profiles.default: {default!r} is not a profile")
    gateway = _section(data, "gateway")
    retries = int(_number(gateway, "retries", 0, 1, "gateway."))  # REQ-4.22-04: one at most
    breaker_data = _section(gateway, "breaker", "gateway.")
    breaker = BreakerRule(
        failures=int(_number(breaker_data, "failures", 1, 100, "gateway.breaker.")),
        open_s=_number(breaker_data, "open_s", 1, 3600, "gateway.breaker."),
    )
    models_data = _section(data, "models")
    models = {name: _model(name, value) for name, value in models_data.items()}
    routes_data = _section(data, "routes")
    if not routes_data:
        raise RegistryError("routes: expected at least one route")
    routes = {name: _route(name, value, names, models) for name, value in routes_data.items()}
    return ModelRegistry(
        version=version,
        default_profile=default,
        profile_names=names,
        retries=retries,
        breaker=breaker,
        models=models,
        routes=routes,
    )


def registry_path() -> Path:
    return Path(os.environ.get(ENV_PATH) or DEFAULT_PATH)


def load_registry(path: str | Path | None = None) -> ModelRegistry:
    target = Path(path) if path is not None else registry_path()
    try:
        raw = target.read_text(encoding="utf-8")
    except OSError as exc:
        raise RegistryError(f"cannot read the model registry at {target}: {exc}") from exc
    return parse_registry(raw)


@lru_cache(maxsize=1)
def default_registry() -> ModelRegistry:
    """The registry the gateway reads (cached per process)."""
    return load_registry()
