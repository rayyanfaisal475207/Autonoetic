"""People and identity review (MVP2 1; REQ-4.8-05, -06, -12; SDS §8.3 Identity).

* ``GET /entities`` — the user's people (merged-away entities are not listed; they read as the
  person they were merged into).
* ``GET /entities/{entity_id}`` — one person: aliases with the sources that gave them, the
  sources, cited attributes (current facts with their evidence count) and relationships, the
  people merged into them and the merge history. An ID that was merged away returns the person
  it leads to, with ``redirected_from``. There is **no free-form summary** of a person
  anywhere (REQ-4.12-14): only aliases, cited facts and relationships.
* ``POST /entities/{entity_id}/merge`` ``{merge_entity_id}`` — merge another person into this
  one (the user's own entity always survives); ``POST /entities/{entity_id}/unmerge`` — undo the
  merge that redirected this entity.
* ``DELETE /entities/{entity_id}`` — delete a person through the deletion process, with zero
  residue (TC-4.8-05).
* ``GET /identity-review`` and ``POST /identity-review/{candidate_id}``
  ``{decision: same | different | not_sure}`` — the review queue.

Foreign or unknown IDs are 404 (RLS), like every other route.
"""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from autonoetic_contracts.errors import ErrorCode
from fastapi import APIRouter, Query
from pydantic import BaseModel
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from autonoetic.api.deps import ClockDep, ConsentedDep, EngineDep, GraphDep
from autonoetic.api.errors import ProblemError
from autonoetic.api.idempotency import IdempotentDep
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import (
    Entity,
    EntityAlias,
    EntityRedirect,
    Fact,
    FactVersion,
    FactVersionEvidence,
    IdentityCandidate,
    Source,
    SourceItem,
)
from autonoetic.deletion.graph import GraphEntityDeletion
from autonoetic.deletion.person import (
    PersonNotDeletableError,
    PersonNotFoundError,
    delete_person,
)
from autonoetic.identity.features import canonical_id, member_ids
from autonoetic.identity.merge import MergeError, merge_entities, merge_history, unmerge_entity
from autonoetic.identity.resolver import questions
from autonoetic.identity.review import ReviewError, answer, queue

router = APIRouter(prefix="/api/v1")

RELATION_PREDICATES = ("supervised_by", "member_of", "works_on")
LIST_LIMIT = 500
SOURCE_LIMIT = 50


class AliasSourceOut(BaseModel):
    source_type: str
    count: int


class AliasOut(BaseModel):
    alias_type: Literal["name", "email", "handle", "github_login", "jira_account"]
    value: str
    verified: bool
    is_role_account: bool
    sources: list[AliasSourceOut]


class EntitySourceOut(BaseModel):
    item_id: UUID
    title: str
    item_kind: str
    source_type: str


class AttributeOut(BaseModel):
    """A current fact about the person, with how many evidence spans support it."""

    fact_id: UUID
    predicate: str
    qualifier: str | None
    value: str
    claim_status: str
    evidence_count: int


class RelationshipOut(BaseModel):
    fact_id: UUID
    predicate: str
    direction: Literal["outgoing", "incoming"]
    other_entity_id: UUID | None
    other_name: str
    claim_status: str
    evidence_count: int


class MergedEntityOut(BaseModel):
    id: UUID
    display_name: str
    merged_at: datetime
    decision_id: UUID


class DecisionOut(BaseModel):
    id: UUID
    decision: Literal["merge", "unmerge"]
    actor: Literal["system", "user"]
    reason_code: str
    entity_ids: list[UUID]
    created_at: datetime


class EntitySummaryOut(BaseModel):
    id: UUID
    display_name: str
    entity_type: str
    is_self: bool
    emails: list[str]
    alias_count: int
    merged_count: int
    open_reviews: int


class EntityDetailOut(BaseModel):
    id: UUID
    display_name: str
    entity_type: str
    is_self: bool
    status: str
    redirected_from: UUID | None
    aliases: list[AliasOut]
    sources: list[EntitySourceOut]
    attributes: list[AttributeOut]
    relationships: list[RelationshipOut]
    merged_entities: list[MergedEntityOut]
    history: list[DecisionOut]


class MergeIn(BaseModel):
    # Optional so that an unknown or foreign entity is a 404 before the body is checked.
    merge_entity_id: UUID | None = None


class PersonDeletionOut(BaseModel):
    request_id: UUID
    status: str
    residue: dict[str, int]


class ReviewPersonOut(BaseModel):
    id: UUID
    display_name: str
    names: list[str]
    emails: list[str]
    source_types: list[str]


class ReviewItemOut(BaseModel):
    id: UUID
    status: str
    answer: Literal["same", "different", "not_sure"] | None
    score: float
    band: str
    policy_version: str
    source_type: str
    context_overlap: bool
    email_domain_match: bool
    suppressed_until: datetime | None
    created_at: datetime
    # The pairs that join the same entities are one question (M3-22b): the oldest open pair's
    # id, shared by every pair of the question; null once the pair is answered.
    question_id: UUID | None = None
    first: ReviewPersonOut | None
    second: ReviewPersonOut | None


class ReviewAnswerIn(BaseModel):
    # Optional so that an unknown or foreign candidate is a 404 before the body is checked.
    decision: Literal["same", "different", "not_sure"] | None = None


# --- reading ----------------------------------------------------------------------------------


def _aliases(session: Session, ids: list[UUID]) -> list[EntityAlias]:
    return list(
        session.scalars(
            select(EntityAlias)
            .where(EntityAlias.entity_id.in_(ids))
            .order_by(EntityAlias.alias_type, EntityAlias.value_normalized)
        )
    )


def _alias_out(rows: list[EntityAlias]) -> list[AliasOut]:
    grouped: dict[tuple[str, str], list[EntityAlias]] = {}
    for row in rows:
        grouped.setdefault((row.alias_type, row.value_hash), []).append(row)
    out = []
    for (alias_type, _), group in grouped.items():
        counts: dict[str, int] = {}
        for row in group:
            counts[row.source_type] = counts.get(row.source_type, 0) + 1
        display = min(group, key=lambda r: (r.created_at, r.value_display)).value_display
        out.append(
            AliasOut(
                alias_type=alias_type,
                value=display,
                verified=any(r.verified for r in group),
                is_role_account=any(r.is_role_account for r in group),
                sources=[AliasSourceOut(source_type=k, count=v) for k, v in sorted(counts.items())],
            )
        )
    return sorted(out, key=lambda a: (a.alias_type != "name", a.alias_type, a.value.casefold()))


def _sources(session: Session, rows: list[EntityAlias]) -> list[EntitySourceOut]:
    item_ids = sorted({r.source_item_id for r in rows if r.source_item_id}, key=str)
    if not item_ids:
        return []
    found = session.execute(
        select(SourceItem.id, SourceItem.title, SourceItem.item_kind, Source.source_type)
        .join(Source, Source.id == SourceItem.source_id)
        .where(SourceItem.id.in_(item_ids), SourceItem.status == "active")
        .order_by(SourceItem.last_seen_at.desc(), SourceItem.id)
        .limit(SOURCE_LIMIT)
    ).all()
    return [EntitySourceOut(item_id=i, title=t, item_kind=k, source_type=s) for i, t, k, s in found]


def _eligible(session: Session, version_id: UUID, now: datetime) -> bool:
    return bool(
        session.execute(
            text("SELECT retrieval_eligible('fact_version', :v, 'chat', false, :t)"),
            {"v": version_id, "t": now},
        ).scalar_one()
    )


def _evidence_count(session: Session, version_id: UUID) -> int:
    return int(
        session.scalar(
            select(func.count())
            .select_from(FactVersionEvidence)
            .where(
                FactVersionEvidence.fact_version_id == version_id,
                FactVersionEvidence.role == "supports",
            )
        )
        or 0
    )


def _current(session: Session, fact: Fact, now: datetime) -> FactVersion | None:
    if fact.current_version_id is None:
        return None
    version = session.get(FactVersion, fact.current_version_id)
    if version is None or not _eligible(session, version.id, now):
        return None
    if version.created_by != "user" and _evidence_count(session, version.id) == 0:
        return None  # nothing uncited is ever shown about a person
    return version


def _attributes_and_relationships(
    session: Session, ids: list[UUID], now: datetime
) -> tuple[list[AttributeOut], list[RelationshipOut]]:
    attributes: list[AttributeOut] = []
    relationships: list[RelationshipOut] = []
    for fact in session.scalars(
        select(Fact).where(Fact.subject_entity_id.in_(ids)).order_by(Fact.predicate, Fact.id)
    ):
        version = _current(session, fact, now)
        if version is None or version.value_display is None:
            continue
        evidence = _evidence_count(session, version.id)
        other = (version.value or {}).get("entity_id")
        if fact.predicate in RELATION_PREDICATES and other:
            target = session.get(Entity, canonical_id(session, UUID(str(other))))
            relationships.append(
                RelationshipOut(
                    fact_id=fact.id,
                    predicate=fact.predicate,
                    direction="outgoing",
                    other_entity_id=target.id if target else None,
                    other_name=target.display_name if target else version.value_display,
                    claim_status=version.claim_status,
                    evidence_count=evidence,
                )
            )
            continue
        attributes.append(
            AttributeOut(
                fact_id=fact.id,
                predicate=fact.predicate,
                qualifier=fact.qualifier_key,
                value=version.value_display,
                claim_status=version.claim_status,
                evidence_count=evidence,
            )
        )
    naming = FactVersion.value["entity_id"].astext.in_([str(i) for i in ids])
    for version in session.scalars(
        select(FactVersion).where(naming, FactVersion.claim_status.in_(("current", "disputed")))
    ):
        about = session.get(Fact, version.fact_id)
        if about is None or about.subject_entity_id in ids or _current(session, about, now) is None:
            continue
        if about.current_version_id != version.id:
            continue
        subject = session.get(Entity, canonical_id(session, about.subject_entity_id))
        if subject is None:
            continue
        relationships.append(
            RelationshipOut(
                fact_id=about.id,
                predicate=about.predicate,
                direction="incoming",
                other_entity_id=subject.id,
                other_name=subject.display_name,
                claim_status=version.claim_status,
                evidence_count=_evidence_count(session, version.id),
            )
        )
    relationships.sort(key=lambda r: (r.direction, r.predicate, r.other_name, str(r.fact_id)))
    return attributes, relationships


def _detail(
    session: Session, entity_id: UUID, now: datetime, *, requested: UUID | None = None
) -> EntityDetailOut:
    entity = session.get(Entity, canonical_id(session, entity_id))
    if entity is None or entity.status == "deleted":
        raise ProblemError(404, ErrorCode.NOT_FOUND)
    ids = member_ids(session, entity.id)
    aliases = _aliases(session, ids)
    attributes, relationships = _attributes_and_relationships(session, ids, now)
    merged = []
    for redirect in session.scalars(
        select(EntityRedirect)
        .where(EntityRedirect.to_entity_id == entity.id)
        .order_by(EntityRedirect.created_at, EntityRedirect.from_entity_id)
    ):
        other = session.get(Entity, redirect.from_entity_id)
        if other is not None:
            merged.append(
                MergedEntityOut(
                    id=other.id,
                    display_name=other.display_name,
                    merged_at=redirect.created_at,
                    decision_id=redirect.decision_id,
                )
            )
    history = [
        DecisionOut(
            id=d.id,
            decision=d.decision,
            actor=d.actor,
            reason_code=d.reason_code,
            entity_ids=list(d.entity_ids),
            created_at=d.created_at,
        )
        for d in merge_history(session, ids)
    ]
    asked = requested if requested is not None else entity_id
    return EntityDetailOut(
        id=entity.id,
        display_name=entity.display_name,
        entity_type=entity.entity_type,
        is_self=entity.is_self,
        status=entity.status,
        redirected_from=asked if asked != entity.id else None,
        aliases=_alias_out(aliases),
        sources=_sources(session, aliases),
        attributes=attributes,
        relationships=relationships,
        merged_entities=merged,
        history=history,
    )


def _visible(session: Session, entity_id: UUID) -> Entity:
    entity = session.get(Entity, entity_id)
    if entity is None or entity.status == "deleted":
        raise ProblemError(404, ErrorCode.NOT_FOUND)
    return entity


@router.get("/entities")
def list_entities(
    ctx: ConsentedDep,
    engine: EngineDep,
    entity_type: Literal["person", "organization"] = "person",
    q: Annotated[str | None, Query(max_length=100)] = None,
) -> list[EntitySummaryOut]:
    with tenant_transaction(engine, ctx.user_id) as session:
        entities = list(
            session.scalars(
                select(Entity)
                .where(Entity.entity_type == entity_type, Entity.status == "active")
                .order_by(Entity.is_self.desc(), func.lower(Entity.display_name), Entity.id)
                .limit(LIST_LIMIT)
            )
        )
        out = []
        needle = q.casefold().strip() if q else ""
        open_pairs = list(
            session.execute(
                select(IdentityCandidate.entity_id, IdentityCandidate.candidate_entity_id).where(
                    IdentityCandidate.status == "needs_review"
                )
            )
        )
        for entity in entities:
            ids = member_ids(session, entity.id)
            aliases = _aliases(session, ids)
            values = {a.value_display.casefold() for a in aliases} | {
                entity.display_name.casefold()
            }
            if needle and not any(needle in v for v in values):
                continue
            emails = sorted({a.value_display for a in aliases if a.alias_type == "email"})
            out.append(
                EntitySummaryOut(
                    id=entity.id,
                    display_name=entity.display_name,
                    entity_type=entity.entity_type,
                    is_self=entity.is_self,
                    emails=emails,
                    alias_count=len({(a.alias_type, a.value_hash) for a in aliases}),
                    merged_count=len(ids) - 1,
                    open_reviews=sum(1 for a, b in open_pairs if a in ids or b in ids),
                )
            )
        return out


@router.get("/entities/{entity_id}")
def get_entity(
    entity_id: UUID, ctx: ConsentedDep, engine: EngineDep, clock: ClockDep
) -> EntityDetailOut:
    with tenant_transaction(engine, ctx.user_id) as session:
        _visible(session, entity_id)
        return _detail(session, entity_id, clock.now())


@router.post("/entities/{entity_id}/merge", dependencies=[IdempotentDep])
def merge_entity(
    entity_id: UUID, body: MergeIn, ctx: ConsentedDep, engine: EngineDep, clock: ClockDep
) -> EntityDetailOut:
    """Merge ``merge_entity_id``'s person into this one (both followed through earlier
    merges). The user's own entity is always the one kept."""
    now = clock.now()
    with tenant_transaction(engine, ctx.user_id) as session:
        _visible(session, entity_id)
        if body.merge_entity_id is None:
            raise ProblemError(422, ErrorCode.VALIDATION_FAILED, "Choose the person to merge.")
        _visible(session, body.merge_entity_id)
        try:
            decision = merge_entities(
                session, ctx.user_id, entity_id, body.merge_entity_id, now,
                actor="user", reason="USER_MERGE",
            )  # fmt: skip
        except MergeError as exc:
            raise ProblemError(409, ErrorCode.CONFLICT, exc.code) from exc
        return _detail(session, decision.entity_ids[1], now)


@router.post("/entities/{entity_id}/unmerge", dependencies=[IdempotentDep])
def unmerge(
    entity_id: UUID, ctx: ConsentedDep, engine: EngineDep, clock: ClockDep
) -> EntityDetailOut:
    """Undo the merge that redirected this entity: it is a person of its own again, with
    everything it had before the merge."""
    now = clock.now()
    with tenant_transaction(engine, ctx.user_id) as session:
        _visible(session, entity_id)
        try:
            unmerge_entity(session, ctx.user_id, entity_id, now, actor="user")
        except MergeError as exc:
            raise ProblemError(409, ErrorCode.CONFLICT, exc.code) from exc
        return _detail(session, entity_id, now)


@router.delete("/entities/{entity_id}")
def delete_entity(
    entity_id: UUID, ctx: ConsentedDep, engine: EngineDep, clock: ClockDep, graph: GraphDep
) -> PersonDeletionOut:
    """Delete a person, everyone merged into them and everything they were cited for."""
    with tenant_transaction(engine, ctx.user_id) as session:
        _visible(session, entity_id)
        try:
            result = delete_person(
                session,
                user_id=ctx.user_id,
                entity_id=entity_id,
                now=clock.now(),
                graph=GraphEntityDeletion(graph) if graph.enabled else None,
            )
        except PersonNotFoundError as exc:
            raise ProblemError(404, ErrorCode.NOT_FOUND) from exc
        except PersonNotDeletableError as exc:
            raise ProblemError(
                409, ErrorCode.CONFLICT, "You can't delete yourself from People."
            ) from exc
        return PersonDeletionOut(
            request_id=result.request_id, status=result.status, residue=result.residue
        )


# --- review -----------------------------------------------------------------------------------


def _person(session: Session, entity: Entity) -> ReviewPersonOut:
    aliases = _aliases(session, member_ids(session, entity.id))
    return ReviewPersonOut(
        id=entity.id,
        display_name=entity.display_name,
        names=sorted({a.value_display for a in aliases if a.alias_type == "name"}),
        emails=sorted({a.value_display for a in aliases if a.alias_type == "email"}),
        source_types=sorted({a.source_type for a in aliases}),
    )


def _review_out(
    session: Session,
    pair: IdentityCandidate,
    first: Entity | None,
    second: Entity | None,
    question_id: UUID | None = None,
) -> ReviewItemOut:
    features = pair.features or {}
    return ReviewItemOut(
        id=pair.id,
        status=pair.status,
        answer=pair.answer,
        score=round(pair.score, 4),
        band=pair.band,
        policy_version=pair.policy_version,
        source_type=pair.source_type,
        context_overlap=bool(features.get("context_overlap")),
        email_domain_match=bool(features.get("email_domain_match")),
        suppressed_until=pair.suppressed_until,
        created_at=pair.created_at,
        question_id=question_id,
        first=_person(session, first) if first else None,
        second=_person(session, second) if second else None,
    )


@router.get("/identity-review")
def review_queue(ctx: ConsentedDep, engine: EngineDep, clock: ClockDep) -> list[ReviewItemOut]:
    with tenant_transaction(engine, ctx.user_id) as session:
        return [
            _review_out(session, p.candidate, p.first, p.second, p.question_id)
            for p in queue(session, clock.now())
        ]


@router.post("/identity-review/{candidate_id}", dependencies=[IdempotentDep])
def answer_review(
    candidate_id: UUID,
    body: ReviewAnswerIn,
    ctx: ConsentedDep,
    engine: EngineDep,
    clock: ClockDep,
) -> ReviewItemOut:
    """Same person (merged), Different people (kept separate) or Not sure (kept separate,
    not asked again for 30 days)."""
    with tenant_transaction(engine, ctx.user_id) as session:
        if session.get(IdentityCandidate, candidate_id) is None:
            raise ProblemError(404, ErrorCode.NOT_FOUND)
        if body.decision is None:
            raise ProblemError(422, ErrorCode.VALIDATION_FAILED, "Choose an answer.")
        try:
            pair = answer(session, ctx.user_id, candidate_id, body.decision, clock.now())
        except ReviewError as exc:
            raise ProblemError(409, ErrorCode.CONFLICT, exc.code) from exc
        first = session.get(Entity, canonical_id(session, pair.entity_id))
        second = session.get(Entity, canonical_id(session, pair.candidate_entity_id))
        return _review_out(session, pair, first, second, questions(session).get(pair.id))
