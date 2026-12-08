"""MVP2 4 Drive connector pieces that need no database: classification, downloads,
normalization, CSV parsing and content inspection."""

from datetime import UTC, datetime
from uuid import UUID

import httpx
import pytest

from autonoetic.connectors.google_drive.connector import (
    DOCS_MIME,
    MAX_CONTENT_BYTES,
    DriveContent,
    ExportTooLargeError,
    GoogleDriveConnector,
    classify_drive,
)
from autonoetic.connectors.sdk.errors import (
    NotFoundProviderError,
    PermissionProviderError,
    RetriesExhaustedError,
    RetryableProviderError,
)
from autonoetic.connectors.sdk.http import ProviderHttp
from autonoetic.connectors.sdk.retry import MAX_RETRY_AFTER_S
from autonoetic.connectors.sdk.types import SourceRef
from autonoetic.drive.sink import inspect_content
from autonoetic.ingestion.inspect import CSV_MIME, FileKind, UploadRejectedError
from autonoetic.parsing.model import BlockKind
from autonoetic.parsing.parsers import parse
from tests.docs_fixtures import text_pdf

USER = UUID("01890000-0000-7000-8000-000000000001")
SOURCE = SourceRef(USER, USER, "1PlanDocA")


def _error(status: int, reason: str) -> httpx.Response:
    return httpx.Response(
        status,
        json={"error": {"code": status, "errors": [{"reason": reason}]}},
        request=httpx.Request("GET", "https://drive.test"),
    )


class _Tokens:
    def access_token(self) -> str:
        return "token"

    def refresh(self) -> str:
        return "token"


def _http(handler: httpx.MockTransport) -> ProviderHttp:
    return ProviderHttp(
        httpx.Client(transport=handler),
        _Tokens(),
        now=lambda: datetime(2026, 1, 5, tzinfo=UTC),
        sleep=lambda _s: None,
        classify=classify_drive,
        rand=lambda: 0.0,
    )


# --- classification -------------------------------------------------------------------------


@pytest.mark.parametrize("reason", ["rateLimitExceeded", "userRateLimitExceeded"])
def test_rate_limit_reasons_on_403_are_retryable(reason: str) -> None:
    response = _error(403, reason)
    assert isinstance(classify_drive(response, response.json()), RetryableProviderError)


def test_daily_limit_is_not_retried_within_the_run() -> None:
    response = _error(403, "dailyLimitExceeded")
    error = classify_drive(response, response.json())
    assert isinstance(error, RetryableProviderError)
    assert error.retry_after_s is not None and error.retry_after_s > MAX_RETRY_AFTER_S


def test_export_over_the_limit_and_permission_loss() -> None:
    too_large = _error(403, "exportSizeLimitExceeded")
    assert isinstance(classify_drive(too_large, too_large.json()), ExportTooLargeError)
    lost = _error(403, "insufficientFilePermissions")
    assert classify_drive(lost, lost.json()) is None  # default mapping: permission lost


# --- downloads ------------------------------------------------------------------------------


def test_get_bytes_returns_the_raw_body_and_retries_rate_limits() -> None:
    answers = iter([_error(429, "rateLimitExceeded"), httpx.Response(200, content=b"%PDF-1.7")])
    http = _http(httpx.MockTransport(lambda request: next(answers)))
    assert http.get_bytes("https://drive.test/files/x", {"alt": "media"}) == b"%PDF-1.7"


@pytest.mark.parametrize(
    ("response", "error"),
    [
        (_error(404, "notFound"), NotFoundProviderError),
        (_error(403, "insufficientFilePermissions"), PermissionProviderError),
        (_error(403, "exportSizeLimitExceeded"), ExportTooLargeError),
        (_error(403, "dailyLimitExceeded"), RetriesExhaustedError),
    ],
)
def test_get_bytes_classifies_error_bodies(response: httpx.Response, error: type) -> None:
    http = _http(httpx.MockTransport(lambda request: response))
    with pytest.raises(error):
        http.get_bytes("https://drive.test/files/x/export", {"mimeType": "text/plain"})


def test_an_export_over_the_limit_is_too_large_not_a_failure() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/export"):
            return _error(403, "exportSizeLimitExceeded")
        return httpx.Response(200, json={"id": "1PlanDocA", "mimeType": DOCS_MIME, "version": "3"})

    connector = GoogleDriveConnector(_http(httpx.MockTransport(handler)))
    item = connector.normalize({"id": "1PlanDocA", "mimeType": DOCS_MIME}, SOURCE)
    assert not item.deleted
    connector._fetch(SOURCE)
    assert connector.contents["1PlanDocA"] == DriveContent("too_large", "export_over_10mb")


def test_a_download_over_the_limit_is_not_fetched() -> None:
    requests: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(str(request.url))
        meta = {
            "id": "1PlanDocA",
            "mimeType": "application/pdf",
            "size": str(MAX_CONTENT_BYTES + 1),
        }
        return httpx.Response(200, json=meta)

    connector = GoogleDriveConnector(_http(httpx.MockTransport(handler)))
    connector._fetch(SOURCE)
    assert connector.contents["1PlanDocA"] == DriveContent("too_large", "download_over_10mb")
    assert not any("alt=media" in url for url in requests)


# --- normalization --------------------------------------------------------------------------


def test_normalize_keeps_only_listed_fields_and_raw_participants() -> None:
    connector = GoogleDriveConnector(http=None)  # type: ignore[arg-type]
    raw = {
        "id": "1PlanDocA",
        "name": "FYP project plan",
        "mimeType": DOCS_MIME,
        "version": "12",
        "modifiedTime": "2026-01-02T10:00:00.000Z",
        "permissions": [{"emailAddress": "someone@example.edu"}],
        "webViewLink": "https://docs.google.com/x",
        "owners": [{"displayName": "Ayesha", "emailAddress": "a@example.edu", "me": True}],
        "lastModifyingUser": {"displayName": "Dr. Sana", "emailAddress": "s@example.edu"},
    }
    item = connector.normalize(raw, SOURCE)
    assert item.provider_item_id == "1PlanDocA" and item.provider_version == "12"
    assert item.structured is not None
    assert "permissions" not in item.structured and "webViewLink" not in item.structured
    assert [(p.role.value, p.is_self) for p in item.participants] == [
        ("owner", True),
        ("author", False),
    ]
    trashed = connector.normalize({**raw, "trashed": True}, SOURCE)
    assert trashed.deleted and trashed.structured is None and trashed.participants == []


# --- parsing and inspection -----------------------------------------------------------------


def test_csv_rows_become_table_rows() -> None:
    data = b'Item,Amount\r\nServer,"12,000"\r\n,,\r\nPipe|cell,5\r\n'
    parsed = parse(FileKind.CSV, data)
    assert [(b.kind, b.text) for b in parsed.blocks] == [
        (BlockKind.TABLE_ROW, "Item | Amount"),
        (BlockKind.TABLE_ROW, "Server | 12,000"),
        (BlockKind.TABLE_ROW, "Pipe/cell | 5"),
    ]


def test_inspection_applies_upload_rules_to_drive_content() -> None:
    sheet = DriveContent("fetched", data=b"a,b\n1,2\n", extension="csv", exported=True)
    inspected = inspect_content(sheet, "FYP budget")
    assert (inspected.kind, inspected.mime, inspected.filename) == (
        FileKind.CSV,
        CSV_MIME,
        "FYP budget.csv",
    )
    pdf = DriveContent("fetched", data=text_pdf(), extension="pdf")
    assert inspect_content(pdf, "report").filename == "report.pdf"
    spoofed = DriveContent("fetched", data=b"MZ\x90\x00binary", extension="pdf")
    with pytest.raises(UploadRejectedError):
        inspect_content(spoofed, "report.pdf")


# --- change cursor ----------------------------------------------------------------------------


def _changes_handler(
    pages: dict[str, dict[str, object]], fetched: list[str]
) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/changes"):
            token = request.url.params["pageToken"]
            if token not in pages:
                return _error(400, "invalid")
            return httpx.Response(200, json=pages[token])
        fetched.append(request.url.path)
        if request.url.path.endswith("/export"):
            return httpx.Response(200, content=b"plan text")
        meta = {"id": "1PlanDocA", "mimeType": DOCS_MIME, "version": "9", "trashed": False}
        return httpx.Response(200, json=meta)

    return httpx.MockTransport(handler)


def test_a_poll_reads_the_file_only_when_one_of_its_changes_is_listed() -> None:
    from autonoetic.connectors.sdk.types import Cursor, SyncBudget

    fetched: list[str] = []
    pages: dict[str, dict[str, object]] = {
        "5": {"changes": [{"fileId": "1Other", "removed": False}], "nextPageToken": "6"},
        "6": {"changes": [], "newStartPageToken": "8"},
    }
    connector = GoogleDriveConnector(_http(_changes_handler(pages, fetched)))
    quiet = connector.incremental_sync(SOURCE, Cursor("drive_page_token", "5"), SyncBudget())
    assert quiet.items == [] and fetched == []  # another file's change: nothing read
    assert quiet.next_cursor is not None and quiet.next_cursor.value == "8"

    pages["8"] = {"changes": [{"fileId": "1PlanDocA", "removed": False}], "newStartPageToken": "9"}
    changed = connector.incremental_sync(SOURCE, Cursor("drive_page_token", "8"), SyncBudget())
    assert [i.provider_item_id for i in changed.items] == ["1PlanDocA"] and fetched

    pages["9"] = {"changes": [{"fileId": "1PlanDocA", "removed": True}], "newStartPageToken": "10"}
    removed = connector.incremental_sync(SOURCE, Cursor("drive_page_token", "9"), SyncBudget())
    assert removed.items[0].deleted and connector.removed == {"1PlanDocA"}


def test_a_refused_token_asks_for_a_full_resync_and_the_page_budget_holds_the_cursor() -> None:
    from autonoetic.connectors.sdk.errors import CursorInvalidError
    from autonoetic.connectors.sdk.types import Cursor, SyncBudget

    pages: dict[str, dict[str, object]] = {"1": {"changes": [], "nextPageToken": "1"}}
    connector = GoogleDriveConnector(_http(_changes_handler(pages, [])))
    with pytest.raises(CursorInvalidError):
        connector.incremental_sync(SOURCE, Cursor("drive_page_token", "999"), SyncBudget())
    endless = connector.incremental_sync(
        SOURCE, Cursor("drive_page_token", "1"), SyncBudget(max_pages=3)
    )
    assert not endless.complete and endless.next_cursor is None and endless.items == []
