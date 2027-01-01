"""The behaviour observation configuration (``config/behaviour/behaviour-v1.yaml``).

The path can be overridden with ``AUTONOETIC_BEHAVIOUR_CONFIG``. The file is YAML in its
JSON-compatible flow style, like the scheduling and timing configurations: comment lines are
dropped and the rest is parsed as JSON, so no YAML library is needed at runtime.
"""

import json
import os
from dataclasses import dataclass, field
from datetime import timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any

from autonoetic_contracts.behaviour import ActivitySource, ObservationType
from autonoetic_contracts.enums import SourcePurpose

from autonoetic.paths import config_dir, config_path
from autonoetic.runs.config import config_version

CONFIG_DIR = config_dir() / "behaviour"
DEFAULT_PATH = config_path("behaviour", "behaviour-v1.yaml")
ENV_PATH = "AUTONOETIC_BEHAVIOUR_CONFIG"

PARTS_OF_DAY = ("night", "morning", "afternoon", "evening")
RULE_TYPES = frozenset(
    {
        ObservationType.PREFERRED_WORK_WINDOW,
        ObservationType.RECURRING_PROJECT_SESSIONS,
        ObservationType.TASK_COMPLETION_PATTERN,
    }
)
"""The observation types v1 has a rule for: the only ones it ever creates (REQ-4.14-03)."""
SHARE_RULES = frozenset(
    {ObservationType.PREFERRED_WORK_WINDOW, ObservationType.TASK_COMPLETION_PATTERN}
)
"""Rules whose variant must hold at least ``min_share`` of the activity (at least half, so a
user rarely has two such observations at a time)."""


class BehaviourConfigError(ValueError):
    """The configuration is missing a value or has one out of range."""


@dataclass(frozen=True)
class RuleSpec:
    min_support: int
    min_periods: int
    support_k: float
    min_share: float = 0.0


@dataclass(frozen=True)
class BehaviourConfig:
    name: str  # the file's config_version, for people
    version: str  # content-addressed: what every row records (QUAL-06)
    approved_sources: frozenset[ActivitySource]
    purpose: SourcePurpose
    scan_lookback: timedelta
    min_session: timedelta
    debounce: timedelta
    lookback: timedelta
    parts_of_day: dict[str, tuple[int, int]]  # name -> [from, to) local hours, may wrap
    recency_tau_days: float
    active_from: float
    stale_after: timedelta
    expired_after: timedelta
    correction_block: timedelta
    rules: dict[ObservationType, RuleSpec]
    activity_retention: timedelta
    feature_retention: timedelta
    observation_after_expiry: timedelta
    content: dict[str, Any] = field(default_factory=dict)

    def rule(self, kind: ObservationType) -> RuleSpec:
        return self.rules[kind]

    def part_of_day(self, hour: int) -> str:
        for name, (start, end) in self.parts_of_day.items():
            inside = start <= hour < end if start < end else (hour >= start or hour < end)
            if inside:
                return name
        raise BehaviourConfigError(f"hour {hour} is in no part of the day")  # pragma: no cover


def strip_comments(raw: str) -> str:
    return "\n".join(line for line in raw.splitlines() if not line.lstrip().startswith("#"))


def _number(data: dict[str, Any], key: str, low: float, high: float, where: str = "") -> float:
    value = data.get(key)
    if not isinstance(value, int | float) or isinstance(value, bool):
        raise BehaviourConfigError(f"{where}{key}: expected a number")
    if not low <= value <= high:
        raise BehaviourConfigError(f"{where}{key}: {value} is outside [{low}, {high}]")
    return float(value)


def _int(data: dict[str, Any], key: str, low: int, high: int, where: str = "") -> int:
    value = _number(data, key, low, high, where)
    if value != int(value):
        raise BehaviourConfigError(f"{where}{key}: expected a whole number")
    return int(value)


def _days(data: dict[str, Any], key: str, high: int, where: str = "") -> timedelta:
    return timedelta(days=_int(data, key, 1, high, where))


def _object(data: dict[str, Any], key: str) -> dict[str, Any]:
    value = data.get(key)
    if not isinstance(value, dict):
        raise BehaviourConfigError(f"{key}: expected an object")
    return value


def _parts(raw: dict[str, Any]) -> dict[str, tuple[int, int]]:
    if set(raw) != set(PARTS_OF_DAY):
        raise BehaviourConfigError(f"window.parts_of_day: expected exactly {list(PARTS_OF_DAY)}")
    parts: dict[str, tuple[int, int]] = {}
    covered = [0] * 24
    for name in PARTS_OF_DAY:
        span = raw[name]
        if not (
            isinstance(span, list) and len(span) == 2 and all(isinstance(h, int) for h in span)
        ):
            raise BehaviourConfigError(f"window.parts_of_day.{name}: expected [from, to] hours")
        start, end = span
        if not (0 <= start <= 23 and 0 <= end <= 23 and start != end):
            raise BehaviourConfigError(f"window.parts_of_day.{name}: hours from 0 to 23")
        parts[name] = (start, end)
        hours = range(start, end) if start < end else [*range(start, 24), *range(0, end)]
        for hour in hours:
            covered[hour] += 1
    if covered != [1] * 24:
        raise BehaviourConfigError("window.parts_of_day: every hour in exactly one part")
    return parts


def _rule(kind: ObservationType, raw: Any) -> RuleSpec:
    where = f"rules.{kind.value}."
    if not isinstance(raw, dict):
        raise BehaviourConfigError(f"{where[:-1]}: expected an object")
    spec = RuleSpec(
        min_support=_int(raw, "min_support", 2, 1000, where),
        min_periods=_int(raw, "min_periods", 2, 52, where),
        support_k=_number(raw, "support_k", 0.5, 1000, where),
        min_share=_number(raw, "min_share", 0.5, 1, where) if kind in SHARE_RULES else 0.0,
    )
    return spec


def parse_config(raw: str) -> BehaviourConfig:
    try:
        data = json.loads(strip_comments(raw))
    except json.JSONDecodeError as exc:
        raise BehaviourConfigError(f"not valid JSON-style YAML: {exc}") from None
    if not isinstance(data, dict):
        raise BehaviourConfigError("expected an object")
    name = data.get("config_version")
    if not isinstance(name, str) or not name:
        raise BehaviourConfigError("config_version: expected a name")
    sources = _object(data, "sources")
    approved_raw = sources.get("approved")
    if not isinstance(approved_raw, list) or not approved_raw:
        raise BehaviourConfigError("sources.approved: expected a list")
    try:
        approved = frozenset(ActivitySource(s) for s in approved_raw)
    except ValueError as exc:
        raise BehaviourConfigError(f"sources.approved: {exc}") from None
    if ActivitySource.EXTENSION in approved:
        # REQ-4.14-10: no browser activity in MVP 3 (the extension is a later workstream).
        raise BehaviourConfigError("sources.approved: the browser extension is not approved")
    try:
        purpose = SourcePurpose(str(sources.get("purpose")))
    except ValueError:
        raise BehaviourConfigError("sources.purpose: expected a source purpose") from None
    window = _object(data, "window")
    if window.get("period") != "iso_week":
        raise BehaviourConfigError("window.period: only iso_week is supported")
    states = _object(data, "states")
    stale = _days(states, "stale_days", 3650, "states.")
    expired = _days(states, "expired_days", 3650, "states.")
    if expired <= stale:
        raise BehaviourConfigError("states: expired_days must be after stale_days")
    rules_raw = _object(data, "rules")
    if set(rules_raw) != {t.value for t in RULE_TYPES}:
        raise BehaviourConfigError(f"rules: expected exactly {sorted(t.value for t in RULE_TYPES)}")
    retention = _object(data, "retention")
    refresh = _object(data, "refresh")
    version, content = config_version("behaviour", data)
    return BehaviourConfig(
        name=name,
        version=version,
        approved_sources=approved,
        purpose=purpose,
        scan_lookback=_days(sources, "lookback_days", 365, "sources."),
        min_session=timedelta(seconds=_int(sources, "min_session_s", 0, 86400, "sources.")),
        debounce=timedelta(seconds=_int(refresh, "debounce_s", 0, 240, "refresh.")),
        lookback=_days(window, "lookback_days", 365, "window."),
        parts_of_day=_parts(_object(window, "parts_of_day")),
        recency_tau_days=_number(_object(data, "confidence"), "recency_tau_days", 1, 365, ""),
        active_from=_number(states, "active_from", 0.01, 1, "states."),
        stale_after=stale,
        expired_after=expired,
        correction_block=_days(data, "correction_block_days", 365),
        rules={ObservationType(k): _rule(ObservationType(k), v) for k, v in rules_raw.items()},
        activity_retention=_days(retention, "activity_days", 3650, "retention."),
        feature_retention=_days(retention, "feature_days", 3650, "retention."),
        observation_after_expiry=_days(
            retention, "observation_after_expiry_days", 3650, "retention."
        ),
        content=content,
    )


def load_config(path: str | Path | None = None) -> BehaviourConfig:
    target = Path(path or os.environ.get(ENV_PATH) or DEFAULT_PATH)
    return parse_config(target.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def default_config() -> BehaviourConfig:
    """The configuration the service reads (cached per process)."""
    return load_config()
