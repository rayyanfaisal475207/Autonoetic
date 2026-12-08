"""Read-only Google Drive connector for picked files (MVP2 4).

Scope: ``drive.file`` only (docs/connectors/google-drive-checklist.md). The user picks files
with the Google Picker; Google then grants the app those files and nothing else. Each picked
file is its own source (``provider_container_id`` = the Drive file ID), and the connector only
ever asks for that one file, so an unpicked file is never requested.

* **Content.** Google Docs are exported as plain text and Sheets as CSV (Drive exports the
  first sheet only); PDF, DOCX and text files are downloaded. Drive refuses exports over
  10 MB (403 ``exportSizeLimitExceeded``), and downloads over the same 10 MB are not fetched:
  both are ``too_large`` with the reason kept. Other types are ``unsupported``.
* **Versions.** Binary files carry ``md5Checksum``; Docs and Sheets have none, so the SHA-256
  of the export stands in. The sink makes a new document version only when that checksum
  changes (Drive's ``version`` also moves on changes nobody can see).
* **Bytes.** ``SourceItemEnvelope`` carries metadata only; the fetched content of each item
  waits in ``contents`` for the sink, which stores and versions it.

Errors (checklist, "Retry policy"): 429 and 403 rate-limit reasons are retried; 403
``dailyLimitExceeded`` is not retried within the run; 403 and 404 on the file mark the source
``permission_lost`` (Google documents 404, the mock can answer either).
"""

import hashlib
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

from autonoetic.connectors.sdk.errors import (
    MalformedResponseError,
    ProviderError,
    RetryableProviderError,
)
from autonoetic.connectors.sdk.http import ProviderHttp
from autonoetic.connectors.sdk.retry import MAX_RETRY_AFTER_S
from autonoetic.connectors.sdk.types import (
    Capability,
    Cursor,
    DisconnectChoice,
    SelectableSource,
    SourceRef,
    SyncBudget,
    SyncResult,
    WebhookVerification,
)

# Non-sensitive, per-file access to the files the user picks (checklist, "Requested scopes").
DRIVE_FILE_SCOPE = "https://www.googleapis.com/auth/drive.file"
CURSOR_TYPE = "drive_page_token"

GOOGLE_APPS = "application/vnd.google-apps."
DOCS_MIME = GOOGLE_APPS + "document"
SHEETS_MIME = GOOGLE_APPS + "spreadsheet"
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
# Google Docs Editors type -> (export MIME type, file extension of the export).
EXPORTS = {DOCS_MIME: ("text/plain", "txt"), SHEETS_MIME: ("text/csv", "csv")}
# Downloadable (binary) types -> file extension.
DOWNLOADS = {"application/pdf": "pdf", DOCX_MIME: "docx", "text/plain": "txt"}
# Drive's export limit; downloads use the same limit (checklist, "Export and size limits").
MAX_CONTENT_BYTES = 10 * 1024 * 1024

FILE_FIELDS = (
    "id,name,mimeType,modifiedTime,version,md5Checksum,size,trashed,"
    "owners(displayName,emailAddress,me),lastModifyingUser(displayName,emailAddress,me)"
)
# What is kept of a file resource (checklist, "Minimization window"). Sharing, links,
# thumbnails and app properties are dropped.
KEPT_FIELDS = ("id", "name", "mimeType", "modifiedTime", "version", "md5Checksum", "size")
RATE_LIMIT_REASONS = frozenset({"rateLimitExceeded", "userRateLimitExceeded"})


class ExportTooLargeError(ProviderError):
    """Drive refused the export: over its 10 MB limit."""


@dataclass(frozen=True)
class DriveContent:
    """The content of one fetch: ``fetched`` with its bytes, or why there are none."""

    status: str  # fetched | too_large | unsupported
    reason: str | None = None
    data: bytes | None = None
    extension: str | None = None  # txt | csv | pdf | docx
    exported: bool = False

    @property
    def sha256(self) -> str | None:
        return hashlib.sha256(self.data).hexdigest() if self.data is not None else None


@dataclass(frozen=True)
class GoogleDriveConfig:
    api_base: str = "https://www.googleapis.com/drive/v3"
    page_size: int = 1000  # changes.list maximum


def classify_drive(response: httpx.Response, body: Any) -> ProviderError | None:
    """Drive specifics: rate-limit reasons on 403 are retryable; the daily cap is not retried
    in this run (a ``Retry-After`` beyond the retry limit ends the attempts at once, and the
    source waits for its next poll); an export over the limit is ``ExportTooLargeError``."""
    if response.status_code != 403 or not isinstance(body, dict):
        return None
    errors = (body.get("error") or {}).get("errors") or []
    reasons = {e.get("reason") for e in errors if isinstance(e, dict)}
    if reasons & RATE_LIMIT_REASONS:
        return RetryableProviderError("rate_limited")
    if "dailyLimitExceeded" in reasons:
        return RetryableProviderError("daily_limit", retry_after_s=MAX_RETRY_AFTER_S + 1)
    if "exportSizeLimitExceeded" in reasons:
        return ExportTooLargeError("export_too_large")
    return None


class GoogleDriveConnector:
    provider = Provider.GOOGLE_DRIVE
    cursor_type = CURSOR_TYPE

    def __init__(self, http: ProviderHttp, config: GoogleDriveConfig | None = None) -> None:
        self._http = http
        self._config = config or GoogleDriveConfig()
        self.contents: dict[str, DriveContent] = {}  # file ID -> what the last fetch got

    def required_scopes(self, capability: Capability) -> list[str]:
        if capability is Capability.WRITE:
            raise NotImplementedError("Drive is read-only")
        return [DRIVE_FILE_SCOPE]

    def list_selectable_sources(self) -> list[SelectableSource]:
        return []  # the user picks files with the Google Picker; nothing is listed

    def initial_sync(self, source: SourceRef, budget: SyncBudget) -> SyncResult:
        """The whole file, and a change token taken first, so no change is missed between."""
        token = self._start_page_token()
        return SyncResult(
            items=[self._fetch(source)], next_cursor=Cursor(CURSOR_TYPE, token), complete=True
        )

    def incremental_sync(self, source: SourceRef, cursor: Cursor, budget: SyncBudget) -> SyncResult:
        """Reads the picked file again; the sink stores a new version only when it changed."""
        return SyncResult(items=[self._fetch(source)], next_cursor=cursor, complete=True)

    def reconcile(self, source: SourceRef) -> SyncResult:
        return self.initial_sync(source, SyncBudget())

    # --- provider calls -----------------------------------------------------------------------

    def _url(self, *parts: str) -> str:
        return "/".join([self._config.api_base, *parts])

    def _file_url(self, file_id: str) -> str:
        return self._url("files", quote(file_id, safe=""))

    def _start_page_token(self) -> str:
        body = self._http.get_json(self._url("changes", "startPageToken"))
        token = body.get("startPageToken") if isinstance(body, dict) else None
        if not isinstance(token, str) or not token:
            raise MalformedResponseError("missing_start_page_token")
        return token

    def _fetch(self, source: SourceRef) -> SourceItemEnvelope:
        """The picked file's metadata and, unless it is trashed, its content."""
        file_id = source.provider_container_id
        raw = self._http.get_json(self._file_url(file_id), {"fields": FILE_FIELDS})
        if not isinstance(raw, dict) or raw.get("id") != file_id:
            raise MalformedResponseError("file_id_mismatch", "Drive answered for another file")
        if not raw.get("trashed"):
            self.contents[file_id] = self._content(file_id, raw)
        return self.normalize(raw, source)

    def _content(self, file_id: str, raw: Mapping[str, Any]) -> DriveContent:
        mime = str(raw.get("mimeType") or "")
        if mime in EXPORTS:
            export_mime, extension = EXPORTS[mime]
            try:
                data = self._http.get_bytes(
                    self._file_url(file_id) + "/export", {"mimeType": export_mime}
                )
            except ExportTooLargeError:
                return DriveContent("too_large", "export_over_10mb")
            if len(data) > MAX_CONTENT_BYTES:
                return DriveContent("too_large", "export_over_10mb")
            return DriveContent("fetched", data=data, extension=extension, exported=True)
        if mime.startswith(GOOGLE_APPS):
            return DriveContent("unsupported", "unsupported_google_type")
        download = DOWNLOADS.get(mime)
        if download is None:
            return DriveContent("unsupported", "unsupported_type")
        if _size(raw) > MAX_CONTENT_BYTES:
            return DriveContent("too_large", "download_over_10mb")
        data = self._http.get_bytes(self._file_url(file_id), {"alt": "media"})
        if len(data) > MAX_CONTENT_BYTES:
            return DriveContent("too_large", "download_over_10mb")
        return DriveContent("fetched", data=data, extension=download)

    # --- normalization ------------------------------------------------------------------------

    def normalize(self, raw: Mapping[str, Any], source: SourceRef) -> SourceItemEnvelope:
        file_id = raw.get("id")
        if not isinstance(file_id, str) or not file_id:
            raise MalformedResponseError("file_without_id")
        trashed = bool(raw.get("trashed"))
        try:
            return SourceItemEnvelope(
                provider=Provider.GOOGLE_DRIVE,
                provider_item_id=file_id,
                item_kind=ItemKind.FILE,
                provider_version=_text(raw.get("version")),
                provider_modified_at=_parse_time(raw.get("modifiedTime")),
                structured=None if trashed else {k: raw[k] for k in KEPT_FIELDS if k in raw},
                participants=[] if trashed else _participants(raw),
                deleted=trashed,
                default_authority=SourceAuthority.USER_EXPLICIT,
                origin_fingerprint=f"google_drive:{file_id}",
            )
        except (ValidationError, ValueError) as exc:
            raise MalformedResponseError("invalid_file", str(exc)[:200]) from exc

    def ensure_push_channel(self, source: SourceRef) -> None:
        return None  # Drive polls in MVP2 4; changes.watch channels arrive with MVP2 11

    def verify_webhook(self, headers: Mapping[str, str], body: bytes) -> WebhookVerification:
        return WebhookVerification(False, "Drive push notifications arrive with MVP2 11")

    def on_disconnect(self, source: SourceRef, choice: DisconnectChoice) -> None:
        return None  # no channel to stop while polling; the grant is shared with Calendar


def _size(raw: Mapping[str, Any]) -> int:
    try:
        return int(raw.get("size") or 0)
    except (TypeError, ValueError):
        return 0


def _text(value: Any) -> str | None:
    return str(value) if isinstance(value, str | int) else None


def _parse_time(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _participants(raw: Mapping[str, Any]) -> list[ParticipantObservation]:
    """Owners, and the last person to modify the file (recorded as ``author``): raw identity
    observations, never merged here."""
    people: list[ParticipantObservation] = []
    owners = raw.get("owners")
    candidates = (
        [(ParticipantRole.OWNER, o) for o in owners if isinstance(o, dict)]
        if isinstance(owners, list)
        else []
    )
    editor = raw.get("lastModifyingUser")
    if isinstance(editor, dict):
        candidates.append((ParticipantRole.AUTHOR, editor))
    for role, person in candidates:
        email = person.get("emailAddress") if isinstance(person.get("emailAddress"), str) else None
        name = person.get("displayName") if isinstance(person.get("displayName"), str) else None
        is_self = bool(person.get("me"))
        if email or name or is_self:
            people.append(
                ParticipantObservation(
                    role=role,
                    email=email[:320] if email else None,
                    display_name=name[:200] if name else None,
                    is_self=is_self,
                )
            )
    return people
