"""The Planning Agent's configuration (``config/planning/agent-v1.yaml``).

The path can be overridden with ``AUTONOETIC_PLANNING_AGENT_CONFIG``. Like the engine's file, it
is YAML in its JSON-compatible flow style: comment lines are dropped and the rest is JSON.
"""

import json
import os
from dataclasses import dataclass, field
from datetime import timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any

from autonoetic.agents.limits import RunMode
from autonoetic.paths import config_path

DEFAULT_PATH = config_path("planning", "agent-v1.yaml")
ENV_PATH = "AUTONOETIC_PLANNING_AGENT_CONFIG"


class PlanAgentConfigError(ValueError):
    """The configuration file is missing a value or has one out of range."""


@dataclass(frozen=True)
class PlanAgentConfig:
    name: str
    horizon: timedelta
    lifetime: dict[RunMode, timedelta]
    free_min_hours: float
    free_within: timedelta
    event_debounce: timedelta
    min_replan_interval: timedelta
    max_goals_per_run: int
    max_milestones: int
    prompt_id: str
    prompt_version: str
    route: str
    content: dict[str, Any] = field(repr=False)


def _number(data: dict[str, Any], key: str, low: float, high: float) -> float:
    value = data.get(key)
    if isinstance(value, bool) or not isinstance(value, int | float) or not low <= value <= high:
        raise PlanAgentConfigError(f"{key} must be a number from {low} to {high}")
    return float(value)


def _section(data: dict[str, Any], key: str) -> dict[str, Any]:
    value = data.get(key)
    if not isinstance(value, dict):
        raise PlanAgentConfigError(f"{key} must be an object")
    return value


def parse_config(raw: str) -> PlanAgentConfig:
    body = "\n".join(line for line in raw.splitlines() if not line.lstrip().startswith("#"))
    content = json.loads(body)
    if not isinstance(content, dict):
        raise PlanAgentConfigError("the configuration is an object")
    lifetime = _section(content, "confirmation_lifetime_s")
    free = _section(content, "free_time")
    decomposition = _section(content, "decomposition")
    prompt = _section(content, "prompt")
    texts = [prompt.get(k) for k in ("id", "version", "route")]
    if not all(isinstance(t, str) and t for t in texts):
        raise PlanAgentConfigError("prompt needs an id, a version and a route")
    return PlanAgentConfig(
        name=str(content.get("config_version", "planning-agent")),
        horizon=timedelta(days=_number(content, "horizon_days", 1, 31)),
        lifetime={
            RunMode.INTERACTIVE: timedelta(seconds=_number(lifetime, "interactive", 60, 604800)),
            RunMode.BACKGROUND: timedelta(seconds=_number(lifetime, "background", 60, 604800)),
        },
        free_min_hours=_number(free, "min_hours", 0.25, 24),
        free_within=timedelta(hours=_number(free, "within_hours", 1, 336)),
        event_debounce=timedelta(seconds=_number(content, "event_debounce_s", 0, 3600)),
        min_replan_interval=timedelta(seconds=_number(content, "min_replan_interval_s", 0, 86400)),
        max_goals_per_run=int(_number(decomposition, "max_goals_per_run", 0, 20)),
        max_milestones=int(_number(decomposition, "max_milestones", 1, 20)),
        prompt_id=str(texts[0]),
        prompt_version=str(texts[1]),
        route=str(texts[2]),
        content=content,
    )


def load_config(path: str | Path | None = None) -> PlanAgentConfig:
    target = Path(path or os.environ.get(ENV_PATH) or DEFAULT_PATH)
    return parse_config(target.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def default_config() -> PlanAgentConfig:
    return load_config()
