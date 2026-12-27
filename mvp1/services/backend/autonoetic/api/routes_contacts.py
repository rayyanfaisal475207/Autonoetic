"""Google Contacts on the Google connection, and the contacts read (MVP3 M3-03, SRS 4.6).

Contacts adds ``contacts.readonly`` to the user's Google connection by incremental consent, so
Calendar, Drive, Gmail, Tasks and Contacts share one grant and one token
(docs/connectors/google-contacts-checklist.md):

* ``POST /connections/google_contacts/start`` returns the Google consent URL asking for
  ``contacts.readonly`` only. The callback is the Google one (``routes_connections``): it
  refuses a grant where the user unticked Contacts. Granting reads nothing yet.
* ``GET /connections/google_contacts`` is the Contacts part of the connection: the consent
  text (names, email addresses and organizations only), whether collection is on, the counts
  and the sync status.
* ``PUT /connections/google_contacts`` with ``collect: true`` starts collecting: the account's
  ``contacts`` source is created with its source consent, a sync schedule and its own People
  sync token, and its first sync is requested at once; nothing starts without this step
  (REQ-4.2-02). ``collect: false`` stops collection; what was read stays usable (the MVP 1
  default). The source's per-purpose permissions (chat, proactive, planning, actions,
  research_export; REQ-4.2-03) are set with ``/sources/{id}/permissions/{purpose}``.
* ``POST /connections/google_contacts/disconnect`` stops with one of the three choices (stop
  collection, stop and exclude, stop and delete through the deletion coordinator, which also
  undoes the merges the contacts made). The Google grant is shared, so the token stays.
* ``GET /contacts`` lists the contacts usable for a purpose (default ``chat``): names, email
  addresses, organization names and the person each is resolved to.

These routes never read stored tokens and never call Google.
"""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from autonoetic_contracts.enums import SourcePurpose
from autonoetic_contracts.errors import ErrorCode
from autonoetic_contracts.ids import uuid7
from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import Text, cast, func, select
from sqlalchemy.orm import Session

from autonoetic.api.deps import ClockDep, ConsentedDep, EngineDep
from autonoetic.api.errors import ProblemError
from autonoetic.api.idempotency import IdempotentDep
from autonoetic.api.routes_connections import (
    CONTACTS_CONSENT_TEXT,
    CONTACTS_CONSENT_VERSION,
    ContactsOut,
    DisconnectChoiceIn,
    RuntimeDep,
    StartOut,
    contacts_out,
    contacts_source,
)
from autonoetic.api.routes_drive import _google_account, _require_connected
from autonoetic.calendar.schedule import ensure_schedule, request_sync
from autonoetic.connectors.google_contacts.connector import (
    CONTACTS_READONLY_SCOPE,
    CONTAINER_ID,
    CURSOR_TYPE,
    SOURCE_TYPE,
)
from autonoetic.connectors.sdk.oauth import begin_authorization
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import (
    ConnectedAccount,
    ContactRow,
    EntityAlias,
    Source,
    SourceItem,
    SyncCursor,
)
from autonoetic.db.stored_responses import forget_stored_responses
from autonoetic.deletion.service import request_document_deletion
from autonoetic.policy.audit import Actor, write_audit
from autonoetic.policy.consent import grant_consent
from autonoetic.policy.context import AuthContext

router = APIRouter(prefix="/api/v1")


class ContactsStartIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    account_id: UUID | None = None  # needed only when the user has two Google accounts


class ContactsAccountOut(ContactsOut):
    account_id: UUID


class CollectContacts(BaseModel):
    model_config = ConfigDict(extra="forbid")

    account_id: UUID | None = None
    collect: bool


class ContactsDisconnectIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    account_id: UUID | None = None
    choice: DisconnectChoiceIn = DisconnectChoiceIn.STOP_COLLECTION


class ContactOut(BaseModel):
    """A contact as read: only its names, addresses and organization names (REQ-4.6-04)."""

    id: UUID
    names: list[str]
    emails: list[str]
    organizations: list[str]
    entity_id: UUID | None  # the person the contact resolves to (after merges)
    updated_at: datetime


class ContactPage(BaseModel):
    items: list[ContactOut]
    next_cursor: str | None


def _account_out(session: Session, account: ConnectedAccount) -> ContactsAccountOut:
    return ContactsAccountOut(account_id=account.id, **contacts_out(session, account).model_dump())


# --- consent -------------------------------------------------------------------------------------


@router.post("/connections/google_contacts/start", dependencies=[IdempotentDep])
def start_contacts(
    ctx: ConsentedDep,
    engine: EngineDep,
    clock: ClockDep,
    runtime: RuntimeDep,
    body: ContactsStartIn | None = None,
) -> StartOut:
    now = clock.now()
    with tenant_transaction(engine, ctx.user_id) as session:
        account = _google_account(session, (body or ContactsStartIn()).account_id)
        _require_connected(account)
        redirect = begin_authorization(
            session, ctx, runtime.oauth, [CONTACTS_READONLY_SCOPE], keyring=runtime.keyring,
            now=now,
        )  # fmt: skip
        write_audit(
            session,
            at=now,
            actor=Actor.USER,
            action="connection.authorization_started",
            user_id=ctx.user_id,
            target_type="connected_account",
            target_id=str(account.id),
            details={"provider": "google", "added": "google_contacts"},
        )
    return StartOut(authorization_url=redirect.url)


# --- collection ----------------------------------------------------------------------------------


@router.get("/connections/google_contacts")
def get_contacts_connection(
    ctx: ConsentedDep, engine: EngineDep, account_id: UUID | None = None
) -> ContactsAccountOut:
    with tenant_transaction(engine, ctx.user_id) as session:
        return _account_out(session, _google_account(session, account_id))


@router.put("/connections/google_contacts", dependencies=[IdempotentDep])
def collect_contacts(
    body: CollectContacts, ctx: ConsentedDep, engine: EngineDep, clock: ClockDep
) -> ContactsAccountOut:
    now = clock.now()
    with tenant_transaction(engine, ctx.user_id) as session:
        account = _google_account(session, body.account_id)
        source = contacts_source(session, account)
        if not body.collect:
            if source is not None and source.connection_status == "connected":
                source.connection_status = "disconnected"  # stop collection; data kept usable
                source.collection_stopped_at = now
                source.row_version += 1
                _audit(session, ctx, account, now, "connection.contacts_stopped", source)
            return _account_out(session, account)
        _require_connected(account)
        if CONTACTS_READONLY_SCOPE not in account.scopes_granted:
            raise ProblemError(
                403,
                ErrorCode.PRECONDITION_FAILED,
                "allow Google Contacts access before collecting contacts",
            )
        if source is not None and source.connection_status in ("connected", "reauth_required"):
            return _account_out(session, account)
        if source is not None and _deletion_pending(session, source):
            raise ProblemError(
                409, ErrorCode.CONFLICT, "your contacts are still being deleted; try again soon"
            )
        if source is None:
            source = _new_source(session, account, ctx, now)
        else:
            _collect_again(session, source, ctx.user_id, now)
        grant_consent(
            session,
            ctx,
            consent_type=f"source:{source.id}",
            version=CONTACTS_CONSENT_VERSION,
            consent_text=CONTACTS_CONSENT_TEXT,
            at=now,
        )
        ensure_schedule(session, ctx.user_id, source.id, now)
        request_sync(session, ctx.user_id, source.id, "initial", now)
        _audit(session, ctx, account, now, "connection.contacts_started", source)
        return _account_out(session, account)


def _audit(
    session: Session,
    ctx: AuthContext,
    account: ConnectedAccount,
    now: datetime,
    action: str,
    source: Source,
) -> None:
    write_audit(
        session,
        at=now,
        actor=Actor.USER,
        action=action,
        user_id=ctx.user_id,
        target_type="connected_account",
        target_id=str(account.id),
        details={"source": str(source.id)},
    )


def _new_source(
    session: Session, account: ConnectedAccount, ctx: AuthContext, now: datetime
) -> Source:
    source = Source(
        id=uuid7(now),
        user_id=ctx.user_id,
        connected_account_id=account.id,
        source_type=SOURCE_TYPE,
        provider_container_id=CONTAINER_ID,
        display_name="Google Contacts",
        connection_status="connected",
        retained_data_policy="usable",
        retrieval_blocked_reason="none",
        collection_started_at=now,
        # The user's own address book: their own statement of who is who.
        default_authority="system_of_record",
        default_reliability=0.95,
        default_sensitivity="personal",
        created_at=now,
        row_version=1,
    )
    session.add(source)
    session.flush()
    return source


def _collect_again(session: Session, source: Source, user_id: UUID, now: datetime) -> None:
    """Contacts collected again after any stop: listed afresh from a full sync."""
    source.connection_status = "connected"
    source.collection_started_at, source.collection_stopped_at = now, None
    if source.retained_data_policy != "usable":
        source.retained_data_policy = "usable"
        source.retrieval_blocked_reason = "none"
    source.row_version += 1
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
        cursor.cursor_type, cursor.value, cursor.full_sync_required = CURSOR_TYPE, None, True


def _deletion_pending(session: Session, source: Source) -> bool:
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


# --- disconnect ----------------------------------------------------------------------------------


@router.post("/connections/google_contacts/disconnect", dependencies=[IdempotentDep])
def disconnect_contacts(
    ctx: ConsentedDep,
    engine: EngineDep,
    clock: ClockDep,
    body: ContactsDisconnectIn | None = None,
) -> ContactsAccountOut:
    request = body or ContactsDisconnectIn()
    choice, now = request.choice, clock.now()
    doomed: list[UUID] = []
    with tenant_transaction(engine, ctx.user_id) as session:
        account = _google_account(session, request.account_id)
        source = contacts_source(session, account)
        if source is None:
            raise ProblemError(
                404, ErrorCode.NOT_FOUND, "Google Contacts isn't collected for this account"
            )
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
        write_audit(
            session,
            at=now,
            actor=Actor.USER,
            action="connection.google_contacts_disconnected",
            user_id=ctx.user_id,
            target_type="connected_account",
            target_id=str(account.id),
            details={"choice": choice.value, "source": str(source.id)},
        )
    # Retrieval is already blocked (``deleting``); each contact's deletion is its own request,
    # verified store by store by the deletion coordinator (E12).
    for item_id in doomed:
        request_document_deletion(engine, ctx, item_id, now=now)
    with tenant_transaction(engine, ctx.user_id) as session:
        return _account_out(session, _google_account(session, account.id))


# --- contacts ------------------------------------------------------------------------------------


@router.get("/contacts")
def list_contacts(
    ctx: ConsentedDep,
    engine: EngineDep,
    purpose: SourcePurpose = SourcePurpose.CHAT,
    cursor: str | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 100,
) -> ContactPage:
    """Contacts usable for ``purpose`` now (REQ-4.2-04: eligibility is computed here, never by
    the client), in a stable order. A contact of an excluded source, one denied for the purpose
    or deleted at Google is left out. ``cursor`` is the last ID of the previous page."""
    after: UUID | None = None
    if cursor:
        try:
            after = UUID(cursor)
        except ValueError as exc:
            raise ProblemError(422, ErrorCode.VALIDATION_FAILED, "unreadable cursor") from exc
    with tenant_transaction(engine, ctx.user_id) as session:
        query = select(ContactRow).where(func.contact_eligible(ContactRow.id, purpose.value))
        if after is not None:
            query = query.where(ContactRow.id > after)
        rows = session.scalars(query.order_by(ContactRow.id).limit(limit + 1)).all()
        page = list(rows[:limit])
        people = {
            item: entity
            for item, entity in session.execute(
                select(
                    EntityAlias.source_item_id,
                    func.min(cast(func.entity_canonical_id(EntityAlias.entity_id), Text)),
                )
                .where(
                    EntityAlias.source_type == "contacts",
                    EntityAlias.is_role_account.is_(False),
                    EntityAlias.source_item_id.in_([r.source_item_id for r in page]),
                )
                .group_by(EntityAlias.source_item_id)
            )
        }
        items = [
            ContactOut(
                id=row.id,
                names=list(row.names),
                emails=list(row.emails),
                organizations=list(row.organizations),
                entity_id=UUID(people[row.source_item_id])
                if row.source_item_id in people
                else None,
                updated_at=row.updated_at,
            )  # fmt: skip
            for row in page
        ]
        more = len(rows) > limit
        return ContactPage(items=items, next_cursor=str(page[-1].id) if more and page else None)
