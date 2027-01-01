"""``autonoetic-admin backfill`` argument handling (MVP2 3). The backfills themselves run
against real stores in ``tests/integration/test_graph_reconciliation.py``."""

from typing import Any
from uuid import uuid4

import pytest

from autonoetic import admin
from autonoetic.config import Settings


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, Any]]:
    seen: list[tuple[str, Any]] = []
    monkeypatch.setattr(admin, "get_settings", lambda: Settings())

    def neo4j(settings: Settings, users: list[Any], echo: Any) -> int:
        seen.append(("neo4j", users))
        return 0

    def chroma(
        settings: Settings, users: list[Any], reembed: bool, echo: Any, every_user: Any
    ) -> int:
        assert callable(every_user)  # the switch checks every user, not only those named
        seen.append(("chroma", (users, reembed)))
        return 0

    monkeypatch.setattr(admin, "_backfill_neo4j", neo4j)
    monkeypatch.setattr(admin, "_backfill_chroma", chroma)
    return seen


def test_reembed_goes_to_the_chroma_backfill(calls: list[tuple[str, Any]]) -> None:
    user = uuid4()
    assert admin.run(["backfill", "--store", "chroma", "--reembed", "--user", str(user)]) == 0
    assert calls == [("chroma", ([user], True))]


def test_neo4j_backfill_for_named_users(calls: list[tuple[str, Any]]) -> None:
    a, b = uuid4(), uuid4()
    assert admin.run(["backfill", "--store", "neo4j", "--user", str(a), "--user", str(b)]) == 0
    assert calls == [("neo4j", [a, b])]


def test_reembed_is_for_chroma_only(calls: list[tuple[str, Any]]) -> None:
    with pytest.raises(SystemExit) as stopped:
        admin.run(["backfill", "--store", "neo4j", "--reembed", "--user", str(uuid4())])
    assert stopped.value.code == 2 and calls == []


def test_without_named_users_every_listed_user_is_backfilled(
    calls: list[tuple[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    a, b = uuid4(), uuid4()

    class Directory:
        def user_ids(self) -> list[Any]:
            return [a, b]

    def directory(settings: Settings) -> Directory:
        return Directory()

    monkeypatch.setattr("autonoetic.projection.nightly.user_directory_from", directory)
    assert admin.run(["backfill", "--store", "neo4j"]) == 0
    assert calls == [("neo4j", [a, b])]
