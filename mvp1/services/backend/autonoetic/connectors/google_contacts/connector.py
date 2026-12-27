"""Read-only Google Contacts connector, through the People API (MVP3 M3-03; REQ-4.6-04).

Scope: ``contacts.readonly`` only (docs/connectors/google-contacts-checklist.md), added to the
Google connection by incremental consent. The user's contacts are one source per Google
account (``provider_container_id`` = ``people/me``).

* **Fields.** Every request asks for ``personFields=names,emailAddresses,organizations`` and
  nothing else, and :func:`autonoetic.contacts.normalize.minimize_person` keeps only the values
  of those three fields: a field Google sends anyway never passes this module (REQ-4.6-04).
* **Listing.** ``people.connections.list`` with ``requestSyncToken=true``, at most 1,000 a page,
  following ``nextPageToken``; the last page carries ``nextSyncToken``.
* **Cursor.** The People sync token. A poll sends it back and gets only the contacts changed
  since, a deleted one with ``metadata.deleted``.
* **Expired token.** Google lets a sync token live for 7 days. Its 400 ``FAILED_PRECONDITION``
  with the ``EXPIRED_SYNC_TOKEN`` reason is ``CursorInvalidError``: the runner clears the cursor
  and runs one budgeted full listing (SRS Table 15, REQ-4.2-16).
* **Deletion.** A person with ``metadata.deleted`` is a provider deletion; its envelope has no
  content. A contact Google stops returning altogether is caught by the hourly reconciliation.

Errors: 429, 5xx and ``RESOURCE_EXHAUSTED`` are retried; any other 403 marks the source
``permission_lost``. People has no push notifications: the source is polled.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import httpx
from autonoetic_contracts.connectors import ItemKind, Provider, SourceItemEnvelope
from autonoetic_contracts.enums import SourceAuthority
from pydantic import ValidationError

from autonoetic.connectors.sdk.errors import (
    CursorInvalidError,
    MalformedResponseError,
    ProviderError,
    RetryableProviderError,
)
from autonoetic.connectors.sdk.http import ProviderHttp
from autonoetic.connectors.sdk.types import (
    Capability,
    ChannelRequest,
    Cursor,
    DisconnectChoice,
    ItemFailure,
    OpenedChannel,
    SelectableSource,
    SourceRef,
    SyncBudget,
    SyncResult,
)
from autonoetic.contacts.normalize import minimize_person

# Read-only access to the user's contacts (checklist, "Requested scopes").
CONTACTS_READONLY_SCOPE = "https://www.googleapis.com/auth/contacts.readonly"
CURSOR_TYPE = "people_sync_token"
SOURCE_TYPE = "contacts"
CONTAINER_ID = "people/me"
# The only person fields ever asked for (REQ-4.6-04).
PERSON_FIELDS = "names,emailAddresses,organizations"
EXPIRED_SYNC_TOKEN = "EXPIRED_SYNC_TOKEN"  # noqa: S105 (an error reason, not a secret)
RATE_LIMIT_STATUSES = frozenset({"RESOURCE_EXHAUSTED"})
RATE_LIMIT_REASONS = frozenset(
    {"rateLimitExceeded", "userRateLimitExceeded", "quotaExceeded", "RATE_LIMIT_EXCEEDED"}
)


@dataclass(frozen=True)
class GoogleContactsConfig:
    api_base: str = "https://people.googleapis.com/v1"
    page_size: int = 1000  # connections.list maximum


def _reasons(body: Any) -> tuple[str | None, set[str]]:
    """The ``google.rpc.Status`` status and every reason in the error (both error shapes)."""
    if not isinstance(body, dict) or not isinstance(body.get("error"), dict):
        return None, set()
    error = body["error"]
    reasons: set[str] = set()
    for detail in error.get("details") or []:
        if isinstance(detail, dict) and isinstance(detail.get("reason"), str):
            reasons.add(detail["reason"])
    for entry in error.get("errors") or []:
        if isinstance(entry, dict) and isinstance(entry.get("reason"), str):
            reasons.add(entry["reason"])
    status = error.get("status") if isinstance(error.get("status"), str) else None
    return status, reasons


def classify_people(response: httpx.Response, body: Any) -> ProviderError | None:
    """People specifics: an expired sync token forces a full resync, and a quota error is
    retried."""
    status, reasons = _reasons(body)
    if response.status_code == 400 and EXPIRED_SYNC_TOKEN in reasons:
        return CursorInvalidError("expired_sync_token")
    if response.status_code == 403 and (
        status in RATE_LIMIT_STATUSES or reasons & RATE_LIMIT_REASONS
    ):
        return RetryableProviderError("rate_limited")
    return None


def parse_time(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def _updated(person: Mapping[str, Any]) -> datetime | None:
    """The newest ``updateTime`` of the person's sources."""
    sources = (person.get("metadata") or {}).get("sources") or []
    times = [parse_time(s.get("updateTime")) for s in sources if isinstance(s, dict)]
    found = [t for t in times if t is not None]
    return max(found) if found else None


class GoogleContactsConnector:
    provider = Provider.GOOGLE_CONTACTS
    cursor_type = CURSOR_TYPE

    def __init__(self, http: ProviderHttp, config: GoogleContactsConfig | None = None) -> None:
        self._http = http
        self._config = config or GoogleContactsConfig()

    def required_scopes(self, capability: Capability) -> list[str]:
        if capability is Capability.WRITE:
            raise NotImplementedError("the product never writes contacts")
        return [CONTACTS_READONLY_SCOPE]

    def list_selectable_sources(self) -> list[SelectableSource]:
        return [
            SelectableSource(
                provider_container_id=CONTAINER_ID,
                display_name="Google Contacts",
                source_type=SOURCE_TYPE,
                primary=True,
            )
        ]

    def initial_sync(self, source: SourceRef, budget: SyncBudget) -> SyncResult:
        """Every contact, with a sync token for the next poll."""
        return self._list(source, None, budget)

    def incremental_sync(self, source: SourceRef, cursor: Cursor, budget: SyncBudget) -> SyncResult:
        """The contacts changed since the sync token, deletions included."""
        if cursor.cursor_type != CURSOR_TYPE or not cursor.value:
            raise CursorInvalidError("cursor_unreadable")
        return self._list(source, cursor.value, budget)

    def reconcile(self, source: SourceRef) -> SyncResult:
        return self.initial_sync(source, SyncBudget())

    def _list(self, source: SourceRef, token: str | None, budget: SyncBudget) -> SyncResult:
        url = f"{self._config.api_base}/people/me/connections"
        base: dict[str, str | int | bool] = {
            "personFields": PERSON_FIELDS,
            "pageSize": self._config.page_size,
            "requestSyncToken": True,
        }
        if token is not None:
            base["syncToken"] = token
        result = SyncResult()
        page_token: str | None = None
        for _ in range(budget.max_pages):
            params = dict(base)
            if page_token:
                params["pageToken"] = page_token
            body = self._http.get_json(url, params)
            for raw in _connections(body):
                try:
                    result.items.append(self.normalize(raw, source))
                except MalformedResponseError as exc:
                    name = raw.get("resourceName")
                    item_id = name if isinstance(name, str) else None
                    result.item_failures.append(ItemFailure(item_id, "malformed", exc.code))
                if len(result.items) >= budget.max_items:
                    result.complete = False
                    return result
            page_token = body.get("nextPageToken")
            if not page_token:
                sync_token = body.get("nextSyncToken")
                if not isinstance(sync_token, str) or not sync_token:
                    raise MalformedResponseError("no_sync_token", "the last page had no token")
                result.next_cursor = Cursor(CURSOR_TYPE, sync_token)
                return result
        result.complete = False  # page budget reached: the cursor stays where it was
        return result

    def normalize(self, raw: Mapping[str, Any], source: SourceRef) -> SourceItemEnvelope:
        name = raw.get("resourceName")
        if not isinstance(name, str) or not name.startswith("people/") or len(name) > 128:
            raise MalformedResponseError("contact_without_resource_name")
        deleted = bool((raw.get("metadata") or {}).get("deleted"))
        etag = raw.get("etag")
        try:
            return SourceItemEnvelope(
                provider=Provider.GOOGLE_CONTACTS,
                provider_item_id=name,
                item_kind=ItemKind.CONTACT,
                provider_version=etag if isinstance(etag, str) else None,
                provider_modified_at=_updated(raw),
                # Names, addresses and organizations only; a deleted contact carries nothing.
                structured=None if deleted else minimize_person(raw).as_structured(),
                participants=[],
                deleted=deleted,
                # The user's own address book: their own statement of who is who.
                default_authority=SourceAuthority.SYSTEM_OF_RECORD,
                origin_fingerprint=f"google_contacts:{source.provider_container_id}:{name}",
            )
        except (ValidationError, ValueError) as exc:
            raise MalformedResponseError("invalid_contact", str(exc)[:200]) from exc

    def open_push_channel(self, source: SourceRef, request: ChannelRequest) -> OpenedChannel:
        raise NotImplementedError("the People API has no push notifications; contacts are polled")

    def stop_push_channel(self, channel_id: str, resource_id: str | None) -> None:
        raise NotImplementedError("the People API has no push notifications; contacts are polled")

    def on_disconnect(self, source: SourceRef, choice: DisconnectChoice) -> None:
        return None  # nothing to stop at Google; token revocation is an SDK step


def _connections(body: Any) -> list[dict[str, Any]]:
    if not isinstance(body, dict):
        raise MalformedResponseError("malformed_body", "expected a JSON object")
    people = body.get("connections", [])
    if not isinstance(people, list):
        raise MalformedResponseError("malformed_body", "connections is not a list")
    return [person for person in people if isinstance(person, dict)]
