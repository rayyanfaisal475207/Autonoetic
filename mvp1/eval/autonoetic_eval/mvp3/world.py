"""A built world's MVP 3 parts, as the evaluation reads them (M3-20).

The world generator writes them (``build``, ``build-google``, then ``build-mvp3``); this module
only reads files, so the evaluation never depends on the generator at run time:

* ``mvp3/gold/proactive.jsonl``: the OTH-28 proactive, silence and counterfactual cases;
* ``mvp3/gold/planning.jsonl``: the feasible, infeasible, competing, drift and not-planned cases;
* ``mvp3/profile.json``, ``goals.jsonl``, ``activity.jsonl``, ``app_records.jsonl``: what the
  replay reads (quiet hours, planning hours, modes, mutes, goal versions, the activity timeline);
* ``calendar/`` and ``timeline/``: the MVP 1 calendar, for the busy blocks the Timing Engine
  steps over.

Locked-test worlds are refused before anything is read (REQ-4.23-05). Validation worlds load,
because M3-25 measures on them, but :attr:`Mvp3World.held_out` says so and the nightly run
refuses them: they are never used to tune anything.
"""

import json
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from functools import cached_property
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import yaml

from autonoetic_eval.harness.cases import LockedPartitionError

# Recorded with every MVP 3 run. Untagged until M3-19's human audit and kappa
# (``datasets-mvp3-v0.1.0`` waits for them).
MVP3_DATASET_VERSION = "datasets-mvp3-v0.1.0-dev.1"

Row = dict[str, Any]


class MissingMvp3PartsError(Exception):
    """The world has no MVP 3 parts: run ``build-mvp3`` first."""


def jsonl(path: Path) -> list[Row]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def at(value: str) -> datetime:
    moment = datetime.fromisoformat(value)
    if moment.tzinfo is None:
        raise ValueError(f"{value}: a world time must carry its offset")
    return moment


@dataclass
class Mvp3World:
    path: Path
    spec: dict[str, Any] = field(repr=False)

    @classmethod
    def load(cls, path: Path) -> "Mvp3World":
        spec = yaml.safe_load((path / "spec" / "world.yaml").read_text(encoding="utf-8"))
        if spec.get("partition") == "locked_test":
            raise LockedPartitionError(spec.get("world_id"))
        if not (path / "mvp3" / "manifest.json").is_file():
            raise MissingMvp3PartsError(str(path))
        return cls(path, dict(spec))

    @property
    def world_id(self) -> str:
        return str(self.spec["world_id"])

    @property
    def partition(self) -> str:
        return str(self.spec["partition"])

    @property
    def held_out(self) -> bool:
        """A validation world: measured, never tuned on (VAL-01..04)."""
        return self.partition != "development"

    @cached_property
    def manifest(self) -> dict[str, Any]:
        loaded = json.loads((self.path / "mvp3" / "manifest.json").read_text(encoding="utf-8"))
        return dict(loaded)

    @property
    def content_hash(self) -> str:
        return str(self.manifest.get("content_hash") or self.manifest.get("sha256") or "")

    # --- gold -------------------------------------------------------------------------------

    @cached_property
    def proactive(self) -> list[Row]:
        return jsonl(self.path / "mvp3" / "gold" / "proactive.jsonl")

    @cached_property
    def planning(self) -> list[Row]:
        return jsonl(self.path / "mvp3" / "gold" / "planning.jsonl")

    # --- what the replay reads --------------------------------------------------------------

    @cached_property
    def profile(self) -> Row:
        loaded = json.loads((self.path / "mvp3" / "profile.json").read_text(encoding="utf-8"))
        return dict(loaded)

    @property
    def timezone(self) -> str:
        return str(self.profile["timezone"])

    @property
    def zone(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)

    @cached_property
    def goals(self) -> list[Row]:
        return jsonl(self.path / "mvp3" / "goals.jsonl")

    @cached_property
    def activity(self) -> list[Row]:
        return jsonl(self.path / "mvp3" / "activity.jsonl")

    @cached_property
    def app_records(self) -> list[Row]:
        return jsonl(self.path / "mvp3" / "app_records.jsonl")

    def mode_at(self, moment: datetime) -> str:
        """The notification mode in force at ``moment`` (``balanced`` before any change)."""
        mode = "balanced"
        for change in sorted(self.profile.get("modes", []), key=lambda c: at(c["at"])):
            if at(change["at"]) <= moment:
                mode = str(change["mode"])
        return mode

    def muted_at(self, moment: datetime) -> set[str]:
        return {
            str(m["topic"])
            for m in self.profile.get("mutes", [])
            if at(m["at"]) <= moment < at(m["until"])
        }

    @cached_property
    def span(self) -> tuple[datetime, datetime]:
        """From the first app session to a day after the last case: what the replay covers."""
        start = at(str(self.profile["app_since"]))
        moments = [at(r["at"]) for r in [*self.proactive, *self.planning]]
        return start, max(moments, default=start) + timedelta(days=1)

    # --- the calendar ------------------------------------------------------------------------

    @cached_property
    def _steps(self) -> dict[int, datetime]:
        rows = jsonl(self.path / "timeline" / "events.jsonl")
        return {int(r["step"]): at(r["at"]) for r in rows}

    @cached_property
    def busy(self) -> list[tuple[datetime, datetime, datetime | None]]:
        """Every timed, opaque calendar instance as ``(start, end, cancelled_from)`` in UTC.

        Recurring masters are expanded (weekly and daily rules with COUNT or UNTIL and BYDAY,
        which is what the generator writes); a later change (a moved or cancelled instance)
        applies from its timeline step on: ``cancelled_from`` is when the instance stopped
        making the user busy, and a moved instance is a new block from its step."""
        found: list[tuple[datetime, datetime, datetime | None]] = []
        directory = self.path / "calendar" / "events"
        masters: dict[str, Row] = {}
        for path in sorted(directory.glob("*.json")):
            for event in json.loads(path.read_text(encoding="utf-8")):
                masters[str(event["id"])] = event
        changes = jsonl(self.path / "calendar" / "changes.jsonl")
        changed: dict[str, tuple[Row, datetime]] = {}
        for change in changes:
            when = self._steps.get(int(change["step"]))
            if when is not None:
                changed[str(change["event"]["id"])] = (change["event"], when)
        for event_id, event in masters.items():
            if event.get("transparency") == "transparent":
                continue
            for instance_id, start, end in _instances(event_id, event):
                if event.get("status") == "cancelled":
                    continue
                patch = changed.get(instance_id) or changed.get(event_id)
                if patch is None:
                    found.append((start, end, None))
                    continue
                body, when = patch
                if body.get("status") == "cancelled":
                    found.append((start, end, when))
                    continue
                moved = _span(body)
                if moved is None:
                    found.append((start, end, None))
                    continue
                found.append((start, end, when))  # the old time, until the move
                found.append((moved[0], moved[1], None))
        for event_id, (body, _) in changed.items():
            if event_id in masters or event_id.split("_", 1)[0] in masters:
                continue
            moved = _span(body)
            if moved is not None and body.get("status") != "cancelled":
                found.append((moved[0], moved[1], None))
        return sorted(found)

    def busy_at(self, moment: datetime) -> list[tuple[datetime, datetime]]:
        """The busy blocks as the user's calendar shows them at ``moment``."""
        return [(s, e) for s, e, gone in self.busy if gone is None or gone > moment]


def _span(body: Row) -> tuple[datetime, datetime] | None:
    start = (body.get("start") or {}).get("dateTime")
    end = (body.get("end") or {}).get("dateTime")
    if not start or not end:
        return None
    return at(start).astimezone(UTC), at(end).astimezone(UTC)


_DAYS = {"MO": 0, "TU": 1, "WE": 2, "TH": 3, "FR": 4, "SA": 5, "SU": 6}


def _instances(event_id: str, event: Row) -> list[tuple[str, datetime, datetime]]:
    """An event's instances, IDs as Google gives them (``<id>_<UTC start>``)."""
    first = _span(event)
    if first is None:  # all-day: never busy for timing
        return []
    start, end = first
    rules = [r for r in event.get("recurrence") or [] if r.startswith("RRULE:")]
    if not rules:
        return [(event_id, start, end)]
    parts = dict(p.split("=", 1) for p in rules[0].removeprefix("RRULE:").split(";"))
    freq = parts.get("FREQ")
    if freq not in ("WEEKLY", "DAILY"):
        return [(event_id, start, end)]
    zone = ZoneInfo(str((event.get("start") or {}).get("timeZone") or "UTC"))
    local = start.astimezone(zone)
    length = end - start
    count = int(parts["COUNT"]) if "COUNT" in parts else None
    until = (
        datetime.strptime(parts["UNTIL"][:15], "%Y%m%dT%H%M%S").replace(tzinfo=UTC)
        if "UNTIL" in parts
        else None
    )
    interval = int(parts.get("INTERVAL", "1"))
    days = {_DAYS[d[-2:]] for d in parts["BYDAY"].split(",")} if "BYDAY" in parts else None
    out: list[tuple[str, datetime, datetime]] = []
    day = local.date()
    for offset in range(0, 3660):
        current = day + timedelta(days=offset)
        weeks = offset // 7
        if freq == "WEEKLY":
            if weeks % interval:
                continue
            if current.weekday() not in (days or {local.weekday()}):
                continue
        elif offset % interval:
            continue
        moment = datetime.combine(current, local.time(), tzinfo=zone).astimezone(UTC)
        if until is not None and moment > until:
            break
        out.append((f"{event_id}_{moment:%Y%m%dT%H%M%SZ}", moment, moment + length))
        if count is not None and len(out) >= count:
            break
    return out
