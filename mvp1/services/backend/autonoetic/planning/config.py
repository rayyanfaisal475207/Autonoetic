"""The planning engine's configuration (``config/planning/planning-v1.yaml``).

The path can be overridden with ``AUTONOETIC_PLANNING_CONFIG``. The file is YAML in its
JSON-compatible flow style, like the timing and need configurations: comment lines are dropped
and the rest is parsed as JSON, so no YAML library is needed at runtime.
"""

import json
import os
from dataclasses import dataclass, field
from datetime import timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any

from autonoetic.paths import config_path
from autonoetic.runs.config import config_version

DEFAULT_PATH = config_path("planning", "planning-v1.yaml")
ENV_PATH = "AUTONOETIC_PLANNING_CONFIG"

STRATEGIES = ("preferred_first", "earliest", "spread")
"""Every strategy the scheduler knows, in the order that breaks ties between equal plans."""

REASON_CODES = (
    "EARLIEST_DEADLINE",
    "FREE_TIME",
    "DEADLINE_RISK",
    "PREFERRED_WINDOW",
    "STATED_WORK_TIME",
    "EFFORT_CALIBRATED",
    "AFTER_DEPENDENCY",
)
FACTORS = ("preferred_share", "deadline_margin", "spread")


class PlanningConfigError(ValueError):
    """The configuration is missing a value or has one out of range."""


@dataclass(frozen=True)
class PlanningConfig:
    name: str  # the file's config_version, for people
    version: str  # content-addressed: what each plan records (QUAL-06)
    min_session: timedelta
    max_session: timedelta
    max_per_goal_per_day: int
    buffer: timedelta
    slot: timedelta
    max_lookahead: timedelta
    calibration_parameter: str
    ratio_min: float
    ratio_max: float
    deadline_risk_slack_ratio: float
    strategies: tuple[str, ...]
    summaries: dict[str, str]
    weights: dict[str, float]
    margin_cap: timedelta
    reasons: dict[str, str]
    content: dict[str, Any] = field(repr=False)

    @property
    def slot_minutes(self) -> int:
        return int(self.slot.total_seconds() // 60)


def _section(data: dict[str, Any], key: str, where: str = "") -> dict[str, Any]:
    value = data.get(key)
    if not isinstance(value, dict):
        raise PlanningConfigError(f"{where}{key}: expected an object")
    return value


def _number(data: dict[str, Any], key: str, low: float, high: float, where: str = "") -> float:
    value = data.get(key)
    if not isinstance(value, int | float) or isinstance(value, bool):
        raise PlanningConfigError(f"{where}{key}: expected a number")
    if not low <= value <= high:
        raise PlanningConfigError(f"{where}{key}: {value} is outside [{low}, {high}]")
    return float(value)


def _text(data: dict[str, Any], key: str, where: str) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value.strip() or len(value) > 300:
        raise PlanningConfigError(f"{where}{key}: expected a short text")
    return value


def parse_config(raw: str) -> PlanningConfig:
    """Drop full-line comments, read the rest as JSON and check every value."""
    body = "\n".join(line for line in raw.splitlines() if not line.lstrip().startswith("#"))
    data = json.loads(body)
    name = data.get("config_version")
    if not isinstance(name, str) or not name:
        raise PlanningConfigError("config_version: expected a short string")
    sessions = _section(data, "sessions")
    effort, risk = _section(data, "effort"), _section(data, "risk")
    strategies, scoring = _section(data, "strategies"), _section(data, "scoring")
    weights, reasons = _section(scoring, "weights", "scoring."), _section(data, "reasons")

    low = _number(sessions, "min_minutes", 15, 240, "sessions.")
    high = _number(sessions, "max_minutes", 15, 480, "sessions.")
    slot = _number(sessions, "slot_minutes", 1, 60, "sessions.")
    if low > high:
        raise PlanningConfigError("sessions: min_minutes cannot be above max_minutes")
    if low % slot or high % slot:
        raise PlanningConfigError("sessions: the session limits are multiples of slot_minutes")
    ratio_min = _number(effort, "ratio_min", 0.1, 1.0, "effort.")
    ratio_max = _number(effort, "ratio_max", 1.0, 10.0, "effort.")
    parameter = effort.get("parameter")
    if not isinstance(parameter, str) or not parameter:
        raise PlanningConfigError("effort.parameter: expected a parameter name")
    unknown = sorted(set(strategies) - set(STRATEGIES))
    if unknown or not strategies:
        raise PlanningConfigError(f"strategies: expected some of {list(STRATEGIES)}")
    if set(weights) != set(FACTORS):
        raise PlanningConfigError(f"scoring.weights: expected exactly {list(FACTORS)}")
    if set(reasons) != set(REASON_CODES):
        raise PlanningConfigError(f"reasons: expected exactly {list(REASON_CODES)}")
    version, content = config_version("planning", data)
    return PlanningConfig(
        name=name,
        version=version,
        min_session=timedelta(minutes=low),
        max_session=timedelta(minutes=high),
        max_per_goal_per_day=int(_number(sessions, "max_per_goal_per_day", 1, 10, "sessions.")),
        buffer=timedelta(minutes=_number(sessions, "buffer_minutes", 15, 120, "sessions.")),
        slot=timedelta(minutes=slot),
        max_lookahead=timedelta(days=_number(_section(data, "lookahead"), "max_days", 1, 366)),
        calibration_parameter=parameter,
        ratio_min=ratio_min,
        ratio_max=ratio_max,
        deadline_risk_slack_ratio=_number(risk, "deadline_risk_slack_ratio", 0, 10, "risk."),
        strategies=tuple(s for s in STRATEGIES if s in strategies),
        summaries={
            s: _text(_section(strategies, s, "strategies."), "summary", f"strategies.{s}.")
            for s in STRATEGIES
            if s in strategies
        },
        weights={f: _number(weights, f, 0, 1, "scoring.weights.") for f in FACTORS},
        margin_cap=timedelta(days=_number(scoring, "margin_cap_days", 1, 90, "scoring.")),
        reasons={code: _text(reasons, code, "reasons.") for code in REASON_CODES},
        content=content,
    )


def load_config(path: str | Path | None = None) -> PlanningConfig:
    target = Path(path or os.environ.get(ENV_PATH) or DEFAULT_PATH)
    return parse_config(target.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def default_config() -> PlanningConfig:
    """The configuration the engine reads (cached per process)."""
    return load_config()
