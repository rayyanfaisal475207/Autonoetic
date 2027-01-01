"""Items a source couldn't process (REQ-4.2-12): list them, retry them or discard them.

The connection card shows the count (``sync.failed_items``); these routes replace the triage
runbook's SQL.
"""

from datetime import datetime
from uuid import UUID

from autonoetic_contracts.errors import ErrorCode
from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy.orm import Session

from autonoetic.api.deps import ClockDep, ConsentedDep, EngineDep
from autonoetic.api.errors import ProblemError
from autonoetic.api.idempotency import IdempotentDep
from autonoetic.connectors.sdk.failures import (
    SourceNotCollectingError,
    list_failures,
    resolve_failures,
)
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import Source

router = APIRouter(prefix="/api/v1", tags=["connections"])


class SyncFailureOut(BaseModel):
    id: UUID
    provider_item_id: str | None  # None: the whole run failed, not one item
    error_class: str  # retryable | non_retryable | auth | rate_limited | malformed
    error_code: str | None
    attempts: int
    dead_lettered_at: datetime | None


class SyncFailuresOut(BaseModel):
    source_id: UUID
    failures: list[SyncFailureOut]


class ResolveFailuresIn(BaseModel):
    # Omitted: every unresolved failure of the source.
    failure_ids: list[UUID] | None = None


class FailuresResolvedOut(BaseModel):
    resolved: int
    # True for a retry: a full sync of the source was queued to read every item again.
    sync_requested: bool


def _source(session: Session, source_id: UUID) -> Source:
    source = session.get(Source, source_id, with_for_update=True)
    if source is None:
        raise ProblemError(404, ErrorCode.NOT_FOUND)
    return source


@router.get("/sources/{source_id}/failures")
def get_failures(source_id: UUID, ctx: ConsentedDep, engine: EngineDep) -> SyncFailuresOut:
    with tenant_transaction(engine, ctx.user_id) as session:
        source = _source(session, source_id)
        return SyncFailuresOut(
            source_id=source.id,
            failures=[
                SyncFailureOut(
                    id=f.id,
                    provider_item_id=f.provider_item_id,
                    error_class=f.error_class,
                    error_code=f.error_code,
                    attempts=f.attempts,
                    dead_lettered_at=f.dead_lettered_at,
                )
                for f in list_failures(session, source.id)
            ],
        )


@router.post("/sources/{source_id}/failures/retry", dependencies=[IdempotentDep])
def retry_failures(
    source_id: UUID,
    ctx: ConsentedDep,
    engine: EngineDep,
    clock: ClockDep,
    body: ResolveFailuresIn | None = None,
) -> FailuresResolvedOut:
    """Read the failed items again: one full sync of the source. 409 when the source is not
    being collected (reconnect or select it again first)."""
    with tenant_transaction(engine, ctx.user_id) as session:
        source = _source(session, source_id)
        try:
            resolved = resolve_failures(
                session,
                ctx.user_id,
                source,
                "retried",
                now=clock.now(),
                failure_ids=(body or ResolveFailuresIn()).failure_ids,
            )
        except SourceNotCollectingError as exc:
            raise ProblemError(
                409, ErrorCode.CONFLICT, "the source is not being collected; reconnect it first"
            ) from exc
        return FailuresResolvedOut(resolved=resolved, sync_requested=resolved > 0)


@router.post("/sources/{source_id}/failures/discard", dependencies=[IdempotentDep])
def discard_failures(
    source_id: UUID,
    ctx: ConsentedDep,
    engine: EngineDep,
    clock: ClockDep,
    body: ResolveFailuresIn | None = None,
) -> FailuresResolvedOut:
    """Stop counting the failed items; nothing is read again."""
    with tenant_transaction(engine, ctx.user_id) as session:
        source = _source(session, source_id)
        resolved = resolve_failures(
            session,
            ctx.user_id,
            source,
            "discarded",
            now=clock.now(),
            failure_ids=(body or ResolveFailuresIn()).failure_ids,
        )
        return FailuresResolvedOut(resolved=resolved, sync_requested=False)
