"""What the assistant remembers, with its evidence, and the confirmation queue (MVP1 4).

Every fact and commitment is returned with the exact text it came from. Only evidence that is
still usable counts (``fact_version_eligible``: active item, eligible source, not deleted).
"""

from datetime import datetime
from typing import Any
from uuid import UUID

from autonoetic_contracts.errors import ErrorCode
from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from autonoetic.api.deps import ClockDep, ConsentedDep, EngineDep
from autonoetic.api.errors import ProblemError
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import (
    ChunkRow,
    Commitment,
    CommitmentEvidence,
    DocumentVersion,
    Entity,
    Evidence,
    Fact,
    FactVersion,
    FactVersionEvidence,
    SourceItem,
)
from autonoetic.memory.confirmations import (
    EvidenceUnavailableError,
    ProposalNotFoundError,
    ProposalNotPendingError,
    decide,
    pending,
)

router = APIRouter(prefix="/api/v1/memory")


class EvidenceOut(BaseModel):
    evidence_id: UUID
    document_id: UUID
    document_title: str
    version_no: int
    quote: str
    role: str


class EntityOut(BaseModel):
    id: UUID
    name: str
    entity_type: str
    is_self: bool


class FactVersionOut(BaseModel):
    id: UUID
    value_display: str | None
    value: dict[str, Any] | None
    claim_status: str
    claim_stability: str
    verification: str
    confidence: float
    source_authority: str
    selection_reason_code: str
    evidence_time: datetime
    valid_until: datetime | None
    stale_after: datetime | None
    evidence: list[EvidenceOut]


class FactOut(BaseModel):
    id: UUID
    subject: EntityOut
    predicate: str
    qualifier: str | None
    group_status: str
    versions: list[FactVersionOut]


class CommitmentOut(BaseModel):
    id: UUID
    description: str
    owner: EntityOut | None
    due_at: datetime | None
    due_date: str | None
    status: str
    confirmation: str
    confidence: float
    evidence: list[EvidenceOut]


class ConfirmationOut(BaseModel):
    proposal_id: UUID
    kind: str
    summary: str
    confidence: float | None
    created_at: datetime
    evidence: EvidenceOut | None


class DecisionOut(BaseModel):
    proposal_id: UUID
    status: str
    fact_version_id: UUID | None
    commitment_id: UUID | None
    reason: str | None


def _evidence_out(session: Session, evidence_id: UUID, role: str) -> EvidenceOut | None:
    row = session.execute(
        select(
            Evidence, ChunkRow.text, SourceItem.title, SourceItem.status, DocumentVersion.version_no
        )
        .join(ChunkRow, ChunkRow.id == Evidence.chunk_id)
        .join(SourceItem, SourceItem.id == Evidence.source_item_id)
        .join(DocumentVersion, DocumentVersion.id == Evidence.document_version_id)
        .where(Evidence.id == evidence_id)
    ).first()
    if row is None or row[3] != "active":
        return None
    evidence, chunk_text, title, _, version_no = row
    return EvidenceOut(
        evidence_id=evidence.id,
        document_id=evidence.source_item_id,
        document_title=title,
        version_no=version_no,
        quote=chunk_text[evidence.span_start : evidence.span_end],
        role=role,
    )


def _entity_out(entity: Entity | None) -> EntityOut | None:
    if entity is None:
        return None
    return EntityOut(
        id=entity.id,
        name=entity.display_name,
        entity_type=entity.entity_type,
        is_self=entity.is_self,
    )


@router.get("/facts", response_model=list[FactOut])
def list_facts(
    ctx: ConsentedDep, engine: EngineDep, clock: ClockDep, include_history: bool = False
) -> list[FactOut]:
    now = clock.now()
    out: list[FactOut] = []
    with tenant_transaction(engine, ctx.user_id) as session:
        for fact in session.scalars(select(Fact).order_by(Fact.created_at)):
            versions = []
            for version in session.scalars(
                select(FactVersion)
                .where(FactVersion.fact_id == fact.id)
                .order_by(FactVersion.created_at)
            ):
                eligible = session.execute(
                    text("SELECT fact_version_eligible(:v, 'chat', :h, :t)"),
                    {"v": version.id, "h": include_history, "t": now},
                ).scalar_one()
                if not eligible:
                    continue
                links = session.execute(
                    select(FactVersionEvidence.evidence_id, FactVersionEvidence.role).where(
                        FactVersionEvidence.fact_version_id == version.id
                    )
                ).all()
                evidence = [
                    e for e in (_evidence_out(session, eid, role) for eid, role in links) if e
                ]
                versions.append(
                    FactVersionOut(
                        id=version.id,
                        value_display=version.value_display,
                        value=version.value,
                        claim_status=version.claim_status,
                        claim_stability=version.claim_stability,
                        verification=version.verification,
                        confidence=version.confidence,
                        source_authority=version.source_authority,
                        selection_reason_code=version.selection_reason_code,
                        evidence_time=version.evidence_time,
                        valid_until=version.valid_until,
                        stale_after=version.stale_after,
                        evidence=evidence,
                    )
                )
            subject = _entity_out(session.get(Entity, fact.subject_entity_id))
            if versions and subject is not None:
                out.append(
                    FactOut(
                        id=fact.id,
                        subject=subject,
                        predicate=fact.predicate,
                        qualifier=fact.qualifier_key,
                        group_status=fact.group_status,
                        versions=versions,
                    )
                )
    return out


@router.get("/commitments", response_model=list[CommitmentOut])
def list_commitments(ctx: ConsentedDep, engine: EngineDep) -> list[CommitmentOut]:
    out: list[CommitmentOut] = []
    with tenant_transaction(engine, ctx.user_id) as session:
        for commitment in session.scalars(select(Commitment).order_by(Commitment.created_at)):
            evidence_ids = session.scalars(
                select(CommitmentEvidence.evidence_id).where(
                    CommitmentEvidence.commitment_id == commitment.id
                )
            ).all()
            evidence = [
                e for e in (_evidence_out(session, eid, "supports") for eid in evidence_ids) if e
            ]
            if not evidence or commitment.confirmation == "rejected":
                continue
            owner = (
                session.get(Entity, commitment.owner_entity_id)
                if commitment.owner_entity_id
                else None
            )
            out.append(
                CommitmentOut(
                    id=commitment.id,
                    description=commitment.description,
                    owner=_entity_out(owner),
                    due_at=commitment.due_at,
                    due_date=commitment.due_date.isoformat() if commitment.due_date else None,
                    status=commitment.status,
                    confirmation=commitment.confirmation,
                    confidence=commitment.confidence,
                    evidence=evidence,
                )
            )
    return out


def _summary(kind: str, payload: dict[str, Any]) -> str:
    proposal = payload.get("proposal", {})
    if kind == "claim":
        data = payload.get("claim_input", {})
        qualifier = f" ({data.get('qualifier_key')})" if data.get("qualifier_key") else ""
        return f"{data.get('predicate', 'claim')}{qualifier}: {data.get('value_display', '')}"
    return str(proposal.get("description", kind))


@router.get("/confirmations", response_model=list[ConfirmationOut])
def list_confirmations(ctx: ConsentedDep, engine: EngineDep) -> list[ConfirmationOut]:
    out = []
    with tenant_transaction(engine, ctx.user_id) as session:
        for proposal in pending(session, ctx.user_id):
            evidence = (
                _evidence_out(session, proposal.evidence_id, "supports")
                if proposal.evidence_id
                else None
            )
            if proposal.evidence_id and evidence is None:
                continue  # its document is gone
            out.append(
                ConfirmationOut(
                    proposal_id=proposal.id,
                    kind=proposal.kind,
                    summary=_summary(proposal.kind, proposal.payload),
                    confidence=proposal.confidence,
                    created_at=proposal.created_at,
                    evidence=evidence,
                )
            )
    return out


def _decide(
    proposal_id: UUID, confirm: bool, ctx: ConsentedDep, engine: EngineDep, clock: ClockDep
) -> DecisionOut:
    try:
        with tenant_transaction(engine, ctx.user_id) as session:
            result = decide(session, ctx.user_id, proposal_id, confirm=confirm, now=clock.now())
    except ProposalNotFoundError as exc:
        raise ProblemError(404, ErrorCode.NOT_FOUND, "no such confirmation") from exc
    except ProposalNotPendingError as exc:
        raise ProblemError(409, ErrorCode.CONFLICT, "this item was already decided") from exc
    except EvidenceUnavailableError as exc:
        raise ProblemError(409, ErrorCode.CONFLICT, str(exc)) from exc
    return DecisionOut(
        proposal_id=result.proposal_id,
        status=result.status,
        fact_version_id=result.fact_version_id,
        commitment_id=result.commitment_id,
        reason=result.reason,
    )


@router.post("/confirmations/{proposal_id}/confirm", response_model=DecisionOut)
def confirm_proposal(
    proposal_id: UUID, ctx: ConsentedDep, engine: EngineDep, clock: ClockDep
) -> DecisionOut:
    """The user confirms an item: a claim becomes a ``user_confirmed`` fact version."""
    return _decide(proposal_id, True, ctx, engine, clock)


@router.post("/confirmations/{proposal_id}/reject", response_model=DecisionOut)
def reject_proposal(
    proposal_id: UUID, ctx: ConsentedDep, engine: EngineDep, clock: ClockDep
) -> DecisionOut:
    return _decide(proposal_id, False, ctx, engine, clock)
