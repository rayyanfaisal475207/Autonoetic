import base64
import hashlib
from datetime import UTC, datetime
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

from autonoetic_mock_providers import SMOKE_WORLD, Fault, MockState, create_app

GMAIL = "/gmail/v1/users/me"
SELECTED = "Label_1"  # "Autonoetic"
UNSELECTED = "Label_2"  # "Newsletters"
READONLY = "https://www.googleapis.com/auth/gmail.readonly"


@pytest.fixture
def state() -> MockState:
    state = MockState.from_world(SMOKE_WORLD)
    state.now = datetime(2026, 1, 1, tzinfo=UTC)
    return state


@pytest.fixture
def client(state: MockState) -> TestClient:
    return TestClient(create_app(state))


def _headers(client: TestClient, scope: str = READONLY) -> dict[str, str]:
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


def test_a_calendar_only_token_cannot_read_gmail(client: TestClient) -> None:
    headers = _headers(client, scope="https://www.googleapis.com/auth/calendar.readonly")
    response = client.get(f"{GMAIL}/labels", headers=headers)
    assert response.status_code == 403
    assert response.json()["error"]["errors"][0]["reason"] == "insufficientPermissions"
    assert client.get(f"{GMAIL}/labels").status_code == 401


def test_profile_and_labels(client: TestClient) -> None:
    headers = _headers(client)
    profile = client.get(f"{GMAIL}/profile", headers=headers).json()
    assert profile == {
        "emailAddress": "student@example.edu",
        "messagesTotal": 4,
        "threadsTotal": 3,
        "historyId": "4",
    }
    names = {
        label["id"]: label["name"]
        for label in client.get(f"{GMAIL}/labels", headers=headers).json()["labels"]
    }
    assert names[SELECTED] == "Autonoetic"
    assert names[UNSELECTED] == "Newsletters"


def test_list_returns_only_messages_with_every_requested_label(client: TestClient) -> None:
    headers = _headers(client)
    body = client.get(f"{GMAIL}/messages", params={"labelIds": SELECTED}, headers=headers).json()
    # Newest first, as Gmail lists them; the newsletter in the unselected label is absent.
    assert [m["id"] for m in body["messages"]] == ["18c1a0002", "18c1a0001"]
    assert body["resultSizeEstimate"] == 2
    both = client.get(
        f"{GMAIL}/messages", params={"labelIds": [SELECTED, "INBOX"]}, headers=headers
    ).json()
    assert [m["id"] for m in both["messages"]] == ["18c1a0001"]


def test_list_pages_and_newer_than(client: TestClient, state: MockState) -> None:
    headers = _headers(client)
    first = client.get(f"{GMAIL}/messages", params={"maxResults": 3}, headers=headers).json()
    assert len(first["messages"]) == 3
    rest = client.get(
        f"{GMAIL}/messages",
        params={"maxResults": 3, "pageToken": first["nextPageToken"]},
        headers=headers,
    ).json()
    assert len(rest["messages"]) == 1 and "nextPageToken" not in rest
    # On 1 January 2026, the four messages sent 15-17 December 2025 are within 30 days ...
    window = {"q": "newer_than:30d", "labelIds": SELECTED}
    assert (
        client.get(f"{GMAIL}/messages", params=window, headers=headers).json()["resultSizeEstimate"]
        == 2
    )
    # ... and none is within 10 days on 30 January (a new token: the old one expired).
    state.now = datetime(2026, 1, 30, tzinfo=UTC)
    empty = client.get(
        f"{GMAIL}/messages", params={"q": "newer_than:10d"}, headers=_headers(client)
    ).json()
    assert empty == {"resultSizeEstimate": 0}


def test_an_unsupported_search_term_is_refused(client: TestClient) -> None:
    response = client.get(
        f"{GMAIL}/messages", params={"q": "from:someone"}, headers=_headers(client)
    )
    assert response.status_code == 400


def test_get_message_formats(client: TestClient) -> None:
    headers = _headers(client)
    full = client.get(f"{GMAIL}/messages/18c1a0002", headers=headers).json()
    assert full["payload"]["mimeType"] == "multipart/alternative"
    assert [p["mimeType"] for p in full["payload"]["parts"]] == ["text/plain", "text/html"]
    metadata = client.get(
        f"{GMAIL}/messages/18c1a0002",
        params={"format": "metadata", "metadataHeaders": ["From", "In-Reply-To"]},
        headers=headers,
    ).json()
    assert [h["name"] for h in metadata["payload"]["headers"]] == ["From", "In-Reply-To"]
    assert "parts" not in metadata["payload"]
    minimal = client.get(
        f"{GMAIL}/messages/18c1a0002", params={"format": "minimal"}, headers=headers
    ).json()
    assert "payload" not in minimal and minimal["labelIds"] == ["SENT", SELECTED]
    assert client.get(f"{GMAIL}/messages/missing", headers=headers).status_code == 404


def test_attachments_come_from_their_own_endpoint(client: TestClient, state: MockState) -> None:
    data = base64.urlsafe_b64encode(b"%PDF-1.4 minutes").decode().rstrip("=")
    state.gmail.apply_change(
        {
            "op": "add",
            "message": {
                "id": "18c1a0099",
                "threadId": "18c1a0099",
                "labelIds": [SELECTED],
                "internalDate": "1765956600000",
                "payload": {
                    "mimeType": "multipart/mixed",
                    "headers": [{"name": "Subject", "value": "Minutes"}],
                    "parts": [
                        {
                            "partId": "0",
                            "mimeType": "text/plain",
                            "body": {"size": 5, "data": "aGVsbG8"},
                        },
                        {
                            "partId": "1",
                            "mimeType": "application/pdf",
                            "filename": "minutes.pdf",
                            "body": {"attachmentId": "ANGjdJ8x", "size": 16, "data": data},
                        },
                    ],
                },
            },
        }
    )
    headers = _headers(client)
    full = client.get(f"{GMAIL}/messages/18c1a0099", headers=headers).json()
    attachment = full["payload"]["parts"][1]["body"]
    assert attachment == {"attachmentId": "ANGjdJ8x", "size": 16}  # no bytes in the message
    assert full["payload"]["parts"][0]["body"]["data"] == "aGVsbG8"  # text stays inline
    got = client.get(f"{GMAIL}/messages/18c1a0099/attachments/ANGjdJ8x", headers=headers)
    assert got.status_code == 200 and got.json() == {
        "attachmentId": "ANGjdJ8x",
        "size": 16,
        "data": data,
    }
    missing = client.get(f"{GMAIL}/messages/18c1a0099/attachments/nope", headers=headers)
    assert missing.status_code == 404
    assert state.gmail.messages["18c1a0099"]["payload"]["parts"][1]["body"]["data"] == data


def test_history_records_label_changes_and_deletion(client: TestClient, state: MockState) -> None:
    headers = _headers(client)
    start = client.get(f"{GMAIL}/profile", headers=headers).json()["historyId"]
    state.gmail.apply_change(
        {"op": "label_add", "message_id": "18c1a0004", "label_ids": [SELECTED]}
    )
    state.gmail.apply_change(
        {"op": "label_remove", "message_id": "18c1a0001", "label_ids": [SELECTED]}
    )
    state.gmail.apply_change({"op": "delete", "message_id": "18c1a0002"})

    body = client.get(
        f"{GMAIL}/history", params={"startHistoryId": start, "labelId": SELECTED}, headers=headers
    ).json()
    kinds = [next(k for k in record if k not in ("id", "messages")) for record in body["history"]]
    assert kinds == ["labelsAdded", "labelsRemoved", "messagesDeleted"]
    assert body["history"][0]["labelsAdded"][0]["labelIds"] == [SELECTED]
    assert body["history"][1]["labelsRemoved"][0]["message"]["labelIds"] == ["INBOX"]
    assert body["historyId"] == "7"
    assert client.get(f"{GMAIL}/messages/18c1a0002", headers=headers).status_code == 404

    only_added = client.get(
        f"{GMAIL}/history",
        params={"startHistoryId": start, "historyTypes": "labelAdded"},
        headers=headers,
    ).json()
    assert len(only_added["history"]) == 1
    # Nothing after the latest historyId.
    latest = client.get(
        f"{GMAIL}/history", params={"startHistoryId": body["historyId"]}, headers=headers
    ).json()
    assert latest == {"historyId": "7"}


def test_history_with_another_label_skips_the_selected_label(
    client: TestClient, state: MockState
) -> None:
    headers = _headers(client)
    state.gmail.apply_change(
        {
            "op": "add",
            "message": {
                "id": "18c1a0005",
                "threadId": "18c1a0005",
                "labelIds": [UNSELECTED],
                "internalDate": "1766000000000",
                "snippet": "noise",
            },
        }
    )
    body = client.get(
        f"{GMAIL}/history", params={"startHistoryId": 4, "labelId": SELECTED}, headers=headers
    ).json()
    assert "history" not in body


def test_an_invalidated_history_cursor_returns_404(client: TestClient, state: MockState) -> None:
    headers = _headers(client)
    client.post("/_admin/invalidate-gmail-history")
    response = client.get(f"{GMAIL}/history", params={"startHistoryId": 4}, headers=headers)
    assert response.status_code == 404
    # The historyId a full resync takes after the reset is a valid cursor, and stays valid.
    current = client.get(f"{GMAIL}/profile", headers=headers).json()["historyId"]
    assert int(current) > 4
    response = client.get(f"{GMAIL}/history", params={"startHistoryId": current}, headers=headers)
    assert response.status_code == 200 and "history" not in response.json()
    state.gmail.apply_change({"op": "delete", "message_id": "18c1a0001"})
    later = client.get(f"{GMAIL}/history", params={"startHistoryId": current}, headers=headers)
    assert later.status_code == 200 and len(later.json()["history"]) == 1


def test_timeline_changes_through_the_admin_endpoint(client: TestClient, state: MockState) -> None:
    response = client.post(
        "/_admin/changes",
        json=[{"gmail": {"op": "label_add", "message_id": "18c1a0003", "label_ids": [SELECTED]}}],
    )
    assert response.json()["gmail_history_id"] == 5
    assert SELECTED in state.gmail.messages["18c1a0003"]["labelIds"]


def test_watch_and_stop(client: TestClient, state: MockState) -> None:
    headers = _headers(client)
    assert client.post(f"{GMAIL}/watch", json={}, headers=headers).status_code == 400
    response = client.post(
        f"{GMAIL}/watch",
        json={"topicName": "projects/p/topics/gmail-push", "labelIds": [SELECTED]},
        headers=headers,
    ).json()
    assert response["historyId"] == "4"
    assert int(response["expiration"]) == int(datetime(2026, 1, 8, tzinfo=UTC).timestamp() * 1000)
    assert state.gmail.watch is not None and state.gmail.watch["labelIds"] == [SELECTED]
    assert client.post(f"{GMAIL}/stop", headers=headers).status_code == 204
    assert state.gmail.watch is None


def test_quota_faults_apply_to_gmail_paths(client: TestClient, state: MockState) -> None:
    headers = _headers(client)
    state.faults.append(
        Fault(kind="rate_limit_429", path="/gmail/v1/.*/messages$", retry_after_s=2)
    )
    limited = client.get(f"{GMAIL}/messages", headers=headers)
    assert limited.status_code == 429 and limited.headers["retry-after"] == "2"
    assert client.get(f"{GMAIL}/messages", headers=headers).status_code == 200


def test_the_query_log_records_requested_labels(client: TestClient, state: MockState) -> None:
    headers = _headers(client)
    client.get(f"{GMAIL}/messages", params={"labelIds": SELECTED}, headers=headers)
    assert ("GET", f"{GMAIL}/messages", f"labelIds={SELECTED}") in state.query_log


def test_reset_restores_the_mailbox(client: TestClient, state: MockState) -> None:
    state.gmail.apply_change({"op": "delete", "message_id": "18c1a0001"})
    client.post("/_admin/reset")
    assert "18c1a0001" in state.gmail.messages
    assert state.gmail.history == [] and state.gmail.history_id == 4


def test_a_world_without_gmail_has_an_empty_mailbox() -> None:
    assert MockState().gmail.messages == {}
