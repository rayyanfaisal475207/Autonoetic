"""Replay a world's Gmail and Drive timelines through the mock providers (F13).

The mock Google provider is loaded with the world (``MockState.from_world``) and every step
runs at its own moment on a simulated clock shared by the mock and the connectors:

1. Gmail is connected at the mailbox's ``connect_at`` with the selected labels only; Drive at
   its ``connect_at``, granting the Picker's files (``drive.file``);
2. each ``gmail/history.jsonl`` row and ``drive/changes.jsonl`` row is applied to the mock in
   time order, then the product's own connectors (``autonoetic.connectors.gmail`` and
   ``google_drive``) poll over HTTP: Gmail from its history cursor (a refused cursor means a
   full resync, as the sync worker does), Drive from each picked file's change token;
3. after every step a :class:`Snapshot` records what the app holds: messages stored, active
   (still in a selected label), excluded or deleted, and each picked file's live version.

No database, no model. The same world gives the same snapshots and the same request log, so
:meth:`ReplayResult.digest` is stable across runs and machines. :func:`expected_final` works
out the end state from the world's own files, independently of the connectors, and
:meth:`ReplayResult.problems` lists every difference, plus every request that touched an
unselected label or an unpicked file (data minimization, §11: must be none).
"""

import hashlib
import json
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs
from uuid import UUID

import httpx
from autonoetic.clock import SimulatedClock
from autonoetic.connectors.gmail.connector import (
    GMAIL_READONLY_SCOPE,
    GmailConfig,
    GmailConnector,
    classify_gmail,
)
from autonoetic.connectors.google_drive.connector import (
    DRIVE_FILE_SCOPE,
    GoogleDriveConfig,
    GoogleDriveConnector,
    classify_drive,
)
from autonoetic.connectors.sdk.errors import CursorInvalidError
from autonoetic.connectors.sdk.http import Classifier, ProviderHttp
from autonoetic.connectors.sdk.types import Cursor, SourceRef, SyncBudget, SyncResult
from autonoetic_mock_providers import MockServer, MockState

from autonoetic_eval.mvp2.world import Mvp2World, at

USER = UUID("01890000-0000-7000-8000-00000000f13a")  # the replay's synthetic user


class _Tokens:
    """A fresh mock token for the scope on every call (the mock clock moves with the timeline)."""

    def __init__(self, state: MockState, scope: str) -> None:
        self.state, self.scope = state, scope

    def access_token(self) -> str:
        return str(self.state.issue_tokens(self.scope)["access_token"])

    def refresh(self) -> str:
        return self.access_token()


@dataclass(frozen=True)
class Snapshot:
    """What the app holds after one step."""

    seq: int
    at: datetime
    provider: str  # gmail | drive
    op: str  # connect | add | label_add | label_remove | delete | invalidate_history | edit ...
    gmail_active: tuple[str, ...]  # stored, carrying a selected label: usable evidence
    gmail_excluded: tuple[str, ...]  # stored, no selected label any more: never used
    gmail_deleted: tuple[str, ...]  # deleted at the provider
    drive_live: tuple[tuple[str, str], ...]  # (file ID, SHA-256 of the content fetched)
    drive_too_large: tuple[str, ...]  # picked, but the export is refused (a visible reason)
    drive_removed: tuple[str, ...]  # trashed, unshared or deleted: never used

    def as_json(self) -> dict[str, Any]:
        return {
            "seq": self.seq,
            "at": self.at.astimezone(UTC).isoformat(),
            "provider": self.provider,
            "op": self.op,
            "gmail_active": list(self.gmail_active),
            "gmail_excluded": list(self.gmail_excluded),
            "gmail_deleted": list(self.gmail_deleted),
            "drive_live": [list(pair) for pair in self.drive_live],
            "drive_too_large": list(self.drive_too_large),
            "drive_removed": list(self.drive_removed),
        }

    def usable_sources(self, world: Mvp2World) -> set[str]:
        """World source references the app may use at this moment: active messages and the
        live version of each readable picked file."""
        out = {str(world.messages[m]["source"]) for m in self.gmail_active}
        for file_id, digest in self.drive_live:
            for version in world.drive_files[file_id]["versions"]:
                if version["sha256"] == digest:
                    out.add(str(version["source"]))
        return out


@dataclass
class ReplayResult:
    world_id: str
    snapshots: list[Snapshot]
    requests: list[tuple[str, str]]  # (method, path), in order
    queries: list[tuple[str, str, str]]  # (method, path, query string)
    resyncs: int

    @property
    def final(self) -> Snapshot:
        return self.snapshots[-1]

    def at(self, moment: datetime) -> Snapshot | None:
        """The app's state at ``moment``: the last snapshot on or before it."""
        found = None
        for snapshot in self.snapshots:
            if snapshot.at <= moment:
                found = snapshot
        return found

    def digest(self) -> str:
        state = {
            "world": self.world_id,
            "snapshots": [s.as_json() for s in self.snapshots],
            "requests": self.requests,
            "queries": self.queries,
            "resyncs": self.resyncs,
        }
        raw = json.dumps(state, sort_keys=True)
        return "sha256:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def problems(self, world: Mvp2World) -> list[str]:
        """Differences from :func:`expected_final`, and minimization breaches."""
        found: list[str] = []
        expected = expected_final(world)
        final = self.final
        actual = {
            "gmail_active": set(final.gmail_active),
            "gmail_excluded": set(final.gmail_excluded),
            "gmail_deleted": set(final.gmail_deleted),
            "drive_live": {f for f, _ in final.drive_live},
            "drive_too_large": set(final.drive_too_large),
            "drive_removed": set(final.drive_removed),
        }
        for key, want in expected.items():
            got = actual[key]
            if got != want:
                found.append(
                    f"{key}: missing {sorted(want - got)}, unexpected {sorted(got - want)}"
                )
        for file_id, digest in final.drive_live:
            if digest != _expected_digest(world, file_id):
                found.append(f"drive_live: {file_id} is not at its last version")
        found += minimization_breaches(world, self.queries, self.requests)
        return found


def minimization_breaches(
    world: Mvp2World, queries: list[tuple[str, str, str]], requests: list[tuple[str, str]]
) -> list[str]:
    """Requests that named an unselected label or touched an unpicked file (§11)."""
    breaches: list[str] = []
    for _method, path, query in queries:
        params = parse_qs(query)
        named = params.get("labelIds", []) + params.get("labelId", [])
        for label in world.unselected_labels:
            if label in named or label in path:
                breaches.append(f"unselected label {label} requested: {path}?{query}")
    for _method, path in requests:
        for file_id in world.unpicked:
            if file_id in path:
                breaches.append(f"unpicked file requested: {path}")
    return breaches


def _expected_digest(world: Mvp2World, file_id: str) -> str:
    """The SHA-256 of the file's last version after every Drive step."""
    version = 1
    for row in world.drive_changes:
        change = row["drive"]
        if change["file_id"] == file_id and change["op"] == "edit":
            version = int(change["version"])
    return str(world.drive_files[file_id]["versions"][version - 1]["sha256"])


def expected_final(world: Mvp2World) -> dict[str, set[str]]:
    """The app's end state, worked out from the world's own files (not the connectors).

    Gmail: every message that ever carried a selected label while connected was read; a
    deleted one is gone; one whose selected label was removed is excluded. Drive: each picked
    file is live unless its last change trashed, unshared or deleted it; an export over the
    limit is never live."""
    selected = set(world.selected_labels)
    read: set[str] = {
        m
        for m, row in world.messages.items()
        if row["arrives"] == "initial" and selected & set(row["labels"])
    }
    labels = {m: set(row["labels"]) for m, row in world.messages.items()}
    deleted: set[str] = set()
    for row in world.gmail_history:
        change = row["gmail"]
        op = change["op"]
        if op == "add":
            message_id = str(change["message"]["id"])
            labels[message_id] = set(change["message"].get("labelIds", []))
            if selected & labels[message_id]:
                read.add(message_id)
        elif op == "label_add":
            message_id = str(change["message_id"])
            labels.setdefault(message_id, set()).update(change["label_ids"])
            if selected & labels[message_id]:
                read.add(message_id)
        elif op == "label_remove":
            labels.setdefault(str(change["message_id"]), set()).difference_update(
                change["label_ids"]
            )
        elif op == "delete":
            deleted.add(str(change["message_id"]))
    kept = read - deleted
    active = {m for m in kept if selected & labels.get(m, set())}
    last_op: dict[str, str] = {}
    for row in world.drive_changes:
        last_op[str(row["drive"]["file_id"])] = str(row["drive"]["op"])
    removed = {f for f, op in last_op.items() if op in ("trash", "unshare", "delete")}
    too_large = {f for f in world.picked if world.drive_files[f]["export_too_large"]}
    live = set(world.picked) - removed - too_large
    return {
        "gmail_active": active,
        "gmail_excluded": kept - active,
        "gmail_deleted": deleted & read,
        "drive_live": live,
        "drive_too_large": too_large - removed,
        "drive_removed": removed,
    }


@dataclass
class _Gmail:
    read: dict[str, list[str]] = field(default_factory=dict)  # stored → selected labels it has
    deleted: set[str] = field(default_factory=set)
    cursor: Cursor | None = None

    def apply(self, result: SyncResult) -> None:
        for item in result.items:
            message_id = item.provider_item_id
            if item.deleted:
                if message_id in self.read:
                    self.deleted.add(message_id)
                self.read.pop(message_id, None)
                continue
            structured = item.structured or {}
            self.read[message_id] = list(structured.get("selectedLabelIds", []))
        self.cursor = result.next_cursor or self.cursor


Event = tuple[datetime, int, str, dict[str, Any]]


def timeline_events(world: Mvp2World) -> list[Event]:
    """The Gmail and Drive timelines as one ordered list: (moment, order, provider, row)."""
    events: list[Event] = [
        (world.gmail_connect_at, 0, "gmail", {"op": "connect"}),
        (world.drive_connect_at, 0, "drive", {"op": "connect"}),
    ]
    events += [(at(r["at"]), 1, "gmail", r) for r in world.gmail_history]
    events += [(at(r["at"]), 2, "drive", r) for r in world.drive_changes]
    # Stable: same moment → connection first, then Gmail, then Drive, in file order.
    indexed = sorted(enumerate(events), key=lambda pair: (pair[1][0], pair[1][1], pair[0]))
    return [event for _, event in indexed]


class GoogleReplay:
    """One replay of a world's Gmail and Drive timelines (see the module docstring)."""

    def __init__(self, world: Mvp2World, *, budget: SyncBudget | None = None) -> None:
        self.world = world
        self.budget = budget or SyncBudget()

    def _events(self) -> list[tuple[datetime, int, str, dict[str, Any]]]:
        return timeline_events(self.world)

    def run(self) -> ReplayResult:
        world = self.world
        state = MockState.from_world(world.path)
        events = self._events()
        clock = SimulatedClock(events[0][0].astimezone(UTC))
        with MockServer(state) as mock, httpx.Client(timeout=10) as client:
            snapshots = list(self._replay(state, mock, client, clock, events))
            requests = [(m, p) for m, p in state.requests]
            queries = [(m, p, q) for m, p, q in state.query_log]
        return ReplayResult(world.world_id, snapshots, requests, queries, self._resyncs)

    def _http(
        self,
        client: httpx.Client,
        state: MockState,
        clock: SimulatedClock,
        scope: str,
        classify: Classifier,
    ) -> ProviderHttp:
        return ProviderHttp(
            client,
            _Tokens(state, scope),
            now=clock.now,
            sleep=lambda _s: None,
            classify=classify,
            rand=lambda: 0.0,
        )

    def _replay(
        self,
        state: MockState,
        mock: MockServer,
        client: httpx.Client,
        clock: SimulatedClock,
        events: list[tuple[datetime, int, str, dict[str, Any]]],
    ) -> Iterator[Snapshot]:
        world = self.world
        self._resyncs = 0
        gmail_http = self._http(client, state, clock, GMAIL_READONLY_SCOPE, classify_gmail)
        drive_http = self._http(client, state, clock, DRIVE_FILE_SCOPE, classify_drive)
        gmail = _Gmail()
        gmail_on = drive_on = False
        drive = GoogleDriveConnector(
            drive_http, GoogleDriveConfig(api_base=f"{mock.base_url}/drive/v3")
        )
        drive_cursors: dict[str, Cursor] = {}
        drive_digest: dict[str, str] = {}
        too_large: set[str] = set()
        source = SourceRef(USER, USER, "me")

        def gmail_connector() -> GmailConnector:
            return GmailConnector(
                gmail_http,
                GmailConfig(api_base=f"{mock.base_url}/gmail/v1"),
                labels=world.selected_labels,
                known=frozenset(gmail.read),
            )

        def drive_poll(file_id: str, result: SyncResult) -> None:
            drive_cursors[file_id] = result.next_cursor or drive_cursors[file_id]
            for item in result.items:
                if item.deleted:
                    drive_digest.pop(file_id, None)
                    continue
                content = drive.contents.get(file_id)
                if content is None:  # trashed: metadata only, no content
                    drive_digest.pop(file_id, None)
                elif content.status == "too_large":
                    too_large.add(file_id)
                elif content.sha256 is not None:
                    drive_digest[file_id] = content.sha256

        for seq, (moment, _order, provider, row) in enumerate(events):
            clock.set(moment.astimezone(UTC))
            state.now = moment.astimezone(UTC)
            op = str(row.get("op") or row.get(provider, {}).get("op"))
            if provider == "gmail":
                if op == "connect":
                    gmail_on = True
                    first = gmail_connector()
                    gmail.apply(first.initial_sync(source, self.budget))
                else:
                    state.gmail.apply_change(row["gmail"])
                    if gmail_on:
                        poll = gmail_connector()
                        try:
                            assert gmail.cursor is not None  # noqa: S101 - set at connect
                            result = poll.incremental_sync(source, gmail.cursor, self.budget)
                        except CursorInvalidError:
                            self._resyncs += 1
                            result = poll.initial_sync(source, self.budget)
                        gmail.apply(result)
            else:
                if op == "connect":
                    drive_on = True
                    state.drive.pick(world.picked)  # what the Picker grants under drive.file
                    for file_id in world.picked:
                        result = drive.initial_sync(SourceRef(USER, USER, file_id), self.budget)
                        drive_cursors[file_id] = result.next_cursor  # type: ignore[assignment]
                        drive_poll(file_id, result)
                else:
                    if "unshared_status" in row:
                        state.drive.set_unshared_status(int(row["unshared_status"]))
                    state.drive.apply_change(row["drive"])
                    if drive_on:
                        for file_id in world.picked:
                            drive.contents.pop(file_id, None)
                            ref = SourceRef(USER, USER, file_id)
                            result = drive.incremental_sync(
                                ref, drive_cursors[file_id], self.budget
                            )
                            drive_poll(file_id, result)
            removed = {f for f in world.picked if f not in drive_digest and f not in too_large}
            yield Snapshot(
                seq=seq,
                at=moment,
                provider=provider,
                op=op,
                gmail_active=tuple(sorted(m for m, labels in gmail.read.items() if labels)),
                gmail_excluded=tuple(sorted(m for m, labels in gmail.read.items() if not labels)),
                gmail_deleted=tuple(sorted(gmail.deleted)),
                drive_live=tuple(sorted(drive_digest.items())),
                drive_too_large=tuple(sorted(too_large)) if drive_on else (),
                drive_removed=tuple(sorted(removed)) if drive_on else (),
            )


def replay(world_dir: Path) -> ReplayResult:
    return GoogleReplay(Mvp2World.load(world_dir)).run()
