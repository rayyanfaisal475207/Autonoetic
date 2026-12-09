"""Write endpoints of the mock Gmail and Drive: what the world generator's seeding tool calls
(F12, A27). The product never calls them: it asks only for ``gmail.readonly`` and ``drive.file``
reads.

Gmail, under ``/gmail/v1/users/me``:

* ``POST /labels``: ``users.labels.create`` (409 for a name that exists);
* ``POST /messages/import``: ``users.messages.import`` of a base64url RFC 5322 message, with
  ``labelIds``; the thread is the one a ``References`` / ``In-Reply-To`` header points into,
  as Gmail threads an imported message, otherwise a new one;
* ``POST /messages/{id}/modify``: ``addLabelIds`` / ``removeLabelIds``;
* ``POST /messages/{id}/trash``.

These need ``gmail.insert``, ``gmail.labels`` or ``gmail.modify`` (or full mail): a read-only
token gets 403 ``insufficientPermissions``.

Drive:

* ``GET  /drive/v3/about?fields=user``: the account's address;
* ``POST /upload/drive/v3/files?uploadType=multipart``: create a file from JSON metadata and
  media. A text or CSV upload with a Google Docs or Sheets ``mimeType`` is converted, as Drive
  does: its bytes become the file's export. A file the app creates is visible to it under
  ``drive.file``;
* ``PATCH /upload/drive/v3/files/{id}?uploadType=media``: new content (a new version);
* ``PATCH /drive/v3/files/{id}``: ``name`` and ``trashed``;
* ``DELETE /drive/v3/files/{id}``.

Writes need ``drive.file`` (only on files the app created or was granted) or ``drive``.

IDs come from counters, so the same calls give the same IDs.
"""

import base64
import binascii
import email
import email.policy
import json
import re
from collections.abc import Callable
from email.message import Message
from email.utils import parsedate_to_datetime
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response

from autonoetic_mock_providers.drive import GOOGLE_APPS, DriveState
from autonoetic_mock_providers.gmail import GmailState

GMAIL_WRITE_SCOPES = ("gmail.insert", "gmail.labels", "gmail.modify", "https://mail.google.com/")
_FOLD = re.compile(r"\r?\n(?=[ \t])")
_MESSAGE_IDS = re.compile(r"<[^<>\s]+>")
# Upload media types and the extension the content is kept under; a Docs Editors conversion
# keeps the text as the export Drive would give back.
CONVERSIONS = {
    ("application/vnd.google-apps.document", "text/plain"): "txt",
    ("application/vnd.google-apps.spreadsheet", "text/csv"): "csv",
}
BINARY_EXTENSIONS = {
    "application/pdf": "pdf",
    "text/plain": "txt",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
}


def _headers(part: Message) -> list[dict[str, str]]:
    return [
        {"name": name, "value": _FOLD.sub("", str(value)).strip()}
        for name, value in part.raw_items()
    ]


def _text(part: Message) -> str:
    data = part.get_payload(decode=True)
    raw = data if isinstance(data, bytes) else b""
    return raw.decode(part.get_content_charset() or "utf-8").replace("\r\n", "\n")


def _data(text: str) -> dict[str, Any]:
    raw = text.encode("utf-8")
    return {"size": len(raw), "data": base64.urlsafe_b64encode(raw).decode("ascii")}


def _part(part: Message, part_id: str) -> dict[str, Any]:
    out: dict[str, Any] = {
        "partId": part_id,
        "mimeType": part.get_content_type(),
        "filename": part.get_filename() or "",
        "headers": _headers(part),
    }
    if part.is_multipart():
        out["body"] = {"size": 0}
        children = [c for c in part.get_payload() if isinstance(c, Message)]
        prefix = f"{part_id}." if part_id else ""
        out["parts"] = [_part(child, f"{prefix}{i}") for i, child in enumerate(children)]
    else:
        out["body"] = _data(_text(part))
    return out


def message_from_raw(
    raw: bytes, message_id: str, thread_id: str, label_ids: list[str]
) -> dict[str, Any]:
    """A ``format=full`` resource of an imported RFC 5322 message."""
    parsed = email.message_from_bytes(raw, policy=email.policy.compat32)
    payload = _part(parsed, "")
    date = parsed.get("Date")
    internal = int(parsedate_to_datetime(date).timestamp() * 1000) if date else 0
    plain = next((_text(p) for p in parsed.walk() if p.get_content_type() == "text/plain"), "")
    return {
        "id": message_id,
        "threadId": thread_id,
        "labelIds": label_ids,
        "snippet": " ".join(plain.split())[:200],
        "internalDate": str(internal),
        "sizeEstimate": len(raw),
        "payload": payload,
    }


def _header(message: dict[str, Any], name: str) -> str:
    for header in message.get("payload", {}).get("headers", []):
        if header["name"].lower() == name.lower():
            return str(header["value"])
    return ""


def add_write_routes(
    app: FastAPI,
    gmail: Callable[[], GmailState],
    drive: Callable[[], DriveState],
    granted_scopes: Callable[[Request], str | None],
    error: Callable[..., JSONResponse],
) -> None:
    base = "/gmail/v1/users/me"

    def gmail_denied(request: Request) -> JSONResponse | None:
        scopes = granted_scopes(request)
        if scopes is None:
            return error(401, "authError", "Invalid Credentials")
        if not any(s.endswith(GMAIL_WRITE_SCOPES) for s in scopes.split()):
            return error(
                403, "insufficientPermissions", "Request had insufficient authentication scopes."
            )
        return None

    @app.post(f"{base}/labels")
    async def labels_create(request: Request) -> Response:
        if (refused := gmail_denied(request)) is not None:
            return refused
        spec = await request.json()
        state = gmail()
        name = str(spec.get("name", "")).strip()
        if not name:
            return error(400, "invalidArgument", "Invalid label name")
        if any(label["name"].lower() == name.lower() for label in state.labels):
            return error(409, "alreadyExists", "Label name exists or conflicts")
        numbers = [
            int(label["id"].removeprefix("Label_"))
            for label in state.labels
            if label["id"].startswith("Label_") and label["id"][6:].isdigit()
        ]
        label = {
            "id": f"Label_{max(numbers, default=0) + 1}",
            "name": name,
            "type": "user",
            "messageListVisibility": spec.get("messageListVisibility", "show"),
            "labelListVisibility": spec.get("labelListVisibility", "labelShow"),
        }
        state.labels.append(label)
        return JSONResponse(label)

    @app.post(f"{base}/messages/import")
    async def messages_import(request: Request) -> Response:
        if (refused := gmail_denied(request)) is not None:
            return refused
        spec = await request.json()
        try:
            raw = base64.urlsafe_b64decode(str(spec.get("raw", "")) + "==")
        except (binascii.Error, ValueError):
            return error(400, "invalidArgument", "raw is not base64url")
        if not raw.strip():
            return error(400, "invalidArgument", "raw is required")
        state = gmail()
        known = {label["id"] for label in state.labels} | {"INBOX", "SENT", "UNREAD"}
        label_ids = list(spec.get("labelIds", []))
        unknown = [label for label in label_ids if label not in known]
        if unknown:
            return error(400, "invalidArgument", f"Invalid label: {unknown[0]}")
        parsed = email.message_from_bytes(raw, policy=email.policy.compat32)
        referenced = _MESSAGE_IDS.findall(
            f"{parsed.get('References', '')} {parsed.get('In-Reply-To', '')}"
        )
        by_header = {_header(m, "Message-ID"): m for m in state.messages.values()}
        parent = next((by_header[r] for r in reversed(referenced) if r in by_header), None)
        message_id = format(0x18F0000000000 + len(state.messages) + len(state.history) + 1, "x")
        thread_id = parent["threadId"] if parent is not None else message_id
        message = message_from_raw(raw, message_id, thread_id, label_ids)
        state.apply_change({"op": "add", "message": message})
        return JSONResponse({"id": message_id, "threadId": thread_id, "labelIds": label_ids})

    @app.post(base + "/messages/{message_id}/modify")
    async def messages_modify(request: Request, message_id: str) -> Response:
        if (refused := gmail_denied(request)) is not None:
            return refused
        state = gmail()
        if message_id not in state.messages:
            return error(404, "notFound", "Requested entity was not found.")
        spec = await request.json()
        if spec.get("addLabelIds"):
            state.apply_change(
                {"op": "label_add", "message_id": message_id, "label_ids": spec["addLabelIds"]}
            )
        if spec.get("removeLabelIds"):
            state.apply_change(
                {
                    "op": "label_remove",
                    "message_id": message_id,
                    "label_ids": spec["removeLabelIds"],
                }
            )
        message = state.messages[message_id]
        return JSONResponse(
            {"id": message_id, "threadId": message["threadId"], "labelIds": message["labelIds"]}
        )

    @app.post(base + "/messages/{message_id}/trash")
    def messages_trash(request: Request, message_id: str) -> Response:
        if (refused := gmail_denied(request)) is not None:
            return refused
        state = gmail()
        if message_id not in state.messages:
            return error(404, "notFound", "Requested entity was not found.")
        state.apply_change({"op": "label_add", "message_id": message_id, "label_ids": ["TRASH"]})
        message = state.messages[message_id]
        return JSONResponse(
            {"id": message_id, "threadId": message["threadId"], "labelIds": message["labelIds"]}
        )

    # --- Drive --------------------------------------------------------------------------------

    def drive_access(request: Request) -> JSONResponse | bool:
        """The error, or whether the token may write every file (``drive``)."""
        scopes = granted_scopes(request)
        if scopes is None:
            return error(401, "authError", "Invalid Credentials")
        names = scopes.split()
        if any(s.endswith("/auth/drive") for s in names):
            return True
        if any(s.endswith("drive.file") for s in names):
            return False
        return error(
            403, "insufficientPermissions", "Request had insufficient authentication scopes."
        )

    def writable(file_id: str, all_files: bool) -> JSONResponse | None:
        state = drive()
        if file_id not in state.files or file_id in state.deleted:
            return error(404, "notFound", f"File not found: {file_id}.")
        if not all_files and file_id not in state.picked:
            return error(404, "notFound", f"File not found: {file_id}.")
        return None

    @app.get("/drive/v3/about")
    def about(request: Request) -> Response:
        if isinstance(access := drive_access(request), JSONResponse):
            return access
        return JSONResponse(
            {
                "kind": "drive#about",
                "user": {
                    "kind": "drive#user",
                    "displayName": drive().account,
                    "emailAddress": drive().account,
                    "me": True,
                },
            }
        )

    @app.post("/upload/drive/v3/files")
    async def files_create(request: Request, uploadType: str = "multipart") -> Response:
        if isinstance(access := drive_access(request), JSONResponse):
            return access
        if uploadType != "multipart":
            return error(400, "badRequest", "The mock supports uploadType=multipart only")
        content_type = request.headers.get("content-type", "")
        body = await request.body()
        container = email.message_from_bytes(
            f"Content-Type: {content_type}\r\n\r\n".encode() + body, policy=email.policy.compat32
        )
        found = container.get_payload() if container.is_multipart() else []
        parts = [p for p in found if isinstance(p, Message)]
        if len(parts) != 2:
            return error(400, "badRequest", "Expected metadata and media parts")
        head = parts[0].get_payload(decode=True)
        metadata = json.loads(head if isinstance(head, bytes) and head else b"{}")
        media_type = parts[1].get_content_type()
        media = parts[1].get_payload(decode=True)
        data = media if isinstance(media, bytes) else b""
        mime_type = str(metadata.get("mimeType") or media_type)
        if mime_type.startswith(GOOGLE_APPS):
            extension = CONVERSIONS.get((mime_type, media_type))
            if extension is None:
                return error(400, "badRequest", f"Cannot convert {media_type} to {mime_type}")
        else:
            extension = BINARY_EXTENSIONS.get(mime_type, "bin")
        state = drive()
        file_id = f"upl{len(state.files) + 1:05d}"
        state.content[file_id] = {1: {extension: data}}
        state.current[file_id] = 1
        owner = {"displayName": state.account, "emailAddress": state.account, "me": True}
        resource = {
            "kind": "drive#file",
            "id": file_id,
            "name": str(metadata.get("name", "Untitled")),
            "mimeType": mime_type,
            "owners": [owner],
            "lastModifyingUser": owner,
        }
        state._store(resource)
        state.picked.add(file_id)  # files the app creates are visible to it under drive.file
        return JSONResponse(state.files[file_id])

    @app.patch("/upload/drive/v3/files/{file_id}")
    async def files_update_media(
        request: Request, file_id: str, uploadType: str = "media"
    ) -> Response:
        if isinstance(access := drive_access(request), JSONResponse):
            return access
        if (refused := writable(file_id, access)) is not None:
            return refused
        if uploadType != "media":
            return error(400, "badRequest", "The mock supports uploadType=media only")
        state = drive()
        file = state.files[file_id]
        data = await request.body()
        media_type = request.headers.get("content-type", "application/octet-stream").split(";")[0]
        if file["mimeType"].startswith(GOOGLE_APPS):
            extension = CONVERSIONS.get((file["mimeType"], media_type))
            if extension is None:
                return error(400, "badRequest", f"Cannot convert {media_type}")
        else:
            extension = BINARY_EXTENSIONS.get(file["mimeType"], "bin")
        version = max(state.content.get(file_id, {0: {}})) + 1
        state.content.setdefault(file_id, {})[version] = {extension: data}
        state.apply_change({"op": "edit", "file_id": file_id, "version": version})
        return JSONResponse(state.files[file_id])

    @app.patch("/drive/v3/files/{file_id}")
    async def files_update(request: Request, file_id: str) -> Response:
        if isinstance(access := drive_access(request), JSONResponse):
            return access
        if (refused := writable(file_id, access)) is not None:
            return refused
        spec = await request.json()
        state = drive()
        if "name" in spec:
            state.apply_change({"op": "rename", "file_id": file_id, "name": str(spec["name"])})
        if "trashed" in spec:
            op = "trash" if spec["trashed"] else "restore"
            state.apply_change({"op": op, "file_id": file_id})
        return JSONResponse(state.files[file_id])

    @app.delete("/drive/v3/files/{file_id}")
    def files_delete(request: Request, file_id: str) -> Response:
        if isinstance(access := drive_access(request), JSONResponse):
            return access
        if (refused := writable(file_id, access)) is not None:
            return refused
        drive().apply_change({"op": "delete", "file_id": file_id})
        return Response(status_code=204)
