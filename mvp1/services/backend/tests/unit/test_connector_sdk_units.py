"""Connector SDK pieces that need no database or network."""

import base64
import hashlib
from datetime import UTC, datetime
from uuid import UUID

import httpx
import pytest

from autonoetic.connectors.google_calendar.connector import (
    GoogleCalendarConnector,
    classify_google,
)
from autonoetic.connectors.sdk.crypto import (
    DecryptionError,
    Keyring,
    KeyringError,
    new_key,
    token_aad,
)
from autonoetic.connectors.sdk.errors import (
    CollectionStoppedError,
    CursorInvalidError,
    MalformedResponseError,
    RetriesExhaustedError,
    RetryableProviderError,
)
from autonoetic.connectors.sdk.oauth import pkce_pair
from autonoetic.connectors.sdk.retry import (
    RetryPolicy,
    backoff_delay,
    call_with_retries,
    parse_retry_after,
    retry_guard,
)
from autonoetic.connectors.sdk.status import (
    InvalidTransitionError,
    SyncEvent,
    SyncState,
    transition,
)
from autonoetic.connectors.sdk.types import Capability, SourceRef, TokenSet

NOW = datetime(2026, 1, 5, 9, 0, tzinfo=UTC)
ACCOUNT = UUID("0190f5c9-0000-7000-8000-0000000000a1")

# --- retry -----------------------------------------------------------------------------------


def test_backoff_is_bounded_full_jitter() -> None:
    policy = RetryPolicy()
    assert backoff_delay(1, policy, lambda: 1.0) == 1
    assert backoff_delay(4, policy, lambda: 1.0) == 8
    assert backoff_delay(20, policy, lambda: 1.0) == 64  # cap
    assert backoff_delay(3, policy, lambda: 0.0) == 0


def test_retry_after_parsing() -> None:
    assert parse_retry_after("7", NOW) == 7
    assert parse_retry_after("Mon, 05 Jan 2026 09:00:30 GMT", NOW) == 30
    assert parse_retry_after("garbage", NOW) is None
    assert parse_retry_after(None, NOW) is None


def test_retries_until_success_and_honours_retry_after() -> None:
    calls, sleeps = [], []

    def flaky() -> str:
        calls.append(1)
        if len(calls) < 3:
            raise RetryableProviderError("http_429", retry_after_s=5)
        return "ok"

    assert (
        call_with_retries(flaky, policy=RetryPolicy(), sleep=sleeps.append, rand=lambda: 0.0)
        == "ok"
    )
    assert len(calls) == 3
    assert sleeps == [5, 5]


def test_retries_stop_after_five_attempts() -> None:
    calls = []

    def always() -> None:
        calls.append(1)
        raise RetryableProviderError("http_503")

    with pytest.raises(RetriesExhaustedError) as info:
        call_with_retries(always, policy=RetryPolicy(), sleep=lambda _: None, rand=lambda: 0.0)
    assert len(calls) == 5 and info.value.attempts == 5


def test_non_retryable_errors_are_not_retried() -> None:
    calls = []

    def broken() -> None:
        calls.append(1)
        raise MalformedResponseError("bad")

    with pytest.raises(MalformedResponseError):
        call_with_retries(broken, policy=RetryPolicy(), sleep=lambda _: None)
    assert len(calls) == 1


def test_permission_is_asked_again_before_every_retry() -> None:
    """REQ-4.2-09 (TC-4.2-03): the guard runs after each wait and before each retry, never
    before the first attempt; once it refuses, no further request is made."""
    calls: list[int] = []
    asked: list[int] = []

    def always() -> None:
        calls.append(1)
        raise RetryableProviderError("http_503")

    def allowed() -> None:
        asked.append(len(calls))

    with retry_guard(allowed), pytest.raises(RetriesExhaustedError):
        call_with_retries(always, policy=RetryPolicy(), sleep=lambda _: None, rand=lambda: 0.0)
    assert asked == [1, 2, 3, 4]  # before attempts 2..5, after the attempt that failed

    calls.clear()

    def stopped_after_two() -> None:
        if len(calls) >= 2:
            raise CollectionStoppedError("collection_stopped")

    with retry_guard(stopped_after_two), pytest.raises(CollectionStoppedError):
        call_with_retries(always, policy=RetryPolicy(), sleep=lambda _: None, rand=lambda: 0.0)
    assert len(calls) == 2  # the refusal stops the retries: no third request


def test_no_guard_outside_a_sync() -> None:
    calls: list[int] = []

    def always() -> None:
        calls.append(1)
        raise RetryableProviderError("http_503")

    with pytest.raises(RetriesExhaustedError):
        call_with_retries(always, policy=RetryPolicy(), sleep=lambda _: None, rand=lambda: 0.0)
    assert len(calls) == 5


# --- status ----------------------------------------------------------------------------------


def test_status_transitions() -> None:
    syncing = transition(SyncState.UP_TO_DATE, SyncEvent.START)
    assert transition(syncing, SyncEvent.SUCCEEDED) is SyncState.UP_TO_DATE
    assert transition(syncing, SyncEvent.AUTH_FAILED) is SyncState.REAUTH_REQUIRED
    assert transition(SyncState.REAUTH_REQUIRED, SyncEvent.REAUTHORIZED) is SyncState.CONNECTED
    with pytest.raises(InvalidTransitionError):
        transition(SyncState.REAUTH_REQUIRED, SyncEvent.START)  # must reconnect first
    with pytest.raises(InvalidTransitionError):
        transition(SyncState.ERROR, SyncEvent.SUCCEEDED)  # cannot skip the sync


# --- crypto ----------------------------------------------------------------------------------


def _keyring(active: str = "k1") -> Keyring:
    return Keyring.from_spec(f"k1:{new_key()},k2:{new_key()}", active)


def test_encrypt_round_trip_and_aad_binding() -> None:
    keyring = _keyring()
    key_id, blob = keyring.encrypt("ya29.secret-token", token_aad(ACCOUNT, "access"))
    assert b"secret-token" not in blob
    assert keyring.decrypt(key_id, blob, token_aad(ACCOUNT, "access")) == "ya29.secret-token"
    with pytest.raises(DecryptionError):
        keyring.decrypt(key_id, blob, token_aad(ACCOUNT, "refresh"))  # moved to another column
    tampered = blob[:-1] + bytes([blob[-1] ^ 1])
    with pytest.raises(DecryptionError):
        keyring.decrypt(key_id, tampered, token_aad(ACCOUNT, "access"))


def test_keyring_validation_and_secrecy() -> None:
    with pytest.raises(KeyringError):
        Keyring.from_spec(f"k1:{new_key()}", "missing")
    with pytest.raises(KeyringError):
        Keyring.from_spec("k1:c2hvcnQ", "k1")  # not 32 bytes
    keyring = _keyring()
    assert "k1" in repr(keyring) and new_key() not in repr(keyring)
    assert "secret" not in repr(TokenSet("secret", "refresh-secret", None, ()))


# --- PKCE ------------------------------------------------------------------------------------


def test_pkce_pair_is_s256() -> None:
    verifier, challenge = pkce_pair()
    assert 43 <= len(verifier) <= 128
    expected = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    )
    assert challenge == expected
    assert pkce_pair()[0] != verifier


# --- Google specifics ------------------------------------------------------------------------


def _response(status: int) -> httpx.Response:
    return httpx.Response(status, request=httpx.Request("GET", "https://example.test"))


def test_google_classification() -> None:
    rate = {"error": {"errors": [{"reason": "rateLimitExceeded"}]}}
    forbidden = {"error": {"errors": [{"reason": "forbidden"}]}}
    assert isinstance(classify_google(_response(403), rate), RetryableProviderError)
    assert classify_google(_response(403), forbidden) is None  # default: permission loss
    assert isinstance(classify_google(_response(410), {}), CursorInvalidError)


def test_normalize_event() -> None:
    connector = GoogleCalendarConnector(http=None)  # type: ignore[arg-type]
    source = SourceRef(ACCOUNT, ACCOUNT, "student@example.edu")
    raw = {
        "id": "evt1",
        "etag": '"7"',
        "status": "confirmed",
        "summary": "Meeting",
        "updated": "2026-01-02T10:00:00Z",
        "hangoutLink": "https://meet.example.com/x",
        "organizer": {"email": "boss@example.edu"},
        "attendees": [{"email": "me@example.edu", "self": True, "responseStatus": "accepted"}],
    }
    item = connector.normalize(raw, source)
    assert item.provider_item_id == "student@example.edu:evt1"
    assert item.structured is not None and "hangoutLink" not in item.structured
    assert [p.role.value for p in item.participants] == ["organizer", "attendee"]
    cancelled = connector.normalize({"id": "evt1", "status": "cancelled"}, source)
    assert cancelled.deleted and cancelled.structured is None
    instance = connector.normalize(
        {
            "id": "evt2_20260119T040000Z",
            "status": "cancelled",
            "recurringEventId": "evt2",
            "originalStartTime": {"dateTime": "2026-01-19T09:00:00+05:00"},
        },
        source,
    )
    assert not instance.deleted and instance.structured is not None
    assert instance.structured["recurringEventId"] == "evt2" and not instance.participants
    assert connector.required_scopes(Capability.READ) == [
        "https://www.googleapis.com/auth/calendar.calendarlist.readonly",
        "https://www.googleapis.com/auth/calendar.events.readonly",
    ]
    with pytest.raises(MalformedResponseError):
        connector.normalize({"summary": "no id"}, source)
