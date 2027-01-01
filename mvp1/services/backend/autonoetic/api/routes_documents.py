"""Document upload, replacement, status and the status SSE stream (MVP1 2).

An upload of bytes the user already uploaded stores nothing and answers 200 with the existing
document, ``duplicate_of`` its ID (REQ-4.3-05, MC4); a new document answers 201.

``POST /documents/batch`` takes up to 100 files in one request and answers with a status per
file (REQ-4.3-01, PERF-08). Each file counts against the upload rate limit, whose burst is one
full batch, so at most 100 files are accepted per window.

Upload routes read the multipart body themselves (after authentication, consent and, for
replacement, the item lookup), so a foreign or unknown item ID gets 404 before any upload is
parsed, and oversized bodies are refused before they are processed.
"""

import time
from collections.abc import Iterator
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from autonoetic_contracts.errors import ErrorCode
from autonoetic_contracts.sse import JobProgress
from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.exceptions import HTTPException

from autonoetic.api.deps import ClockDep, ConsentedDep, EngineDep, SettingsDep
from autonoetic.api.errors import ProblemError
from autonoetic.api.idempotency import IdempotentDep
from autonoetic.api.rate_limits import UPLOAD, take_more
from autonoetic.api.routes_drive import AuthorityTag
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import Artifact, DocumentVersion, ExtractionRun, SourceItem
from autonoetic.ingestion.inspect import MAX_UPLOAD_BYTES, UploadRejectedError
from autonoetic.ingestion.objects import FilesystemObjectStore, ObjectStore
from autonoetic.ingestion.service import (
    DuplicateUploadError,
    ItemNotFoundError,
    PreviouslyDeletedError,
    UploadResult,
    UploadSourceUnavailableError,
    add_version,
    existing_upload,
    item_exists,
    upload_document,
)
from autonoetic.policy.audit import Actor, write_audit
from autonoetic.world_state import reselect_for_item

router = APIRouter(prefix="/api/v1")

MAX_BATCH_FILES = 100  # SRS REQ-4.3-01, PERF-08
TERMINAL = frozenset({"parsed", "partial", "failed", "too_large"})
PROGRESS = {"queued": 0, "parsing": 50}
MULTIPART_OVERHEAD = 1024 * 1024


def get_object_store(request: Request) -> ObjectStore:
    store: ObjectStore = request.app.state.object_store()
    return store


StoreDep = Annotated[ObjectStore, Depends(get_object_store)]


class UploadOut(BaseModel):
    item_id: UUID
    version_id: UUID
    version_no: int
    sha256: str
    size_bytes: int
    mime: str
    page_count: int | None
    parse_status: str
    reupload_after_delete: bool
    # The existing document these bytes belong to; the upload stored nothing (HTTP 200).
    duplicate_of: UUID | None = None

    @classmethod
    def of(cls, r: UploadResult) -> "UploadOut":
        return cls(
            item_id=r.item_id,
            version_id=r.version_id,
            version_no=r.version_no,
            sha256=r.sha256,
            size_bytes=r.size_bytes,
            mime=r.mime,
            page_count=r.page_count,
            parse_status=r.parse_status,
            reupload_after_delete=r.reupload_after_delete,
            duplicate_of=r.duplicate_of,
        )


class VersionOut(BaseModel):
    id: UUID
    version_no: int
    parse_status: str
    error_code: str | None
    page_count: int | None
    searchable: bool
    mime: str | None
    original_filename: str | None
    size_bytes: int | None
    created_at: datetime
    # The version's latest extraction run (REQ-4.7-03): "running", "succeeded", "partial" (some
    # batches failed, what the rest found is kept) or "failed"; None before extraction ran.
    extraction_status: Literal["running", "succeeded", "partial", "failed"] | None = None
    extraction_error: str | None = None  # the failed run's error code


class DocumentOut(BaseModel):
    id: UUID
    title: str
    status: str
    current_version: VersionOut
    versions: list[VersionOut] | None = None
    # The user's tag (REQ-4.3-17): "authoritative" wins equal-rank conflicts; None or "normal"
    # leaves the document's authority to how it speaks.
    authority_tag: str | None = None


class AuthorityIn(BaseModel):
    # Optional so that an unknown or foreign document is a 404 before the body is checked;
    # None clears the tag.
    authority_tag: AuthorityTag | None = None


def _authority_tag(value: object) -> str | None:
    """The optional form field ``authority_tag``: ``authoritative`` or ``normal``."""
    if value is None or value == "":
        return None
    try:
        return AuthorityTag(str(value)).value
    except ValueError:
        raise ProblemError(
            422,
            ErrorCode.VALIDATION_FAILED,
            "Choose whether the document is authoritative or normal.",
        ) from None


async def _read_upload(request: Request) -> tuple[bytes, str | None, bool, str | None]:
    length = request.headers.get("content-length")
    if length and length.isdigit() and int(length) > MAX_UPLOAD_BYTES + MULTIPART_OVERHEAD:
        raise ProblemError(413, ErrorCode.PAYLOAD_TOO_LARGE, "files must be 50 MB or smaller")
    form = await request.form(max_files=1, max_fields=4)
    upload = form.get("file")
    if not isinstance(upload, UploadFile):
        raise ProblemError(
            422, ErrorCode.VALIDATION_FAILED, "send the document as form field 'file'"
        )
    data = await upload.read(MAX_UPLOAD_BYTES + 1)
    await form.close()
    if len(data) > MAX_UPLOAD_BYTES:
        raise ProblemError(413, ErrorCode.PAYLOAD_TOO_LARGE, "files must be 50 MB or smaller")
    confirm = str(form.get("confirm_reupload", "")).lower() in ("true", "1", "yes")
    return data, upload.filename, confirm, _authority_tag(form.get("authority_tag"))


def _problem_from(exc: Exception) -> ProblemError:
    if isinstance(exc, UploadRejectedError):
        return ProblemError(exc.status, exc.code, exc.detail)
    if isinstance(exc, DuplicateUploadError):  # its document is being deleted
        return ProblemError(
            409, ErrorCode.CONFLICT, "this file is being deleted; upload it again in a moment"
        )
    if isinstance(exc, PreviouslyDeletedError):
        return ProblemError(409, ErrorCode.PREVIOUSLY_DELETED, str(exc))
    if isinstance(exc, UploadSourceUnavailableError):
        return ProblemError(409, ErrorCode.CONFLICT, str(exc))
    if isinstance(exc, ItemNotFoundError):
        return ProblemError(404, ErrorCode.NOT_FOUND)
    raise exc


UPLOAD_ERRORS = (
    UploadRejectedError,
    DuplicateUploadError,
    PreviouslyDeletedError,
    UploadSourceUnavailableError,
    ItemNotFoundError,
)


async def _duplicate(engine: EngineDep, ctx: ConsentedDep, exc: DuplicateUploadError) -> UploadOut:
    existing = await run_in_threadpool(existing_upload, engine, ctx, exc.sha256)
    if existing is None:
        raise _problem_from(exc) from exc
    return UploadOut.of(existing)


@router.post(
    "/documents",
    status_code=201,
    dependencies=[IdempotentDep],
    responses={200: {"model": UploadOut, "description": "Already uploaded: the existing document"}},
)
async def upload(
    request: Request,
    response: Response,
    ctx: ConsentedDep,
    engine: EngineDep,
    clock: ClockDep,
    store: StoreDep,
) -> UploadOut:
    data, filename, confirm, tag = await _read_upload(request)
    try:
        result = await run_in_threadpool(
            upload_document,
            engine,
            store,
            ctx,
            data,
            filename,
            now=clock.now(),
            confirm_reupload=confirm,
            authority_tag=tag,
        )
    except DuplicateUploadError as exc:
        response.status_code = 200
        return await _duplicate(engine, ctx, exc)
    except UPLOAD_ERRORS as exc:
        raise _problem_from(exc) from exc
    return UploadOut.of(result)


@router.post(
    "/documents/{item_id}/versions",
    status_code=201,
    dependencies=[IdempotentDep],
    responses={200: {"model": UploadOut, "description": "Already uploaded: the existing document"}},
)
async def replace(
    item_id: UUID,
    request: Request,
    response: Response,
    ctx: ConsentedDep,
    engine: EngineDep,
    clock: ClockDep,
    store: StoreDep,
) -> UploadOut:
    if not await run_in_threadpool(item_exists, engine, ctx, item_id):
        raise ProblemError(404, ErrorCode.NOT_FOUND)
    data, filename, confirm, _ = await _read_upload(request)  # the tag stays the item's
    try:
        result = await run_in_threadpool(
            add_version,
            engine,
            store,
            ctx,
            item_id,
            data,
            filename,
            now=clock.now(),
            confirm_reupload=confirm,
        )
    except DuplicateUploadError as exc:
        response.status_code = 200
        return await _duplicate(engine, ctx, exc)
    except UPLOAD_ERRORS as exc:
        raise _problem_from(exc) from exc
    return UploadOut.of(result)


class BatchProblemOut(BaseModel):
    status: int
    code: str
    detail: str | None


class BatchItemOut(BaseModel):
    index: int  # the file's position in the request
    filename: str | None
    status: Literal["created", "duplicate", "rejected"]
    document: UploadOut | None = None  # the new document, or the existing one for a duplicate
    error: BatchProblemOut | None = None  # why a rejected file was refused


class BatchUploadOut(BaseModel):
    items: list[BatchItemOut]
    created: int
    duplicates: int
    rejected: int


def _rejected(index: int, filename: str | None, problem: ProblemError) -> BatchItemOut:
    error = BatchProblemOut(status=problem.status, code=problem.code.value, detail=problem.detail)
    return BatchItemOut(index=index, filename=filename, status="rejected", error=error)


async def _batch_item(
    index: int,
    upload: UploadFile,
    ctx: ConsentedDep,
    engine: EngineDep,
    clock: ClockDep,
    store: StoreDep,
) -> BatchItemOut:
    data = await upload.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        problem = ProblemError(413, ErrorCode.PAYLOAD_TOO_LARGE, "files must be 50 MB or smaller")
        return _rejected(index, upload.filename, problem)
    try:
        result = await run_in_threadpool(
            upload_document, engine, store, ctx, data, upload.filename, now=clock.now()
        )
    except DuplicateUploadError as exc:
        try:
            existing = await _duplicate(engine, ctx, exc)
        except ProblemError as problem:
            return _rejected(index, upload.filename, problem)
        return BatchItemOut(
            index=index, filename=upload.filename, status="duplicate", document=existing
        )
    except UPLOAD_ERRORS as exc:
        return _rejected(index, upload.filename, _problem_from(exc))
    return BatchItemOut(
        index=index, filename=upload.filename, status="created", document=UploadOut.of(result)
    )


@router.post("/documents/batch", response_model=BatchUploadOut, dependencies=[IdempotentDep])
async def upload_batch(
    request: Request, ctx: ConsentedDep, engine: EngineDep, clock: ClockDep, store: StoreDep
) -> BatchUploadOut:
    """Upload up to 100 files (form field ``files``, repeated) as new documents; each file is
    checked and stored on its own and gets its own status: ``created``, ``duplicate`` (the
    existing document, ``duplicate_of`` set) or ``rejected`` (with the reason a single upload
    would give). More than 100 files is refused with 413 ``batch_too_large``; a batch that
    would pass the upload limit for the current window is refused with 429 and
    ``Retry-After``, and then nothing is stored."""
    length = request.headers.get("content-length")
    if (
        length
        and length.isdigit()
        and int(length) > MAX_BATCH_FILES * (MAX_UPLOAD_BYTES + MULTIPART_OVERHEAD)
    ):
        raise ProblemError(413, ErrorCode.PAYLOAD_TOO_LARGE, "files must be 50 MB or smaller")
    too_many = ProblemError(
        413, ErrorCode.BATCH_TOO_LARGE, f"upload at most {MAX_BATCH_FILES} files at a time"
    )
    try:
        form = await request.form(max_files=MAX_BATCH_FILES + 1, max_fields=4)
    except HTTPException as exc:  # more parts than allowed
        raise too_many from exc
    try:
        files = [f for f in form.getlist("files") if isinstance(f, UploadFile)]
        if not files:
            raise ProblemError(
                422, ErrorCode.VALIDATION_FAILED, "send the documents as form field 'files'"
            )
        if len(files) > MAX_BATCH_FILES:
            raise too_many
        burst = request.app.state.settings.rate_limits[UPLOAD].capacity
        take_more(  # the request itself took one token when it was authenticated
            request,
            f"u:{ctx.user_id}",
            limit_class=UPLOAD,
            cost=len(files) - 1,
            now=clock.now(),
            detail=(
                f"up to {burst} files can be uploaded at a time; this batch of {len(files)}"
                " would pass that. Try again in a moment."
            ),
        )
        items = [
            await _batch_item(index, upload, ctx, engine, clock, store)
            for index, upload in enumerate(files)
        ]
    finally:
        await form.close()
    return BatchUploadOut(
        items=items,
        created=sum(1 for i in items if i.status == "created"),
        duplicates=sum(1 for i in items if i.status == "duplicate"),
        rejected=sum(1 for i in items if i.status == "rejected"),
    )


def _extraction(session: object, version_ids: list[UUID]) -> dict[UUID, tuple[str, str | None]]:
    """Each version's latest extraction run: its status and error code."""
    if not version_ids:
        return {}
    rows = session.execute(  # type: ignore[attr-defined]
        select(ExtractionRun.document_version_id, ExtractionRun.status, ExtractionRun.error_code)
        .where(ExtractionRun.document_version_id.in_(version_ids))
        .order_by(ExtractionRun.document_version_id, ExtractionRun.started_at, ExtractionRun.id)
    ).all()
    return {version_id: (status, error) for version_id, status, error in rows}


def _versions(session: object, item_id: UUID) -> list[VersionOut]:
    rows = session.execute(  # type: ignore[attr-defined]
        select(DocumentVersion, Artifact)
        .outerjoin(Artifact, Artifact.id == DocumentVersion.artifact_id)
        .where(DocumentVersion.source_item_id == item_id)
        .order_by(DocumentVersion.version_no.desc())
    ).all()
    runs = _extraction(session, [v.id for v, _ in rows])
    return [
        VersionOut(
            id=v.id,
            version_no=v.version_no,
            parse_status=v.parse_status,
            error_code=v.error_code,
            page_count=v.page_count,
            searchable=v.searchable,
            mime=a.mime if a else None,
            original_filename=a.original_filename if a else None,
            size_bytes=a.size_bytes if a else None,
            created_at=v.created_at,
            extraction_status=runs[v.id][0] if v.id in runs else None,
            extraction_error=runs[v.id][1] if v.id in runs else None,
        )
        for v, a in rows
    ]


@router.get("/documents")
def list_documents(ctx: ConsentedDep, engine: EngineDep) -> list[DocumentOut]:
    with tenant_transaction(engine, ctx.user_id) as session:
        items = session.scalars(
            select(SourceItem)
            .where(SourceItem.item_kind == "upload", SourceItem.status == "active")
            .order_by(SourceItem.first_seen_at.desc(), SourceItem.id)
        ).all()
        return [
            DocumentOut(
                id=i.id,
                title=i.title,
                status=i.status,
                current_version=_versions(session, i.id)[0],
                authority_tag=i.authority_tag,
            )
            for i in items
        ]


@router.get("/documents/{item_id}")
def get_document(item_id: UUID, ctx: ConsentedDep, engine: EngineDep) -> DocumentOut:
    with tenant_transaction(engine, ctx.user_id) as session:
        item = session.get(SourceItem, item_id)
        if item is None or item.status != "active":
            raise ProblemError(404, ErrorCode.NOT_FOUND)
        versions = _versions(session, item_id)
        return DocumentOut(
            id=item.id,
            title=item.title,
            status=item.status,
            current_version=versions[0],
            versions=versions,
            authority_tag=item.authority_tag,
        )


@router.put("/documents/{item_id}/authority", dependencies=[IdempotentDep])
def set_document_authority(
    item_id: UUID, body: AuthorityIn, ctx: ConsentedDep, engine: EngineDep, clock: ClockDep
) -> DocumentOut:
    """Tag an uploaded document authoritative, normal, or clear the tag (REQ-4.3-17). Every
    fact it states is chosen again: at equal authority a tagged document wins, with reason
    ``AUTHORITATIVE_TAG`` (TC-4.3-07)."""
    now = clock.now()
    with tenant_transaction(engine, ctx.user_id) as session:
        item = session.get(SourceItem, item_id, with_for_update=True)
        if item is None or item.status != "active" or item.item_kind != "upload":
            raise ProblemError(404, ErrorCode.NOT_FOUND)
        tag = body.authority_tag.value if body.authority_tag is not None else None
        if tag != item.authority_tag:
            item.authority_tag = tag
            item.authority_set_at = now if tag else None
            item.authority_set_by = "user" if tag else None
            item.row_version += 1
            changed = reselect_for_item(
                session, item_id=item.id, now=now, reason="AUTHORITY_TAG_CHANGED"
            )
            write_audit(
                session,
                at=now,
                actor=Actor.USER,
                action="document.authority_tagged",
                user_id=ctx.user_id,
                target_type="source_item",
                target_id=str(item.id),
                details={"authority_tag": tag, "facts_changed": changed},
            )
        versions = _versions(session, item_id)
        return DocumentOut(
            id=item.id,
            title=item.title,
            status=item.status,
            current_version=versions[0],
            versions=versions,
            authority_tag=item.authority_tag,
        )


def _current_status(engine: EngineDep, user_id: UUID, item_id: UUID) -> str | None:
    with tenant_transaction(engine, user_id) as session:
        return session.scalar(
            select(DocumentVersion.parse_status)
            .join(SourceItem, SourceItem.id == DocumentVersion.source_item_id)
            .where(DocumentVersion.source_item_id == item_id, SourceItem.status == "active")
            .order_by(DocumentVersion.version_no.desc())
            .limit(1)
        )


@router.get("/documents/{item_id}/status")
def document_status(item_id: UUID, ctx: ConsentedDep, engine: EngineDep) -> JobProgress:
    status = _current_status(engine, ctx.user_id, item_id)
    if status is None:
        raise ProblemError(404, ErrorCode.NOT_FOUND)
    return JobProgress(document_id=item_id, stage=status, pct=PROGRESS.get(status, 100))


@router.get("/documents/{item_id}/events")
def document_events(
    item_id: UUID, ctx: ConsentedDep, engine: EngineDep, settings: SettingsDep
) -> StreamingResponse:
    """SSE: a ``job.progress`` event now and on every change, until processing finishes."""
    first = _current_status(engine, ctx.user_id, item_id)
    if first is None:
        raise ProblemError(404, ErrorCode.NOT_FOUND)

    def stream() -> Iterator[str]:
        status: str | None = first
        last: str | None = None
        deadline = time.monotonic() + settings.sse_max_duration_s
        while status is not None:
            if status != last:
                event = JobProgress(
                    document_id=item_id, stage=status, pct=PROGRESS.get(status, 100)
                )
                yield f"event: {event.event}\ndata: {event.model_dump_json()}\n\n"
                last = status
            if status in TERMINAL or time.monotonic() >= deadline:
                return
            yield ": keep-alive\n\n"
            time.sleep(settings.sse_poll_interval_s)
            status = _current_status(engine, ctx.user_id, item_id)

    return StreamingResponse(
        stream(), media_type="text/event-stream", headers={"Cache-Control": "no-store"}
    )


def filesystem_store(root: str) -> ObjectStore:
    from pathlib import Path

    return FilesystemObjectStore(Path(root))


class DeletionAccepted(BaseModel):
    deletion_request_id: UUID
    status: str


@router.delete("/documents/{item_id}", status_code=202, dependencies=[IdempotentDep])
def delete_document(
    item_id: UUID, ctx: ConsentedDep, engine: EngineDep, clock: ClockDep
) -> DeletionAccepted:
    """Block the document immediately; cleanup and verification run in the background."""
    from autonoetic.deletion.service import DeletionTargetNotFoundError, request_document_deletion

    try:
        request_id = request_document_deletion(engine, ctx, item_id, now=clock.now())
    except DeletionTargetNotFoundError as exc:
        raise ProblemError(404, ErrorCode.NOT_FOUND) from exc
    with tenant_transaction(engine, ctx.user_id) as session:
        from autonoetic.db.models import DeletionRequest

        request = session.get(DeletionRequest, request_id)
        status = request.status if request else "pending"
    return DeletionAccepted(deletion_request_id=request_id, status=status)
