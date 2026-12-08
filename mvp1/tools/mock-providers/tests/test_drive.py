import base64
import hashlib
from typing import Any
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

from autonoetic_mock_providers import SMOKE_WORLD, Fault, MockState, create_app

DRIVE = "/drive/v3"
FILE_SCOPE = "https://www.googleapis.com/auth/drive.file"
PLAN, BUDGET, NOTES, THESIS, PRIVATE = (
    "1PlanDocA",
    "1BudgetSheetB",
    "1MeetingNotesC",
    "1ThesisDraftD",
    "1PrivateE",
)
TEXT = "text/plain"


@pytest.fixture
def state() -> MockState:
    return MockState.from_world(SMOKE_WORLD)


@pytest.fixture
def client(state: MockState) -> TestClient:
    return TestClient(create_app(state))


def _headers(client: TestClient, scope: str = FILE_SCOPE) -> dict[str, str]:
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


def _export(client: TestClient, file_id: str, headers: dict[str, str], mime: str = TEXT) -> str:
    response = client.get(
        f"{DRIVE}/files/{file_id}/export", params={"mimeType": mime}, headers=headers
    )
    assert response.status_code == 200, response.text
    return response.text


def test_scopes_are_checked(client: TestClient) -> None:
    gmail_only = _headers(client, scope="https://www.googleapis.com/auth/gmail.readonly")
    response = client.get(f"{DRIVE}/files/{PLAN}", headers=gmail_only)
    assert response.status_code == 403
    assert response.json()["error"]["errors"][0]["reason"] == "insufficientPermissions"
    assert client.get(f"{DRIVE}/files/{PLAN}").status_code == 401


def test_drive_file_sees_only_picked_files(client: TestClient, state: MockState) -> None:
    headers = _headers(client)
    assert client.get(f"{DRIVE}/files/{PLAN}", headers=headers).status_code == 404
    client.post("/_admin/drive/pick", json={"file_ids": [PLAN, "no-such-file"]})
    assert state.drive.picked == {PLAN}
    assert client.get(f"{DRIVE}/files/{PLAN}", headers=headers).json()["name"] == (
        "FYP project plan"
    )
    # An unpicked file stays invisible, by id and through its export.
    assert client.get(f"{DRIVE}/files/{PRIVATE}", headers=headers).status_code == 404
    hidden = client.get(
        f"{DRIVE}/files/{PRIVATE}/export", params={"mimeType": TEXT}, headers=headers
    )
    assert hidden.status_code == 404
    # A broader scope sees every file (the product never asks for it).
    readonly = _headers(client, scope="https://www.googleapis.com/auth/drive.readonly")
    assert client.get(f"{DRIVE}/files/{PRIVATE}", headers=readonly).status_code == 200


def test_export_and_download(client: TestClient, state: MockState) -> None:
    headers = _headers(client)
    state.drive.pick([PLAN, BUDGET, NOTES])
    assert "10 December 2025" in _export(client, PLAN, headers)
    assert _export(client, BUDGET, headers, "text/csv").startswith("item,amount_pkr")
    # A Docs Editors file can't be downloaded, and a binary file can't be exported.
    plan_media = client.get(f"{DRIVE}/files/{PLAN}", params={"alt": "media"}, headers=headers)
    assert plan_media.json()["error"]["errors"][0]["reason"] == "fileNotDownloadable"
    notes = client.get(f"{DRIVE}/files/{NOTES}", params={"alt": "media"}, headers=headers)
    assert notes.status_code == 200 and "literature review" in notes.text
    refused = client.get(
        f"{DRIVE}/files/{NOTES}/export", params={"mimeType": TEXT}, headers=headers
    )
    assert refused.json()["error"]["errors"][0]["reason"] == "fileNotExportable"
    unsupported = client.get(
        f"{DRIVE}/files/{BUDGET}/export", params={"mimeType": "application/pdf"}, headers=headers
    )
    assert unsupported.status_code == 400


def test_binary_files_carry_a_checksum_and_docs_do_not(
    client: TestClient, state: MockState
) -> None:
    headers = _headers(client)
    state.drive.pick([PLAN, NOTES])
    notes = client.get(f"{DRIVE}/files/{NOTES}", headers=headers).json()
    content = (SMOKE_WORLD / "drive" / "content" / NOTES / "v1.txt").read_bytes()
    assert notes["md5Checksum"] == hashlib.md5(content, usedforsecurity=False).hexdigest()
    assert notes["size"] == str(len(content))
    assert "md5Checksum" not in client.get(f"{DRIVE}/files/{PLAN}", headers=headers).json()


def test_an_oversized_export_is_refused(client: TestClient, state: MockState) -> None:
    headers = _headers(client)
    state.drive.pick([THESIS, PLAN])
    response = client.get(
        f"{DRIVE}/files/{THESIS}/export", params={"mimeType": TEXT}, headers=headers
    )
    assert response.status_code == 403
    assert response.json()["error"]["errors"][0]["reason"] == "exportSizeLimitExceeded"
    # The private fixture marker is never served.
    assert "mock" not in client.get(f"{DRIVE}/files/{THESIS}", headers=headers).json()
    # The same refusal as an injected fault, for any file.
    state.faults.append(Fault(kind="export_too_large", path="/export$"))
    faulted = client.get(f"{DRIVE}/files/{PLAN}/export", params={"mimeType": TEXT}, headers=headers)
    assert faulted.status_code == 403
    assert "10 December" in _export(client, PLAN, headers)  # fault used up


def _changes(client: TestClient, token: str, headers: dict[str, str]) -> dict[str, Any]:
    body: dict[str, Any] = client.get(
        f"{DRIVE}/changes", params={"pageToken": token}, headers=headers
    ).json()
    return body


def _seen(body: dict[str, Any]) -> list[tuple[str, bool, bool | None]]:
    return [(c["fileId"], c["removed"], c.get("file", {}).get("trashed")) for c in body["changes"]]


def test_changes_follow_picked_files_through_edit_trash_unshare_and_restore(
    client: TestClient, state: MockState
) -> None:
    headers = _headers(client)
    state.drive.pick([PLAN, NOTES])
    token = client.get(f"{DRIVE}/changes/startPageToken", headers=headers).json()["startPageToken"]
    version_before = client.get(f"{DRIVE}/files/{PLAN}", headers=headers).json()["version"]

    state.drive.apply_change({"op": "edit", "file_id": PLAN, "version": 2})
    state.drive.apply_change({"op": "edit", "file_id": PRIVATE, "version": 1})  # unpicked
    state.drive.apply_change({"op": "trash", "file_id": NOTES})
    trashed = _changes(client, token, headers)
    assert _seen(trashed) == [(PLAN, False, False), (NOTES, False, True)]
    assert "12 December 2025" in _export(client, PLAN, headers)
    assert client.get(f"{DRIVE}/files/{PLAN}", headers=headers).json()["version"] != version_before

    token = trashed["newStartPageToken"]
    state.drive.apply_change({"op": "restore", "file_id": NOTES})
    assert _seen(restored := _changes(client, token, headers)) == [(NOTES, False, False)]

    token = restored["newStartPageToken"]
    state.drive.apply_change({"op": "unshare", "file_id": NOTES})
    unshared = _changes(client, token, headers)
    assert _seen(unshared) == [(NOTES, True, None)]
    # Lost access is 404 on fetch by default (Google's documented shape); the next token sees
    # nothing new.
    lost = client.get(f"{DRIVE}/files/{NOTES}", headers=headers)
    assert lost.status_code == 404
    assert lost.json()["error"]["errors"][0]["reason"] == "notFound"
    assert _changes(client, unshared["newStartPageToken"], headers)["changes"] == []

    state.drive.apply_change({"op": "reshare", "file_id": NOTES})
    assert client.get(f"{DRIVE}/files/{NOTES}", headers=headers).status_code == 200


def test_changes_report_only_the_latest_change_per_file(
    client: TestClient, state: MockState
) -> None:
    headers = _headers(client)
    state.drive.pick([NOTES])
    token = client.get(f"{DRIVE}/changes/startPageToken", headers=headers).json()["startPageToken"]
    state.drive.apply_change({"op": "trash", "file_id": NOTES})
    state.drive.apply_change({"op": "restore", "file_id": NOTES})
    assert _seen(_changes(client, token, headers)) == [(NOTES, False, False)]


def test_a_deleted_file_is_404_and_reported_removed(client: TestClient, state: MockState) -> None:
    headers = _headers(client)
    state.drive.pick([PLAN])
    token = client.get(f"{DRIVE}/changes/startPageToken", headers=headers).json()["startPageToken"]
    client.post("/_admin/changes", json=[{"drive": {"op": "delete", "file_id": PLAN}}])
    changes = client.get(f"{DRIVE}/changes", params={"pageToken": token}, headers=headers).json()
    assert [(c["fileId"], c["removed"]) for c in changes["changes"]] == [(PLAN, True)]
    assert client.get(f"{DRIVE}/files/{PLAN}", headers=headers).status_code == 404


def test_changes_page_and_reject_bad_tokens(client: TestClient, state: MockState) -> None:
    headers = _headers(client)
    state.drive.pick([PLAN, BUDGET, NOTES])
    token = client.get(f"{DRIVE}/changes/startPageToken", headers=headers).json()["startPageToken"]
    for file_id, name in ((PLAN, "a"), (BUDGET, "b"), (NOTES, "c")):
        state.drive.apply_change({"op": "rename", "file_id": file_id, "name": name})
    first = client.get(
        f"{DRIVE}/changes", params={"pageToken": token, "pageSize": 2}, headers=headers
    ).json()
    assert len(first["changes"]) == 2 and "newStartPageToken" not in first
    rest = client.get(
        f"{DRIVE}/changes", params={"pageToken": first["nextPageToken"]}, headers=headers
    ).json()
    assert [c["file"]["name"] for c in rest["changes"]] == ["c"]
    assert client.get(
        f"{DRIVE}/changes", params={"pageToken": "x"}, headers=headers
    ).status_code == (400)


def test_watch_and_stop_a_changes_channel(client: TestClient, state: MockState) -> None:
    headers = _headers(client)
    token = client.get(f"{DRIVE}/changes/startPageToken", headers=headers).json()["startPageToken"]
    spec = {
        "id": "chan-1",
        "type": "web_hook",
        "address": "https://staging.example/webhooks/google",
        "token": "channel-token",
    }
    channel = client.post(
        f"{DRIVE}/changes/watch", params={"pageToken": token}, json=spec, headers=headers
    ).json()
    assert channel["id"] == "chan-1" and channel["token"] == "channel-token"
    stop = {"id": "chan-1", "resourceId": "wrong"}
    assert client.post(f"{DRIVE}/channels/stop", json=stop, headers=headers).status_code == 404
    stop["resourceId"] = channel["resourceId"]
    assert client.post(f"{DRIVE}/channels/stop", json=stop, headers=headers).status_code == 204
    assert state.drive.channels == {}


def test_reset_restores_drive(client: TestClient, state: MockState) -> None:
    state.drive.pick([PLAN])
    state.drive.apply_change({"op": "edit", "file_id": PLAN, "version": 2})
    client.post("/_admin/reset")
    assert state.drive.picked == set() and state.drive.changes == []
    assert state.drive.current[PLAN] == 1


def test_a_world_without_drive_is_empty() -> None:
    assert MockState().drive.files == {}


@pytest.mark.parametrize(
    ("status", "reason"), [(404, "notFound"), (403, "insufficientFilePermissions")]
)
def test_unshared_status_is_configurable(
    client: TestClient, state: MockState, status: int, reason: str
) -> None:
    headers = _headers(client)
    state.drive.pick([NOTES, PLAN])
    set_status = client.post("/_admin/drive/unshared-status", json={"status": status})
    assert set_status.json() == {"unshared_status": status}
    state.drive.apply_change({"op": "unshare", "file_id": NOTES})
    state.drive.apply_change({"op": "unshare", "file_id": PLAN})
    for response in (
        client.get(f"{DRIVE}/files/{NOTES}", headers=headers),
        client.get(f"{DRIVE}/files/{NOTES}", params={"alt": "media"}, headers=headers),
        client.get(f"{DRIVE}/files/{PLAN}/export", params={"mimeType": TEXT}, headers=headers),
    ):
        assert response.status_code == status
        assert response.json()["error"]["errors"][0]["reason"] == reason


def test_unshared_status_rejects_other_codes_and_resets_to_404(
    client: TestClient, state: MockState
) -> None:
    assert client.post("/_admin/drive/unshared-status", json={"status": 500}).status_code == 400
    assert client.post("/_admin/drive/unshared-status", json={}).status_code == 400
    state.drive.set_unshared_status(403)
    state.reset()
    assert state.drive.unshared_status == 404
