"""Remove a deleted document's memory (called by the deletion coordinator, before its chunks).

* Evidence from the item, and every link to it, is deleted.
* A fact version left with no supporting evidence is deleted (rows, not just hidden: E12
  measures residue). A fact whose current version went is recomputed from what remains, so a
  fact also stated elsewhere survives; a fact with nothing left is deleted.
* A commitment left with no evidence is deleted.
* Extraction runs and proposals for the item's versions are deleted.
* Entities no longer referenced by anything are deleted (never the user's own entity).
"""

from datetime import datetime
from uuid import UUID

from autonoetic_contracts.events import EventEnvelope, EventType
from autonoetic_contracts.ids import uuid7
from sqlalchemy import Text, cast, delete, exists, or_, select, update
from sqlalchemy.orm import Session

from autonoetic.db.models import (
    Commitment,
    CommitmentEvidence,
    Entity,
    Evidence,
    ExtractionProposalRow,
    ExtractionRun,
    Fact,
    FactVersion,
    FactVersionEvidence,
)
from autonoetic.db.outbox import add_event
from autonoetic.memory.world_state import recompute_after_removal, support_count


def _rowcount(result: object) -> int:
    return int(getattr(result, "rowcount", 0) or 0)


def remove_item_memory(
    session: Session, *, user_id: UUID, item_id: UUID, version_ids: list[UUID], now: datetime
) -> int:
    count = 0
    evidence_ids = list(
        session.scalars(select(Evidence.id).where(Evidence.source_item_id == item_id))
    )
    run_ids = (
        list(
            session.scalars(
                select(ExtractionRun.id).where(ExtractionRun.document_version_id.in_(version_ids))
            )
        )
        if version_ids
        else []
    )
    touched_versions: set[UUID] = set()
    touched_commitments: set[UUID] = set()
    if evidence_ids:
        touched_versions = set(
            session.scalars(
                select(FactVersionEvidence.fact_version_id).where(
                    FactVersionEvidence.evidence_id.in_(evidence_ids)
                )
            )
        )
        touched_commitments = set(
            session.scalars(
                select(CommitmentEvidence.commitment_id).where(
                    CommitmentEvidence.evidence_id.in_(evidence_ids)
                )
            )
        )
        count += _rowcount(
            session.execute(
                delete(FactVersionEvidence).where(FactVersionEvidence.evidence_id.in_(evidence_ids))
            )
        )
        count += _rowcount(
            session.execute(
                delete(CommitmentEvidence).where(CommitmentEvidence.evidence_id.in_(evidence_ids))
            )
        )
    proposal_filter = []
    if run_ids:
        proposal_filter.append(ExtractionProposalRow.extraction_run_id.in_(run_ids))
    if evidence_ids:
        proposal_filter.append(ExtractionProposalRow.evidence_id.in_(evidence_ids))
    if proposal_filter:
        count += _rowcount(
            session.execute(delete(ExtractionProposalRow).where(or_(*proposal_filter)))
        )
    if evidence_ids:
        count += _rowcount(session.execute(delete(Evidence).where(Evidence.id.in_(evidence_ids))))

    # Fact versions that lost all support go; their facts are re-decided from what remains.
    removed: dict[UUID, list[UUID]] = {}  # fact -> its versions removed here
    for version_id in sorted(touched_versions, key=str):
        version = session.get(FactVersion, version_id)
        if version is None:
            continue
        if version.created_by == "system" and support_count(session, version_id) == 0:
            removed.setdefault(version.fact_id, []).append(version_id)
            session.execute(
                update(FactVersion)
                .where(FactVersion.superseded_by_version_id == version_id)
                .values(superseded_by_version_id=None)
            )
            session.execute(
                update(FactVersion)
                .where(FactVersion.supersedes_version_id == version_id)
                .values(supersedes_version_id=None)
            )
            session.execute(
                update(Fact)
                .where(Fact.current_version_id == version_id)
                .values(current_version_id=None)
            )
            session.execute(
                delete(FactVersionEvidence).where(FactVersionEvidence.fact_version_id == version_id)
            )
            session.delete(version)
            count += 1
        else:
            version.independent_support_count = support_count(session, version_id)
    session.flush()
    for fact_id, version_ids in removed.items():
        fact = session.get(Fact, fact_id)
        if fact is None:
            continue
        # One event per fact at its new row version: a document that gave a fact several
        # versions (an original and a replacement) removes them all in one change, and the
        # outbox idempotency key (type, fact, row version) stays unique.
        fact.row_version += 1
        add_event(
            session,
            EventEnvelope.create(
                event_id=uuid7(now),
                event_type=EventType.FACT_DELETED,
                user_id=user_id,
                aggregate_type="fact",
                aggregate_id=fact_id,
                aggregate_version=fact.row_version,
                occurred_at=now,
                payload={"fact_id": str(fact_id), "version_ids": [str(v) for v in version_ids]},
            ),
            created_at=now,
        )
        recompute_after_removal(session, fact, now)
    session.flush()

    for commitment_id in touched_commitments:
        still = session.scalar(
            select(exists().where(CommitmentEvidence.commitment_id == commitment_id))
        )
        if not still:
            session.execute(
                update(ExtractionProposalRow)
                .where(ExtractionProposalRow.commitment_id == commitment_id)
                .values(commitment_id=None)
            )
            count += _rowcount(
                session.execute(delete(Commitment).where(Commitment.id == commitment_id))
            )
    if run_ids:
        count += _rowcount(
            session.execute(delete(ExtractionRun).where(ExtractionRun.id.in_(run_ids)))
        )
    session.flush()
    count += remove_orphan_entities(session, user_id)
    return count


def remove_orphan_entities(session: Session, user_id: UUID) -> int:
    referenced = or_(
        exists().where(Fact.subject_entity_id == Entity.id),
        exists().where(
            or_(
                Commitment.owner_entity_id == Entity.id,
                Commitment.counterparty_entity_id == Entity.id,
            )
        ),
        exists().where(ExtractionProposalRow.entity_id == Entity.id),
        exists().where(FactVersion.value["entity_id"].astext == cast(Entity.id, Text)),
    )
    result = session.execute(
        delete(Entity).where(Entity.user_id == user_id, Entity.is_self.is_(False), ~referenced)
    )
    return _rowcount(result)


def memory_residue(session: Session, item_id: UUID) -> int:
    """Rows still holding the deleted item's memory (part of E12's PostgreSQL count)."""
    return len(list(session.scalars(select(Evidence.id).where(Evidence.source_item_id == item_id))))
