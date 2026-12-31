"""GitHub connector pieces without a database (MVP3 M3-04): the allow-list, the App JWT, the
read-only checks, error classification, the REST cursor and webhook verification."""

import base64
import hashlib
import hmac
import json
from dataclasses import fields
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from autonoetic.connectors.github.app_auth import (
    READ_PERMISSIONS,
    InstallationTokens,
    app_jwt,
    check_read_only,
)
from autonoetic.connectors.github.connector import (
    CURSOR_TYPE,
    classify_github,
    read_cursor,
    write_cursor,
)
from autonoetic.connectors.sdk.errors import (
    AuthProviderError,
    CursorInvalidError,
    PermissionProviderError,
    RetryableProviderError,
)
from autonoetic.connectors.sdk.types import Cursor
from autonoetic.github.inbound import parse_delivery, signature_valid
from autonoetic.github.normalize import (
    STRUCTURED_KEYS,
    RepoFormatError,
    RepoItem,
    from_structured,
    minimize,
)
from autonoetic.github.sink import item_title, record_values, status_sentence

NOW = datetime(2026, 3, 16, 10, 0, tzinfo=UTC)
USER = {"login": "elena-p", "id": 1, "type": "User"}
BOT = {"login": "dependabot[bot]", "id": 2, "type": "Bot"}
# What GitHub returns that the product must never keep (REQ-4.6-05).
CODE_FIELDS = {
    "files": [{"filename": "a.py", "patch": "@@ -1 +1 @@\n-x\n+y"}],
    "stats": {"additions": 1, "deletions": 1, "total": 2},
    "diff": "diff --git a/a.py b/a.py",
    "diff_url": "https://github.com/o/r/pull/1.diff",
    "patch_url": "https://github.com/o/r/pull/1.patch",
    "head": {"sha": "a" * 40},
    "labels": [{"name": "bug"}],
    "reactions": {"+1": 3},
}
NEVER_KEPT = ("patch", "diff", "@@", "a.py", "additions", "labels", "reactions", "head")


def issue(**extra: Any) -> dict[str, Any]:
    return {
        "number": 41,
        "title": "Checkout test fails now and then",
        "body": "The payment step times out.",
        "state": "open",
        "state_reason": None,
        "user": USER,
        "assignees": [USER, {"login": "aisha-qa", "type": "User"}, BOT],
        "created_at": "2026-03-10T11:00:00Z",
        "updated_at": "2026-03-10T12:00:00Z",
        "closed_at": None,
        "html_url": "https://github.com/o/r/issues/41",
        **extra,
    }


def commit(**extra: Any) -> dict[str, Any]:
    return {
        "sha": "3f1c2a9b8d7e6f5a4b3c2d1e0f9a8b7c6d5e4f3a",
        "commit": {
            "author": {
                "name": "Elena P",
                "email": "Elena@Example.org",
                "date": "2026-03-09T15:00:00Z",
            },
            "committer": {
                "name": "GitHub",
                "email": "noreply@github.com",
                "date": "2026-03-09T15:05:00Z",
            },
            "message": "Retry the payment step\n\nTimes out less often.",
        },
        "author": USER,
        "html_url": "https://github.com/o/r/commit/3f1c",
        **extra,
    }


# --- the allow-list ------------------------------------------------------------------------


def test_only_the_allow_listed_fields_are_kept() -> None:
    kept = minimize("issue", issue(**CODE_FIELDS))
    text = json.dumps(kept.as_structured())
    assert not any(needle in text for needle in NEVER_KEPT)
    assert set(kept.as_structured()) == STRUCTURED_KEYS
    assert kept.assignee_logins == ("elena-p", "aisha-qa")  # the bot is no person
    pulled = minimize("commit", commit(**CODE_FIELDS))
    assert not any(n in json.dumps(pulled.as_structured()) for n in NEVER_KEPT)


def test_the_stored_columns_are_the_allow_list_minus_identity_evidence() -> None:
    """``github_items`` gets the record's fields; the git author's name and address are
    identity evidence only (``identity_observations``), never stored with the record."""
    item = minimize("commit", commit())
    columns = set(record_values(item))
    assert columns == {
        "kind", "item_key", "title", "body", "message", "state", "state_reason", "draft",
        "prerelease", "author_login", "assignee_logins", "provider_created_at",
        "provider_updated_at", "closed_at", "merged_at", "committed_at", "published_at",
        "html_url", "content_hash",
    }  # fmt: skip
    assert "Elena P" not in json.dumps(record_values(item), default=str)


def test_kinds_states_and_times() -> None:
    merged = minimize(
        "pull_request",
        issue(state="closed", merged_at="2026-03-11T09:00:00Z", draft=False, number=7),
    )
    assert merged.state == "merged" and merged.provider_item_id == "pull_request:7"
    assert minimize("issue", issue(state="closed", state_reason="not_planned")).state_reason == (
        "not_planned"
    )
    made = minimize("commit", commit())
    assert made.state == "committed" and made.committed_at == datetime(
        2026, 3, 9, 15, 5, tzinfo=UTC
    )
    assert made.author_email == "Elena@Example.org"  # lower-cased as an observation
    assert item_title(made) == "Retry the payment step"
    release = minimize(
        "release",
        {"tag_name": "v1.0", "name": "", "draft": False, "published_at": "2026-03-12T00:00:00Z"},
    )
    assert release.title == "v1.0" and release.state == "published"


def test_unusable_records_are_refused() -> None:
    with pytest.raises(RepoFormatError):
        minimize("issue", {"title": "no number", "state": "open"})
    with pytest.raises(RepoFormatError):
        minimize("commit", {"sha": "short", "commit": {}})
    with pytest.raises(RepoFormatError, match="draft release"):
        minimize("release", {"tag_name": "v2", "draft": True, "published_at": None})
    with pytest.raises(RepoFormatError):
        from_structured({**minimize("issue", issue()).as_structured(), "patch": "x"})


def test_relay_addresses_and_bots_name_nobody() -> None:
    relay = commit()
    relay["commit"]["author"]["email"] = "1+elena-p@users.noreply.github.com"
    assert minimize("commit", relay).author_email is None
    by_bot = commit(author=BOT)
    assert minimize("commit", by_bot).author_login is None


def test_structured_round_trip() -> None:
    item = minimize("issue", issue())
    assert from_structured(item.as_structured()) == item
    assert {f.name for f in fields(RepoItem)} == STRUCTURED_KEYS


def test_the_status_sentence_states_facts_only() -> None:
    sentence = status_sentence(
        minimize("issue", issue(state="closed", closed_at="2026-03-12T00:00:00Z"))
    )
    assert sentence == "Issue state: closed. Opened: 2026-03-10. Closed: 2026-03-12."
    for word in ("productiv", "effort", "fail", "lazy", "slow", "inactive"):
        assert word not in sentence.lower()


# --- the App -------------------------------------------------------------------------------


def _decode(part: str) -> Any:
    return json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))


def test_the_app_jwt_is_rs256_backdated_and_short() -> None:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    token = app_jwt("100000", key, NOW)
    head, claims, signature = token.split(".")
    assert _decode(head) == {"alg": "RS256", "typ": "JWT"}
    body = _decode(claims)
    assert body["iss"] == "100000"
    assert body["iat"] == int((NOW - timedelta(seconds=60)).timestamp())
    assert body["exp"] - body["iat"] <= 600
    key.public_key().verify(
        base64.urlsafe_b64decode(signature + "=" * (-len(signature) % 4)),
        f"{head}.{claims}".encode(),
        padding.PKCS1v15(),
        hashes.SHA256(),
    )


def test_only_read_permissions_pass() -> None:
    assert check_read_only(dict(READ_PERMISSIONS)) == []
    assert check_read_only({**READ_PERMISSIONS, "issues": "write"}) == ["issues:write"]
    assert check_read_only({"metadata": "read"}) == [
        "missing:issues",
        "missing:pull_requests",
        "missing:contents",
    ]


def _tokens(handler: Any) -> InstallationTokens:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return InstallationTokens(
        http=httpx.Client(transport=httpx.MockTransport(handler)),
        api_base="https://api.example",
        app_id="1",
        key=key,
        installation_id=9,
        now=lambda: NOW,
    )


def test_installation_tokens_ask_for_read_and_refuse_more() -> None:
    asked: list[Any] = []

    def granted(request: httpx.Request) -> httpx.Response:
        asked.append(json.loads(request.content))
        return httpx.Response(
            201,
            json={
                "token": "ghs_x",
                "expires_at": "2026-03-16T11:00:00Z",
                "permissions": dict(READ_PERMISSIONS),
            },
        )

    tokens = _tokens(granted)
    assert tokens.access_token() == "ghs_x" and tokens.access_token() == "ghs_x"
    assert asked == [{"permissions": dict(READ_PERMISSIONS)}]  # cached for the hour

    def wider(request: httpx.Request) -> httpx.Response:
        body = {"token": "ghs_y", "expires_at": "2026-03-16T11:00:00Z",
                "permissions": {**READ_PERMISSIONS, "contents": "write"}}  # fmt: skip
        return httpx.Response(201, json=body)

    with pytest.raises(PermissionProviderError, match="token_not_read_only"):
        _tokens(wider).access_token()


@pytest.mark.parametrize(
    ("status", "error"),
    [
        (404, AuthProviderError),
        (403, AuthProviderError),
        (401, AuthProviderError),
        (422, PermissionProviderError),
        (503, RetryableProviderError),
    ],  # fmt: skip
)
def test_a_refused_token_is_classified(status: int, error: type[Exception]) -> None:
    with pytest.raises(error):
        _tokens(lambda _: httpx.Response(status, json={"message": "no"})).access_token()


# --- classification and the cursor ---------------------------------------------------------


def test_rate_limits_are_retried_and_other_403s_are_not() -> None:
    reset = int((NOW + timedelta(seconds=30)).timestamp())
    primary = httpx.Response(
        403,
        headers={
            "x-ratelimit-remaining": "0",
            "x-ratelimit-reset": str(reset),
            "date": "Mon, 16 Mar 2026 10:00:00 GMT",
        },  # fmt: skip
    )
    found = classify_github(primary, {"message": "API rate limit exceeded"})
    assert isinstance(found, RetryableProviderError) and found.retry_after_s == 30
    secondary = httpx.Response(429, headers={"retry-after": "7"})
    found = classify_github(secondary, {"message": "secondary rate limit"})
    assert isinstance(found, RetryableProviderError) and found.retry_after_s == 7
    assert classify_github(httpx.Response(403), {"message": "Resource not accessible"}) is None
    assert classify_github(httpx.Response(404), {}) is None


def test_the_rest_cursor_round_trips_and_refuses_garbage() -> None:
    times = {"issue": NOW, "pull_request": None, "commit": NOW - timedelta(days=1)}
    cursor = write_cursor(times)
    assert cursor.cursor_type == CURSOR_TYPE and read_cursor(cursor) == times
    assert read_cursor(None) == {"issue": None, "pull_request": None, "commit": None}
    for bad in (Cursor(CURSOR_TYPE, "nope"), Cursor("tasks_updated_min", "{}"),
                Cursor(CURSOR_TYPE, '{"v": 2}')):  # fmt: skip
        with pytest.raises(CursorInvalidError):
            read_cursor(bad)


# --- webhooks ------------------------------------------------------------------------------


def _sign(secret: str, body: bytes) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def test_the_signature_is_checked_against_the_raw_body() -> None:
    body = b'{"installation": {"id": 1}}'
    assert signature_valid("s", body, _sign("s", body))
    assert not signature_valid("s", body, _sign("other", body))
    assert not signature_valid("s", body + b" ", _sign("s", body))
    assert not signature_valid("s", body, None)
    assert not signature_valid("s", body, "sha1=" + "0" * 40)
    assert not signature_valid("s", body, _sign("s", body).upper())


def test_a_delivery_names_only_its_event_installation_and_repository() -> None:
    body = json.dumps(
        {
            "action": "opened",
            "installation": {"id": 5},
            "repository": {"full_name": "o/r"},
            "issue": {"title": "x"},
        }  # fmt: skip
    ).encode()
    headers = {"x-github-event": "issues", "x-github-delivery": "72d3162e-cc78-11e3-81ab"}
    delivery = parse_delivery(headers, body)
    assert delivery is not None
    assert (delivery.event, delivery.installation_id, delivery.repository) == ("issues", 5, "o/r")
    assert parse_delivery({**headers, "x-github-delivery": "bad id!"}, body) is None
    assert parse_delivery(headers, b"not json") is None
    assert parse_delivery({"x-github-delivery": "1"}, body) is None
