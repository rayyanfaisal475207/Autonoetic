import base64
import hashlib
import json
import re
from datetime import UTC, datetime
from typing import Any
from urllib.parse import parse_qs, urlparse

import pytest
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from fastapi.testclient import TestClient

from autonoetic_mock_providers import SMOKE_WORLD, MockState, create_app

AUDIENCE = "https://staging.example/webhooks/pubsub"
NOW = datetime(2026, 1, 1, tzinfo=UTC)


@pytest.fixture
def state() -> MockState:
    state = MockState.from_world(SMOKE_WORLD)
    state.now = NOW
    return state


@pytest.fixture
def sent(state: MockState) -> list[tuple[str, dict[str, str], bytes]]:
    captured: list[tuple[str, dict[str, str], bytes]] = []

    def capture(url: str, headers: dict[str, str], body: bytes) -> int:
        captured.append((url, headers, body))
        return 204

    state.push_post = capture
    return captured


@pytest.fixture
def client(state: MockState) -> TestClient:
    return TestClient(create_app(state))


def _headers(client: TestClient, scope: str) -> dict[str, str]:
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


def _b64decode(part: str) -> bytes:
    return base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))


def _verify(token: str, jwks: dict[str, Any]) -> dict[str, Any]:
    """Verify an RS256 token against the JWKS, as the backend's webhook verifier will."""
    header_b64, claims_b64, signature_b64 = token.split(".")
    header = json.loads(_b64decode(header_b64))
    jwk = next(k for k in jwks["keys"] if k["kid"] == header["kid"])
    public = rsa.RSAPublicNumbers(
        int.from_bytes(_b64decode(jwk["e"]), "big"), int.from_bytes(_b64decode(jwk["n"]), "big")
    ).public_key()
    public.verify(
        _b64decode(signature_b64),
        f"{header_b64}.{claims_b64}".encode(),
        padding.PKCS1v15(),
        hashes.SHA256(),
    )
    claims: dict[str, Any] = json.loads(_b64decode(claims_b64))
    return claims


def _watch(client: TestClient) -> None:
    headers = _headers(client, "https://www.googleapis.com/auth/gmail.readonly")
    client.post(
        "/gmail/v1/users/me/watch",
        json={"topicName": "projects/mock-project/topics/gmail-push", "labelIds": ["Label_1"]},
        headers=headers,
    )


def test_gmail_push_is_signed_by_the_published_key(
    client: TestClient, state: MockState, sent: list[tuple[str, dict[str, str], bytes]]
) -> None:
    assert (
        client.post("/_admin/push/gmail", json={"url": AUDIENCE, "audience": AUDIENCE}).status_code
        == 409
    )
    _watch(client)
    response = client.post("/_admin/push/gmail", json={"url": AUDIENCE, "audience": AUDIENCE})
    assert response.json() == {"statuses": [204]}
    url, headers, body = sent[0]
    assert url == AUDIENCE
    claims = _verify(
        headers["Authorization"].removeprefix("Bearer "), client.get("/oauth2/v3/certs").json()
    )
    assert claims["iss"] == "https://accounts.google.com"
    assert claims["aud"] == AUDIENCE and claims["email_verified"] is True
    assert claims["exp"] > NOW.timestamp()
    envelope = json.loads(body)
    data = json.loads(base64.b64decode(envelope["message"]["data"]))
    assert data == {"emailAddress": "student@example.edu", "historyId": 4}


def test_forged_expired_and_misaddressed_gmail_pushes(
    client: TestClient, sent: list[tuple[str, dict[str, str], bytes]]
) -> None:
    _watch(client)
    for option in ("forged", "expired", "wrong_audience"):
        client.post(
            "/_admin/push/gmail", json={"url": AUDIENCE, "audience": AUDIENCE, option: True}
        )
    jwks = client.get("/oauth2/v3/certs").json()
    forged, expired, misaddressed = (h["Authorization"].removeprefix("Bearer ") for _, h, _ in sent)
    with pytest.raises(InvalidSignature):
        _verify(forged, jwks)
    assert _verify(expired, jwks)["exp"] < NOW.timestamp()
    assert _verify(misaddressed, jwks)["aud"] != AUDIENCE


def test_a_replayed_gmail_push_repeats_the_message_id(
    client: TestClient, sent: list[tuple[str, dict[str, str], bytes]]
) -> None:
    _watch(client)
    client.post("/_admin/push/gmail", json={"url": AUDIENCE, "audience": AUDIENCE, "replay": True})
    ids = [json.loads(body)["message"]["messageId"] for _, _, body in sent]
    assert len(ids) == 2 and ids[0] == ids[1]


def test_drive_channel_notifications(
    client: TestClient, state: MockState, sent: list[tuple[str, dict[str, str], bytes]]
) -> None:
    headers = _headers(client, "https://www.googleapis.com/auth/drive.file")
    token = client.get("/drive/v3/changes/startPageToken", headers=headers).json()["startPageToken"]
    channel = client.post(
        "/drive/v3/changes/watch",
        params={"pageToken": token},
        json={
            "id": "chan-1",
            "type": "web_hook",
            "address": "https://staging.example/webhooks/google",
            "token": "channel-token",
        },
        headers=headers,
    ).json()
    assert client.post("/_admin/push/drive", json={"channel_id": "nope"}).status_code == 404
    client.post("/_admin/push/drive", json={"channel_id": "chan-1", "resource_state": "sync"})
    client.post("/_admin/push/drive", json={"channel_id": "chan-1", "wrong_token": True})
    (url, sync, _), (_, wrong, _) = sent
    assert url == "https://staging.example/webhooks/google"
    assert sync["X-Goog-Resource-State"] == "sync"
    assert sync["X-Goog-Channel-Token"] == "channel-token"
    assert sync["X-Goog-Resource-ID"] == channel["resourceId"]
    assert wrong["X-Goog-Channel-Token"] != "channel-token"
    assert int(wrong["X-Goog-Message-Number"]) > int(sync["X-Goog-Message-Number"])


def _picker_result(page: str) -> dict[str, Any]:
    match = re.search(r'<script type="application/json" id="picker-result">(.*?)</script>', page)
    assert match is not None
    result: dict[str, Any] = json.loads(match.group(1))
    return result


def test_the_picker_stub_grants_the_chosen_files(client: TestClient, state: MockState) -> None:
    page = client.get("/picker", params={"origin": "http://localhost:3000"}).text
    assert "FYP project plan" in page and "Personal journal" in page
    done = client.post(
        "/picker/select",
        data={"origin": "http://localhost:3000", "file_ids": ["1PlanDocA", "1BudgetSheetB", "x"]},
    ).text
    assert _picker_result(done) == {
        "action": "picked",
        "docs": [
            {
                "id": "1PlanDocA",
                "name": "FYP project plan",
                "mimeType": "application/vnd.google-apps.document",
            },
            {
                "id": "1BudgetSheetB",
                "name": "FYP budget",
                "mimeType": "application/vnd.google-apps.spreadsheet",
            },
        ],
    }
    assert state.drive.picked == {"1PlanDocA", "1BudgetSheetB"}
    assert "postMessage" in done and '"http://localhost:3000"' in done


def test_the_picker_stub_cancel_and_origin_checks(client: TestClient, state: MockState) -> None:
    cancelled = client.post(
        "/picker/select", data={"origin": "http://localhost:3000", "action": "cancel"}
    ).text
    assert _picker_result(cancelled) == {"action": "cancel"}
    assert state.drive.picked == set()
    assert client.get("/picker", params={"origin": "javascript:alert(1)"}).status_code == 400
    assert client.get("/picker", params={"origin": "http://localhost:3000/path"}).status_code == 400


def test_calendar_channels_notify_until_stopped(
    client: TestClient, state: MockState, sent: list[tuple[str, dict[str, str], bytes]]
) -> None:
    calendar_id = state.calendars[0]["id"]
    headers = _headers(client, "https://www.googleapis.com/auth/calendar.events.readonly")
    assert (
        client.post(
            f"/calendar/v3/calendars/{calendar_id}/events/watch",
            json={"id": "c1", "type": "web_hook"},
            headers=headers,
        ).status_code
        == 400
    )
    channel = client.post(
        f"/calendar/v3/calendars/{calendar_id}/events/watch",
        json={
            "id": "c1",
            "type": "web_hook",
            "address": "https://staging.example/webhooks/google",
            "token": "calendar-token",
        },
        headers=headers,
    ).json()
    assert channel["id"] == "c1" and calendar_id in channel["resourceUri"]
    client.post("/_admin/push/calendar", json={"channel_id": "c1", "resource_state": "exists"})
    ((url, sent_headers, _),) = sent
    assert url == "https://staging.example/webhooks/google"
    assert sent_headers["X-Goog-Resource-State"] == "exists"
    assert sent_headers["X-Goog-Channel-Token"] == "calendar-token"
    stop = {"id": "c1", "resourceId": "someone-else"}
    assert client.post("/calendar/v3/channels/stop", json=stop, headers=headers).status_code == 404
    stop["resourceId"] = channel["resourceId"]
    assert client.post("/calendar/v3/channels/stop", json=stop, headers=headers).status_code == 204
    assert client.post("/_admin/push/calendar", json={"channel_id": "c1"}).status_code == 404
    assert client.post("/calendar/v3/channels/stop", json=stop).status_code == 401


def test_a_channel_gets_the_expiration_it_asked_for_up_to_the_limit_and_then_goes_quiet(
    client: TestClient, state: MockState, sent: list[tuple[str, dict[str, str], bytes]]
) -> None:
    calendar_id = state.calendars[0]["id"]
    headers = _headers(client, "https://www.googleapis.com/auth/calendar.events.readonly")
    asked = int(NOW.timestamp() * 1000) + 3_600_000  # one hour
    short = client.post(
        f"/calendar/v3/calendars/{calendar_id}/events/watch",
        json={
            "id": "short",
            "type": "web_hook",
            "address": "https://a.example/hook",
            "expiration": str(asked),
        },
        headers=headers,
    ).json()
    assert int(short["expiration"]) == asked
    long = client.post(
        f"/calendar/v3/calendars/{calendar_id}/events/watch",
        json={
            "id": "long",
            "type": "web_hook",
            "address": "https://a.example/hook",
            "expiration": str(asked * 2),
        },
        headers=headers,
    ).json()
    assert int(long["expiration"]) == int(NOW.timestamp() * 1000) + 7 * 86_400_000
    state.now = datetime(2026, 1, 1, 1, 0, 1, tzinfo=UTC)
    assert client.post("/_admin/push/calendar", json={"channel_id": "short"}).status_code == 409
    assert client.post("/_admin/push/calendar", json={"channel_id": "long"}).status_code == 200
    assert len(sent) == 1
