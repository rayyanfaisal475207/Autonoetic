"""The Need Detector's configuration (``config/proactive/needs-v1.yaml``).

The path can be overridden with ``AUTONOETIC_NEEDS_CONFIG``. The file is YAML in its
JSON-compatible flow style, like the scheduling configuration: comment lines are dropped and
the rest is parsed as JSON, so no YAML library is needed at runtime.
"""

import json
import os
from dataclasses import dataclass, field
from datetime import timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any

from autonoetic_contracts.proactive import NeedType

from autonoetic.paths import config_path
from autonoetic.runs.config import config_version

DEFAULT_PATH = config_path("proactive", "needs-v1.yaml")
ENV_PATH = "AUTONOETIC_NEEDS_CONFIG"


class NeedsConfigError(ValueError):
    """The configuration is missing a value or has one out of range."""


@dataclass(frozen=True)
class NeedSpec:
    """One need type's documented rule values (P)."""

    base: float
    threshold: float | None
    margin_ref: float | None
    lead: timedelta | None
    horizon: timedelta | None
    valid: timedelta | None


@dataclass(frozen=True)
class NeedsConfig:
    name: str  # the file's config_version, for people
    version: str  # content-addressed: what each prediction records (QUAL-06)
    detected: float
    uncertain: float
    authorities: frozenset[str]
    min_independent: int
    stale_freshness: float
    fact_subject: float
    under_review: float
    needs: dict[NeedType, NeedSpec]
    content: dict[str, Any] = field(repr=False)

    def spec(self, need_type: NeedType) -> NeedSpec:
        return self.needs[need_type]


def _number(data: dict[str, Any], key: str, low: float, high: float, where: str = "") -> float:
    value = data.get(key)
    if not isinstance(value, int | float) or isinstance(value, bool):
        raise NeedsConfigError(f"{where}{key}: expected a number")
    if not low <= value <= high:
        raise NeedsConfigError(f"{where}{key}: {value} is outside [{low}, {high}]")
    return float(value)


def _optional(data: dict[str, Any], key: str, high: float, where: str) -> float | None:
    if key not in data:
        raise NeedsConfigError(f"{where}{key}: missing (null when it does not apply)")
    if data[key] is None:
        return None
    value = _number(data, key, 0, high, where)
    if value == 0:
        raise NeedsConfigError(f"{where}{key}: must be above 0")
    return value


def _hours(value: float | None) -> timedelta | None:
    return None if value is None else timedelta(hours=value)


def _spec(need_type: NeedType, data: Any) -> NeedSpec:
    where = f"needs.{need_type.value}."
    if not isinstance(data, dict):
        raise NeedsConfigError(f"{where}: expected an object")
    lead = _hours(_optional(data, "lead_h", 24 * 90, where))
    horizon = _hours(_optional(data, "horizon_h", 24 * 90, where))
    if (lead is None) != (horizon is None) or (lead and horizon and horizon < lead):
        raise NeedsConfigError(f"{where}horizon_h: needs a lead_h no longer than it")
    return NeedSpec(
        base=_number(data, "base", 0.6, 0.9, where),
        threshold=_optional(data, "threshold", 1000, where),
        margin_ref=_optional(data, "margin_ref", 1000, where),
        lead=lead,
        horizon=horizon,
        valid=_hours(_optional(data, "valid_h", 24 * 90, where)),
    )


def _section(data: dict[str, Any], key: str) -> dict[str, Any]:
    value = data.get(key)
    if not isinstance(value, dict):
        raise NeedsConfigError(f"{key}: expected an object")
    return value


def parse_config(raw: str) -> NeedsConfig:
    """Drop full-line comments, read the rest as JSON and check every value."""
    body = "\n".join(line for line in raw.splitlines() if not line.lstrip().startswith("#"))
    data = json.loads(body)
    name = data.get("config_version")
    if not isinstance(name, str) or not name:
        raise NeedsConfigError("config_version: expected a short string")
    thresholds, evidence = _section(data, "thresholds"), _section(data, "evidence")
    entity, needs = _section(data, "entity"), _section(data, "needs")
    detected = _number(thresholds, "detected", 0, 1, "thresholds.")
    uncertain = _number(thresholds, "uncertain", 0, 1, "thresholds.")
    if uncertain > detected:
        raise NeedsConfigError("thresholds.uncertain: cannot be above detected")
    types = {t.value for t in NeedType}
    if set(needs) != types:
        raise NeedsConfigError(f"needs: expected exactly {sorted(types)}")
    authorities = evidence.get("authorities")
    if not isinstance(authorities, list) or not all(isinstance(a, str) for a in authorities):
        raise NeedsConfigError("evidence.authorities: expected a list of names")
    version, content = config_version("needs", data)
    return NeedsConfig(
        name=name,
        version=version,
        detected=detected,
        uncertain=uncertain,
        authorities=frozenset(authorities),
        min_independent=int(_number(evidence, "min_independent", 2, 10, "evidence.")),
        stale_freshness=_number(evidence, "stale_freshness", 0, 1, "evidence."),
        fact_subject=_number(entity, "fact_subject", 0, 1, "entity."),
        under_review=_number(entity, "under_review", 0, 1, "entity."),
        needs={t: _spec(t, needs[t.value]) for t in NeedType},
        content=content,
    )


def load_config(path: str | Path | None = None) -> NeedsConfig:
    target = Path(path or os.environ.get(ENV_PATH) or DEFAULT_PATH)
    return parse_config(target.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def default_config() -> NeedsConfig:
    """The configuration the detector reads (cached per process)."""
    return load_config()
