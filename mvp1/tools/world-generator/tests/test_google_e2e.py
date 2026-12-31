"""F12 end to end on DEV-02 (the demonstration world), DEV-01 and VAL-01: render each world, load
it into the mock providers, and run the real connectors' sync over HTTP through the world's
timeline.
The expectations come from each world's own spec/mvp2 input, and for Google Tasks (MVP3 M3-02)
from its spec/mvp3 input."""

import json
import shutil
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs
from uuid import UUID

import httpx
import pytest
import yaml
from autonoetic.connectors.github.app_auth import InstallationTokens, load_private_key
from autonoetic.connectors.github.connector import GitHubConfig, GitHubConnector, classify_github
from autonoetic.connectors.gmail.connector import (
    GMAIL_READONLY_SCOPE,
    GmailConfig,
    GmailConnector,
    classify_gmail,
)
from autonoetic.connectors.google_contacts.connector import (
    CONTACTS_READONLY_SCOPE,
    CONTAINER_ID,
    PERSON_FIELDS,
    GoogleContactsConfig,
    GoogleContactsConnector,
    classify_people,
)
from autonoetic.connectors.google_drive.connector import (
    DRIVE_FILE_SCOPE,
    GoogleDriveConfig,
    GoogleDriveConnector,
    classify_drive,
)
from autonoetic.connectors.google_tasks.connector import (
    TASKS_READONLY_SCOPE,
    GoogleTasksConfig,
    GoogleTasksConnector,
    classify_tasks,
)
from autonoetic.connectors.sdk.errors import (
    CursorInvalidError,
    NotFoundProviderError,
    PermissionProviderError,
)
from autonoetic.connectors.sdk.http import Classifier, ProviderHttp
from autonoetic.connectors.sdk.types import Cursor, SourceRef, SyncBudget, SyncResult
from autonoetic.contacts.normalize import ContactFields, from_structured, minimize_person
from autonoetic.email import from_gmail
from autonoetic.github.normalize import RepoFormatError, minimize
from autonoetic.tasks.normalize import normalize_task
from autonoetic_mock_providers import MockServer, MockState

from autonoetic_worldgen.build import build_world
from autonoetic_worldgen.google_build import build_google
from autonoetic_worldgen.mvp3_build import build_mvp3

DATASETS = Path(__file__).resolve().parents[3] / "datasets"
WORLDS = ("dev-02", "dev-01", "val-01", "dev-03", "val-02", "val-03", "val-04")
# VAL-03 and VAL-04 are held out while MVP 3 modules are built: Tasks, Contacts and GitHub run
# on the others.
TASKS_WORLDS = ("dev-02", "dev-01", "val-01", "dev-03", "val-02")
USER = UUID("01890000-0000-7000-8000-0000000000e2")


def jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


@pytest.fixture(scope="module", params=WORLDS)
def world(request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("e2e") / request.param
    shutil.copytree(DATASETS / "worlds" / request.param / "spec", path / "spec")
    build_world(path)
    build_google(path)
    return path


@pytest.fixture
def mock(world: Path) -> Iterator[MockServer]:
    with MockServer(MockState.from_world(world)) as server:
        yield server


class Tokens:
    """A fresh mock token for the scope on every call (the mock clock moves with the timeline)."""

    def __init__(self, state: MockState, scope: str) -> None:
        self.state, self.scope = state, scope

    def access_token(self) -> str:
        return str(self.state.issue_tokens(self.scope)["access_token"])

    def refresh(self) -> str:
        return self.access_token()


def provider_http(
    client: httpx.Client, state: MockState, scope: str, classify: Classifier
) -> ProviderHttp:
    return ProviderHttp(
        client,
        Tokens(state, scope),
        now=lambda: state.now,
        sleep=lambda _s: None,
        classify=classify,
        rand=lambda: 0.0,
    )


def at(value: str) -> datetime:
    return datetime.fromisoformat(value).astimezone(UTC)


@dataclass
class Store:
    """What the Gmail sink would keep: content read, labels, exclusions and deletions."""

    read: dict[str, dict[str, Any]] = field(default_factory=dict)  # id -> the kept message
    selected: dict[str, list[str]] = field(default_factory=dict)
    deleted: set[str] = field(default_factory=set)

    def apply(self, connector: GmailConnector, result: SyncResult) -> None:
        for item in result.items:
            message_id = item.provider_item_id
            structured = item.structured or {}
            if item.deleted:
                self.deleted.add(message_id)
                self.read.pop(message_id, None)
                continue
            if structured.get("content"):
                self.read[message_id] = json.loads(connector.messages[message_id].document)
            self.selected[message_id] = list(structured.get("selectedLabelIds", []))

    @property
    def excluded(self) -> set[str]:
        return {m for m in self.read if not self.selected.get(m)}


def test_gmail_connector_syncs_the_world_mailbox(world: Path, mock: MockServer) -> None:
    state = mock.state
    labels = {
        label["name"]: label["id"]
        for label in json.loads((world / "gmail" / "labels.json").read_text("utf-8"))["labels"]
    }
    messages = {m["message_id"]: m for m in jsonl(world / "mvp2" / "messages.jsonl")}
    steps = jsonl(world / "gmail" / "history.jsonl")
    spec = yaml.safe_load((world / "spec" / "mvp2" / "email.yaml").read_text("utf-8"))
    unselected = {labels[label["name"]] for label in spec["labels"] if not label["selected"]}
    (chosen,) = [label["name"] for label in spec["labels"] if label["selected"]]
    selected = labels[chosen]  # "Autonoetic" is the recommended name, not the only one
    state.now = at(str(spec["connect_at"]))  # the persona connects Gmail
    source = SourceRef(USER, USER, "me")
    store = Store()
    resyncs = 0

    with httpx.Client(timeout=10) as client:
        http = provider_http(client, state, GMAIL_READONLY_SCOPE, classify_gmail)

        def connector() -> GmailConnector:
            return GmailConnector(
                http,
                GmailConfig(api_base=f"{mock.base_url}/gmail/v1"),
                labels=[selected],
                known=frozenset(store.read) | frozenset(store.selected),
            )

        first = connector()
        result = first.initial_sync(source, SyncBudget())
        store.apply(first, result)
        cursor: Cursor | None = result.next_cursor
        initial = {
            i for i, m in messages.items() if m["arrives"] == "initial" and selected in m["labels"]
        }
        assert set(store.read) == initial

        for step in steps:  # poll after every mailbox change
            state.now = at(step["at"])
            state.gmail.apply_change(step["gmail"])
            poll = connector()
            assert cursor is not None
            try:
                result = poll.incremental_sync(source, cursor, SyncBudget())
            except CursorInvalidError:
                resyncs += 1
                result = poll.initial_sync(source, SyncBudget())
            store.apply(poll, result)
            cursor = result.next_cursor or cursor

    # Everything that ever carried the selected label was read; nothing else ever was.
    gained = {
        s["gmail"]["message_id"]
        for s in steps
        if s["gmail"]["op"] == "label_add" and selected in s["gmail"]["label_ids"]
    }
    wanted = {i for i, m in messages.items() if selected in m["labels"]} | gained
    deleted = {s["gmail"]["message_id"] for s in steps if s["gmail"]["op"] == "delete"}
    removed = {
        s["gmail"]["message_id"]
        for s in steps
        if s["gmail"]["op"] == "label_remove" and selected in s["gmail"]["label_ids"]
    }
    assert set(store.read) == wanted - deleted
    assert store.deleted == deleted
    assert store.excluded == removed
    assert gained and removed and deleted and resyncs == 1
    assert {messages[m]["thread"] for m in gained} == {
        e["thread"] for e in spec["events"] if e["op"] == "label_add"
    }
    newsletters = {i for i, m in messages.items() if m["thread_type"] == "newsletter"}
    assert not newsletters & set(store.read)
    # Every list and history call named the selected label, never the unselected one.
    for _method, path, query in state.query_log:
        params = parse_qs(query)
        if path.endswith(("/messages", "/history")):
            assert params.get("labelIds", params.get("labelId")) == [selected], query
        assert not any(label in query for label in unselected)
    # What the connector keeps parses to the same body the evidence offsets point into.
    evidence = jsonl(world / "mvp2" / "evidence.jsonl")
    for row in evidence:
        if row["item_id"] in store.read:
            body = from_gmail(store.read[row["item_id"]]).body
            assert body[row["char_start"] : row["char_end"]] == row["quote"]


def test_drive_connector_syncs_the_picked_files(world: Path, mock: MockServer) -> None:
    state = mock.state
    spec = yaml.safe_load((world / "spec" / "mvp2" / "drive.yaml").read_text("utf-8"))
    state.now = at(str(spec["connect_at"]))  # the persona connects Drive and picks files
    index = {f["file_id"]: f for f in jsonl(world / "mvp2" / "drive_files.jsonl")}
    by_key = {f["key"]: i for i, f in index.items()}
    pick = json.loads((world / "drive" / "picker.json").read_text("utf-8"))
    picked = [d["id"] for d in pick["docs"]]
    state.drive.pick(picked)  # what the Picker grants under drive.file
    steps = jsonl(world / "drive" / "changes.jsonl")

    def content(file_id: str, version: int) -> bytes:
        return (world / index[file_id]["versions"][version - 1]["content"]).read_bytes()

    with httpx.Client(timeout=10) as client:
        http = provider_http(client, state, DRIVE_FILE_SCOPE, classify_drive)
        connector = GoogleDriveConnector(
            http, GoogleDriveConfig(api_base=f"{mock.base_url}/drive/v3")
        )
        sources = {i: SourceRef(USER, USER, i) for i in picked}  # each picked file is a source
        cursors: dict[str, Cursor] = {}
        for file_id, source in sources.items():
            result = connector.initial_sync(source, SyncBudget())
            assert result.next_cursor is not None and len(result.items) == 1
            cursors[file_id] = result.next_cursor
            fetched = connector.contents[file_id]
            if index[file_id]["export_too_large"]:
                assert (fetched.status, fetched.reason) == ("too_large", "export_over_10mb")
            else:
                assert fetched.status == "fetched" and fetched.data == content(file_id, 1)
        for file_id in pick["unpicked"]:  # under drive.file they don't exist for the app
            with pytest.raises(NotFoundProviderError):
                connector.initial_sync(SourceRef(USER, USER, file_id), SyncBudget())

        seen: dict[str, list[tuple[str, int]]] = {}
        for step in steps:  # poll every picked file after every Drive change
            state.now = at(step["at"])
            if "unshared_status" in step:
                state.drive.set_unshared_status(step["unshared_status"])
            state.drive.apply_change(step["drive"])
            for file_id, source in sources.items():
                connector.contents.pop(file_id, None)
                result = connector.incremental_sync(source, cursors[file_id], SyncBudget())
                assert result.next_cursor is not None
                cursors[file_id] = result.next_cursor
                for item in result.items:
                    kind = "deleted" if item.deleted else "fetched"
                    seen.setdefault(file_id, []).append((kind, step["seq"]))
                    if not item.deleted:
                        version = step["drive"].get("version", state.drive.current[file_id])
                        assert connector.contents[file_id].data == content(file_id, version)

        unshared = by_key[next(e["file"] for e in spec["events"] if e.get("status") == 403)]
        with pytest.raises(PermissionProviderError):  # the owner unshared it: 403 from now on
            connector.initial_sync(sources[unshared], SyncBudget())

    # Each change reaches exactly its own file: an edit or a restore is fetched again, a trash
    # or an unshare removes it. No other file sees anything.
    expected: dict[str, list[tuple[str, int]]] = {}
    for step in steps:
        kind = "deleted" if step["drive"]["op"] in ("trash", "unshare", "delete") else "fetched"
        expected.setdefault(step["drive"]["file_id"], []).append((kind, step["seq"]))
    assert seen == expected
    ops = {s["drive"]["op"] for s in steps}
    assert {"edit", "trash", "restore", "unshare"} <= ops
    assert unshared in connector.removed
    # The only requests ever made for an unpicked file are the probes above (each a 404).
    for file_id in pick["unpicked"]:
        assert [p for _, p in state.requests if file_id in p] == [f"/drive/v3/files/{file_id}"]


@pytest.fixture(scope="module", params=TASKS_WORLDS)
def tasks_world(request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("e2e-tasks") / request.param
    shutil.copytree(DATASETS / "worlds" / request.param / "spec", path / "spec")
    build_world(path)
    build_google(path)
    build_mvp3(path)
    return path


def _task_state(raw: dict[str, Any]) -> tuple[str, str | None]:
    """What the canonical task should say: its status and its due date (a date, never a time)."""
    fields = normalize_task(raw)
    return fields.status.value, fields.due_date.isoformat() if fields.due_date else None


def test_tasks_connector_syncs_the_selected_lists(tasks_world: Path) -> None:
    world = tasks_world
    selection = json.loads((world / "tasks" / "selection.json").read_text("utf-8"))
    listing = json.loads((world / "tasks" / "tasklists.json").read_text("utf-8"))["items"]
    selected = list(selection["selected"])
    unselected = [entry["id"] for entry in listing if entry["id"] not in selected]
    assert selected
    steps = jsonl(world / "tasks" / "changes.jsonl")
    # The expected end state, from the world's own files: the tasks at connection, then each
    # change in order.
    expected: dict[str, dict[str, dict[str, Any]]] = {list_id: {} for list_id in selected}
    for list_id in selected:
        path = world / "tasks" / "tasks" / f"{list_id}.json"
        if path.exists():
            for raw in json.loads(path.read_text("utf-8")).get("items", []):
                expected[list_id][raw["id"]] = raw
    for step in steps:
        if step["container"] in expected:
            expected[step["container"]][step["item_id"]] = step["resource"]

    with MockServer(MockState.from_world(world)) as mock, httpx.Client(timeout=10) as client:
        state = mock.state
        state.now = at(str(selection["connected_at"]))  # the persona connects Tasks
        http = provider_http(client, state, TASKS_READONLY_SCOPE, classify_tasks)
        connector = GoogleTasksConnector(
            http, GoogleTasksConfig(api_base=f"{mock.base_url}/tasks/v1")
        )
        assert {entry.list_id for entry in connector.list_task_lists()} == {
            entry["id"] for entry in listing
        }
        store: dict[str, dict[str, tuple[str, str | None]]] = {}
        cursors: dict[str, Cursor] = {}

        def apply(list_id: str, result: SyncResult) -> None:
            kept = store.setdefault(list_id, {})
            for item in result.items:
                if item.deleted:
                    if item.provider_item_id in kept:  # a task never seen is not stored
                        kept[item.provider_item_id] = ("cancelled", None)
                    continue
                kept[item.provider_item_id] = _task_state(dict(item.structured or {}))
            assert result.next_cursor is not None
            cursors[list_id] = result.next_cursor

        for list_id in selected:
            apply(list_id, connector.initial_sync(SourceRef(USER, USER, list_id), SyncBudget()))
        for step in steps:  # poll the list after each change at Google
            state.now = at(step["at"])
            state.tasks.apply_change(step)
            list_id = step["container"]
            if list_id not in cursors:
                continue
            source = SourceRef(USER, USER, list_id)
            try:
                result = connector.incremental_sync(source, cursors[list_id], SyncBudget())
            except CursorInvalidError:
                result = connector.initial_sync(source, SyncBudget())
            apply(list_id, result)
            assert step["item_id"] in {i.provider_item_id for i in result.items}

    for list_id, tasks in expected.items():
        want = {}
        for task_id, raw in tasks.items():
            if raw.get("deleted"):
                if task_id in store[list_id]:
                    want[task_id] = ("cancelled", None)
            else:
                want[task_id] = _task_state(raw)
        assert store[list_id] == want
    # The lists the user did not select are never read (REQ-4.6-01).
    assert not any(list_id in path for _, path in state.requests for list_id in unselected)
    ops = {step["op"] for step in steps}
    assert "complete" in ops


def test_contacts_connector_syncs_the_address_book(tasks_world: Path) -> None:
    """Every contact through the mock People API, each change polled with the sync token; a
    token that expired between polls (7 days) falls back to one full listing."""
    world = tasks_world
    selection = json.loads((world / "contacts" / "selection.json").read_text("utf-8"))
    initial = json.loads((world / "contacts" / "connections.json").read_text("utf-8"))
    steps = jsonl(world / "contacts" / "changes.jsonl")
    assert initial["connections"]
    # The expected end state, from the world's own files: the contacts at connection, then each
    # change in order. Only names, addresses and organization names are kept.
    latest: dict[str, dict[str, Any]] = {p["resourceName"]: p for p in initial["connections"]}
    for step in steps:
        latest[step["item_id"]] = step["resource"]

    with MockServer(MockState.from_world(world)) as mock, httpx.Client(timeout=10) as client:
        state = mock.state
        state.now = at(str(selection["connected_at"]))  # the persona connects Contacts
        http = provider_http(client, state, CONTACTS_READONLY_SCOPE, classify_people)
        connector = GoogleContactsConnector(
            http, GoogleContactsConfig(api_base=f"{mock.base_url}/v1")
        )
        source = SourceRef(USER, USER, CONTAINER_ID)
        store: dict[str, ContactFields] = {}

        def apply(result: SyncResult, *, full: bool) -> Cursor:
            assert result.complete and not result.item_failures
            seen = set()
            for item in result.items:
                seen.add(item.provider_item_id)
                if item.deleted:
                    store.pop(item.provider_item_id, None)
                    continue
                structured = dict(item.structured or {})
                assert set(structured) == {"names", "emails", "organizations"}
                store[item.provider_item_id] = from_structured(structured)
            if full:  # a contact missing from a complete listing is gone
                for gone in set(store) - seen:
                    del store[gone]
            assert result.next_cursor is not None
            return result.next_cursor

        cursor = apply(connector.initial_sync(source, SyncBudget()), full=True)
        for step in steps:  # poll after each change at Google
            state.now = at(step["at"])
            state.people.apply_change(step)
            try:
                result, full = connector.incremental_sync(source, cursor, SyncBudget()), False
            except CursorInvalidError:
                result, full = connector.initial_sync(source, SyncBudget()), True
            cursor = apply(result, full=full)
            if not full:
                assert step["item_id"] in {i.provider_item_id for i in result.items}

    want = {
        name: minimize_person(person)
        for name, person in latest.items()
        if not (person.get("metadata") or {}).get("deleted")
    }
    assert store == want
    # Every request asked for the three fields only (REQ-4.6-04).
    asked = [parse_qs(q) for _, path, q in state.query_log if path == "/v1/people/me/connections"]
    assert asked
    assert all(query["personFields"] == [PERSON_FIELDS] for query in asked)


KINDS = {"issue": "issue", "pull": "pull_request", "commit": "commit", "release": "release"}
FILES = {"issues.json": "issue", "pulls.json": "pull_request", "commits.json": "commit",
         "releases.json": "release"}  # fmt: skip


def _record(kind: str, raw: dict[str, Any]) -> tuple[str, str, str] | None:
    """What the GitHub record should say: its key, state and title; None when never read (a pull
    request listed among issues, a draft release)."""
    if kind == "issue" and "pull_request" in raw:
        return None
    try:
        item = minimize(kind, raw)
    except RepoFormatError:
        return None
    return item.provider_item_id, item.state, item.title


def test_github_connector_syncs_the_selected_repositories(tasks_world: Path) -> None:
    """MVP3 M3-04: every chosen repository through the mock GitHub App, each change read by the
    REST cursor (the poll or the reconciliation after a dropped delivery); the repository not
    chosen is never read, and nothing beyond the allow-list is kept."""
    world = tasks_world
    root = world / "github"
    selection = json.loads((root / "selection.json").read_text("utf-8"))
    installation = json.loads((root / "installation.json").read_text("utf-8"))
    steps = jsonl(root / "changes.jsonl")
    selected = list(selection["selected"])
    assert selected and steps
    # The expected end state, from the world's own files: the records at connection, then each
    # change in order.
    expected: dict[str, dict[str, tuple[str, str]]] = {repo: {} for repo in selected}
    for repo in selected:
        for name, kind in FILES.items():
            path = root / "repos" / repo / name
            for raw in json.loads(path.read_text("utf-8")) if path.exists() else []:
                found = _record(kind, raw)
                if found:
                    expected[repo][found[0]] = found[1:]
    for step in steps:
        found = _record(KINDS[step["kind"]], step["resource"])
        if step["container"] in expected and found:
            expected[step["container"]][found[0]] = found[1:]

    with MockServer(MockState.from_world(world)) as mock, httpx.Client(timeout=10) as client:
        state = mock.state
        state.now = at(str(selection["connected_at"]))  # the persona installs the App
        app = state.github
        api_base = f"{mock.base_url}/github/api"
        tokens = InstallationTokens(
            http=client,
            api_base=api_base,
            app_id=str(app.app_id),
            key=load_private_key(app.private_key_pem()),
            installation_id=int(installation["id"]),
            now=lambda: state.now,
        )
        http = ProviderHttp(
            client, tokens, now=lambda: state.now, sleep=lambda _s: None,
            classify=classify_github, rand=lambda: 0.0,
        )  # fmt: skip
        connector = GitHubConnector(http, GitHubConfig(api_base=api_base))
        listed = {s.provider_container_id for s in connector.list_selectable_sources()}
        assert set(selected) <= listed
        store: dict[str, dict[str, tuple[str, str]]] = {repo: {} for repo in selected}
        cursors: dict[str, Cursor] = {}

        def apply(repo: str, result: SyncResult) -> None:
            assert result.complete and not result.item_failures
            for item in result.items:
                structured = dict(item.structured or {})
                assert "patch" not in json.dumps(structured) and "files" not in structured
                store[repo][item.provider_item_id] = (structured["state"], structured["title"])
            assert result.next_cursor is not None
            cursors[repo] = result.next_cursor

        for repo in selected:
            apply(repo, connector.initial_sync(SourceRef(USER, USER, repo), SyncBudget()))
        for step in steps:  # each change at GitHub, then the next read by cursor
            state.now = at(step["at"])
            state.github.apply_change(step)
            repo = step["container"]
            if repo not in cursors:
                continue
            result = connector.reconcile_from(
                SourceRef(USER, USER, repo), cursors[repo], SyncBudget()
            )
            apply(repo, result)
            found = _record(KINDS[step["kind"]], step["resource"])
            if found:
                assert found[0] in {i.provider_item_id for i in result.items}

    assert store == expected
    # The repositories not chosen are never read (REQ-4.6-01).
    for repo in selection["not_selected"]:
        assert not any(f"/repos/{repo}" in path for _, path in state.requests)
    assert {KINDS[step["kind"]] for step in steps} >= {"issue", "pull_request", "commit"}
