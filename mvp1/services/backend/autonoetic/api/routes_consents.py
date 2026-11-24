"""Consent endpoints. Foreign or unknown consent IDs return 404."""

from datetime import datetime
from uuid import UUID

from autonoetic_contracts.errors import ErrorCode
from fastapi import APIRouter
from pydantic import BaseModel

from autonoetic.api.deps import AuthDep, ClockDep, EngineDep
from autonoetic.api.errors import ProblemError
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import Consent
from autonoetic.policy.consent import active_consents, withdraw_consent

router = APIRouter(prefix="/api/v1")


class ConsentOut(BaseModel):
    id: UUID
    consent_type: str
    version: str
    granted_at: datetime
    withdrawn_at: datetime | None

    @classmethod
    def of(cls, consent: Consent) -> "ConsentOut":
        return cls(
            id=consent.id,
            consent_type=consent.consent_type,
            version=consent.version,
            granted_at=consent.granted_at,
            withdrawn_at=consent.withdrawn_at,
        )


@router.get("/consents")
def list_consents(ctx: AuthDep, engine: EngineDep) -> list[ConsentOut]:
    with tenant_transaction(engine, ctx.user_id) as session:
        return [ConsentOut.of(c) for c in active_consents(session)]


@router.get("/consents/{consent_id}")
def get_consent(consent_id: UUID, ctx: AuthDep, engine: EngineDep) -> ConsentOut:
    with tenant_transaction(engine, ctx.user_id) as session:
        consent = session.get(Consent, consent_id)
        if consent is None:
            raise ProblemError(404, ErrorCode.NOT_FOUND)
        return ConsentOut.of(consent)


@router.post("/consents/{consent_id}/withdraw", status_code=204)
def withdraw(consent_id: UUID, ctx: AuthDep, engine: EngineDep, clock: ClockDep) -> None:
    with tenant_transaction(engine, ctx.user_id) as session:
        if not withdraw_consent(session, ctx, consent_id, at=clock.now()):
            raise ProblemError(404, ErrorCode.NOT_FOUND)
