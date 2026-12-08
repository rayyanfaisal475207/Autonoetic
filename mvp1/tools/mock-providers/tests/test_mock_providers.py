import base64
import hashlib
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

from autonoetic_mock_providers import SMOKE_WORLD, MockState, create_app

PRIMARY = "student@example.edu"
EVENTS = f"/calendar/v3/calendars/{PRIMARY}/events"


@pytest.fixture
def state() -> MockState:
    return MockState.from_world(SMOKE_WORLD)


@pytest.fixture
def client(state: MockState) -> TestClient:
    return TestClient(create_app(state))


def _challenge(verifier: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")


def _token(client: TestClient, verifier: str = "v" * 64) -> dict[str, str]:
    redirect = client.get(
        "/o/oauth2/v2/auth",
        params={
            "client_id": "mock-client-id",
            "response_type": "code",
            "redirect_uri": "http://localhost/cb",
            "scope": "calendar.readonly",
            "state": "s1",
            "code_challenge": _challenge(verifier),
            "code_challenge_method": "S256",
        },
        follow_redirects=False,
    )
    assert redirect.status_code == 302
    query = parse_qs(urlparse(redirect.headers["location"]).query)
    assert query["state"] == ["s1"]
    response = client.post(
        "/token",
        data={
            "grant_type": "authorization_code",
            "client_id": "mock-client-id",
            "client_secret": "mock-client-secret",
            "code": query["code"][0],
            "redirect_uri": "http://localhost/cb",
            "code_verifier": verifier,
        },
    )
    assert response.status_code == 200, response.text
    tokens: dict[str, str] = response.json()
    return tokens


def _auth(tokens: dict[str, str]) -> dict[str, str]:
    return {"Authorization": f"Bearer {tokens['access_token']}"}


def test_pkce_mismatch_and_code_reuse_are_rejected(client: TestClient) -> None:
    tokens = _token(client)
    assert tokens["refresh_token"]
    redirect = client.get(
        "/o/oauth2/v2/auth",
        params={
            "client_id": "mock-client-id",
            "response_type": "code",
            "redirect_uri": "http://localhost/cb",
            "state": "s2",
            "code_challenge": _challenge("right"),
            "code_challenge_method": "S256",
        },
        follow_redirects=False,
    )
    code = parse_qs(urlparse(redirect.headers["location"]).query)["code"][0]
    form = {
        "grant_type": "authorization_code",
        "client_id": "mock-client-id",
        "client_secret": "mock-client-secret",
        "code": code,
        "redirect_uri": "http://localhost/cb",
        "code_verifier": "wrong",
    }
    assert client.post("/token", data=form).json()["error"] == "invalid_grant"
    assert client.post("/token", data={**form, "code_verifier": "right"}).status_code == 400  # used


def test_calendar_requires_a_valid_token(client: TestClient) -> None:
    assert client.get("/calendar/v3/users/me/calendarList").status_code == 401


def test_full_sync_pages_then_incremental_changes(client: TestClient, state: MockState) -> None:
    headers = _auth(_token(client))
    ids: list[str] = []
    params: dict[str, str | int] = {"maxResults": 2, "showDeleted": "true"}
    while True:
        body = client.get(EVENTS, params=params, headers=headers).json()
        ids += [e["id"] for e in body["items"]]
        if "nextPageToken" not in body:
            break
        params = {"maxResults": 2, "pageToken": body["nextPageToken"]}
    assert len(ids) == len(set(ids)) == 5
    sync_token = body["nextSyncToken"]

    state.apply_change(
        PRIMARY, {"id": "supervisor-meeting-1", "start": {"dateTime": "2026-01-08T15:00:00+05:00"}}
    )
    state.apply_change(PRIMARY, {"id": "society-meetup", "status": "cancelled"})
    changed = client.get(EVENTS, params={"syncToken": sync_token}, headers=headers).json()
    assert {e["id"]: e["status"] for e in changed["items"]} == {
        "supervisor-meeting-1": "confirmed",
        "society-meetup": "cancelled",
    }
    # Nothing new since the latest token.
    again = client.get(
        EVENTS, params={"syncToken": changed["nextSyncToken"]}, headers=headers
    ).json()
    assert again["items"] == []


def test_invalidated_sync_token_returns_410(client: TestClient, state: MockState) -> None:
    headers = _auth(_token(client))
    token = client.get(EVENTS, headers=headers).json()["nextSyncToken"]
    state.invalidate_sync_tokens()
    response = client.get(EVENTS, params={"syncToken": token}, headers=headers)
    assert response.status_code == 410
    assert response.json()["error"]["errors"][0]["reason"] == "fullSyncRequired"


@pytest.mark.parametrize(
    ("kind", "status", "reason"),
    [
        ("rate_limit_429", 429, "rateLimitExceeded"),
        ("rate_limit_403", 403, "rateLimitExceeded"),
        ("server_error", 503, "backendError"),
        ("forbidden", 403, "forbidden"),
        ("not_found", 404, "notFound"),
    ],
)
def test_transport_faults(
    client: TestClient, state: MockState, kind: str, status: int, reason: str
) -> None:
    from autonoetic_mock_providers import Fault

    headers = _auth(_token(client))
    state.faults.append(Fault(kind=kind, path="/events$", retry_after_s=3))
    faulted = client.get(EVENTS, headers=headers)
    assert faulted.status_code == status
    assert faulted.json()["error"]["errors"][0]["reason"] == reason
    if kind == "rate_limit_429":
        assert faulted.headers["retry-after"] == "3"
    assert client.get(EVENTS, headers=headers).status_code == 200  # fault used up


def test_content_faults(client: TestClient, state: MockState) -> None:
    from autonoetic_mock_providers import Fault

    headers = _auth(_token(client))
    state.faults += [
        Fault(kind="duplicate", path="/events$"),
        Fault(kind="malformed_item", path="/events$"),
    ]
    items = client.get(EVENTS, headers=headers).json()["items"]
    with_ids = [e["id"] for e in items if "id" in e]
    assert len(with_ids) == len(set(with_ids)) + 1
    assert any("id" not in e for e in items)


def test_refresh_and_invalid_grant(client: TestClient, state: MockState) -> None:
    tokens = _token(client)
    form = {
        "grant_type": "refresh_token",
        "client_id": "mock-client-id",
        "client_secret": "mock-client-secret",
        "refresh_token": tokens["refresh_token"],
    }
    assert "access_token" in client.post("/token", data=form).json()
    state.revoke_refresh_tokens()
    assert client.post("/token", data=form).json()["error"] == "invalid_grant"


def test_reset_restores_the_fixture(client: TestClient, state: MockState) -> None:
    state.apply_change(PRIMARY, {"id": "new-event", "summary": "x"})
    client.post("/_admin/reset")
    assert "new-event" not in state.events[PRIMARY]
    assert state.access_tokens == {}


def test_include_granted_scopes_adds_earlier_grants() -> None:
    """Incremental authorization: the new grant covers the scopes granted before."""
    import base64
    import hashlib
    from urllib.parse import parse_qs, urlparse

    from fastapi.testclient import TestClient

    from autonoetic_mock_providers import SMOKE_WORLD, MockState, create_app

    state = MockState.from_world(SMOKE_WORLD)
    client = TestClient(create_app(state))
    calendar = "https://www.googleapis.com/auth/calendar.events.readonly"
    drive = "https://www.googleapis.com/auth/drive.file"

    def grant(scope: str, include: bool) -> str:
        verifier = "v" * 64
        digest = hashlib.sha256(verifier.encode()).digest()
        params = {
            "client_id": "mock-client-id",
            "response_type": "code",
            "redirect_uri": "http://localhost/cb",
            "scope": scope,
            "code_challenge": base64.urlsafe_b64encode(digest).decode().rstrip("="),
            "code_challenge_method": "S256",
        }
        if include:
            params["include_granted_scopes"] = "true"
        redirect = client.get("/o/oauth2/v2/auth", params=params, follow_redirects=False)
        code = parse_qs(urlparse(redirect.headers["location"]).query)["code"][0]
        body = client.post(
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
        return str(body["scope"])

    assert grant(calendar, include=True) == calendar
    assert grant(drive, include=False) == drive  # without the flag: only what was asked
    assert set(grant(drive, include=True).split()) == {calendar, drive}
    state.revoke_refresh_tokens()
    assert grant(drive, include=True) == drive  # a revoked grant is not carried forward
