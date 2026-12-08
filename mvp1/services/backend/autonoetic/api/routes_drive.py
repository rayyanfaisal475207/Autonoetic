"""Google Drive on the existing Google connection: consent, Picker and disconnect (MVP2 4).

Drive adds the ``drive.file`` scope to the user's Google connection by incremental consent
(``include_granted_scopes``), so Calendar and Drive share one grant and one token
(docs/connectors/google-drive-checklist.md):

* ``POST /connections/google_drive/start`` returns the Google consent URL asking for
  ``drive.file`` only. The callback is the Google one (``routes_connections``): it refuses a
  grant where the user unticked Drive.
* ``GET /connections/drive/picker`` is what the web app needs to open the Google Picker: the
  browser API key, the app ID (the Cloud project number, required for ``drive.file``) and the
  OAuth client ID. The browser gets its own short-lived ``drive.file`` token for the Picker;
  stored tokens never leave the sync worker.
* ``POST /connections/drive/picker`` records the files the user picked. Each becomes a
  ``gdrive_file`` source with its source consent, a ``drive_files`` row (with the optional
  authority tag) and a sync schedule, and its first fetch is requested at once. Only the file
  IDs are taken from the Picker; everything else is read from Drive by the sync worker.
* ``POST /connections/google_drive/disconnect`` stops collecting picked files (all of them, or
  ``source_ids``) with one of the three choices: stop collection (data kept and usable), stop
  and exclude (data kept but never used), or stop and delete (data deleted through the deletion
  coordinator, verified in every store). The Google grant is shared with Calendar and Google
  can't revoke one scope, so the token stays; disconnecting the Google account revokes it.

These routes never read stored tokens and never call Google.
"""

from datetime import datetime
from enum import StrEnum
from typing import Annotated
from uuid import UUID

from autonoetic_contracts.errors import ErrorCode
from autonoetic_contracts.ids import uuid7
from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from autonoetic.api.deps import ClockDep, ConsentedDep, EngineDep, SettingsDep
from autonoetic.api.errors import ProblemError
from autonoetic.api.routes_connections import (
    ConsentTextOut,
    DisconnectChoiceIn,
    DriveFileOut,
    RuntimeDep,
    StartOut,
    drive_files_out,
)
from autonoetic.calendar.schedule import ensure_schedule, request_sync
from autonoetic.connectors.google_drive.connector import CURSOR_TYPE, DRIVE_FILE_SCOPE
from autonoetic.connectors.sdk.oauth import begin_authorization
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import ConnectedAccount, DriveFile, Source, SourceItem, SyncCursor
from autonoetic.db.stored_responses import forget_stored_responses
from autonoetic.deletion.service import request_document_deletion
from autonoetic.policy.audit import Actor, write_audit
from autonoetic.policy.consent import grant_consent
from autonoetic.policy.context import AuthContext

router = APIRouter(prefix="/api/v1")

DRIVE_CONSENT_VERSION = "1.0"
DRIVE_CONSENT_TEXT = (
    "Autonoetic may read this Google Drive file (its name, type, owner, last editor and "
    "content) to answer your questions and prepare briefs, and keeps its versions as it "
    "changes. It never changes the file. You can stop collection or disconnect at any time."
)
FILE_ID_PATTERN = r"^[A-Za-z0-9_-]{1,128}$"
MAX_PICK = 50

FileId = Annotated[str, Field(pattern=FILE_ID_PATTERN)]


class AuthorityTag(StrEnum):
    """REQ-4.3-17: an authoritative document wins conflicts with a recorded reason (MVP2 2)."""

    AUTHORITATIVE = "authoritative"
    NORMAL = "normal"


class DriveStartIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    account_id: UUID | None = None  # needed only when the user has two Google accounts


class PickerConfigOut(BaseModel):
    account_id: UUID
    drive_granted: bool  # false: start the Drive consent first
    available: bool  # false: the Picker is not configured in this environment
    developer_key: str | None
    app_id: str | None  # the Cloud project number
    client_id: str | None
    scope: str
    picker_url: str | None  # the mock Picker stub (development and CI only)
    # Recorded for each file the user picks: show exactly this text before the Picker opens.
    consent: ConsentTextOut


class PickFiles(BaseModel):
    model_config = ConfigDict(extra="forbid")

    account_id: UUID | None = None
    file_ids: Annotated[list[FileId], Field(min_length=1, max_length=MAX_PICK)]
    # Left out: a new file is "normal" and an already picked file keeps its tag.
    authority_tag: AuthorityTag | None = None


class DriveDisconnectIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    account_id: UUID | None = None
    choice: DisconnectChoiceIn = DisconnectChoiceIn.STOP_COLLECTION
    # Left out: every picked file of the account.
    source_ids: Annotated[list[UUID], Field(min_length=1, max_length=200)] | None = None


class DriveFilesOut(BaseModel):
    account_id: UUID
    files: list[DriveFileOut]


def _google_account(session: Session, account_id: UUID | None) -> ConnectedAccount:
    """The Google connection Drive is added to: the one named, or the user's only one."""
    if account_id is not None:
        account = session.get(ConnectedAccount, account_id)  # RLS: another user's is None
        if account is None or account.provider != "google":
            raise ProblemError(404, ErrorCode.NOT_FOUND)
        return account
    accounts = session.scalars(
        select(ConnectedAccount).where(
            ConnectedAccount.provider == "google", ConnectedAccount.status != "disconnected"
        )
    ).all()
    if not accounts:
        raise ProblemError(409, ErrorCode.PRECONDITION_FAILED, "connect your Google account first")
    if len(accounts) > 1:
        raise ProblemError(
            422, ErrorCode.VALIDATION_FAILED, "say which Google account to use (account_id)"
        )
    return accounts[0]


def _require_connected(account: ConnectedAccount) -> None:
    if account.status != "connected":
        raise ProblemError(409, ErrorCode.REAUTH_REQUIRED, "reconnect the Google account first")


# --- consent and Picker --------------------------------------------------------------------------


@router.post("/connections/google_drive/start")
def start_drive(
    ctx: ConsentedDep,
    engine: EngineDep,
    clock: ClockDep,
    runtime: RuntimeDep,
    body: DriveStartIn | None = None,
) -> StartOut:
    now = clock.now()
    with tenant_transaction(engine, ctx.user_id) as session:
        account = _google_account(session, (body or DriveStartIn()).account_id)
        _require_connected(account)
        redirect = begin_authorization(
            session, ctx, runtime.oauth, [DRIVE_FILE_SCOPE], keyring=runtime.keyring, now=now
        )
        write_audit(
            session,
            at=now,
            actor=Actor.USER,
            action="connection.authorization_started",
            user_id=ctx.user_id,
            target_type="connected_account",
            target_id=str(account.id),
            details={"provider": "google", "added": "google_drive"},
        )
    return StartOut(authorization_url=redirect.url)


@router.get("/connections/drive/picker")
def picker_config(
    ctx: ConsentedDep,
    engine: EngineDep,
    settings: SettingsDep,
    account_id: UUID | None = None,
) -> PickerConfigOut:
    with tenant_transaction(engine, ctx.user_id) as session:
        account = _google_account(session, account_id)
        granted = DRIVE_FILE_SCOPE in account.scopes_granted
    configured = bool(settings.google_picker_api_key and settings.google_cloud_project_number)
    return PickerConfigOut(
        account_id=account.id,
        drive_granted=granted,
        available=configured or bool(settings.google_picker_url),
        developer_key=settings.google_picker_api_key,
        app_id=settings.google_cloud_project_number,
        client_id=settings.google_client_id,
        scope=DRIVE_FILE_SCOPE,
        picker_url=settings.google_picker_url,
        consent=ConsentTextOut(version=DRIVE_CONSENT_VERSION, text=DRIVE_CONSENT_TEXT),
    )


@router.post("/connections/drive/picker")
def pick_files(
    body: PickFiles, ctx: ConsentedDep, engine: EngineDep, clock: ClockDep
) -> DriveFilesOut:
    now = clock.now()
    wanted = list(dict.fromkeys(body.file_ids))
    with tenant_transaction(engine, ctx.user_id) as session:
        account = _google_account(session, body.account_id)
        _require_connected(account)
        if DRIVE_FILE_SCOPE not in account.scopes_granted:
            raise ProblemError(
                403, ErrorCode.PRECONDITION_FAILED, "allow Drive access before picking files"
            )
        existing = {
            s.provider_container_id: s
            for s in session.scalars(
                select(Source).where(
                    Source.source_type == "gdrive_file", Source.provider_container_id.in_(wanted)
                )
            )
        }
        for file_id in wanted:
            source = existing.get(file_id)
            if source is not None and _deletion_pending(session, source):
                raise ProblemError(
                    409,
                    ErrorCode.CONFLICT,
                    "this file is still being deleted; pick it again in a moment",
                )
        picked: list[str] = []
        for file_id in wanted:
            source = existing.get(file_id)
            if source is None:
                source = _new_source(account, ctx, file_id, now)
                session.add(source)
                session.flush()
                session.add(_new_drive_file(source, file_id, body.authority_tag, now))
            else:
                _repick(session, account, source, body.authority_tag, now)
            grant_consent(
                session,
                ctx,
                consent_type=f"source:{source.id}",
                version=DRIVE_CONSENT_VERSION,
                consent_text=DRIVE_CONSENT_TEXT,
                at=now,
            )
            ensure_schedule(session, ctx.user_id, source.id, now)
            request_sync(session, ctx.user_id, source.id, "initial", now)
            picked.append(str(source.id))
        write_audit(
            session,
            at=now,
            actor=Actor.USER,
            action="connection.drive_files_picked",
            user_id=ctx.user_id,
            target_type="connected_account",
            target_id=str(account.id),
            details={
                "sources": picked,
                "authority_tag": body.authority_tag.value if body.authority_tag else None,
            },
        )
        return DriveFilesOut(account_id=account.id, files=drive_files_out(session, account))


def _new_source(account: ConnectedAccount, ctx: AuthContext, file_id: str, now: datetime) -> Source:
    return Source(
        id=uuid7(now),
        user_id=ctx.user_id,
        connected_account_id=account.id,
        source_type="gdrive_file",
        provider_container_id=file_id,
        display_name="Drive file",  # the file's name arrives with its first fetch
        connection_status="connected",
        retained_data_policy="usable",
        retrieval_blocked_reason="none",
        collection_started_at=now,
        # Like an upload: the user's own document (refined per document type by extraction).
        default_authority="user_explicit",
        default_reliability=0.8,
        default_sensitivity="personal",
        created_at=now,
        row_version=1,
    )


def _new_drive_file(
    source: Source, file_id: str, tag: AuthorityTag | None, now: datetime
) -> DriveFile:
    return DriveFile(
        source_id=source.id,
        user_id=source.user_id,
        file_id=file_id,
        content_status="pending",
        trashed=False,
        authority_tag=(tag or AuthorityTag.NORMAL).value,
        authority_set_at=now if tag is not None else None,
        picked_at=now,
        updated_at=now,
        row_version=1,
    )


def _deletion_pending(session: Session, source: Source) -> bool:
    """Stop and Delete still running: an item of the source is marked ``deleted`` but its row
    is not gone yet. Picking again must wait, or the new fetch would meet the doomed item."""
    if source.retained_data_policy != "delete_requested":
        return False
    return (
        session.scalar(
            select(SourceItem.id)
            .where(SourceItem.source_id == source.id, SourceItem.status == "deleted")
            .limit(1)
        )
        is not None
    )


def _repick(
    session: Session,
    account: ConnectedAccount,
    source: Source,
    tag: AuthorityTag | None,
    now: datetime,
) -> None:
    """Picking a file again collects it again: after any disconnect choice, and after a
    permission loss (the user has just granted it again through the Picker)."""
    if source.connection_status != "connected" or source.retrieval_blocked_reason != "none":
        source.collection_started_at, source.collection_stopped_at = now, None
    deleted = source.retained_data_policy == "delete_requested"
    source.connection_status = "connected"
    source.connected_account_id = account.id
    source.retained_data_policy = "usable"
    source.retrieval_blocked_reason = "none"
    source.row_version += 1
    drive = session.get(DriveFile, source.id)
    if drive is None:  # cannot happen: written with the source
        session.add(_new_drive_file(source, source.provider_container_id, tag, now))
    else:
        if deleted:  # Stop and Delete removed every version: the next fetch starts afresh
            drive.provider_checksum, drive.content_error = None, None
            drive.content_status, drive.trashed = "pending", False
            drive.updated_at = now
            drive.row_version += 1
        if tag is not None and tag.value != drive.authority_tag:
            drive.authority_tag, drive.authority_set_at = tag.value, now
            drive.updated_at = now
            drive.row_version += 1
    cursor = session.get(SyncCursor, source.id)
    if cursor is not None:  # read the file whole again, from a fresh change token
        cursor.cursor_type, cursor.full_sync_required = CURSOR_TYPE, True


# --- disconnect ----------------------------------------------------------------------------------


@router.post("/connections/google_drive/disconnect")
def disconnect_drive(
    ctx: ConsentedDep,
    engine: EngineDep,
    clock: ClockDep,
    body: DriveDisconnectIn | None = None,
) -> DriveFilesOut:
    request = body or DriveDisconnectIn()
    choice, now = request.choice, clock.now()
    doomed: list[UUID] = []
    with tenant_transaction(engine, ctx.user_id) as session:
        account = _google_account(session, request.account_id)
        query = select(Source).where(
            Source.connected_account_id == account.id, Source.source_type == "gdrive_file"
        )
        if request.source_ids is not None:
            query = query.where(Source.id.in_(request.source_ids))
        sources = session.scalars(query).all()
        if request.source_ids is not None and len(sources) != len(set(request.source_ids)):
            raise ProblemError(404, ErrorCode.NOT_FOUND, "unknown Drive file for this account")
        for source in sources:
            source.connection_status = "disconnected"
            source.collection_stopped_at = source.collection_stopped_at or now
            if choice is DisconnectChoiceIn.STOP_AND_EXCLUDE:
                source.retained_data_policy = "excluded"
                source.retrieval_blocked_reason = "excluded"
            elif choice is DisconnectChoiceIn.STOP_AND_DELETE:
                source.retained_data_policy = "delete_requested"
                source.retrieval_blocked_reason = "deleting"
                doomed += session.scalars(
                    select(SourceItem.id).where(
                        SourceItem.source_id == source.id, SourceItem.status != "deleted"
                    )
                ).all()
            source.row_version += 1
        if choice is not DisconnectChoiceIn.STOP_COLLECTION:
            forget_stored_responses(session, ctx.user_id)
        write_audit(
            session,
            at=now,
            actor=Actor.USER,
            action="connection.drive_disconnected",
            user_id=ctx.user_id,
            target_type="connected_account",
            target_id=str(account.id),
            details={"choice": choice.value, "sources": [str(s.id) for s in sources]},
        )
    # Retrieval is already blocked (``deleting``); each item's deletion is its own request,
    # verified store by store by the deletion coordinator (E12).
    for item_id in doomed:
        request_document_deletion(engine, ctx, item_id, now=now)
    with tenant_transaction(engine, ctx.user_id) as session:
        account = _google_account(session, account.id)
        return DriveFilesOut(account_id=account.id, files=drive_files_out(session, account))
