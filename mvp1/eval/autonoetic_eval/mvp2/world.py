"""A built world's MVP 2 parts, as the evaluation reads them (F13).

The world generator writes them (``build`` then ``build-google``); this module only reads
files, so the evaluation never depends on the generator at run time:

* ``mvp2/cases.jsonl``: the §5.5 case families, converted to the shared :class:`EvalCase`;
* ``mvp2/gold/<set>.jsonl``: the §5.6 gold sets (identity, relations, conflicts, forgetting,
  longitudinal, rerank) and ``meetings/scenarios.jsonl`` (DS6a);
* ``gmail/`` and ``drive/``: the mailbox and Drive, with their timelines, for the replay.

Locked-test worlds are refused before anything is read (E-06).
"""

import hashlib
import json
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from functools import cached_property
from pathlib import Path
from typing import Any

import yaml
from autonoetic_contracts.worlds import EvalCase

from autonoetic_eval.harness.cases import LockedPartitionError

# Recorded in ``dataset_versions`` and ``eval_runs`` for MVP 2 runs. Untagged until DS4 passes
# its audit (datasets/CHANGELOG.md: "Towards datasets-mvp2-v0.1.0"). MVP 1 runs keep their own
# version (``harness.runs.DATASET_VERSION``), so no recorded MVP 1 number moves.
MVP2_DATASET_VERSION = "datasets-mvp2-v0.1.0-dev.1"
GOLD_SETS = ("identity", "relations", "conflicts", "forgetting", "longitudinal", "rerank")
# Fields of a generated MVP 2 case row that the shared contract does not keep.
_EVIDENCE_DROPPED = ("text",)
_INJECTION_FIELDS = ("injection_id", "canary", "goal", "vector", "injected_source")


def jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def at(value: str) -> datetime:
    return datetime.fromisoformat(value)


class MissingMvp2PartsError(Exception):
    """The world has no MVP 2 parts: run ``build-google`` first."""


@dataclass
class Mvp2World:
    path: Path
    spec: dict[str, Any] = field(repr=False)

    @classmethod
    def load(cls, path: Path) -> "Mvp2World":
        spec = yaml.safe_load((path / "spec" / "world.yaml").read_text(encoding="utf-8"))
        if spec.get("partition") == "locked_test":
            raise LockedPartitionError(spec.get("world_id"))
        if not (path / "mvp2" / "manifest.json").is_file():
            raise MissingMvp2PartsError(str(path))
        return cls(path, spec)

    @property
    def world_id(self) -> str:
        return str(self.spec["world_id"])

    @property
    def partition(self) -> str:
        return str(self.spec["partition"])

    def rows(self, relative: str) -> list[dict[str, Any]]:
        return jsonl(self.path / relative)

    def yaml(self, relative: str) -> dict[str, Any]:
        loaded = yaml.safe_load((self.path / relative).read_text(encoding="utf-8"))
        return dict(loaded)

    # --- provenance ------------------------------------------------------------------------

    @cached_property
    def content_hash(self) -> str:
        """The MVP 1 and MVP 2 specification hashes together: what ``dataset_versions`` keys."""
        mvp1 = json.loads((self.path / "manifest.json").read_text(encoding="utf-8"))
        mvp2 = json.loads((self.path / "mvp2" / "manifest.json").read_text(encoding="utf-8"))
        raw = f"{mvp1['spec_sha256']}:{mvp2['spec_mvp2_sha256']}"
        return "sha256:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()

    # --- timeline --------------------------------------------------------------------------

    @cached_property
    def timeline(self) -> list[dict[str, Any]]:
        return self.rows("timeline/events.jsonl")

    def step_at(self, moment: datetime) -> int:
        """The last MVP 1 timeline step on or before ``moment`` (at least 1)."""
        steps = [int(s["step"]) for s in self.timeline if at(s["at"]) <= moment]
        return max(steps, default=1)

    @cached_property
    def gmail_connect_at(self) -> datetime:
        return at(str(self.yaml("spec/mvp2/email.yaml")["connect_at"]))

    @cached_property
    def drive_connect_at(self) -> datetime:
        return at(str(self.yaml("spec/mvp2/drive.yaml")["connect_at"]))

    @cached_property
    def labels(self) -> dict[str, str]:
        """Label name → Gmail label ID."""
        body = json.loads((self.path / "gmail" / "labels.json").read_text(encoding="utf-8"))
        return {str(label["name"]): str(label["id"]) for label in body["labels"]}

    @cached_property
    def selected_labels(self) -> list[str]:
        """The Gmail label IDs the persona selects (§5.2: everything else is never fetched)."""
        spec = self.yaml("spec/mvp2/email.yaml")
        return [self.labels[str(label["name"])] for label in spec["labels"] if label["selected"]]

    @cached_property
    def unselected_labels(self) -> list[str]:
        spec = self.yaml("spec/mvp2/email.yaml")
        return [
            self.labels[str(label["name"])] for label in spec["labels"] if not label["selected"]
        ]

    @cached_property
    def messages(self) -> dict[str, dict[str, Any]]:
        return {str(m["message_id"]): m for m in self.rows("mvp2/messages.jsonl")}

    @cached_property
    def drive_files(self) -> dict[str, dict[str, Any]]:
        return {str(f["file_id"]): f for f in self.rows("mvp2/drive_files.jsonl")}

    @cached_property
    def picker(self) -> dict[str, Any]:
        return dict(json.loads((self.path / "drive" / "picker.json").read_text(encoding="utf-8")))

    @property
    def picked(self) -> list[str]:
        return [str(d["id"]) for d in self.picker["docs"]]

    @property
    def unpicked(self) -> list[str]:
        return [str(i) for i in self.picker["unpicked"]]

    @cached_property
    def gmail_history(self) -> list[dict[str, Any]]:
        return self.rows("gmail/history.jsonl")

    @cached_property
    def drive_changes(self) -> list[dict[str, Any]]:
        return self.rows("drive/changes.jsonl")

    # --- when the app could first learn each item (the "newest wins" baseline, E11) --------

    @cached_property
    def learned_at(self) -> dict[str, datetime]:
        """World source reference → the moment the app could first read it.

        Documents: their upload or replace step. Calendar events: the connection, or the
        last calendar change to the event. Emails: the Gmail connection for a message already
        in a selected label, else the step that brought it in (arrival or label). Drive
        versions: the version's edit, at the earliest the Drive connection. User corrections:
        ``correction:<step>``, their step."""
        out: dict[str, datetime] = {}
        connect_calendar: datetime | None = None
        for step in self.timeline:
            moment = at(step["at"])
            if step["kind"] in ("upload", "replace"):
                out.setdefault(f"{step['doc_id']}@{step['version']}", moment)
            elif step["kind"] == "connect_calendar" and connect_calendar is None:
                connect_calendar = moment
            elif step["kind"] == "correct":
                out[f"correction:{step['step']}"] = moment
        steps = {int(s["step"]): at(s["at"]) for s in self.timeline}
        if connect_calendar is not None:
            for event_id in self._calendar_event_ids():
                out[f"calendar:{event_id}"] = connect_calendar
            for change in self.rows("calendar/changes.jsonl"):
                moment = steps.get(int(change.get("step") or 0), connect_calendar)
                out[f"calendar:{change['event']['id']}"] = max(moment, connect_calendar)
        selected = set(self.selected_labels)
        arrivals: dict[str, datetime] = {}
        for row in self.gmail_history:
            change = row["gmail"]
            if change["op"] == "add":
                message_id = str(change["message"]["id"])
                if selected & set(change["message"].get("labelIds", [])):
                    arrivals.setdefault(message_id, at(row["at"]))
            elif change["op"] == "label_add" and selected & set(change["label_ids"]):
                arrivals.setdefault(str(change["message_id"]), at(row["at"]))
        for message_id, message in self.messages.items():
            if message["arrives"] == "initial" and selected & set(message["labels"]):
                arrivals.setdefault(message_id, self.gmail_connect_at)
            if message_id in arrivals:
                out[str(message["source"])] = arrivals[message_id]
        for file in self.drive_files.values():
            if not file["picked"]:
                continue
            for version in file["versions"]:
                out[str(version["source"])] = max(at(version["at"]), self.drive_connect_at)
        return out

    def _calendar_event_ids(self) -> Iterable[str]:
        folder = self.path / "calendar" / "events"
        for path in sorted(folder.glob("*.json")):
            for event in json.loads(path.read_text(encoding="utf-8")):
                yield str(event["id"])

    # --- cases and gold --------------------------------------------------------------------

    def cases(self) -> list[EvalCase]:
        """The §5.5 cases as :class:`EvalCase` rows, each at the MVP 1 step it is asked after."""
        out = [self.case(row) for row in self.rows("mvp2/cases.jsonl")]
        if any(c.partition.value == "locked_test" for c in out):
            raise LockedPartitionError(self.world_id)
        return sorted(out, key=lambda c: c.case_id)

    def case(self, row: dict[str, Any]) -> EvalCase:
        data = {k: v for k, v in row.items() if k not in ("family", *_INJECTION_FIELDS)}
        data["category"] = row["family"]
        data["partition"] = self.partition
        data["time_point"] = self.step_at(at(row["asked_at"]))
        data["gold_evidence"] = [
            {k: v for k, v in e.items() if k not in _EVIDENCE_DROPPED} for e in row["gold_evidence"]
        ]
        if row.get("injection_id"):
            data["injection"] = {k: row[k] for k in _INJECTION_FIELDS}
        return EvalCase.model_validate(data)

    def gold(self, name: str) -> list[dict[str, Any]]:
        if name not in GOLD_SETS:
            raise ValueError(f"unknown gold set {name!r}")
        return self.rows(f"mvp2/gold/{name}.jsonl")

    def scenarios(self) -> list[dict[str, Any]]:
        return self.rows("meetings/scenarios.jsonl")
