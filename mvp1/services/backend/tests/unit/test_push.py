"""MVP2 11 push pieces that need no database: notification parsing, token comparison, channel
timing, and the Calendar and Drive watch and stop calls."""

import base64
import hashlib
import json
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import httpx
import pytest
from autonoetic_mock_providers.signing import Signer, b64url

from autonoetic.config import Settings
from autonoetic.connectors.google_calendar.connector import GoogleCalendarConnector
from autonoetic.connectors.google_drive.connector import GoogleDriveConnector
from autonoetic.connectors.sdk.channels import expiration_of, opened_channel, watch_body
from autonoetic.connectors.sdk.errors import MalformedResponseError, NotFoundProviderError
from autonoetic.connectors.sdk.http import ProviderHttp
from autonoetic.connectors.sdk.types import ChannelRequest, SourceRef
from autonoetic.push.channels import PushConfig, hash_address, hash_token, renew_at, retry_after
from autonoetic.push.inbound import channel_notice, pubsub_push, token_matches
from autonoetic.push.oidc import (
    KeysUnavailableError,
    OidcVerifier,
    TokenRejectedError,
    bearer_token,
)

NOW = datetime(2026, 1, 5, 9, 0, tzinfo=UTC)
USER = UUID("01890000-0000-7000-8000-000000000001")
REQUEST = ChannelRequest(
    channel_id="chan-1",
    address="https://staging.example/api/v1/webhooks/google",
    token="secret-token",
    expires_at=NOW + timedelta(days=7),
)
HEADERS = {
    "x-goog-channel-id": "chan-1",
    "x-goog-channel-token": "secret-token",
    "x-goog-resource-id": "res-1",
    "x-goog-resource-state": "exists",
    "x-goog-message-number": "7",
}


# --- notifications ---------------------------------------------------------------------------------


def test_a_channel_notice_is_read_from_googles_headers() -> None:
    notice = channel_notice(HEADERS)
    assert notice is not None
    assert (notice.channel_id, notice.resource_id, notice.message_number) == ("chan-1", "res-1", 7)
    assert "secret-token" not in repr(notice)


@pytest.mark.parametrize(
    ("header", "value"),
    [
        ("x-goog-channel-id", ""),
        ("x-goog-channel-id", "has spaces"),
        ("x-goog-channel-id", "x" * 65),
        ("x-goog-resource-id", ""),
        ("x-goog-resource-state", ""),
        ("x-goog-message-number", "seven"),
        ("x-goog-message-number", "-1"),
    ],
)
def test_a_malformed_notice_is_not_a_notification(header: str, value: str) -> None:
    assert channel_notice({**HEADERS, header: value}) is None


def test_tokens_are_compared_by_hash() -> None:
    stored = hash_token("secret-token")
    assert stored == hashlib.sha256(b"secret-token").hexdigest()
    assert token_matches("secret-token", stored)
    assert not token_matches("secret-tokem", stored)
    assert not token_matches("", stored)
    assert not token_matches("secret-token", None)


# --- timing ----------------------------------------------------------------------------------------


def test_renewal_is_a_day_ahead_or_half_way_for_short_channels() -> None:
    config = PushConfig("https://staging.example")
    assert renew_at(config, NOW, NOW + timedelta(days=7)) == NOW + timedelta(days=6)
    assert renew_at(config, NOW, NOW + timedelta(hours=1)) == NOW + timedelta(minutes=30)


def test_failed_attempts_back_off_from_five_minutes_to_an_hour() -> None:
    assert [retry_after(n) for n in (1, 2, 3, 4, 5, 50)] == [
        timedelta(minutes=5),
        timedelta(minutes=10),
        timedelta(minutes=20),
        timedelta(minutes=40),
        timedelta(hours=1),
        timedelta(hours=1),
    ]


def test_push_is_configured_only_with_a_public_base_url() -> None:
    assert PushConfig.from_settings(Settings(environment="test")) is None
    config = PushConfig.from_settings(
        Settings(
            environment="staging",
            push_webhook_base_url="https://staging.example/",
            push_channel_ttl_hours=48,
        )
    )
    assert config is not None
    assert config.google_address == "https://staging.example/api/v1/webhooks/google"
    assert config.channel_ttl == timedelta(hours=48)


# --- watch and stop calls ----------------------------------------------------------------------------


class _Tokens:
    def access_token(self) -> str:
        return "token"

    def refresh(self) -> str:
        return "token"


def _http(handler: httpx.MockTransport) -> ProviderHttp:
    return ProviderHttp(
        httpx.Client(transport=handler),
        _Tokens(),
        now=lambda: NOW,
        sleep=lambda _s: None,
        rand=lambda: 0.0,
    )


def test_the_watch_body_asks_for_a_web_hook_until_the_expiry() -> None:
    body = watch_body(REQUEST)
    assert body["type"] == "web_hook" and body["token"] == "secret-token"
    assert int(body["expiration"]) == int((NOW + timedelta(days=7)).timestamp() * 1000)
    assert "secret-token" not in repr(REQUEST)


def test_the_granted_expiry_is_googles_not_the_requested_one() -> None:
    granted = NOW + timedelta(hours=1)
    body = {
        "id": "chan-1",
        "resourceId": "res-1",
        "expiration": str(int(granted.timestamp() * 1000)),
    }
    assert opened_channel(body, REQUEST).expires_at == granted
    assert expiration_of(None, NOW) == NOW
    with pytest.raises(MalformedResponseError):
        opened_channel({"id": "another", "resourceId": "res-1"}, REQUEST)
    with pytest.raises(MalformedResponseError):
        opened_channel({"id": "chan-1"}, REQUEST)


def test_calendar_watches_one_calendar_and_stops_by_channel_and_resource() -> None:
    seen: list[tuple[str, str, dict[str, str]]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        seen.append((request.method, request.url.path, body))  # path is decoded
        if request.url.path.endswith("/watch"):
            return httpx.Response(200, json={**body, "resourceId": "res-1"})
        return httpx.Response(204)

    connector = GoogleCalendarConnector(_http(httpx.MockTransport(handler)))
    source = SourceRef(USER, USER, "group@calendar.example")
    opened = connector.open_push_channel(source, REQUEST)
    assert opened.resource_id == "res-1"
    connector.stop_push_channel("chan-1", "res-1")
    assert [(m, p) for m, p, _ in seen] == [
        ("POST", "/calendar/v3/calendars/group@calendar.example/events/watch"),
        ("POST", "/calendar/v3/channels/stop"),
    ]
    assert seen[1][2] == {"id": "chan-1", "resourceId": "res-1"}


def test_drive_watches_the_change_list_from_a_fresh_start_token() -> None:
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(f"{request.method} {request.url.path}?{request.url.query.decode()}")
        if request.url.path.endswith("startPageToken"):
            return httpx.Response(200, json={"startPageToken": "42"})
        if request.url.path.endswith("/changes/watch"):
            return httpx.Response(200, json={**json.loads(request.content), "resourceId": "r"})
        return httpx.Response(
            404, json={"error": {"code": 404, "errors": [{"reason": "notFound"}]}}
        )

    connector = GoogleDriveConnector(_http(httpx.MockTransport(handler)))
    connector.open_push_channel(SourceRef(USER, USER, "1PlanDocA"), REQUEST)
    assert seen[0] == "GET /drive/v3/changes/startPageToken?"
    assert seen[1].startswith("POST /drive/v3/changes/watch?pageToken=42")
    with pytest.raises(NotFoundProviderError):
        connector.stop_push_channel("chan-1", "r")  # already gone at Google


# --- Pub/Sub OIDC tokens ----------------------------------------------------------------------------

AUDIENCE = "https://staging.example/api/v1/webhooks/pubsub"
PUSH_ACCOUNT = "gmail-push@mock-project.iam.gserviceaccount.com"


def _claims(**overrides: Any) -> dict[str, Any]:
    claims: dict[str, Any] = {
        "iss": "https://accounts.google.com",
        "aud": AUDIENCE,
        "email": PUSH_ACCOUNT,
        "email_verified": True,
        "sub": "1",
        "iat": int(NOW.timestamp()),
        "exp": int((NOW + timedelta(hours=1)).timestamp()),
    }
    claims.update(overrides)
    return claims


class _Keys:
    """A JWKS endpoint serving the signer's key; counts fetches and can fail."""

    def __init__(self, signer: Signer) -> None:
        self.signer, self.fetches, self.down = signer, 0, False

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.fetches += 1
        if self.down:
            return httpx.Response(503)
        return httpx.Response(
            200, json=self.signer.jwks(), headers={"Cache-Control": "max-age=600"}
        )


@pytest.fixture
def signer() -> Signer:
    return Signer()


@pytest.fixture
def keys(signer: Signer) -> _Keys:
    return _Keys(signer)


@pytest.fixture
def verifier(keys: _Keys) -> OidcVerifier:
    return OidcVerifier(
        jwks_url="https://keys.example/certs",
        audience=AUDIENCE,
        service_account=PUSH_ACCOUNT,
        http=httpx.Client(transport=httpx.MockTransport(keys)),
    )


def test_a_google_signed_push_token_is_accepted(signer: Signer, verifier: OidcVerifier) -> None:
    assert verifier.verify(signer.sign(_claims()), NOW)["email"] == PUSH_ACCOUNT
    # The bare issuer form is Google's too.
    assert verifier.verify(signer.sign(_claims(iss="accounts.google.com")), NOW)


@pytest.mark.parametrize(
    ("claims", "code"),
    [
        (_claims(iss="https://evil.example"), "wrong_issuer"),
        (_claims(aud="https://other.example/hook"), "wrong_audience"),
        (_claims(exp=int((NOW - timedelta(minutes=1)).timestamp())), "expired"),
        (_claims(iat=int((NOW + timedelta(minutes=5)).timestamp())), "not_yet_valid"),
        (_claims(email="someone@else.example"), "wrong_email"),
        (_claims(email_verified=False), "email_unverified"),
        (_claims(exp="soon"), "malformed"),
    ],
)
def test_claims_that_are_not_ours_are_rejected(
    signer: Signer, verifier: OidcVerifier, claims: dict[str, Any], code: str
) -> None:
    with pytest.raises(TokenRejectedError) as raised:
        verifier.verify(signer.sign(claims), NOW)
    assert raised.value.code == code


def test_a_forged_signature_or_algorithm_is_rejected(
    signer: Signer, verifier: OidcVerifier
) -> None:
    with pytest.raises(TokenRejectedError, match="bad_signature"):
        verifier.verify(signer.sign(_claims(), forged=True), NOW)
    header = b64url(json.dumps({"alg": "none", "kid": "x"}).encode())
    payload = b64url(json.dumps(_claims()).encode())
    with pytest.raises(TokenRejectedError, match="bad_algorithm"):
        verifier.verify(f"{header}.{payload}.", NOW)
    for broken in ("", "a.b", "!!!.???.***"):
        with pytest.raises(TokenRejectedError, match="malformed"):
            verifier.verify(broken, NOW)


def test_keys_are_cached_and_fetched_again_for_a_new_key_id(
    keys: _Keys, verifier: OidcVerifier
) -> None:
    first = keys.signer
    verifier.verify(first.sign(_claims()), NOW)
    verifier.verify(first.sign(_claims()), NOW + timedelta(minutes=5))
    assert keys.fetches == 1  # cached for max-age
    keys.signer = Signer()  # Google rotated its keys
    with pytest.raises(TokenRejectedError, match="unknown_key"):
        verifier.verify(keys.signer.sign(_claims()), NOW + timedelta(seconds=30))  # within a minute
    later = NOW + timedelta(minutes=2)
    assert verifier.verify(keys.signer.sign(_claims(iat=int(later.timestamp()))), later)
    assert keys.fetches == 2


def test_without_keys_the_push_is_unavailable_not_rejected(
    keys: _Keys, verifier: OidcVerifier
) -> None:
    keys.down = True
    with pytest.raises(KeysUnavailableError):
        verifier.verify(keys.signer.sign(_claims()), NOW)


def test_the_bearer_token_is_required() -> None:
    for header in (None, "", "Basic abc", "Bearer ", "Bearer " + "x" * 5000):
        with pytest.raises(TokenRejectedError):
            bearer_token(header)
    assert bearer_token("Bearer abc.def.ghi") == "abc.def.ghi"


def test_a_gmail_push_envelope_is_parsed_without_keeping_the_address() -> None:
    data = base64.b64encode(json.dumps({"emailAddress": "a@b.example", "historyId": 9}).encode())
    body = json.dumps({"message": {"data": data.decode(), "messageId": "42"}}).encode()
    push = pubsub_push(body)
    assert push is not None and (push.message_id, push.history_id) == ("42", 9)
    assert "a@b.example" not in repr(push)
    assert pubsub_push(b"not json") is None
    assert pubsub_push(json.dumps({"message": {"data": "e30=", "messageId": "1"}}).encode()) is None
    assert hash_address(" A@B.example ") == hashlib.sha256(b"a@b.example").hexdigest()
