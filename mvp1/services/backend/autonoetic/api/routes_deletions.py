"""Deletion status: what was removed, what is left (E12 residue) and when it was verified.

Also, REQ-4.21-01: ``POST /sources/{source_id}/deletion`` deletes a source's data (every item
in it, through the deletion coordinator), and ``POST /deletions/{id}/retry`` queues an
unfinished item or source request again. Like the status, both work while product consent is
withdrawn: deleting never depends on anything else (Spec §14.7).
"""

from datetime import datetime
from typing import Any
from uuid import UUID

from autonoetic_contracts.errors import ErrorCode
from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import select

from autonoetic.api.deps import AuthDep, ClockDep, EngineDep
from autonoetic.api.errors import ProblemError
from autonoetic.api.idempotency import IdempotentDep
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import DeletionRequest, DeletionTask
from autonoetic.deletion.service import (
    DeletionNotRetryableError,
    DeletionTargetNotFoundError,
    request_source_deletion,
    retry_deletion,
)

router = APIRouter(prefix="/api/v1")


class DeletionTaskOut(BaseModel):
    store: str
    status: str
    removed: int
    attempts: int
    verified: bool


class DeletionOut(BaseModel):
    id: UUID
    scope: str
    target: str
    status: str
    requested_at: datetime
    verified_at: datetime | None
    residue: dict[str, int]
    tasks: list[DeletionTaskOut]
    # A source request's item requests carry it as ``parent_id``; a source request counts
    # its items and how many are verified deleted.
    parent_id: UUID | None = None
    items: int | None = None
    items_completed: int | None = None
    # The user may ask for an unfinished item or source request again (REQ-4.21-01).
    retryable: bool = False


def _out(request: DeletionRequest, tasks: list[DeletionTask]) -> DeletionOut:
    report: dict[str, Any] = request.report or {}
    return DeletionOut(
        id=request.id,
        scope=request.scope,
        target=request.target,
        status=request.status,
        requested_at=request.requested_at,
        verified_at=request.verified_at,
        residue={k: int(v) for k, v in report.get("residue", {}).items()},
        parent_id=UUID(report["parent"]) if report.get("parent") else None,
        items=len(report.get("children", [])) if request.scope == "source" else None,
        items_completed=(
            int(report.get("items_completed", 0)) if request.scope == "source" else None
        ),
        retryable=request.scope in ("item", "source") and request.status != "completed",
        tasks=[
            DeletionTaskOut(
                store=t.store,
                status=t.status,
                removed=t.removed,
                attempts=t.attempts,
                verified=t.verified,
            )
            for t in sorted(tasks, key=lambda t: t.store)
        ],
    )


# Deletion status is available even while product consent is withdrawn (Spec §14.7:
# deletion must never depend on anything else).
@router.get("/deletions")
def list_deletions(ctx: AuthDep, engine: EngineDep) -> list[DeletionOut]:
    with tenant_transaction(engine, ctx.user_id) as session:
        requests = session.scalars(
            select(DeletionRequest).order_by(DeletionRequest.requested_at.desc())
        ).all()
        tasks = session.scalars(select(DeletionTask)).all()
        return [_out(r, [t for t in tasks if t.request_id == r.id]) for r in requests]


@router.get("/deletions/{request_id}")
def get_deletion(request_id: UUID, ctx: AuthDep, engine: EngineDep) -> DeletionOut:
    with tenant_transaction(engine, ctx.user_id) as session:
        request = session.get(DeletionRequest, request_id)
        if request is None:
            raise ProblemError(404, ErrorCode.NOT_FOUND)
        tasks = list(
            session.scalars(select(DeletionTask).where(DeletionTask.request_id == request_id))
        )
        return _out(request, tasks)


@router.post("/sources/{source_id}/deletion", status_code=202, dependencies=[IdempotentDep])
def delete_source_data(
    source_id: UUID, ctx: AuthDep, engine: EngineDep, clock: ClockDep
) -> DeletionOut:
    """Delete this source's data (REQ-4.21-01): collection stops and the source and its items
    are blocked at once; one source request deletes every item, verified store by store."""
    try:
        request_id = request_source_deletion(engine, ctx, source_id, now=clock.now())
    except DeletionTargetNotFoundError as exc:
        raise ProblemError(404, ErrorCode.NOT_FOUND) from exc
    return get_deletion(request_id, ctx, engine)


@router.post("/deletions/{request_id}/retry", status_code=202, dependencies=[IdempotentDep])
def retry_deletion_request(
    request_id: UUID, ctx: AuthDep, engine: EngineDep, clock: ClockDep
) -> DeletionOut:
    """Queue an unfinished item or source request again (an item request of a source request
    is retried through it). 409 for a completed request or another scope."""
    try:
        retry_deletion(engine, ctx, request_id, now=clock.now())
    except DeletionTargetNotFoundError as exc:
        raise ProblemError(404, ErrorCode.NOT_FOUND) from exc
    except DeletionNotRetryableError as exc:
        raise ProblemError(
            409, ErrorCode.CONFLICT, "only an unfinished item or source deletion can be retried"
        ) from exc
    return get_deletion(request_id, ctx, engine)
