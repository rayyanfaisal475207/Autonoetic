"""MVP3 M3-03 Google Contacts pieces that need no database: the field minimization
(REQ-4.6-04: names, email addresses and organizations only), the connector's requests, sync
token and deletion envelopes, its classification of People errors, and a contact's mentions."""

from datetime import UTC, datetime
from typing import Any
from urllib.parse import parse_qs
from uuid import UUID

import httpx
import pytest

from autonoetic.connectors.google_contacts.connector import (
    CURSOR_TYPE,
    PERSON_FIELDS,
    GoogleContactsConfig,
    GoogleContactsConnector,
    classify_people,
)
from autonoetic.connectors.sdk.errors import (
    CursorInvalidError,
    MalformedResponseError,
    PermissionProviderError,
    RetryableProviderError,
)
from autonoetic.connectors.sdk.http import ProviderHttp
from autonoetic.connectors.sdk.types import Capability, Cursor, SourceRef, SyncBudget
from autonoetic.contacts.normalize import (
    KEPT_KEYS,
    ContactFormatError,
    from_structured,
    minimize_person,
)
from autonoetic.identity.mentions import Origin, SourceType, contact_mentions

USER = UUID("01890000-0000-7000-8000-000000000003")
SOURCE = SourceRef(USER, USER, "people/me")
BASE = "https://people.test/v1"
ITEM = UUID("01890000-0000-7000-8000-0000000000c1")
AT = datetime(2026, 3, 1, tzinfo=UTC)

SANA = {
    "resourceName": "people/c1",
    "etag": "%abc",
    "metadata": {
        "sources": [{"type": "CONTACT", "id": "1", "updateTime": "2026-02-14T10:05:00.000Z"}],
        "objectType": "PERSON",
    },
    "names": [
        {"metadata": {"primary": False}, "displayName": "Sana J."},
        {"metadata": {"primary": True}, "displayName": "Dr. Sana  Javed", "givenName": "Sana"},
    ],
    "emailAddresses": [
        {"value": "Sana.Javed@Example.edu", "type": "work", "metadata": {"primary": True}},
        {"value": "sana.javed@example.edu", "type": "other"},  # the same address again
        {"value": "not an address"},
        {"value": "sana@home.example.com", "type": "home"},
    ],
    "organizations": [{"name": "Example University", "title": "Professor", "department": "CS"}],
    "phoneNumbers": [{"value": "+92 300 5550101"}],
    "birthdays": [{"date": {"year": 1984, "month": 4, "day": 17}}],
    "addresses": [{"formattedValue": "House 7, Street 9"}],
    "biographies": [{"value": "prefers calls after six"}],
}


class _Tokens:
    def access_token(self) -> str:
        return "token"

    def refresh(self) -> str:
        return "token"


def _connector(handler: Any, page_size: int = 1000) -> GoogleContactsConnector:
    http = ProviderHttp(
        httpx.Client(transport=httpx.MockTransport(handler)),
        _Tokens(),
        now=lambda: AT,
        sleep=lambda _s: None,
        classify=classify_people,
        rand=lambda: 0.0,
    )
    return GoogleContactsConnector(http, GoogleContactsConfig(api_base=BASE, page_size=page_size))


def _status_error(code: int, status: str, reason: str | None = None) -> httpx.Response:
    error: dict[str, Any] = {"code": code, "message": "x", "status": status}
    if reason:
        error["details"] = [{"@type": "type.googleapis.com/google.rpc.ErrorInfo", "reason": reason}]
    return httpx.Response(code, json={"error": error})


# --- minimization --------------------------------------------------------------------------------


def test_only_names_addresses_and_organization_names_are_kept() -> None:
    fields = minimize_person(SANA)
    # Primary first, whitespace folded, the same address once, an invalid one dropped.
    assert fields.names == ("Dr. Sana Javed", "Sana J.")
    assert fields.emails == ("sana.javed@example.edu", "sana@home.example.com")
    assert fields.organizations == ("Example University",)
    structured = fields.as_structured()
    assert set(structured) == set(KEPT_KEYS)
    text = repr(structured)
    for dropped in ("5550101", "1984", "Street 9", "after six", "Professor", "work", 'home"'):
        assert dropped not in text


def test_a_name_without_display_form_is_built_from_its_parts() -> None:
    fields = minimize_person({"names": [{"givenName": "Ali", "familyName": "Khan"}]})
    assert fields.names == ("Ali Khan",) and fields.emails == () and fields.display_name


def test_the_sink_accepts_only_the_minimized_record() -> None:
    assert from_structured(minimize_person(SANA).as_structured()).emails[0] == (
        "sana.javed@example.edu"
    )
    with pytest.raises(ContactFormatError):
        from_structured({**minimize_person(SANA).as_structured(), "phoneNumbers": ["1"]})
    with pytest.raises(ContactFormatError):
        from_structured({"names": "Sana", "emails": [], "organizations": []})


# --- the connector -------------------------------------------------------------------------------


def test_full_listing_asks_for_three_fields_and_keeps_the_sync_token() -> None:
    seen: list[dict[str, list[str]]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        query = parse_qs(request.url.query.decode())
        seen.append(query)
        if "pageToken" not in query:
            return httpx.Response(200, json={"connections": [SANA], "nextPageToken": "p2"})
        deleted = {"resourceName": "people/c2", "metadata": {"deleted": True}}
        return httpx.Response(200, json={"connections": [deleted], "nextSyncToken": "tok-1"})

    result = _connector(handler).initial_sync(SOURCE, SyncBudget())
    assert all(q["personFields"] == [PERSON_FIELDS] for q in seen)
    assert seen[0]["requestSyncToken"] == ["true"] and seen[1]["pageToken"] == ["p2"]
    assert "syncToken" not in seen[0]
    assert result.next_cursor == Cursor(CURSOR_TYPE, "tok-1")
    sana, gone = result.items
    assert sana.provider_item_id == "people/c1" and sana.provider_version == "%abc"
    assert sana.provider_modified_at == datetime(2026, 2, 14, 10, 5, tzinfo=UTC)
    assert set(sana.structured or {}) == set(KEPT_KEYS)
    assert gone.deleted and gone.structured is None


def test_a_poll_sends_the_token_and_an_expired_one_forces_a_full_sync() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        query = parse_qs(request.url.query.decode())
        assert query["syncToken"] == ["old"]
        return _status_error(400, "FAILED_PRECONDITION", "EXPIRED_SYNC_TOKEN")

    with pytest.raises(CursorInvalidError):
        _connector(handler).incremental_sync(SOURCE, Cursor(CURSOR_TYPE, "old"), SyncBudget())
    with pytest.raises(CursorInvalidError):
        _connector(handler).incremental_sync(SOURCE, Cursor("other", "x"), SyncBudget())


def test_a_listing_without_a_sync_token_is_malformed() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"connections": [SANA]})

    with pytest.raises(MalformedResponseError):
        _connector(handler).initial_sync(SOURCE, SyncBudget())


def test_a_person_without_a_resource_name_is_an_item_failure() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, json={"connections": [{"names": [{"displayName": "x"}]}, SANA],
                       "nextSyncToken": "t"},
        )  # fmt: skip

    result = _connector(handler).initial_sync(SOURCE, SyncBudget())
    assert [i.provider_item_id for i in result.items] == ["people/c1"]
    assert result.item_failures[0].error_code == "contact_without_resource_name"


def test_the_page_budget_leaves_the_cursor_where_it_was() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"connections": [SANA], "nextPageToken": "more"})

    result = _connector(handler).initial_sync(SOURCE, SyncBudget(max_pages=2))
    assert result.complete is False and result.next_cursor is None


def test_people_errors_are_classified() -> None:
    expired = _status_error(400, "FAILED_PRECONDITION", "EXPIRED_SYNC_TOKEN")
    assert isinstance(classify_people(expired, expired.json()), CursorInvalidError)
    quota = _status_error(403, "RESOURCE_EXHAUSTED")
    assert isinstance(classify_people(quota, quota.json()), RetryableProviderError)
    other = _status_error(400, "INVALID_ARGUMENT")
    assert classify_people(other, other.json()) is None  # the default: dead-lettered

    def denied(request: httpx.Request) -> httpx.Response:
        return _status_error(403, "PERMISSION_DENIED", "ACCESS_TOKEN_SCOPE_INSUFFICIENT")

    with pytest.raises(PermissionProviderError):
        _connector(denied).initial_sync(SOURCE, SyncBudget())


def test_writes_and_push_are_not_offered() -> None:
    connector = _connector(lambda r: httpx.Response(500))
    assert connector.required_scopes(Capability.READ) == [
        "https://www.googleapis.com/auth/contacts.readonly"
    ]
    assert [s.provider_container_id for s in connector.list_selectable_sources()] == ["people/me"]


# --- mentions ------------------------------------------------------------------------------------


def test_a_contact_is_one_mention_per_address_under_its_primary_name() -> None:
    mentions = contact_mentions(
        names=["Dr. Sana Javed", "Sana J."],
        emails=["sana.javed@example.edu", "sana@home.example.com"],
        item_id=ITEM,
        observed_at=AT,
    )
    assert [(m.name, m.email) for m in mentions] == [
        ("Dr. Sana Javed", "sana.javed@example.edu"),
        ("Dr. Sana Javed", "sana@home.example.com"),
        ("Sana J.", None),
    ]
    assert all(m.source_type is SourceType.CONTACTS and m.origin is Origin.OBSERVATION
               and m.source_item_id == ITEM for m in mentions)  # fmt: skip


def test_a_mailbox_in_a_contact_never_carries_the_persons_name() -> None:
    mixed = contact_mentions(
        names=["Ali Khan"], emails=["ali@x.example.com", "info@x.example.com"],
        item_id=ITEM, observed_at=AT,
    )  # fmt: skip
    assert [(m.name, m.email, m.is_role_account) for m in mixed] == [
        ("Ali Khan", "ali@x.example.com", False),
        (None, "info@x.example.com", True),
    ]
    only = contact_mentions(
        names=["Harris Plumbing", "Harris"], emails=["jobs@harris.example.com"],
        item_id=ITEM, observed_at=AT,
    )  # fmt: skip
    assert [(m.name, m.email) for m in only] == [("Harris Plumbing", "jobs@harris.example.com")]


def test_a_contact_without_address_is_its_name_and_the_users_address_is_the_user() -> None:
    named = contact_mentions(names=["Ayesha Malik"], emails=[], item_id=ITEM, observed_at=AT)
    assert [(m.name, m.email) for m in named] == [("Ayesha Malik", None)]
    mine = contact_mentions(
        names=["Me"], emails=["Student@Example.edu"], item_id=ITEM, observed_at=AT,
        self_addresses={"student@example.edu"},
    )  # fmt: skip
    assert mine[0].is_self and mine[0].email == "student@example.edu"
    assert contact_mentions(names=[], emails=[], item_id=ITEM, observed_at=AT) == []
