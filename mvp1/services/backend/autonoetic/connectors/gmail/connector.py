"""Read-only Gmail connector restricted to the labels the user selects (MVP2 5).

Scope: ``gmail.readonly`` (restricted; docs/connectors/gmail-checklist.md), added to the
existing Google connection by incremental consent. Google offers no per-label scope, so the
label restriction is this connector's job: every list call names one selected label, and a
message is read only if such a call returned it.

* **Initial (full) sync.** The mailbox's ``historyId`` is taken first (``getProfile``), so no
  change is missed between. Then ``messages.list`` once per selected label (``labelIds``
  matches all listed labels, so one label per call gives the union), with
  ``q=newer_than:<window>d`` and ``includeSpamTrash=false``, following ``nextPageToken``; the
  union is de-duplicated and capped. Each message not stored yet is read with
  ``messages.get?format=full``. Messages already stored are not read again: a second listing
  per label without the window tells which selected labels each still carries.
* **Incremental sync.** ``history.list`` from the stored ``historyId``, once per selected label
  (``labelId`` takes one), for ``messageAdded``, ``messageDeleted``, ``labelAdded`` and
  ``labelRemoved``. A new message with a selected label is read in full; a stored one gets its
  new labels from the history record (``format=minimal`` only when the record has none); a
  deleted one is a provider deletion. The cursor moves to the response's ``historyId``. A
  404 means the history is gone: ``CursorInvalidError``, and the runner does one full resync,
  which the service budgets (``resync_allowed``).
* **Defence in depth.** A message fetched in full that carries no selected label (relabelled
  between list and get) is dropped, never stored.
* **Minimization** (checklist, "Minimization window"). What is kept of a message is ``id``,
  ``threadId``, ``internalDate`` and the payload with the kept headers only, text bodies, and
  attachment metadata; ``snippet``, ``raw``, ``sizeEstimate``, Bcc and routing headers are
  dropped. The kept message is the stored artifact, parsed by ``email.from_gmail`` like an
  ``.eml`` upload is by ``email.from_eml``. Attachments are read only with the toggle on, and
  only PDF, DOCX and TXT up to 10 MB.
* **Bytes.** Envelopes carry metadata; the kept message and attachments of each fetched
  message wait in ``messages`` for the sink.
"""

import base64
import binascii
import json
import re
from collections.abc import Callable, Iterable, Mapping, Sequence, Set
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote

import httpx
from autonoetic_contracts.connectors import ItemKind, Provider, SourceItemEnvelope
from autonoetic_contracts.enums import SourceAuthority
from pydantic import ValidationError

from autonoetic.connectors.gmail import policy as units
from autonoetic.connectors.gmail.policy import GmailPolicy
from autonoetic.connectors.sdk.channels import expiration_of
from autonoetic.connectors.sdk.errors import (
    CursorInvalidError,
    MalformedResponseError,
    NotFoundProviderError,
    ProviderError,
    RetriesExhaustedError,
    RetryableProviderError,
)
from autonoetic.connectors.sdk.http import ProviderHttp
from autonoetic.connectors.sdk.retry import MAX_RETRY_AFTER_S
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
from autonoetic.email.model import ATTACHMENT_MAX_BYTES, ATTACHMENT_TYPES

GMAIL_READONLY_SCOPE = "https://www.googleapis.com/auth/gmail.readonly"
CURSOR_TYPE = "gmail_history_id"
LABEL_ID_PATTERN = r"^[A-Za-z0-9_-]{1,128}$"
RATE_LIMIT_REASONS = frozenset({"rateLimitExceeded", "userRateLimitExceeded"})
# System labels a user may select. Spam, trash, drafts and the unread marker never are.
SELECTABLE_SYSTEM_LABELS = frozenset({"INBOX", "SENT", "STARRED", "IMPORTANT"})
RECOMMENDED_LABEL = "autonoetic"  # the dedicated label the connect screen recommends
# Gmail's "Delete" moves a message to the trash and purges it only after 30 days. A message in
# the trash or spam keeps its other labels but is not used, like one whose selected label was
# removed (excluded at once, deleted after the grace period, back if it leaves the trash). The
# initial sync already skips both (includeSpamTrash=false). Drive staging proof, 2026-12-13.
HIDDEN_LABELS = frozenset({"TRASH", "SPAM"})
HISTORY_TYPES = ("messageAdded", "messageDeleted", "labelAdded", "labelRemoved")
_HISTORY_KEYS = (
    ("messagesAdded", "added"),
    ("messagesDeleted", "deleted"),
    ("labelsAdded", "labels"),
    ("labelsRemoved", "labels"),
)
# Headers kept on every part (lower-cased); everything else (Bcc, Received, DKIM-Signature,
# authentication results, ...) is dropped before anything is stored.
KEPT_HEADERS = frozenset(
    {
        "message-id",
        "in-reply-to",
        "references",
        "subject",
        "date",
        "from",
        "sender",
        "reply-to",
        "to",
        "cc",
        "content-type",
        "content-disposition",
        "content-transfer-encoding",
    }
)
KEPT_FIELDS = ("id", "threadId", "internalDate", "payload")  # labels and historyId live in rows
GMAIL_ID = re.compile(r"^[A-Za-z0-9_-]{1,128}$")


@dataclass(frozen=True)
class GmailLabelInfo:
    label_id: str
    name: str
    label_type: str  # system | user

    @property
    def selectable(self) -> bool:
        return self.label_type == "user" or self.label_id in SELECTABLE_SYSTEM_LABELS

    @property
    def recommended(self) -> bool:
        return self.label_type == "user" and self.name.strip().lower() == RECOMMENDED_LABEL


@dataclass(frozen=True)
class GmailConfig:
    api_base: str = "https://gmail.googleapis.com/gmail/v1"


def classify_gmail(response: httpx.Response, body: Any) -> ProviderError | None:
    """Gmail specifics (checklist, "Retry policy"): 403 rate-limit reasons are retried; the
    project's daily cap is not retried in this run (the source waits for its next poll)."""
    if response.status_code != 403 or not isinstance(body, dict):
        return None
    errors = (body.get("error") or {}).get("errors") or []
    reasons = {e.get("reason") for e in errors if isinstance(e, dict)}
    if reasons & RATE_LIMIT_REASONS:
        return RetryableProviderError("rate_limited")
    if "dailyLimitExceeded" in reasons:
        return RetryableProviderError("daily_limit", retry_after_s=MAX_RETRY_AFTER_S + 1)
    return None


def labels_of(body: Any) -> list[GmailLabelInfo]:
    """``labels.list`` → labels with a valid ID and name; anything else is skipped."""
    if not isinstance(body, Mapping) or not isinstance(body.get("labels", []), list):
        raise MalformedResponseError("malformed_body", "labels is not a list")
    out: list[GmailLabelInfo] = []
    for raw in body.get("labels", []):
        if not isinstance(raw, Mapping):
            continue
        label_id, name = raw.get("id"), raw.get("name")
        kind = "system" if raw.get("type") == "system" else "user"
        valid = isinstance(label_id, str) and re.fullmatch(LABEL_ID_PATTERN, label_id)
        if valid and isinstance(name, str) and name.strip():
            out.append(GmailLabelInfo(str(label_id), name.strip()[:255], kind))
    return out


@dataclass(frozen=True)
class AttachmentContent:
    """An allowed attachment: its bytes (``fetched``), or why it wasn't read (``too_large``)."""

    part_id: str
    filename: str
    mime_type: str
    size: int | None
    status: str  # fetched | too_large
    data: bytes | None = None


@dataclass(frozen=True)
class FetchedMessage:
    document: bytes  # the kept message (JSON): the stored artifact
    attachments: tuple[AttachmentContent, ...] = ()


class GmailConnector:
    """One mailbox (``users/me``), restricted to the selected ``labels``.

    ``known`` holds the message IDs already stored (active or excluded), so they are never read
    in full again. ``resync_allowed`` is False when a full sync would break the daily budget
    and the stored cursor was refused (history 404). ``spend`` takes quota units before each
    call (the per-account token bucket)."""

    provider = Provider.GMAIL
    cursor_type = CURSOR_TYPE

    def __init__(
        self,
        http: ProviderHttp,
        config: GmailConfig | None = None,
        *,
        labels: Sequence[str] = (),
        known: Set[str] = frozenset(),
        policy: GmailPolicy | None = None,
        attachments: bool = False,
        resync_allowed: bool = True,
        spend: Callable[[int], None] | None = None,
    ) -> None:
        self._http = http
        self._config = config or GmailConfig()
        self._labels = tuple(dict.fromkeys(labels))
        self._selected = frozenset(self._labels)
        self._known = frozenset(known)
        self._policy = policy or GmailPolicy()
        self._attachments_on = attachments
        self._resync_allowed = resync_allowed
        self._spend = spend or (lambda _units: None)
        self.messages: dict[str, FetchedMessage] = {}  # message ID -> what the sink stores
        self.capped = False  # the last full sync stopped at the message cap

    def _in_use(self, labels: Iterable[str]) -> list[str]:
        """The selected labels a message carries, none while it is in the trash or spam."""
        held = set(labels)
        return [] if held & HIDDEN_LABELS else sorted(self._selected & held)

    # --- SDK interface ------------------------------------------------------------------------

    def required_scopes(self, capability: Capability) -> list[str]:
        if capability is Capability.WRITE:
            raise NotImplementedError("Gmail is read-only")
        return [GMAIL_READONLY_SCOPE]

    def list_selectable_sources(self) -> list[SelectableSource]:
        return []  # the user selects labels (list_labels), not sources

    def initial_sync(self, source: SourceRef, budget: SyncBudget) -> SyncResult:
        if not self._resync_allowed:
            # History refused (404) and a full sync already ran within the budget window: wait
            # for the next one instead of re-listing the mailbox again.
            raise RetriesExhaustedError(RetryableProviderError("resync_budget"), 1)
        start = self._profile_history_id()
        complete = True
        wanted: list[str] = []
        for label in self._labels:
            ids, done = self._list(label, budget, window=True)
            complete &= done
            wanted += [i for i in ids if i not in wanted]
        if len(wanted) > self._policy.message_cap:
            self.capped, wanted = True, wanted[: self._policy.message_cap]
        result = SyncResult(next_cursor=Cursor(CURSOR_TYPE, start), complete=complete)
        for message_id in wanted:
            if message_id not in self._known:
                self._fetch_into(result, message_id)
        if self._known:
            carries: dict[str, set[str]] = {}
            listed_all = True
            for label in self._labels:
                ids, done = self._list(label, budget, window=False)
                listed_all &= done
                for message_id in ids:
                    carries.setdefault(message_id, set()).add(label)
            if listed_all:  # an incomplete listing proves nothing about a missing label
                for message_id in sorted(self._known):
                    result.items.append(
                        self._labels_item(message_id, None, sorted(carries.get(message_id, ())))
                    )
            else:
                result.complete = False
        return result

    def incremental_sync(self, source: SourceRef, cursor: Cursor, budget: SyncBudget) -> SyncResult:
        events: dict[str, list[tuple[int, str, list[str] | None]]] = {}
        latest = _history_id(cursor.value)
        for label in self._labels:
            page: str | None = None
            for _ in range(budget.max_pages):
                body = self._history(cursor.value, label, page)
                latest = max(latest, _history_id(body.get("historyId")))
                for record_id, kind, message_id, labels in _history_records(body):
                    events.setdefault(message_id, []).append((record_id, kind, labels))
                page = (
                    body.get("nextPageToken")
                    if isinstance(body.get("nextPageToken"), str)
                    else None
                )
                if not page:
                    break
            else:
                # Page budget reached: nothing is applied and the cursor stays, so the next run
                # starts again from the same historyId.
                return SyncResult(complete=False)
        result = SyncResult(next_cursor=Cursor(CURSOR_TYPE, str(latest)), complete=True)
        for message_id, found in events.items():
            found.sort(key=lambda e: e[0])
            if any(kind == "deleted" for _, kind, _ in found):
                if message_id in self._known:
                    result.items.append(self._deleted(message_id))
                continue
            labels = next((lb for _, _, lb in reversed(found) if lb is not None), None)
            if message_id in self._known:
                if labels is None:
                    labels = self._minimal_labels(message_id)
                    if labels is None:  # gone between the history and the read
                        result.items.append(self._deleted(message_id))
                        continue
                result.items.append(self._labels_item(message_id, labels, self._in_use(labels)))
            elif labels is None or self._in_use(labels):
                self._fetch_into(result, message_id)
        return result

    def reconcile(self, source: SourceRef) -> SyncResult:
        return self.initial_sync(source, SyncBudget())

    def normalize(self, raw: Mapping[str, Any], source: SourceRef) -> SourceItemEnvelope:
        """A ``format=full`` (or ``minimal``) message resource → envelope (labels and IDs)."""
        return self._envelope(raw)

    def _envelope(self, raw: Mapping[str, Any]) -> SourceItemEnvelope:
        message_id, thread_id = raw.get("id"), raw.get("threadId")
        if not (isinstance(message_id, str) and GMAIL_ID.match(message_id)):
            raise MalformedResponseError("message_without_id")
        if not (isinstance(thread_id, str) and GMAIL_ID.match(thread_id)):
            raise MalformedResponseError("message_without_thread")
        labels = raw.get("labelIds", [])
        if not isinstance(labels, list) or not all(isinstance(lb, str) for lb in labels):
            raise MalformedResponseError("malformed_labels")
        structured: dict[str, Any] = {
            "threadId": thread_id,
            "labelIds": labels,
            "selectedLabelIds": self._in_use(labels),
            "content": message_id in self.messages,
        }
        if (history := _optional_int(raw.get("historyId"))) is not None:
            structured["historyId"] = history
        modified = _internal_date(raw.get("internalDate"))
        try:
            return SourceItemEnvelope(
                provider=Provider.GMAIL,
                provider_item_id=message_id,
                item_kind=ItemKind.EMAIL_MESSAGE,
                provider_version=str(structured.get("historyId"))
                if "historyId" in structured
                else None,
                provider_modified_at=modified,
                structured=structured,
                default_authority=SourceAuthority.DIRECT_PARTICIPANT,
                origin_fingerprint=f"gmail:{message_id}",
            )
        except (ValidationError, ValueError) as exc:
            raise MalformedResponseError("invalid_message", str(exc)[:200]) from exc

    def open_push_channel(self, source: SourceRef, request: ChannelRequest) -> OpenedChannel:
        """``users.watch`` (MVP2 11): Gmail publishes to the Pub/Sub ``topic`` when a message
        carrying one of the selected labels changes, and only then (``labelFilterBehavior:
        include``). A new watch replaces the mailbox's previous one, so a changed label
        selection is a new watch, and renewal is the same call. Gmail has no channel ID or
        token: Pub/Sub's signed OIDC token authenticates the push instead."""
        if not request.topic or not request.label_ids:
            raise ValueError("a Gmail watch needs a topic and at least one selected label")
        self._spend(units.UNITS_WATCH)
        body = self._http.post_json(
            self._url("watch"),
            {
                "topicName": request.topic,
                "labelIds": list(request.label_ids),
                "labelFilterBehavior": "include",
            },
        )
        if not isinstance(body, dict) or _optional_int(body.get("historyId")) is None:
            raise MalformedResponseError("invalid_watch", "watch answered without a historyId")
        return OpenedChannel(None, expiration_of(body.get("expiration"), request.expires_at))

    def stop_push_channel(self, channel_id: str, resource_id: str | None) -> None:
        """``users.stop``: ends every watch on the mailbox."""
        self._spend(units.UNITS_STOP)
        self._http.post_json(self._url("stop"), {})

    def profile_address(self) -> str:
        """The mailbox address (Pub/Sub names it in each push). Kept only as a hash."""
        body = self._get(units.UNITS_PROFILE, self._url("profile"))
        address = body.get("emailAddress")
        if not isinstance(address, str) or "@" not in address:
            raise MalformedResponseError("missing_email_address")
        return address

    def on_disconnect(self, source: SourceRef, choice: DisconnectChoice) -> None:
        return None  # no watch to stop while polling; the grant is shared

    # --- provider calls -----------------------------------------------------------------------

    def _url(self, *parts: str) -> str:
        return "/".join([self._config.api_base, "users", "me", *parts])

    def _get(self, units_cost: int, url: str, params: Mapping[str, Any] | None = None) -> Any:
        self._spend(units_cost)
        body = self._http.get_json(url, params)
        if not isinstance(body, dict):
            raise MalformedResponseError("malformed_body", "expected a JSON object")
        return body

    def list_labels(self) -> list[GmailLabelInfo]:
        return labels_of(self._get(units.UNITS_LABELS_LIST, self._url("labels")))

    def _profile_history_id(self) -> str:
        body = self._get(units.UNITS_PROFILE, self._url("profile"))
        history = _optional_int(body.get("historyId"))
        if history is None:
            raise MalformedResponseError("missing_history_id")
        return str(history)

    def _list(self, label: str, budget: SyncBudget, *, window: bool) -> tuple[list[str], bool]:
        """Message IDs carrying ``label`` (newest first), and whether the listing finished."""
        params: dict[str, Any] = {
            "labelIds": label,
            "includeSpamTrash": False,
            "maxResults": self._policy.list_page_size,
        }
        if window:
            params["q"] = f"newer_than:{self._policy.window_days}d"
        ids: list[str] = []
        for _ in range(budget.max_pages):
            body = self._get(units.UNITS_MESSAGES_LIST, self._url("messages"), params)
            messages = body.get("messages", [])
            if not isinstance(messages, list):
                raise MalformedResponseError("malformed_body", "messages is not a list")
            for entry in messages:
                message_id = entry.get("id") if isinstance(entry, dict) else None
                if isinstance(message_id, str) and GMAIL_ID.match(message_id):
                    ids.append(message_id)
            page = body.get("nextPageToken")
            if not (isinstance(page, str) and page):
                return ids, True
            if window and len(ids) >= self._policy.message_cap:
                return ids, True  # enough to fill the cap; the rest is older
            params["pageToken"] = page
        return ids, False

    def _history(self, start: str, label: str, page: str | None) -> dict[str, Any]:
        params: dict[str, Any] = {
            "startHistoryId": start,
            "labelId": label,
            "historyTypes": list(HISTORY_TYPES),
            "maxResults": self._policy.list_page_size,
        }
        if page:
            params["pageToken"] = page
        try:
            body: dict[str, Any] = self._get(units.UNITS_HISTORY_LIST, self._url("history"), params)
        except NotFoundProviderError as exc:
            # "An invalid or out of date startHistoryId typically returns an HTTP 404".
            raise CursorInvalidError("history_gone") from exc
        return body

    def _message_url(self, message_id: str, *rest: str) -> str:
        return self._url("messages", quote(message_id, safe=""), *rest)

    def _fetch_into(self, result: SyncResult, message_id: str) -> None:
        """Read one message in full; keep it only if it carries a selected label."""
        try:
            raw = self._get(
                units.UNITS_MESSAGE_FULL, self._message_url(message_id), {"format": "full"}
            )
        except NotFoundProviderError:
            return  # deleted between the listing and the read
        try:
            if raw.get("id") != message_id:
                raise MalformedResponseError("message_id_mismatch")
            labels = raw.get("labelIds", [])
            if not (isinstance(labels, list) and self._in_use(labels)):
                return  # relabelled since it was listed: never stored
            if not isinstance(raw.get("payload"), dict):
                raise MalformedResponseError("message_without_payload")
            attachments = (
                self._attachments(message_id, raw["payload"]) if self._attachments_on else ()
            )
            self.messages[message_id] = FetchedMessage(_kept_document(raw), attachments)
            result.items.append(self._envelope(raw))
        except MalformedResponseError as exc:
            self.messages.pop(message_id, None)
            result.item_failures.append(ItemFailure(message_id, "malformed", exc.code))

    def _minimal_labels(self, message_id: str) -> list[str] | None:
        try:
            raw = self._get(
                units.UNITS_MESSAGE_MINIMAL, self._message_url(message_id), {"format": "minimal"}
            )
        except NotFoundProviderError:
            return None
        labels = raw.get("labelIds", [])
        return [lb for lb in labels if isinstance(lb, str)] if isinstance(labels, list) else []

    def _attachments(
        self, message_id: str, payload: Mapping[str, Any]
    ) -> tuple[AttachmentContent, ...]:
        out: list[AttachmentContent] = []
        for index, part in enumerate(_parts(payload)):
            body = _body(part)
            attachment_id = body.get("attachmentId")
            filename = part.get("filename")
            mime = str(part.get("mimeType") or "").lower()
            if not (isinstance(attachment_id, str) and isinstance(filename, str) and filename):
                continue
            if mime not in ATTACHMENT_TYPES:
                continue  # only PDF, DOCX and TXT are ever read
            part_id = str(part.get("partId") or index)[:64]
            size = _optional_int(body.get("size"))
            if size is not None and size > ATTACHMENT_MAX_BYTES:
                out.append(AttachmentContent(part_id, filename[:255], mime, size, "too_large"))
                continue
            got = self._get(
                units.UNITS_ATTACHMENT,
                self._message_url(message_id, "attachments", quote(attachment_id, safe="")),
            )
            data = _b64url(got.get("data"))
            if data is None:
                raise MalformedResponseError("malformed_attachment")
            if len(data) > ATTACHMENT_MAX_BYTES:
                out.append(AttachmentContent(part_id, filename[:255], mime, len(data), "too_large"))
                continue
            out.append(AttachmentContent(part_id, filename[:255], mime, len(data), "fetched", data))
        return tuple(out)

    def _labels_item(
        self, message_id: str, labels: list[str] | None, selected: list[str]
    ) -> SourceItemEnvelope:
        """A stored message's labels changed (or were confirmed): no content."""
        structured: dict[str, Any] = {"selectedLabelIds": selected, "content": False}
        if labels is not None:
            structured["labelIds"] = labels
        return SourceItemEnvelope(
            provider=Provider.GMAIL,
            provider_item_id=message_id,
            item_kind=ItemKind.EMAIL_MESSAGE,
            structured=structured,
            default_authority=SourceAuthority.DIRECT_PARTICIPANT,
            origin_fingerprint=f"gmail:{message_id}",
        )

    def _deleted(self, message_id: str) -> SourceItemEnvelope:
        return SourceItemEnvelope(
            provider=Provider.GMAIL,
            provider_item_id=message_id,
            item_kind=ItemKind.EMAIL_MESSAGE,
            deleted=True,
            default_authority=SourceAuthority.DIRECT_PARTICIPANT,
            origin_fingerprint=f"gmail:{message_id}",
        )


# --- helpers -------------------------------------------------------------------------------------


def _optional_int(value: Any) -> int | None:
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.isdigit():
        return int(value)
    return None


def _history_id(value: Any) -> int:
    history = _optional_int(value)
    if history is None:
        raise MalformedResponseError("missing_history_id")
    return history


def _internal_date(value: Any) -> datetime | None:
    millis = _optional_int(value)
    return datetime.fromtimestamp(millis / 1000, tz=UTC) if millis is not None else None


def _history_records(
    body: Mapping[str, Any],
) -> Iterable[tuple[int, str, str, list[str] | None]]:
    """(record id, added | deleted | labels, message ID, the message's labels after it)."""
    history = body.get("history", [])
    if not isinstance(history, list):
        raise MalformedResponseError("malformed_body", "history is not a list")
    for record in history:
        if not isinstance(record, dict):
            continue
        record_id = _history_id(record.get("id"))
        for key, kind in _HISTORY_KEYS:
            entries = record.get(key, [])
            for entry in entries if isinstance(entries, list) else []:
                message = entry.get("message") if isinstance(entry, dict) else None
                message_id = message.get("id") if isinstance(message, dict) else None
                if not (isinstance(message_id, str) and GMAIL_ID.match(message_id)):
                    continue
                labels = message.get("labelIds") if isinstance(message, dict) else None
                kept = (
                    [lb for lb in labels if isinstance(lb, str)]
                    if isinstance(labels, list)
                    else None
                )
                yield record_id, kind, message_id, kept


def _parts(part: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    """Every part of a payload, depth first."""
    out = [part]
    children = part.get("parts")
    for child in children if isinstance(children, list) else []:
        if isinstance(child, Mapping):
            out += _parts(child)
    return out


def _body(part: Mapping[str, Any]) -> dict[str, Any]:
    body = part.get("body")
    return body if isinstance(body, dict) else {}


def _b64url(value: Any) -> bytes | None:
    if not isinstance(value, str):
        return None
    try:
        return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
    except (binascii.Error, ValueError):
        return None


def _kept_part(part: Mapping[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {"mimeType": str(part.get("mimeType") or "text/plain")}
    for key in ("partId", "filename"):
        if isinstance(part.get(key), str) and part.get(key):
            out[key] = part[key]
    headers = part.get("headers")
    out["headers"] = [
        {"name": h["name"], "value": h["value"]}
        for h in (headers if isinstance(headers, list) else [])
        if isinstance(h, dict)
        and isinstance(h.get("name"), str)
        and isinstance(h.get("value"), str)
        and h["name"].lower() in KEPT_HEADERS
    ]
    body = _body(part)
    kept_body: dict[str, Any] = {}
    if _optional_int(body.get("size")) is not None:
        kept_body["size"] = _optional_int(body.get("size"))
    if isinstance(body.get("attachmentId"), str):
        kept_body["attachmentId"] = body["attachmentId"]
    elif out["mimeType"].lower().startswith("text/") and isinstance(body.get("data"), str):
        kept_body["data"] = body["data"]  # text bodies only; never inline images or files
    out["body"] = kept_body
    children = part.get("parts")
    if isinstance(children, list):
        out["parts"] = [_kept_part(c) for c in children if isinstance(c, Mapping)]
    return out


def kept_message(raw: Mapping[str, Any]) -> dict[str, Any]:
    """What is stored of a ``format=full`` message (checklist, "Minimization window")."""
    return {
        "id": raw["id"],
        "threadId": raw.get("threadId"),
        "internalDate": str(raw.get("internalDate") or ""),
        "payload": _kept_part(raw["payload"]),
    }


def _kept_document(raw: Mapping[str, Any]) -> bytes:
    """The kept message as canonical JSON: the same message always gives the same bytes, so
    a re-read makes no new version (labels and historyId live in ``gmail_messages``)."""
    return json.dumps(kept_message(raw), sort_keys=True, separators=(",", ":")).encode()
