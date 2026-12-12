"""Drive v3 resources, exports, binaries and the change timeline of a world (F12; mvp2 §5.3).

Writes exactly what the mock Drive loads (``tools/mock-providers``, ``DriveState.from_world``):

    drive/files/<file id>.json              Drive v3 file resources, picked and unpicked; a file
                                            over the export limit carries the mock's private
                                            {"mock": {"export_too_large": true}} (removed
                                            before it is served)
    drive/content/<file id>/v<n>.<ext>      per version: a Doc's text/plain export (.txt), a
                                            Sheet's CSV export (.csv), or the binary file
                                            (.pdf, .docx, .txt)
    drive/transcripts/<file id>/v<n>.txt    the parser's canonical text of each version: what
                                            the evidence offsets point into
    drive/picker.json                       what the persona picks, with the authority tag
    drive/changes.jsonl                     timeline steps for POST /_admin/changes
                                            ({"drive": …}): edit, trash, restore, unshare …

Exports look like Google's: a Doc's text export starts with a UTF-8 byte-order mark and uses
CRLF line endings; a Sheet's CSV uses CRLF row endings (RFC 4180). Binary files use the MVP 1
writers (fixed DOCX timestamps, ReportLab invariant mode), so the same seed gives the same bytes.
The mock derives ``version``, ``modifiedTime``, ``md5Checksum`` and ``size`` itself.
"""

import csv
import io
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from autonoetic_worldgen.email_threads import Party
from autonoetic_worldgen.evidence import Item, Seeded, render_blocks
from autonoetic_worldgen.mvp2_spec import DriveFile, DriveSpec
from autonoetic_worldgen.render import render_file, render_txt
from autonoetic_worldgen.spec import WorldSpecBundle
from autonoetic_worldgen.text import Transcript

MIME_TYPES = {
    "doc": "application/vnd.google-apps.document",
    "sheet": "application/vnd.google-apps.spreadsheet",
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "txt": "text/plain",
}
EXTENSIONS = {"doc": "txt", "sheet": "csv", "pdf": "pdf", "docx": "docx", "txt": "txt"}
BOM = b"\xef\xbb\xbf"


@dataclass
class RenderedVersion:
    version: int
    at: datetime
    source: str  # drive:<key>@<version>
    transcript: Transcript
    data: bytes


@dataclass
class RenderedFile:
    spec: DriveFile
    file_id: str
    owner: Party
    versions: list[RenderedVersion] = field(default_factory=list)

    @property
    def mime_type(self) -> str:
        return MIME_TYPES[self.spec.kind]

    @property
    def extension(self) -> str:
        return EXTENSIONS[self.spec.kind]


def _rfc3339(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def export_doc(transcript: Transcript) -> bytes:
    """A Google Doc's ``text/plain`` export."""
    return BOM + render_txt(transcript).replace(b"\n", b"\r\n")


def export_sheet(transcript: Transcript) -> bytes:
    """A Google Sheet's ``text/csv`` export (the first sheet)."""
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\r\n")
    for block in transcript.blocks:
        writer.writerow(block.cells or ())
    return buffer.getvalue().encode("utf-8")


def file_bytes(spec: DriveFile, transcript: Transcript, when: datetime) -> bytes:
    if spec.kind == "doc":
        return export_doc(transcript)
    if spec.kind == "sheet":
        return export_sheet(transcript)
    return render_file(spec.kind, transcript, spec.title, when)


def render_drive(
    bundle: WorldSpecBundle, spec: DriveSpec, people: dict[str, Party], seed: int
) -> list[RenderedFile]:
    """Every version of every file. ``bundle`` has the merged ledger; a placeholder that the
    ledger does not place in that version raises ``TemplateError``."""
    seeded = Seeded(seed)
    rendered = []
    for file in spec.files:
        if file.owner not in people:
            raise KeyError(f"{file.key}: unknown owner {file.owner!r}")
        out = RenderedFile(file, seeded.drive_id(file.key), people[file.owner])
        for version in file.versions:
            source = f"drive:{file.key}@{version.version}"
            blocks = [b for b in file.blocks if b.versions is None or version.version in b.versions]
            transcript = render_blocks(bundle, source, file.key, version.version, blocks)
            out.versions.append(
                RenderedVersion(
                    version.version,
                    version.at,
                    source,
                    transcript,
                    file_bytes(file, transcript, version.at),
                )
            )
        rendered.append(out)
    return rendered


def items(files: list[RenderedFile]) -> list[Item]:
    """Each version's text; visible when the file is picked and readable (not over the limit)."""
    return [
        Item(v.source, v.transcript, f.spec.picked and not f.spec.export_too_large)
        for f in files
        for v in f.versions
    ]


def file_resource(file: RenderedFile, me: str) -> dict[str, Any]:
    person = {
        "displayName": file.owner.name,
        "emailAddress": file.owner.email,
        "me": file.owner.email == me,
    }
    resource: dict[str, Any] = {
        "kind": "drive#file",
        "id": file.file_id,
        "name": file.spec.name,
        "mimeType": file.mime_type,
        "owners": [person],
        "lastModifyingUser": person,
        "createdTime": _rfc3339(file.versions[0].at),
    }
    if file.spec.export_too_large:
        resource["mock"] = {"export_too_large": True}
    return resource


def picker(files: list[RenderedFile]) -> dict[str, Any]:
    """The Picker's result (``{"action": "picked", "docs": …}``) with the authority tag the
    persona gives each file, and the files left unpicked."""
    return {
        "action": "picked",
        "docs": [
            {
                "id": f.file_id,
                "name": f.spec.name,
                "mimeType": f.mime_type,
                "authority": f.spec.authority.value,
            }
            for f in files
            if f.spec.picked
        ],
        "unpicked": [f.file_id for f in files if not f.spec.picked],
    }


def change_steps(files: list[RenderedFile], spec: DriveSpec) -> list[dict[str, Any]]:
    """The Drive timeline after the connection, in time order: edits (new versions) and the
    spec's events. Each row is one ``POST /_admin/changes`` entry (``{"drive": …}``)."""
    by_key = {f.spec.key: f for f in files}
    rows: list[tuple[datetime, int, dict[str, Any]]] = []
    order = 0
    for file in files:
        for version in file.versions[1:]:
            order += 1
            rows.append(
                (
                    version.at,
                    order,
                    {
                        "drive": {
                            "op": "edit",
                            "file_id": file.file_id,
                            "version": version.version,
                        },
                        "source": version.source,
                    },
                )
            )
    for event in spec.events:
        order += 1
        change: dict[str, Any] = {"op": event.op, "file_id": by_key[event.file].file_id}
        if event.name is not None:
            change["name"] = event.name
        row: dict[str, Any] = {"drive": change, "file": event.file, "note": event.note}
        if event.status is not None:
            row["unshared_status"] = event.status
        rows.append((event.at, order, row))
    rows.sort(key=lambda r: (r[0], r[1]))
    return [
        {"seq": seq, "at": at.isoformat(), **row} for seq, (at, _, row) in enumerate(rows, start=1)
    ]
