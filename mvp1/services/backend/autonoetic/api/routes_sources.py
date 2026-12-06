"""Source registration and per-purpose permissions (MVP1 1).

Every account has an "Uploaded documents" source from registration. Connector sources are added
by their connect flows (MVP1 7). These routes need active product-use consent.
"""

from datetime import datetime
from uuid import UUID

from autonoetic_contracts.enums import SourcePurpose
from autonoetic_contracts.errors import ErrorCode
from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from autonoetic.api.deps import ClockDep, ConsentedDep, EngineDep
from autonoetic.api.errors import ProblemError
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import Source, SourcePermission
from autonoetic.db.stored_responses import forget_stored_responses
from autonoetic.policy.audit import Actor, write_audit
from autonoetic.policy.enforcer import PolicyEnforcer

router = APIRouter(prefix="/api/v1")


class SourceOut(BaseModel):
    id: UUID
    source_type: str
    display_name: str
    connection_status: str
    retained_data_policy: str
    retrieval_blocked_reason: str
    collection_started_at: datetime | None
    permissions: dict[SourcePurpose, bool]
    eligible: dict[SourcePurpose, bool]


def _source_out(session: Session, enforcer: PolicyEnforcer, source: Source) -> SourceOut:
    explicit = {
        p.purpose: p.allowed
        for p in session.scalars(
            select(SourcePermission).where(SourcePermission.source_id == source.id)
        )
    }
    defaults = {SourcePurpose.CHAT, SourcePurpose.PROACTIVE, SourcePurpose.PLANNING}
    return SourceOut(
        id=source.id,
        source_type=source.source_type,
        display_name=source.display_name,
        connection_status=source.connection_status,
        retained_data_policy=source.retained_data_policy,
        retrieval_blocked_reason=source.retrieval_blocked_reason,
        collection_started_at=source.collection_started_at,
        permissions={p: explicit.get(p.value, p in defaults) for p in SourcePurpose},
        eligible={p: enforcer.source_eligible(source.id, p) for p in SourcePurpose},
    )


@router.get("/sources")
def list_sources(ctx: ConsentedDep, engine: EngineDep) -> list[SourceOut]:
    with tenant_transaction(engine, ctx.user_id) as session:
        enforcer = PolicyEnforcer(session, ctx)
        sources = session.scalars(select(Source).order_by(Source.created_at, Source.id))
        return [_source_out(session, enforcer, s) for s in sources]


@router.get("/sources/{source_id}")
def get_source(source_id: UUID, ctx: ConsentedDep, engine: EngineDep) -> SourceOut:
    with tenant_transaction(engine, ctx.user_id) as session:
        source = session.get(Source, source_id)
        if source is None:
            raise ProblemError(404, ErrorCode.NOT_FOUND)
        return _source_out(session, PolicyEnforcer(session, ctx), source)


def _set_permission(
    engine: EngineDep,
    ctx: ConsentedDep,
    clock: ClockDep,
    source_id: UUID,
    purpose: SourcePurpose,
    allowed: bool,
) -> SourceOut:
    now = clock.now()
    with tenant_transaction(engine, ctx.user_id) as session:
        source = session.get(Source, source_id)
        if source is None:
            raise ProblemError(404, ErrorCode.NOT_FOUND)
        row = session.get(SourcePermission, (source_id, purpose.value))
        if row is None:
            session.add(
                SourcePermission(
                    source_id=source_id,
                    purpose=purpose.value,
                    user_id=ctx.user_id,
                    allowed=allowed,
                    updated_at=now,
                )
            )
        else:
            row.allowed, row.updated_at = allowed, now
        if not allowed:
            forget_stored_responses(session, ctx.user_id)
        session.flush()
        write_audit(
            session,
            at=now,
            actor=Actor.USER,
            action="source.permission_changed",
            user_id=ctx.user_id,
            target_type="source",
            target_id=str(source_id),
            details={"purpose": purpose.value, "allowed": allowed},
        )
        return _source_out(session, PolicyEnforcer(session, ctx), source)


@router.post("/sources/{source_id}/permissions/{purpose}/allow")
def allow_purpose(
    source_id: UUID, purpose: SourcePurpose, ctx: ConsentedDep, engine: EngineDep, clock: ClockDep
) -> SourceOut:
    return _set_permission(engine, ctx, clock, source_id, purpose, True)


@router.post("/sources/{source_id}/permissions/{purpose}/deny")
def deny_purpose(
    source_id: UUID, purpose: SourcePurpose, ctx: ConsentedDep, engine: EngineDep, clock: ClockDep
) -> SourceOut:
    return _set_permission(engine, ctx, clock, source_id, purpose, False)
