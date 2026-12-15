"""Merge and unmerge (MVP2 1; REQ-4.8-06; main plan *Identity resolution* step 7).

**Merge** two people: an append-only ``merge`` decision and a redirect from the merged entity to
the one kept. Nothing else is rewritten: facts, commitments, proposals, aliases and Chroma
metadata keep the entity ID they were written with (A20, expand don't re-key), and every read
follows the redirect (``entity_canonical_id``). The user's own entity always survives a merge
and is never merged away.

**Unmerge** is the exact reverse: an ``unmerge`` decision that names the merge it reverses, the
redirect deleted and the entity active again. Because no reference was ever moved, alias
ownership and every fact, relationship and commitment reference are restored as they were;
anything merged into the unmerged entity earlier stays with it. The pair is recorded as
"different people" so it is not proposed again.

Both write ``entity.merged`` / ``entity.unmerged`` to the outbox (IDs only), so projections
(Neo4j from MVP2 3) re-project the affected entities.
"""

from datetime import datetime
from uuid import UUID

from autonoetic_contracts.events import EventEnvelope, EventType
from autonoetic_contracts.ids import uuid7
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from autonoetic.db.models import Entity, EntityRedirect, IdentityCandidate, IdentityDecision
from autonoetic.db.outbox import add_event
from autonoetic.identity.features import canonical_id, member_ids
from autonoetic.identity.lock import lock_identity
from autonoetic.identity.policy import load_policy
from autonoetic.identity.resolver import close_feed_items, decide


class MergeError(Exception):
    """A merge or unmerge that can't be done; ``code`` says why."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _event(
    event_type: EventType, entity: Entity, other: UUID, decision: IdentityDecision, now: datetime
) -> EventEnvelope:
    return EventEnvelope.create(
        event_id=uuid7(now),
        event_type=event_type,
        user_id=entity.user_id,
        aggregate_type="entity",
        aggregate_id=entity.id,
        aggregate_version=entity.row_version,
        occurred_at=now,
        payload={
            "entity_id": str(entity.id),
            "other_entity_id": str(other),
            "decision_id": str(decision.id),
        },
    )


def _pairs_between(session: Session, a: list[UUID], b: list[UUID]) -> list[IdentityCandidate]:
    return list(
        session.scalars(
            select(IdentityCandidate).where(
                or_(
                    IdentityCandidate.entity_id.in_(a)
                    & IdentityCandidate.candidate_entity_id.in_(b),
                    IdentityCandidate.entity_id.in_(b)
                    & IdentityCandidate.candidate_entity_id.in_(a),
                )
            )
        )
    )


def merge_entities(
    session: Session,
    user_id: UUID,
    keep_id: UUID,
    merge_id: UUID,
    now: datetime,
    *,
    actor: str,
    reason: str,
    candidate_id: UUID | None = None,
) -> IdentityDecision:
    """Merge ``merge_id``'s person into ``keep_id``'s (both followed to where they redirect
    now). Returns the ``merge`` decision."""
    lock_identity(session, user_id)  # before any row lock: one identity writer per user
    keep_c, gone_c = canonical_id(session, keep_id), canonical_id(session, merge_id)
    if keep_c == gone_c:
        raise MergeError("already_merged")
    keep = session.get(Entity, keep_c, with_for_update=True)
    gone = session.get(Entity, gone_c, with_for_update=True)
    if keep is None or gone is None:
        raise MergeError("not_found")
    if keep.status != "active" or gone.status != "active":
        raise MergeError("not_active")
    if keep.entity_type != gone.entity_type:
        raise MergeError("different_types")
    if gone.is_self:  # the user's own entity is never merged away
        keep, gone = gone, keep
    keep_members, gone_members = member_ids(session, keep.id), member_ids(session, gone.id)
    decision = decide(
        session, user_id, "merge", [gone.id, keep.id], reason, now,
        actor=actor, candidate_id=candidate_id,
    )  # fmt: skip
    session.add(
        EntityRedirect(
            from_entity_id=gone.id,
            user_id=user_id,
            to_entity_id=keep.id,
            decision_id=decision.id,
            created_at=now,
        )
    )
    gone.status = "merged"
    gone.row_version += 1
    keep.row_version += 1
    for pair in _pairs_between(session, keep_members, gone_members):
        if pair.status in ("candidate", "needs_review") or pair.id == candidate_id:
            pair.status = "merged"
            pair.decided_at, pair.decided_by = now, actor
            pair.answer = "same" if actor == "user" else None
            pair.suppressed_until = None
            pair.updated_at, pair.row_version = now, pair.row_version + 1
            close_feed_items(session, pair.id, now, withdraw=False)
    session.flush()
    _retire_moot_pairs(session, now)
    add_event(
        session, _event(EventType.ENTITY_MERGED, gone, keep.id, decision, now), created_at=now
    )
    return decision


def _retire_moot_pairs(session: Session, now: datetime) -> None:
    """Open pairs whose two sides now lead to the same entity have nothing left to ask."""
    for pair in session.scalars(
        select(IdentityCandidate).where(IdentityCandidate.status.in_(("candidate", "needs_review")))
    ):
        if canonical_id(session, pair.entity_id) == canonical_id(session, pair.candidate_entity_id):
            pair.status, pair.decided_at, pair.decided_by = "rejected", now, "system"
            pair.updated_at, pair.row_version = now, pair.row_version + 1
            close_feed_items(session, pair.id, now, withdraw=True)


def unmerge_entity(
    session: Session, user_id: UUID, entity_id: UUID, now: datetime, *, actor: str
) -> IdentityDecision:
    """Undo the merge that redirected ``entity_id``. Returns the ``unmerge`` decision."""
    lock_identity(session, user_id)  # before any row lock: one identity writer per user
    entity = session.get(Entity, entity_id, with_for_update=True)  # locks the redirect's owner
    redirect = session.get(EntityRedirect, entity_id)
    if redirect is None or entity is None or entity.status != "merged":
        raise MergeError("not_merged")
    target = session.get(Entity, redirect.to_entity_id, with_for_update=True)
    if target is None:
        raise MergeError("not_found")
    decision = decide(
        session, user_id, "unmerge", [entity.id, target.id],
        "USER_UNMERGE" if actor == "user" else "SYSTEM_UNMERGE", now,
        actor=actor, reverses=redirect.decision_id,
    )  # fmt: skip
    session.delete(redirect)
    session.flush()
    entity.status = "active"
    entity.row_version += 1
    target.row_version += 1
    # The two are different people now: their pair is answered so it is not asked again.
    pairs = _pairs_between(session, member_ids(session, entity.id), member_ids(session, target.id))
    if not pairs:
        pairs = [_pair_row(session, user_id, entity.id, target.id, now)]
    for pair in pairs:
        pair.status, pair.decided_at, pair.decided_by = "separate", now, actor
        pair.answer = "different" if actor == "user" else None
        pair.suppressed_until = None
        pair.updated_at, pair.row_version = now, pair.row_version + 1
    session.flush()
    add_event(
        session, _event(EventType.ENTITY_UNMERGED, entity, target.id, decision, now), created_at=now
    )
    return decision


def _pair_row(
    session: Session, user_id: UUID, a: UUID, b: UUID, now: datetime
) -> IdentityCandidate:
    """A pair row for two entities the user merged by hand (no candidate was ever scored)."""
    row = IdentityCandidate(
        id=uuid7(now),
        user_id=user_id,
        entity_id=a,
        candidate_entity_id=b,
        source_type="user",
        source_item_id=None,
        features={},
        score=0.0,
        band="keep_separate",
        policy_version=load_policy().version,
        status="separate",
        decided_at=now,
        decided_by="system",
        created_at=now,
        updated_at=now,
        row_version=0,
    )
    session.add(row)
    session.flush()
    return row


def merge_history(session: Session, entity_ids: list[UUID]) -> list[IdentityDecision]:
    """Merge and unmerge decisions naming any of the entities, newest first."""
    if not entity_ids:
        return []
    return list(
        session.scalars(
            select(IdentityDecision)
            .where(
                IdentityDecision.decision.in_(("merge", "unmerge")),
                IdentityDecision.entity_ids.overlap(entity_ids),
            )
            .order_by(IdentityDecision.created_at.desc(), IdentityDecision.id.desc())
        )
    )
