"""Mock Google Drive API v3: the subset the Drive connector uses (F11, MVP2 4).

Endpoints, under ``/drive/v3``:

* ``GET  /files/{id}``: the file resource; ``alt=media`` downloads binary content (a Google
  Docs Editors file answers 403 ``fileNotDownloadable``).
* ``GET  /files/{id}/export?mimeType=``: the exported text of a Google Docs Editors file; 403
  ``exportSizeLimitExceeded`` for a file marked too large, 403 ``fileNotExportable`` for a
  binary file.
* ``GET  /changes/startPageToken`` and ``GET /changes?pageToken=``.
* ``POST /changes/watch`` and ``POST /channels/stop``.

**The ``drive.file`` boundary.** With ``drive.file`` the app sees only the files the user picked:
any other file is 404 and its changes are not listed, as at Google. ``drive.readonly`` or
``drive`` sees every file. A token with no Drive scope gets 403 ``insufficientPermissions``.

**Lost access.** An unshared file answers 404 ``notFound`` by default, which is what Google
documents for a file "the user doesn't have read access to" (handle-errors guide). Google's
real answer is still to be confirmed in the staging proof
(``docs/connectors/google-drive-checklist.md``), so ``unshared_status = 403`` gives the 403
``insufficientFilePermissions`` shape instead; a connector must handle both the same way.

Deterministic: ``version``, ``modifiedTime`` and change tokens come from a counter.
"""

import copy
import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response

from autonoetic_mock_providers.push import granted_expiration

BASE_TIME = datetime(2026, 1, 1, tzinfo=UTC)
GOOGLE_APPS = "application/vnd.google-apps."
EXPORT_EXTENSIONS = {
    "text/plain": "txt",
    "text/csv": "csv",
    "text/html": "html",
    "application/pdf": "pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
}
DOWNLOAD_EXTENSIONS = {
    "application/pdf": "pdf",
    "text/plain": "txt",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
}
CHANNEL_TTL = timedelta(days=7)
UNSHARED_STATUSES = (404, 403)  # what a fetch of an unshared file answers; 404 is the default


def _rfc3339(moment: datetime) -> str:
    return moment.isoformat(timespec="milliseconds").replace("+00:00", "Z")


@dataclass
class DriveChange:
    seq: int
    file_id: str
    removed: bool


@dataclass
class DriveState:
    files: dict[str, dict[str, Any]] = field(default_factory=dict)
    # file id -> version -> extension -> bytes (binary download or one export format)
    content: dict[str, dict[int, dict[str, bytes]]] = field(default_factory=dict)
    current: dict[str, int] = field(default_factory=dict)  # file id -> content version served
    export_too_large: set[str] = field(default_factory=set)
    picked: set[str] = field(default_factory=set)
    unshared: set[str] = field(default_factory=set)  # access lost: see ``unshared_status``
    unshared_status: int = 404  # 404 notFound (Google's documented shape) or 403
    deleted: set[str] = field(default_factory=set)  # permanently deleted: 404
    changes: list[DriveChange] = field(default_factory=list)
    seq: int = 0
    channels: dict[str, dict[str, Any]] = field(default_factory=dict)
    account: str = "me@example.com"  # the Google account (about.get); the Gmail address too
    _fixture: (
        tuple[list[dict[str, Any]], dict[str, dict[int, dict[str, bytes]]], set[str]] | None
    ) = None

    # --- fixtures -----------------------------------------------------------------------

    @classmethod
    def from_world(cls, world_dir: Path) -> "DriveState":
        """Load ``drive/files/<id>.json`` and ``drive/content/<id>/v<n>.<ext>``.

        A file resource may carry a private ``"mock": {"export_too_large": true}`` entry; it
        is removed before the resource is served. A world without a ``drive`` folder gives an
        empty Drive."""
        drive_dir = world_dir / "drive"
        state = cls()
        if drive_dir.is_dir():
            files = [
                json.loads(path.read_text(encoding="utf-8"))
                for path in sorted((drive_dir / "files").glob("*.json"))
            ]
            content: dict[str, dict[int, dict[str, bytes]]] = {}
            too_large: set[str] = set()
            for file in files:
                if file.pop("mock", {}).get("export_too_large"):
                    too_large.add(file["id"])
                folder = drive_dir / "content" / file["id"]
                for path in sorted(folder.glob("v*.*")) if folder.is_dir() else []:
                    version = int(path.stem[1:])
                    content.setdefault(file["id"], {}).setdefault(version, {})[path.suffix[1:]] = (
                        path.read_bytes()
                    )
            state._fixture = (files, content, too_large)
        state.reset()
        return state

    def reset(self) -> None:
        files, content, too_large = self._fixture or ([], {}, set())
        self.files, self.current, self.changes, self.channels = {}, {}, [], {}
        self.content = copy.deepcopy(content)
        self.export_too_large = set(too_large)
        self.picked, self.unshared, self.deleted = set(), set(), set()
        self.unshared_status = 404
        self.seq = 0
        for file in files:
            self.current[file["id"]] = min(self.content.get(file["id"], {1: {}}))
            self._store(copy.deepcopy(file), record=False)

    def _store(self, file: dict[str, Any], *, record: bool = True) -> None:
        self.seq += 1
        file["version"] = str(self.seq)
        file["modifiedTime"] = _rfc3339(BASE_TIME + timedelta(minutes=self.seq))
        file.setdefault("trashed", False)
        binary = self.binary(file["id"], file["mimeType"])
        if binary is not None:
            file["md5Checksum"] = hashlib.md5(binary, usedforsecurity=False).hexdigest()
            file["size"] = str(len(binary))
        self.files[file["id"]] = file
        if record:
            self.changes.append(DriveChange(self.seq, file["id"], removed=False))

    def binary(self, file_id: str, mime_type: str) -> bytes | None:
        """The binary content served by ``alt=media`` (None for a Google Docs Editors file)."""
        if mime_type.startswith(GOOGLE_APPS):
            return None
        formats = self.content.get(file_id, {}).get(self.current.get(file_id, 1), {})
        extension = DOWNLOAD_EXTENSIONS.get(mime_type)
        return formats.get(extension) if extension else next(iter(formats.values()), None)

    # --- timeline -----------------------------------------------------------------------

    def pick(self, file_ids: list[str]) -> None:
        """What the Picker grants under ``drive.file``: these files become visible."""
        self.picked.update(i for i in file_ids if i in self.files)

    def apply_change(self, change: dict[str, Any]) -> None:
        """One Drive step: ``edit`` (``file_id``, ``version``), ``rename`` (``file_id``,
        ``name``), ``trash``, ``restore``, ``unshare``, ``reshare`` or ``delete`` (``file_id``)."""
        op, file_id = change["op"], change["file_id"]
        file = self.files[file_id]
        if op == "edit":
            self.current[file_id] = int(change["version"])
            self._store(file)
        elif op == "rename":
            self._store({**file, "name": change["name"]})
        elif op in ("trash", "restore"):
            self._store({**file, "trashed": op == "trash"})
        elif op in ("unshare", "delete"):
            (self.unshared if op == "unshare" else self.deleted).add(file_id)
            self.seq += 1
            self.changes.append(DriveChange(self.seq, file_id, removed=True))
        elif op == "reshare":
            self.unshared.discard(file_id)
            self._store(file)
        else:
            raise ValueError(f"unknown Drive change {op!r}")

    # --- access -------------------------------------------------------------------------

    def set_unshared_status(self, status: int) -> None:
        """How a fetch of an unshared file fails: 404 ``notFound`` or 403
        ``insufficientFilePermissions``."""
        if status not in UNSHARED_STATUSES:
            raise ValueError(f"unshared status must be one of {UNSHARED_STATUSES}")
        self.unshared_status = status

    def visible(self, file_id: str, sees_all: bool) -> bool:
        return (
            file_id in self.files
            and file_id not in self.deleted
            and (sees_all or file_id in self.picked)
        )


def _drive_scopes(scopes: str) -> tuple[bool, bool]:
    """(has a Drive scope, sees every file)."""
    names = scopes.split()
    sees_all = any(s.endswith(("/auth/drive", "drive.readonly")) for s in names)
    return sees_all or any(s.endswith("drive.file") for s in names), sees_all


def add_drive_routes(
    app: FastAPI,
    drive: Callable[[], DriveState],
    granted_scopes: Callable[[Request], str | None],
    now: Callable[[], datetime],
    take_fault: Callable[[str, str, frozenset[str]], Any],
    error: Callable[..., JSONResponse],
) -> None:
    base = "/drive/v3"

    def access(request: Request) -> JSONResponse | bool:
        """The error to answer with, or whether the token sees every file."""
        scopes = granted_scopes(request)
        if scopes is None:
            return error(401, "authError", "Invalid Credentials")
        has_drive, sees_all = _drive_scopes(scopes)
        if not has_drive:
            return error(
                403, "insufficientPermissions", "Request had insufficient authentication scopes."
            )
        return sees_all

    def file_or_error(file_id: str, sees_all: bool) -> dict[str, Any] | JSONResponse:
        state = drive()
        if not state.visible(file_id, sees_all):
            return error(404, "notFound", f"File not found: {file_id}.")
        if file_id in state.unshared:
            if state.unshared_status == 404:
                return error(404, "notFound", f"File not found: {file_id}.")
            return error(
                403,
                "insufficientFilePermissions",
                "The user does not have sufficient permissions for this file.",
            )
        return state.files[file_id]

    @app.get(base + "/files/{file_id}")
    def files_get(request: Request, file_id: str, alt: str | None = None) -> Response:
        sees_all = access(request)
        if isinstance(sees_all, JSONResponse):
            return sees_all
        file = file_or_error(file_id, sees_all)
        if isinstance(file, JSONResponse):
            return file
        if alt != "media":
            return JSONResponse(file)
        binary = drive().binary(file_id, file["mimeType"])
        if binary is None:
            return error(
                403,
                "fileNotDownloadable",
                "Only files with binary content can be downloaded. Use Export with Docs Editors "
                "files.",
            )
        return Response(binary, media_type=file["mimeType"])

    @app.get(base + "/files/{file_id}/export")
    def files_export(request: Request, file_id: str, mimeType: str) -> Response:
        sees_all = access(request)
        if isinstance(sees_all, JSONResponse):
            return sees_all
        file = file_or_error(file_id, sees_all)
        if isinstance(file, JSONResponse):
            return file
        if not file["mimeType"].startswith(GOOGLE_APPS):
            return error(403, "fileNotExportable", "Export only supports Docs Editors files.")
        state = drive()
        if file_id in state.export_too_large or take_fault(
            "GET", request.url.path, frozenset({"export_too_large"})
        ):
            return error(403, "exportSizeLimitExceeded", "This file is too large to be exported.")
        extension = EXPORT_EXTENSIONS.get(mimeType)
        formats = state.content.get(file_id, {}).get(state.current[file_id], {})
        if extension is None or extension not in formats:
            return error(
                400, "badRequest", f"The requested conversion is not supported: {mimeType}"
            )
        return Response(formats[extension], media_type=mimeType)

    @app.get(f"{base}/changes/startPageToken")
    def start_page_token(request: Request) -> Response:
        sees_all = access(request)
        if isinstance(sees_all, JSONResponse):
            return sees_all
        return JSONResponse(
            {"kind": "drive#startPageToken", "startPageToken": str(drive().seq + 1)}
        )

    @app.get(f"{base}/changes")
    def changes_list(
        request: Request, pageToken: str, pageSize: int = 100, includeRemoved: bool = True
    ) -> Response:
        sees_all = access(request)
        if isinstance(sees_all, JSONResponse):
            return sees_all
        state = drive()
        if not pageToken.isdigit() or not 1 <= int(pageToken) <= state.seq + 1:
            return error(400, "invalid", "Invalid Value")
        start, size = int(pageToken), min(max(pageSize, 1), 1000)
        # Drive reports only the most recent change to each file since the token, with the
        # file's state now. drive.file: only picked files, a removal included (it is how the app
        # learns that it lost access).
        latest: dict[str, DriveChange] = {}
        for c in state.changes:
            if c.seq >= start and (sees_all or c.file_id in state.picked):
                latest[c.file_id] = c
        found = sorted(
            (c for c in latest.values() if includeRemoved or not c.removed), key=lambda c: c.seq
        )
        page = found[:size]
        changes = []
        for change in page:
            entry: dict[str, Any] = {
                "kind": "drive#change",
                "changeType": "file",
                "fileId": change.file_id,
                "removed": change.removed,
                "time": _rfc3339(BASE_TIME + timedelta(minutes=change.seq)),
            }
            if not change.removed:
                entry["file"] = state.files[change.file_id]
            changes.append(entry)
        body: dict[str, Any] = {"kind": "drive#changeList", "changes": changes}
        if len(found) > size:
            body["nextPageToken"] = str(found[size].seq)
        else:
            body["newStartPageToken"] = str(state.seq + 1)
        return JSONResponse(body)

    @app.post(f"{base}/changes/watch")
    async def changes_watch(request: Request, pageToken: str) -> Response:
        sees_all = access(request)
        if isinstance(sees_all, JSONResponse):
            return sees_all
        spec = await request.json()
        if spec.get("type") != "web_hook" or not spec.get("id") or not spec.get("address"):
            return error(400, "invalid", "A web_hook channel needs id and address")
        expiration = granted_expiration(now(), spec.get("expiration"), CHANNEL_TTL)
        resource_id = hashlib.sha256(spec["id"].encode()).hexdigest()[:24]
        channel = {
            "kind": "api#channel",
            "id": spec["id"],
            "resourceId": resource_id,
            "resourceUri": f"https://www.googleapis.com/drive/v3/changes?pageToken={pageToken}",
            "token": spec.get("token", ""),
            "expiration": str(int(expiration.timestamp() * 1000)),
        }
        drive().channels[spec["id"]] = {**channel, "address": spec["address"]}
        return JSONResponse(channel)

    @app.post(f"{base}/channels/stop")
    async def channels_stop(request: Request) -> Response:
        sees_all = access(request)
        if isinstance(sees_all, JSONResponse):
            return sees_all
        spec = await request.json()
        channel = drive().channels.get(spec.get("id", ""))
        if channel is None or channel["resourceId"] != spec.get("resourceId"):
            return error(404, "notFound", "Channel not found")
        del drive().channels[spec["id"]]
        return Response(status_code=204)
