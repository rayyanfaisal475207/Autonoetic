"""The Timing Engine's configuration (``config/proactive/timing-v1.yaml``).

The path can be overridden with ``AUTONOETIC_TIMING_CONFIG``. The file is YAML in its
JSON-compatible flow style, like the scheduling and need configurations: comment lines are
dropped and the rest is parsed as JSON, so no YAML library is needed at runtime.
"""

import json
import os
from dataclasses import dataclass, field
from datetime import timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal, cast

from autonoetic_contracts.notifications import NotificationMode
from autonoetic_contracts.proactive import NeedType

from autonoetic.paths import config_path
from autonoetic.runs.config import config_version

DEFAULT_PATH = config_path("proactive", "timing-v1.yaml")
ENV_PATH = "AUTONOETIC_TIMING_CONFIG"

TimingVersion = Literal["v0", "v1"]  # AUTONOETIC_TIMING_ENGINE: v0 is MVP 1's fixed lead windows
QuietFallback = Literal["previous_evening", "after"]
# "record": the need is recorded and never delivered in this MVP (catchup_due, decided
# 2026-12-27: its summary is MVP 4).
Channel = Literal["interrupt", "in_app", "record"]


class TimingConfigError(ValueError):
    """The configuration is missing a value or has one out of range."""


@dataclass(frozen=True)
class NeedTiming:
    """One need type's default timing (P)."""

    lead: timedelta | None  # before the due time; None: as soon as allowed
    latest_before: timedelta  # t_latest = due − latest_before
    quiet_fallback: QuietFallback
    channel: Channel


@dataclass(frozen=True)
class TimingConfig:
    name: str  # the file's config_version, for people
    version: str  # content-addressed: what each decision records (QUAL-06)
    suppress_below: float
    in_app_only_below: float
    band_insight: float
    band_normal: float
    band_high: float
    critical_urgency: float
    critical_impact: float
    fit_preferred: float
    fit_allowed: float
    fit_outside: float
    receptiveness_enabled: bool
    prior_unknown: float
    receptiveness_buffer: timedelta
    conflict_penalty: float
    busy_adjacent: timedelta
    delay_below: float
    previous_evening: timedelta
    max_steps: int
    interruptions_per_day: dict[NotificationMode, int]
    needs: dict[NeedType, NeedTiming]
    content: dict[str, Any] = field(repr=False)

    def need(self, need_type: str) -> NeedTiming:
        """A type's timing; a type the file does not know is timed as soon as allowed."""
        try:
            return self.needs[NeedType(need_type)]
        except ValueError:
            return NeedTiming(None, timedelta(0), "after", "interrupt")


def _section(data: dict[str, Any], key: str, where: str = "") -> dict[str, Any]:
    value = data.get(key)
    if not isinstance(value, dict):
        raise TimingConfigError(f"{where}{key}: expected an object")
    return value


def _number(data: dict[str, Any], key: str, low: float, high: float, where: str = "") -> float:
    value = data.get(key)
    if not isinstance(value, int | float) or isinstance(value, bool):
        raise TimingConfigError(f"{where}{key}: expected a number")
    if not low <= value <= high:
        raise TimingConfigError(f"{where}{key}: {value} is outside [{low}, {high}]")
    return float(value)


def _minutes(data: dict[str, Any], key: str, high: float, where: str) -> timedelta:
    return timedelta(minutes=_number(data, key, 0, high, where))


def _choice(data: dict[str, Any], key: str, allowed: tuple[str, ...], where: str) -> str:
    value = data.get(key)
    if value not in allowed:
        raise TimingConfigError(f"{where}{key}: expected one of {list(allowed)}")
    return str(value)


def _need(need_type: NeedType, data: Any) -> NeedTiming:
    where = f"needs.{need_type.value}."
    if not isinstance(data, dict):
        raise TimingConfigError(f"{where}: expected an object")
    if "lead_min" not in data:
        raise TimingConfigError(f"{where}lead_min: missing (null: as soon as allowed)")
    lead = None if data["lead_min"] is None else _minutes(data, "lead_min", 60 * 24 * 14, where)
    latest = _minutes(data, "latest_before_min", 60 * 24, where)
    if lead is not None and lead < latest:
        raise TimingConfigError(f"{where}lead_min: cannot be shorter than latest_before_min")
    return NeedTiming(
        lead=lead,
        latest_before=latest,
        quiet_fallback=cast(
            QuietFallback, _choice(data, "quiet_fallback", ("previous_evening", "after"), where)
        ),
        channel=cast(Channel, _choice(data, "channel", ("interrupt", "in_app", "record"), where)),
    )


def parse_config(raw: str) -> TimingConfig:
    """Drop full-line comments, read the rest as JSON and check every value."""
    body = "\n".join(line for line in raw.splitlines() if not line.lstrip().startswith("#"))
    data = json.loads(body)
    name = data.get("config_version")
    if not isinstance(name, str) or not name:
        raise TimingConfigError("config_version: expected a short string")
    need, bands = _section(data, "need"), _section(data, "bands")
    fit, recep = _section(data, "window_fit"), _section(data, "receptiveness")
    busy, quiet = _section(data, "busy"), _section(data, "quiet_hours")
    per_day = _section(_section(data, "budget"), "interruptions_per_day", "budget.")
    needs = _section(data, "needs")

    suppress_below = _number(need, "suppress_below", 0, 1, "need.")
    in_app_only_below = _number(need, "in_app_only_below", 0, 1, "need.")
    if suppress_below > in_app_only_below:
        raise TimingConfigError("need.suppress_below: cannot be above in_app_only_below")
    insight = _number(bands, "insight", 0, 1, "bands.")
    normal = _number(bands, "normal", 0, 1, "bands.")
    high = _number(bands, "high", 0, 1, "bands.")
    if not insight <= normal <= high:
        raise TimingConfigError("bands: expected insight ≤ normal ≤ high")
    if not isinstance(recep.get("enabled"), bool):
        raise TimingConfigError("receptiveness.enabled: expected true or false")
    modes = {m.value for m in NotificationMode}
    if set(per_day) != modes:
        raise TimingConfigError(f"budget.interruptions_per_day: expected exactly {sorted(modes)}")
    budgets = {
        NotificationMode(m): int(_number(per_day, m, 0, 50, "budget.interruptions_per_day."))
        for m in sorted(modes)
    }
    if budgets[NotificationMode.OFF] or budgets[NotificationMode.MINIMAL]:
        raise TimingConfigError("budget: Off and Minimal never interrupt (REQ-4.16-02)")
    types = {t.value for t in NeedType}
    if set(needs) != types:
        raise TimingConfigError(f"needs: expected exactly {sorted(types)}")
    version, content = config_version("timing", data)
    return TimingConfig(
        name=name,
        version=version,
        suppress_below=suppress_below,
        in_app_only_below=in_app_only_below,
        band_insight=insight,
        band_normal=normal,
        band_high=high,
        critical_urgency=_number(bands, "critical_urgency", 0, 1, "bands."),
        critical_impact=_number(bands, "critical_impact", 0, 1, "bands."),
        fit_preferred=_number(fit, "preferred", 0, 1, "window_fit."),
        fit_allowed=_number(fit, "allowed", 0, 1, "window_fit."),
        fit_outside=_number(fit, "outside", 0, 1, "window_fit."),
        receptiveness_enabled=bool(recep["enabled"]),
        prior_unknown=_number(recep, "prior_unknown", 0, 1, "receptiveness."),
        receptiveness_buffer=_minutes(recep, "buffer_min", 60 * 24, "receptiveness."),
        conflict_penalty=_number(busy, "conflict_penalty", 0, 1, "busy."),
        busy_adjacent=_minutes(busy, "adjacent_min", 240, "busy."),
        delay_below=_number(data, "delay_below", 0, 1),
        previous_evening=_minutes(quiet, "previous_evening_min", 60 * 12, "quiet_hours."),
        max_steps=int(_number(quiet, "max_steps", 1, 500, "quiet_hours.")),
        interruptions_per_day=budgets,
        needs={t: _need(t, needs[t.value]) for t in NeedType},
        content=content,
    )


def load_config(path: str | Path | None = None) -> TimingConfig:
    target = Path(path or os.environ.get(ENV_PATH) or DEFAULT_PATH)
    return parse_config(target.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def default_config() -> TimingConfig:
    """The configuration the engine reads (cached per process)."""
    return load_config()
