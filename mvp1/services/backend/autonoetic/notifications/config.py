"""The notification service's configuration (``config/notifications/notifications-v1.yaml``).

The path can be overridden with ``AUTONOETIC_NOTIFICATIONS_CONFIG``. Like the timing and
scheduling files it is YAML in its JSON-compatible flow style: comment lines are dropped and
the rest is parsed as JSON, so no YAML library is needed at runtime.
"""

import json
import os
from dataclasses import dataclass, field
from datetime import timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any

from autonoetic_contracts.notifications import NotificationMode

from autonoetic.runs.config import config_version

DEFAULT_PATH = (
    Path(__file__).resolve().parents[4] / "config" / "notifications" / "notifications-v1.yaml"
)
ENV_PATH = "AUTONOETIC_NOTIFICATIONS_CONFIG"


class NotificationConfigError(ValueError):
    """The configuration is missing a value or has one out of range."""


@dataclass(frozen=True)
class ModeBudget:
    """One notification mode's budgets (REQ-4.16-02, P)."""

    interruptions_per_day: int
    insights_per_day: int
    min_score: float  # the intervention score a candidate needs in this mode (Minimal: 0.65)


@dataclass(frozen=True)
class NotificationConfig:
    name: str
    version: str  # content-addressed (QUAL-06)
    modes: dict[NotificationMode, ModeBudget]
    same_topic: timedelta
    claim_interval: timedelta
    fallback_sweep: timedelta
    overdue_after: timedelta
    max_attempts: int
    unknown_after: timedelta
    archive_after: timedelta
    latency_normal: timedelta
    latency_critical: timedelta
    content: dict[str, Any] = field(repr=False)

    def budget(self, mode: str | NotificationMode) -> ModeBudget:
        """The mode's budgets; an unknown mode is read as Balanced, the default."""
        try:
            return self.modes[NotificationMode(mode)]
        except ValueError:
            return self.modes[NotificationMode.BALANCED]


def _section(data: dict[str, Any], key: str, where: str = "") -> dict[str, Any]:
    value = data.get(key)
    if not isinstance(value, dict):
        raise NotificationConfigError(f"{where}{key}: expected an object")
    return value


def _number(data: dict[str, Any], key: str, low: float, high: float, where: str = "") -> float:
    value = data.get(key)
    if not isinstance(value, int | float) or isinstance(value, bool):
        raise NotificationConfigError(f"{where}{key}: expected a number")
    if not low <= value <= high:
        raise NotificationConfigError(f"{where}{key}: {value} is outside [{low}, {high}]")
    return float(value)


def parse_config(raw: str) -> NotificationConfig:
    """Drop full-line comments, read the rest as JSON and check every value."""
    body = "\n".join(line for line in raw.splitlines() if not line.lstrip().startswith("#"))
    data = json.loads(body)
    name = data.get("config_version")
    if not isinstance(name, str) or not name:
        raise NotificationConfigError("config_version: expected a short string")
    modes_raw = _section(data, "modes")
    wanted = {m.value for m in NotificationMode}
    if set(modes_raw) != wanted:
        raise NotificationConfigError(f"modes: expected exactly {sorted(wanted)}")
    modes: dict[NotificationMode, ModeBudget] = {}
    for mode in sorted(wanted):
        where = f"modes.{mode}."
        entry = _section(modes_raw, mode, "modes.")
        modes[NotificationMode(mode)] = ModeBudget(
            interruptions_per_day=int(_number(entry, "interruptions_per_day", 0, 50, where)),
            insights_per_day=int(_number(entry, "insights_per_day", 0, 200, where)),
            min_score=_number(entry, "min_score", 0, 1, where),
        )
    for quiet in (NotificationMode.OFF, NotificationMode.MINIMAL):
        if modes[quiet].interruptions_per_day:
            raise NotificationConfigError(f"modes.{quiet.value}: never interrupts (REQ-4.16-02)")
    schedule, receipts = _section(data, "schedule"), _section(data, "receipts")
    latency = _section(data, "latency")
    version, content = config_version("notifications", data)
    return NotificationConfig(
        name=name,
        version=version,
        modes=modes,
        same_topic=timedelta(hours=_number(data, "same_topic_h", 1, 24 * 7)),
        claim_interval=timedelta(
            seconds=_number(schedule, "claim_interval_s", 1, 3600, "schedule.")
        ),
        fallback_sweep=timedelta(
            seconds=_number(schedule, "fallback_sweep_s", 60, 86400, "schedule.")
        ),
        overdue_after=timedelta(
            seconds=_number(schedule, "overdue_after_s", 60, 86400, "schedule.")
        ),
        max_attempts=int(_number(schedule, "max_attempts", 1, 50, "schedule.")),
        unknown_after=timedelta(
            hours=_number(receipts, "unknown_after_h", 1, 24 * 30, "receipts.")
        ),
        archive_after=timedelta(days=_number(receipts, "archive_after_d", 1, 365, "receipts.")),
        latency_normal=timedelta(seconds=_number(latency, "normal_s", 1, 3600, "latency.")),
        latency_critical=timedelta(seconds=_number(latency, "critical_s", 1, 3600, "latency.")),
        content=content,
    )


def load_config(path: Path | None = None) -> NotificationConfig:
    chosen = path or Path(os.environ.get(ENV_PATH) or DEFAULT_PATH)
    return parse_config(chosen.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def default_config() -> NotificationConfig:
    return load_config()
