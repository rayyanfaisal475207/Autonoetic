"""F12 end to end on DEV-02, the demonstration world: render it, load it into the mock
providers, and run the real connectors' sync over HTTP through the world's timeline."""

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
from autonoetic.connectors.gmail.connector import (
    GMAIL_READONLY_SCOPE,
    GmailConfig,
    GmailConnector,
    classify_gmail,
)
from autonoetic.connectors.sdk.errors import CursorInvalidError
from autonoetic.connectors.sdk.http import Classifier, ProviderHttp
from autonoetic.connectors.sdk.types import Cursor, SourceRef, SyncBudget, SyncResult
from autonoetic.email import from_gmail
from autonoetic_mock_providers import MockServer, MockState

from autonoetic_worldgen.build import build_world
from autonoetic_worldgen.google_build import build_google

DATASETS = Path(__file__).resolve().parents[3] / "datasets"
USER = UUID("01890000-0000-7000-8000-0000000000e2")


def jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


@pytest.fixture(scope="module")
def world(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("e2e") / "dev-02"
    shutil.copytree(DATASETS / "worlds" / "dev-02" / "spec", path / "spec")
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
    selected = labels["Autonoetic"]
    messages = {m["message_id"]: m for m in jsonl(world / "mvp2" / "messages.jsonl")}
    steps = jsonl(world / "gmail" / "history.jsonl")
    spec = yaml.safe_load((world / "spec" / "mvp2" / "email.yaml").read_text("utf-8"))
    state.now = at(str(spec["connect_at"]))  # Hannah connects Gmail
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
    assert {messages[m]["thread"] for m in gained} == {"james-client-it"}
    newsletters = {i for i, m in messages.items() if m["thread_type"] == "newsletter"}
    assert not newsletters & set(store.read)
    # Every list and history call named the selected label, never the unselected one.
    for _method, path, query in state.query_log:
        params = parse_qs(query)
        if path.endswith(("/messages", "/history")):
            assert params.get("labelIds", params.get("labelId")) == [selected], query
        assert labels["Newsletters"] not in query
    # What the connector keeps parses to the same body the evidence offsets point into.
    evidence = jsonl(world / "mvp2" / "evidence.jsonl")
    for row in evidence:
        if row["item_id"] in store.read:
            body = from_gmail(store.read[row["item_id"]]).body
            assert body[row["char_start"] : row["char_end"]] == row["quote"]
