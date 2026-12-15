"""Google Sign-In without a database (AU1): ID token checks, sealed cookies, the start URL."""

import base64
import hashlib
import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import httpx
import pytest
from autonoetic_mock_providers.oidc import OidcState
from autonoetic_mock_providers.signing import Signer
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from pydantic import ValidationError

from autonoetic.api.rate_limits import AUTH_GOOGLE, ROUTE_CLASSES, route_class
from autonoetic.auth.google import (
    FLOW_COOKIE,
    PENDING_COOKIE,
    CookieSealer,
    FlowError,
    GoogleSignIn,
    Intent,
    PendingKind,
    flow_key,
    google_signin_from,
    safe_next,
)
from autonoetic.auth.oidc import (
    GOOGLE_ISSUER,
    OidcProvider,
    ProviderRefusedError,
    ProviderUnavailableError,
    TokenRejectedError,
    VerifiedIdentity,
)
from autonoetic.config import Settings

NOW = datetime(2026, 1, 5, 9, 0, tzinfo=UTC)
ISSUER = "https://idp.example"
CLIENT = "mock-signin-client-id"
NONCE = "nonce-1"

SIGNER = Signer()  # RSA key generation is slow: one for the module


def _provider(
    issuer: str = ISSUER,
    *,
    discovery_issuer: str | None = None,
    token_response: Callable[[httpx.Request], httpx.Response] | None = None,
    calls: list[str] | None = None,
) -> OidcProvider:
    def handler(request: httpx.Request) -> httpx.Response:
        if calls is not None:
            calls.append(request.url.path)
        if request.url.path == "/.well-known/openid-configuration":
            return httpx.Response(
                200,
                json={
                    "issuer": discovery_issuer or issuer,
                    "authorization_endpoint": f"{ISSUER}/oidc/authorize",
                    "token_endpoint": f"{ISSUER}/oidc/token",
                    "jwks_uri": f"{ISSUER}/oauth2/v3/certs",
                },
            )
        if request.url.path == "/oauth2/v3/certs":
            return httpx.Response(200, json=SIGNER.jwks())
        if request.url.path == "/oidc/token" and token_response is not None:
            return token_response(request)
        return httpx.Response(404)

    return OidcProvider(
        issuer=issuer,
        discovery_url=f"{ISSUER}/.well-known/openid-configuration",
        client_id=CLIENT,
        http=httpx.Client(transport=httpx.MockTransport(handler)),
    )


def _token(mode: str = "valid", *, issuer: str = ISSUER, now: datetime = NOW) -> str:
    return OidcState().id_token(SIGNER, issuer=issuer, nonce=NONCE, now=now, mode=mode)


def _b64(claims: dict[str, Any]) -> str:
    return base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=")


def _resigned(edit: Callable[[dict[str, Any]], None]) -> str:
    """A validly signed token with edited claims (shapes the mock doesn't mint)."""
    claims = json.loads(base64.urlsafe_b64decode(_token().split(".")[1] + "=="))
    edit(claims)
    return SIGNER.sign(claims)


# --- ID tokens --------------------------------------------------------------------------------


def test_a_valid_token_gives_the_verified_identity() -> None:
    identity = _provider().verify(_token(), nonce=NONCE, now=NOW)
    assert identity == VerifiedIdentity(
        issuer=ISSUER,
        subject="mock-google-sub-0001",
        email="ayesha.signin@example.edu",
        name="Ayesha Test",
    )


@pytest.mark.parametrize(
    ("mode", "code"),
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
def test_every_bad_token_is_rejected_with_its_reason(mode: str, code: str) -> None:
    with pytest.raises(TokenRejectedError) as raised:
        _provider().verify(_token(mode), nonce=NONCE, now=NOW)
    assert raised.value.code == code


def test_expiry_allows_thirty_seconds_of_clock_skew() -> None:
    token = _token(now=NOW - timedelta(hours=1))  # exp is exactly NOW
    assert _provider().verify(token, nonce=NONCE, now=NOW + timedelta(seconds=29))
    with pytest.raises(TokenRejectedError, match="expired"):
        _provider().verify(token, nonce=NONCE, now=NOW + timedelta(seconds=31))


def test_a_token_from_the_future_is_rejected() -> None:
    with pytest.raises(TokenRejectedError, match="not_yet_valid"):
        _provider().verify(_token(now=NOW + timedelta(minutes=5)), nonce=NONCE, now=NOW)


@pytest.mark.parametrize(
    ("edit", "code"),
    [
        (lambda c: c.update(aud=[CLIENT, "other"], azp="other"), "wrong_audience"),
        (lambda c: c.update(aud=[CLIENT, "other"]) or c.pop("azp"), "wrong_audience"),
        (lambda c: c.update(azp="other"), "wrong_audience"),
        (lambda c: c.update(email_verified="true"), "email_unverified"),  # a string is not true
        (lambda c: c.pop("email"), "missing_email"),
        (lambda c: c.update(sub=""), "malformed"),
        (lambda c: c.update(exp="soon"), "malformed"),
    ],
)
def test_claim_rules(edit: Callable[[dict[str, Any]], None], code: str) -> None:
    with pytest.raises(TokenRejectedError) as raised:
        _provider().verify(_resigned(edit), nonce=NONCE, now=NOW)
    assert raised.value.code == code


def test_several_audiences_are_accepted_when_azp_is_this_client() -> None:
    token = _resigned(lambda c: c.update(aud=[CLIENT, "other"], azp=CLIENT))
    assert _provider().verify(token, nonce=NONCE, now=NOW).subject == "mock-google-sub-0001"


def test_hmac_and_unknown_keys_and_garbage_are_rejected() -> None:
    head, body, sig = _token().split(".")
    hs256 = _b64({"alg": "HS256", "typ": "JWT", "kid": "x"})
    unknown_kid = _b64({"alg": "RS256", "typ": "JWT", "kid": "not-published"})
    cases = {
        f"{hs256}.{body}.{sig}": "bad_algorithm",
        f"{unknown_kid}.{body}.{sig}": "unknown_key",
        "not-a-jwt": "malformed",
        f"{head}.{body}": "malformed",
        f"{head}.!!!.{sig}": "malformed",
        "a" * 9000: "malformed",
    }
    for token, code in cases.items():
        with pytest.raises(TokenRejectedError) as raised:
            _provider().verify(token, nonce=NONCE, now=NOW)
        assert raised.value.code == code, token[:40]


def test_google_also_signs_with_its_bare_issuer_and_one_form_is_stored() -> None:
    provider = _provider(GOOGLE_ISSUER)
    for iss in (GOOGLE_ISSUER, "accounts.google.com"):
        identity = provider.verify(_token(issuer=iss), nonce=NONCE, now=NOW)
        assert identity.issuer == GOOGLE_ISSUER
    with pytest.raises(TokenRejectedError, match="wrong_issuer"):
        _provider().verify(_token(issuer="idp.example"), nonce=NONCE, now=NOW)


def test_discovery_for_another_issuer_is_refused() -> None:
    provider = _provider(discovery_issuer="https://evil.example")
    with pytest.raises(ProviderUnavailableError, match="issuer mismatch"):
        provider.metadata(NOW)


def test_discovery_and_keys_are_cached() -> None:
    calls: list[str] = []
    provider = _provider(calls=calls)
    for _ in range(3):
        provider.verify(_token(), nonce=NONCE, now=NOW)
    assert calls == ["/.well-known/openid-configuration", "/oauth2/v3/certs"]


def test_unreachable_provider_is_unavailable_not_rejected() -> None:
    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=request)

    provider = OidcProvider(
        issuer=ISSUER,
        discovery_url=f"{ISSUER}/.well-known/openid-configuration",
        client_id=CLIENT,
        http=httpx.Client(transport=httpx.MockTransport(down)),
    )
    with pytest.raises(ProviderUnavailableError):
        provider.verify(_token(), nonce=NONCE, now=NOW)


def test_exchange_returns_only_the_id_token_and_maps_refusals() -> None:
    sent: list[dict[str, list[str]]] = []

    def ok(request: httpx.Request) -> httpx.Response:
        sent.append(parse_qs(request.content.decode()))
        return httpx.Response(
            200,
            json={"access_token": "a", "refresh_token": "r", "id_token": "the.id.token"},
        )

    provider = _provider(token_response=ok)
    token = provider.exchange_code(
        code="c",
        redirect_uri="https://app/cb",
        code_verifier="v" * 64,
        client_secret="s",
        now=NOW,
    )
    assert token == "the.id.token"
    assert sent[0] == {
        "grant_type": ["authorization_code"],
        "code": ["c"],
        "redirect_uri": ["https://app/cb"],
        "client_id": [CLIENT],
        "code_verifier": ["v" * 64],
        "client_secret": ["s"],
    }
    refused = _provider(
        token_response=lambda r: httpx.Response(400, json={"error": "invalid_grant"})
    )
    with pytest.raises(ProviderRefusedError) as raised:
        refused.exchange_code(
            code="c", redirect_uri="u", code_verifier="v", client_secret=None, now=NOW
        )
    assert raised.value.error == "invalid_grant"
    broken = _provider(token_response=lambda r: httpx.Response(502))
    with pytest.raises(ProviderUnavailableError):
        broken.exchange_code(
            code="c", redirect_uri="u", code_verifier="v", client_secret=None, now=NOW
        )
    no_id = _provider(token_response=lambda r: httpx.Response(200, json={"access_token": "a"}))
    with pytest.raises(TokenRejectedError, match="missing_id_token"):
        no_id.exchange_code(
            code="c", redirect_uri="u", code_verifier="v", client_secret=None, now=NOW
        )


# --- sealed cookies ---------------------------------------------------------------------------


def test_sealed_cookies_round_trip_and_refuse_tampering_reuse_and_age() -> None:
    sealer = CookieSealer(bytes(32))
    value = sealer.seal(FLOW_COOKIE, {"state": "s"}, now=NOW, ttl=timedelta(minutes=10))
    assert sealer.open(FLOW_COOKIE, value, now=NOW) == {
        "state": "s",
        "exp": int((NOW + timedelta(minutes=10)).timestamp()),
    }
    assert sealer.open(PENDING_COOKIE, value, now=NOW) is None  # sealed for the other cookie
    assert sealer.open(FLOW_COOKIE, value, now=NOW + timedelta(minutes=10)) is None
    assert CookieSealer(bytes([1]) * 32).open(FLOW_COOKIE, value, now=NOW) is None
    flipped = value[:-2] + ("A" if value[-2] != "A" else "B") + value[-1]
    assert sealer.open(FLOW_COOKIE, flipped, now=NOW) is None
    for junk in (None, "", "%%%", "a" * 5000):
        assert sealer.open(FLOW_COOKIE, junk, now=NOW) is None


def test_flow_key_must_be_32_bytes_of_base64url() -> None:
    good = base64.urlsafe_b64encode(bytes(32)).decode().rstrip("=")
    assert flow_key(good) == bytes(32)
    with pytest.raises(ValueError, match="32 bytes"):
        flow_key(base64.urlsafe_b64encode(bytes(16)).decode())
    with pytest.raises(ValueError):
        flow_key("***")


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("/settings", "/settings"),
        ("/chat?x=1", "/chat?x=1"),
        (None, "/"),
        ("https://evil.example", "/"),
        ("//evil.example", "/"),
        ("/\\evil.example", "/"),
        ("/" + "a" * 600, "/"),
    ],
)
def test_safe_next(value: str | None, expected: str) -> None:
    assert safe_next(value) == expected


# --- the start URL and state ------------------------------------------------------------------


def _signin(provider: OidcProvider | None = None) -> GoogleSignIn:
    return GoogleSignIn(
        provider=provider or _provider(),
        sealer=CookieSealer(bytes(32)),
        redirect_uri="http://localhost:3000/auth/google/callback",
        client_secret="mock-signin-client-secret",
    )


def test_start_asks_for_sign_in_scopes_only_with_pkce_state_and_nonce() -> None:
    flow = _signin()
    url, cookie = flow.start(Intent.SIGN_IN, now=NOW, next_path="//evil.example")
    parts = urlsplit(url)
    assert f"{parts.scheme}://{parts.netloc}{parts.path}" == f"{ISSUER}/oidc/authorize"
    query = {k: v[0] for k, v in parse_qs(parts.query).items()}
    assert set(query) == {
        "client_id",
        "redirect_uri",
        "response_type",
        "scope",
        "state",
        "nonce",
        "code_challenge",
        "code_challenge_method",
        "prompt",
    }
    # No offline access and no merging of earlier grants: sign-in grants no connector scope.
    assert query["scope"] == "openid email profile"
    assert query["client_id"] == CLIENT
    assert query["code_challenge_method"] == "S256"
    assert query["response_type"] == "code"
    sealed = flow.sealer.open(FLOW_COOKIE, cookie, now=NOW)
    assert sealed is not None
    assert sealed["state"] == query["state"] and sealed["nonce"] == query["nonce"]
    assert sealed["next"] == "/"
    assert sealed["uid"] is None and sealed["intent"] == "sign_in"
    digest = (
        base64.urlsafe_b64encode(hashlib.sha256(sealed["verifier"].encode()).digest())
        .decode()
        .rstrip("=")
    )
    assert digest == query["code_challenge"]
    second, _ = flow.start(Intent.SIGN_IN, now=NOW)
    assert parse_qs(urlsplit(second).query)["state"][0] != query["state"]


def test_complete_refuses_a_missing_tampered_or_mismatched_flow() -> None:
    flow = _signin()
    _, cookie = flow.start(Intent.SIGN_IN, now=NOW)
    for value, code in ((None, "flow_missing"), ("garbage", "flow_invalid")):
        with pytest.raises(FlowError) as raised:
            flow.complete(value, code="c", state="s", now=NOW)
        assert raised.value.code == code
    with pytest.raises(FlowError, match="state_mismatch"):
        flow.complete(cookie, code="c", state="another-state", now=NOW)
    with pytest.raises(FlowError, match="flow_invalid"):
        flow.complete(cookie, code="c", state="s", now=NOW + timedelta(minutes=11))


def test_link_flow_carries_the_user_and_pending_cookies_carry_the_identity() -> None:
    flow = _signin()
    user = uuid4()
    _, cookie = flow.start(Intent.LINK, now=NOW, user_id=user)
    sealed = flow.sealer.open(FLOW_COOKIE, cookie, now=NOW)
    assert sealed is not None and sealed["uid"] == str(user) and sealed["intent"] == "link"
    identity = VerifiedIdentity(ISSUER, "sub-1", "a@example.edu", "A")
    pending = flow.seal_pending(PendingKind.SIGNUP, identity, now=NOW)
    assert flow.open_pending(pending, PendingKind.SIGNUP, now=NOW) == identity
    assert flow.open_pending(pending, PendingKind.LINK, now=NOW) is None
    assert flow.open_pending(pending, PendingKind.SIGNUP, now=NOW + timedelta(minutes=16)) is None
    other = _signin(_provider("https://other.example"))
    other.sealer = flow.sealer
    assert other.open_pending(pending, PendingKind.SIGNUP, now=NOW) is None


# --- settings and rate limits -----------------------------------------------------------------


def test_sign_in_is_off_without_a_client_id() -> None:
    assert google_signin_from(Settings(environment="test")) is None
    configured = google_signin_from(
        Settings(environment="test", google_signin_client_id=CLIENT, google_signin_issuer=ISSUER)
    )
    assert configured is not None
    assert configured.provider.discovery_url == f"{ISSUER}/.well-known/openid-configuration"


def test_staging_requires_https_and_a_flow_key() -> None:
    key = base64.urlsafe_b64encode(bytes(32)).decode()
    base = {
        "environment": "staging",
        "google_signin_client_id": CLIENT,
        "google_signin_redirect_uri": "https://staging.example/auth/google/callback",
    }
    with pytest.raises(ValidationError, match="FLOW_KEY"):
        Settings(**base)
    with pytest.raises(ValidationError, match="https"):
        Settings(**base, google_signin_flow_key=key, google_signin_issuer="http://idp.example")
    assert Settings(**base, google_signin_flow_key=key).google_signin_enabled


def test_every_google_route_is_in_its_own_rate_limit_class() -> None:
    routes = {path for (method, path), cls in ROUTE_CLASSES.items() if cls == AUTH_GOOGLE}
    assert routes == {
        "/api/v1/auth/google/start",
        "/api/v1/auth/google",
        "/api/v1/auth/google/signup",
        "/api/v1/auth/google/link",
        "/api/v1/auth/google/link/start",
        "/api/v1/auth/google/identities/{identity_id}/unlink",
    }
    assert "auth_google" in Settings(environment="test").rate_limits
    app = FastAPI()

    @app.post("/api/v1/auth/google")
    def _route(request: Request) -> str:
        return route_class(request)

    assert TestClient(app).post("/api/v1/auth/google").json() == AUTH_GOOGLE
