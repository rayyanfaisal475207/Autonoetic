"""The user's own activity history (SEC-11): ``GET /api/v1/audit-events``.

A cursor-paged list, newest first, of the signed-in user's audit rows whose action is
user-visible (``policy/audit_events.py``), each with a plain-language label. Security records
(sign-ins, sessions, lockouts, refused requests) and the rows' details and ``ip_hash`` are never
returned. Account management, so it works while the product terms are withdrawn.
"""

from datetime import datetime
from typing import Annotated, Literal

from autonoetic_contracts.errors import ErrorCode
from fastapi import APIRouter, Query
from pydantic import BaseModel
from sqlalchemy import text

from autonoetic.api.deps import AuthDep, EngineDep
from autonoetic.api.errors import ProblemError
from autonoetic.db.engine import tenant_transaction
from autonoetic.policy.audit_events import USER_VISIBLE

router = APIRouter(prefix="/api/v1")

_EVENTS = text(
    "SELECT seq, actor, action, target_type, target_id, created_at"
    " FROM user_audit_events(CAST(:actions AS text[]), :before, :limit)"
)


class AuditEventOut(BaseModel):
    id: str  # the row's sequence number: also the cursor for the next page
    action: str
    label: str
    actor: Literal["you", "autonoetic"]  # the user, or the system acting for them
    target_type: str | None
    target_id: str | None
    at: datetime


class AuditEventPage(BaseModel):
    items: list[AuditEventOut]
    next_cursor: str | None


@router.get("/audit-events")
def list_audit_events(
    ctx: AuthDep,
    engine: EngineDep,
    cursor: Annotated[str | None, Query(max_length=20, pattern=r"^[0-9]+$")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> AuditEventPage:
    """What the user did, and what Autonoetic did for them, newest first."""
    before = int(cursor) if cursor is not None else None
    if before is not None and before <= 0:
        raise ProblemError(
            422,
            ErrorCode.VALIDATION_FAILED,
            "This list changed while you were viewing it. Reload the page.",
        )
    with tenant_transaction(engine, ctx.user_id) as session:
        rows = session.execute(
            _EVENTS, {"actions": sorted(USER_VISIBLE), "before": before, "limit": limit + 1}
        ).all()
    page = rows[:limit]
    items = [
        AuditEventOut(
            id=str(r.seq),
            action=r.action,
            label=USER_VISIBLE[r.action],
            actor="you" if r.actor == "user" else "autonoetic",
            target_type=r.target_type,
            target_id=r.target_id,
            at=r.created_at,
        )
        for r in page
    ]
    more = len(rows) > limit
    return AuditEventPage(items=items, next_cursor=items[-1].id if more and items else None)
