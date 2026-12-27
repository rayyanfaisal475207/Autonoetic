"""The mock Google People API v1, connections.list (MVP3 M3-03)."""

import base64
import hashlib
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

from autonoetic_mock_providers import SMOKE_WORLD, Fault, MockState, create_app

READONLY = "https://www.googleapis.com/auth/contacts.readonly"
FIELDS = "names,emailAddresses,organizations"
URL = "/v1/people/me/connections"
SANA, ALI, NEWS, AYESHA = "people/c1001", "people/c1002", "people/c1003", "people/c1004"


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


def page(client: TestClient, auth: dict[str, str], **params: str) -> dict[str, Any]:
    response = client.get(URL, params={"personFields": FIELDS, **params}, headers=auth)
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def names(body: dict[str, Any]) -> list[str]:
    return [p["resourceName"] for p in body.get("connections", [])]


def test_connections_need_a_contacts_scope(client: TestClient) -> None:
    calendar = headers(client, "https://www.googleapis.com/auth/calendar.readonly")
    refused = client.get(URL, params={"personFields": FIELDS}, headers=calendar)
    assert refused.status_code == 403
    error = refused.json()["error"]
    assert error["status"] == "PERMISSION_DENIED"
    assert error["details"][0]["reason"] == "ACCESS_TOKEN_SCOPE_INSUFFICIENT"
    assert client.get(URL, params={"personFields": FIELDS}).status_code == 401


def test_person_fields_are_required_and_only_those_asked_are_served(client: TestClient) -> None:
    auth = headers(client)
    missing = client.get(URL, headers=auth)
    assert missing.status_code == 400 and missing.json()["error"]["status"] == "INVALID_ARGUMENT"
    unknown = client.get(URL, params={"personFields": "names,secrets"}, headers=auth)
    assert unknown.status_code == 400
    sana = page(client, auth)["connections"][0]
    assert set(sana) == {"resourceName", "etag", "metadata", "names", "emailAddresses",
                         "organizations"}  # fmt: skip
    # The fixture has more (phone, address, birthday, notes); they come only when asked for.
    wide = page(client, auth, personFields="names,phoneNumbers,birthdays")["connections"][0]
    assert {"phoneNumbers", "birthdays"} <= set(wide) and "emailAddresses" not in wide


def test_pages_and_the_sync_token_cover_every_change(client: TestClient, state: MockState) -> None:
    auth = headers(client)
    first = page(client, auth, pageSize="3", requestSyncToken="true")
    assert names(first) == [SANA, ALI, NEWS] and "nextSyncToken" not in first
    # A change while the listing is paged is delivered by the next sync, not lost.
    state.people.apply_change(
        {"op": "patch", "resource_name": SANA, "fields": {"organizations": None}}
    )
    second = page(client, auth, pageToken=first["nextPageToken"], requestSyncToken="true")
    assert names(second) == [AYESHA]
    token = second["nextSyncToken"]
    changed = page(client, auth, syncToken=token, requestSyncToken="true")
    assert names(changed) == [SANA]
    assert "organizations" not in changed["connections"][0]
    # Nothing new: an empty page with a fresh token.
    quiet = page(client, auth, syncToken=changed["nextSyncToken"], requestSyncToken="true")
    assert names(quiet) == [] and quiet["nextSyncToken"]


def test_a_deletion_reaches_sync_readers_only(client: TestClient, state: MockState) -> None:
    auth = headers(client)
    token = page(client, auth, requestSyncToken="true")["nextSyncToken"]
    state.people.apply_change({"op": "delete", "resource_name": NEWS})
    changed = page(client, auth, syncToken=token)
    gone = changed["connections"][0]
    assert gone["resourceName"] == NEWS and gone["metadata"]["deleted"] is True
    assert set(gone) == {"resourceName", "etag", "metadata"}
    assert NEWS not in names(page(client, auth))  # a full listing leaves it out


def test_expired_sync_tokens_force_a_full_listing(client: TestClient, state: MockState) -> None:
    auth = headers(client)
    token = page(client, auth, requestSyncToken="true")["nextSyncToken"]
    assert client.post("/_admin/people/invalidate-sync-tokens").status_code == 200
    refused = client.get(URL, params={"personFields": FIELDS, "syncToken": token}, headers=auth)
    assert refused.status_code == 400
    error = refused.json()["error"]
    assert error["status"] == "FAILED_PRECONDITION"
    assert error["details"][0]["reason"] == "EXPIRED_SYNC_TOKEN"
    # A token older than 7 days expires on its own.
    fresh = page(client, auth, requestSyncToken="true")["nextSyncToken"]
    state.now = state.now + timedelta(days=7, minutes=1)
    auth = headers(client)
    old = client.get(URL, params={"personFields": FIELDS, "syncToken": fresh}, headers=auth)
    assert old.json()["error"]["details"][0]["reason"] == "EXPIRED_SYNC_TOKEN"


def test_world_rows_and_stamped_changes(client: TestClient, state: MockState) -> None:
    state.now = datetime(2026, 2, 1, 12, tzinfo=UTC)
    before = state.people.people[ALI]["etag"]
    state.people.apply_change(
        {
            "op": "patch",
            "resource_name": ALI,
            "fields": {"emailAddresses": [{"value": "ali@example.net"}]},
        }
    )
    ali = state.people.people[ALI]
    assert ali["etag"] != before
    assert ali["metadata"]["sources"][0]["updateTime"] == "2026-02-01T12:00:00.000Z"
    row = {"container": "contacts", "item_id": "people/c9", "op": "present",
           "resource": {"resourceName": "people/c9", "etag": "%x",
                        "names": [{"displayName": "New Person"}]}}  # fmt: skip
    client.post("/_admin/changes", json=[{"contacts": row}])
    assert state.people.people["people/c9"]["etag"] == "%x"  # served as the world wrote it
    state.reset()
    assert "people/c9" not in state.people.people


def test_faults_reach_the_connections_endpoint(client: TestClient, state: MockState) -> None:
    auth = headers(client)
    state.faults.append(Fault("duplicate", path="/v1/people"))
    state.faults.append(Fault("malformed_item", path="/v1/people"))
    body = page(client, auth)
    listed = body["connections"]
    assert "resourceName" not in listed[0]
    assert listed[1]["resourceName"] == listed[2]["resourceName"] == SANA
    state.faults.append(Fault("rate_limit_429", path="/v1/people", retry_after_s=3))
    limited = client.get(URL, params={"personFields": FIELDS}, headers=auth)
    assert limited.status_code == 429 and limited.headers["Retry-After"] == "3"
