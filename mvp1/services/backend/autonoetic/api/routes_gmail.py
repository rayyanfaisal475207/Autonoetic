"""Gmail on the existing Google connection: consent, label selection, disconnect (MVP2 5).

Gmail adds ``gmail.readonly`` to the user's Google connection by incremental consent, so
Calendar, Drive and Gmail share one grant and one token (docs/connectors/gmail-checklist.md):

* ``POST /connections/gmail/start`` returns the Google consent URL asking for
  ``gmail.readonly`` only. The callback is the Google one (``routes_connections``): it refuses
  a grant where the user unticked Gmail, and stores the account's labels.
* ``GET /connections/gmail/labels`` is the Gmail part of the connection: the consent text that
  explains labels (shown before connecting), the selectable labels with the recommended
  "Autonoetic" one, the attachment toggle and the sync status.
* ``PUT /connections/gmail/labels`` sets the selection. The first selection creates the
  mailbox source (``gmail_mailbox``) with its source consent and a sync schedule. A newly
  selected label needs its messages listed, so it requests a full sync; a deselected label's
  messages without another selected label are excluded at once and deleted after the grace
  period unless labelled again.
* ``POST /connections/gmail/disconnect`` stops collection with one of the three choices (stop
  collection, stop and exclude, stop and delete through the deletion coordinator). The Google
  grant is shared, so the token stays; disconnecting the Google account revokes it.

These routes never read stored tokens and never call Google.
"""

from datetime import datetime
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
    GMAIL_CONSENT_TEXT,
    GMAIL_CONSENT_VERSION,
    DisconnectChoiceIn,
    GmailOut,
    RuntimeDep,
    StartOut,
    gmail_out,
)
from autonoetic.api.routes_drive import _google_account, _require_connected
from autonoetic.calendar.schedule import ensure_schedule, request_sync
from autonoetic.connectors.gmail.connector import (
    CURSOR_TYPE,
    GMAIL_READONLY_SCOPE,
    LABEL_ID_PATTERN,
    GmailLabelInfo,
)
from autonoetic.connectors.gmail.policy import GmailPolicy
from autonoetic.connectors.sdk.oauth import begin_authorization
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import (
    ConnectedAccount,
    GmailLabel,
    GmailMailbox,
    Source,
    SourceItem,
    SyncCursor,
)
from autonoetic.db.stored_responses import forget_stored_responses
from autonoetic.deletion.service import request_document_deletion
from autonoetic.gmail.labels import apply_selection
from autonoetic.policy.audit import Actor, write_audit
from autonoetic.policy.consent import grant_consent
from autonoetic.policy.context import AuthContext
from autonoetic.push.channels import request_watch

router = APIRouter(prefix="/api/v1")

MAX_LABELS = 20
LabelId = Annotated[str, Field(pattern=LABEL_ID_PATTERN)]


class GmailStartIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    account_id: UUID | None = None  # needed only when the user has two Google accounts


class GmailAccountOut(GmailOut):
    account_id: UUID


class SelectLabels(BaseModel):
    model_config = ConfigDict(extra="forbid")

    account_id: UUID | None = None
    # The full selection; an empty list stops collecting from every label.
    label_ids: Annotated[list[LabelId], Field(max_length=MAX_LABELS)]
    # Left out: unchanged. On: allowed attachments (PDF, DOCX, TXT up to 10 MB) are fetched.
    attachments_enabled: bool | None = None


class GmailDisconnectIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    account_id: UUID | None = None
    choice: DisconnectChoiceIn = DisconnectChoiceIn.STOP_COLLECTION


def _account_out(session: Session, account: ConnectedAccount) -> GmailAccountOut:
    return GmailAccountOut(account_id=account.id, **gmail_out(session, account).model_dump())


def _mailbox_source(session: Session, account: ConnectedAccount) -> Source | None:
    mailbox = session.scalar(select(GmailMailbox).where(GmailMailbox.account_id == account.id))
    return session.get(Source, mailbox.source_id) if mailbox is not None else None


# --- consent -------------------------------------------------------------------------------------


@router.post("/connections/gmail/start")
def start_gmail(
    ctx: ConsentedDep,
    engine: EngineDep,
    clock: ClockDep,
    runtime: RuntimeDep,
    body: GmailStartIn | None = None,
) -> StartOut:
    now = clock.now()
    with tenant_transaction(engine, ctx.user_id) as session:
        account = _google_account(session, (body or GmailStartIn()).account_id)
        _require_connected(account)
        redirect = begin_authorization(
            session, ctx, runtime.oauth, [GMAIL_READONLY_SCOPE], keyring=runtime.keyring, now=now
        )
        write_audit(
            session,
            at=now,
            actor=Actor.USER,
            action="connection.authorization_started",
            user_id=ctx.user_id,
            target_type="connected_account",
            target_id=str(account.id),
            details={"provider": "google", "added": "gmail"},
        )
    return StartOut(authorization_url=redirect.url)


# --- labels --------------------------------------------------------------------------------------


@router.get("/connections/gmail/labels")
def get_labels(
    ctx: ConsentedDep, engine: EngineDep, account_id: UUID | None = None
) -> GmailAccountOut:
    with tenant_transaction(engine, ctx.user_id) as session:
        return _account_out(session, _google_account(session, account_id))


@router.put("/connections/gmail/labels")
def select_labels(
    body: SelectLabels,
    ctx: ConsentedDep,
    engine: EngineDep,
    clock: ClockDep,
    settings: SettingsDep,
) -> GmailAccountOut:
    now = clock.now()
    wanted = list(dict.fromkeys(body.label_ids))
    with tenant_transaction(engine, ctx.user_id) as session:
        account = _google_account(session, body.account_id)
        _require_connected(account)
        if GMAIL_READONLY_SCOPE not in account.scopes_granted:
            raise ProblemError(
                403, ErrorCode.PRECONDITION_FAILED, "allow Gmail access before choosing labels"
            )
        labels = {
            row.label_id: row
            for row in session.scalars(
                select(GmailLabel).where(GmailLabel.account_id == account.id)
            )
        }
        for label_id in wanted:
            row = labels.get(label_id)
            if (
                row is None
                or row.gone
                or not GmailLabelInfo(row.label_id, row.name, row.label_type).selectable
            ):
                raise ProblemError(
                    422, ErrorCode.VALIDATION_FAILED, f"label {label_id} can't be selected"
                )
        added = [i for i in wanted if not labels[i].selected]
        removed = [
            row.label_id for row in labels.values() if row.selected and row.label_id not in wanted
        ]
        for label_id in added:
            row = labels[label_id]
            row.selected, row.selected_at = True, now
            row.updated_at, row.row_version = now, row.row_version + 1
        for label_id in removed:
            row = labels[label_id]
            row.selected = False
            row.updated_at, row.row_version = now, row.row_version + 1

        source = _mailbox_source(session, account)
        if source is not None and wanted and _deletion_pending(session, source):
            raise ProblemError(
                409, ErrorCode.CONFLICT, "Gmail data is still being deleted; try again in a moment"
            )
        if source is None and (wanted or body.attachments_enabled is not None):
            source = _new_mailbox(session, account, ctx, now)
        if source is not None:
            mailbox = session.get(GmailMailbox, source.id)
            if mailbox is None:  # written with the source; never missing
                raise LookupError("Gmail source without its mailbox row")
            attachments_on = body.attachments_enabled is True and not mailbox.attachments_enabled
            if (
                body.attachments_enabled is not None
                and body.attachments_enabled != mailbox.attachments_enabled
            ):
                mailbox.attachments_enabled = body.attachments_enabled
                mailbox.attachments_set_at = mailbox.updated_at = now
                mailbox.row_version += 1
            if wanted:
                restarted = _collect(session, source, now)
                grant_consent(
                    session,
                    ctx,
                    consent_type=f"source:{source.id}",
                    version=GMAIL_CONSENT_VERSION,
                    consent_text=GMAIL_CONSENT_TEXT,
                    at=now,
                )
                ensure_schedule(session, ctx.user_id, source.id, now)
                if added or attachments_on or restarted:
                    # New labels (or attachments) need the messages listed again; the sink
                    # keeps what it already has.
                    _full_sync(session, source, ctx.user_id)
                    request_sync(session, ctx.user_id, source.id, "initial", now)
        if source is not None and (added or removed) and settings.push_enabled:
            # The Gmail watch filters on the selected labels: watch again (or stop) to match.
            request_watch(session, ctx.user_id, source.id, now)
        if source is not None:
            # A deselected label's messages without another selected label leave use now; a
            # label selected again brings its excluded messages back (gmail/labels.py).
            apply_selection(
                session,
                source.id,
                set(wanted),
                now,
                GmailPolicy.from_settings(settings).label_grace,
            )
        write_audit(
            session,
            at=now,
            actor=Actor.USER,
            action="connection.gmail_labels_selected",
            user_id=ctx.user_id,
            target_type="connected_account",
            target_id=str(account.id),
            details={
                "added": added,
                "removed": removed,
                "attachments_enabled": body.attachments_enabled,
            },
        )
        return _account_out(session, account)


def _new_mailbox(
    session: Session, account: ConnectedAccount, ctx: AuthContext, now: datetime
) -> Source:
    source = Source(
        id=uuid7(now),
        user_id=ctx.user_id,
        connected_account_id=account.id,
        source_type="gmail_mailbox",
        provider_container_id=str(account.id),
        display_name="Gmail",
        connection_status="connected",
        retained_data_policy="usable",
        retrieval_blocked_reason="none",
        collection_started_at=now,
        # Mail the user took part in; what others write is still their claim (extraction
        # refines it per statement).
        default_authority="direct_participant",
        default_reliability=0.7,
        default_sensitivity="personal",
        created_at=now,
        row_version=1,
    )
    session.add(source)
    session.flush()
    session.add(
        GmailMailbox(
            source_id=source.id,
            user_id=ctx.user_id,
            account_id=account.id,
            attachments_enabled=False,
            attachments_set_at=None,
            last_full_sync_at=None,
            capped=False,
            created_at=now,
            updated_at=now,
            row_version=1,
        )
    )
    session.flush()
    return source


def _deletion_pending(session: Session, source: Source) -> bool:
    """Stop and Delete still running: collecting again must wait, or a new fetch would meet
    an item the deletion coordinator is removing."""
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


def _collect(session: Session, source: Source, now: datetime) -> bool:
    """Collect from the mailbox (again). True when it had been stopped: after any disconnect
    choice the messages are listed afresh."""
    stopped = source.connection_status == "disconnected" or source.retained_data_policy != "usable"
    if stopped:
        source.collection_started_at, source.collection_stopped_at = now, None
        source.connection_status = "connected"
        source.retained_data_policy = "usable"
        source.retrieval_blocked_reason = "none"
        source.row_version += 1
    return stopped


def _full_sync(session: Session, source: Source, user_id: UUID) -> None:
    cursor = session.get(SyncCursor, source.id)
    if cursor is None:
        session.add(
            SyncCursor(
                source_id=source.id,
                user_id=user_id,
                cursor_type=CURSOR_TYPE,
                full_sync_required=True,
            )
        )
    else:
        cursor.cursor_type, cursor.full_sync_required = CURSOR_TYPE, True


# --- disconnect ----------------------------------------------------------------------------------


@router.post("/connections/gmail/disconnect")
def disconnect_gmail(
    ctx: ConsentedDep,
    engine: EngineDep,
    clock: ClockDep,
    settings: SettingsDep,
    body: GmailDisconnectIn | None = None,
) -> GmailAccountOut:
    request = body or GmailDisconnectIn()
    choice, now = request.choice, clock.now()
    doomed: list[UUID] = []
    with tenant_transaction(engine, ctx.user_id) as session:
        account = _google_account(session, request.account_id)
        source = _mailbox_source(session, account)
        if source is None:
            raise ProblemError(404, ErrorCode.NOT_FOUND, "Gmail isn't collected for this account")
        source.connection_status = "disconnected"
        source.collection_stopped_at = source.collection_stopped_at or now
        if choice is DisconnectChoiceIn.STOP_AND_EXCLUDE:
            source.retained_data_policy = "excluded"
            source.retrieval_blocked_reason = "excluded"
        elif choice is DisconnectChoiceIn.STOP_AND_DELETE:
            source.retained_data_policy = "delete_requested"
            source.retrieval_blocked_reason = "deleting"
            doomed = list(
                session.scalars(
                    select(SourceItem.id).where(
                        SourceItem.source_id == source.id, SourceItem.status != "deleted"
                    )
                )
            )
        source.row_version += 1
        if choice is not DisconnectChoiceIn.STOP_COLLECTION:
            forget_stored_responses(session, ctx.user_id)
        if settings.push_enabled:
            request_watch(session, ctx.user_id, source.id, now)  # stops the Gmail watch
        write_audit(
            session,
            at=now,
            actor=Actor.USER,
            action="connection.gmail_disconnected",
            user_id=ctx.user_id,
            target_type="connected_account",
            target_id=str(account.id),
            details={"choice": choice.value, "source": str(source.id)},
        )
    # Retrieval is already blocked (``deleting``); each item's deletion is its own request,
    # verified store by store by the deletion coordinator (E12).
    for item_id in doomed:
        request_document_deletion(engine, ctx, item_id, now=now)
    with tenant_transaction(engine, ctx.user_id) as session:
        return _account_out(session, _google_account(session, account.id))
