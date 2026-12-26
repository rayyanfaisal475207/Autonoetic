"""What each source of a built world shows at a moment, read from the built files only.

``audit-gold`` checks MVP 3's evidence with it: a task, contact, repository item, calendar
event, goal version or app record is replayed from the fixture files (``calendar/``,
``tasks/``, ``contacts/``, ``github/``, ``mvp3/``) and compared with the quote in the gold. It
shares no code with the state the gold was derived from.
"""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

GITHUB_FILES = {"issue": "issues", "pull": "pulls", "commit": "commits", "release": "releases"}
FIXTURE_KINDS = ("task", "contact", *GITHUB_FILES)
History = list[tuple[datetime, dict[str, Any]]]


def rows_of(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    lines = path.read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def _json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def moment(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def dig(value: Any, path: str) -> Any:
    for part in path.split("."):
        if isinstance(value, list):
            value = value[int(part)] if int(part) < len(value) else None
        elif isinstance(value, dict):
            value = value.get(part)
        else:
            return None
    return value


class Replay:
    def __init__(self, root: Path) -> None:
        self.root = root
        steps = [r for f in sorted((root / "timeline").glob("*.jsonl")) for r in rows_of(f)]
        self.steps = {r["step"]: r for r in steps}
        self.items = self._fixtures()
        self.sources: dict[str, tuple[str, str]] = {
            r["source"]: (_container(r), str(r["item_id"]))
            for r in rows_of(root / "mvp3" / "sources.jsonl")
        }
        self.events = self._calendar(steps)
        self.records: dict[tuple[str, str], list[dict[str, Any]]] = {}
        for row in rows_of(root / "mvp3" / "goals.jsonl"):
            self.records.setdefault((row["record"], row["id"]), []).append(row)
        self.app = rows_of(root / "mvp3" / "app_records.jsonl")
        self.activity = {
            (r["source"], r["event_type"], moment(r["occurred_at"]))
            for r in rows_of(root / "mvp3" / "activity.jsonl")
        }

    # --- the three providers ----------------------------------------------------------------

    def _fixtures(self) -> dict[tuple[str, str], History]:
        """(container, item) -> its revisions, each with the time the app can first read it."""
        found: dict[tuple[str, str], History] = {}
        root = self.root
        connected = {
            p: moment(s["connected_at"])
            for p in ("tasks", "contacts", "github")
            if (s := _json(root / p / "selection.json"))
        }
        for path in sorted((root / "tasks" / "tasks").glob("*.json")):
            for item in _json(path)["items"]:
                found[(path.stem, item["id"])] = [(connected["tasks"], item)]
        for item in _json(root / "contacts" / "connections.json").get("connections", []):
            found[("contacts", item["resourceName"])] = [(connected["contacts"], item)]
        keys = {"issues": "number", "pulls": "number", "commits": "sha", "releases": "tag_name"}
        for path in sorted((root / "github" / "repos").glob("*/*/*.json")):
            container = f"{path.parent.parent.name}/{path.parent.name}/{path.stem}"
            for item in _json(path):
                found[(container, str(item[keys[path.stem]]))] = [(connected["github"], item)]
        for provider in connected:
            for row in rows_of(root / provider / "changes.jsonl"):
                history = found.setdefault((_container(row), row["item_id"]), [])
                history.append((moment(row["at"]), row["resource"]))
        return found

    def shown(self, source: str, at: datetime) -> dict[str, Any] | None:
        """The item of a ledger source (``tasks:<key>``) as its built file shows it."""
        return _latest(self.items.get(self.sources.get(source, ("", "")), []), at)

    def first_seen(self, source: str) -> datetime:
        history = self.items.get(self.sources.get(source, ("", "")), [])
        return history[0][0] if history else datetime.max.replace(tzinfo=UTC)

    # --- the calendar -----------------------------------------------------------------------

    def _calendar(self, steps: list[dict[str, Any]]) -> dict[str, History]:
        connect = [moment(s["at"]) for s in steps if s["kind"] == "connect_calendar"]
        found: dict[str, History] = {}
        for path in sorted((self.root / "calendar" / "events").glob("*.json")):
            content = _json(path)
            for event in content["items"] if isinstance(content, dict) else content:
                found[event["id"]] = [(at, event) for at in connect[:1]]
        for row in rows_of(self.root / "calendar" / "changes.jsonl"):
            history = found.setdefault(row["event"]["id"], [])
            old = history[-1][1] if history else {}
            history.append((moment(self.steps[row["step"]]["at"]), {**old, **row["event"]}))
        return found

    def _event_field(self, event_id: str, name: str, at: datetime) -> Any:
        event = _latest(self.events.get(event_id, []), at)
        found = dig(event, name)
        if found is None and event and event.get("recurringEventId"):
            return self._event_field(event["recurringEventId"], name, at)
        return found

    # --- evidence ---------------------------------------------------------------------------

    def value(self, ev: dict[str, Any], at: datetime) -> Any:
        """The field an evidence row names, as its source shows it at ``at``."""
        kind = ev["kind"]
        if kind in FIXTURE_KINDS:
            return dig(
                _latest(self.items.get((_container(ev), ev["item_id"]), []), at), ev["field"]
            )
        if kind == "calendar":
            return self._event_field(ev["event_id"], ev["field"], at)
        if kind == "goal_record":
            versions = self.records.get((ev["record"], ev["id"]), [])
            return dig(_latest([(moment(v["at"]), v) for v in versions], at), ev["field"])
        if kind == "app_record":
            key = (ev["record"], ev["id"])
            rows = [(moment(r["at"]), r) for r in self.app if (r["record"], r["id"]) == key]
            return dig(_latest(rows, at), ev["field"])
        if kind == "activity":
            when = moment(ev["since"]).astimezone(UTC)
            row = (ev["source"], ev["event_type"], when)
            return ev["event_type"] if when <= at and row in self.activity else None
        if kind == "user_correction":
            step = self.steps.get(ev["step"])
            return step["corrected_value"] if step and moment(step["at"]) <= at else None
        raise ValueError(f"unknown evidence kind {kind}")


def _container(row: dict[str, Any]) -> str:
    container = str(row["container"])
    return f"{container}/{GITHUB_FILES[row['kind']]}" if row["kind"] in GITHUB_FILES else container


def _latest(history: History, at: datetime) -> dict[str, Any] | None:
    seen = [item for since, item in history if since <= at]
    return seen[-1] if seen else None
