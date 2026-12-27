"""MVP3 M3-02 Google Tasks pieces that need no database: normalization of a task resource
(REQ-4.6-02: a date-only due stays a date), the kind of each new version, the connector's
requests, cursor and deletion envelopes, and its classification of Google's errors."""

from datetime import UTC, date, datetime, timedelta
from typing import Any
from urllib.parse import parse_qs
from uuid import UUID

import httpx
import pytest
from autonoetic_contracts.events import TaskChange
from autonoetic_contracts.goals import TaskStatus

from autonoetic.connectors.google_tasks.connector import (
    CURSOR_TYPE,
    EPOCH,
    GoogleTasksConfig,
    GoogleTasksConnector,
    classify_tasks,
    format_cursor,
)
from autonoetic.connectors.sdk.errors import CursorInvalidError, RetryableProviderError
from autonoetic.connectors.sdk.http import ProviderHttp
from autonoetic.connectors.sdk.types import Cursor, SourceRef, SyncBudget
from autonoetic.tasks.normalize import (
    UNTITLED,
    Previous,
    TaskFormatError,
    change_of,
    due_date_of,
    normalize_task,
)

USER = UUID("01890000-0000-7000-8000-000000000001")
SOURCE = SourceRef(USER, USER, "bGlzdA")
BASE = "https://tasks.test/tasks/v1"


class _Tokens:
    def access_token(self) -> str:
        return "token"

    def refresh(self) -> str:
        return "token"


def _connector(handler: Any, page_size: int = 100) -> GoogleTasksConnector:
    http = ProviderHttp(
        httpx.Client(transport=httpx.MockTransport(handler)),
        _Tokens(),
        now=lambda: datetime(2026, 1, 5, tzinfo=UTC),
        sleep=lambda _s: None,
        classify=classify_tasks,
        rand=lambda: 0.0,
    )
    return GoogleTasksConnector(http, GoogleTasksConfig(api_base=BASE, page_size=page_size))


def _task(task_id: str, updated: str, **fields: Any) -> dict[str, Any]:
    return {"id": task_id, "title": task_id, "updated": updated, "etag": f'"{task_id}"', **fields}


# --- normalization --------------------------------------------------------------------------------


def test_a_date_only_due_is_kept_as_its_date() -> None:
    fields = normalize_task(_task("a", "2026-01-01T00:00:00Z", due="2026-03-27T00:00:00.000Z"))
    assert fields.due_date == date(2026, 3, 27)
    assert fields.due_precision.value == "date"
    assert due_date_of(None) is None
    assert due_date_of("2026-03-27T18:00:00+05:00") == date(2026, 3, 27)  # the UTC date


def test_completion_needs_its_time_and_open_drops_a_stray_one() -> None:
    done = normalize_task(
        _task("a", "2026-01-01T00:00:00Z", status="completed", completed="2026-01-02T10:00:00Z")
    )
    assert done.status is TaskStatus.DONE and done.completed_at == datetime(
        2026, 1, 2, 10, tzinfo=UTC
    )
    with pytest.raises(TaskFormatError):
        normalize_task(_task("a", "2026-01-01T00:00:00Z", status="completed"))
    reopened = normalize_task(
        _task("a", "2026-01-01T00:00:00Z", status="needsAction", completed="2026-01-02T10:00:00Z")
    )
    assert reopened.status is TaskStatus.OPEN and reopened.completed_at is None


def test_text_is_trimmed_and_an_untitled_task_is_named() -> None:
    fields = normalize_task({"id": "a", "title": "  ", "notes": " x " * 5000, "hidden": True})
    assert fields.title == UNTITLED and fields.hidden is True
    assert fields.notes is not None and len(fields.notes) <= 8192
    with pytest.raises(TaskFormatError):
        normalize_task({"title": "no id"})
    with pytest.raises(TaskFormatError):
        normalize_task({"id": "a", "due": "next week"})


@pytest.mark.parametrize(
    ("previous", "status", "due", "expected"),
    [
        (None, TaskStatus.OPEN, None, TaskChange.CREATED),
        (Previous(TaskStatus.OPEN, None, None), TaskStatus.DONE, None, TaskChange.COMPLETED),
        (Previous(TaskStatus.DONE, None, None), TaskStatus.OPEN, None, TaskChange.REOPENED),
        (Previous(TaskStatus.CANCELLED, None, None), TaskStatus.OPEN, None, TaskChange.REOPENED),
        (
            Previous(TaskStatus.OPEN, date(2026, 1, 1), None),
            TaskStatus.OPEN,
            date(2026, 1, 2),
            TaskChange.DUE_CHANGED,
        ),
        (
            Previous(TaskStatus.OPEN, date(2026, 1, 1), None),
            TaskStatus.OPEN,
            date(2026, 1, 1),
            TaskChange.UPDATED,
        ),
    ],
)
def test_the_kind_of_each_version(
    previous: Previous | None, status: TaskStatus, due: date | None, expected: TaskChange
) -> None:
    assert change_of(previous, status, due) is expected


# --- connector ------------------------------------------------------------------------------------


def test_a_full_listing_asks_for_everything_and_sets_the_cursor_to_the_newest_change() -> None:
    seen: list[dict[str, list[str]]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        query = parse_qs(request.url.query.decode())
        seen.append(query)
        if "pageToken" not in query:
            return httpx.Response(
                200,
                json={
                    "items": [_task("a", "2026-01-02T08:00:00.000Z")],
                    "nextPageToken": "p2",
                },
            )
        return httpx.Response(
            200,
            json={
                "items": [
                    _task("b", "2026-01-03T09:30:00.000Z", deleted=True, title="gone"),
                    _task("c", "2026-01-01T00:00:00.000Z", links=[{"link": "x"}]),
                ]
            },
        )

    result = _connector(handler, page_size=1).initial_sync(SOURCE, SyncBudget())
    assert result.complete and result.next_cursor == Cursor(CURSOR_TYPE, "2026-01-03T09:30:00.000Z")
    first = seen[0]
    assert first["showCompleted"] == ["true"] and first["showHidden"] == ["true"]
    assert first["showDeleted"] == ["true"] and "updatedMin" not in first
    by_id = {item.provider_item_id: item for item in result.items}
    assert by_id["b"].deleted and by_id["b"].structured is None  # a deletion carries no content
    assert "links" not in (by_id["c"].structured or {})  # minimization
    assert by_id["a"].provider_version == '"a"'


def test_an_incremental_poll_starts_an_overlap_before_the_cursor() -> None:
    queries: list[dict[str, list[str]]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        queries.append(parse_qs(request.url.query.decode()))
        return httpx.Response(200, json={})

    cursor_time = datetime(2026, 1, 3, 9, 30, tzinfo=UTC)
    result = _connector(handler).incremental_sync(
        SOURCE, Cursor(CURSOR_TYPE, format_cursor(cursor_time)), SyncBudget()
    )
    assert queries[0]["updatedMin"] == [format_cursor(cursor_time - timedelta(minutes=5))]
    # Nothing changed: the cursor stays where it was.
    assert result.next_cursor == Cursor(CURSOR_TYPE, format_cursor(cursor_time))


def test_an_empty_list_has_the_epoch_cursor() -> None:
    result = _connector(lambda _r: httpx.Response(200, json={})).initial_sync(SOURCE, SyncBudget())
    assert result.next_cursor == Cursor(CURSOR_TYPE, EPOCH)


@pytest.mark.parametrize("status", [400, 410])
def test_a_refused_updated_min_is_an_invalid_cursor(status: int) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json={"error": {"code": status, "message": "too old"}})

    with pytest.raises(CursorInvalidError):
        _connector(handler).incremental_sync(
            SOURCE, Cursor(CURSOR_TYPE, "2026-01-03T09:30:00.000Z"), SyncBudget()
        )


def test_an_unreadable_cursor_is_invalid() -> None:
    connector = _connector(lambda _r: httpx.Response(200, json={}))
    for cursor in (Cursor("calendar_sync_token", "x"), Cursor(CURSOR_TYPE, "yesterday")):
        with pytest.raises(CursorInvalidError):
            connector.incremental_sync(SOURCE, cursor, SyncBudget())


def test_rate_limit_reasons_on_403_are_retryable() -> None:
    response = httpx.Response(
        403,
        json={"error": {"code": 403, "errors": [{"reason": "userRateLimitExceeded"}]}},
        request=httpx.Request("GET", BASE),
    )
    assert isinstance(classify_tasks(response, response.json()), RetryableProviderError)
    denied = httpx.Response(
        403,
        json={"error": {"code": 403, "errors": [{"reason": "insufficientPermissions"}]}},
        request=httpx.Request("GET", BASE),
    )
    assert classify_tasks(denied, denied.json()) is None  # the SDK's permission loss


def test_task_lists_are_listed_with_their_titles() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "items": [
                    {"id": "bGlzdA", "title": "My Tasks", "updated": "2026-01-01T00:00:00Z"},
                    {"id": "", "title": "broken"},
                    {"id": "dW50aXRsZWQ", "title": " "},
                ]
            },
        )

    lists = _connector(handler).list_task_lists()
    assert [(entry.list_id, entry.title) for entry in lists] == [
        ("bGlzdA", "My Tasks"),
        ("dW50aXRsZWQ", "dW50aXRsZWQ"),
    ]
