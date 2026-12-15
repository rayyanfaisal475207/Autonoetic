"""Document upload and replacement (MVP1 2).

Flow (implementation plan, "Uploaded documents"): validate → hash → duplicate check →
tombstone check → object store → ``source_item`` + ``artifact`` + ``document_version`` →
outbox event ``source_item.changed`` (MVP1 3's parser consumes it).

* The same bytes already uploaded by this user → ``DuplicateUploadError``; nothing is stored.
  The API answers with the existing document marked ``duplicate_of`` (``existing_upload``,
  REQ-4.3-05). Only the user's own uploads are compared (RLS).
* Bytes the user deleted before (content-hash tombstone) → ``PreviouslyDeletedError`` unless the
  user confirms the re-upload.
* "Replace" adds version n+1; earlier versions are kept for history questions.

The object is written before the database commit. If the commit fails, the object is an
orphan for reconciliation (MVP1 5) to remove; a committed row never points at a missing object.
"""

import hashlib
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from autonoetic_contracts.events import EventEnvelope, EventType
from autonoetic_contracts.ids import uuid7
from sqlalchemy import Engine, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import Artifact, DocumentVersion, Source, SourceItem, Tombstone
from autonoetic.db.outbox import add_event
from autonoetic.ingestion.inspect import Inspection, inspect_upload
from autonoetic.ingestion.objects import ObjectStore, artifact_key
from autonoetic.policy.audit import Actor, write_audit
from autonoetic.policy.context import AuthContext

# Upload de-duplication compares uploads only: a picked Drive file with the same bytes is a
# separate document (migration 0025).
UPLOAD_ORIGIN = "upload"


class DuplicateUploadError(Exception):
    def __init__(self, existing_item_id: UUID, sha256: str) -> None:
        super().__init__("this file was already uploaded")
        self.existing_item_id = existing_item_id
        self.sha256 = sha256


class PreviouslyDeletedError(Exception):
    """The user deleted this exact file before; they must confirm to upload it again."""


class UploadSourceUnavailableError(Exception):
    """The uploads source is excluded, being deleted or blocked."""


class ItemNotFoundError(Exception):
    pass


@dataclass(frozen=True)
class UploadResult:
    item_id: UUID
    version_id: UUID
    version_no: int
    artifact_id: UUID
    sha256: str
    size_bytes: int
    mime: str
    page_count: int | None
    parse_status: str
    reupload_after_delete: bool
    duplicate_of: UUID | None = None  # set when these bytes were already uploaded


def _upload_source(session: Session) -> Source:
    source = session.scalar(select(Source).where(Source.source_type == "upload"))
    if (
        source is None
        or source.retained_data_policy != "usable"
        or source.retrieval_blocked_reason != "none"
        or source.connection_status != "connected"
    ):
        raise UploadSourceUnavailableError("uploads are not available for this account")
    return source


def _check_new_bytes(session: Session, sha: str, *, confirm_reupload: bool) -> bool:
    """Raise for duplicates or unconfirmed re-uploads; True if a tombstone was overridden."""
    existing = session.scalar(
        select(Artifact).where(Artifact.sha256 == sha, Artifact.origin == UPLOAD_ORIGIN)
    )
    if existing is not None:
        raise DuplicateUploadError(existing.source_item_id, sha)
    tombstone = session.scalar(
        select(Tombstone).where(Tombstone.kind == "content_hash", Tombstone.key_hash == sha)
    )
    if tombstone is not None and not confirm_reupload:
        raise PreviouslyDeletedError("you deleted this file before; confirm to upload it again")
    return tombstone is not None


def _store_version(
    session: Session,
    store: ObjectStore,
    ctx: AuthContext,
    item: SourceItem,
    inspection: Inspection,
    data: bytes,
    sha: str,
    version_no: int,
    now: datetime,
) -> tuple[Artifact, DocumentVersion]:
    key = artifact_key(ctx.user_id, sha)
    store.put(key, data)
    artifact = Artifact(
        id=uuid7(now),
        user_id=ctx.user_id,
        source_item_id=item.id,
        object_key=key,
        mime=inspection.mime,
        size_bytes=len(data),
        sha256=sha,
        original_filename=inspection.filename,
        created_at=now,
        origin=UPLOAD_ORIGIN,
    )
    session.add(artifact)
    session.flush()
    version = DocumentVersion(
        id=uuid7(now),
        user_id=ctx.user_id,
        source_item_id=item.id,
        version_no=version_no,
        artifact_id=artifact.id,
        content_hash=f"sha256:{sha}",
        parse_status="queued",
        page_count=inspection.page_count,
        ocr_used=False,
        searchable=False,
        created_at=now,
        updated_at=now,
    )
    session.add(version)
    session.flush()
    add_event(
        session,
        EventEnvelope.create(
            event_id=uuid7(now),
            event_type=EventType.SOURCE_ITEM_CHANGED,
            user_id=ctx.user_id,
            aggregate_type="source_item",
            aggregate_id=item.id,
            aggregate_version=item.row_version,
            occurred_at=now,
            payload={
                "document_version_id": str(version.id),
                "version_no": version_no,
                "mime": inspection.mime,
            },
        ),
        created_at=now,
    )
    return artifact, version


def upload_document(
    engine: Engine,
    store: ObjectStore,
    ctx: AuthContext,
    data: bytes,
    filename: str | None,
    *,
    now: datetime,
    confirm_reupload: bool = False,
    authority_tag: str | None = None,
) -> UploadResult:
    """``authority_tag``: the user tagged the document ``authoritative`` (or ``normal``) as it
    was uploaded (REQ-4.3-17)."""
    inspection = inspect_upload(data, filename)
    sha = hashlib.sha256(data).hexdigest()
    try:
        with tenant_transaction(engine, ctx.user_id) as session:
            source = _upload_source(session)
            overridden = _check_new_bytes(session, sha, confirm_reupload=confirm_reupload)
            item = SourceItem(
                id=uuid7(now),
                user_id=ctx.user_id,
                source_id=source.id,
                provider_item_id="",  # set below to the item's own ID
                item_kind="upload",
                title=inspection.filename,
                content_hash=f"sha256:{sha}",
                first_seen_at=now,
                last_seen_at=now,
                status="active",
                privacy_level="full",
                sensitivity=source.default_sensitivity,
                origin_fingerprint=f"upload:sha256:{sha}",
                data_class=ctx.data_class.value,
                row_version=1,
                authority_tag=authority_tag,
                authority_set_at=now if authority_tag else None,
                authority_set_by="user" if authority_tag else None,
            )
            item.provider_item_id = str(item.id)
            session.add(item)
            session.flush()
            artifact, version = _store_version(
                session, store, ctx, item, inspection, data, sha, 1, now
            )
            write_audit(
                session,
                at=now,
                actor=Actor.USER,
                action="document.uploaded",
                user_id=ctx.user_id,
                target_type="source_item",
                target_id=str(item.id),
                details={
                    "mime": inspection.mime,
                    "reupload_after_delete": overridden,
                    **({"authority_tag": authority_tag} if authority_tag else {}),
                },
            )
            return UploadResult(
                item.id,
                version.id,
                1,
                artifact.id,
                sha,
                len(data),
                inspection.mime,
                inspection.page_count,
                version.parse_status,
                overridden,
            )
    except IntegrityError:
        # A concurrent upload of the same bytes won the race.
        with tenant_transaction(engine, ctx.user_id) as session:
            existing = session.scalar(
                select(Artifact).where(Artifact.sha256 == sha, Artifact.origin == UPLOAD_ORIGIN)
            )
        if existing is None:
            raise
        raise DuplicateUploadError(existing.source_item_id, sha) from None


def add_version(
    engine: Engine,
    store: ObjectStore,
    ctx: AuthContext,
    item_id: UUID,
    data: bytes,
    filename: str | None,
    *,
    now: datetime,
    confirm_reupload: bool = False,
) -> UploadResult:
    """ "Replace": store the new file as version n+1 of an existing uploaded document."""
    inspection = inspect_upload(data, filename)
    sha = hashlib.sha256(data).hexdigest()
    try:
        with tenant_transaction(engine, ctx.user_id) as session:
            _upload_source(session)
            item = session.get(SourceItem, item_id, with_for_update=True)
            if item is None or item.item_kind != "upload" or item.status != "active":
                raise ItemNotFoundError(str(item_id))
            overridden = _check_new_bytes(session, sha, confirm_reupload=confirm_reupload)
            latest = session.scalar(
                select(func.max(DocumentVersion.version_no)).where(
                    DocumentVersion.source_item_id == item_id
                )
            )
            version_no = int(latest or 0) + 1
            item.content_hash = f"sha256:{sha}"
            item.last_seen_at = now
            item.row_version += 1
            session.flush()
            artifact, version = _store_version(
                session, store, ctx, item, inspection, data, sha, version_no, now
            )
            write_audit(
                session,
                at=now,
                actor=Actor.USER,
                action="document.version_added",
                user_id=ctx.user_id,
                target_type="source_item",
                target_id=str(item.id),
                details={"version_no": version_no, "reupload_after_delete": overridden},
            )
            return UploadResult(
                item.id,
                version.id,
                version_no,
                artifact.id,
                sha,
                len(data),
                inspection.mime,
                inspection.page_count,
                version.parse_status,
                overridden,
            )
    except IntegrityError:
        with tenant_transaction(engine, ctx.user_id) as session:
            existing = session.scalar(
                select(Artifact).where(Artifact.sha256 == sha, Artifact.origin == UPLOAD_ORIGIN)
            )
        if existing is None:
            raise
        raise DuplicateUploadError(existing.source_item_id, sha) from None


def existing_upload(engine: Engine, ctx: AuthContext, sha256: str) -> UploadResult | None:
    """The upload that already holds these bytes, marked ``duplicate_of`` its document; None
    if that document is no longer active (being deleted)."""
    with tenant_transaction(engine, ctx.user_id) as session:
        row = session.execute(
            select(Artifact, DocumentVersion, SourceItem)
            .join(DocumentVersion, DocumentVersion.artifact_id == Artifact.id)
            .join(SourceItem, SourceItem.id == Artifact.source_item_id)
            .where(Artifact.sha256 == sha256, Artifact.origin == UPLOAD_ORIGIN)
        ).first()
        if row is None or row[2].status != "active":
            return None
        artifact, version, item = row
        return UploadResult(
            item.id,
            version.id,
            version.version_no,
            artifact.id,
            sha256,
            artifact.size_bytes,
            artifact.mime,
            version.page_count,
            version.parse_status,
            False,
            duplicate_of=item.id,
        )


def item_exists(engine: Engine, ctx: AuthContext, item_id: UUID) -> bool:
    with tenant_transaction(engine, ctx.user_id) as session:
        item = session.get(SourceItem, item_id)
        return item is not None and item.status == "active"
