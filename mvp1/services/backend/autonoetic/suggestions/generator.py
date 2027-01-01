"""Suggestion generator v1 (C25; MVP3 M3-11; REQ-4.15-05, -10): what to offer for a need.

:func:`generate` is pure: from a need's **evidence package** and the typed templates in
``config/proactive/suggestions-v1.yaml`` it drafts 1 to 3 candidates. It reads only its
arguments, never a model or the database, so the same package always gives the same drafts
(the M3-20 harness runs it on gold packages).

* The evidence package (:class:`EvidencePackage`) holds **slots**: short texts each taken from
  one or more evidence items, with their IDs (``suggestions/package.py`` fills them from the
  user's records). A template's fields are its text with ``{slot}`` placeholders, so every
  natural-language field is filled only from the package and lists the evidence IDs of the
  slots it names (REQ-4.15-05).
* A template is used only when the package has every slot it ``requires``. A need type has 1 to
  3 templates; the ranker (``ranker.py``) scores and orders the drafts.
* **Insufficient evidence** (REQ-4.15-10): when the need is uncertain (REQ-4.15-03) or a slot a
  template states rests on uncertain, stale or superseded evidence, the package is not
  sufficient for that template and its question form is used. The delivery band is then capped
  at an in-app insight (``ranker.band``), never a notification.
* The action affordance is the template's: ``none``, ``open_brief``, ``accept_plan``,
  ``draft_calendar_event`` or ``draft_task``. The drafts open a draft only and write nothing to
  a provider (4.18 is MVP 4).
"""

import json
import os
import re
import string
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal
from uuid import UUID

from autonoetic_contracts.proactive import (
    MAX_CANDIDATES_PER_NEED,
    ActionAffordance,
    CandidateField,
    CandidateType,
    EvidencePackageStatus,
    NeedType,
    SubjectRef,
)

from autonoetic.paths import config_path
from autonoetic.runs.config import config_version

DEFAULT_PATH = config_path("proactive", "suggestions-v1.yaml")
ENV_PATH = "AUTONOETIC_SUGGESTION_TEMPLATES"
GeneratorVersion = Literal["v0", "v1"]  # AUTONOETIC_SUGGESTION_GENERATOR; v0: MVP 1's cards

SLOTS = frozenset(
    {"subject", "when", "until", "value", "values", "documents", "brief", "owner", "other"}
)
FIELD_NAMES = ("title", "body", "why_now")
COMPONENT_NAMES = (
    "evidence",
    "context",
    "relevance",
    "usefulness",
    "actionability",
    "urgency",
    "impact",
)
MAX_FIELD = {"title": 300, "body": 1000, "why_now": 300}


class GeneratorConfigError(ValueError):
    """The template configuration is missing a value or has one out of range."""


@dataclass(frozen=True)
class Template:
    """One typed template (P)."""

    need_type: NeedType
    candidate_type: CandidateType
    action: ActionAffordance
    requires: tuple[str, ...]
    fields: Mapping[str, str]
    question: Mapping[str, str]
    usefulness_fit: float
    actionability_fit: float
    ask: bool = False  # always phrased as a question (a check-in, a disagreement)
    order: int = 0  # its place among its need type's templates


@dataclass(frozen=True)
class TypeComponents:
    """Score inputs for a need type MVP 1's cards did not have."""

    relevance: float
    usefulness: float
    actionability: float
    impact: float
    urgency_horizon_h: float


@dataclass(frozen=True)
class GeneratorConfig:
    name: str
    version: str  # content-addressed: what each candidate records (QUAL-06)
    recorded_only: frozenset[NeedType]
    action_safety: Mapping[ActionAffordance, float]
    duplicate_same_state: float
    duplicate_same_topic: float
    duplicate_same_type_today: float
    components: Mapping[NeedType, TypeComponents]
    templates: Mapping[NeedType, tuple[Template, ...]]
    content: dict[str, Any] = field(repr=False)

    def for_type(self, need_type: str) -> tuple[Template, ...]:
        try:
            kind = NeedType(need_type)
        except ValueError:
            return ()
        if kind in self.recorded_only:
            return ()
        return self.templates.get(kind, ())


# --- the evidence package --------------------------------------------------------------------


@dataclass(frozen=True)
class Slot:
    """A short text the package states, and the evidence it is taken from."""

    text: str
    evidence_ids: tuple[UUID, ...]
    uncertain: bool = False  # it rests on uncertain, stale or superseded evidence


@dataclass(frozen=True)
class EvidencePackage:
    """What a candidate may state about one need, and nothing else."""

    need_type: str
    slots: Mapping[str, Slot]
    need_uncertain: bool = False  # the need is uncertain (REQ-4.15-03): ask, never tell
    target: SubjectRef | None = None  # what an action opens or drafts
    package_id: UUID | None = None

    def has(self, names: Sequence[str]) -> bool:
        return all(
            n in self.slots and self.slots[n].text and self.slots[n].evidence_ids for n in names
        )

    def status_for(self, template: Template) -> EvidencePackageStatus:
        if not self.has(template.requires):
            return EvidencePackageStatus.INSUFFICIENT
        if self.need_uncertain or any(self.slots[n].uncertain for n in template.requires):
            return EvidencePackageStatus.INSUFFICIENT
        return EvidencePackageStatus.SUFFICIENT

    def evidence_ids(self) -> list[UUID]:
        return list(dict.fromkeys(e for s in self.slots.values() for e in s.evidence_ids))


@dataclass(frozen=True)
class Draft:
    """A template filled from the package: the candidate before it is scored."""

    template: Template
    fields: tuple[CandidateField, ...]
    package_status: EvidencePackageStatus
    as_question: bool

    @property
    def candidate_type(self) -> CandidateType:
        return self.template.candidate_type

    @property
    def action(self) -> ActionAffordance:
        return self.template.action

    def text(self, name: str) -> str:
        return next((f.text for f in self.fields if f.name == name), "")

    def evidence_of(self, name: str) -> list[UUID]:
        return next((list(f.evidence_ids) for f in self.fields if f.name == name), [])


def placeholders(text: str) -> list[str]:
    return [name for _, name, _, _ in string.Formatter().parse(text) if name is not None]


def _fill(text: str, package: EvidencePackage, limit: int) -> tuple[str, list[UUID]]:
    names = placeholders(text)
    filled = text.format(**{n: package.slots[n].text for n in names})
    evidence = list(dict.fromkeys(e for n in names for e in package.slots[n].evidence_ids))
    if len(filled) > limit:
        filled = filled[: limit - 1].rstrip() + "…"
    return filled, evidence


def draft(template: Template, package: EvidencePackage) -> Draft | None:
    """The template filled from the package, or None when the package lacks a slot it needs."""
    if not package.has(template.requires):
        return None
    status = package.status_for(template)
    ask = template.ask or status is not EvidencePackageStatus.SUFFICIENT
    texts = template.question if ask else template.fields
    fields = []
    for name in FIELD_NAMES:
        value, evidence = _fill(texts[name], package, MAX_FIELD[name])
        fields.append(CandidateField(name=name, text=value, evidence_ids=evidence))
    return Draft(template, tuple(fields), status, ask)


def generate(package: EvidencePackage, config: "GeneratorConfig | None" = None) -> list[Draft]:
    """1 to 3 drafts for the need, in its templates' order; none for a recorded-only type or
    a package no template can be filled from."""
    cfg = config or default_config()
    out = []
    for template in cfg.for_type(package.need_type):
        found = draft(template, package)
        if found is not None:
            out.append(found)
    return out[:MAX_CANDIDATES_PER_NEED]


# --- configuration ---------------------------------------------------------------------------


def _number(data: dict[str, Any], key: str, low: float, high: float, where: str = "") -> float:
    value = data.get(key)
    if not isinstance(value, int | float) or isinstance(value, bool):
        raise GeneratorConfigError(f"{where}{key}: expected a number")
    if not low <= value <= high:
        raise GeneratorConfigError(f"{where}{key}: {value} is outside [{low}, {high}]")
    return float(value)


def _texts(data: Any, requires: tuple[str, ...], where: str) -> dict[str, str]:
    if not isinstance(data, dict) or set(data) != set(FIELD_NAMES):
        raise GeneratorConfigError(f"{where}: expected exactly {list(FIELD_NAMES)}")
    for name, text in data.items():
        if not isinstance(text, str) or not text.strip():
            raise GeneratorConfigError(f"{where}.{name}: expected text")
        used = placeholders(text)
        if not used:
            raise GeneratorConfigError(f"{where}.{name}: names no slot, so it cites nothing")
        unknown = set(used) - set(requires)
        if unknown:
            raise GeneratorConfigError(f"{where}.{name}: {sorted(unknown)} are not required")
    return dict(data)


def _template(need_type: NeedType, order: int, data: Any) -> Template:
    where = f"templates.{need_type.value}[{order}]"
    if not isinstance(data, dict):
        raise GeneratorConfigError(f"{where}: expected an object")
    try:
        kind = CandidateType(str(data.get("type")))
        action = ActionAffordance(str(data.get("action")))
    except ValueError as error:
        raise GeneratorConfigError(f"{where}: {error}") from error
    requires = data.get("requires")
    if not isinstance(requires, list) or not requires or not set(requires) <= SLOTS:
        raise GeneratorConfigError(f"{where}.requires: expected slots from {sorted(SLOTS)}")
    fit = data.get("fit")
    if not isinstance(fit, dict):
        raise GeneratorConfigError(f"{where}.fit: expected an object")
    req = tuple(requires)
    return Template(
        need_type=need_type,
        candidate_type=kind,
        action=action,
        requires=req,
        fields=_texts(data.get("fields"), req, f"{where}.fields"),
        question=_texts(data.get("question"), req, f"{where}.question"),
        usefulness_fit=_number(fit, "usefulness", 0, 1, f"{where}.fit."),
        actionability_fit=_number(fit, "actionability", 0, 1, f"{where}.fit."),
        ask=bool(data.get("ask", False)),
        order=order,
    )


def _components(need_type: NeedType, data: Any) -> TypeComponents:
    where = f"components.{need_type.value}."
    if not isinstance(data, dict):
        raise GeneratorConfigError(f"{where}: expected an object")
    return TypeComponents(
        relevance=_number(data, "relevance", 0, 1, where),
        usefulness=_number(data, "usefulness", 0, 1, where),
        actionability=_number(data, "actionability", 0, 1, where),
        impact=_number(data, "impact", 0, 1, where),
        urgency_horizon_h=_number(data, "urgency_horizon_h", 1, 24 * 90, where),
    )


def parse_config(raw: str) -> GeneratorConfig:
    body = "\n".join(line for line in raw.splitlines() if not line.lstrip().startswith("#"))
    try:
        data = json.loads(body)
    except json.JSONDecodeError as error:
        raise GeneratorConfigError(f"not JSON-compatible YAML: {error}") from error
    if not isinstance(data, dict):
        raise GeneratorConfigError("expected an object")
    name = data.get("config_version")
    if not isinstance(name, str) or not re.fullmatch(r"[a-z0-9-]{1,48}", name):
        raise GeneratorConfigError("config_version: expected a short name")
    try:
        recorded = frozenset(NeedType(t) for t in data.get("recorded_only", []))
    except ValueError as error:
        raise GeneratorConfigError(f"recorded_only: {error}") from error
    safety = data.get("action_safety")
    if not isinstance(safety, dict) or set(safety) != {a.value for a in ActionAffordance}:
        raise GeneratorConfigError("action_safety: expected one value per affordance")
    duplicate = data.get("duplicate_risk")
    if not isinstance(duplicate, dict):
        raise GeneratorConfigError("duplicate_risk: expected an object")
    templates_in = data.get("templates")
    if not isinstance(templates_in, dict):
        raise GeneratorConfigError("templates: expected an object")
    templates: dict[NeedType, tuple[Template, ...]] = {}
    for key, items in templates_in.items():
        try:
            need_type = NeedType(key)
        except ValueError as error:
            raise GeneratorConfigError(f"templates: {error}") from error
        if not isinstance(items, list) or not 1 <= len(items) <= MAX_CANDIDATES_PER_NEED:
            raise GeneratorConfigError(f"templates.{key}: expected 1 to 3 templates")
        found = tuple(_template(need_type, i, t) for i, t in enumerate(items))
        if len({t.candidate_type for t in found}) != len(found):
            raise GeneratorConfigError(f"templates.{key}: a candidate type appears twice")
        templates[need_type] = found
    missing = {t for t in NeedType if t not in recorded and t not in templates}
    if missing:
        raise GeneratorConfigError(f"templates: no template for {sorted(t.value for t in missing)}")
    components_in = data.get("components")
    if not isinstance(components_in, dict):
        raise GeneratorConfigError("components: expected an object")
    components = {}
    for key, value in components_in.items():
        try:
            need_type = NeedType(key)
        except ValueError as error:
            raise GeneratorConfigError(f"components: {error}") from error
        components[need_type] = _components(need_type, value)
    missing = {t for t in templates if t not in components}
    if missing:
        raise GeneratorConfigError(f"components: no values for {sorted(t.value for t in missing)}")
    version, content = config_version("suggestion-generator", data)
    return GeneratorConfig(
        name=name,
        version=version,
        recorded_only=recorded,
        action_safety={
            ActionAffordance(k): _number(safety, k, 0, 1, "action_safety.") for k in safety
        },
        duplicate_same_state=_number(duplicate, "same_state", 0, 1, "duplicate_risk."),
        duplicate_same_topic=_number(duplicate, "same_topic", 0, 1, "duplicate_risk."),
        duplicate_same_type_today=_number(duplicate, "same_type_today", 0, 1, "duplicate_risk."),
        components=components,
        templates=templates,
        content=content,
    )


def load_config(path: str | Path | None = None) -> GeneratorConfig:
    target = Path(path or os.environ.get(ENV_PATH) or DEFAULT_PATH)
    return parse_config(target.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def default_config() -> GeneratorConfig:
    """The configuration the generator reads (cached per process)."""
    return load_config()
