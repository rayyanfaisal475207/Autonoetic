"""Consent records (Spec §14.2).

Consents are append-only: granting creates a row, withdrawing sets ``withdrawn_at`` on it and
never deletes it. Product-use consent is separate from research participation and reporting.
"""

import re
from datetime import datetime
from uuid import UUID

from autonoetic_contracts.ids import content_hash, uuid7
from sqlalchemy import select
from sqlalchemy.orm import Session

from autonoetic.auth.terms import PRODUCT, current_terms
from autonoetic.db.models import Consent
from autonoetic.db.stored_responses import forget_stored_responses
from autonoetic.policy.audit import Actor, write_audit
from autonoetic.policy.context import AuthContext

FIXED_CONSENT_TYPES = frozenset(
    {"product", "research_participation", "research_reporting", "extension_collection"}
)
_SOURCE_CONSENT = re.compile(
    r"^source:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"
)


class ConsentError(ValueError):
    pass


def validate_consent_type(consent_type: str) -> str:
    if consent_type in FIXED_CONSENT_TYPES or _SOURCE_CONSENT.match(consent_type):
        return consent_type
    raise ConsentError(f"unknown consent type {consent_type!r}")


def grant_consent(
    session: Session,
    ctx: AuthContext,
    *,
    consent_type: str,
    version: str,
    consent_text: str,
    at: datetime,
) -> Consent:
    """Record a grant of the exact consent text shown to the user. The product terms are only
    ever the current ones (REQ-4.1-01): any other version or text raises
    ``OutdatedTermsError``."""
    if consent_type == PRODUCT:
        current_terms(version, consent_text)
    consent = Consent(
        id=uuid7(at),
        user_id=ctx.user_id,
        consent_type=validate_consent_type(consent_type),
        version=version,
        text_hash=content_hash(consent_text),
        granted_at=at,
    )
    session.add(consent)
    session.flush()
    write_audit(
        session,
        at=at,
        actor=Actor.USER,
        action="consent.granted",
        user_id=ctx.user_id,
        target_type="consent",
        target_id=str(consent.id),
        details={"consent_type": consent.consent_type, "version": version},
    )
    return consent


def withdraw_consent(session: Session, ctx: AuthContext, consent_id: UUID, *, at: datetime) -> bool:
    """Withdraw a consent. Returns False if it doesn't exist for this user (or RLS hides it).

    Withdrawing the product terms withdraws every product consent still active, so no
    acceptance of an older version stays on record as active (the terms are versioned)."""
    consent = session.get(Consent, consent_id)
    if consent is None:
        return False
    if consent.withdrawn_at is None:
        withdrawn = [consent]
        if consent.consent_type == PRODUCT:
            withdrawn += session.scalars(
                select(Consent).where(
                    Consent.consent_type == PRODUCT,
                    Consent.withdrawn_at.is_(None),
                    Consent.id != consent.id,
                )
            ).all()
        for row in withdrawn:
            row.withdrawn_at = at
        forget_stored_responses(session, ctx.user_id)
        session.flush()
        for row in withdrawn:
            write_audit(
                session,
                at=at,
                actor=Actor.USER,
                action="consent.withdrawn",
                user_id=ctx.user_id,
                target_type="consent",
                target_id=str(row.id),
                details={"consent_type": row.consent_type},
            )
    return True


def active_consents(session: Session) -> list[Consent]:
    """Current user's consents (RLS limits the query to the tenant)."""
    return list(session.scalars(select(Consent).order_by(Consent.granted_at)))
