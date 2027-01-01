"""Consent endpoints. Foreign or unknown consent IDs return 404."""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from autonoetic_contracts.errors import ErrorCode
from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

from autonoetic.api.deps import AuthDep, ClockDep, EngineDep
from autonoetic.api.errors import ProblemError
from autonoetic.api.idempotency import IdempotentDep
from autonoetic.api.routes_auth import terms_problem
from autonoetic.auth.terms import PRODUCT, OutdatedTermsError, current_terms
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import Consent, Source
from autonoetic.policy.consent import (
    ConsentError,
    active_consents,
    grant_consent,
    validate_consent_type,
    withdraw_consent,
)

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


class ConsentGrant(BaseModel):
    """Grant a consent for the exact text shown to the user (its hash is stored)."""

    model_config = ConfigDict(extra="forbid")

    consent_type: Annotated[str, Field(min_length=1, max_length=64)]
    version: Annotated[str, Field(min_length=1, max_length=32)]
    # Optional for the product terms only: the server records its own current text, and a
    # version (or text) other than the current one is refused with 412 (REQ-4.1-01).
    consent_text: Annotated[str, Field(min_length=1, max_length=20000)] | None = None


@router.post("/consents", status_code=201, dependencies=[IdempotentDep])
def grant(body: ConsentGrant, ctx: AuthDep, engine: EngineDep, clock: ClockDep) -> ConsentOut:
    try:
        consent_type = validate_consent_type(body.consent_type)
    except ConsentError as exc:
        raise ProblemError(422, ErrorCode.VALIDATION_FAILED, str(exc)) from exc
    with tenant_transaction(engine, ctx.user_id) as session:
        # A source consent must name one of the user's own sources (RLS hides others).
        is_source = consent_type.startswith("source:")
        if is_source and session.get(Source, UUID(consent_type.removeprefix("source:"))) is None:
            raise ProblemError(404, ErrorCode.NOT_FOUND)
        text = body.consent_text
        if consent_type == PRODUCT:
            try:
                text = current_terms(body.version, text).text
            except OutdatedTermsError as exc:
                raise terms_problem(exc) from exc
        elif text is None:
            raise ProblemError(422, ErrorCode.VALIDATION_FAILED, "consent_text is required")
        consent = grant_consent(
            session,
            ctx,
            consent_type=consent_type,
            version=body.version,
            consent_text=text,
            at=clock.now(),
        )
        return ConsentOut.of(consent)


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


@router.post("/consents/{consent_id}/withdraw", status_code=204, dependencies=[IdempotentDep])
def withdraw(consent_id: UUID, ctx: AuthDep, engine: EngineDep, clock: ClockDep) -> None:
    with tenant_transaction(engine, ctx.user_id) as session:
        if not withdraw_consent(session, ctx, consent_id, at=clock.now()):
            raise ProblemError(404, ErrorCode.NOT_FOUND)
