"""Canonical sink for picked Google Drive files (the ``Sink`` the sync runner calls per item).

Inside the run's tenant transaction, one Drive item becomes:

* a ``source_items`` row (kind ``file``), titled with the file's name;
* the ``drive_files`` row's last known name, type, Drive version, content status and reason;
* ``identity_observations`` for the owners and the last editor, exactly as given;
* when the content changed, a new ``document_versions`` row with its artifact and a
  ``source_item.changed`` event naming the version, so the normal document pipeline parses,
  chunks, embeds and extracts it, as for an upload. "Changed" means a new provider checksum:
  ``md5Checksum`` for binary files, the SHA-256 of the export for Docs and Sheets (they have no
  checksum, and Drive's ``version`` also moves on changes nobody can see).

Earlier versions are kept, as for an upload's "Replace". Content that is too large or not
supported gets no version; its reason is on ``drive_files`` for the status screen.

A trashed or removed file is a provider deletion: the item becomes ``deleted_at_provider`` and
leaves retrieval, with no tombstone, so a restored file comes back as it was. An item the user
asked to delete (``deleted``) is never touched again.
"""

from collections.abc import Mapping, Set
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from uuid import UUID

from autonoetic_contracts.connectors import SourceItemEnvelope
from autonoetic_contracts.events import EventEnvelope, EventType
from autonoetic_contracts.ids import uuid7
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from autonoetic.connectors.google_drive.connector import DriveContent
from autonoetic.db.models import (
    Artifact,
    DocumentVersion,
    DriveFile,
    IdentityObservation,
    SourceItem,
)
from autonoetic.db.outbox import add_event
from autonoetic.identity.resolver import intake_item
from autonoetic.ingestion.inspect import (
    CSV_MIME,
    FileKind,
    Inspection,
    UploadRejectedError,
    inspect_upload,
    safe_filename,
)
from autonoetic.ingestion.objects import ObjectStore
from autonoetic.world_state import reselect_for_item

UNTITLED = "(untitled Drive file)"
DRIVE_ORIGIN = "drive"


def drive_object_key(user_id: UUID, item_id: UUID, sha256: str) -> str:
    """Per item, so two items with the same bytes never share (and never delete) an object."""
    return f"users/{user_id}/drive/{item_id}/{sha256}"


def inspect_content(content: DriveContent, name: str) -> Inspection:
    """Upload validation applied to Drive content: the real type from the bytes, size, page
    limit, scans (``ocr_not_enabled``), zip bombs. A Sheets export is checked as text and kept
    as CSV."""
    stem = name.rsplit(".", 1)[0] if "." in name else name
    if content.data is None or content.extension is None:
        raise ValueError("no content to inspect")
    if content.extension == "csv":
        inspect_upload(content.data, f"{stem}.txt")  # raises for anything that isn't text
        return Inspection(FileKind.CSV, CSV_MIME, None, safe_filename(f"{stem}.csv"))
    suffix = f".{content.extension}"
    return inspect_upload(content.data, name if name.lower().endswith(suffix) else name + suffix)


@dataclass
class DriveSink:
    user_id: UUID
    source_id: UUID
    data_class: str
    sensitivity: str
    objects: ObjectStore
    contents: Mapping[str, DriveContent]
    now: datetime
    removed: Set[str] = field(default_factory=set)  # deleted at Drive or access lost
    new_versions: list[UUID] = field(default_factory=list)

    def __call__(self, session: Session, item: SourceItemEnvelope) -> bool:
        drive = session.get(DriveFile, self.source_id)
        if drive is None:
            raise LookupError("picked file has no drive_files row")
        row = session.scalar(
            select(SourceItem).where(
                SourceItem.source_id == self.source_id,
                SourceItem.provider_item_id == item.provider_item_id,
            )
        )
        if row is not None and row.status == "deleted":
            return False  # the user deleted it; the deletion coordinator owns it now
        if item.deleted:
            return self._provider_deletion(
                session, drive, row, trashed=item.provider_item_id not in self.removed
            )
        meta = item.structured or {}
        changed = self._update_drive(drive, meta)
        row, item_changed = self._upsert_item(session, row, item, meta)
        changed |= item_changed
        self._replace_observations(session, row, item)
        versions_before = len(self.new_versions)
        content = self.contents.get(item.provider_item_id)
        if content is not None:
            changed |= self._content(session, drive, row, meta, content)
        if changed and len(self.new_versions) == versions_before:
            # A new version announces itself (with its ID, for the parser); otherwise one
            # event for the metadata change.
            _emit(session, EventType.SOURCE_ITEM_CHANGED, row, self.now)
        return changed

    # --- pieces -------------------------------------------------------------------------------

    def _provider_deletion(
        self, session: Session, drive: DriveFile, row: SourceItem | None, *, trashed: bool
    ) -> bool:
        """Trashed or removed at Drive: out of retrieval, kept, no tombstone."""
        if trashed and not drive.trashed:
            drive.trashed, drive.updated_at = True, self.now
            drive.row_version += 1
        if row is None or row.status != "active":
            return False
        row.status, row.last_seen_at = "deleted_at_provider", self.now
        row.row_version += 1
        _emit(session, EventType.SOURCE_ITEM_DELETED, row, self.now)
        # Facts it stated are chosen again from the sources still usable (MVP2 2).
        reselect_for_item(session, item_id=row.id, now=self.now, reason="DELETED_AT_PROVIDER")
        return True

    def _update_drive(self, drive: DriveFile, meta: Mapping[str, Any]) -> bool:
        values = {
            "name": _text(meta.get("name"), 255),
            "mime_type": _text(meta.get("mimeType"), 255),
            "provider_version": _text(meta.get("version"), 64),
            "trashed": False,
        }
        if all(getattr(drive, k) == v for k, v in values.items()):
            drive.last_fetched_at = self.now
            return False
        for key, value in values.items():
            setattr(drive, key, value)
        drive.last_fetched_at = drive.updated_at = self.now
        drive.row_version += 1
        return True

    def _upsert_item(
        self,
        session: Session,
        row: SourceItem | None,
        item: SourceItemEnvelope,
        meta: Mapping[str, Any],
    ) -> tuple[SourceItem, bool]:
        title = (_text(meta.get("name"), 255) or UNTITLED).strip() or UNTITLED
        if row is None:
            row = SourceItem(
                id=uuid7(self.now),
                user_id=self.user_id,
                source_id=self.source_id,
                provider_item_id=item.provider_item_id,
                item_kind="file",
                title=title,
                provider_version=item.provider_version,
                provider_modified_at=item.provider_modified_at,
                first_seen_at=self.now,
                last_seen_at=self.now,
                status="active",
                privacy_level=item.privacy_level.value,
                sensitivity=self.sensitivity,
                origin_fingerprint=item.origin_fingerprint,
                data_class=self.data_class,
                row_version=1,
            )
            session.add(row)
            session.flush()
            return row, True
        changed = (
            row.status != "active"
            or row.title != title
            or row.provider_version != item.provider_version
        )
        row.last_seen_at = self.now
        restored = row.status != "active"
        if changed:
            row.title, row.status = title, "active"  # renamed, edited, or restored from trash
            row.provider_version = item.provider_version
            row.provider_modified_at = item.provider_modified_at
            row.row_version += 1
        if restored:
            reselect_for_item(session, item_id=row.id, now=self.now, reason="SOURCE_RESTORED")
        return row, changed

    def _replace_observations(
        self, session: Session, row: SourceItem, item: SourceItemEnvelope
    ) -> None:
        session.execute(
            delete(IdentityObservation).where(IdentityObservation.source_item_id == row.id)
        )
        for person in item.participants:
            session.add(
                IdentityObservation(
                    id=uuid7(self.now),
                    user_id=self.user_id,
                    source_item_id=row.id,
                    role=person.role.value,
                    email=person.email,
                    display_name=person.display_name,
                    response_status=None,
                    is_self=person.is_self,
                    observed_at=self.now,
                )
            )
        session.flush()
        # Identity resolution reads the observations just written (MVP2 1, REQ-4.8-01).
        intake_item(session, self.user_id, row.id, self.now)

    def _content(
        self,
        session: Session,
        drive: DriveFile,
        row: SourceItem,
        meta: Mapping[str, Any],
        content: DriveContent,
    ) -> bool:
        if content.status != "fetched" or content.data is None:
            return _set_status(drive, content.status, content.reason, self.now)
        sha = content.sha256 or ""
        md5 = meta.get("md5Checksum")
        checksum = (
            f"md5:{md5}" if isinstance(md5, str) and not content.exported else f"sha256:{sha}"
        )
        if checksum == drive.provider_checksum and (
            drive.content_status != "fetched" or self._has_version(session, row)
        ):
            return False  # same content: no new version (and no repeated inspection)
        drive.provider_checksum, drive.updated_at = checksum, self.now
        drive.row_version += 1
        try:
            inspection = inspect_content(content, row.title)
        except UploadRejectedError as exc:
            status = "too_large" if exc.code.value == "payload_too_large" else "unsupported"
            _set_status(drive, status, exc.code.value, self.now)
            return True
        self._new_version(session, row, meta, content.data, sha, inspection)
        _set_status(drive, "fetched", None, self.now)
        return True

    @staticmethod
    def _has_version(session: Session, row: SourceItem) -> bool:
        return (
            session.scalar(
                select(DocumentVersion.id).where(DocumentVersion.source_item_id == row.id).limit(1)
            )
            is not None
        )

    def _new_version(
        self,
        session: Session,
        row: SourceItem,
        meta: Mapping[str, Any],
        data: bytes,
        sha: str,
        inspection: Inspection,
    ) -> None:
        artifact = session.scalar(
            select(Artifact).where(Artifact.source_item_id == row.id, Artifact.sha256 == sha)
        )
        if artifact is None:  # a file edited back to earlier content reuses that artifact
            key = drive_object_key(self.user_id, row.id, sha)
            self.objects.put(key, data)  # before commit: a failed commit leaves an orphan only
            artifact = Artifact(
                id=uuid7(self.now),
                user_id=self.user_id,
                source_item_id=row.id,
                object_key=key,
                mime=inspection.mime,
                size_bytes=len(data),
                sha256=sha,
                original_filename=inspection.filename,
                created_at=self.now,
                origin=DRIVE_ORIGIN,
            )
            session.add(artifact)
            session.flush()
        number = (
            session.scalar(
                select(func.max(DocumentVersion.version_no)).where(
                    DocumentVersion.source_item_id == row.id
                )
            )
            or 0
        ) + 1
        version = DocumentVersion(
            id=uuid7(self.now),
            user_id=self.user_id,
            source_item_id=row.id,
            version_no=number,
            artifact_id=artifact.id,
            provider_revision_id=_text(meta.get("version"), 64),
            content_hash=f"sha256:{sha}",
            parse_status="queued",
            page_count=inspection.page_count,
            ocr_used=False,
            searchable=False,
            created_at=self.now,
            updated_at=self.now,
        )
        session.add(version)
        session.flush()
        row.content_hash = f"sha256:{sha}"
        row.row_version += 1
        self.new_versions.append(version.id)
        add_event(
            session,
            EventEnvelope.create(
                event_id=uuid7(self.now),
                event_type=EventType.SOURCE_ITEM_CHANGED,
                user_id=self.user_id,
                aggregate_type="source_item",
                aggregate_id=row.id,
                aggregate_version=row.row_version,
                occurred_at=self.now,
                payload={
                    "document_version_id": str(version.id),
                    "version_no": number,
                    "mime": inspection.mime,
                },
            ),
            created_at=self.now,
        )


def _set_status(drive: DriveFile, status: str, reason: str | None, now: datetime) -> bool:
    if drive.content_status == status and drive.content_error == reason:
        return False
    drive.content_status, drive.content_error = status, reason
    drive.updated_at = now
    drive.row_version += 1
    return True


def _text(value: Any, limit: int) -> str | None:
    if isinstance(value, int):
        value = str(value)
    return value[:limit] if isinstance(value, str) and value else None


def _emit(session: Session, event_type: EventType, row: SourceItem, now: datetime) -> None:
    add_event(
        session,
        EventEnvelope.create(
            event_id=uuid7(now),
            event_type=event_type,
            user_id=row.user_id,
            aggregate_type="source_item",
            aggregate_id=row.id,
            aggregate_version=row.row_version,
            occurred_at=now,
            payload={"source_item_id": str(row.id), "item_kind": "file"},
        ),
        created_at=now,
    )
