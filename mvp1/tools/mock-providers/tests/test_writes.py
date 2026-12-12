"""Write endpoints of the mock Gmail and Drive, used only by the world generator's seeding tool
(A27): label create, message import, modify and trash; Drive about, upload, update, delete."""

import base64
import json
from collections.abc import Iterator
from email.message import EmailMessage

import pytest
from fastapi.testclient import TestClient

from autonoetic_mock_providers.app import create_app
from autonoetic_mock_providers.state import MockState

GMAIL = "/gmail/v1/users/me"
MODIFY = "https://www.googleapis.com/auth/gmail.modify"
READONLY = "https://www.googleapis.com/auth/gmail.readonly"
DRIVE_FILE = "https://www.googleapis.com/auth/drive.file"


@pytest.fixture
def state() -> MockState:
    state = MockState()
    state.gmail.address = state.drive.account = "seed.test@example.com"
    return state


@pytest.fixture
def client(state: MockState) -> Iterator[TestClient]:
    with TestClient(create_app(state)) as client:
        yield client


def auth(state: MockState, scope: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {state.issue_tokens(scope)['access_token']}"}


def raw(message_id: str, subject: str, *, reply_to: str | None = None) -> str:
    msg = EmailMessage()
    msg["Date"] = "Mon, 16 Mar 2026 09:00:00 +0000"
    msg["Message-ID"] = message_id
    if reply_to:
        msg["In-Reply-To"] = reply_to
        msg["References"] = reply_to
    msg["Subject"] = subject
    msg["From"] = "Grace Liu <grace@example.com>"
    msg["To"] = "seed.test@example.com"
    msg.set_content("Hello,\n\nThe plan is attached.\n", charset="utf-8", cte="quoted-printable")
    msg.add_alternative("<p>Hello</p>", subtype="html")
    return base64.urlsafe_b64encode(msg.as_bytes()).decode().rstrip("=")


def test_labels_are_created_once(client: TestClient, state: MockState) -> None:
    headers = auth(state, MODIFY)
    created = client.post(f"{GMAIL}/labels", json={"name": "Autonoetic"}, headers=headers)
    assert created.status_code == 200 and created.json()["id"] == "Label_1"
    again = client.post(f"{GMAIL}/labels", json={"name": "autonoetic"}, headers=headers)
    assert again.status_code == 409
    listed = client.get(f"{GMAIL}/labels", headers=headers).json()["labels"]
    assert [label["name"] for label in listed] == ["Autonoetic"]


def test_import_threads_by_references_and_reads_back(client: TestClient, state: MockState) -> None:
    headers = auth(state, MODIFY)
    label = client.post(f"{GMAIL}/labels", json={"name": "Autonoetic"}, headers=headers).json()
    first = client.post(
        f"{GMAIL}/messages/import",
        json={"raw": raw("<a@example.com>", "Plan"), "labelIds": ["INBOX", label["id"]]},
        headers=headers,
    ).json()
    reply = client.post(
        f"{GMAIL}/messages/import",
        json={"raw": raw("<b@example.com>", "Re: Plan", reply_to="<a@example.com>")},
        headers=headers,
    ).json()
    other = client.post(
        f"{GMAIL}/messages/import", json={"raw": raw("<c@example.com>", "Other")}, headers=headers
    ).json()
    assert reply["threadId"] == first["threadId"] != other["threadId"]
    full = client.get(f"{GMAIL}/messages/{first['id']}", headers=headers).json()
    assert full["labelIds"] == ["INBOX", label["id"]]
    assert full["internalDate"] == str(1773651600000)
    assert [p["mimeType"] for p in full["payload"]["parts"]] == ["text/plain", "text/html"]
    text = base64.urlsafe_b64decode(full["payload"]["parts"][0]["body"]["data"]).decode()
    assert text == "Hello,\n\nThe plan is attached.\n"
    history = client.get(f"{GMAIL}/history", params={"startHistoryId": 0}, headers=headers).json()[
        "history"
    ]
    assert [list(h)[-1] for h in history] == ["messagesAdded"] * 3


def test_modify_and_trash(client: TestClient, state: MockState) -> None:
    headers = auth(state, MODIFY)
    label = client.post(f"{GMAIL}/labels", json={"name": "Autonoetic"}, headers=headers).json()
    message = client.post(
        f"{GMAIL}/messages/import", json={"raw": raw("<a@example.com>", "Plan")}, headers=headers
    ).json()
    added = client.post(
        f"{GMAIL}/messages/{message['id']}/modify",
        json={"addLabelIds": [label["id"]]},
        headers=headers,
    ).json()
    assert label["id"] in added["labelIds"]
    removed = client.post(
        f"{GMAIL}/messages/{message['id']}/modify",
        json={"removeLabelIds": [label["id"]]},
        headers=headers,
    ).json()
    assert label["id"] not in removed["labelIds"]
    trashed = client.post(f"{GMAIL}/messages/{message['id']}/trash", headers=headers).json()
    assert "TRASH" in trashed["labelIds"]
    listed = client.get(f"{GMAIL}/messages", headers=headers).json()
    assert "messages" not in listed  # trash is hidden from a listing


def test_gmail_writes_need_a_write_scope(client: TestClient, state: MockState) -> None:
    headers = auth(state, READONLY)
    refused = client.post(f"{GMAIL}/labels", json={"name": "X"}, headers=headers)
    assert refused.status_code == 403
    refused = client.post(
        f"{GMAIL}/messages/import", json={"raw": raw("<a@example.com>", "Plan")}, headers=headers
    )
    assert refused.status_code == 403 and not state.gmail.messages


def multipart(metadata: dict[str, str], media: bytes, media_type: str) -> tuple[bytes, str]:
    boundary = "seed-boundary"
    body = (
        (
            f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n"
            f"{json.dumps(metadata)}\r\n--{boundary}\r\nContent-Type: {media_type}\r\n\r\n"
        ).encode()
        + media
        + f"\r\n--{boundary}--\r\n".encode()
    )
    return body, f"multipart/related; boundary={boundary}"


def test_drive_uploads_convert_update_and_delete(client: TestClient, state: MockState) -> None:
    headers = auth(state, DRIVE_FILE)
    about = client.get("/drive/v3/about", params={"fields": "user"}, headers=headers).json()
    assert about["user"]["emailAddress"] == "seed.test@example.com"

    body, kind = multipart(
        {"name": "Plan", "mimeType": "application/vnd.google-apps.document"},
        b"\xef\xbb\xbfPlan\r\n",
        "text/plain",
    )
    doc = client.post(
        "/upload/drive/v3/files",
        params={"uploadType": "multipart"},
        content=body,
        headers={**headers, "Content-Type": kind},
    ).json()
    exported = client.get(
        f"/drive/v3/files/{doc['id']}/export", params={"mimeType": "text/plain"}, headers=headers
    )
    assert exported.content == b"\xef\xbb\xbfPlan\r\n"

    body, kind = multipart(
        {"name": "Brief.pdf", "mimeType": "application/pdf"}, b"%PDF-1", "application/pdf"
    )
    pdf = client.post(
        "/upload/drive/v3/files",
        params={"uploadType": "multipart"},
        content=body,
        headers={**headers, "Content-Type": kind},
    ).json()
    downloaded = client.get(
        f"/drive/v3/files/{pdf['id']}", params={"alt": "media"}, headers=headers
    )
    assert downloaded.content == b"%PDF-1"

    updated = client.patch(
        f"/upload/drive/v3/files/{doc['id']}",
        params={"uploadType": "media"},
        content=b"Plan v2",
        headers={**headers, "Content-Type": "text/plain"},
    )
    assert updated.status_code == 200 and state.drive.current[doc["id"]] == 2
    exported = client.get(
        f"/drive/v3/files/{doc['id']}/export", params={"mimeType": "text/plain"}, headers=headers
    )
    assert exported.content == b"Plan v2"

    trashed = client.patch(f"/drive/v3/files/{doc['id']}", json={"trashed": True}, headers=headers)
    assert trashed.json()["trashed"] is True
    restored = client.patch(
        f"/drive/v3/files/{doc['id']}", json={"trashed": False}, headers=headers
    )
    assert restored.json()["trashed"] is False
    renamed = client.patch(
        f"/drive/v3/files/{pdf['id']}", json={"name": "Brief v2.pdf"}, headers=headers
    )
    assert renamed.json()["name"] == "Brief v2.pdf"
    assert client.delete(f"/drive/v3/files/{pdf['id']}", headers=headers).status_code == 204
    assert client.get(f"/drive/v3/files/{pdf['id']}", headers=headers).status_code == 404


def test_drive_file_cannot_write_a_file_it_was_not_given(
    client: TestClient, state: MockState
) -> None:
    state.drive.files["other"] = {"id": "other", "name": "Other", "mimeType": "text/plain"}
    headers = auth(state, DRIVE_FILE)
    refused = client.patch("/drive/v3/files/other", json={"trashed": True}, headers=headers)
    assert refused.status_code == 404
    refused = client.post(f"{GMAIL}/labels", json={"name": "X"}, headers=headers)
    assert refused.status_code == 403  # a Drive token has no Gmail scope
