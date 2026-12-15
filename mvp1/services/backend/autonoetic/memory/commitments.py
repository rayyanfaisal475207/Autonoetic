"""Commitments: proposed by extraction, confirmed or rejected by the user (MVP1 4, MVP2 7).

The same commitment seen again (same normalised description) gains evidence instead of being
duplicated. An owner below the owner-confidence threshold, or none, makes the commitment
``uncertain`` (``commitments/owner.py``): it is never assigned silently (REQ-4.12-08). A status
the text reports (done or called off) updates an open commitment whose status the user has not
set, with the evidence linked as ``status_update`` (REQ-4.19-04).
"""

import re
from datetime import datetime
from uuid import UUID

from autonoetic_contracts.extraction import TemporalPrecision, TemporalValue
from autonoetic_contracts.ids import uuid7
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from autonoetic.commitments.owner import merged_owner, owner_uncertain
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
    status: str = "open",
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
            status=status,
            confirmation="proposed",
            uncertain=owner_uncertain(owner_entity_id, owner_confidence),
            confidence=confidence,
            owner_confidence=owner_confidence,
            extraction_run_id=extraction_run_id,
            created_at=now,
            updated_at=now,
            row_version=1,
        )
        session.add(commitment)
        session.flush()
        role = "supports"
    else:
        role = _seen_again(
            commitment,
            owner_entity_id=owner_entity_id,
            owner_confidence=owner_confidence,
            status=status,
            now=now,
        )
    session.execute(
        insert(CommitmentEvidence)
        .values(commitment_id=commitment.id, evidence_id=evidence_id, user_id=user_id, role=role)
        .on_conflict_do_nothing()
    )
    return commitment


def _seen_again(
    commitment: Commitment,
    *,
    owner_entity_id: UUID | None,
    owner_confidence: float,
    status: str,
    now: datetime,
) -> str:
    """Fold a restatement into the commitment; the evidence role it gets."""
    before = (commitment.owner_entity_id, commitment.owner_confidence, commitment.uncertain)
    owner, confidence, uncertain = merged_owner(
        current_owner=commitment.owner_entity_id,
        current_confidence=commitment.owner_confidence,
        current_uncertain=commitment.uncertain,
        owner_confirmed=commitment.owner_confirmed_at is not None,
        proposed_owner=owner_entity_id,
        proposed_confidence=owner_confidence,
    )
    changed = (owner, confidence, uncertain) != before
    commitment.owner_entity_id, commitment.owner_confidence = owner, confidence
    commitment.uncertain = uncertain
    role = "supports"
    if (
        status in ("done", "cancelled")
        and commitment.status == "open"
        and commitment.status_set_by != "user"
    ):
        commitment.status, commitment.status_changed_at = status, now
        role, changed = "status_update", True
    if changed:
        commitment.updated_at = now
        commitment.row_version += 1
    return role
