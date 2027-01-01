"""What the assistant remembers, with its evidence; corrections, forgetting and the
confirmation queue (MVP1 4 and 5); confirming and pinning a memory (MC4).

Every fact and commitment is returned with the exact text it came from. Only evidence that is
still usable counts (``fact_version_eligible``: active item, eligible source, not deleted).
"""

from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from autonoetic_contracts.errors import ErrorCode
from autonoetic_contracts.ids import uuid7
from fastapi import APIRouter, Header, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from autonoetic.api.deps import ClockDep, ConsentedDep, EngineDep
from autonoetic.api.errors import ProblemError
from autonoetic.api.idempotency import IdempotentDep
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
    FeedbackEvent,
    SourceItem,
)
from autonoetic.identity.features import canonical_id
from autonoetic.memory.confirmations import (
    EvidenceUnavailableError,
    ProposalNotFoundError,
    ProposalNotPendingError,
    decide,
    pending,
)
from autonoetic.memory.items import KINDS, memory_items
from autonoetic.memory.user_actions import (
    FactDeletedError,
    NothingToConfirmError,
    StaleFactError,
    confirm,
    correct,
    forget,
    pin,
    undo,
)
from autonoetic.world_state.corrections import (
    CorrectionNotFoundError,
    FactChangedSinceError,
    UndoExpiredError,
    undoable,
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
    # observation, asserted_fact, inference, preference or prediction (REQ-4.10-03)
    info_type: str
    claim_status: str
    claim_stability: str
    verification: str
    retention_tier: str
    confidence: float
    source_authority: str
    selection_reason_code: str
    selection_reason_detail: str | None
    created_by: str
    evidence_time: datetime
    valid_from: datetime | None = None
    valid_until: datetime | None
    stale_after: datetime | None
    evidence: list[EvidenceOut]


class FactOut(BaseModel):
    id: UUID
    subject: EntityOut
    predicate: str
    qualifier: str | None
    group_status: str
    pinned: bool
    pinned_at: datetime | None
    row_version: int
    versions: list[FactVersionOut]
    # The correction that is current and can still be undone, and until when (REQ-4.7-17).
    undo_correction_id: UUID | None = None
    undo_until: datetime | None = None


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
    goal_id: UUID | None = None  # the draft goal a confirmed goal became (MVP3 M3-05)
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
                info_type=version.info_type,
                claim_status=version.claim_status,
                claim_stability=version.claim_stability,
                verification=version.verification,
                retention_tier=version.retention_tier,
                confidence=version.confidence,
                source_authority=version.source_authority,
                selection_reason_code=version.selection_reason_code,
                selection_reason_detail=version.selection_reason_detail,
                created_by=version.created_by,
                evidence_time=version.evidence_time,
                valid_from=version.valid_from,
                valid_until=version.valid_until,
                stale_after=version.stale_after,
                evidence=evidence,
            )
        )
    subject = _entity_out(session.get(Entity, canonical_id(session, fact.subject_entity_id)))
    if not versions or subject is None:
        return None
    undo_row = undoable(session, fact, now)
    return FactOut(
        id=fact.id,
        subject=subject,
        predicate=fact.predicate,
        qualifier=fact.qualifier_key,
        group_status=fact.group_status,
        pinned=fact.pinned_at is not None,
        pinned_at=fact.pinned_at,
        row_version=fact.row_version,
        versions=versions,
        undo_correction_id=undo_row.id if undo_row else None,
        undo_until=undo_row.undo_until if undo_row else None,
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


class MemorySourceOut(BaseModel):
    source_id: UUID
    name: str
    source_type: str


class MemoryItemOut(BaseModel):
    """One thing the assistant remembers (REQ-4.11-01)."""

    kind: Literal["fact", "preference", "interest", "observation", "document_summary"]
    id: UUID  # the fact version, observation, preference or document
    text: str
    at: datetime  # when it was observed or last reinforced; a document: when it was added
    info_type: str | None = None
    fact_id: UUID | None = None
    document_id: UUID | None = None
    sources: list[MemorySourceOut] = []


@router.get("/items", response_model=list[MemoryItemOut])
def list_memory_items(
    ctx: ConsentedDep,
    engine: EngineDep,
    clock: ClockDep,
    kind: Annotated[
        list[Literal["fact", "preference", "interest", "observation", "document_summary"]] | None,
        Query(),
    ] = None,
    source_id: UUID | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
) -> list[MemoryItemOut]:
    """Everything remembered, newest first: facts, preferences, interests, observations and a
    summary line per document, filtered by kind (repeat it for several), by the source it came
    from, and by period (``since`` inclusive, ``until`` exclusive)."""
    if (since and since.tzinfo is None) or (until and until.tzinfo is None):
        raise ProblemError(422, ErrorCode.VALIDATION_FAILED, "Enter the time with its time zone.")
    with tenant_transaction(engine, ctx.user_id) as session:
        items = memory_items(
            session,
            now=clock.now(),
            kinds=frozenset(kind or KINDS),
            source_id=source_id,
            since=since,
            until=until,
        )
    return [
        MemoryItemOut(
            kind=i.kind,
            id=i.id,
            text=i.text,
            at=i.at,
            info_type=i.info_type,
            fact_id=i.fact_id,
            document_id=i.document_id,
            sources=[MemorySourceOut(**vars(s)) for s in i.sources],
        )
        for i in items
    ]


def _etag(row_version: int) -> str:
    return f'"{row_version}"'


def _expected(if_match: str | None) -> int | None:
    """The row version an ``If-Match`` names (-1, never matching, if it names none)."""
    if if_match is None:
        return None
    raw = if_match.removeprefix("W/").strip('"')
    return int(raw) if raw.isdigit() else -1


def _locked_fact(session: Session, fact_id: UUID) -> Fact:
    fact = session.scalar(select(Fact).where(Fact.id == fact_id).with_for_update())
    if fact is None:  # RLS: another user's fact is simply not found
        raise ProblemError(
            404, ErrorCode.NOT_FOUND, "This fact doesn't exist or was deleted. Reload the page."
        )
    return fact


def _owned_fact(session: Session, fact_id: UUID) -> Fact:
    fact = session.get(Fact, fact_id)  # RLS: another user's fact is simply not found
    if fact is None:
        raise ProblemError(
            404, ErrorCode.NOT_FOUND, "This fact doesn't exist or was deleted. Reload the page."
        )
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
        raise ProblemError(
            404, ErrorCode.NOT_FOUND, "This fact doesn't exist or was deleted. Reload the page."
        )
    response.headers["ETag"] = _etag(out.row_version)
    return out


def _check_valid_time(start: datetime | None, end: datetime | None) -> None:
    if any(t is not None and t.tzinfo is None for t in (start, end)):
        raise ProblemError(422, ErrorCode.VALIDATION_FAILED, "Enter the time with its time zone.")
    if start is not None and end is not None and end <= start:
        raise ProblemError(
            422, ErrorCode.VALIDATION_FAILED, "The end date must be after the start date."
        )


class CorrectionIn(BaseModel):
    # Optional so that an unknown or foreign fact is a 404 before the body is checked.
    value: Annotated[str, Field(min_length=1, max_length=500)] | None = None
    note: Annotated[str, Field(max_length=300)] | None = None
    # When the corrected value holds (REQ-4.11-03), with a time zone offset. Left out: from now
    # on, until the fact's own rule says it lapses (a date passed, say).
    valid_from: datetime | None = None
    valid_until: datetime | None = None


@router.post("/facts/{fact_id}/corrections", response_model=FactOut, dependencies=[IdempotentDep])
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
        fact = _locked_fact(session, fact_id)
        if body.value is None:
            raise ProblemError(422, ErrorCode.VALIDATION_FAILED, "Enter the value that is right.")
        _check_valid_time(body.valid_from, body.valid_until)
        expected = _expected(if_match)
        try:
            correct(
                session,
                user_id=ctx.user_id,
                fact=fact,
                value=body.value,
                note=body.note,
                now=now,
                expected_row_version=expected,
                valid_from=body.valid_from,
                valid_until=body.valid_until,
            )
        except StaleFactError as exc:
            raise ProblemError(
                412, ErrorCode.PRECONDITION_FAILED, "the fact changed; reload it"
            ) from exc
        except FactDeletedError as exc:
            raise ProblemError(409, ErrorCode.CONFLICT, "this fact was deleted") from exc
        out = _fact_out(session, fact, include_history=True, now=now)
    if out is None:
        raise ProblemError(
            404, ErrorCode.NOT_FOUND, "This fact doesn't exist or was deleted. Reload the page."
        )
    response.headers["ETag"] = _etag(out.row_version)
    return out


@router.post(
    "/corrections/{correction_id}/undo", response_model=FactOut, dependencies=[IdempotentDep]
)
def undo_correction(
    correction_id: UUID, ctx: ConsentedDep, engine: EngineDep, clock: ClockDep, response: Response
) -> FactOut:
    """Undo a correction within 10 minutes of making it (REQ-4.7-17): the value it replaced is
    current again and the correction stays in the history (``CORRECTION_UNDONE``). 409 when the
    ten minutes have passed, it was already undone, or the fact changed since."""
    now = clock.now()
    with tenant_transaction(engine, ctx.user_id) as session:
        try:
            fact = undo(session, user_id=ctx.user_id, correction_id=correction_id, now=now)
        except CorrectionNotFoundError as exc:
            raise ProblemError(
                404,
                ErrorCode.NOT_FOUND,
                "This correction doesn't exist or was deleted. Reload the page.",
            ) from exc
        except UndoExpiredError as exc:
            raise ProblemError(
                409, ErrorCode.CONFLICT, "this correction can no longer be undone"
            ) from exc
        except FactChangedSinceError as exc:
            raise ProblemError(
                409, ErrorCode.CONFLICT, "the fact changed after the correction; reload it"
            ) from exc
        out = _fact_out(session, fact, include_history=True, now=now)
    if out is None:
        raise ProblemError(
            404, ErrorCode.NOT_FOUND, "This fact doesn't exist or was deleted. Reload the page."
        )
    response.headers["ETag"] = _etag(out.row_version)
    return out


class ConfirmIn(BaseModel):
    # The version to confirm: the current one when omitted, or one of the disputed versions
    # (the user settles a conflict by confirming the value they know is right).
    version_id: UUID | None = None


@router.post("/facts/{fact_id}/confirm", response_model=FactOut, dependencies=[IdempotentDep])
def confirm_fact(
    fact_id: UUID,
    ctx: ConsentedDep,
    engine: EngineDep,
    clock: ClockDep,
    response: Response,
    body: ConfirmIn | None = None,
    if_match: Annotated[str | None, Header()] = None,
) -> FactOut:
    """The user confirms a memory (REQ-4.11-04): the version becomes ``user_confirmed``, so
    passive evidence can no longer replace it; later documents can only dispute it, or, when
    authoritative and newer, ask the user again. Audited and recorded as ``confirm`` feedback.
    Send ``If-Match`` with the fact's ETag (412 on a mismatch). Confirming a confirmed current
    version changes nothing."""
    now = clock.now()
    with tenant_transaction(engine, ctx.user_id) as session:
        fact = _locked_fact(session, fact_id)
        try:
            applied = confirm(
                session,
                user_id=ctx.user_id,
                fact=fact,
                now=now,
                version_id=body.version_id if body else None,
                expected_row_version=_expected(if_match),
            )
        except StaleFactError as exc:
            raise ProblemError(
                412, ErrorCode.PRECONDITION_FAILED, "the fact changed; reload it"
            ) from exc
        except FactDeletedError as exc:
            raise ProblemError(409, ErrorCode.CONFLICT, "this fact was deleted") from exc
        except NothingToConfirmError as exc:
            raise ProblemError(
                409, ErrorCode.CONFLICT, "choose a current or disputed version to confirm"
            ) from exc
        event_id = uuid7(now)
        result = {
            "fact_version_id": str(applied.version.id),
            "reason": applied.reason,
            "row_version": fact.row_version,
        }
        session.add(
            FeedbackEvent(
                id=event_id,
                user_id=ctx.user_id,
                client_event_id=f"memory-confirm:{event_id}",
                target_type="fact",
                target_id=fact.id,
                citation_ref=None,
                feedback_type="confirm",
                payload={"version_id": str(body.version_id)} if body and body.version_id else {},
                handler_status="applied",
                response={"result": result},
                created_at=now,
                handled_at=now,
            )
        )
        out = _fact_out(session, fact, include_history=True, now=now)
    if out is None:
        raise ProblemError(
            404, ErrorCode.NOT_FOUND, "This fact doesn't exist or was deleted. Reload the page."
        )
    response.headers["ETag"] = _etag(out.row_version)
    return out


def _pin(
    fact_id: UUID,
    pinned: bool,
    ctx: ConsentedDep,
    engine: EngineDep,
    clock: ClockDep,
    response: Response,
    if_match: str | None,
) -> FactOut:
    now = clock.now()
    with tenant_transaction(engine, ctx.user_id) as session:
        fact = _locked_fact(session, fact_id)
        try:
            pin(
                session,
                user_id=ctx.user_id,
                fact=fact,
                pinned=pinned,
                now=now,
                expected_row_version=_expected(if_match),
            )
        except StaleFactError as exc:
            raise ProblemError(
                412, ErrorCode.PRECONDITION_FAILED, "the fact changed; reload it"
            ) from exc
        except FactDeletedError as exc:
            raise ProblemError(409, ErrorCode.CONFLICT, "this fact was deleted") from exc
        out = _fact_out(session, fact, include_history=True, now=now)
    if out is None:
        raise ProblemError(
            404, ErrorCode.NOT_FOUND, "This fact doesn't exist or was deleted. Reload the page."
        )
    response.headers["ETag"] = _etag(out.row_version)
    return out


@router.post("/facts/{fact_id}/pin", response_model=FactOut, dependencies=[IdempotentDep])
def pin_fact(
    fact_id: UUID,
    ctx: ConsentedDep,
    engine: EngineDep,
    clock: ClockDep,
    response: Response,
    if_match: Annotated[str | None, Header()] = None,
) -> FactOut:
    """Pin a memory (REQ-4.11-08): it stays durable until it is unpinned or deleted. A pin
    never changes which version is current or what retrieval may use. Audited."""
    return _pin(fact_id, True, ctx, engine, clock, response, if_match)


@router.post("/facts/{fact_id}/unpin", response_model=FactOut, dependencies=[IdempotentDep])
def unpin_fact(
    fact_id: UUID,
    ctx: ConsentedDep,
    engine: EngineDep,
    clock: ClockDep,
    response: Response,
    if_match: Annotated[str | None, Header()] = None,
) -> FactOut:
    """Remove the pin. Audited."""
    return _pin(fact_id, False, ctx, engine, clock, response, if_match)


@router.delete("/facts/{fact_id}", status_code=204, dependencies=[IdempotentDep])
def delete_fact_route(
    fact_id: UUID, ctx: ConsentedDep, engine: EngineDep, clock: ClockDep
) -> Response:
    """Forget a fact: its content is removed from every version at once and the same claim is
    not learned again from later documents (a claim-key tombstone)."""
    with tenant_transaction(engine, ctx.user_id) as session:
        fact = _locked_fact(session, fact_id)
        forget(session, user_id=ctx.user_id, fact=fact, now=clock.now())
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
                session.get(Entity, canonical_id(session, commitment.owner_entity_id))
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
        raise ProblemError(
            404,
            ErrorCode.NOT_FOUND,
            "This confirmation doesn't exist or was deleted. Reload the page.",
        ) from exc
    except ProposalNotPendingError as exc:
        raise ProblemError(409, ErrorCode.CONFLICT, "this item was already decided") from exc
    except EvidenceUnavailableError as exc:
        raise ProblemError(409, ErrorCode.CONFLICT, str(exc)) from exc
    return DecisionOut(
        proposal_id=result.proposal_id,
        status=result.status,
        fact_version_id=result.fact_version_id,
        commitment_id=result.commitment_id,
        goal_id=result.goal_id,
        reason=result.reason,
    )


@router.post(
    "/confirmations/{proposal_id}/confirm", response_model=DecisionOut, dependencies=[IdempotentDep]
)
def confirm_proposal(
    proposal_id: UUID, ctx: ConsentedDep, engine: EngineDep, clock: ClockDep
) -> DecisionOut:
    """The user confirms an item: a claim becomes a ``user_confirmed`` fact version, a goal a
    draft goal (``goal_id``)."""
    return _decide(proposal_id, True, ctx, engine, clock)


@router.post(
    "/confirmations/{proposal_id}/reject", response_model=DecisionOut, dependencies=[IdempotentDep]
)
def reject_proposal(
    proposal_id: UUID, ctx: ConsentedDep, engine: EngineDep, clock: ClockDep
) -> DecisionOut:
    return _decide(proposal_id, False, ctx, engine, clock)
