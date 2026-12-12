"""Reference read-only Google Calendar connector (Foundation 9).

Covers what the SDK contract suite needs: calendar listing, full and incremental event sync
with sync tokens, pagination, cancellation and recurring exceptions, and Google's error shapes.
MVP1 7 completes it: the provider-verification checklist, calendar selection UI, canonical
``calendar_events``, the minimization window and reconciliation.

Recurring events are kept as masters plus exceptions (``singleEvents=false``); occurrences are
never invented. A cancelled exception of a recurring event stays a record (its ID, master and
original start), because "this week's lecture is cancelled" is information; any other
cancellation is a provider deletion. Conference links are dropped.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from urllib.parse import quote

import httpx
from autonoetic_contracts.connectors import (
    ItemKind,
    ParticipantObservation,
    ParticipantRole,
    Provider,
    SourceItemEnvelope,
)
from autonoetic_contracts.enums import SourceAuthority
from pydantic import ValidationError

from autonoetic.connectors.sdk.channels import opened_channel, stop_body, watch_body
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

# Narrowest verified read combination (docs/connectors/google-calendar-checklist.md):
# calendarList.list accepts calendar.calendarlist.readonly; events.list accepts
# calendar.events.readonly, which covers every calendar the user can see (shared included).
CALENDAR_LIST_SCOPE = "https://www.googleapis.com/auth/calendar.calendarlist.readonly"
EVENTS_READ_SCOPE = "https://www.googleapis.com/auth/calendar.events.readonly"
READ_SCOPES = (CALENDAR_LIST_SCOPE, EVENTS_READ_SCOPE)
BROAD_READ_SCOPE = "https://www.googleapis.com/auth/calendar.readonly"  # fallback, not requested
CURSOR_TYPE = "calendar_sync_token"
RATE_LIMIT_REASONS = frozenset({"rateLimitExceeded", "userRateLimitExceeded", "quotaExceeded"})
KEPT_FIELDS = (
    "id",
    "status",
    "summary",
    "description",
    "location",
    "start",
    "end",
    "recurrence",
    "recurringEventId",
    "originalStartTime",
    "created",
    "updated",
    "iCalUID",
    "transparency",
    "visibility",
)

# Google guarantees only these on a cancelled exception of a recurring event.
CANCELLED_EXCEPTION_FIELDS = ("id", "status", "recurringEventId", "originalStartTime", "updated")


@dataclass(frozen=True)
class GoogleCalendarConfig:
    api_base: str = "https://www.googleapis.com/calendar/v3"
    page_size: int = 250
    time_min: str | None = None  # provisional minimization window (ISO timestamp), MVP1 7


def classify_google(response: httpx.Response, body: Any) -> ProviderError | None:
    """Google specifics: 403 with a rate-limit reason is retryable; 410 means full resync."""
    if response.status_code == 410:
        return CursorInvalidError("full_sync_required")
    if response.status_code == 403 and isinstance(body, dict):
        errors = (body.get("error") or {}).get("errors") or []
        reasons = {e.get("reason") for e in errors if isinstance(e, dict)}
        if reasons & RATE_LIMIT_REASONS:
            return RetryableProviderError("rate_limited")
    return None


class GoogleCalendarConnector:
    provider = Provider.GOOGLE_CALENDAR
    cursor_type = CURSOR_TYPE

    def __init__(self, http: ProviderHttp, config: GoogleCalendarConfig | None = None) -> None:
        self._http = http
        self._config = config or GoogleCalendarConfig()

    def required_scopes(self, capability: Capability) -> list[str]:
        if capability is Capability.WRITE:
            raise NotImplementedError("Calendar writes are MVP 4 (safe actions)")
        return list(READ_SCOPES)

    def list_selectable_sources(self) -> list[SelectableSource]:
        sources: list[SelectableSource] = []
        page_token: str | None = None
        while True:
            params: dict[str, str | int | bool] = {"maxResults": self._config.page_size}
            if page_token:
                params["pageToken"] = page_token
            body = self._http.get_json(f"{self._config.api_base}/users/me/calendarList", params)
            for entry in _items(body):
                if not isinstance(entry.get("id"), str):
                    continue
                sources.append(
                    SelectableSource(
                        provider_container_id=entry["id"],
                        display_name=str(
                            entry.get("summaryOverride") or entry.get("summary") or entry["id"]
                        ),
                        source_type="gcal_calendar",
                        primary=bool(entry.get("primary")),
                        access_role=entry.get("accessRole"),
                        time_zone=entry.get("timeZone")
                        if isinstance(entry.get("timeZone"), str)
                        else None,
                    )
                )
            page_token = body.get("nextPageToken")
            if not page_token:
                return sources

    def initial_sync(self, source: SourceRef, budget: SyncBudget) -> SyncResult:
        params: dict[str, str | int | bool] = {"showDeleted": True, "singleEvents": False}
        if self._config.time_min:
            params["timeMin"] = self._config.time_min
        return self._list_events(source, params, budget)

    def incremental_sync(self, source: SourceRef, cursor: Cursor, budget: SyncBudget) -> SyncResult:
        return self._list_events(source, {"syncToken": cursor.value, "singleEvents": False}, budget)

    def reconcile(self, source: SourceRef) -> SyncResult:
        return self.initial_sync(source, SyncBudget())

    def _list_events(
        self, source: SourceRef, base: dict[str, str | int | bool], budget: SyncBudget
    ) -> SyncResult:
        calendar = quote(source.provider_container_id, safe="")
        url = f"{self._config.api_base}/calendars/{calendar}/events"
        result = SyncResult()
        page_token: str | None = None
        for _ in range(budget.max_pages):
            params = {**base, "maxResults": self._config.page_size}
            if page_token:
                params["pageToken"] = page_token
            body = self._http.get_json(url, params)
            for raw in _items(body):
                try:
                    result.items.append(self.normalize(raw, source))
                except MalformedResponseError as exc:
                    item_id = raw.get("id") if isinstance(raw.get("id"), str) else None
                    result.item_failures.append(ItemFailure(item_id, "malformed", exc.code))
                if len(result.items) >= budget.max_items:
                    result.complete = False
                    return result
            page_token = body.get("nextPageToken")
            if not page_token:
                sync_token = body.get("nextSyncToken")
                if not isinstance(sync_token, str):
                    raise MalformedResponseError(
                        "missing_sync_token", "last page had no nextSyncToken"
                    )
                result.next_cursor = Cursor(CURSOR_TYPE, sync_token)
                return result
        result.complete = False  # page budget reached; the next run restarts the full sync
        return result

    def normalize(self, raw: Mapping[str, Any], source: SourceRef) -> SourceItemEnvelope:
        event_id = raw.get("id")
        if not isinstance(event_id, str) or not event_id:
            raise MalformedResponseError("event_without_id")
        cancelled = raw.get("status") == "cancelled"
        exception = cancelled and isinstance(raw.get("recurringEventId"), str)
        structured: dict[str, Any] | None
        if exception:
            structured = {k: raw[k] for k in CANCELLED_EXCEPTION_FIELDS if k in raw}
        else:
            structured = None if cancelled else {k: raw[k] for k in KEPT_FIELDS if k in raw}
        try:
            return SourceItemEnvelope(
                provider=Provider.GOOGLE_CALENDAR,
                provider_item_id=f"{source.provider_container_id}:{event_id}",
                item_kind=ItemKind.CALENDAR_EVENT,
                provider_version=raw.get("etag"),
                provider_modified_at=_parse_time(raw.get("updated")),
                structured=structured,
                participants=[] if cancelled else _participants(raw),
                deleted=cancelled and not exception,
                default_authority=SourceAuthority.SYSTEM_OF_RECORD,
                origin_fingerprint=f"google_calendar:{source.provider_container_id}:{event_id}",
            )
        except (ValidationError, ValueError) as exc:
            raise MalformedResponseError("invalid_event", str(exc)[:200]) from exc

    def open_push_channel(self, source: SourceRef, request: ChannelRequest) -> OpenedChannel:
        """``events.watch`` on the calendar (MVP2 11): Google then posts to the webhook when
        any of its events changes; the notification carries no event data."""
        calendar = quote(source.provider_container_id, safe="")
        body = self._http.post_json(
            f"{self._config.api_base}/calendars/{calendar}/events/watch", watch_body(request)
        )
        return opened_channel(body, request)

    def stop_push_channel(self, channel_id: str, resource_id: str | None) -> None:
        self._http.post_json(
            f"{self._config.api_base}/channels/stop", stop_body(channel_id, resource_id)
        )

    def on_disconnect(self, source: SourceRef, choice: DisconnectChoice) -> None:
        return None  # channels are stopped by autonoetic.push; token revocation is an SDK step


def _items(body: Any) -> list[dict[str, Any]]:
    if not isinstance(body, dict):
        raise MalformedResponseError("malformed_body", "expected a JSON object")
    items = body.get("items", [])
    if not isinstance(items, list):
        raise MalformedResponseError("malformed_body", "items is not a list")
    return [item for item in items if isinstance(item, dict)]


def _parse_time(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _participants(raw: Mapping[str, Any]) -> list[ParticipantObservation]:
    people: list[ParticipantObservation] = []
    organizer = raw.get("organizer")
    if isinstance(organizer, dict) and (organizer.get("email") or organizer.get("self")):
        people.append(
            ParticipantObservation(
                role=ParticipantRole.ORGANIZER,
                email=organizer.get("email"),
                display_name=organizer.get("displayName"),
                is_self=bool(organizer.get("self")),
            )
        )
    for attendee in raw.get("attendees") or []:
        if not isinstance(attendee, dict) or not (attendee.get("email") or attendee.get("self")):
            continue
        people.append(
            ParticipantObservation(
                role=ParticipantRole.ATTENDEE,
                email=attendee.get("email"),
                display_name=attendee.get("displayName"),
                response_status=attendee.get("responseStatus"),
                is_self=bool(attendee.get("self")),
            )
        )
    return people
