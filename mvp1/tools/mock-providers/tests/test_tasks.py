"""The mock Google Tasks API v1 (MVP3 M3-02)."""

import base64
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

from autonoetic_mock_providers import SMOKE_WORLD, Fault, MockState, create_app

READONLY = "https://www.googleapis.com/auth/tasks.readonly"
MAIN, ERRANDS = "MDk3NTY0MzIxMHNtb2tlLW1haW4", "MDk3NTY0MzIxMHNtb2tlLWVycmFuZHM"
REPORT, CHAPTER, VIVA, CLEARED, DELETED = (
    "c21va2UtcmVwb3J0",
    "c21va2UtY2hhcHRlcg",
    "c21va2Utdml2YS1yb29t",
    "c21va2UtY2xlYXJlZA",
    "c21va2UtZGVsZXRlZA",
)
ALL = {"showCompleted": "true", "showHidden": "true", "showDeleted": "true", "maxResults": "100"}


@pytest.fixture
def state() -> MockState:
    return MockState.from_world(SMOKE_WORLD)


@pytest.fixture
def client(state: MockState) -> TestClient:
    return TestClient(create_app(state))


def headers(client: TestClient, scope: str = READONLY) -> dict[str, str]:
    verifier = "v" * 64
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    )
    redirect = client.get(
        "/o/oauth2/v2/auth",
        params={
            "client_id": "mock-client-id",
            "response_type": "code",
            "redirect_uri": "http://localhost/cb",
            "scope": scope,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        },
        follow_redirects=False,
    )
    code = parse_qs(urlparse(redirect.headers["location"]).query)["code"][0]
    tokens = client.post(
        "/token",
        data={
            "grant_type": "authorization_code",
            "client_id": "mock-client-id",
            "client_secret": "mock-client-secret",
            "code": code,
            "redirect_uri": "http://localhost/cb",
            "code_verifier": verifier,
        },
    ).json()
    return {"Authorization": f"Bearer {tokens['access_token']}"}


def listed(client: TestClient, auth: dict[str, str], **params: str) -> list[str]:
    body = client.get(f"/tasks/v1/lists/{MAIN}/tasks", params=params, headers=auth).json()
    return [t["id"] for t in body["items"]]


def test_lists_need_a_tasks_scope(client: TestClient) -> None:
    calendar = headers(client, "https://www.googleapis.com/auth/calendar.readonly")
    refused = client.get("/tasks/v1/users/@me/lists", headers=calendar)
    assert refused.status_code == 403
    assert refused.json()["error"]["errors"][0]["reason"] == "insufficientPermissions"
    assert client.get("/tasks/v1/users/@me/lists").status_code == 401
    body = client.get("/tasks/v1/users/@me/lists", headers=headers(client)).json()
    assert [entry["title"] for entry in body["items"]] == ["My Tasks", "Errands"]


def test_lists_page(client: TestClient) -> None:
    auth = headers(client)
    first = client.get("/tasks/v1/users/@me/lists", params={"maxResults": 1}, headers=auth).json()
    assert len(first["items"]) == 1 and first["nextPageToken"]
    rest = client.get(
        "/tasks/v1/users/@me/lists", params={"pageToken": first["nextPageToken"]}, headers=auth
    ).json()
    assert [e["id"] for e in rest["items"]] == [ERRANDS] and "nextPageToken" not in rest


def test_google_filters_completed_hidden_and_deleted(client: TestClient) -> None:
    auth = headers(client)
    assert set(listed(client, auth)) == {REPORT, CHAPTER, VIVA}  # Google's defaults
    assert set(listed(client, auth, showCompleted="false")) == {REPORT, CHAPTER}
    assert CLEARED in listed(client, auth, showHidden="true")
    assert set(listed(client, auth, **ALL)) == {REPORT, CHAPTER, VIVA, CLEARED, DELETED}


def test_page_size_is_capped_at_100_and_pages_follow(client: TestClient, state: MockState) -> None:
    auth = headers(client)
    for n in range(120):
        state.tasks.apply_change(
            {"op": "put", "list_id": ERRANDS, "task": {"id": f"t{n:03}", "title": f"Task {n}"}}
        )
    url = f"/tasks/v1/lists/{ERRANDS}/tasks"
    first = client.get(url, params={"maxResults": 500}, headers=auth).json()
    assert len(first["items"]) == 100 and first["nextPageToken"] == "100"
    second = client.get(url, params={"pageToken": "100", "maxResults": 500}, headers=auth).json()
    assert len(second["items"]) == 21 and "nextPageToken" not in second
    assert client.get(url, params={"maxResults": 0}, headers=auth).status_code == 400


def test_updated_min_is_an_inclusive_lower_bound(client: TestClient, state: MockState) -> None:
    state.now = datetime(2026, 1, 4, 8, tzinfo=UTC)
    auth = headers(client)
    assert listed(client, auth, updatedMin="2026-01-03T15:30:00.000Z", **ALL) == [VIVA]
    state.tasks.apply_change(
        {"op": "patch", "list_id": MAIN, "task_id": REPORT, "fields": {"notes": "Now with plots"}}
    )
    changed = listed(client, auth, updatedMin="2026-01-03T15:30:00.001Z", **ALL)
    assert changed == [REPORT]
    report = state.tasks.tasks[MAIN][REPORT]
    assert report["updated"] == "2026-01-04T08:00:00.000Z" and report["etag"]
    bad = client.get(
        f"/tasks/v1/lists/{MAIN}/tasks", params={"updatedMin": "yesterday"}, headers=auth
    )
    assert bad.status_code == 400


def test_a_stamped_change_is_always_later_than_the_last(state: MockState) -> None:
    state.now = datetime(2025, 1, 1, tzinfo=UTC)  # the clock is behind the fixture
    state.tasks.apply_change({"op": "delete", "list_id": MAIN, "task_id": VIVA})
    viva = state.tasks.tasks[MAIN][VIVA]
    assert viva["deleted"] is True and viva["updated"] == "2026-01-03T15:30:00.001Z"


def test_patch_with_null_removes_the_field(state: MockState) -> None:
    state.tasks.apply_change(
        {
            "op": "patch",
            "list_id": MAIN,
            "task_id": VIVA,
            "fields": {"status": "needsAction", "completed": None},
        }
    )
    assert "completed" not in state.tasks.tasks[MAIN][VIVA]


def test_refused_cursor_answers_400_or_410(client: TestClient, state: MockState) -> None:
    state.now = datetime(2026, 1, 10, tzinfo=UTC)
    auth = headers(client)
    response = client.post("/_admin/tasks/invalidate-cursors")
    assert response.json()["cursor_floor"].startswith("2026-01-10")
    url = f"/tasks/v1/lists/{MAIN}/tasks"
    old = {"updatedMin": "2026-01-01T00:00:00.000Z"}
    assert client.get(url, params=old, headers=auth).status_code == 400
    assert client.post("/_admin/tasks/cursor-status", json={"status": 410}).status_code == 200
    assert client.get(url, params=old, headers=auth).status_code == 410
    assert client.post("/_admin/tasks/cursor-status", json={"status": 500}).status_code == 400
    # A full listing (no updatedMin) and a newer cursor still work.
    assert client.get(url, headers=auth).status_code == 200
    new = {"updatedMin": "2026-01-10T00:00:00.000Z"}
    assert client.get(url, params=new, headers=auth).status_code == 200


def test_deleted_list_and_unknown_list_are_404(client: TestClient, state: MockState) -> None:
    auth = headers(client)
    assert client.get("/tasks/v1/lists/nope/tasks", headers=auth).status_code == 404
    client.post("/_admin/changes", json=[{"tasks": {"op": "delete_list", "list_id": MAIN}}])
    assert client.get(f"/tasks/v1/lists/{MAIN}/tasks", headers=auth).status_code == 404
    lists = client.get("/tasks/v1/users/@me/lists", headers=auth).json()["items"]
    assert [e["id"] for e in lists] == [ERRANDS]


def test_purge_removes_the_task_without_a_trace(client: TestClient, state: MockState) -> None:
    auth = headers(client)
    state.tasks.apply_change({"op": "purge", "list_id": MAIN, "task_id": DELETED})
    assert DELETED not in listed(client, auth, **ALL)


def test_content_and_transport_faults(client: TestClient, state: MockState) -> None:
    auth = headers(client)
    path = f"/tasks/v1/lists/{MAIN}/tasks$"
    state.faults.append(Fault(kind="duplicate", path=path))
    ids = listed(client, auth)
    assert len(ids) == len(set(ids)) + 1
    state.faults.append(Fault(kind="malformed_item", path=path))
    body = client.get(f"/tasks/v1/lists/{MAIN}/tasks", headers=auth).json()
    assert "id" not in body["items"][0]
    state.faults.append(Fault(kind="rate_limit_429", path=path, retry_after_s=3))
    limited = client.get(f"/tasks/v1/lists/{MAIN}/tasks", headers=auth)
    assert limited.status_code == 429 and limited.headers["retry-after"] == "3"


def test_a_world_change_row_replaces_the_task(state: MockState, tmp_path: Path) -> None:
    resource = {**state.tasks.tasks[MAIN][REPORT], "status": "completed"}
    resource |= {"completed": "2026-01-06T10:00:00.000Z", "updated": "2026-01-06T10:00:00.000Z"}
    state.tasks.apply_change(
        {"container": MAIN, "item_id": REPORT, "op": "complete", "resource": resource}
    )
    task = state.tasks.tasks[MAIN][REPORT]
    assert task["updated"] == "2026-01-06T10:00:00.000Z" and task["status"] == "completed"
    state.reset()
    assert state.tasks.tasks[MAIN][REPORT]["status"] == "needsAction"


def test_a_world_without_tasks_has_no_lists(tmp_path: Path) -> None:
    calendar = tmp_path / "calendar"
    (calendar / "events").mkdir(parents=True)
    (calendar / "calendar_list.json").write_text(json.dumps({"items": []}), encoding="utf-8")
    state = MockState.from_world(tmp_path)
    assert state.tasks.visible_lists() == []


def test_unknown_change_is_refused(state: MockState) -> None:
    with pytest.raises(ValueError, match="unknown Tasks change"):
        state.tasks.apply_change({"op": "move"})
