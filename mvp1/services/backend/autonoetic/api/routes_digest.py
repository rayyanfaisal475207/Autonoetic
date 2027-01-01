"""The email digest switch (MVP3 M3-14; REQ-4.16-09, SAFE-06).

``GET /digest`` says whether the digest is on, whether the operator has configured an SMTP relay
on this server (``available``), and the one address it can go to: the account's own, once a
linked Google identity has verified it. ``PUT /digest`` turns it on or off; turning it on needs
both a relay and a verified address (412 otherwise). The digest itself is ``email.digest``.
"""

from datetime import datetime

from autonoetic_contracts.errors import ErrorCode
from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select

from autonoetic.api.deps import AuthDep, ClockDep, EngineDep, SettingsDep
from autonoetic.api.errors import ProblemError
from autonoetic.config.settings import Settings
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import DigestSettings, User
from autonoetic.email.digest import set_enabled, verified_address
from autonoetic.policy.audit import Actor, write_audit

router = APIRouter(prefix="/api/v1")


class DigestOut(BaseModel):
    enabled: bool
    available: bool  # the operator configured an SMTP relay
    address: str  # the account's own address: the only recipient there can be
    address_verified: bool
    last_sent_at: datetime | None


class DigestUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool


def _out(settings: Settings, user: User, state: DigestSettings | None, verified: bool) -> DigestOut:
    return DigestOut(
        enabled=bool(state and state.enabled),
        available=settings.smtp_enabled,
        address=user.email,
        address_verified=verified,
        last_sent_at=state.last_sent_at if state else None,
    )


@router.get("/digest")
def get_digest(ctx: AuthDep, engine: EngineDep, settings: SettingsDep) -> DigestOut:
    with tenant_transaction(engine, ctx.user_id) as session:
        user = session.scalar(select(User))
        if user is None:
            raise ProblemError(401, ErrorCode.UNAUTHENTICATED)
        verified = verified_address(session, user) is not None
        return _out(settings, user, session.get(DigestSettings, ctx.user_id), verified)


@router.put("/digest")
def put_digest(
    body: DigestUpdate, ctx: AuthDep, engine: EngineDep, clock: ClockDep, settings: SettingsDep
) -> DigestOut:
    now = clock.now()
    with tenant_transaction(engine, ctx.user_id) as session:
        user = session.scalar(select(User))
        if user is None:
            raise ProblemError(401, ErrorCode.UNAUTHENTICATED)
        verified = verified_address(session, user) is not None
        if body.enabled and not settings.smtp_enabled:
            raise ProblemError(
                412,
                ErrorCode.PRECONDITION_FAILED,
                "Email isn't set up on this server, so the digest can't be turned on.",
            )
        if body.enabled and not verified:
            raise ProblemError(
                412,
                ErrorCode.PRECONDITION_FAILED,
                "Your email address isn't verified. "
                "Link a Google account that uses it, in Sign-in methods.",
            )
        before = session.get(DigestSettings, ctx.user_id)
        was = bool(before and before.enabled)
        state = set_enabled(session, ctx.user_id, body.enabled, now)
        if was != body.enabled:
            write_audit(
                session,
                at=now,
                actor=Actor.USER,
                action="digest.enabled" if body.enabled else "digest.disabled",
                user_id=ctx.user_id,
                target_type="user",
                target_id=str(ctx.user_id),
            )
        return _out(settings, user, state, verified)
