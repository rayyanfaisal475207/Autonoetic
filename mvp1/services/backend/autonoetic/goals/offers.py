"""Goals found in the user's sources, offered for confirmation (REQ-4.13-02).

Extraction (MVP 1) stores a goal it read as a proposal and never as a goal. Here the user is
offered it, with the text it came from. Accepting makes a **draft** with that evidence: the
source says what the goal is, not how the user will know it is done, so the draft still waits
for a completion condition and the user's confirmation. Rejecting ends it.

Only the user's own goals are offered: a goal the source gives to someone else is information
about them. A goal the user already has under the same title gains the new evidence instead of
a twin. A proposal confirmed in the MVP 1 queue before goals existed is offered too.
"""

from dataclasses import dataclass
from datetime import date, datetime
from typing import Any
from uuid import UUID

from autonoetic_contracts.extraction import TemporalValue
from autonoetic_contracts.goals import GoalOrigin
from pydantic import ValidationError
from sqlalchemy import exists, or_, select
from sqlalchemy.orm import Session

from autonoetic.db.models import (
    Entity,
    Evidence,
    ExtractionProposalRow,
    GoalEvidence,
    GoalRow,
    SourceItem,
)
from autonoetic.goals.errors import GoalNotFoundError, GoalStateError
from autonoetic.goals.rules import MAX_TITLE, local_day, title_key
from autonoetic.goals.store import (
    create_goal,
    evidence_ids,
    locked_goal,
    open_goal_titled,
    record,
    time_zone_of,
)
from autonoetic.identity.features import canonical_id
from autonoetic.policy.audit import Actor, write_audit


@dataclass(frozen=True)
class Offer:
    proposal: ExtractionProposalRow
    title: str
    description: str | None  # the full text, when it is longer than a title
    target_date: date | None


def read(session: Session, proposal: ExtractionProposalRow) -> Offer | None:
    """What the proposal says, or ``None`` when it is not a goal of the user's."""
    data: dict[str, Any] = proposal.payload.get("proposal") or {}
    text = " ".join(str(data.get("description") or "").split())
    if proposal.kind != "goal" or not text or proposal.evidence_id is None:
        return None
    owner_id = proposal.payload.get("owner_entity_id")
    if owner_id is not None:
        owner = session.get(Entity, canonical_id(session, UUID(str(owner_id))))
        if owner is not None and not owner.is_self:
            return None
    title = text if len(text) <= MAX_TITLE else text[: MAX_TITLE - 1].rstrip() + "…"
    return Offer(
        proposal,
        title,
        text if title != text else None,
        _target(data.get("target"), time_zone_of(session, proposal.user_id)),
    )


def _target(raw: Any, time_zone: str) -> date | None:
    if not raw:
        return None
    try:
        value = TemporalValue.model_validate(raw).value
    except ValidationError:
        return None
    return local_day(value, time_zone) if value is not None else None


def _usable(session: Session, proposal: ExtractionProposalRow) -> bool:
    evidence = session.get(Evidence, proposal.evidence_id) if proposal.evidence_id else None
    item = session.get(SourceItem, evidence.source_item_id) if evidence else None
    return item is not None and item.status == "active"


def _waiting() -> Any:
    """Undecided, or confirmed in MVP 1 without becoming a goal."""
    linked = exists().where(GoalEvidence.evidence_id == ExtractionProposalRow.evidence_id)
    made = exists().where(GoalRow.proposal_id == ExtractionProposalRow.id)
    return (ExtractionProposalRow.kind == "goal") & or_(
        ExtractionProposalRow.status == "pending",
        (ExtractionProposalRow.status == "accepted") & ~linked & ~made,
    )


def offers(session: Session) -> list[Offer]:
    """Oldest first; one per title, since two sources may state the same goal."""
    found: dict[str, Offer] = {}
    for proposal in session.scalars(
        select(ExtractionProposalRow)
        .where(_waiting())
        .order_by(ExtractionProposalRow.created_at, ExtractionProposalRow.id)
    ):
        offer = read(session, proposal) if _usable(session, proposal) else None
        if offer is not None:
            found.setdefault(title_key(offer.title), offer)
    return list(found.values())


def _locked(session: Session, proposal_id: UUID) -> ExtractionProposalRow:
    proposal = session.scalar(
        select(ExtractionProposalRow)
        .where(ExtractionProposalRow.id == proposal_id, ExtractionProposalRow.kind == "goal")
        .with_for_update()
    )
    if proposal is None:
        raise GoalNotFoundError(str(proposal_id))
    waiting = session.scalar(
        select(ExtractionProposalRow.id).where(ExtractionProposalRow.id == proposal_id, _waiting())
    )
    if waiting is None:
        raise GoalStateError("ALREADY_DECIDED", "you have already decided about this goal")
    return proposal


def accept(
    session: Session,
    *,
    proposal_id: UUID,
    now: datetime,
    title: str | None = None,
    target_date: date | None = None,
    completion_condition: str | None = None,
) -> GoalRow:
    """The user takes the offer, with their edits if any. The goal is a draft."""
    proposal = _locked(session, proposal_id)
    if not _usable(session, proposal):
        raise GoalStateError("SOURCE_GONE", "the source document is no longer available")
    goal = goal_from(
        session,
        proposal,
        now,
        title=title,
        target_date=target_date,
        completion_condition=completion_condition,
    )
    if goal is None:
        raise GoalStateError("NOT_YOUR_GOAL", "the source gives this goal to someone else")
    proposal.status, proposal.decided_by, proposal.decided_at = "accepted", "user", now
    return goal


def goal_from(
    session: Session,
    proposal: ExtractionProposalRow,
    now: datetime,
    *,
    title: str | None = None,
    target_date: date | None = None,
    completion_condition: str | None = None,
) -> GoalRow | None:
    """The draft of a confirmed proposal (also called by the MVP 1 confirmation queue), or the
    goal the user already has under that title, with the evidence added. ``None`` when the
    source gives the goal to someone else."""
    offer = read(session, proposal)
    if offer is None or proposal.evidence_id is None:
        return None
    own_words = bool(title and title.strip() and title_key(title) != title_key(offer.title))
    name = title.strip() if title and title.strip() else offer.title
    same = open_goal_titled(session, title_key(name))
    if same is not None:
        goal = locked_goal(session, same.id)
        if proposal.evidence_id not in evidence_ids(session, goal.id):
            session.add(
                GoalEvidence(
                    goal_id=goal.id, evidence_id=proposal.evidence_id, user_id=goal.user_id
                )
            )
            goal.updated_at = now
            goal.row_version += 1
            session.flush()
            record(session, goal, "evidence_added", now, evidence_id=proposal.evidence_id)
        return goal
    return create_goal(
        session,
        user_id=proposal.user_id,
        title=name,
        description=None if own_words else offer.description,
        target_date=target_date or offer.target_date,
        completion_condition=completion_condition,
        origin=GoalOrigin.EXTRACTION_CONFIRMED,
        user_stated=own_words,
        proposal_id=proposal.id,
        evidence=[proposal.evidence_id],
        now=now,
    )


def reject(session: Session, *, proposal_id: UUID, now: datetime) -> None:
    """Not a goal of the user's: never offered again."""
    proposal = _locked(session, proposal_id)
    proposal.status, proposal.reject_reason = "rejected", "user_rejected"
    proposal.decided_by, proposal.decided_at = "user", now
    write_audit(
        session,
        at=now,
        actor=Actor.USER,
        action="goal.offer_rejected",
        user_id=proposal.user_id,
        target_type="extraction_proposal",
        target_id=str(proposal.id),
    )
