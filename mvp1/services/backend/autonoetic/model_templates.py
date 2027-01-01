"""The template step of the fallback chain (REQ-4.22-06): fixed replies that state no fact.

``config/models/template-replies-v1.json`` (``AUTONOETIC_MODEL_TEMPLATES`` for another file)
names, for each template, the route that may use it, its text and the disclosure the product
shows with it, and lists under ``never`` the routes that state facts. Those abstain when their
models fail: a caller that offers one of them a template is refused (``TemplateRefusedError``
in ``llm_gateway/errors.py``), so a fixed reply can never stand in for an answer, an extracted
fact, a verdict or a proposal. A route named nowhere is treated as ``never``.

The file is checked against the model registry when the gateway starts: a route in both lists,
a template on a route the registry does not have, or on an R2+ route, stops it
(``TemplateConfigError``). It lives outside ``llm_gateway`` so that code which only names a
template (the catch-up need) never imports the gateway or its adapters.
"""

import json
import os
from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from autonoetic.paths import config_path

ENV_PATH = "AUTONOETIC_MODEL_TEMPLATES"
TEMPLATE_RISKS = frozenset({"R0", "R1"})  # REQ-4.22-06, as for the fallback
DEFAULT_PATH = config_path("models", "template-replies-v1.json")


class TemplateConfigError(ValueError):
    """The template file is not valid; the gateway does not start from it."""


@dataclass(frozen=True, slots=True)
class Template:
    template_id: str
    route: str | None
    text: str
    disclosure: str


@dataclass(frozen=True, slots=True)
class TemplateSet:
    version: str
    templates: Mapping[str, Template]
    never: Mapping[str, str]  # route -> why it abstains

    def for_route(self, route: str) -> Template | None:
        """The template a route may use, or None: the route abstains."""
        if route in self.never:
            return None
        return next((t for t in self.templates.values() if t.route == route), None)

    def get(self, template_id: str) -> Template:
        return self.templates[template_id]

    def check(self, risks: Mapping[str, str]) -> None:
        """``risks``: the registry's routes and their risk classes."""
        for t in self.templates.values():
            if t.route is None:
                continue
            risk = risks.get(t.route)
            if risk is None:
                raise TemplateConfigError(f"{t.template_id}: no route {t.route!r} in the registry")
            if risk not in TEMPLATE_RISKS:
                raise TemplateConfigError(
                    f"{t.template_id}: route {t.route!r} is {risk}; templates are R0/R1 only"
                )


def _text(data: Mapping[str, Any], key: str, where: str) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value.strip():
        raise TemplateConfigError(f"{where}{key}: a non-empty string is required")
    return value


def parse_templates(raw: str) -> TemplateSet:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise TemplateConfigError(f"the template file is not JSON: {exc}") from exc
    version = _text(data, "config_version", "")
    never = data.get("never")
    if not isinstance(never, dict) or not all(isinstance(v, str) for v in never.values()):
        raise TemplateConfigError("never: a map of route to reason is required")
    templates: dict[str, Template] = {}
    routes: set[str] = set()
    for template_id, body in (data.get("templates") or {}).items():
        where = f"templates.{template_id}."
        if not isinstance(body, dict):
            raise TemplateConfigError(f"{where[:-1]}: an object is required")
        route = body.get("route")
        if route is not None and not isinstance(route, str):
            raise TemplateConfigError(f"{where}route: a route name or null")
        if route is not None and route in never:
            raise TemplateConfigError(f"{where}route: {route!r} is listed under never")
        if route is not None and route in routes:
            raise TemplateConfigError(f"{where}route: {route!r} already has a template")
        if route is not None:
            routes.add(route)
        templates[template_id] = Template(
            template_id, route, _text(body, "text", where), _text(body, "disclosure", where)
        )
    if not templates:
        raise TemplateConfigError("templates: at least one is required")
    return TemplateSet(version, templates, dict(never))


def templates_path() -> Path:
    return Path(os.environ.get(ENV_PATH) or DEFAULT_PATH)


def load_templates(path: str | Path | None = None) -> TemplateSet:
    target = Path(path) if path is not None else templates_path()
    try:
        raw = target.read_text(encoding="utf-8")
    except OSError as exc:
        raise TemplateConfigError(f"cannot read the template file at {target}: {exc}") from exc
    return parse_templates(raw)


@lru_cache(maxsize=1)
def default_templates() -> TemplateSet:
    """The template file the gateway reads (cached per process)."""
    return load_templates()
