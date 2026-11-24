"""Deletion status: what was removed, what is left (E12 residue) and when it was verified."""

from datetime import datetime
from typing import Any
from uuid import UUID

from autonoetic_contracts.errors import ErrorCode
from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import select

from autonoetic.api.deps import AuthDep, EngineDep
from autonoetic.api.errors import ProblemError
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import DeletionRequest, DeletionTask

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
