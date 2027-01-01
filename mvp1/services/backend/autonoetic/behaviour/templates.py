"""Observation wording: neutral, time-bounded templates, and nothing else (REQ-4.14-06).

Templates live in ``config/behaviour/observation-templates-v1.yaml`` (override with
``AUTONOETIC_OBSERVATION_TEMPLATES``). :func:`render` is the only way observation text is made:
it fills a template's declared placeholders with whole numbers or with the words the template
lists for an allowed value, so no free text (a title, a name, model output) can reach it. The
CI lint (:mod:`autonoetic.behaviour.template_lint`) checks every template's words.
"""

import json
import os
import re
import string
from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from autonoetic_contracts.behaviour import ObservationType

from autonoetic.behaviour.config import strip_comments
from autonoetic.paths import config_path

DEFAULT_PATH = config_path("behaviour", "observation-templates-v1.yaml")
ENV_PATH = "AUTONOETIC_OBSERVATION_TEMPLATES"
TEMPLATE_ID = re.compile(r"^[a-z][a-z0-9_]{0,63}/v[0-9]{1,3}$")  # the contract's TemplateId
WINDOW_PLACEHOLDERS = frozenset({"weeks", "days"})
MAX_COUNT = 999

ParameterSpec = str | dict[str, str]  # "count", or allowed value -> the words shown


class TemplateError(ValueError):
    """A template file or a rendering request is not valid."""


@dataclass(frozen=True)
class Template:
    template_id: str
    observation_type: str  # checked against the allow-list by the lint
    text: str
    parameters: dict[str, ParameterSpec]
    scope: str = "observation"  # observation | repository (REQ-4.6-06)

    def placeholders(self) -> set[str]:
        names = {name for _, name, _, _ in string.Formatter().parse(self.text) if name}
        return names


@dataclass(frozen=True)
class TemplateSet:
    name: str
    templates: dict[str, Template]

    def get(self, template_id: str) -> Template:
        try:
            return self.templates[template_id]
        except KeyError:
            raise TemplateError(f"no template {template_id!r}") from None

    def for_type(self, kind: ObservationType) -> list[Template]:
        return [t for t in self.templates.values() if t.observation_type == kind.value]


def parse_templates(raw: str) -> TemplateSet:
    """Parse a template file. Only its shape is checked here; its words are the lint's."""
    try:
        data = json.loads(strip_comments(raw))
    except json.JSONDecodeError as exc:
        raise TemplateError(f"not valid JSON-style YAML: {exc}") from None
    if not isinstance(data, dict) or not isinstance(data.get("templates"), dict):
        raise TemplateError("expected an object with `templates`")
    name = data.get("config_version")
    if not isinstance(name, str) or not name:
        raise TemplateError("config_version: expected a name")
    templates: dict[str, Template] = {}
    for template_id, body in data["templates"].items():
        if not TEMPLATE_ID.match(template_id):
            raise TemplateError(f"{template_id}: expected an ID like `name/v1`")
        if not isinstance(body, dict):
            raise TemplateError(f"{template_id}: expected an object")
        text, kind, params = body.get("text"), body.get("observation_type"), body.get("parameters")
        if not isinstance(text, str) or not text.strip() or len(text) > 500:
            raise TemplateError(f"{template_id}.text: expected up to 500 characters")
        if not isinstance(kind, str):
            raise TemplateError(f"{template_id}.observation_type: expected a type")
        if not isinstance(params, dict):
            raise TemplateError(f"{template_id}.parameters: expected an object")
        clean: dict[str, ParameterSpec] = {}
        for param, spec in params.items():
            if spec == "count":
                clean[param] = "count"
            elif (
                isinstance(spec, dict)
                and spec
                and all(isinstance(k, str) and isinstance(v, str) for k, v in spec.items())
            ):
                clean[param] = dict(spec)
            else:
                raise TemplateError(f"{template_id}.parameters.{param}: expected count or words")
        scope = body.get("scope", "observation")
        if scope not in ("observation", "repository"):
            raise TemplateError(f"{template_id}.scope: expected observation or repository")
        templates[template_id] = Template(template_id, kind, text, clean, scope)
    return TemplateSet(name, templates)


def load_templates(path: str | Path | None = None) -> TemplateSet:
    target = Path(path or os.environ.get(ENV_PATH) or DEFAULT_PATH)
    return parse_templates(target.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def default_templates() -> TemplateSet:
    return load_templates()


def render(template: Template, parameters: Mapping[str, Any]) -> str:
    """The observation's text. Every placeholder needs a value of the declared kind; nothing
    else is accepted, so the text holds only the template's own words and small numbers."""
    names = template.placeholders()
    if set(parameters) - set(template.parameters):
        raise TemplateError(f"{template.template_id}: unknown parameters")
    values: dict[str, str] = {}
    for name in names:
        spec = template.parameters.get(name)
        value = parameters.get(name)
        if spec is None:
            raise TemplateError(f"{template.template_id}: {{{name}}} is not declared")
        if isinstance(spec, str):  # "count"
            if not isinstance(value, int) or isinstance(value, bool) or not 0 <= value <= MAX_COUNT:
                raise TemplateError(f"{template.template_id}: {name} must be 0 to {MAX_COUNT}")
            values[name] = str(value)
        else:
            if not isinstance(value, str) or value not in spec:
                raise TemplateError(f"{template.template_id}: {name} must be one of {list(spec)}")
            values[name] = spec[value]
    return template.text.format_map(values)
