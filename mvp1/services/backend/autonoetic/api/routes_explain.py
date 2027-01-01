"""Why this answer and Why-not (MVP2 6; REQ-4.10-05 to -07; wireframes §15).

``GET /answers/{message_id}/explanation``: the evidence an answer used (each item revalidated
now; injection-flagged items carry a warning), the graph paths that connected it with a citation
on every edge, the retrievers that ran, ``graph_unavailable``, the disclosures, the blocked
counts and the Why-not links.

``GET /why-not/{evidence_kind}/{evidence_ref}``: the recorded alternatives to one cited item (a
fact's earlier values or runner-ups with the recorded reason; the passage in a document's other
versions) with their eligible sources. 404 when the item is no longer eligible or nothing was
recorded: there is then no Why-not.

Both are read from recorded data in the user's tenant transaction and make zero model calls
(``model_calls`` is always 0).
"""

from typing import Literal
from uuid import UUID

from autonoetic_contracts.errors import ErrorCode
from fastapi import APIRouter
from pydantic import BaseModel

from autonoetic.api.deps import ClockDep, ConsentedDep, EngineDep
from autonoetic.api.errors import ProblemError
from autonoetic.db.engine import tenant_transaction
from autonoetic.evidence.explain import explanation, why_not

router = APIRouter(prefix="/api/v1")

EvidenceKind = Literal["chunk", "fact_version", "calendar_event", "commitment", "goal"]


class ExplanationCitationOut(BaseModel):
    kind: EvidenceKind
    ref: UUID
    label: str | None = None  # the evidence label in the answer (E1...), when it was packaged


class PathNodeOut(BaseModel):
    label: str  # Person, Organization, Project, Course, Topic, Document, Event, Commitment
    id: UUID
    name: str


class PathStepOut(BaseModel):
    rel: str
    source: PathNodeOut
    target: PathNodeOut
    claim_status: str
    citations: list[ExplanationCitationOut]  # every edge carries its own citation (REQ-4.10-06)


class GraphPathOut(BaseModel):
    steps: list[PathStepOut]
    via: Literal["neo4j", "postgres"]


class ExplainedClaimOut(BaseModel):
    index: int
    text: str
    labels: list[str]
    flagged_only: bool  # never true: grounding rejects a claim only flagged evidence supports


class ExplainedEvidenceOut(BaseModel):
    label: str
    kind: EvidenceKind
    ref: UUID
    cited: bool
    title: str
    version_no: int | None = None
    is_current_version: bool | None = None
    value: str | None = None
    source_type: str | None = None
    authority: str | None = None
    freshness_state: str | None = None
    info_type: str | None = None
    retrievers: list[str] = []
    reasons: list[str] = []  # reason codes (retrieved_by_graph, current_value, ...)
    flagged: bool = False
    untrusted: bool = False
    warning: Literal["injection_flagged"] | None = None


class BlockedOut(BaseModel):
    reason: str
    unit: Literal["source", "item"]
    count: int


class WhyNotLinkOut(BaseModel):
    label: str
    kind: EvidenceKind
    ref: UUID


class ExplanationOut(BaseModel):
    message_id: UUID
    status: str | None
    claims: list[ExplainedClaimOut]
    evidence: list[ExplainedEvidenceOut]
    withheld: int  # packaged items no longer eligible: counted, never shown
    paths: list[GraphPathOut]
    paths_dropped: int
    retrievers: list[str]
    flags: list[str]  # graph_unavailable: the paths came from PostgreSQL (REQ-4.8-09)
    disclosures: list[str]
    blocked: list[BlockedOut]
    why_not: list[WhyNotLinkOut]
    model_calls: int


class WhyNotSourceOut(BaseModel):
    kind: Literal["chunk"]
    ref: UUID
    title: str
    version_no: int
    is_current_version: bool


class WhyNotAlternativeOut(BaseModel):
    kind: Literal["chunk", "fact_version"]
    ref: UUID
    relation: Literal["replaced", "runner_up", "current"]
    reason_code: str | None = None  # the recorded reason the chosen item won
    value: str | None = None  # facts
    claim_status: str | None = None
    valid_from: str | None = None
    valid_until: str | None = None
    evidence_time: str | None = None
    by_you: bool = False
    sources: list[WhyNotSourceOut] = []
    title: str | None = None  # chunks: the document version
    version_no: int | None = None
    is_current_version: bool | None = None
    added_at: str | None = None


class WhyNotChosenOut(BaseModel):
    value: str | None = None
    claim_status: str | None = None
    reason_code: str | None = None
    title: str | None = None
    version_no: int | None = None
    is_current_version: bool | None = None
    added_at: str | None = None


class WhyNotOut(BaseModel):
    kind: Literal["chunk", "fact_version"]
    ref: UUID
    chosen: WhyNotChosenOut
    alternatives: list[WhyNotAlternativeOut]
    model_calls: int


NO_EXPLANATION = "No such answer."
NO_WHY_NOT = "Nothing was recorded instead of this evidence."


@router.get("/answers/{message_id}/explanation", response_model=ExplanationOut)
def get_explanation(
    message_id: UUID, ctx: ConsentedDep, engine: EngineDep, clock: ClockDep
) -> ExplanationOut:
    with tenant_transaction(engine, ctx.user_id) as session:
        found = explanation(session, message_id, clock.now())
    if found is None:
        raise ProblemError(404, ErrorCode.NOT_FOUND, NO_EXPLANATION)
    return ExplanationOut.model_validate(found)


@router.get("/why-not/{evidence_kind}/{evidence_ref}", response_model=WhyNotOut)
def get_why_not(
    evidence_kind: EvidenceKind,
    evidence_ref: UUID,
    ctx: ConsentedDep,
    engine: EngineDep,
    clock: ClockDep,
) -> WhyNotOut:
    with tenant_transaction(engine, ctx.user_id) as session:
        found = why_not(session, evidence_kind, evidence_ref, clock.now())
    if found is None:
        raise ProblemError(404, ErrorCode.NOT_FOUND, NO_WHY_NOT)
    return WhyNotOut.model_validate(found)
