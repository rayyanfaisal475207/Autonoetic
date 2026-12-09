"""MVP2 11 push pieces that need no database: notification parsing, token comparison, channel
timing, and the Calendar and Drive watch and stop calls."""

import hashlib
import json
from datetime import UTC, datetime, timedelta
from uuid import UUID

import httpx
import pytest

from autonoetic.config import Settings
from autonoetic.connectors.google_calendar.connector import GoogleCalendarConnector
from autonoetic.connectors.google_drive.connector import GoogleDriveConnector
from autonoetic.connectors.sdk.channels import expiration_of, opened_channel, watch_body
from autonoetic.connectors.sdk.errors import MalformedResponseError, NotFoundProviderError
from autonoetic.connectors.sdk.http import ProviderHttp
from autonoetic.connectors.sdk.types import ChannelRequest, SourceRef
from autonoetic.push.channels import PushConfig, hash_token, renew_at, retry_after
from autonoetic.push.inbound import channel_notice, token_matches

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
