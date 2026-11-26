"""Sign-in with PKCE, refresh rotation and family revocation, revocation, compatibility."""

from conftest import INSTALL_ID, REDIRECT, VERIFIER, authorize, bearer, sign_in
from fastapi.testclient import TestClient

from mock_ext_backend.clock import MockClock


def _token(client: TestClient, body: dict[str, object]) -> object:
    return client.post("/ext/v1/oauth/token", json=body)


def _code_grant(code: str, **changes: object) -> dict[str, object]:
    return {
        "grant_type": "authorization_code",
        "code": code,
        "code_verifier": VERIFIER,
        "redirect_uri": REDIRECT,
        "install_id": INSTALL_ID,
        "ext_version": "0.1.0",
        "contract_version": "1.0.0",
        **changes,
    }


def test_sign_in_issues_short_lived_tokens(client: TestClient) -> None:
    tokens = sign_in(client)
    assert tokens["token_type"] == "Bearer"
    assert tokens["expires_in"] == 900
    assert tokens["account_email"] == "test.user@example.org"
    check = client.post("/ext/v1/devices/register-check", headers=bearer(tokens))
    assert check.status_code == 200
    assert check.json()["device_id"] == tokens["device_id"]


def test_pkce_verifier_must_match(client: TestClient) -> None:
    code = authorize(client)
    response = client.post("/ext/v1/oauth/token", json=_code_grant(code, code_verifier="y" * 43))
    assert response.status_code == 400
    assert response.json()["detail"] == "invalid_grant"


def test_codes_are_single_use_and_bound_to_the_redirect(client: TestClient) -> None:
    code = authorize(client)
    other_redirect = "https://aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa.chromiumapp.org/cb"
    assert (
        client.post(
            "/ext/v1/oauth/token", json=_code_grant(code, redirect_uri=other_redirect)
        ).status_code
        == 400
    )
    code = authorize(client)
    assert client.post("/ext/v1/oauth/token", json=_code_grant(code)).status_code == 200
    assert client.post("/ext/v1/oauth/token", json=_code_grant(code)).status_code == 400


def test_authorize_rejects_foreign_redirects_and_missing_pkce(client: TestClient) -> None:
    base = {
        "response_type": "code",
        "client_id": "autonoetic-extension",
        "redirect_uri": REDIRECT,
        "code_challenge": "a" * 43,
        "code_challenge_method": "S256",
        "state": "state-1234",
    }
    bad = [
        {"redirect_uri": "https://evil.example.org/cb"},
        {"code_challenge_method": "plain"},
        {"client_id": "someone-else"},
    ]
    for change in bad:
        response = client.get(
            "/ext/v1/oauth/authorize", params={**base, **change}, follow_redirects=False
        )
        assert response.status_code == 400, change


def test_refresh_rotates_and_reuse_revokes_the_family(client: TestClient) -> None:
    first = sign_in(client)
    refresh = {
        "grant_type": "refresh_token",
        "refresh_token": first["refresh_token"],
        "install_id": INSTALL_ID,
    }
    second = client.post("/ext/v1/oauth/token", json=refresh)
    assert second.status_code == 200
    rotated = second.json()
    assert rotated["refresh_token"] != first["refresh_token"]
    assert client.post("/ext/v1/devices/register-check", headers=bearer(first)).status_code == 401

    reuse = client.post("/ext/v1/oauth/token", json=refresh)
    assert reuse.status_code == 401
    assert "reuse" in reuse.json()["detail"]
    # The whole family is now revoked, including the newest tokens.
    assert client.post("/ext/v1/devices/register-check", headers=bearer(rotated)).status_code == 401


def test_refresh_is_bound_to_the_install(client: TestClient) -> None:
    tokens = sign_in(client)
    body = {
        "grant_type": "refresh_token",
        "refresh_token": tokens["refresh_token"],
        "install_id": "00000000-0000-4000-8000-000000000000",
    }
    assert client.post("/ext/v1/oauth/token", json=body).status_code == 401


def test_access_tokens_expire_after_15_minutes(client: TestClient, clock: MockClock) -> None:
    tokens = sign_in(client)
    clock.advance(899)
    assert client.post("/ext/v1/devices/register-check", headers=bearer(tokens)).status_code == 200
    clock.advance(2)
    assert client.post("/ext/v1/devices/register-check", headers=bearer(tokens)).status_code == 401


def test_revoke_always_answers_204_and_revokes(client: TestClient) -> None:
    tokens = sign_in(client)
    body = {"refresh_token": tokens["refresh_token"], "install_id": INSTALL_ID}
    assert client.post("/ext/v1/oauth/revoke", json=body).status_code == 204
    assert client.post("/ext/v1/devices/register-check", headers=bearer(tokens)).status_code == 401
    unknown = {"refresh_token": "u" * 32, "install_id": INSTALL_ID}
    assert client.post("/ext/v1/oauth/revoke", json=unknown).status_code == 204


def test_authenticated_routes_need_a_bearer_token(client: TestClient) -> None:
    response = client.get("/ext/v1/config")
    assert response.status_code == 401
    assert response.json()["code"] == "unauthenticated"
    assert client.get("/ext/v1/config", headers={"Authorization": "Bearer nope"}).status_code == 401


def test_compat_reports_the_supported_range(client: TestClient) -> None:
    ok = client.get("/ext/v1/compat", params={"contract": "1.0.0", "ext_version": "0.1.0"}).json()
    assert ok["supported"] is True
    assert (ok["min_contract"], ok["max_contract"]) == ("1.0.0", "1.0.0")
    assert client.get("/ext/v1/compat", params={"contract": "2.0.0"}).json()["supported"] is False
