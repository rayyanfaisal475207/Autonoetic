"""The confirmation path: the user confirms or rejects what extraction was unsure about.

Pending items are low-confidence claims, every commitment, every goal, and clarifications: a
newer authoritative statement that contradicts one of the user's corrections. Confirming a
clarification makes that statement the current, user-confirmed value; rejecting it keeps the
correction. Confirming a claim
creates its fact version as ``user_confirmed`` through the world-state service; confirming a
commitment marks it confirmed; confirming a goal makes it a draft goal, which still waits for its
completion condition (REQ-4.13-02, ``autonoetic.goals.offers``).
Rejecting records the decision. Nothing is confirmed whose evidence is no longer usable.
"""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from autonoetic_contracts.extraction import Predicate
from sqlalchemy import select
from sqlalchemy.orm import Session

from autonoetic.db.models import (
    Commitment,
    Evidence,
    ExtractionProposalRow,
    Fact,
    FactVersion,
    SourceItem,
)
from autonoetic.goals.offers import goal_from
from autonoetic.world_state import ClaimInput, apply_claim, conflicts


class ProposalNotFoundError(Exception):
    pass


class ProposalNotPendingError(Exception):
    pass


class EvidenceUnavailableError(Exception):
    pass


@dataclass(frozen=True)
class Decision:
    proposal_id: UUID
    status: str
    fact_version_id: UUID | None = None
    commitment_id: UUID | None = None
    goal_id: UUID | None = None
    reason: str | None = None


def _claim_input(user_id: UUID, data: dict[str, object], evidence_id: UUID) -> ClaimInput:
    run = data.get("extraction_run_id")
    return ClaimInput(
        user_id=user_id,
        subject_entity_id=UUID(str(data["subject_entity_id"])),
        predicate=Predicate(str(data["predicate"])),
        qualifier_key=str(data["qualifier_key"]) if data.get("qualifier_key") else None,
        value=dict(data["value"]),  # type: ignore[call-overload]
        value_display=str(data["value_display"]),
        info_type=str(data["info_type"]),
        evidence_ids=[evidence_id],
        evidence_time=datetime.fromisoformat(str(data["evidence_time"])),
        source_item_id=UUID(str(data["source_item_id"])),
        version_no=int(str(data["version_no"])),
        source_authority=str(data["source_authority"]),
        source_reliability=float(str(data["source_reliability"])),
        confidence=float(str(data["confidence"])),
        confidence_components=dict(data["confidence_components"]),  # type: ignore[call-overload]
        sensitivity=str(data["sensitivity"]),
        timezone=str(data["timezone"]),
        extraction_run_id=UUID(str(run)) if run else None,
        verification="user_confirmed",
    )


def decide(
    session: Session, user_id: UUID, proposal_id: UUID, *, confirm: bool, now: datetime
) -> Decision:
    proposal = session.get(ExtractionProposalRow, proposal_id, with_for_update=True)
    if proposal is None or proposal.user_id != user_id:
        raise ProposalNotFoundError(str(proposal_id))
    if proposal.status != "pending" or not proposal.needs_confirmation:
        raise ProposalNotPendingError(proposal.status)
    if confirm and proposal.evidence_id is not None:
        evidence = session.get(Evidence, proposal.evidence_id)
        item = session.get(SourceItem, evidence.source_item_id) if evidence else None
        if item is None or item.status != "active":
            raise EvidenceUnavailableError("the source document is no longer available")
    proposal.decided_by, proposal.decided_at = "user", now
    commitment = session.get(Commitment, proposal.commitment_id) if proposal.commitment_id else None
    challenged = (
        session.get(FactVersion, proposal.fact_version_id)
        if proposal.payload.get("clarification") and proposal.fact_version_id
        else None
    )
    if not confirm:
        proposal.status, proposal.reject_reason = "rejected", "user_rejected"
        if challenged is not None:  # the user keeps the correction
            challenged.claim_status = "disputed"
            challenged.selection_reason_code = "REJECTED_BY_USER"
            _settle(session, challenged.fact_id, now, "REJECTED_BY_USER")
        if commitment is not None and commitment.confirmation == "proposed":
            commitment.confirmation, commitment.updated_at = "rejected", now
            commitment.row_version += 1
        return Decision(proposal.id, "rejected", commitment_id=proposal.commitment_id)

    proposal.status = "accepted"
    if proposal.kind == "claim" and proposal.evidence_id is not None:
        applied = apply_claim(
            session,
            _claim_input(user_id, dict(proposal.payload["claim_input"]), proposal.evidence_id),
            now,
        )
        proposal.fact_version_id = applied.version.id
        if challenged is not None and challenged.id != applied.version.id:
            challenged.claim_status = "superseded"
            challenged.superseded_by_version_id = applied.version.id
            challenged.selection_reason_code = "CONFIRMED_AS_NEW_VERSION"
            _settle(session, challenged.fact_id, now, "CONFIRMED_AS_NEW_VERSION")
        return Decision(
            proposal.id, "accepted", fact_version_id=applied.version.id, reason=applied.reason
        )
    if commitment is not None:
        commitment.confirmation, commitment.updated_at = "confirmed", now
        commitment.row_version += 1
    goal = goal_from(session, proposal, now) if proposal.kind == "goal" else None
    return Decision(
        proposal.id,
        "accepted",
        commitment_id=proposal.commitment_id,
        goal_id=goal.id if goal is not None else None,
    )


def _settle(session: Session, fact_id: UUID, now: datetime, reason: str) -> None:
    """A fact with a current version and nothing left to ask about is resolved again, and its
    open conflict group is closed by the user's decision."""
    fact = session.get(Fact, fact_id)
    if fact is None or fact.current_version_id is None:
        return
    open_question = session.scalar(
        select(FactVersion.id).where(
            FactVersion.fact_id == fact_id, FactVersion.claim_status == "pending_verification"
        )
    )
    if open_question is None:
        fact.group_status = "resolved"
        fact.updated_at = now
        fact.row_version += 1
        conflicts.resolve_open(session, fact, resolution="user_correction", reason=reason, now=now)


def pending(session: Session, user_id: UUID) -> list[ExtractionProposalRow]:
    return list(
        session.scalars(
            select(ExtractionProposalRow)
            .where(
                ExtractionProposalRow.user_id == user_id,
                ExtractionProposalRow.status == "pending",
                ExtractionProposalRow.needs_confirmation.is_(True),
            )
            .order_by(ExtractionProposalRow.created_at)
        )
    )
