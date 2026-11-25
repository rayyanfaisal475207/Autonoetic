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
            status="open" if owner_entity_id else "uncertain",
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
