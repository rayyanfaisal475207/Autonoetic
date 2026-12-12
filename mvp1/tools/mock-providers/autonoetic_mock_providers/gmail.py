"""Mock Gmail API v1: the subset the Gmail connector uses (F11, MVP2 5).

Endpoints, under ``/gmail/v1/users/me``:

* ``GET  /profile``: address, totals and the current ``historyId``.
* ``GET  /labels``: ``users.labels.list``.
* ``GET  /messages``: ``labelIds`` (all must match), ``q`` (``newer_than:Nd``, ``after:``,
  ``before:``), ``includeSpamTrash``, ``maxResults``, ``pageToken``; newest first.
* ``GET  /messages/{id}``: ``format=full`` (default), ``metadata`` (with ``metadataHeaders``)
  or ``minimal``. An attachment part (one with ``body.attachmentId``) is served without its
  ``data``, as Gmail does: the bytes come from the attachments endpoint.
* ``GET  /messages/{id}/attachments/{attachmentId}``: ``{attachmentId, size, data}``.
* ``GET  /history``: ``startHistoryId`` (404 once it is older than the retained history),
  ``labelId``, ``historyTypes``, ``maxResults``, ``pageToken``.
* ``POST /watch`` and ``POST /stop``.

Every endpoint needs a token granted a Gmail read scope; otherwise 403
``insufficientPermissions``, as Google answers.

The mailbox is deterministic: ``historyId`` values come from a counter, never the clock.
Timeline steps (``add``, ``label_add``, ``label_remove``, ``delete``, ``invalidate_history``) are
applied with :meth:`GmailState.apply_change`, or ``POST /_admin/changes`` with ``{"gmail": …}``.
"""

import copy
import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response

GMAIL_READ_SCOPES = ("gmail.readonly", "gmail.modify", "gmail.metadata", "https://mail.google.com/")
HISTORY_TYPES = frozenset({"messageAdded", "messageDeleted", "labelAdded", "labelRemoved"})
WATCH_TTL = timedelta(days=7)
DEFAULT_ADDRESS = "me@example.com"
_HISTORY_KEYS = {
    "messageAdded": "messagesAdded",
    "messageDeleted": "messagesDeleted",
    "labelAdded": "labelsAdded",
    "labelRemoved": "labelsRemoved",
}


@dataclass
class HistoryRecord:
    id: int
    kind: str  # one of HISTORY_TYPES
    message_id: str
    thread_id: str
    label_ids: list[str]  # the message's labels after the change
    changed_labels: list[str] = field(default_factory=list)  # for labelAdded / labelRemoved


@dataclass
class GmailState:
    address: str = DEFAULT_ADDRESS
    labels: list[dict[str, Any]] = field(default_factory=list)
    messages: dict[str, dict[str, Any]] = field(default_factory=dict)
    history: list[HistoryRecord] = field(default_factory=list)
    history_id: int = 0
    history_floor: int = 0  # a startHistoryId below this is no longer available (404)
    watch: dict[str, Any] | None = None
    _fixture: tuple[str, list[dict[str, Any]], list[dict[str, Any]]] | None = None

    # --- fixtures -----------------------------------------------------------------------

    @classmethod
    def from_world(cls, world_dir: Path) -> "GmailState":
        """Load ``gmail/labels.json``, ``gmail/messages/*.json`` and ``gmail/profile.json``.

        A world without a ``gmail`` folder gives an empty mailbox."""
        gmail_dir = world_dir / "gmail"
        state = cls()
        if gmail_dir.is_dir():
            profile = gmail_dir / "profile.json"
            address = (
                json.loads(profile.read_text(encoding="utf-8"))["emailAddress"]
                if profile.exists()
                else DEFAULT_ADDRESS
            )
            labels = json.loads((gmail_dir / "labels.json").read_text(encoding="utf-8"))
            messages = [
                json.loads(path.read_text(encoding="utf-8"))
                for path in sorted((gmail_dir / "messages").glob("*.json"))
            ]
            state._fixture = (address, labels["labels"], messages)
        state.reset()
        return state

    def reset(self) -> None:
        address, labels, messages = self._fixture or (DEFAULT_ADDRESS, [], [])
        self.address = address
        self.labels = copy.deepcopy(labels)
        self.messages, self.history = {}, []
        self.history_id = self.history_floor = 0
        self.watch = None
        # Fixture messages are the mailbox's starting point, not history: a history listing
        # from the profile's historyId shows only what happens after the initial sync.
        for message in sorted(messages, key=_sort_key):
            self.history_id += 1
            self._put(copy.deepcopy(message))

    def _put(self, message: dict[str, Any]) -> None:
        message["historyId"] = str(self.history_id)
        message.setdefault("labelIds", [])
        self.messages[message["id"]] = message

    # --- timeline -----------------------------------------------------------------------

    def apply_change(self, change: dict[str, Any]) -> None:
        """One mailbox step: ``add`` (``message``), ``label_add`` / ``label_remove``
        (``message_id``, ``label_ids``), ``delete`` (``message_id``) or ``invalidate_history``."""
        op = change["op"]
        if op == "invalidate_history":
            # Every historyId issued so far is refused (404). The next one, which getProfile
            # returns from now on, is valid, so a full resync's cursor works, as at Google.
            self.history_id += 1
            self.history_floor = self.history_id
            return
        if op == "add":
            message = copy.deepcopy(change["message"])
            self._record("messageAdded", message, [])
            self._put(message)
            return
        message = self.messages[change["message_id"]]
        if op == "delete":
            self._record("messageDeleted", message, [])
            del self.messages[message["id"]]
            return
        wanted = list(change["label_ids"])
        if op == "label_add":
            changed = [label for label in wanted if label not in message["labelIds"]]
            message["labelIds"] = [*message["labelIds"], *changed]
            kind = "labelAdded"
        elif op == "label_remove":
            changed = [label for label in wanted if label in message["labelIds"]]
            message["labelIds"] = [label for label in message["labelIds"] if label not in changed]
            kind = "labelRemoved"
        else:
            raise ValueError(f"unknown Gmail change {op!r}")
        if changed:
            self._record(kind, message, changed)
            message["historyId"] = str(self.history_id)

    def _record(self, kind: str, message: dict[str, Any], changed: list[str]) -> None:
        self.history_id += 1
        self.history.append(
            HistoryRecord(
                id=self.history_id,
                kind=kind,
                message_id=message["id"],
                thread_id=message["threadId"],
                label_ids=list(message.get("labelIds", [])),
                changed_labels=changed,
            )
        )

    def invalidate_history(self) -> None:
        self.apply_change({"op": "invalidate_history"})

    # --- queries ------------------------------------------------------------------------

    def listed(
        self, label_ids: list[str], query: str, include_spam_trash: bool, now: datetime
    ) -> list[dict[str, Any]]:
        """Messages that carry **every** label in ``label_ids`` and match ``query``, newest
        first."""
        matches = _query_filter(query, now)
        hidden = set() if include_spam_trash else {"SPAM", "TRASH"}
        found = [
            m
            for m in self.messages.values()
            if all(label in m["labelIds"] for label in label_ids)
            and not hidden.intersection(m["labelIds"])
            and matches(m)
        ]
        return sorted(found, key=_sort_key, reverse=True)


def _sort_key(message: dict[str, Any]) -> tuple[int, str]:
    return int(message.get("internalDate", "0")), message["id"]


def _query_filter(query: str, now: datetime) -> Callable[[dict[str, Any]], bool]:
    """Gmail search, only the terms the connector sends: ``newer_than:Nd``, ``after:`` and
    ``before:`` (epoch seconds or ``YYYY/MM/DD``). Anything else is refused, so a connector
    that relies on another term fails loudly here instead of passing by accident."""
    after: datetime | None = None
    before: datetime | None = None
    for term in query.split():
        if m := re.fullmatch(r"newer_than:(\d+)d", term):
            after = now - timedelta(days=int(m.group(1)))
        elif m := re.fullmatch(r"(after|before):(\S+)", term):
            moment = _search_time(m.group(2))
            if m.group(1) == "after":
                after = moment
            else:
                before = moment
        else:
            raise ValueError(f"the mock supports newer_than, after and before only: {term!r}")

    def matches(message: dict[str, Any]) -> bool:
        sent = datetime.fromtimestamp(int(message.get("internalDate", "0")) / 1000, tz=UTC)
        return (after is None or sent > after) and (before is None or sent < before)

    return matches


def _search_time(value: str) -> datetime:
    if value.isdigit():
        return datetime.fromtimestamp(int(value), tz=UTC)
    return datetime.strptime(value, "%Y/%m/%d").replace(tzinfo=UTC)


def _metadata_view(message: dict[str, Any], wanted: list[str]) -> dict[str, Any]:
    headers = message.get("payload", {}).get("headers", [])
    if wanted:
        lowered = {name.lower() for name in wanted}
        headers = [h for h in headers if h["name"].lower() in lowered]
    payload = {
        key: value
        for key, value in message.get("payload", {}).items()
        if key not in ("parts", "body")
    }
    return {**_minimal_view(message), "payload": {**payload, "headers": headers}}


def _without_attachment_data(part: dict[str, Any]) -> dict[str, Any]:
    out = dict(part)
    body = part.get("body")
    if isinstance(body, dict) and body.get("attachmentId"):
        out["body"] = {k: v for k, v in body.items() if k != "data"}
    if isinstance(part.get("parts"), list):
        out["parts"] = [_without_attachment_data(child) for child in part["parts"]]
    return out


def _full_view(message: dict[str, Any]) -> dict[str, Any]:
    if "payload" not in message:
        return message
    return {**message, "payload": _without_attachment_data(message["payload"])}


def _attachment(part: dict[str, Any], attachment_id: str) -> dict[str, Any] | None:
    body = part.get("body")
    if isinstance(body, dict) and body.get("attachmentId") == attachment_id:
        return body
    for child in part.get("parts", []) if isinstance(part.get("parts"), list) else []:
        if (found := _attachment(child, attachment_id)) is not None:
            return found
    return None


def _minimal_view(message: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in message.items() if key != "payload"}


def _history_json(record: HistoryRecord) -> dict[str, Any]:
    message = {"id": record.message_id, "threadId": record.thread_id, "labelIds": record.label_ids}
    entry: dict[str, Any] = {"message": message}
    if record.kind in ("labelAdded", "labelRemoved"):
        entry["labelIds"] = record.changed_labels
    return {
        "id": str(record.id),
        "messages": [{"id": record.message_id, "threadId": record.thread_id}],
        _HISTORY_KEYS[record.kind]: [entry],
    }


def add_gmail_routes(
    app: FastAPI,
    gmail: Callable[[], GmailState],
    granted_scopes: Callable[[Request], str | None],
    now: Callable[[], datetime],
    error: Callable[..., JSONResponse],
) -> None:
    """Register the Gmail routes. ``granted_scopes`` returns the scopes of the request's bearer
    token, or None when the token is missing or expired."""
    base = "/gmail/v1/users/me"

    def denied(request: Request) -> JSONResponse | None:
        scopes = granted_scopes(request)
        if scopes is None:
            return error(401, "authError", "Invalid Credentials")
        if not any(s.endswith(GMAIL_READ_SCOPES) for s in scopes.split()):
            return error(
                403, "insufficientPermissions", "Request had insufficient authentication scopes."
            )
        return None

    @app.get(f"{base}/profile")
    def profile(request: Request) -> Response:
        if (refused := denied(request)) is not None:
            return refused
        state = gmail()
        threads = {m["threadId"] for m in state.messages.values()}
        return JSONResponse(
            {
                "emailAddress": state.address,
                "messagesTotal": len(state.messages),
                "threadsTotal": len(threads),
                "historyId": str(state.history_id),
            }
        )

    @app.get(f"{base}/labels")
    def labels(request: Request) -> Response:
        if (refused := denied(request)) is not None:
            return refused
        return JSONResponse({"labels": gmail().labels})

    @app.get(f"{base}/messages")
    def messages_list(
        request: Request,
        q: str = "",
        maxResults: int = 100,
        pageToken: str | None = None,
        includeSpamTrash: bool = False,
    ) -> Response:
        if (refused := denied(request)) is not None:
            return refused
        label_ids = request.query_params.getlist("labelIds")
        try:
            found = gmail().listed(label_ids, q, includeSpamTrash, now())
        except ValueError as exc:
            return error(400, "invalidArgument", str(exc))
        size = min(max(maxResults, 1), 500)
        offset = int(pageToken or 0)
        page = found[offset : offset + size]
        body: dict[str, Any] = {"resultSizeEstimate": len(found)}
        if page:
            body["messages"] = [{"id": m["id"], "threadId": m["threadId"]} for m in page]
        if offset + size < len(found):
            body["nextPageToken"] = str(offset + size)
        return JSONResponse(body)

    @app.get(base + "/messages/{message_id}")
    def messages_get(request: Request, message_id: str, format: str = "full") -> Response:
        if (refused := denied(request)) is not None:
            return refused
        message = gmail().messages.get(message_id)
        if message is None:
            return error(404, "notFound", "Requested entity was not found.")
        if format == "full":
            return JSONResponse(_full_view(message))
        if format == "metadata":
            wanted = request.query_params.getlist("metadataHeaders")
            return JSONResponse(_metadata_view(message, wanted))
        if format == "minimal":
            return JSONResponse(_minimal_view(message))
        return error(400, "invalidArgument", f"format {format!r} is not supported by the mock")

    @app.get(base + "/messages/{message_id}/attachments/{attachment_id}")
    def attachments_get(request: Request, message_id: str, attachment_id: str) -> Response:
        if (refused := denied(request)) is not None:
            return refused
        message = gmail().messages.get(message_id)
        body = _attachment(message.get("payload", {}), attachment_id) if message else None
        if body is None or "data" not in body:
            return error(404, "notFound", "Requested entity was not found.")
        size = body.get("size", 0)
        return JSONResponse({"attachmentId": attachment_id, "size": size, "data": body["data"]})

    @app.get(f"{base}/history")
    def history_list(
        request: Request,
        startHistoryId: int,
        labelId: str | None = None,
        maxResults: int = 100,
        pageToken: str | None = None,
    ) -> Response:
        if (refused := denied(request)) is not None:
            return refused
        state = gmail()
        if startHistoryId < state.history_floor:
            return error(404, "notFound", "Requested entity was not found.")
        types = set(request.query_params.getlist("historyTypes")) or set(HISTORY_TYPES)
        records = [
            r
            for r in state.history
            if r.id > startHistoryId
            and r.kind in types
            and (labelId is None or labelId in r.label_ids or labelId in r.changed_labels)
        ]
        size = min(max(maxResults, 1), 500)
        offset = int(pageToken or 0)
        body: dict[str, Any] = {"historyId": str(state.history_id)}
        page = records[offset : offset + size]
        if page:
            body["history"] = [_history_json(r) for r in page]
        if offset + size < len(records):
            body["nextPageToken"] = str(offset + size)
        return JSONResponse(body)

    @app.post(f"{base}/watch")
    async def watch(request: Request) -> Response:
        if (refused := denied(request)) is not None:
            return refused
        spec = await request.json()
        if not spec.get("topicName"):
            return error(400, "invalidArgument", "topicName is required")
        state = gmail()
        expiration = now() + WATCH_TTL
        state.watch = {
            "topicName": spec["topicName"],
            "labelIds": list(spec.get("labelIds", [])),
            "labelFilterBehavior": spec.get("labelFilterBehavior", "include"),
            "expiration": expiration,
        }
        return JSONResponse(
            {
                "historyId": str(state.history_id),
                "expiration": str(int(expiration.timestamp() * 1000)),
            }
        )

    @app.post(f"{base}/stop")
    def stop(request: Request) -> Response:
        if (refused := denied(request)) is not None:
            return refused
        gmail().watch = None
        return Response(status_code=204)
