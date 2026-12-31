"""Deleting a person (SRS REQ-4.8-12; TC-4.8-05; deletion orchestrator C34).

A person lives in PostgreSQL only (Chroma holds document chunks, not people; the documents that
name them are deleted as documents), so the deletion runs in one transaction through the
deletion process, like a conversation's: a ``deletion_requests`` row (scope ``entity``), the
cascade, a residue count per store, and ``completed`` only when nothing is left.

The cascade covers the person and every entity merged into them:

* facts about them, and fact versions that name them as a value (the fact keeps its other
  versions, and its current value is re-decided), with their evidence links;
* commitments they own or are owed, with their evidence links;
* extraction proposals that resolved to them or produced what is deleted;
* aliases, review candidates (and their feed items, withdrawn), redirects and identity
  decisions;
* answers and suggestion cards citing a deleted fact version or commitment are redacted or
  withdrawn, and stored replies are forgotten.

Their addresses are tombstoned (``entity_alias``), so a re-sync of the email or invite that
named them does not learn them again. A name alone is not tombstoned: a later document that
names someone with the same name is new evidence about whoever that is.

**Neo4j (MVP2 3):** the person's nodes (and every relationship on them) are removed from the
graph through ``GraphDeletion`` (:class:`autonoetic.deletion.graph.GraphEntityDeletion`), and
the graph residue is counted with PostgreSQL's (E12). With the capability off there is nothing
to remove (``graph: not_deployed``). With Neo4j down the graph residue is unknown, which counts
as residue: the ``neo4j`` task stays ``pending`` (``graph_unavailable``), the request is
``partially_failed``, the nodes' projection rows are flagged for the drain, and
:func:`autonoetic.deletion.graph.verify_graph_deletions` completes the request once the drain
has removed them.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID

from autonoetic_contracts.ids import uuid7
from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from autonoetic.answers.cleanup import REDACTED
from autonoetic.db.models import (
    ChatMessage,
    Commitment,
    CommitmentEvidence,
    DecisionTrace,
    DeletionRequest,
    DeletionTask,
    Entity,
    EntityAlias,
    EntityRedirect,
    ExtractionProposalRow,
    Fact,
    FactVersion,
    FactVersionEvidence,
    IdentityCandidate,
    IdentityDecision,
    MessageCitation,
    Suggestion,
    SuggestionEvidence,
    Tombstone,
)
from autonoetic.db.stored_responses import forget_stored_responses
from autonoetic.deletion.graph import UNAVAILABLE, encode, flag_unverified
from autonoetic.identity.features import canonical_id, member_ids
from autonoetic.identity.lock import lock_identity
from autonoetic.memory.cleanup import remove_entity_identity
from autonoetic.policy.audit import Actor, write_audit
from autonoetic.projection.graph.model import NodeLabel
from autonoetic.suggestions.service import withdraw
from autonoetic.world_state import recompute_after_removal


class PersonNotFoundError(Exception):
    pass


class PersonNotDeletableError(Exception):
    """The user's own entity, or an entity that is not a person."""


class GraphDeletion(Protocol):
    """Removes the entities' nodes and edges from the graph store; returns (removed, residue),
    residue ``None`` when the graph could not be asked (unknown, never zero)."""

    def delete_entities(self, user_id: UUID, entity_ids: list[UUID]) -> tuple[int, int | None]: ...


class NoGraph:
    """The graph store is not deployed (capability off): nothing to remove, nothing left."""

    enabled = False

    def delete_entities(self, user_id: UUID, entity_ids: list[UUID]) -> tuple[int, int | None]:
        return 0, 0


@dataclass(frozen=True)
class PersonDeletion:
    request_id: UUID
    status: str
    residue: dict[str, int]


def _count(session: Session, statement: object) -> int:
    return int(session.scalar(statement) or 0)  # type: ignore[call-overload]


def _rowcount(result: object) -> int:
    return int(getattr(result, "rowcount", 0) or 0)


def _naming(ids: list[UUID]) -> object:
    """Fact versions whose value names one of the entities."""
    return FactVersion.value["entity_id"].astext.in_([str(i) for i in ids])


def residue(session: Session, ids: list[UUID]) -> int:
    """PostgreSQL rows still holding the person (E12). Zero once the deletion is complete."""
    text_ids = [str(i) for i in ids]
    checks = [
        select(func.count()).select_from(Entity).where(Entity.id.in_(ids)),
        select(func.count()).select_from(EntityAlias).where(EntityAlias.entity_id.in_(ids)),
        select(func.count())
        .select_from(IdentityCandidate)
        .where(
            or_(
                IdentityCandidate.entity_id.in_(ids),
                IdentityCandidate.candidate_entity_id.in_(ids),
            )
        ),
        select(func.count())
        .select_from(EntityRedirect)
        .where(or_(EntityRedirect.from_entity_id.in_(ids), EntityRedirect.to_entity_id.in_(ids))),
        select(func.count())
        .select_from(IdentityDecision)
        .where(IdentityDecision.entity_ids.overlap(ids)),
        select(func.count()).select_from(Fact).where(Fact.subject_entity_id.in_(ids)),
        select(func.count())
        .select_from(FactVersion)
        .where(FactVersion.value["entity_id"].astext.in_(text_ids)),
        select(func.count())
        .select_from(Commitment)
        .where(
            or_(Commitment.owner_entity_id.in_(ids), Commitment.counterparty_entity_id.in_(ids))
        ),
        select(func.count())
        .select_from(ExtractionProposalRow)
        .where(ExtractionProposalRow.entity_id.in_(ids)),
    ]
    return sum(_count(session, c) for c in checks)


def _redact_citations(session: Session, kind: str, refs: Iterable[UUID]) -> int:
    refs = list(refs)
    if not refs:
        return 0
    message_ids = set(
        session.scalars(
            select(MessageCitation.message_id).where(
                MessageCitation.evidence_kind == kind, MessageCitation.evidence_ref.in_(refs)
            )
        )
    )
    for message_id in message_ids:
        message = session.get(ChatMessage, message_id)
        if message is not None:
            message.content = REDACTED
            message.status = "redacted"
            message.trace = {"redacted": True}
            message.claims = []
            if message.run_id is not None:
                trace = session.get(DecisionTrace, message.run_id)
                if trace is not None:
                    trace.trace = {"redacted": True}
    if message_ids:
        session.execute(delete(MessageCitation).where(MessageCitation.message_id.in_(message_ids)))
    return len(message_ids)


def _withdraw_cards(session: Session, kind: str, refs: Iterable[UUID], now: datetime) -> int:
    refs = list(refs)
    if not refs:
        return 0
    ids = set(
        session.scalars(
            select(SuggestionEvidence.suggestion_id).where(
                SuggestionEvidence.evidence_kind == kind, SuggestionEvidence.evidence_ref.in_(refs)
            )
        )
    )
    for suggestion_id in sorted(ids, key=str):
        s = session.get(Suggestion, suggestion_id)
        if s is not None:
            withdraw(session, s, "evidence_deleted", now)
    return len(ids)


def _remove_memory(session: Session, ids: list[UUID], user_id: UUID, now: datetime) -> int:
    count = 0
    fact_ids = list(session.scalars(select(Fact.id).where(Fact.subject_entity_id.in_(ids))))
    about = (
        list(session.scalars(select(FactVersion.id).where(FactVersion.fact_id.in_(fact_ids))))
        if fact_ids
        else []
    )
    naming = list(session.scalars(select(FactVersion.id).where(_naming(ids))))  # type: ignore[arg-type]
    versions = sorted(set(about) | set(naming), key=str)
    commitment_ids = list(
        session.scalars(
            select(Commitment.id).where(
                or_(
                    Commitment.owner_entity_id.in_(ids),
                    Commitment.counterparty_entity_id.in_(ids),
                )
            )
        )
    )
    count += _redact_citations(session, "fact_version", versions)
    count += _redact_citations(session, "commitment", commitment_ids)
    count += _withdraw_cards(session, "fact_version", versions, now)
    count += _withdraw_cards(session, "commitment", commitment_ids, now)

    proposals = [ExtractionProposalRow.entity_id.in_(ids)]
    if versions:
        proposals.append(ExtractionProposalRow.fact_version_id.in_(versions))
    if commitment_ids:
        proposals.append(ExtractionProposalRow.commitment_id.in_(commitment_ids))
    count += _rowcount(session.execute(delete(ExtractionProposalRow).where(or_(*proposals))))

    touched_facts: set[UUID] = set()
    if versions:
        touched_facts = set(
            session.scalars(select(FactVersion.fact_id).where(FactVersion.id.in_(versions)))
        )
        session.execute(
            update(FactVersion)
            .where(FactVersion.superseded_by_version_id.in_(versions))
            .values(superseded_by_version_id=None)
        )
        session.execute(
            update(FactVersion)
            .where(FactVersion.supersedes_version_id.in_(versions))
            .values(supersedes_version_id=None)
        )
        session.execute(
            update(Fact)
            .where(Fact.current_version_id.in_(versions))
            .values(current_version_id=None)
        )
        count += _rowcount(
            session.execute(
                delete(FactVersionEvidence).where(FactVersionEvidence.fact_version_id.in_(versions))
            )
        )
        count += _rowcount(session.execute(delete(FactVersion).where(FactVersion.id.in_(versions))))
    session.flush()
    for fact_id in sorted(touched_facts, key=str):
        fact = session.get(Fact, fact_id)
        if fact is None:
            continue
        left = _count(
            session,
            select(func.count()).select_from(FactVersion).where(FactVersion.fact_id == fact_id),
        )
        if fact.subject_entity_id in ids or left == 0:
            session.delete(fact)
            count += 1
        else:
            fact.row_version += 1
            recompute_after_removal(session, fact, now)
    if commitment_ids:
        count += _rowcount(
            session.execute(
                delete(CommitmentEvidence).where(
                    CommitmentEvidence.commitment_id.in_(commitment_ids)
                )
            )
        )
        count += _rowcount(
            session.execute(delete(Commitment).where(Commitment.id.in_(commitment_ids)))
        )
    session.flush()
    return count


def delete_person(
    session: Session,
    *,
    user_id: UUID,
    entity_id: UUID,
    now: datetime,
    graph: GraphDeletion | None = None,
) -> PersonDeletion:
    """Delete the person (and everyone merged into them) and verify zero residue."""
    graph = graph or NoGraph()
    lock_identity(session, user_id)  # no resolution relearns the person mid-deletion
    target = session.get(Entity, canonical_id(session, entity_id), with_for_update=True)
    if target is None or target.status == "deleted":
        raise PersonNotFoundError(str(entity_id))
    if target.is_self or target.entity_type != "person":
        raise PersonNotDeletableError(str(entity_id))
    ids = member_ids(session, target.id)
    request = DeletionRequest(
        id=uuid7(now),
        user_id=user_id,
        scope="entity",
        target=str(target.id),
        requested_at=now,
        status="in_progress",
        report={},
    )
    session.add(request)
    session.flush()
    # A deleted person's addresses and GitHub logins are not learned again (REQ-4.8-12).
    emails = set(
        session.scalars(
            select(EntityAlias.value_hash).where(
                EntityAlias.entity_id.in_(ids),
                EntityAlias.alias_type.in_(("email", "github_login")),
            )
        )
    )
    for digest in sorted(emails):
        session.execute(
            insert(Tombstone)
            .values(
                id=uuid7(now),
                user_id=user_id,
                kind="entity_alias",
                key_hash=digest,
                reason="user_delete",
                created_at=now,
            )
            .on_conflict_do_nothing(index_elements=["user_id", "kind", "key_hash"])
        )
    removed = _remove_memory(session, ids, user_id, now)
    removed += remove_entity_identity(session, ids, now)
    removed += _rowcount(session.execute(delete(Entity).where(Entity.id.in_(ids))))
    forget_stored_responses(session, user_id)
    session.flush()
    postgres_left = residue(session, ids)
    targets = [(NodeLabel.PERSON, i) for i in ids]
    graph_removed, graph_left = graph.delete_entities(user_id, ids)
    unknown = graph_left is None
    if unknown:
        flag_unverified(session, targets, now)  # the drain removes them when Neo4j is back
    left = {"postgres": postgres_left, "neo4j": 1 if graph_left is None else graph_left}
    for store, store_removed in (("postgres", removed), ("neo4j", graph_removed)):
        clean = left[store] == 0
        waiting = store == "neo4j" and unknown
        session.add(
            DeletionTask(
                id=uuid7(now),
                user_id=user_id,
                request_id=request.id,
                store=store,
                status="done" if clean else ("pending" if waiting else "failed"),
                removed=store_removed,
                attempts=1,
                verified=clean,
                last_error=None if clean else (UNAVAILABLE if waiting else "residue"),
                updated_at=now,
            )
        )
    done = all(v == 0 for v in left.values())
    request.status = "completed" if done else "partially_failed"
    request.verified_at = now if done else None
    request.report = {
        "entities": len(ids),
        "removed": removed,
        "residue": left,
        "graph": "enabled" if getattr(graph, "enabled", True) else "not_deployed",
        "graph_targets": encode(targets),
        "unknown": ["neo4j"] if unknown else [],
    }
    write_audit(
        session,
        at=now,
        actor=Actor.USER,
        action="entity.deleted",
        user_id=user_id,
        target_type="entity",
        target_id=str(target.id),
        details={"deletion_request_id": str(request.id), "residue": sum(left.values())},
    )
    return PersonDeletion(request.id, request.status, left)
