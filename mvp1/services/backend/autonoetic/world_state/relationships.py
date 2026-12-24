"""Relationship versions with ownership (MVP2 2, C13; REQ-4.8-07; TC-4.8-03).

A relationship (``supervised_by``, ``member_of``, ``works_on``) between two entities belongs to
its subject: "the FYP is supervised by Dr Ayesha" is the FYP's relationship, "Ali's supervisor"
is Ali's, never the user's or the supervisor's. The table enforces it (owner = subject).

Relationships are the versioned view of relation facts. After every change to a relation fact
:func:`sync` brings its relationships in line with the fact's versions, one relationship per
(subject, predicate, qualifier, object):

* the fact's current version names the object → ``current``;
* a disputed or waiting version (a conflict, a hedged "possibly") → ``possible``;
* an object that was current and has been replaced or ended → ``former``, with ``valid_until``
  (the history stays: "who supervised the FYP before?");
* a possible relationship that never held and lost its support is removed (it was never true);
  so is every relationship of a fact the user deleted.

Versions are append-only: a change of status is a new version (``version_no`` + 1) that
supersedes the previous one; only ``is_latest`` and ``superseded_by_version_id`` of the old row
change. Each new version emits ``relationship.version_created`` (IDs and enums only).

Identity merges do not re-key relationships: readers follow the entity redirect.

**Person first** (decision D5, 2026-12-25): ``works_on`` and ``member_of`` are a person's
relationships ("Zara works on the web client", "Hira is a member of StudySync"). A model often
states them the other way round ("web client works_on Zara"), so when such a fact's subject is
not a person and the entity it names is one, its relationship is stored with the person as
subject (and owner). This is decided by the two entities' types alone, in the graph only: the
fact and its claims stay as extracted. Such a fact holds one value per person ("StudySync
member_of Hira", "... Zara"), which the world state reads as values disputing one fact; turned
round they are separate relationships, one per person, so a version disputed only that way is
``current``. A hedged version stays ``possible``.

:func:`apply_relation` applies a ``RelationProposal``'s status: ``current`` is an ordinary
claim; ``possible`` is a hedged claim; ``former`` ends the current relationship when the source
may (not below the current version's authority, never over the user's own value), or records
it as historical (``STATED_FORMER``).
"""

import hashlib
from dataclasses import dataclass, replace
from datetime import datetime
from uuid import UUID

from autonoetic_contracts.enums import RelationStatus
from autonoetic_contracts.events import EventEnvelope, EventType
from autonoetic_contracts.extraction import RELATION_PREDICATES
from autonoetic_contracts.ids import uuid7
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from autonoetic.db.models import (
    Entity,
    Fact,
    FactVersion,
    FactVersionEvidence,
    Relationship,
    RelationshipEvidence,
)
from autonoetic.db.outbox import add_event
from autonoetic.world_state import dependents
from autonoetic.world_state.hierarchy import rank
from autonoetic.world_state.versions import Applied, ClaimInput, attach, fact_event

RELATION = {p.value for p in RELATION_PREDICATES}
PERSON_SUBJECT = frozenset({"works_on", "member_of"})
STATUS_OF_VERSION = {
    "current": RelationStatus.CURRENT.value,
    "disputed": RelationStatus.POSSIBLE.value,
    "pending_verification": RelationStatus.POSSIBLE.value,
}


def relationship_key(subject: UUID, predicate: str, qualifier: str | None, obj: UUID) -> str:
    raw = f"{subject}|{predicate}|{qualifier or ''}|{obj}"
    return "sha256:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _object_of(version: FactVersion) -> UUID | None:
    value = version.value or {}
    entity = value.get("entity_id") if value.get("type") == "entity" else None
    return UUID(str(entity)) if entity else None


def _ends(session: Session, fact: Fact, named: UUID) -> tuple[UUID, UUID] | None:
    """The relationship's (subject, object) for a fact naming ``named``: the fact's own
    direction, or the person first for a ``works_on`` or ``member_of`` stated from a thing to a
    person. ``None`` for a ``works_on`` between two people: a person works on a project, course
    or organisation, never on a person ("Priya works_on Dr. Hana" for a teaching assistant),
    so such a claim stays a fact and makes no relationship."""
    if fact.predicate in PERSON_SUBJECT:
        rows = session.execute(
            select(Entity.id, Entity.entity_type).where(
                Entity.id.in_((fact.subject_entity_id, named))
            )
        ).all()
        types = {row[0]: row[1] for row in rows}
        people = (types.get(fact.subject_entity_id) == "person", types.get(named) == "person")
        if fact.predicate == "works_on" and all(people):
            return None
        if not people[0] and people[1]:
            return named, fact.subject_entity_id
    return fact.subject_entity_id, named


def _latest(session: Session, fact: Fact) -> dict[UUID, Relationship]:
    """The fact's latest relationships, by the entity the fact names (whichever end it is)."""
    rows = session.scalars(
        select(Relationship).where(Relationship.fact_id == fact.id, Relationship.is_latest)
    ).all()
    return {
        row.object_entity_id
        if row.subject_entity_id == fact.subject_entity_id
        else row.subject_entity_id: row
        for row in rows
    }


def _ever_current(session: Session, key: str) -> bool:
    found = session.scalar(
        select(Relationship.id).where(
            Relationship.relationship_key == key, Relationship.rel_status == "current"
        )
    )
    return found is not None


def _best(versions: list[FactVersion]) -> FactVersion | None:
    """The version that decides a relationship's status: current, then waiting or disputed,
    then the latest historical one."""
    for statuses in (("current",), ("disputed", "pending_verification"), ("superseded",)):
        found = [v for v in versions if v.claim_status in statuses]
        if found:
            return max(found, key=lambda v: (v.created_at, str(v.id)))
    return None


def _event(row: Relationship, now: datetime) -> EventEnvelope:
    return EventEnvelope.create(
        event_id=uuid7(now),
        event_type=EventType.RELATIONSHIP_VERSION_CREATED,
        user_id=row.user_id,
        aggregate_type="relationship",
        aggregate_id=row.id,
        aggregate_version=row.version_no,
        occurred_at=now,
        payload={
            "relationship_id": str(row.id),
            "fact_id": str(row.fact_id),
            "subject_entity_id": str(row.subject_entity_id),
            "object_entity_id": str(row.object_entity_id),
            "predicate": row.predicate,
            "rel_status": row.rel_status,
            "version_no": row.version_no,
        },
    )


def _new_version(
    session: Session,
    fact: Fact,
    ends: tuple[UUID, UUID],
    status: str,
    version: FactVersion,
    previous: Relationship | None,
    now: datetime,
) -> Relationship:
    valid_from: datetime | None = version.valid_from or version.evidence_time
    valid_until = None
    if status == RelationStatus.FORMER.value:
        valid_from = previous.valid_from if previous is not None else version.valid_from
        successor = (
            session.get(FactVersion, version.superseded_by_version_id)
            if version.superseded_by_version_id
            else None
        )
        ended = (
            (successor.valid_from or successor.evidence_time)
            if successor is not None and version.selection_reason_code != "STATED_FORMER"
            else (version.valid_until or version.evidence_time)
        )
        valid_until = max(ended, valid_from) if valid_from is not None else ended
    subject, obj = ends
    row = Relationship(
        id=uuid7(now),
        user_id=fact.user_id,
        relationship_key=relationship_key(subject, fact.predicate, fact.qualifier_key, obj),
        owner_entity_id=subject,
        subject_entity_id=subject,
        predicate=fact.predicate,
        qualifier_key=fact.qualifier_key,
        object_entity_id=obj,
        rel_status=status,
        valid_from=valid_from,
        valid_until=valid_until,
        version_no=previous.version_no + 1 if previous is not None else 1,
        supersedes_version_id=previous.id if previous is not None else None,
        superseded_by_version_id=None,
        is_latest=True,
        fact_id=fact.id,
        fact_version_id=version.id,
        source_authority=version.source_authority,
        selection_reason_code=version.selection_reason_code[:64],
        created_by=version.created_by,
        created_at=now,
    )
    if previous is not None:
        previous.is_latest = False
        previous.superseded_by_version_id = row.id
        session.flush()  # the old row stops being latest before the new one is
    session.add(row)
    session.flush()
    for evidence_id, role in session.execute(
        select(FactVersionEvidence.evidence_id, FactVersionEvidence.role).where(
            FactVersionEvidence.fact_version_id == version.id,
            FactVersionEvidence.role.in_(("supports", "contradicts")),
        )
    ):
        session.execute(
            insert(RelationshipEvidence)
            .values(relationship_id=row.id, evidence_id=evidence_id, user_id=row.user_id, role=role)
            .on_conflict_do_nothing()
        )
    add_event(session, _event(row, now), created_at=now)
    return row


def sync(session: Session, fact: Fact, now: datetime) -> list[Relationship]:
    """Bring a relation fact's relationships in line with its versions; the new versions."""
    if fact.predicate not in RELATION:
        return []
    versions = session.scalars(
        select(FactVersion).where(
            FactVersion.fact_id == fact.id, FactVersion.claim_status != "deleted"
        )
    ).all()
    by_object: dict[UUID, list[FactVersion]] = {}
    for version in versions:
        obj = _object_of(version)
        if obj is not None and obj != fact.subject_entity_id:
            by_object.setdefault(obj, []).append(version)
    latest = _latest(session, fact)
    created = []
    for obj in sorted(set(by_object) | set(latest), key=str):
        previous = latest.get(obj)
        best = _best(by_object.get(obj, []))
        ends = _ends(session, fact, obj)
        if ends is None:
            if previous is not None:
                # One stored before this rule, in the fact's own direction: it goes.
                session.execute(
                    delete(Relationship).where(
                        Relationship.relationship_key == previous.relationship_key
                    )
                )
            continue
        key = relationship_key(ends[0], fact.predicate, fact.qualifier_key, ends[1])
        if best is None:
            # No version names the object any more (its evidence was deleted).
            session.execute(delete(Relationship).where(Relationship.relationship_key == key))
            continue
        status = STATUS_OF_VERSION.get(best.claim_status)
        if best.claim_status == "disputed" and ends[0] != fact.subject_entity_id:
            status = RelationStatus.CURRENT.value  # one relationship per person, no dispute
        if status is None:  # historical
            if best.selection_reason_code == "STATED_FORMER" or _ever_current(session, key):
                status = RelationStatus.FORMER.value
            elif previous is not None:
                # A possible relationship that never held: it was never true, it goes.
                session.execute(delete(Relationship).where(Relationship.relationship_key == key))
                continue
            else:
                continue
        if previous is not None and previous.rel_status == status:
            continue
        created.append(_new_version(session, fact, ends, status, best, previous, now))
    return created


def delete_for_fact(session: Session, fact_id: UUID) -> None:
    """The user deleted the fact: its relationships go with it."""
    session.execute(delete(Relationship).where(Relationship.fact_id == fact_id))


def history(session: Session, subject_entity_id: UUID) -> list[Relationship]:
    """Every version of the subject's relationships, oldest first (historical traversal)."""
    return list(
        session.scalars(
            select(Relationship)
            .where(Relationship.subject_entity_id == subject_entity_id)
            .order_by(Relationship.relationship_key, Relationship.version_no)
        )
    )


def current_for(session: Session, subject_entity_id: UUID) -> list[Relationship]:
    return list(
        session.scalars(
            select(Relationship).where(
                Relationship.subject_entity_id == subject_entity_id,
                Relationship.is_latest,
                Relationship.rel_status == RelationStatus.CURRENT.value,
            )
        )
    )


@dataclass(frozen=True)
class RelationInput:
    """A relation the text states, with its status (from a ``RelationProposal``); ``claim``
    names the subject, the relation predicate and the object entity as its value."""

    claim: ClaimInput
    status: RelationStatus = RelationStatus.CURRENT


def apply_relation(session: Session, relation: RelationInput, now: datetime) -> Applied:
    # Imported here: claims build on this module (they sync relationships).
    from autonoetic.world_state.claims import apply_claim

    claim = relation.claim
    if claim.predicate.value not in RELATION:
        raise ValueError(f"{claim.predicate.value} is not a relation predicate")
    if relation.status is RelationStatus.CURRENT:
        return apply_claim(session, claim, now)
    if relation.status is RelationStatus.POSSIBLE:
        return apply_claim(session, replace(claim, hedged=True), now)
    return _ended(session, claim, now)


def _ended(session: Session, claim: ClaimInput, now: datetime) -> Applied:
    """``former``: the relationship has ended. The current version stops being current when
    the source may end it; otherwise the statement is kept as history or as a contradiction."""
    from autonoetic.world_state.claims import apply_claim

    applied = apply_claim(session, replace(claim, hedged=True), now)
    fact, version = applied.fact, applied.version
    current = session.get(FactVersion, fact.current_version_id) if fact.current_version_id else None
    same = current is not None and current.value_hash == version.value_hash
    if same and current is not None:
        if current.verification == "user_confirmed" or rank(version) > rank(current):
            # The user's own value, or a weaker source: the end is a contradiction, not a fact.
            reason = (
                "BELOW_USER_CONFIRMED"
                if current.verification == "user_confirmed"
                else "LOWER_AUTHORITY"
            )
            version.claim_status, version.selection_reason_code = "disputed", reason
            attach(session, current, claim.evidence_ids, "contradicts")
        else:
            current.claim_status = "superseded"
            current.superseded_by_version_id = version.id
            current.selection_reason_code = "RELATION_ENDED"
            version.claim_status, version.selection_reason_code = "superseded", "RELATION_ENDED"
            fact.current_version_id = None
            fact.group_status = "unresolved"
            reason = "RELATION_ENDED"
    else:
        # Not the current relationship (or there is none): history, never a current value.
        version.claim_status, version.selection_reason_code = "superseded", "STATED_FORMER"
        version.superseded_by_version_id = current.id if current is not None else None
        reason = "STATED_FORMER"
    fact.updated_at = now
    fact.row_version += 1
    session.flush()
    retired = reason == "RELATION_ENDED" and current is not None
    add_event(
        session,
        fact_event(
            EventType.FACT_SUPERSEDED, fact, current if retired and current else version, now
        ),
        created_at=now,
    )
    sync(session, fact, now)
    if retired and current is not None:
        dependents.notify(
            session,
            dependents.FactChange(
                user_id=fact.user_id,
                fact_id=fact.id,
                kind=dependents.ChangeKind.SUPERSEDED,
                previous_version_id=current.id,
                current_version_id=None,
                reason=reason,
                at=now,
            ),
        )
    return Applied(fact, version, reason, [current] if retired and current else [])
