"""The daily briefing's configuration (``config/briefing/briefing-v1.yaml``).

The path can be overridden with ``AUTONOETIC_BRIEFING_CONFIG``. Like the other proactive files
it is YAML in its JSON-compatible flow style: comment lines are dropped and the rest is parsed
as JSON, so no YAML library is needed at runtime.
"""

import json
import os
from dataclasses import dataclass, field
from datetime import time, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any

from autonoetic.paths import config_path
from autonoetic.runs.config import config_version

DEFAULT_PATH = config_path("briefing", "briefing-v1.yaml")
ENV_PATH = "AUTONOETIC_BRIEFING_CONFIG"


class BriefingConfigError(ValueError):
    """The configuration is missing a value or has one out of range."""


@dataclass(frozen=True)
class BriefingConfig:
    name: str
    version: str  # content-addressed (QUAL-06)
    max_priorities: int
    max_items: int
    deadline_days: int
    commitment_days: int
    work_start: time
    work_end: time
    min_focus: timedelta
    content: dict[str, Any] = field(repr=False)


def _int(data: dict[str, Any], key: str, low: int, high: int) -> int:
    value = data.get(key)
    if not isinstance(value, int) or isinstance(value, bool) or not low <= value <= high:
        raise BriefingConfigError(f"{key} must be an integer in [{low}, {high}]")
    return value


def _time(value: Any) -> time:
    try:
        return time.fromisoformat(str(value))
    except ValueError as exc:
        raise BriefingConfigError(f"not a time: {value!r}") from exc


def parse_config(raw: str) -> BriefingConfig:
    body = "\n".join(line for line in raw.splitlines() if not line.lstrip().startswith("#"))
    data = json.loads(body)
    if not isinstance(data, dict) or not isinstance(data.get("name"), str):
        raise BriefingConfigError("the configuration needs a name")
    work_day = data.get("work_day")
    if not isinstance(work_day, list) or len(work_day) != 2:
        raise BriefingConfigError("work_day must be [start, end]")
    start, end = _time(work_day[0]), _time(work_day[1])
    if start >= end:
        raise BriefingConfigError("work_day must start before it ends")
    max_priorities = _int(data, "max_priorities", 1, 3)  # REQ-4.19-01: at most three
    version, content = config_version("briefing", data)
    return BriefingConfig(
        name=data["name"],
        version=version,
        max_priorities=max_priorities,
        max_items=_int(data, "max_items", 1, 20),
        deadline_days=_int(data, "deadline_days", 0, 30),
        commitment_days=_int(data, "commitment_days", 0, 60),
        work_start=start,
        work_end=end,
        min_focus=timedelta(minutes=_int(data, "min_focus_minutes", 5, 480)),
        content=content,
    )


def load_config(path: Path | None = None) -> BriefingConfig:
    chosen = path or Path(os.environ.get(ENV_PATH) or DEFAULT_PATH)
    return parse_config(chosen.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def default_config() -> BriefingConfig:
    return load_config()
