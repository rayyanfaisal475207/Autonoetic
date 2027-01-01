"""Google Calendar connection, calendar selection, sync status and events (MVP1 7).

Routes follow the implementation plan's ``/connections`` API:

* ``POST /connections/google/start`` and ``POST /connections/{id}/reauthorize`` return the
  Google consent URL (PKCE, read-only scopes).
* ``GET /connections/google/callback`` completes the flow: it checks the granted scopes,
  lists the user's calendars with the fresh token, stores the tokens encrypted and records the
  calendars as *candidates*. Nothing is synced until the user selects calendars. The session
  cookie is ``SameSite=Strict`` (ADR 002), so the browser leaves it off the redirect from
  Google's site; the callback then answers with a same-site bounce page that reloads it once.
* ``PUT /connections/{id}/calendars`` selects calendars: each becomes a ``sources`` row with a
  source consent and a sync schedule, and its initial sync is requested at once. A calendar
  left out stops being collected (its data stays as it was, the MVP 1 default).
* ``POST /connections/{id}/disconnect`` (``stop_collection`` by default, or
  ``stop_and_exclude``) stops collection and has the worker revoke and delete the tokens.
* ``GET /connections`` reports the account, each calendar's sync status, the picked Drive
  files (``routes_drive`` adds Drive to the same Google connection, MVP2 4), Gmail
  (``routes_gmail``, MVP2 5), Google Tasks (``routes_tasks``, MVP3 M3-02) and Google Contacts
  (``routes_contacts``, MVP3 M3-03).
* ``GET /calendar/events`` lists events of eligible calendars in a time range.

Only the sync worker reads stored tokens; these routes never do.
"""

import hashlib
import html
from datetime import date, datetime, timedelta
from enum import StrEnum
from typing import Annotated
from urllib.parse import urlencode
from uuid import UUID

from autonoetic_contracts.enums import SourcePurpose
from autonoetic_contracts.errors import ErrorCode
from autonoetic_contracts.ids import uuid7
from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from autonoetic.api.deps import (
    ClockDep,
    ConsentedDep,
    EngineDep,
    SettingsDep,
    require_auth,
    require_product_consent,
)
from autonoetic.api.errors import ProblemError
from autonoetic.calendar.schedule import ensure_schedule, request_revoke, request_sync
from autonoetic.calendar.service import CalendarRuntime, StaticTokenSource, store_calendar_list
from autonoetic.clock import Clock
from autonoetic.config import Settings
from autonoetic.connectors.gmail.connector import (
    GMAIL_READONLY_SCOPE,
    GmailConfig,
    GmailConnector,
    GmailLabelInfo,
)
from autonoetic.connectors.google_calendar.connector import BROAD_READ_SCOPE, READ_SCOPES
from autonoetic.connectors.google_contacts.connector import CONTACTS_READONLY_SCOPE
from autonoetic.connectors.google_contacts.connector import SOURCE_TYPE as CONTACTS_SOURCE_TYPE
from autonoetic.connectors.google_drive.connector import DRIVE_FILE_SCOPE
from autonoetic.connectors.google_tasks.connector import (
    TASKS_READONLY_SCOPE,
    GoogleTasksConfig,
    GoogleTasksConnector,
    TaskListInfo,
)
from autonoetic.connectors.sdk.errors import AuthProviderError, ProviderError
from autonoetic.connectors.sdk.failures import sync_progress
from autonoetic.connectors.sdk.http import ProviderHttp
from autonoetic.connectors.sdk.oauth import (
    OAuthStateError,
    begin_authorization,
    complete_authorization,
    requested_scopes,
)
from autonoetic.connectors.sdk.tokens import store_tokens
from autonoetic.connectors.sdk.types import TokenSet
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import (
    CalendarCandidate,
    CalendarEvent,
    ConnectedAccount,
    ContactRow,
    DocumentVersion,
    DriveFile,
    EntityAlias,
    GmailLabel,
    GmailMailbox,
    GmailMessage,
    Source,
    SourceItem,
    SyncCursor,
    SyncJob,
    SyncSchedule,
    TaskListCandidate,
    TaskRow,
)
from autonoetic.db.stored_responses import forget_stored_responses
from autonoetic.deletion.service import queue_source_deletion, source_deletion_pending
from autonoetic.policy.audit import Actor, write_audit
from autonoetic.policy.consent import grant_consent
from autonoetic.policy.context import AuthContext
from autonoetic.tasks.service import store_task_lists

router = APIRouter(prefix="/api/v1")

TESTING_REFRESH_LIFETIME = timedelta(days=7)  # Google: Testing-mode refresh tokens
CALENDAR_CONSENT_VERSION = "1.0"
CALENDAR_CONSENT_TEXT = (
    "Autonoetic may read the events of this calendar (times, titles, locations, descriptions "
    "and the organizer and attendees as listed) to answer your questions and prepare briefs. "
    "It never changes the calendar. You can stop collection or disconnect at any time."
)
MAX_EVENT_RANGE = timedelta(days=92)
# Testing mode: the screen warns this long before the recorded expiry (``reauth_by``).
REAUTH_WARNING = timedelta(hours=24)
GMAIL_CONSENT_VERSION = "1.0"
GMAIL_CONSENT_TEXT = (
    "Autonoetic reads only the Gmail messages that carry a label you select here. We "
    'recommend a label of its own: create one called "Autonoetic" in Gmail and add it to the '
    "emails you want included. For those messages it reads the sender, recipients, subject, "
    "date and text (attachments only if you turn them on), from the last 90 days and as new "
    "labelled mail arrives, to answer your questions and prepare briefs. Removing the label "
    "stops Autonoetic using a message at once, and it is deleted after 30 days unless you "
    "label it again. Autonoetic never sends, changes or deletes email. You can stop "
    "collection or disconnect at any time."
)
TASKS_CONSENT_VERSION = "1.0"
TASKS_CONSENT_TEXT = (
    "Autonoetic reads the tasks in the Google Tasks lists you select here: their titles, notes, "
    "due dates and whether each is done, to plan your work, mark a milestone you link to a task "
    "as done when you complete the task in Google Tasks, and notice when tasks are due. It "
    "never adds, changes or deletes a task. Lists you don't select are never read. You can "
    "stop collection or disconnect at any time."
)
# Scopes added to the Google connection one at a time (incremental consent), and the source
# type each serves.
INCREMENTAL_SCOPES = {
    DRIVE_FILE_SCOPE: "gdrive_file",
    GMAIL_READONLY_SCOPE: "gmail_mailbox",
    TASKS_READONLY_SCOPE: "gtasks_list",
    CONTACTS_READONLY_SCOPE: CONTACTS_SOURCE_TYPE,
}
_REFUSED = {
    DRIVE_FILE_SCOPE: "allow access to the Drive files you pick",
    GMAIL_READONLY_SCOPE: "allow Gmail read access for the labels you select",
    TASKS_READONLY_SCOPE: "allow read-only access to Google Tasks",
    CONTACTS_READONLY_SCOPE: "allow read-only access to Google Contacts",
}
CONTACTS_CONSENT_VERSION = "1.0"
CONTACTS_CONSENT_TEXT = (
    "Autonoetic reads your Google contacts' names, email addresses and organizations, and "
    "nothing else: no phone numbers, postal addresses, birthdays or notes. It uses them only to "
    "recognise the people in your email, calendar and documents, treating a contact as your "
    "own word that its names and addresses are one person. It never adds, changes or deletes "
    "a contact. You can stop collection or disconnect at any time."
)


def get_calendar_runtime(request: Request) -> CalendarRuntime:
    runtime: CalendarRuntime | None = request.app.state.calendar()
    if runtime is None:
        raise ProblemError(
            503, ErrorCode.SERVICE_UNAVAILABLE, "Google Calendar isn't set up on this server yet."
        )
    return runtime


RuntimeDep = Annotated[CalendarRuntime, Depends(get_calendar_runtime)]


# --- response models --------------------------------------------------------------------------


class SyncProgressOut(BaseModel):
    """How the current full read of the source is going (REQ-4.2-08): summed over the runs
    since it began. Items are stored at the end of each run."""

    initial_complete: bool
    since: datetime | None
    runs: int
    items_seen: int
    items_changed: int
    items_deleted: int
    items_stored: int


class SyncStatusOut(BaseModel):
    state: (
        str  # connected | syncing | up_to_date | delayed | reauth_required | error | disconnected
    )
    error_code: str | None
    last_success_at: datetime | None
    last_attempt_at: datetime | None
    next_sync_at: datetime | None
    events: int
    progress: SyncProgressOut | None = None
    # Items that couldn't be processed (REQ-4.2-12): retry or discard them through
    # /sources/{source_id}/failures.
    failed_items: int = 0


class CalendarOut(BaseModel):
    calendar_id: str
    display_name: str
    primary: bool
    access_role: str | None
    time_zone: str | None
    selected: bool
    source_id: UUID | None
    sync: SyncStatusOut | None


class ConsentTextOut(BaseModel):
    version: str
    text: str


class DriveFileOut(BaseModel):
    """A picked Drive file. ``status`` is the content: ``pending`` (not fetched yet),
    ``fetched``, ``too_large`` or ``unsupported``, with ``reason`` saying why."""

    source_id: UUID
    file_id: str
    name: str | None
    mime_type: str | None
    status: str
    reason: str | None
    trashed: bool
    # Trashed, deleted or no longer shared at Drive: kept, but not used until it comes back.
    deleted_at_provider: bool
    authority_tag: str  # authoritative | normal
    selected: bool  # still collected (connected, or waiting for reauthorization)
    retained_data: str  # usable | excluded | delete_requested | deleted
    versions: int
    sync: SyncStatusOut


class GmailLabelOut(BaseModel):
    label_id: str
    name: str
    type: str  # system | user
    selected: bool
    recommended: bool  # the dedicated "Autonoetic" label


class GmailOut(BaseModel):
    """Gmail on this Google connection. ``consent`` explains labels; show it before Google's
    consent screen and before labels are chosen."""

    granted: bool  # gmail.readonly is granted: labels can be chosen
    consent: ConsentTextOut
    labels: list[GmailLabelOut]  # the labels a user may select
    source_id: UUID | None
    collecting: bool  # selected labels are collected (connected, or waiting for reauthorization)
    retained_data: str | None  # usable | excluded | delete_requested | deleted
    attachments_enabled: bool
    messages: int  # messages in use
    excluded: int  # label removed: not used, deleted after 30 days unless labelled again
    capped: bool  # the last full sync stopped at the message cap
    sync: SyncStatusOut | None


class TaskListOut(BaseModel):
    """A Google Tasks list. ``selected``: its tasks are collected (connected, or waiting for
    reauthorization). ``gone``: Google no longer lists it, so it can't be selected again."""

    list_id: str
    title: str
    selected: bool
    gone: bool
    source_id: UUID | None
    retained_data: str | None  # usable | excluded | delete_requested | deleted
    open_tasks: int
    done_tasks: int
    sync: SyncStatusOut | None


class TasksOut(BaseModel):
    """Google Tasks on this Google connection. Show ``consent`` before lists are chosen; each
    selected list's per-purpose permissions are its source's (``/sources/{id}``)."""

    granted: bool  # tasks.readonly is granted: lists can be chosen
    consent: ConsentTextOut
    lists: list[TaskListOut]


class ContactsOut(BaseModel):
    """Google Contacts on this Google connection. Show ``consent`` before collecting starts;
    the source's per-purpose permissions are its own (``/sources/{id}``)."""

    granted: bool  # contacts.readonly is granted: collection can start
    consent: ConsentTextOut
    collecting: bool  # connected, or waiting for reauthorization
    source_id: UUID | None
    retained_data: str | None  # usable | excluded | delete_requested | deleted
    contacts: int  # contacts read and in use
    people: int  # people those contacts name
    sync: SyncStatusOut | None


class ConnectionOut(BaseModel):
    id: UUID
    provider: str
    display_email: str | None
    status: str
    oauth_mode: str
    reauth_by: datetime | None
    # Testing mode: from this moment the screen warns that access expires at ``reauth_by``.
    reauth_warn_from: datetime | None
    scopes: list[str]
    calendars: list[CalendarOut]
    # The consent recorded for each calendar the user selects: show exactly this text.
    selection_consent: ConsentTextOut
    drive_granted: bool  # drive.file is granted: the Picker can be offered
    drive_files: list[DriveFileOut]
    gmail: GmailOut
    tasks: TasksOut
    contacts: ContactsOut


class StartOut(BaseModel):
    authorization_url: str


class SelectCalendars(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # The full selection; an empty list stops collecting from every calendar.
    calendar_ids: Annotated[
        list[Annotated[str, Field(min_length=1, max_length=512)]], Field(max_length=50)
    ] = []


class DisconnectChoiceIn(StrEnum):
    STOP_COLLECTION = "stop_collection"
    STOP_AND_EXCLUDE = "stop_and_exclude"
    STOP_AND_DELETE = "stop_and_delete"


class DisconnectIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    choice: DisconnectChoiceIn = DisconnectChoiceIn.STOP_COLLECTION


class SyncRequested(BaseModel):
    requested: int


class EventOut(BaseModel):
    id: UUID
    source_id: UUID
    calendar: str
    title: str | None
    location: str | None
    status: str
    all_day: bool
    start_at: datetime | None
    end_at: datetime | None
    start_date: date | None
    end_date: date | None
    time_zone: str | None
    recurrence: list[str]
    recurring_event_id: str | None
    original_start_at: datetime | None
    original_start_date: date | None


# --- status -------------------------------------------------------------------------------------


def _sync_status(session: Session, account: ConnectedAccount, source: Source) -> SyncStatusOut:
    last = session.scalar(
        select(SyncJob)
        .where(SyncJob.source_id == source.id)
        .order_by(SyncJob.started_at.desc())
        .limit(1)
    )
    last_ok = session.scalar(
        select(func.max(SyncJob.finished_at)).where(
            SyncJob.source_id == source.id, SyncJob.status.in_(("succeeded", "partial"))
        )
    )
    schedule = session.get(SyncSchedule, source.id)
    events = (
        session.scalar(
            select(func.count())
            .select_from(CalendarEvent)
            .where(CalendarEvent.source_id == source.id)
        )
        if source.source_type == "gcal_calendar"
        else 0
    )
    code: str | None = None
    if account.status == "reauth_required" or source.connection_status == "reauth_required":
        state, code = "reauth_required", account.last_error_code
    elif source.connection_status in ("disconnected", "paused"):
        state = "disconnected"
    elif source.retrieval_blocked_reason == "permission_lost":
        state, code = "error", "permission_lost"
    elif last is None:
        state = "connected"
    elif last.status == "running":
        state = "syncing"
    elif last.status == "failed":
        state, code = "delayed", last.error_code
    elif last.status == "partial":
        state, code = "delayed", last.error_code or "partial"
    else:
        state = "up_to_date"
    active = state not in ("disconnected", "reauth_required", "error")
    progress = sync_progress(session, source.id)
    return SyncStatusOut(
        state=state,
        error_code=code,
        last_success_at=last_ok,
        last_attempt_at=last.started_at if last else None,
        next_sync_at=schedule.next_poll_at if schedule and active else None,
        events=events or 0,
        progress=SyncProgressOut(
            initial_complete=progress.initial_complete,
            since=progress.since,
            runs=progress.runs,
            items_seen=progress.items_seen,
            items_changed=progress.items_changed,
            items_deleted=progress.items_deleted,
            items_stored=progress.items_stored,
        ),
        failed_items=progress.failed_items,
    )


def _connection_out(session: Session, account: ConnectedAccount) -> ConnectionOut:
    candidates = session.scalars(
        select(CalendarCandidate)
        .where(CalendarCandidate.connected_account_id == account.id)
        .order_by(CalendarCandidate.is_primary.desc(), CalendarCandidate.display_name)
    ).all()
    sources = {
        s.provider_container_id: s
        for s in session.scalars(
            select(Source).where(
                Source.connected_account_id == account.id, Source.source_type == "gcal_calendar"
            )
        )
    }
    calendars = []
    for candidate in candidates:
        source = sources.get(candidate.provider_container_id)
        selected = source is not None and source.connection_status in (
            "connected",
            "reauth_required",
        )
        calendars.append(
            CalendarOut(
                calendar_id=candidate.provider_container_id,
                display_name=candidate.display_name,
                primary=candidate.is_primary,
                access_role=candidate.access_role,
                time_zone=candidate.time_zone,
                selected=selected,
                source_id=source.id if source else None,
                sync=_sync_status(session, account, source) if source else None,
            )
        )
    return ConnectionOut(
        id=account.id,
        provider=account.provider,
        display_email=account.display_email,
        status=account.status,
        oauth_mode=account.oauth_mode,
        reauth_by=account.reauth_by,
        reauth_warn_from=account.reauth_by - REAUTH_WARNING if account.reauth_by else None,
        scopes=list(account.scopes_granted),
        calendars=calendars,
        selection_consent=ConsentTextOut(
            version=CALENDAR_CONSENT_VERSION, text=CALENDAR_CONSENT_TEXT
        ),
        drive_granted=DRIVE_FILE_SCOPE in account.scopes_granted,
        drive_files=drive_files_out(session, account),
        gmail=gmail_out(session, account),
        tasks=tasks_out(session, account),
        contacts=contacts_out(session, account),
    )


def tasks_out(session: Session, account: ConnectedAccount) -> TasksOut:
    """The account's task lists, the selected ones first, then by title."""
    candidates = session.scalars(
        select(TaskListCandidate)
        .where(TaskListCandidate.connected_account_id == account.id)
        .order_by(TaskListCandidate.title, TaskListCandidate.provider_container_id)
    ).all()
    sources = {
        s.provider_container_id: s
        for s in session.scalars(
            select(Source).where(
                Source.connected_account_id == account.id, Source.source_type == "gtasks_list"
            )
        )
    }
    counts: dict[tuple[UUID | None, str], int] = {}
    if sources:
        for source_id, status, n in session.execute(
            select(TaskRow.source_id, TaskRow.status, func.count())
            .join(SourceItem, SourceItem.id == TaskRow.source_item_id)
            .where(
                TaskRow.source_id.in_([s.id for s in sources.values()]),
                SourceItem.status == "active",
            )
            .group_by(TaskRow.source_id, TaskRow.status)
        ):
            counts[(source_id, status)] = n
    lists = []
    for candidate in candidates:
        source = sources.get(candidate.provider_container_id)
        selected = source is not None and source.connection_status in (
            "connected",
            "reauth_required",
        )
        if candidate.gone and source is None:
            continue
        lists.append(
            TaskListOut(
                list_id=candidate.provider_container_id,
                title=candidate.title,
                selected=selected,
                gone=candidate.gone,
                source_id=source.id if source else None,
                retained_data=source.retained_data_policy if source else None,
                open_tasks=counts.get((source.id, "open"), 0) if source else 0,
                done_tasks=counts.get((source.id, "done"), 0) if source else 0,
                sync=_sync_status(session, account, source) if source else None,
            )
        )
    lists.sort(key=lambda entry: not entry.selected)  # stable: selected first, then by title
    return TasksOut(
        granted=TASKS_READONLY_SCOPE in account.scopes_granted,
        consent=ConsentTextOut(version=TASKS_CONSENT_VERSION, text=TASKS_CONSENT_TEXT),
        lists=lists,
    )


def contacts_source(session: Session, account: ConnectedAccount) -> Source | None:
    return session.scalar(
        select(Source).where(
            Source.connected_account_id == account.id,
            Source.source_type == CONTACTS_SOURCE_TYPE,
        )
    )


def contacts_out(session: Session, account: ConnectedAccount) -> ContactsOut:
    source = contacts_source(session, account)
    contacts = people = 0
    if source is not None:
        active = (
            select(SourceItem.id)
            .where(SourceItem.source_id == source.id, SourceItem.status == "active")
            .scalar_subquery()
        )
        contacts = int(
            session.scalar(
                select(func.count())
                .select_from(ContactRow)
                .where(ContactRow.source_item_id.in_(active))
            )
            or 0
        )
        people = int(
            session.scalar(
                select(
                    func.count(func.distinct(func.entity_canonical_id(EntityAlias.entity_id)))
                ).where(
                    EntityAlias.source_type == "contacts", EntityAlias.source_item_id.in_(active)
                )
            )
            or 0
        )
    return ContactsOut(
        granted=CONTACTS_READONLY_SCOPE in account.scopes_granted,
        consent=ConsentTextOut(version=CONTACTS_CONSENT_VERSION, text=CONTACTS_CONSENT_TEXT),
        collecting=source is not None
        and source.connection_status in ("connected", "reauth_required"),
        source_id=source.id if source else None,
        retained_data=source.retained_data_policy if source else None,
        contacts=contacts,
        people=people,
        sync=_sync_status(session, account, source) if source else None,
    )


def tasks_connector(
    runtime: CalendarRuntime, settings: Settings, access_token: str, clock: Clock
) -> GoogleTasksConnector:
    """A connector on a token in hand (the callback's): task lists only, never stored tokens."""
    http = ProviderHttp(
        runtime.http, StaticTokenSource(access_token), now=clock.now, sleep=runtime.sleep
    )
    return GoogleTasksConnector(http, GoogleTasksConfig(api_base=settings.google_tasks_api_base))


def gmail_out(session: Session, account: ConnectedAccount) -> GmailOut:
    labels = session.scalars(
        select(GmailLabel)
        .where(GmailLabel.account_id == account.id, GmailLabel.gone.is_(False))
        .order_by(GmailLabel.label_type.desc(), GmailLabel.name)  # user labels first
    ).all()
    mailbox = session.scalar(select(GmailMailbox).where(GmailMailbox.account_id == account.id))
    source = session.get(Source, mailbox.source_id) if mailbox is not None else None
    counts = {"active": 0, "excluded": 0}
    if source is not None:
        for status, n in session.execute(
            select(SourceItem.status, func.count())
            .join(GmailMessage, GmailMessage.source_item_id == SourceItem.id)
            .where(GmailMessage.source_id == source.id)
            .group_by(SourceItem.status)
        ):
            counts[status] = n
    selected = any(label.selected for label in labels)
    return GmailOut(
        granted=GMAIL_READONLY_SCOPE in account.scopes_granted,
        consent=ConsentTextOut(version=GMAIL_CONSENT_VERSION, text=GMAIL_CONSENT_TEXT),
        labels=[
            GmailLabelOut(
                label_id=label.label_id,
                name=label.name,
                type=label.label_type,
                selected=label.selected,
                recommended=GmailLabelInfo(
                    label.label_id, label.name, label.label_type
                ).recommended,
            )
            for label in labels
            if GmailLabelInfo(label.label_id, label.name, label.label_type).selectable
        ],
        source_id=source.id if source else None,
        collecting=selected
        and source is not None
        and source.connection_status in ("connected", "reauth_required"),
        retained_data=source.retained_data_policy if source else None,
        attachments_enabled=bool(mailbox and mailbox.attachments_enabled),
        messages=counts["active"],
        excluded=counts["excluded"],
        capped=bool(mailbox and mailbox.capped),
        sync=_sync_status(session, account, source) if source else None,
    )


def store_gmail_labels(
    session: Session, account: ConnectedAccount, labels: list[GmailLabelInfo], now: datetime
) -> None:
    """The account's labels as Gmail listed them. A label Gmail no longer lists is ``gone``
    (never asked for again); the user's selection is kept for when it comes back."""
    current = {
        row.label_id: row
        for row in session.scalars(select(GmailLabel).where(GmailLabel.account_id == account.id))
    }
    for info in labels:
        row = current.pop(info.label_id, None)
        if row is None:
            session.add(
                GmailLabel(
                    account_id=account.id,
                    label_id=info.label_id,
                    user_id=account.user_id,
                    name=info.name,
                    label_type=info.label_type,
                    selected=False,
                    selected_at=None,
                    listed_at=now,
                    gone=False,
                    updated_at=now,
                    row_version=1,
                )
            )
            continue
        row.listed_at = now
        if (row.name, row.label_type, row.gone) != (info.name, info.label_type, False):
            row.name, row.label_type, row.gone = info.name, info.label_type, False
            row.updated_at, row.row_version = now, row.row_version + 1
    for row in current.values():
        if not row.gone:
            row.gone, row.updated_at, row.row_version = True, now, row.row_version + 1


def gmail_connector(
    runtime: CalendarRuntime, settings: Settings, access_token: str, clock: Clock
) -> GmailConnector:
    """A connector on a token in hand (the callback's): labels only, never stored tokens."""
    http = ProviderHttp(
        runtime.http, StaticTokenSource(access_token), now=clock.now, sleep=runtime.sleep
    )
    return GmailConnector(http, GmailConfig(api_base=settings.google_gmail_api_base))


def drive_files_out(session: Session, account: ConnectedAccount) -> list[DriveFileOut]:
    """The account's picked Drive files, in the order they were picked."""
    rows = session.execute(
        select(Source, DriveFile)
        .join(DriveFile, DriveFile.source_id == Source.id)
        .where(Source.connected_account_id == account.id, Source.source_type == "gdrive_file")
        .order_by(DriveFile.picked_at, DriveFile.file_id)
    ).all()
    files = []
    for source, drive in rows:
        versions = session.scalar(
            select(func.count())
            .select_from(DocumentVersion)
            .join(SourceItem, SourceItem.id == DocumentVersion.source_item_id)
            .where(SourceItem.source_id == source.id)
        )
        gone = session.scalar(
            select(SourceItem.id)
            .where(SourceItem.source_id == source.id, SourceItem.status == "deleted_at_provider")
            .limit(1)
        )
        files.append(
            DriveFileOut(
                source_id=source.id,
                file_id=drive.file_id,
                name=drive.name,
                mime_type=drive.mime_type,
                status=drive.content_status,
                reason=drive.content_error,
                trashed=drive.trashed,
                deleted_at_provider=gone is not None,
                authority_tag=drive.authority_tag,
                selected=source.connection_status in ("connected", "reauth_required"),
                retained_data=source.retained_data_policy,
                versions=versions or 0,
                sync=_sync_status(session, account, source),
            )
        )
    return files


def _account(session: Session, account_id: UUID) -> ConnectedAccount:
    account = session.get(ConnectedAccount, account_id)  # RLS: another user's account is None
    if account is None or account.provider != "google":
        raise ProblemError(404, ErrorCode.NOT_FOUND)
    return account


@router.get("/connections")
def list_connections(ctx: ConsentedDep, engine: EngineDep) -> list[ConnectionOut]:
    with tenant_transaction(engine, ctx.user_id) as session:
        accounts = session.scalars(
            select(ConnectedAccount).order_by(ConnectedAccount.created_at)
        ).all()
        return [_connection_out(session, a) for a in accounts if a.provider == "google"]


@router.get("/connections/{account_id}")
def get_connection(account_id: UUID, ctx: ConsentedDep, engine: EngineDep) -> ConnectionOut:
    with tenant_transaction(engine, ctx.user_id) as session:
        return _connection_out(session, _account(session, account_id))


# --- connect, callback, reauthorize -----------------------------------------------------------


def _start(
    engine: EngineDep,
    ctx: AuthContext,
    runtime: CalendarRuntime,
    now: datetime,
    scopes: list[str] | None = None,
) -> StartOut:
    with tenant_transaction(engine, ctx.user_id) as session:
        redirect = begin_authorization(
            session,
            ctx,
            runtime.oauth,
            scopes or list(READ_SCOPES),
            keyring=runtime.keyring,
            now=now,
        )
        write_audit(
            session,
            at=now,
            actor=Actor.USER,
            action="connection.authorization_started",
            user_id=ctx.user_id,
            details={"provider": "google"},
        )
    return StartOut(authorization_url=redirect.url)


@router.post("/connections/google/start")
def start_google(
    ctx: ConsentedDep, engine: EngineDep, clock: ClockDep, runtime: RuntimeDep
) -> StartOut:
    return _start(engine, ctx, runtime, clock.now())


@router.post("/connections/{account_id}/reauthorize")
def reauthorize(
    account_id: UUID, request: Request, ctx: ConsentedDep, engine: EngineDep, clock: ClockDep
) -> StartOut:
    """Asks again for every scope the account had: after a lost grant (revoked, or the 7-day
    Testing-mode expiry) Google may not carry Drive or Gmail into the new grant on its own."""
    with tenant_transaction(engine, ctx.user_id) as session:
        account = _account(session, account_id)  # 404 for another user's, before anything else
        scopes = list(READ_SCOPES)
        scopes += [s for s in INCREMENTAL_SCOPES if s in account.scopes_granted]
    return _start(engine, ctx, get_calendar_runtime(request), clock.now(), scopes)


def _exchange(
    engine: EngineDep,
    ctx: AuthContext,
    runtime: CalendarRuntime,
    code: str,
    state: str,
    now: datetime,
) -> tuple[TokenSet, list[str]]:
    """Own transaction, so the authorization attempt stays consumed even if the exchange fails.
    Returns the tokens and the scopes the attempt asked for."""
    failure: ProblemError | None = None
    tokens: TokenSet | None = None
    requested: list[str] = []
    with tenant_transaction(engine, ctx.user_id) as session:
        requested = requested_scopes(session, state=state) or []
        try:
            tokens = complete_authorization(
                session,
                runtime.oauth,
                code=code,
                state=state,
                keyring=runtime.keyring,
                http=runtime.http,
                now=now,
            )
        except OAuthStateError as exc:
            failure = ProblemError(400, ErrorCode.VALIDATION_FAILED, str(exc))
        except AuthProviderError:
            failure = ProblemError(
                400,
                ErrorCode.VALIDATION_FAILED,
                "Google didn't accept the request. Try connecting again.",
            )
        except ProviderError:
            failure = ProblemError(
                503,
                ErrorCode.SERVICE_UNAVAILABLE,
                "Autonoetic can't reach Google right now. Try again in a few minutes.",
            )
    if failure is not None:
        raise failure
    if tokens is None:
        raise ProblemError(500, ErrorCode.INTERNAL_ERROR)
    return tokens, requested


def _has_read_access(scopes: tuple[str, ...]) -> bool:
    granted = set(scopes)
    return BROAD_READ_SCOPE in granted or set(READ_SCOPES) <= granted


SAME_SITE_MARK = "same_site"


def _same_site_bounce(request: Request) -> HTMLResponse:
    """A page that reloads the callback from our own site, once.

    The redirect from Google is a cross-site navigation, so the browser does not send the
    ``SameSite=Strict`` session cookie. A navigation started by this page is same-site, so the
    reload carries it. Nothing is done before the reload: the attempt is still bound to the
    signed-in user, because ``state`` is looked up under that user's own rows.
    """
    params = [(k, v) for k, v in request.query_params.multi_items() if k != SAME_SITE_MARK]
    target = html.escape("?" + urlencode([*params, (SAME_SITE_MARK, "1")]), quote=True)
    page = (
        '<!doctype html><html><head><meta charset="utf-8">'
        f'<meta http-equiv="refresh" content="0;url={target}">'
        "<title>Connecting Google</title></head>"
        f'<body><p>Finishing the connection… <a href="{target}">Continue</a></p></body></html>'
    )
    return HTMLResponse(
        page,
        headers={
            "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer",
            "Content-Security-Policy": "default-src 'none'",
        },
    )


@router.get("/connections/google/callback", response_model=None)
def google_callback(
    request: Request,
    engine: EngineDep,
    clock: ClockDep,
    settings: SettingsDep,
    runtime: RuntimeDep,
    code: Annotated[str | None, Query(max_length=2048)] = None,
    state: Annotated[str | None, Query(max_length=512)] = None,
    error: Annotated[str | None, Query(max_length=128)] = None,
    # Internal to the bounce, not part of the API contract.
    same_site: Annotated[str | None, Query(max_length=1, include_in_schema=False)] = None,
) -> ConnectionOut | Response:
    """Completes the flow. With ``connections_return_url`` set, the browser always goes back
    to the web app: ``?account_id=…`` on success, ``?error=<problem code>`` otherwise.

    Without the session cookie, the first arrival gets the same-site bounce page; after the
    bounce (``same_site=1``) a missing session is an ordinary sign-in failure."""
    if same_site is None and settings.session_cookie_name not in request.cookies:
        return _same_site_bounce(request)
    try:
        ctx = require_product_consent(
            require_auth(request, Response(), settings, clock, engine), engine
        )
        out = _complete_callback(ctx, engine, clock, settings, runtime, code, state, error)
    except ProblemError as exc:
        if not settings.connections_return_url:
            raise
        return RedirectResponse(
            f"{settings.connections_return_url}?error={exc.code.value}", status_code=303
        )
    if settings.connections_return_url:
        return RedirectResponse(
            f"{settings.connections_return_url}?account_id={out.id}", status_code=303
        )
    return out


def _complete_callback(
    ctx: ConsentedDep,
    engine: EngineDep,
    clock: ClockDep,
    settings: SettingsDep,
    runtime: RuntimeDep,
    code: str | None,
    state: str | None,
    error: str | None,
) -> ConnectionOut:
    if error is not None:
        raise ProblemError(
            400,
            ErrorCode.VALIDATION_FAILED,
            "Google didn't grant access. Connect again and allow access when Google asks.",
        )
    if not code or not state:
        raise ProblemError(
            400,
            ErrorCode.VALIDATION_FAILED,
            "The link back from Google was incomplete. Try connecting again.",
        )
    now = clock.now()
    tokens, requested = _exchange(engine, ctx, runtime, code, state, now)
    alone = requested[0] if len(requested) == 1 else None
    if alone in INCREMENTAL_SCOPES and alone not in tokens.scopes:
        # Drive, Gmail or Tasks was asked for on its own (incremental consent) but the user
        # unticked it. At a reconnect, unticking it keeps Calendar; its sources wait
        # (_restore_after_reauth).
        raise ProblemError(403, ErrorCode.PRECONDITION_FAILED, _REFUSED[alone])
    if not _has_read_access(tokens.scopes):
        # Granular consent: the user may untick a box. Without both reads nothing works.
        raise ProblemError(
            403, ErrorCode.PRECONDITION_FAILED, "allow access to your calendar list and events"
        )
    try:
        calendars = runtime.connector(
            StaticTokenSource(tokens.access_token), clock
        ).list_selectable_sources()
    except ProviderError as exc:
        raise ProblemError(
            503,
            ErrorCode.SERVICE_UNAVAILABLE,
            "Autonoetic couldn't get your calendars from Google. Try again in a few minutes.",
        ) from exc
    if not calendars:
        raise ProblemError(422, ErrorCode.VALIDATION_FAILED, "this Google account has no calendars")
    labels: list[GmailLabelInfo] | None = None
    if GMAIL_READONLY_SCOPE in tokens.scopes:
        try:
            labels = gmail_connector(runtime, settings, tokens.access_token, clock).list_labels()
        except ProviderError as exc:
            raise ProblemError(
                503,
                ErrorCode.SERVICE_UNAVAILABLE,
                "Autonoetic couldn't get your Gmail labels from Google. "
                "Try again in a few minutes.",
            ) from exc
    task_lists: list[TaskListInfo] | None = None
    if TASKS_READONLY_SCOPE in tokens.scopes:
        try:
            task_lists = tasks_connector(
                runtime, settings, tokens.access_token, clock
            ).list_task_lists()
        except ProviderError as exc:
            raise ProblemError(
                503,
                ErrorCode.SERVICE_UNAVAILABLE,
                "Autonoetic couldn't get your task lists from Google. Try again in a few minutes.",
            ) from exc
    identity = next((c for c in calendars if c.primary), calendars[0]).provider_container_id
    with tenant_transaction(engine, ctx.user_id) as session:
        account, reconnected = _upsert_account(
            session, ctx, settings.google_oauth_mode, identity, tokens, now
        )
        store_tokens(session, account.id, tokens, keyring=runtime.keyring, now=now)
        store_calendar_list(
            session, user_id=ctx.user_id, account_id=account.id, calendars=calendars, now=now
        )
        if labels is not None:
            store_gmail_labels(session, account, labels, now)
        if task_lists is not None:
            store_task_lists(
                session, user_id=ctx.user_id, account_id=account.id, lists=task_lists, now=now
            )
        _restore_after_reauth(session, ctx, account, now, granted=tokens.scopes)
        write_audit(
            session,
            at=now,
            actor=Actor.USER,
            action="connection.reauthorized" if reconnected else "connection.connected",
            user_id=ctx.user_id,
            target_type="connected_account",
            target_id=str(account.id),
            details={
                "provider": "google",
                "scopes": sorted(tokens.scopes),
                "calendars": len(calendars),
            },
        )
        return _connection_out(session, account)


def _upsert_account(
    session: Session,
    ctx: AuthContext,
    oauth_mode: str,
    identity: str,
    tokens: TokenSet,
    now: datetime,
) -> tuple[ConnectedAccount, bool]:
    account_hash = hashlib.sha256(f"google:{identity.strip().lower()}".encode()).hexdigest()
    reauth_by = tokens.refresh_expiry_hint or (
        now + TESTING_REFRESH_LIFETIME if oauth_mode == "testing" else None
    )
    account = session.scalar(
        select(ConnectedAccount).where(
            ConnectedAccount.provider == "google",
            ConnectedAccount.provider_account_hash == account_hash,
        )
    )
    if account is None:
        account = ConnectedAccount(
            id=uuid7(now),
            user_id=ctx.user_id,
            provider="google",
            provider_account_hash=account_hash,
            display_email=identity if "@" in identity else None,
            scopes_granted=sorted(tokens.scopes),
            status="connected",
            oauth_mode=oauth_mode,
            reauth_by=reauth_by,
            created_at=now,
            row_version=1,
        )
        session.add(account)
        session.flush()
        return account, False
    account.status, account.last_error_code = "connected", None
    account.scopes_granted, account.oauth_mode, account.reauth_by = (
        sorted(tokens.scopes),
        oauth_mode,
        reauth_by,
    )
    account.row_version += 1
    return account, True


def _restore_after_reauth(
    session: Session,
    ctx: AuthContext,
    account: ConnectedAccount,
    now: datetime,
    *,
    granted: tuple[str, ...],
) -> None:
    """Sources stopped by an expired grant resume from their stored cursor. Picked Drive files,
    the Gmail mailbox, task lists and contacts resume only if the new grant still covers their
    scope; otherwise they keep waiting (``reauth_required``) instead of failing as a permission
    loss."""
    missing = {kind for scope, kind in INCREMENTAL_SCOPES.items() if scope not in granted}
    for source in session.scalars(
        select(Source).where(
            Source.connected_account_id == account.id, Source.connection_status == "reauth_required"
        )
    ):
        if source.source_type in missing:
            continue
        source.connection_status = "connected"
        source.row_version += 1
        ensure_schedule(session, ctx.user_id, source.id, now)
        request_sync(session, ctx.user_id, source.id, "poll", now)
    if missing:
        # Sources that never noticed the lost grant would fail as a permission loss on their
        # next poll; they wait for the consent instead.
        for source in session.scalars(
            select(Source).where(
                Source.connected_account_id == account.id,
                Source.source_type.in_(missing),
                Source.connection_status == "connected",
            )
        ):
            source.connection_status = "reauth_required"
            source.row_version += 1


# --- selection, manual sync, disconnect --------------------------------------------------------


@router.put("/connections/{account_id}/calendars")
def select_calendars(
    account_id: UUID, body: SelectCalendars, ctx: ConsentedDep, engine: EngineDep, clock: ClockDep
) -> ConnectionOut:
    now = clock.now()
    wanted = list(dict.fromkeys(body.calendar_ids))
    with tenant_transaction(engine, ctx.user_id) as session:
        account = _account(session, account_id)
        if account.status != "connected":
            raise ProblemError(409, ErrorCode.REAUTH_REQUIRED, "reconnect the Google account first")
        listed = set(
            session.scalars(
                select(CalendarCandidate.provider_container_id).where(
                    CalendarCandidate.connected_account_id == account.id
                )
            )
        )
        unknown = [c for c in wanted if c not in listed]
        if unknown:
            raise ProblemError(
                422,
                ErrorCode.VALIDATION_FAILED,
                "That calendar isn't in this Google account. Reload the page and choose again.",
            )
        names = {
            c.provider_container_id: c.display_name
            for c in session.scalars(
                select(CalendarCandidate).where(
                    CalendarCandidate.connected_account_id == account.id
                )
            )
        }
        sources = {
            s.provider_container_id: s
            for s in session.scalars(select(Source).where(Source.source_type == "gcal_calendar"))
        }
        started: list[str] = []
        for calendar_id in wanted:
            source = sources.get(calendar_id)
            if source is None:
                source = _new_source(account, ctx, calendar_id, names[calendar_id], now)
                session.add(source)
                session.flush()
            elif source.connection_status in ("connected", "reauth_required"):
                continue
            else:
                if source.retained_data_policy == "delete_requested":
                    if source_deletion_pending(session, source.id):
                        raise ProblemError(
                            409, ErrorCode.CONFLICT, "that calendar is still being deleted"
                        )
                    # Stop and Delete removed its events: collect it again from the start.
                    source.retained_data_policy, source.retrieval_blocked_reason = "usable", "none"
                    cursor = session.get(SyncCursor, source.id)
                    if cursor is not None:
                        cursor.value, cursor.full_sync_required = None, True
                source.connection_status = "connected"
                source.connected_account_id = account.id
                source.collection_started_at, source.collection_stopped_at = now, None
                source.row_version += 1
            grant_consent(
                session,
                ctx,
                consent_type=f"source:{source.id}",
                version=CALENDAR_CONSENT_VERSION,
                consent_text=CALENDAR_CONSENT_TEXT,
                at=now,
            )
            ensure_schedule(session, ctx.user_id, source.id, now)
            request_sync(session, ctx.user_id, source.id, "initial", now)
            started.append(str(source.id))
        stopped: list[str] = []
        for calendar_id, source in sources.items():
            if (
                calendar_id not in wanted
                and source.connected_account_id == account.id
                and source.connection_status == "connected"
            ):
                source.connection_status = "disconnected"  # stop collection; data kept usable
                source.collection_stopped_at = now
                source.row_version += 1
                stopped.append(str(source.id))
        write_audit(
            session,
            at=now,
            actor=Actor.USER,
            action="connection.calendars_selected",
            user_id=ctx.user_id,
            target_type="connected_account",
            target_id=str(account.id),
            details={"started": started, "stopped": stopped},
        )
        return _connection_out(session, account)


def _new_source(
    account: ConnectedAccount, ctx: AuthContext, calendar_id: str, name: str, now: datetime
) -> Source:
    return Source(
        id=uuid7(now),
        user_id=ctx.user_id,
        connected_account_id=account.id,
        source_type="gcal_calendar",
        provider_container_id=calendar_id,
        display_name=name[:200],
        connection_status="connected",
        retained_data_policy="usable",
        retrieval_blocked_reason="none",
        collection_started_at=now,
        default_authority="system_of_record",  # event times; descriptions are informal text
        default_reliability=0.9,
        default_sensitivity="personal",
        created_at=now,
        row_version=1,
    )


@router.post("/connections/{account_id}/sync", status_code=202)
def sync_now(
    account_id: UUID, ctx: ConsentedDep, engine: EngineDep, clock: ClockDep
) -> SyncRequested:
    now = clock.now()
    with tenant_transaction(engine, ctx.user_id) as session:
        account = _account(session, account_id)
        if account.status != "connected":
            raise ProblemError(409, ErrorCode.REAUTH_REQUIRED, "reconnect the Google account first")
        sources = session.scalars(
            select(Source).where(
                Source.connected_account_id == account.id, Source.connection_status == "connected"
            )
        ).all()
        for source in sources:
            request_sync(session, ctx.user_id, source.id, "manual", now)
        return SyncRequested(requested=len(sources))


@router.post("/connections/{account_id}/disconnect")
def disconnect(
    account_id: UUID,
    ctx: ConsentedDep,
    engine: EngineDep,
    clock: ClockDep,
    body: DisconnectIn | None = None,
) -> ConnectionOut:
    choice = (body or DisconnectIn()).choice
    now = clock.now()
    with tenant_transaction(engine, ctx.user_id) as session:
        account = _account(session, account_id)
        account.status = "disconnected"
        account.row_version += 1
        for source in session.scalars(
            select(Source).where(Source.connected_account_id == account.id)
        ):
            source.connection_status = "disconnected"
            source.collection_stopped_at = source.collection_stopped_at or now
            if choice is DisconnectChoiceIn.STOP_AND_EXCLUDE:
                source.retained_data_policy = "excluded"
                source.retrieval_blocked_reason = "excluded"
                forget_stored_responses(session, ctx.user_id)
            elif choice is DisconnectChoiceIn.STOP_AND_DELETE:
                # Every source of the Google account (REQ-4.2-14): blocked now, each deleted by
                # one source request through the deletion coordinator (E12).
                queue_source_deletion(session, ctx.user_id, source, now=now)
            source.row_version += 1
        request_revoke(session, ctx.user_id, account.id, now)
        write_audit(
            session,
            at=now,
            actor=Actor.USER,
            action="connection.disconnected",
            user_id=ctx.user_id,
            target_type="connected_account",
            target_id=str(account.id),
            details={"provider": "google", "choice": choice.value},
        )
        return _connection_out(session, account)


# --- events ---------------------------------------------------------------------------------------


@router.get("/calendar/events")
def list_events(
    ctx: ConsentedDep,
    engine: EngineDep,
    clock: ClockDep,
    start: AwareDatetime | None = None,
    end: AwareDatetime | None = None,
    purpose: SourcePurpose = SourcePurpose.CHAT,
) -> list[EventOut]:
    """Events of eligible calendars overlapping ``[start, end)`` (default: the next 7 days).

    Recurring masters are listed once with their RRULE (occurrences are not expanded), and
    exceptions are listed by their new or original time, so a moved or cancelled occurrence
    shows up next to its series.
    """
    start = start or clock.now()
    end = end or start + timedelta(days=7)
    if end <= start or end - start > MAX_EVENT_RANGE:
        raise ProblemError(422, ErrorCode.VALIDATION_FAILED, "Choose a range of 1 to 92 days.")
    first_day, last_day = start.date(), end.date()
    e = CalendarEvent
    overlaps = or_(
        and_(e.start_at < end, func.coalesce(e.end_at, e.start_at) > start),
        and_(e.all_day, e.start_date <= last_day, e.end_date > first_day),
        and_(e.original_start_at >= start, e.original_start_at < end),
        and_(e.original_start_date >= first_day, e.original_start_date <= last_day),
        and_(
            func.cardinality(e.recurrence) > 0,
            or_(e.start_at < end, e.start_date <= last_day),
        ),
    )
    with tenant_transaction(engine, ctx.user_id) as session:
        rows = session.execute(
            select(e, Source.display_name)
            .join(Source, Source.id == e.source_id)
            .where(overlaps, func.calendar_event_eligible(e.id, purpose.value))
            .order_by(func.coalesce(e.start_at, e.original_start_at), e.start_date, e.id)
            .limit(500)
        ).all()
        return [
            EventOut(
                id=ev.id,
                source_id=ev.source_id,
                calendar=name,
                title=ev.title,
                location=ev.location,
                status=ev.status,
                all_day=ev.all_day,
                start_at=ev.start_at,
                end_at=ev.end_at,
                start_date=ev.start_date,
                end_date=ev.end_date,
                time_zone=ev.time_zone,
                recurrence=list(ev.recurrence),
                recurring_event_id=ev.recurring_event_id,
                original_start_at=ev.original_start_at,
                original_start_date=ev.original_start_date,
            )
            for ev, name in rows
        ]
