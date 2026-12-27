"""Google Tasks on the Google connection, and canonical tasks (MVP3 M3-02, SRS 4.6).

Tasks adds ``tasks.readonly`` to the user's Google connection by incremental consent, so
Calendar, Drive, Gmail and Tasks share one grant and one token
(docs/connectors/google-tasks-checklist.md):

* ``POST /connections/google_tasks/start`` returns the Google consent URL asking for
  ``tasks.readonly`` only. The callback is the Google one (``routes_connections``): it refuses
  a grant where the user unticked Tasks, and stores the account's task lists.
* ``GET /connections/google_tasks/lists`` is the Tasks part of the connection: the consent
  text, the lists and each selected list's counts and sync status.
* ``PUT /connections/google_tasks/lists`` sets the selection. Each selected list becomes a
  ``gtasks_list`` source with its source consent, a sync schedule and its own updated-time
  cursor, and its first sync is requested at once; nothing is preselected (REQ-4.2-02). A list
  left out stops being collected; what was read stays usable (the MVP 1 default). Each source's
  per-purpose permissions (chat, proactive, planning, actions, research_export; REQ-4.2-03) are
  set with ``/sources/{id}/permissions/{purpose}``.
* ``POST /connections/google_tasks/disconnect`` stops every list with one of the three
  choices (stop collection, stop and exclude, stop and delete through the deletion
  coordinator). The Google grant is shared, so the token stays.
* ``GET /tasks`` and ``GET /tasks/{id}`` return canonical tasks (the ``Task`` contract) that
  are eligible for the purpose asked (default ``planning``); ``PUT /tasks/{id}/link`` ties a
  task to a goal or milestone. A task linked while already done at Google finishes its
  milestone as provider-verified at once, from what the last sync read.

These routes never read stored tokens and never call Google.
"""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from autonoetic_contracts.enums import SourcePurpose
from autonoetic_contracts.errors import ErrorCode
from autonoetic_contracts.goals import Task, TaskStatus
from autonoetic_contracts.ids import uuid7
from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from autonoetic.api.deps import ClockDep, ConsentedDep, EngineDep
from autonoetic.api.errors import ProblemError
from autonoetic.api.idempotency import IdempotentDep
from autonoetic.api.routes_connections import (
    TASKS_CONSENT_TEXT,
    TASKS_CONSENT_VERSION,
    DisconnectChoiceIn,
    RuntimeDep,
    StartOut,
    TasksOut,
    tasks_out,
)
from autonoetic.api.routes_drive import _google_account, _require_connected
from autonoetic.calendar.schedule import ensure_schedule, request_sync
from autonoetic.connectors.google_tasks.connector import (
    CURSOR_TYPE,
    SOURCE_TYPE,
    TASKS_READONLY_SCOPE,
)
from autonoetic.connectors.sdk.oauth import begin_authorization
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import (
    ConnectedAccount,
    Source,
    SourceItem,
    SyncCursor,
    TaskListCandidate,
    TaskRow,
)
from autonoetic.db.stored_responses import forget_stored_responses
from autonoetic.deletion.service import request_document_deletion
from autonoetic.policy.audit import Actor, write_audit
from autonoetic.policy.consent import grant_consent
from autonoetic.policy.context import AuthContext
from autonoetic.tasks.hooks import verify_milestone
from autonoetic.tasks.store import TaskLinkError, link, to_contract

router = APIRouter(prefix="/api/v1")

MAX_LISTS = 50
ListId = Annotated[str, Field(min_length=1, max_length=256)]


class TasksStartIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    account_id: UUID | None = None  # needed only when the user has two Google accounts


class TasksAccountOut(TasksOut):
    account_id: UUID


class SelectTaskLists(BaseModel):
    model_config = ConfigDict(extra="forbid")

    account_id: UUID | None = None
    # The full selection; an empty list stops collecting from every list.
    list_ids: Annotated[list[ListId], Field(max_length=MAX_LISTS)]


class TasksDisconnectIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    account_id: UUID | None = None
    choice: DisconnectChoiceIn = DisconnectChoiceIn.STOP_COLLECTION


class TaskLinkIn(BaseModel):
    """Both left out (or null) unlinks the task. A milestone brings its goal."""

    model_config = ConfigDict(extra="forbid")

    goal_id: UUID | None = None
    milestone_id: UUID | None = None


def _account_out(session: Session, account: ConnectedAccount) -> TasksAccountOut:
    return TasksAccountOut(account_id=account.id, **tasks_out(session, account).model_dump())


def _list_sources(session: Session, account: ConnectedAccount) -> dict[str, Source]:
    return {
        s.provider_container_id: s
        for s in session.scalars(
            select(Source).where(
                Source.connected_account_id == account.id, Source.source_type == SOURCE_TYPE
            )
        )
    }


# --- consent -------------------------------------------------------------------------------------


@router.post("/connections/google_tasks/start", dependencies=[IdempotentDep])
def start_tasks(
    ctx: ConsentedDep,
    engine: EngineDep,
    clock: ClockDep,
    runtime: RuntimeDep,
    body: TasksStartIn | None = None,
) -> StartOut:
    now = clock.now()
    with tenant_transaction(engine, ctx.user_id) as session:
        account = _google_account(session, (body or TasksStartIn()).account_id)
        _require_connected(account)
        redirect = begin_authorization(
            session, ctx, runtime.oauth, [TASKS_READONLY_SCOPE], keyring=runtime.keyring, now=now
        )
        write_audit(
            session,
            at=now,
            actor=Actor.USER,
            action="connection.authorization_started",
            user_id=ctx.user_id,
            target_type="connected_account",
            target_id=str(account.id),
            details={"provider": "google", "added": "google_tasks"},
        )
    return StartOut(authorization_url=redirect.url)


# --- lists ---------------------------------------------------------------------------------------


@router.get("/connections/google_tasks/lists")
def get_task_lists(
    ctx: ConsentedDep, engine: EngineDep, account_id: UUID | None = None
) -> TasksAccountOut:
    with tenant_transaction(engine, ctx.user_id) as session:
        return _account_out(session, _google_account(session, account_id))


@router.put("/connections/google_tasks/lists", dependencies=[IdempotentDep])
def select_task_lists(
    body: SelectTaskLists, ctx: ConsentedDep, engine: EngineDep, clock: ClockDep
) -> TasksAccountOut:
    now = clock.now()
    wanted = list(dict.fromkeys(body.list_ids))
    with tenant_transaction(engine, ctx.user_id) as session:
        account = _google_account(session, body.account_id)
        _require_connected(account)
        if TASKS_READONLY_SCOPE not in account.scopes_granted:
            raise ProblemError(
                403,
                ErrorCode.PRECONDITION_FAILED,
                "allow Google Tasks access before choosing lists",
            )
        candidates = {
            c.provider_container_id: c
            for c in session.scalars(
                select(TaskListCandidate).where(
                    TaskListCandidate.connected_account_id == account.id
                )
            )
        }
        for list_id in wanted:
            candidate = candidates.get(list_id)
            if candidate is None or candidate.gone:
                raise ProblemError(
                    422, ErrorCode.VALIDATION_FAILED, f"task list {list_id} can't be selected"
                )
        sources = _list_sources(session, account)
        started: list[str] = []
        for list_id in wanted:
            source = sources.get(list_id)
            if source is not None and source.connection_status in ("connected", "reauth_required"):
                continue
            if source is not None and _deletion_pending(session, source):
                raise ProblemError(
                    409, ErrorCode.CONFLICT, "this list is still being deleted; try again soon"
                )
            if source is None:
                source = _new_source(session, account, ctx, list_id, candidates[list_id].title, now)
            else:
                _collect_again(session, source, ctx.user_id, now)
            grant_consent(
                session,
                ctx,
                consent_type=f"source:{source.id}",
                version=TASKS_CONSENT_VERSION,
                consent_text=TASKS_CONSENT_TEXT,
                at=now,
            )
            ensure_schedule(session, ctx.user_id, source.id, now)
            request_sync(session, ctx.user_id, source.id, "initial", now)
            started.append(str(source.id))
        stopped: list[str] = []
        for list_id, source in sources.items():
            if list_id not in wanted and source.connection_status == "connected":
                source.connection_status = "disconnected"  # stop collection; data kept usable
                source.collection_stopped_at = now
                source.row_version += 1
                stopped.append(str(source.id))
        write_audit(
            session,
            at=now,
            actor=Actor.USER,
            action="connection.task_lists_selected",
            user_id=ctx.user_id,
            target_type="connected_account",
            target_id=str(account.id),
            details={"started": started, "stopped": stopped},
        )
        return _account_out(session, account)


def _new_source(
    session: Session,
    account: ConnectedAccount,
    ctx: AuthContext,
    list_id: str,
    title: str,
    now: datetime,
) -> Source:
    source = Source(
        id=uuid7(now),
        user_id=ctx.user_id,
        connected_account_id=account.id,
        source_type=SOURCE_TYPE,
        provider_container_id=list_id,
        display_name=title[:200],
        connection_status="connected",
        retained_data_policy="usable",
        retrieval_blocked_reason="none",
        collection_started_at=now,
        # The user's own list: Google is the record of each task's state.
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
    """A list collected again after any stop: listed afresh from a full sync."""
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
        cursor.cursor_type, cursor.full_sync_required = CURSOR_TYPE, True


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


@router.post("/connections/google_tasks/disconnect", dependencies=[IdempotentDep])
def disconnect_tasks(
    ctx: ConsentedDep,
    engine: EngineDep,
    clock: ClockDep,
    body: TasksDisconnectIn | None = None,
) -> TasksAccountOut:
    request = body or TasksDisconnectIn()
    choice, now = request.choice, clock.now()
    doomed: list[UUID] = []
    with tenant_transaction(engine, ctx.user_id) as session:
        account = _google_account(session, request.account_id)
        sources = list(_list_sources(session, account).values())
        if not sources:
            raise ProblemError(
                404, ErrorCode.NOT_FOUND, "Google Tasks isn't collected for this account"
            )
        for source in sources:
            source.connection_status = "disconnected"
            source.collection_stopped_at = source.collection_stopped_at or now
            if choice is DisconnectChoiceIn.STOP_AND_EXCLUDE:
                source.retained_data_policy = "excluded"
                source.retrieval_blocked_reason = "excluded"
            elif choice is DisconnectChoiceIn.STOP_AND_DELETE:
                source.retained_data_policy = "delete_requested"
                source.retrieval_blocked_reason = "deleting"
                doomed += list(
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
            action="connection.google_tasks_disconnected",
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
        return _account_out(session, _google_account(session, account.id))


# --- canonical tasks -----------------------------------------------------------------------------


@router.get("/tasks")
def list_tasks(
    ctx: ConsentedDep,
    engine: EngineDep,
    purpose: SourcePurpose = SourcePurpose.PLANNING,
    status: TaskStatus | None = None,
    goal_id: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 100,
) -> list[Task]:
    """Tasks usable for ``purpose`` now (REQ-4.2-04: eligibility is computed here, never by
    the client), open ones first by due date. A task of a list denied for the purpose, excluded
    or deleted at Google is left out."""
    with tenant_transaction(engine, ctx.user_id) as session:
        query = select(TaskRow).where(func.task_eligible(TaskRow.id, purpose.value))
        if status is not None:
            query = query.where(TaskRow.status == status.value)
        if goal_id is not None:
            query = query.where(TaskRow.goal_id == goal_id)
        rows = session.scalars(
            query.order_by(
                (TaskRow.status != TaskStatus.OPEN.value),
                func.coalesce(TaskRow.due_date, func.date(TaskRow.due_at)).asc().nulls_last(),
                TaskRow.position,
                TaskRow.id,
            ).limit(limit)
        ).all()
        return [to_contract(row) for row in rows]


def _task(session: Session, task_id: UUID, purpose: SourcePurpose) -> TaskRow:
    row = session.get(TaskRow, task_id)  # RLS: another user's task is None
    if row is None or not session.scalar(select(func.task_eligible(row.id, purpose.value))):
        raise ProblemError(404, ErrorCode.NOT_FOUND)
    return row


@router.get("/tasks/{task_id}")
def get_task(
    task_id: UUID,
    ctx: ConsentedDep,
    engine: EngineDep,
    purpose: SourcePurpose = SourcePurpose.PLANNING,
) -> Task:
    with tenant_transaction(engine, ctx.user_id) as session:
        return to_contract(_task(session, task_id, purpose))


@router.put("/tasks/{task_id}/link", dependencies=[IdempotentDep])
def link_task(
    task_id: UUID, body: TaskLinkIn, ctx: ConsentedDep, engine: EngineDep, clock: ClockDep
) -> Task:
    now = clock.now()
    with tenant_transaction(engine, ctx.user_id) as session:
        row = _task(session, task_id, SourcePurpose.PLANNING)
        try:
            changed = link(
                session, row, goal_id=body.goal_id, milestone_id=body.milestone_id, now=now
            )
        except TaskLinkError as exc:
            status = 404 if exc.code == "not_found" else 422
            code = ErrorCode.NOT_FOUND if status == 404 else ErrorCode.VALIDATION_FAILED
            raise ProblemError(status, code, str(exc)) from exc
        if changed and row.status == TaskStatus.DONE.value:
            verify_milestone(session, row, now)
        if changed:
            write_audit(
                session,
                at=now,
                actor=Actor.USER,
                action="task.linked",
                user_id=ctx.user_id,
                target_type="task",
                target_id=str(row.id),
                details={
                    "goal_id": str(row.goal_id) if row.goal_id else None,
                    "milestone_id": str(row.milestone_id) if row.milestone_id else None,
                },
            )
        return to_contract(row)
