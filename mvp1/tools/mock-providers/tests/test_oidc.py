"""The mock Google Sign-In identity provider (AU1): discovery, authorize, token, bad tokens."""

import base64
import hashlib
import json
from datetime import UTC, datetime
from typing import Any
from urllib.parse import parse_qs, urlparse

import pytest
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from fastapi.testclient import TestClient

from autonoetic_mock_providers import SMOKE_WORLD, MockState, create_app
from autonoetic_mock_providers.oidc import TOKEN_MODES

NOW = datetime(2026, 1, 5, 9, 0, tzinfo=UTC)
REDIRECT = "http://localhost:3000/auth/google/callback"
VERIFIER = "s" * 64


def _challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode()).digest()
    return base64.urlsafe_b64encode(digest).decode().rstrip("=")


def _b64json(part: str) -> dict[str, Any]:
    value: dict[str, Any] = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
    return value


@pytest.fixture
def state() -> MockState:
    state = MockState.from_world(SMOKE_WORLD)
    state.now = NOW
    return state


@pytest.fixture
def client(state: MockState) -> TestClient:
    return TestClient(create_app(state), base_url="http://mock.test")


def _authorize(client: TestClient, **overrides: str) -> Any:
    params = {
        "client_id": "mock-signin-client-id",
        "response_type": "code",
        "redirect_uri": REDIRECT,
        "scope": "openid email profile",
        "code_challenge": _challenge(VERIFIER),
        "code_challenge_method": "S256",
        "nonce": "n-123",
        "state": "st-456",
        **overrides,
    }
    return client.get("/oidc/authorize", params=params, follow_redirects=False)


def _code(client: TestClient) -> str:
    response = _authorize(client)
    assert response.status_code == 302, response.text
    query = parse_qs(urlparse(response.headers["location"]).query)
    assert query["state"] == ["st-456"]
    code: str = query["code"][0]
    return code


def _exchange(client: TestClient, code: str, **overrides: str) -> Any:
    form = {
        "grant_type": "authorization_code",
        "client_id": "mock-signin-client-id",
        "client_secret": "mock-signin-client-secret",
        "code": code,
        "redirect_uri": REDIRECT,
        "code_verifier": VERIFIER,
        **overrides,
    }
    return client.post("/oidc/token", data=form)


def _verify(client: TestClient, token: str) -> bool:
    jwk = client.get("/oauth2/v3/certs").json()["keys"][0]
    n = int.from_bytes(base64.urlsafe_b64decode(jwk["n"] + "=="), "big")
    e = int.from_bytes(base64.urlsafe_b64decode(jwk["e"] + "=="), "big")
    key = rsa.RSAPublicNumbers(e, n).public_key()
    head, body, signature = token.split(".")
    try:
        key.verify(
            base64.urlsafe_b64decode(signature + "=" * (-len(signature) % 4)),
            f"{head}.{body}".encode(),
            padding.PKCS1v15(),
            hashes.SHA256(),
        )
    except InvalidSignature:
        return False
    return True


def test_discovery_names_the_browser_issuer_and_the_callers_token_endpoint(
    client: TestClient, state: MockState
) -> None:
    state.oidc.issuer = "http://localhost:8099"
    doc = client.get("/.well-known/openid-configuration").json()
    assert doc["issuer"] == "http://localhost:8099"
    assert doc["authorization_endpoint"] == "http://localhost:8099/oidc/authorize"
    # The backend called the mock at mock.test: it exchanges codes and fetches keys there.
    assert doc["token_endpoint"] == "http://mock.test/oidc/token"
    assert doc["jwks_uri"] == "http://mock.test/oauth2/v3/certs"
    assert doc["code_challenge_methods_supported"] == ["S256"]


def test_code_flow_issues_a_signed_id_token_for_the_configured_user(
    client: TestClient, state: MockState
) -> None:
    body = _exchange(client, _code(client)).json()
    assert set(body) == {"access_token", "expires_in", "token_type", "scope", "id_token"}
    assert "refresh_token" not in body  # sign-in never gets offline access
    assert body["scope"] == "email openid profile"
    token = body["id_token"]
    assert _verify(client, token)
    header, claims = _b64json(token.split(".")[0]), _b64json(token.split(".")[1])
    assert header["alg"] == "RS256"
    assert claims["iss"] == "http://mock.test"
    assert claims["aud"] == claims["azp"] == "mock-signin-client-id"
    assert claims["sub"] == state.oidc.user.sub
    assert claims["email"] == state.oidc.user.email
    assert claims["email_verified"] is True
    assert claims["nonce"] == "n-123"
    assert claims["iat"] == int(NOW.timestamp())
    assert claims["exp"] == int(NOW.timestamp()) + 3600


def test_codes_are_single_use_and_bound_to_the_verifier_and_redirect(client: TestClient) -> None:
    code = _code(client)
    assert _exchange(client, code, code_verifier="x" * 64).json()["error"] == "invalid_grant"
    code = _code(client)
    assert _exchange(client, code, redirect_uri="http://evil.test/cb").status_code == 400
    code = _code(client)
    assert _exchange(client, code).status_code == 200
    assert _exchange(client, code).json()["error"] == "invalid_grant"


def test_token_endpoint_refuses_the_connector_client(client: TestClient) -> None:
    response = _exchange(
        client, _code(client), client_id="mock-client-id", client_secret="mock-client-secret"
    )
    assert response.status_code == 401


@pytest.mark.parametrize(
    ("overrides", "error"),
    [
        ({"client_id": "mock-client-id"}, "invalid_client"),  # the connector client
        ({"response_type": "token"}, "unsupported_response_type"),
        (
            {"scope": "openid email https://www.googleapis.com/auth/calendar.readonly"},
            "invalid_scope",
        ),
        ({"scope": "email profile"}, "invalid_scope"),
        ({"code_challenge_method": "plain"}, "invalid_request"),
        ({"nonce": ""}, "invalid_request"),
    ],
)
def test_authorize_refuses_what_sign_in_must_never_ask_for(
    client: TestClient, overrides: dict[str, str], error: str
) -> None:
    response = _authorize(client, **overrides)
    assert response.status_code == 400
    assert response.json()["error"] == error


def test_authorization_requests_are_logged(client: TestClient, state: MockState) -> None:
    _authorize(client)
    logged = client.get("/_admin/oidc/authorizations").json()
    assert logged[-1]["scope"] == "openid email profile"
    assert logged[-1]["client_id"] == "mock-signin-client-id"


def test_deny_next_redirects_with_access_denied(client: TestClient) -> None:
    client.post("/_admin/oidc/deny-next")
    response = _authorize(client)
    query = parse_qs(urlparse(response.headers["location"]).query)
    assert query == {"error": ["access_denied"], "state": ["st-456"]}
    assert _authorize(client).status_code == 302  # only the next one


def test_admin_sets_the_signed_in_user(client: TestClient) -> None:
    client.post(
        "/_admin/oidc/user",
        json={"sub": "sub-2", "email": "bilal@example.edu", "email_verified": False},
    )
    claims = _b64json(_exchange(client, _code(client)).json()["id_token"].split(".")[1])
    assert (claims["sub"], claims["email"], claims["email_verified"]) == (
        "sub-2",
        "bilal@example.edu",
        False,
    )


@pytest.mark.parametrize("mode", sorted(TOKEN_MODES - {"valid"}))
def test_next_token_mode_makes_one_bad_token(client: TestClient, mode: str) -> None:
    assert client.post("/_admin/oidc/next-token", json={"mode": mode}).status_code == 200
    token = _exchange(client, _code(client)).json()["id_token"]
    header, claims = _b64json(token.split(".")[0]), _b64json(token.split(".")[1])
    expected: dict[str, Any] = {
        "forged": lambda: not _verify(client, token) and header["alg"] == "RS256",
        "expired": lambda: claims["exp"] < NOW.timestamp(),
        "wrong_audience": lambda: claims["aud"] != "mock-signin-client-id",
        "wrong_issuer": lambda: claims["iss"] != "http://mock.test",
        "unverified_email": lambda: claims["email_verified"] is False,
        "wrong_nonce": lambda: claims["nonce"] != "n-123",
        "missing_nonce": lambda: "nonce" not in claims,
        "alg_none": lambda: header["alg"] == "none" and token.endswith("."),
    }
    assert expected[mode]()
    # The next token is valid again.
    good = _exchange(client, _code(client)).json()["id_token"]
    assert _verify(client, good) and _b64json(good.split(".")[1])["nonce"] == "n-123"


def test_unknown_token_mode_is_refused(client: TestClient) -> None:
    assert client.post("/_admin/oidc/next-token", json={"mode": "weird"}).status_code == 400


def test_sign_in_access_token_opens_no_connector_api(client: TestClient) -> None:
    access = _exchange(client, _code(client)).json()["access_token"]
    headers = {"Authorization": f"Bearer {access}"}
    assert client.get("/calendar/v3/users/me/calendarList", headers=headers).status_code == 401
    assert client.get("/gmail/v1/users/me/labels", headers=headers).status_code == 401
    assert client.get("/drive/v3/changes/startPageToken", headers=headers).status_code == 401


def test_reset_forgets_codes_modes_and_user(client: TestClient, state: MockState) -> None:
    client.post("/_admin/oidc/user", json={"sub": "sub-9"})
    client.post("/_admin/oidc/next-token", json={"mode": "expired"})
    code = _code(client)
    client.post("/_admin/reset")
    assert _exchange(client, code).json()["error"] == "invalid_grant"
    assert state.oidc.user.sub == "mock-google-sub-0001"
    assert state.oidc.next_mode == "valid"
    assert state.oidc.authorizations == []
