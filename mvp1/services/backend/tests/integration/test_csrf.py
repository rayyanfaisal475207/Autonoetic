"""MC1: CSRF token and Origin check on cookie-authenticated unsafe requests (SRS SEC-07)."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from autonoetic.api.app import create_app
from autonoetic.clock import SimulatedClock
from autonoetic.config import Settings
from tests.integration.helpers import PASSWORD, START, Database, Tenant, make_tenant

pytestmark = pytest.mark.integration

NO_ECHO = {"X-Test-No-CSRF": "1"}
PATCH = {"display_name": "Ali K."}


@pytest.fixture
def client(database: Database) -> Iterator[TestClient]:
    tenant: Tenant = make_tenant(database.app, START, label="csrf")
    settings = Settings(environment="test", web_origins=["https://app.example.org"])
    with TestClient(
        create_app(settings=settings, engine=database.app, clock=SimulatedClock(START))
    ) as c:
        login = c.post("/api/v1/auth/login", json={"email": tenant.email, "password": PASSWORD})
        assert login.status_code == 204
        assert c.cookies.get("autonoetic_csrf")
        yield c


def test_unsafe_request_without_the_token_is_refused(client: TestClient) -> None:
    refused = client.patch("/api/v1/profile", json=PATCH, headers=NO_ECHO)
    assert refused.status_code == 403
    assert refused.json()["code"] == "csrf_failed"


def test_a_wrong_token_is_refused(client: TestClient) -> None:
    wrong = client.patch(
        "/api/v1/profile", json=PATCH, headers={**NO_ECHO, "X-CSRF-Token": "forged"}
    )
    assert wrong.status_code == 403


def test_the_matching_token_is_accepted(client: TestClient) -> None:
    assert client.patch("/api/v1/profile", json=PATCH).status_code == 200


@pytest.mark.parametrize(
    "headers",
    [
        {"Origin": "https://evil.example"},
        {"Origin": "null"},
        {"Referer": "https://evil.example/page"},
    ],
)
def test_a_foreign_origin_is_refused_even_with_the_token(
    client: TestClient, headers: dict[str, str]
) -> None:
    refused = client.patch("/api/v1/profile", json=PATCH, headers=headers)
    assert refused.status_code == 403 and refused.json()["code"] == "csrf_failed"


def test_the_web_origin_is_accepted(client: TestClient) -> None:
    ok = client.patch("/api/v1/profile", json=PATCH, headers={"Origin": "https://app.example.org"})
    assert ok.status_code == 200


def test_safe_requests_and_signed_out_requests_are_not_checked(database: Database) -> None:
    with TestClient(
        create_app(
            settings=Settings(environment="test"),
            engine=database.app,
            clock=SimulatedClock(START),
        )
    ) as c:
        # no session cookie: sign-in itself is not blocked, a bad sign-in is a plain 401
        bad = c.post(
            "/api/v1/auth/login",
            json={"email": "nobody@example.edu", "password": PASSWORD},
            headers={**NO_ECHO, "Origin": "https://evil.example"},
        )
        assert bad.status_code == 401
        assert (
            c.get("/api/v1/health", headers={"Origin": "https://evil.example"}).status_code == 200
        )


def test_sign_out_clears_the_token_cookie(client: TestClient) -> None:
    assert client.post("/api/v1/auth/logout").status_code == 204
    assert client.cookies.get("autonoetic_csrf") is None
