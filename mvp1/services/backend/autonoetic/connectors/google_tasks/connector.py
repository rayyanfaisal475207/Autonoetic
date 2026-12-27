"""Read-only Google Tasks connector for selected task lists (MVP3 M3-02).

Scope: ``tasks.readonly`` only (docs/connectors/google-tasks-checklist.md), added to the Google
connection by incremental consent. Each selected task list is its own source
(``provider_container_id`` = the list ID), and the connector only ever asks for that list, so
an unselected list is never read (REQ-4.6-01).

* **Listing.** ``tasks.list`` with ``showCompleted``, ``showHidden`` and ``showDeleted``:
  Google's own apps mark a completed task ``hidden`` once the user clears it, so without
  ``showHidden`` those completions would never be seen, and without ``showDeleted`` a deletion
  would look like nothing happened. Pages follow ``nextPageToken`` (at most 100 tasks a page).
* **Cursor.** Google Tasks has no sync token. The cursor is the highest ``updated`` seen in the
  list (REQ-4.6-01: an updated-time cursor per list); a poll asks for ``updatedMin`` = cursor
  minus a small overlap, so a change written while the previous listing was being paged is
  still caught. The sink is idempotent on the task's ``etag``, so the overlap costs nothing.
* **Refused cursor.** A 400 or 410 on a poll's ``updatedMin``, or a stored cursor that can't
  be read, is ``CursorInvalidError``: the runner clears the cursor and runs one budgeted full
  listing without duplicates (SRS Table 15, REQ-4.2-16). Google documents no expiry for
  ``updatedMin``; the staging proof records what it really does.
* **Due dates.** Google keeps only the date of ``due`` and sends it as midnight UTC, so it is
  normalized as a date, never a time (REQ-4.6-02, ``tasks/normalize.py``).
* **Deletion.** A task with ``deleted: true`` is a provider deletion (REQ-4.6-03); the sink
  makes the canonical task ``cancelled`` and takes its item out of use. A task Google stops
  returning altogether is caught by the hourly reconciliation.

Errors: 429, 5xx and 403 rate-limit reasons are retried; any other 403, and 404 on the list (a
deleted list), mark the source ``permission_lost``.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import quote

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

# Read-only access to the user's task lists and tasks (checklist, "Requested scopes").
TASKS_READONLY_SCOPE = "https://www.googleapis.com/auth/tasks.readonly"
CURSOR_TYPE = "tasks_updated_min"
SOURCE_TYPE = "gtasks_list"
# The cursor of a list that had no task yet: the next poll lists it whole again.
EPOCH = "1970-01-01T00:00:00.000Z"
RATE_LIMIT_REASONS = frozenset({"rateLimitExceeded", "userRateLimitExceeded", "quotaExceeded"})
# What is kept of a task resource (checklist, "Minimization"). Links, web links, the self link
# and assignment details are dropped.
KEPT_FIELDS = (
    "id",
    "title",
    "notes",
    "status",
    "due",
    "completed",
    "updated",
    "parent",
    "position",
    "hidden",
    "deleted",
)


@dataclass(frozen=True)
class GoogleTasksConfig:
    api_base: str = "https://tasks.googleapis.com/tasks/v1"
    page_size: int = 100  # tasks.list maximum
    # PROPOSED: how far before the cursor a poll starts again (see the module docstring).
    overlap: timedelta = timedelta(minutes=5)


@dataclass(frozen=True)
class TaskListInfo:
    list_id: str
    title: str
    updated: datetime | None


def classify_tasks(response: httpx.Response, body: Any) -> ProviderError | None:
    """Google specifics: 403 with a rate-limit reason is retryable (410 is the SDK's
    ``CursorInvalidError`` already)."""
    if response.status_code == 403 and isinstance(body, dict):
        errors = (body.get("error") or {}).get("errors") or []
        reasons = {e.get("reason") for e in errors if isinstance(e, dict)}
        if reasons & RATE_LIMIT_REASONS:
            return RetryableProviderError("rate_limited")
    return None


def format_cursor(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def parse_time(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


class GoogleTasksConnector:
    provider = Provider.GOOGLE_TASKS
    cursor_type = CURSOR_TYPE

    def __init__(self, http: ProviderHttp, config: GoogleTasksConfig | None = None) -> None:
        self._http = http
        self._config = config or GoogleTasksConfig()

    def required_scopes(self, capability: Capability) -> list[str]:
        if capability is Capability.WRITE:
            raise NotImplementedError("Tasks writes are MVP 4 (safe actions)")
        return [TASKS_READONLY_SCOPE]

    def list_task_lists(self) -> list[TaskListInfo]:
        """Every task list of the account, with its title and when it last changed."""
        lists: list[TaskListInfo] = []
        page_token: str | None = None
        while True:
            params: dict[str, str | int | bool] = {"maxResults": 100}
            if page_token:
                params["pageToken"] = page_token
            body = self._http.get_json(f"{self._config.api_base}/users/@me/lists", params)
            for entry in _items(body):
                list_id = entry.get("id")
                if not isinstance(list_id, str) or not list_id:
                    continue
                title = entry.get("title")
                lists.append(
                    TaskListInfo(
                        list_id=list_id,
                        title=(title.strip() if isinstance(title, str) else "") or list_id,
                        updated=parse_time(entry.get("updated")),
                    )
                )
            page_token = body.get("nextPageToken")
            if not page_token:
                return lists

    def list_selectable_sources(self) -> list[SelectableSource]:
        return [
            SelectableSource(
                provider_container_id=entry.list_id,
                display_name=entry.title,
                source_type=SOURCE_TYPE,
            )
            for entry in self.list_task_lists()
        ]

    def initial_sync(self, source: SourceRef, budget: SyncBudget) -> SyncResult:
        """The whole list, deleted and hidden tasks included."""
        return self._list(source, None, budget)

    def incremental_sync(self, source: SourceRef, cursor: Cursor, budget: SyncBudget) -> SyncResult:
        """Tasks updated since the cursor (less the overlap)."""
        since = parse_time(cursor.value)
        if cursor.cursor_type != CURSOR_TYPE or since is None:
            raise CursorInvalidError("cursor_unreadable")
        try:
            return self._list(source, since, budget)
        except MalformedResponseError as exc:
            if exc.code != "http_400":
                raise
            raise CursorInvalidError("updated_min_refused") from exc

    def reconcile(self, source: SourceRef) -> SyncResult:
        return self.initial_sync(source, SyncBudget())

    def _list(self, source: SourceRef, since: datetime | None, budget: SyncBudget) -> SyncResult:
        url = f"{self._config.api_base}/lists/{quote(source.provider_container_id, safe='')}/tasks"
        base: dict[str, str | int | bool] = {
            "showCompleted": True,
            "showHidden": True,
            "showDeleted": True,
            "maxResults": self._config.page_size,
        }
        if since is not None:
            base["updatedMin"] = format_cursor(since - self._config.overlap)
        result = SyncResult()
        newest = since
        page_token: str | None = None
        for _ in range(budget.max_pages):
            params = dict(base)
            if page_token:
                params["pageToken"] = page_token
            body = self._http.get_json(url, params)
            for raw in _items(body):
                updated = parse_time(raw.get("updated"))
                if updated is not None and (newest is None or updated > newest):
                    newest = updated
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
                value = format_cursor(newest) if newest is not None else EPOCH
                result.next_cursor = Cursor(CURSOR_TYPE, value)
                return result
        result.complete = False  # page budget reached: the cursor stays where it was
        return result

    def normalize(self, raw: Mapping[str, Any], source: SourceRef) -> SourceItemEnvelope:
        task_id = raw.get("id")
        if not isinstance(task_id, str) or not task_id or len(task_id) > 128:
            raise MalformedResponseError("task_without_id")
        deleted = raw.get("deleted") is True
        etag = raw.get("etag")
        try:
            return SourceItemEnvelope(
                provider=Provider.GOOGLE_TASKS,
                provider_item_id=task_id,
                item_kind=ItemKind.TASK,
                provider_version=etag if isinstance(etag, str) else None,
                provider_modified_at=parse_time(raw.get("updated")),
                # A deleted task carries no content: only its ID, version and time.
                structured=None if deleted else {k: raw[k] for k in KEPT_FIELDS if k in raw},
                participants=[],
                deleted=deleted,
                # The user's own list: Google is the system of record for its state.
                default_authority=SourceAuthority.SYSTEM_OF_RECORD,
                origin_fingerprint=f"google_tasks:{source.provider_container_id}:{task_id}",
            )
        except (ValidationError, ValueError) as exc:
            raise MalformedResponseError("invalid_task", str(exc)[:200]) from exc

    def open_push_channel(self, source: SourceRef, request: ChannelRequest) -> OpenedChannel:
        raise NotImplementedError("Google Tasks has no push notifications; lists are polled")

    def stop_push_channel(self, channel_id: str, resource_id: str | None) -> None:
        raise NotImplementedError("Google Tasks has no push notifications; lists are polled")

    def on_disconnect(self, source: SourceRef, choice: DisconnectChoice) -> None:
        return None  # nothing to stop at Google; token revocation is an SDK step


def _items(body: Any) -> list[dict[str, Any]]:
    if not isinstance(body, dict):
        raise MalformedResponseError("malformed_body", "expected a JSON object")
    items = body.get("items", [])
    if not isinstance(items, list):
        raise MalformedResponseError("malformed_body", "items is not a list")
    return [item for item in items if isinstance(item, dict)]
