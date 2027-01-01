"""Google Sign-In end to end against the mock identity provider (AU1, REQ-4.1-15, ADR 008).

TC-4.1-07: sign in with Google (OIDC) using the mock identity provider, then open Sources. The
account is signed in and linked; sign-in grants no connector scope or token; Calendar, Drive and
Gmail still require their own authorization.

The mock runs on a real local port; the API runs in-process with the integration database, as
the services connect.
"""

import secrets
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import timedelta
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from autonoetic_mock_providers import SMOKE_WORLD, MockServer, MockState
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import text

from autonoetic.api.app import create_app
from autonoetic.api.csrf import attach_csrf_header
from autonoetic.auth.google import google_signin_from
from autonoetic.auth.terms import product_terms
from autonoetic.calendar.service import CalendarRuntime
from autonoetic.clock import SimulatedClock
from autonoetic.config import Settings
from autonoetic.connectors.sdk.crypto import Keyring, new_key
from autonoetic.connectors.sdk.oauth import OAuthClientConfig
from tests.integration.helpers import PASSWORD, START, Database, Tenant, make_tenant, owner_rows

pytestmark = pytest.mark.integration

REDIRECT = "http://localhost:3000/auth/google/callback"
TERMS = {
    "accept_product_consent": True,
    "product_consent_version": product_terms().version,
}


@pytest.fixture(scope="module")
def mock() -> Iterator[MockServer]:
    with MockServer(MockState.from_world(SMOKE_WORLD)) as server:
        yield server


@pytest.fixture(autouse=True)
def _reset_mock(mock: MockServer) -> None:
    mock.state.reset()
    mock.state.now = START  # ID tokens use the mock's clock: keep it on the API's


@dataclass
class Harness:
    db: Database
    mock: MockServer
    clock: SimulatedClock
    keyring: Keyring
    http: httpx.Client  # the API's client for the mock: closed after each test

    def settings(self, **overrides: Any) -> Settings:
        values: dict[str, Any] = {
            "environment": "test",
            "google_signin_client_id": "mock-signin-client-id",
            "google_signin_client_secret": "mock-signin-client-secret",
            "google_signin_issuer": self.mock.base_url,
            "google_signin_redirect_uri": REDIRECT,
            **overrides,
        }
        return Settings(**values)

    def client(self, **overrides: Any) -> TestClient:
        calendar = CalendarRuntime(
            keyring=self.keyring,
            oauth=OAuthClientConfig(
                provider="google",
                client_id="mock-client-id",  # the connector client: not the sign-in client
                client_secret=SecretStr("mock-client-secret"),
                authorize_url=f"{self.mock.base_url}/o/oauth2/v2/auth",
                token_url=f"{self.mock.base_url}/token",
                revoke_url=f"{self.mock.base_url}/revoke",
                redirect_uri="http://testserver/api/v1/connections/google/callback",
            ),
            http=self.http,
            api_base=f"{self.mock.base_url}/calendar/v3",
        )
        settings = self.settings(**overrides)
        app = create_app(
            settings=settings,
            engine=self.db.app,
            clock=self.clock,
            calendar=calendar,
            google_signin=google_signin_from(settings, http=self.http),
        )
        client = TestClient(app)
        attach_csrf_header(client)
        return client

    def set_user(self, **user: Any) -> None:
        response = httpx.post(f"{self.mock.base_url}/_admin/oidc/user", json=user)
        assert response.status_code == 200

    def next_token(self, mode: str) -> None:
        response = httpx.post(f"{self.mock.base_url}/_admin/oidc/next-token", json={"mode": mode})
        assert response.status_code == 200

    def authorize(
        self,
        client: TestClient,
        path: str = "/api/v1/auth/google/start",
        body: dict[str, Any] | None = None,
    ) -> tuple[str, str]:
        """Start, then follow the browser to the mock IdP: (code, state) from the redirect."""
        started = client.post(path, json=body or {})
        assert started.status_code == 200, started.text
        url = started.json()["authorization_url"]
        assert url.startswith(f"{self.mock.base_url}/oidc/authorize?")
        redirect = httpx.get(url, follow_redirects=False)
        assert redirect.status_code == 302, redirect.text
        location = urlsplit(redirect.headers["location"])
        assert f"{location.scheme}://{location.netloc}{location.path}" == REDIRECT
        query = parse_qs(location.query)
        return query["code"][0], query["state"][0]

    def sign_in(self, client: TestClient, **start: Any) -> httpx.Response:
        code, state = self.authorize(client, body=start or None)
        return client.post("/api/v1/auth/google", json={"code": code, "state": state})


@pytest.fixture
def harness(database: Database, mock: MockServer) -> Iterator[Harness]:
    with httpx.Client(timeout=5.0) as http:
        yield Harness(
            database,
            mock,
            SimulatedClock(START),
            Keyring.from_spec(f"k1:{new_key()}", "k1"),
            http,
        )


def _fresh_email(label: str) -> str:
    return f"{label}-{secrets.token_hex(3)}@example.edu"


def _user_id(db: Database, email: str) -> Any:
    rows = owner_rows(db, "SELECT id FROM users WHERE email = :e", e=email)
    return rows[0][0] if rows else None


def _audits(db: Database, action: str) -> list[Any]:
    return owner_rows(
        db, "SELECT user_id, details FROM audit_log WHERE action = :a ORDER BY seq", a=action
    )


# --- TC-4.1-07 --------------------------------------------------------------------------------


def test_tc_4_1_07_google_sign_up_links_the_account_and_grants_no_connector_scope(
    harness: Harness,
) -> None:
    email = _fresh_email("google-new")
    harness.set_user(sub=f"sub-{email}", email=email, name="Sana Google")
    client = harness.client()

    answer = harness.sign_in(client, next="/sources")
    assert answer.status_code == 200, answer.text
    assert answer.json() == {
        "outcome": "signup_required",
        "email": email,
        "display_name": "Sana Google",
        "next": None,
    }
    assert "autonoetic_session" not in client.cookies  # nothing signed in before the terms
    assert _user_id(harness.db, email) is None

    # The terms come from the server (REQ-4.1-01): an older version is refused before any
    # account exists, and the current one is recorded.
    terms = client.get("/api/v1/terms/product").json()
    assert terms["version"] == product_terms().version
    older = client.post(
        "/api/v1/auth/google/signup",
        json={**TERMS, "display_name": "Sana", "timezone": "Asia/Karachi",
              "product_consent_version": "0.9"},
    )  # fmt: skip
    assert older.status_code == 412 and older.json()["code"] == "precondition_failed"
    assert _user_id(harness.db, email) is None
    created = client.post(
        "/api/v1/auth/google/signup",
        json={**TERMS, "display_name": "Sana", "timezone": "Asia/Karachi",
              "product_consent_version": terms["version"]},
    )  # fmt: skip
    assert created.status_code == 201, created.text
    user_id = created.json()["user_id"]

    # Signed in and linked.
    me = client.get("/api/v1/me").json()
    assert (me["id"], me["email"], me["display_name"]) == (user_id, email, "Sana")
    methods = client.get("/api/v1/auth/sign-in-methods").json()
    assert methods["password_set"] is False
    assert [g["email"] for g in methods["google"]] == [email]
    assert owner_rows(
        harness.db,
        "SELECT issuer, subject, email_verified FROM google_identity WHERE user_id = :u",
        u=user_id,
    ) == [(harness.mock.base_url, f"sub-{email}", True)]
    # The same product consent as email sign-up, from the exact text shown.
    assert owner_rows(
        harness.db,
        "SELECT consent_type, version FROM consents WHERE user_id = :u AND withdrawn_at IS NULL",
        u=user_id,
    ) == [("product", terms["version"])]

    # No connector scope or token was granted by sign-in.
    assert owner_rows(
        harness.db, "SELECT count(*) FROM connected_accounts WHERE user_id = :u", u=user_id
    ) == [(0,)]
    assert owner_rows(
        harness.db, "SELECT count(*) FROM secrets.oauth_tokens WHERE user_id = :u", u=user_id
    ) == [(0,)]
    asked = httpx.get(f"{harness.mock.base_url}/_admin/oidc/authorizations").json()
    assert [a["scope"] for a in asked] == ["openid email profile"]
    assert not any({"access_type", "include_granted_scopes"} & set(a) for a in asked)
    assert harness.mock.state.refresh_tokens == set()  # the connector client granted nothing
    assert harness.mock.state.access_tokens == {}

    # Sources: only the upload source; no connection.
    sources = client.get("/api/v1/sources")
    assert sources.status_code == 200
    assert [s["source_type"] for s in sources.json()] == ["upload"]
    assert client.get("/api/v1/connections").json() == []
    # Calendar still needs its own authorization, through the connector client and its scopes.
    start = client.post("/api/v1/connections/google/start")
    assert start.status_code == 200, start.text
    connector = parse_qs(urlsplit(start.json()["authorization_url"]).query)
    assert connector["client_id"] == ["mock-client-id"]
    assert "calendar" in connector["scope"][0]

    # Audited as a Google sign-up and sign-in; the email never appears in the audit trail.
    registered = [d for u, d in _audits(harness.db, "account.registered") if str(u) == user_id]
    assert registered == [{"data_class": "synthetic", "method": "google"}]
    sessions = [d for u, d in _audits(harness.db, "session.created") if str(u) == user_id]
    assert sessions == [{"method": "google"}]
    assert owner_rows(
        harness.db,
        "SELECT count(*) FROM audit_log WHERE details::text ILIKE :e",
        e=f"%{email}%",
    ) == [(0,)]


def test_a_linked_google_account_signs_straight_in_and_goes_next(harness: Harness) -> None:
    email = _fresh_email("google-again")
    harness.set_user(sub=f"sub-{email}", email=email)
    first = harness.client()
    assert harness.sign_in(first).json()["outcome"] == "signup_required"
    assert (
        first.post("/api/v1/auth/google/signup", json={"display_name": "A", **TERMS}).status_code
        == 201
    )

    harness.clock.advance(timedelta(minutes=5))
    second = harness.client()
    answer = harness.sign_in(second, next="/chat")
    assert answer.json() == {
        "outcome": "signed_in",
        "email": None,
        "display_name": None,
        "next": "/chat",
    }
    assert second.get("/api/v1/me").json()["email"] == email
    assert owner_rows(
        harness.db, "SELECT last_sign_in_at FROM google_identity WHERE email = :e", e=email
    ) == [(START.replace(minute=5),)]
    # The flow cookie is single use: replaying the same state again is refused.
    answer_again = second.post("/api/v1/auth/google", json={"code": "x", "state": "y"})
    assert answer_again.status_code == 400


# --- bad tokens and broken flows --------------------------------------------------------------


@pytest.mark.parametrize(
    ("mode", "reason"),
    [
        ("forged", "bad_signature"),
        ("expired", "expired"),
        ("wrong_audience", "wrong_audience"),
        ("wrong_issuer", "wrong_issuer"),
        ("unverified_email", "email_unverified"),
        ("wrong_nonce", "wrong_nonce"),
        ("missing_nonce", "wrong_nonce"),
        ("alg_none", "bad_algorithm"),
    ],
)
def test_bad_id_tokens_are_rejected_and_audited(harness: Harness, mode: str, reason: str) -> None:
    email = _fresh_email(f"bad-{mode}")
    harness.set_user(sub=f"sub-{email}", email=email)
    client = harness.client()
    code, state = harness.authorize(client)
    harness.next_token(mode)
    before = len(_audits(harness.db, "auth.google_rejected"))

    answer = client.post("/api/v1/auth/google", json={"code": code, "state": state})

    assert answer.status_code == 401
    assert answer.json()["code"] == "unauthenticated"
    assert "autonoetic_session" not in client.cookies
    assert "autonoetic_google_pending" not in client.cookies
    assert _user_id(harness.db, email) is None
    rejected = _audits(harness.db, "auth.google_rejected")
    assert len(rejected) == before + 1
    assert rejected[-1] == (None, {"reason": reason})
    # Nothing to continue with: a sign-up attempt finds no verified identity.
    signup = client.post("/api/v1/auth/google/signup", json={"display_name": "X", **TERMS})
    assert signup.status_code == 400


def test_a_code_from_another_browser_or_a_wrong_state_is_refused(harness: Harness) -> None:
    attacker, victim = harness.client(), harness.client()
    code, state = harness.authorize(attacker)
    # Login CSRF: the victim's browser has no flow cookie for the attacker's attempt.
    stolen = victim.post("/api/v1/auth/google", json={"code": code, "state": state})
    assert stolen.status_code == 400
    harness.authorize(victim)  # the victim's own attempt, with its own state
    mixed = victim.post("/api/v1/auth/google", json={"code": code, "state": state})
    assert mixed.status_code == 400
    assert _audits(harness.db, "auth.google_rejected")[-1][1] == {"reason": "state_mismatch"}


def test_an_expired_attempt_and_a_refused_code_fail_cleanly(harness: Harness) -> None:
    client = harness.client()
    code, state = harness.authorize(client)
    harness.clock.advance(timedelta(minutes=11))
    assert (
        client.post("/api/v1/auth/google", json={"code": code, "state": state}).status_code == 400
    )
    code, state = harness.authorize(client)
    httpx.post(f"{harness.mock.base_url}/_admin/reset")  # the IdP forgets the code
    harness.mock.state.now = harness.clock.now()
    refused = client.post("/api/v1/auth/google", json={"code": code, "state": state})
    assert refused.status_code == 401
    assert _audits(harness.db, "auth.google_rejected")[-1][1] == {
        "reason": "provider_invalid_grant"
    }


def test_an_unreachable_provider_is_503_and_unconfigured_sign_in_is_503(harness: Harness) -> None:
    down = harness.client(google_signin_issuer="http://127.0.0.1:9")
    assert down.post("/api/v1/auth/google/start", json={}).status_code == 503
    off = harness.client(google_signin_client_id=None)
    for path in ("/api/v1/auth/google/start", "/api/v1/auth/google"):
        body = {} if path.endswith("start") else {"code": "c", "state": "s"}
        assert off.post(path, json=body).status_code == 503


def test_a_real_data_sign_up_is_refused_while_the_gate_is_closed(harness: Harness) -> None:
    email = _fresh_email("google-real")
    harness.set_user(sub=f"sub-{email}", email=email)
    client = harness.client()
    assert harness.sign_in(client).json()["outcome"] == "signup_required"
    refused = client.post(
        "/api/v1/auth/google/signup", json={"display_name": "R", "data_class": "real", **TERMS}
    )
    assert refused.status_code == 422 and refused.json()["code"] == "real_data_blocked"
    # The terms screen can be answered again: the pending sign-up is kept.
    assert (
        client.post("/api/v1/auth/google/signup", json={"display_name": "R", **TERMS}).status_code
        == 201
    )


# --- linking an existing account --------------------------------------------------------------


def test_an_existing_email_is_linked_only_after_its_password(harness: Harness) -> None:
    tenant = make_tenant(harness.db.app, START, label="google-existing")
    harness.set_user(sub=f"sub-{tenant.email}", email=tenant.email.upper())
    client = harness.client()

    answer = harness.sign_in(client)
    assert answer.json()["outcome"] == "link_required"
    assert answer.json()["email"] == tenant.email.upper()
    assert "autonoetic_session" not in client.cookies
    assert (
        client.post("/api/v1/auth/google/signup", json={"display_name": "X", **TERMS}).status_code
        == 400
    )

    wrong = client.post("/api/v1/auth/google/link", json={"password": "not the password"})
    assert wrong.status_code == 401
    assert owner_rows(
        harness.db,
        "SELECT failed_attempts FROM auth_identities WHERE user_id = :u AND kind = 'password'",
        u=tenant.user_id,
    ) == [(1,)]
    linked = client.post("/api/v1/auth/google/link", json={"password": PASSWORD})
    assert linked.status_code == 204, linked.text
    assert client.get("/api/v1/me").json()["id"] == str(tenant.user_id)
    assert owner_rows(
        harness.db, "SELECT count(*) FROM google_identity WHERE user_id = :u", u=tenant.user_id
    ) == [(1,)]
    # From now on Google signs straight in.
    assert harness.sign_in(harness.client()).json()["outcome"] == "signed_in"


def test_link_from_settings_needs_the_password_and_the_same_session(harness: Harness) -> None:
    tenant = make_tenant(harness.db.app, START, label="google-settings")
    other = make_tenant(harness.db.app, START, label="google-other")
    google_email = _fresh_email("personal-google")  # not the account email
    harness.set_user(sub=f"sub-{google_email}", email=google_email)
    client = _password_client(harness, tenant)

    refused = client.post("/api/v1/auth/google/link/start", json={"password": "wrong password"})
    assert refused.status_code == 401
    code, state = harness.authorize(
        client, "/api/v1/auth/google/link/start", {"password": PASSWORD}
    )

    # Another signed-in session can't finish this user's link.
    intruder = _password_client(harness, other)
    intruder.cookies.set(
        "autonoetic_google_flow",
        client.cookies["autonoetic_google_flow"],
        path="/api/v1/auth/google",
    )
    hijack = intruder.post("/api/v1/auth/google", json={"code": code, "state": state})
    assert hijack.status_code == 400

    code, state = harness.authorize(
        client, "/api/v1/auth/google/link/start", {"password": PASSWORD}
    )
    answer = client.post("/api/v1/auth/google", json={"code": code, "state": state})
    assert answer.status_code == 200, answer.text
    assert answer.json()["outcome"] == "linked"
    assert answer.json()["next"] == "/settings#sign-in-methods"
    methods = client.get("/api/v1/auth/sign-in-methods").json()
    assert methods["password_set"] is True
    assert [g["email"] for g in methods["google"]] == [google_email]
    assert (
        client.post("/api/v1/auth/google/link/start", json={"password": PASSWORD}).status_code
        == 409
    )

    # The same Google account can't be linked to a second Autonoetic account.
    code, state = harness.authorize(
        intruder, "/api/v1/auth/google/link/start", {"password": PASSWORD}
    )
    taken = intruder.post("/api/v1/auth/google", json={"code": code, "state": state})
    assert taken.status_code == 409
    assert owner_rows(
        harness.db, "SELECT count(*) FROM google_identity WHERE user_id = :u", u=other.user_id
    ) == [(0,)]


def _password_client(harness: Harness, tenant: Tenant) -> TestClient:
    client = harness.client()
    response = client.post("/api/v1/auth/login", json={"email": tenant.email, "password": PASSWORD})
    assert response.status_code == 204
    return client


# --- unlinking --------------------------------------------------------------------------------


def test_unlink_needs_a_password_on_the_account_and_the_password(harness: Harness) -> None:
    # A Google-only account can't unlink its only way to sign in.
    email = _fresh_email("google-only")
    harness.set_user(sub=f"sub-{email}", email=email)
    google_only = harness.client()
    harness.sign_in(google_only)
    google_only.post("/api/v1/auth/google/signup", json={"display_name": "G", **TERMS})
    only_id = google_only.get("/api/v1/auth/sign-in-methods").json()["google"][0]["id"]
    blocked = google_only.post(
        f"/api/v1/auth/google/identities/{only_id}/unlink", json={"password": "x"}
    )
    assert blocked.status_code == 409

    # A password account unlinks after its password.
    tenant = make_tenant(harness.db.app, START, label="google-unlink")
    harness.set_user(sub=f"sub-{tenant.email}", email=tenant.email)
    client = harness.client()
    harness.sign_in(client)
    assert client.post("/api/v1/auth/google/link", json={"password": PASSWORD}).status_code == 204
    identity_id = client.get("/api/v1/auth/sign-in-methods").json()["google"][0]["id"]
    path = f"/api/v1/auth/google/identities/{identity_id}/unlink"
    assert client.post(path, json={}).status_code == 422
    assert client.post(path, json={"password": "wrong password"}).status_code == 401
    assert client.post(path, json={"password": PASSWORD}).status_code == 204
    assert client.get("/api/v1/auth/sign-in-methods").json() == {"password_set": True, "google": []}
    assert [d for u, d in _audits(harness.db, "identity.google_unlinked") if u == tenant.user_id]
    # Google no longer signs this account in: linking needs the password again.
    assert harness.sign_in(harness.client()).json()["outcome"] == "link_required"
    assert client.post(path, json={"password": PASSWORD}).status_code == 404


# --- rate limits (SEC-08) ---------------------------------------------------------------------


def test_google_sign_in_has_its_own_rate_limit(harness: Harness) -> None:
    client = harness.client(rate_limits={"auth_google": {"capacity": 2, "per_minute": 1}})
    assert client.post("/api/v1/auth/google/start", json={}).status_code == 200
    assert client.post("/api/v1/auth/google/start", json={}).status_code == 200
    limited = client.post("/api/v1/auth/google/start", json={})
    assert limited.status_code == 429
    assert limited.json()["code"] == "rate_limited"
    assert int(limited.headers["retry-after"]) >= 1
    # Password sign-in is another class and still answers.
    assert (
        client.post(
            "/api/v1/auth/login", json={"email": "nobody@example.edu", "password": "x"}
        ).status_code
        == 401
    )


# --- isolation --------------------------------------------------------------------------------


def test_sign_in_methods_never_show_another_users_identity(harness: Harness) -> None:
    a = make_tenant(harness.db.app, START, label="google-iso-a")
    b = make_tenant(harness.db.app, START, label="google-iso-b")
    harness.set_user(sub=f"sub-{b.email}", email=b.email)
    b_client = harness.client()
    harness.sign_in(b_client)
    assert b_client.post("/api/v1/auth/google/link", json={"password": PASSWORD}).status_code == 204
    b_identity = b_client.get("/api/v1/auth/sign-in-methods").json()["google"][0]["id"]

    a_client = _password_client(harness, a)
    assert a_client.get("/api/v1/auth/sign-in-methods").json()["google"] == []
    path = f"/api/v1/auth/google/identities/{b_identity}/unlink"
    assert a_client.post(path, json={"password": PASSWORD}).status_code == 404
    assert owner_rows(
        harness.db, "SELECT count(*) FROM google_identity WHERE id = :i", i=b_identity
    ) == [(1,)]
    with harness.db.app.connect() as conn:  # no tenant: nothing at all
        assert conn.execute(text("SELECT count(*) FROM google_identity")).scalar_one() == 0
