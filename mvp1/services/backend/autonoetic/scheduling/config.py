"""The scheduled-jobs configuration (``config/scheduling/schedules-v1.yaml``).

The path can be overridden with ``AUTONOETIC_SCHEDULING_CONFIG``. The file is YAML in its
JSON-compatible flow style: comment lines are dropped and the rest is parsed as JSON, like the
identity policy, so no YAML library is needed at runtime.
"""

import json
import os
import re
from dataclasses import dataclass, field
from datetime import time, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any

from autonoetic.paths import config_path
from autonoetic.scheduling.recurrence import Recurrence

DEFAULT_PATH = config_path("scheduling", "schedules-v1.yaml")
ENV_PATH = "AUTONOETIC_SCHEDULING_CONFIG"
KIND_PATTERN = re.compile(r"^[a-z][a-z0-9_]{0,62}$")  # the migration's CHECK
PER_VALUES = ("user", "source")


class SchedulingConfigError(ValueError):
    """The configuration is missing a value or has one out of range."""


@dataclass(frozen=True)
class JobSpec:
    """The default schedule of one job kind."""

    kind: str
    per: str  # user | source
    recurrence: Recurrence
    enabled: bool
    misfire_grace: timedelta | None
    owner: str
    params: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class SchedulingConfig:
    version: str
    claim_interval: timedelta
    claim_limit: int
    dispatch_limit: int
    lease: timedelta
    redispatch_after: timedelta
    max_attempts: int
    provision_interval: timedelta
    heartbeat_stale: timedelta
    lag_degraded: timedelta
    kinds: dict[str, JobSpec]

    def spec(self, kind: str) -> JobSpec:
        try:
            return self.kinds[kind]
        except KeyError:
            raise SchedulingConfigError(f"unknown job kind {kind!r}") from None

    def per_user(self) -> list[JobSpec]:
        return [s for s in self.kinds.values() if s.per == "user"]


def _int(data: dict[str, Any], key: str, low: int, high: int, where: str = "") -> int:
    value = data.get(key)
    if not isinstance(value, int) or isinstance(value, bool):
        raise SchedulingConfigError(f"{where}{key}: expected an integer")
    if not low <= value <= high:
        raise SchedulingConfigError(f"{where}{key}: {value} is outside [{low}, {high}]")
    return value


def _local_time(raw: Any, where: str) -> time:
    if not isinstance(raw, str) or not re.fullmatch(r"\d{2}:\d{2}", raw):
        raise SchedulingConfigError(f"{where}local_time: expected HH:MM")
    try:
        return time.fromisoformat(raw)
    except ValueError:
        raise SchedulingConfigError(f"{where}local_time: {raw} is not a time") from None


def _spec(kind: str, data: Any) -> JobSpec:
    where = f"kinds.{kind}."
    if not KIND_PATTERN.fullmatch(kind):
        raise SchedulingConfigError(f"{where}: a kind is lower case letters, digits and _")
    if not isinstance(data, dict):
        raise SchedulingConfigError(f"{where}: expected an object")
    per = data.get("per")
    if per not in PER_VALUES:
        raise SchedulingConfigError(f"{where}per: expected one of {PER_VALUES}")
    kind_of = data.get("recurrence")
    if kind_of == "interval":
        recurrence = Recurrence.every(timedelta(seconds=_int(data, "interval_s", 60, 7 * 86400)))
    elif kind_of == "daily":
        recurrence = Recurrence.daily(_local_time(data.get("local_time"), where))
    elif kind_of == "weekly":
        recurrence = Recurrence.weekly(
            _int(data, "weekday", 1, 7, where), _local_time(data.get("local_time"), where)
        )
    else:
        raise SchedulingConfigError(f"{where}recurrence: expected daily, weekly or interval")
    enabled = data.get("enabled")
    if not isinstance(enabled, bool):
        raise SchedulingConfigError(f"{where}enabled: expected true or false")
    grace = data.get("misfire_grace_s")
    misfire = (
        None if grace is None else timedelta(seconds=_int(data, "misfire_grace_s", 60, 7 * 86400))
    )
    owner = data.get("owner")
    if not isinstance(owner, str) or not owner:
        raise SchedulingConfigError(f"{where}owner: expected the owning module")
    known = {"per", "recurrence", "interval_s", "local_time", "weekday", "enabled"}
    known |= {"misfire_grace_s", "owner"}
    params = {k: v for k, v in data.items() if k not in known}
    return JobSpec(kind, per, recurrence, enabled, misfire, owner, params)


def parse_config(raw: str) -> SchedulingConfig:
    """Parse the file: drop full-line comments, read the rest as JSON, check every value."""
    body = "\n".join(line for line in raw.splitlines() if not line.lstrip().startswith("#"))
    data = json.loads(body)
    version = data.get("config_version")
    if not isinstance(version, str) or not 1 <= len(version) <= 64:
        raise SchedulingConfigError("config_version: expected a short string")
    kinds_in = data.get("kinds")
    if not isinstance(kinds_in, dict) or not kinds_in:
        raise SchedulingConfigError("kinds: expected at least one job kind")
    seconds = timedelta(seconds=1)
    return SchedulingConfig(
        version=version,
        claim_interval=_int(data, "claim_interval_s", 1, 60) * seconds,
        claim_limit=_int(data, "claim_limit", 1, 10_000),
        dispatch_limit=_int(data, "dispatch_limit", 1, 10_000),
        lease=_int(data, "lease_s", 60, 86_400) * seconds,
        redispatch_after=_int(data, "redispatch_after_s", 60, 86_400) * seconds,
        max_attempts=_int(data, "max_attempts", 1, 100),
        provision_interval=_int(data, "provision_interval_s", 60, 86_400) * seconds,
        heartbeat_stale=_int(data, "heartbeat_stale_s", 30, 86_400) * seconds,
        lag_degraded=_int(data, "lag_degraded_s", 60, 86_400) * seconds,
        kinds={kind: _spec(kind, spec) for kind, spec in kinds_in.items()},
    )


def load_config(path: str | Path | None = None) -> SchedulingConfig:
    target = Path(path or os.environ.get(ENV_PATH) or DEFAULT_PATH)
    return parse_config(target.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def default_config() -> SchedulingConfig:
    """The configuration the scheduler, the worker and the API read (cached per process)."""
    return load_config()
