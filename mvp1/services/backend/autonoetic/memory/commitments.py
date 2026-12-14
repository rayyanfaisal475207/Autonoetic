"""Commitments (minimal, A1): proposed by extraction, confirmed or rejected by the user.

The same commitment seen again (same normalised description) gains evidence instead of being
duplicated. An owner that cannot be checked against the text leaves the status ``uncertain``.
"""

import re
from datetime import datetime
from uuid import UUID

from autonoetic_contracts.extraction import TemporalPrecision, TemporalValue
from autonoetic_contracts.ids import uuid7
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from autonoetic.db.models import Commitment, CommitmentEvidence

# Commitments v2 (REQ-4.12-08): an owner the text makes less clear than this is not established,
# and the commitment is stored "uncertain" for the user to confirm, never assigned silently.
# World-state policy, not part of the extraction contract.
OWNER_CONFIDENCE_MIN = 0.6


def owner_established(owner: object | None, owner_confidence: float, version: str = "1") -> bool:
    """Commitments v1 (MVP 1): any owner the text names. v2: an owner named with at least
    ``OWNER_CONFIDENCE_MIN``."""
    if owner is None:
        return False
    return version == "1" or owner_confidence >= OWNER_CONFIDENCE_MIN


def commitment_status(
    owner: object | None, owner_confidence: float, stated: str = "open", version: str = "1"
) -> str:
    """The stored status: ``uncertain`` unless the owner is established; then the status the
    text states (v2: open, done or cancelled), or ``open`` (v1)."""
    if not owner_established(owner, owner_confidence, version):
        return "uncertain"
    return stated if version == "2" else "open"


def description_key(description: str) -> str:
    return " ".join(re.sub(r"[^\w\s]", " ", description.casefold()).split())[:500]


def upsert_commitment(
    session: Session,
    *,
    user_id: UUID,
    description: str,
    owner_entity_id: UUID | None,
    counterparty_entity_id: UUID | None,
    due: TemporalValue | None,
    confidence: float,
    owner_confidence: float,
    evidence_id: UUID,
    extraction_run_id: UUID | None,
    now: datetime,
    stated_status: str = "open",
    version: str = "1",
) -> Commitment:
    key = description_key(description)
    commitment = session.scalar(
        select(Commitment).where(Commitment.user_id == user_id, Commitment.description_key == key)
    )
    if commitment is None:
        due_at = due.value if due and due.precision is TemporalPrecision.DATETIME else None
        due_date = due.value if due and due.precision is TemporalPrecision.DATE else None
        commitment = Commitment(
            id=uuid7(now),
            user_id=user_id,
            description=description[:500],
            description_key=key,
            owner_entity_id=owner_entity_id,
            counterparty_entity_id=counterparty_entity_id,
            due_at=due_at,
            due_date=due_date,
            due_precision=due.precision.value if due else "none",
            status=commitment_status(owner_entity_id, owner_confidence, stated_status, version),
            confirmation="proposed",
            confidence=confidence,
            owner_confidence=owner_confidence,
            extraction_run_id=extraction_run_id,
            created_at=now,
            updated_at=now,
            row_version=1,
        )
        session.add(commitment)
        session.flush()
    session.execute(
        insert(CommitmentEvidence)
        .values(commitment_id=commitment.id, evidence_id=evidence_id, user_id=user_id)
        .on_conflict_do_nothing()
    )
    return commitment
