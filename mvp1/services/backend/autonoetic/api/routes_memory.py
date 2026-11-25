"""What the assistant remembers, with its evidence; corrections, forgetting and the
confirmation queue (MVP1 4 and 5).

Every fact and commitment is returned with the exact text it came from. Only evidence that is
still usable counts (``fact_version_eligible``: active item, eligible source, not deleted).
"""

from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from autonoetic_contracts.errors import ErrorCode
from fastapi import APIRouter, Header, Response
from pydantic import BaseModel, Field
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
    User,
)
from autonoetic.extraction import dates
from autonoetic.memory.confirmations import (
    EvidenceUnavailableError,
    ProposalNotFoundError,
    ProposalNotPendingError,
    decide,
    pending,
)
from autonoetic.memory.entities import resolve_entity
from autonoetic.memory.world_state import apply_correction, delete_fact
from autonoetic.policy.audit import Actor, write_audit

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
    selection_reason_detail: str | None
    created_by: str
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
    row_version: int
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


def _fact_out(
    session: Session, fact: Fact, *, include_history: bool, now: datetime
) -> FactOut | None:
    versions = []
    for version in session.scalars(
        select(FactVersion).where(FactVersion.fact_id == fact.id).order_by(FactVersion.created_at)
    ):
        eligible = session.execute(
            text("SELECT retrieval_eligible('fact_version', :v, 'chat', :h, :t)"),
            {"v": version.id, "h": include_history, "t": now},
        ).scalar_one()
        if not eligible:
            continue
        links = session.execute(
            select(FactVersionEvidence.evidence_id, FactVersionEvidence.role).where(
                FactVersionEvidence.fact_version_id == version.id
            )
        ).all()
        evidence = [e for e in (_evidence_out(session, eid, role) for eid, role in links) if e]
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
                selection_reason_detail=version.selection_reason_detail,
                created_by=version.created_by,
                evidence_time=version.evidence_time,
                valid_until=version.valid_until,
                stale_after=version.stale_after,
                evidence=evidence,
            )
        )
    subject = _entity_out(session.get(Entity, fact.subject_entity_id))
    if not versions or subject is None:
        return None
    return FactOut(
        id=fact.id,
        subject=subject,
        predicate=fact.predicate,
        qualifier=fact.qualifier_key,
        group_status=fact.group_status,
        row_version=fact.row_version,
        versions=versions,
    )


@router.get("/facts", response_model=list[FactOut])
def list_facts(
    ctx: ConsentedDep, engine: EngineDep, clock: ClockDep, include_history: bool = False
) -> list[FactOut]:
    now = clock.now()
    with tenant_transaction(engine, ctx.user_id) as session:
        facts = session.scalars(select(Fact).order_by(Fact.created_at)).all()
        found = [_fact_out(session, f, include_history=include_history, now=now) for f in facts]
    return [f for f in found if f is not None]


def _etag(row_version: int) -> str:
    return f'"{row_version}"'


def _owned_fact(session: Session, fact_id: UUID) -> Fact:
    fact = session.get(Fact, fact_id)  # RLS: another user's fact is simply not found
    if fact is None:
        raise ProblemError(404, ErrorCode.NOT_FOUND, "no such fact")
    return fact


@router.get("/facts/{fact_id}", response_model=FactOut)
def get_fact(
    fact_id: UUID, ctx: ConsentedDep, engine: EngineDep, clock: ClockDep, response: Response
) -> FactOut:
    """One fact with its whole history: current, superseded and disputed versions."""
    with tenant_transaction(engine, ctx.user_id) as session:
        fact = _owned_fact(session, fact_id)
        out = _fact_out(session, fact, include_history=True, now=clock.now())
    if out is None:
        raise ProblemError(404, ErrorCode.NOT_FOUND, "no such fact")
    response.headers["ETag"] = _etag(out.row_version)
    return out


class CorrectionIn(BaseModel):
    # Optional so that an unknown or foreign fact is a 404 before the body is checked.
    value: Annotated[str, Field(min_length=1, max_length=500)] | None = None
    note: Annotated[str, Field(max_length=300)] | None = None


ENTITY_TYPE_OF_OBJECT = {
    "supervised_by": "person",
    "member_of": "organization",
    "works_on": "project",
}
SCHEDULE_PREDICATES = {"has_deadline", "due_date", "event_time"}


def _corrected_value(
    session: Session, fact: Fact, text_value: str, *, user_id: UUID, timezone: str, now: datetime
) -> dict[str, Any]:
    if fact.predicate in SCHEDULE_PREDICATES:
        resolved = dates.resolve(text_value, None, anchor=now, timezone=timezone)
        if resolved is not None and resolved.temporal.value is not None:
            return {
                "type": "temporal",
                "precision": resolved.temporal.precision.value,
                "value": resolved.temporal.value.isoformat(),
                "text": text_value,
                "method": "parser",
            }
    if fact.predicate in ENTITY_TYPE_OF_OBJECT:
        entity = resolve_entity(
            session,
            user_id,
            name=text_value,
            entity_type=ENTITY_TYPE_OF_OBJECT[fact.predicate],
            email=None,
            is_self=False,
            now=now,
        )
        return {"type": "entity", "entity_id": str(entity.id), "name": entity.display_name}
    return {"type": "text", "text": text_value}


@router.post("/facts/{fact_id}/corrections", response_model=FactOut)
def correct_fact(
    fact_id: UUID,
    body: CorrectionIn,
    ctx: ConsentedDep,
    engine: EngineDep,
    clock: ClockDep,
    response: Response,
    if_match: Annotated[str | None, Header()] = None,
) -> FactOut:
    """The user's value becomes current (``user_correction``); every earlier version stays in
    the history as superseded. Send ``If-Match`` with the fact's ETag to avoid overwriting a
    change you have not seen (412 on a mismatch)."""
    now = clock.now()
    with tenant_transaction(engine, ctx.user_id) as session:
        fact = session.scalar(select(Fact).where(Fact.id == fact_id).with_for_update())
        if fact is None:
            raise ProblemError(404, ErrorCode.NOT_FOUND, "no such fact")
        if body.value is None:
            raise ProblemError(422, ErrorCode.VALIDATION_FAILED, "value is required")
        if if_match is not None and if_match.removeprefix("W/") != _etag(fact.row_version):
            raise ProblemError(412, ErrorCode.PRECONDITION_FAILED, "the fact changed; reload it")
        if (
            fact.group_status == "unresolved"
            and fact.current_version_id is None
            and not session.scalar(
                select(FactVersion.id).where(
                    FactVersion.fact_id == fact.id, FactVersion.claim_status != "deleted"
                )
            )
        ):
            raise ProblemError(409, ErrorCode.CONFLICT, "this fact was deleted")
        user = session.get(User, ctx.user_id)
        timezone = user.timezone if user else "UTC"
        value = _corrected_value(
            session, fact, body.value, user_id=ctx.user_id, timezone=timezone, now=now
        )
        display = str(value.get("name") or body.value)
        applied = apply_correction(
            session,
            fact,
            value=value,
            value_display=display,
            note=body.note,
            timezone=timezone,
            now=now,
        )
        write_audit(
            session,
            at=now,
            actor=Actor.USER,
            action="fact.corrected",
            user_id=ctx.user_id,
            target_type="fact",
            target_id=str(fact.id),
            details={"version_id": str(applied.version.id), "superseded": len(applied.changed)},
        )
        out = _fact_out(session, fact, include_history=True, now=now)
    if out is None:
        raise ProblemError(404, ErrorCode.NOT_FOUND, "no such fact")
    response.headers["ETag"] = _etag(out.row_version)
    return out


@router.delete("/facts/{fact_id}", status_code=204)
def delete_fact_route(
    fact_id: UUID, ctx: ConsentedDep, engine: EngineDep, clock: ClockDep
) -> Response:
    """Forget a fact: its content is removed from every version at once and the same claim is
    not learned again from later documents (a claim-key tombstone)."""
    now = clock.now()
    with tenant_transaction(engine, ctx.user_id) as session:
        fact = session.scalar(select(Fact).where(Fact.id == fact_id).with_for_update())
        if fact is None:
            raise ProblemError(404, ErrorCode.NOT_FOUND, "no such fact")
        count = delete_fact(session, fact, now)
        write_audit(
            session,
            at=now,
            actor=Actor.USER,
            action="fact.deleted",
            user_id=ctx.user_id,
            target_type="fact",
            target_id=str(fact.id),
            details={"versions": count},
        )
    return Response(status_code=204)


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
