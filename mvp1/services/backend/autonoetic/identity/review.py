"""The identity review queue (MVP2 1; REQ-4.8-05; TC-4.8-02).

The user answers a ``needs_review`` pair with **Same person** (the newer entity is merged into
the one known first, through ``merge``), **Different people** (kept separate for good) or
**Not sure** (kept separate, not asked again for ``not_sure_suppression_days`` — 30 in policy
v1). Each answer is an append-only identity decision. The pairs that join the same entities
are one question with one insight-feed item (``resolver.announce``, M3-22b); the item is marked
read when the question's last pair is answered. When a "Not sure" suppression ends, the pair
comes back to the queue, with a new feed item unless its question already has one.

A pair whose two sides already lead to the same entity (merged meanwhile) or to an entity that
is gone has nothing to ask and is retired.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from autonoetic.db.models import Entity, IdentityCandidate
from autonoetic.identity.features import canonical_id
from autonoetic.identity.lock import lock_identity
from autonoetic.identity.merge import merge_entities
from autonoetic.identity.policy import Policy, load_policy
from autonoetic.identity.resolver import announce, close_feed_items, decide, questions

ANSWERS = ("same", "different", "not_sure")


class ReviewError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class ReviewPair:
    candidate: IdentityCandidate
    first: Entity  # where the newer mention's entity leads now
    second: Entity  # where the entity it may be leads now
    question_id: UUID  # the oldest open pair of its question (``resolver.questions``)


def reopen_expired(session: Session, now: datetime) -> int:
    """ "Not sure" pairs whose suppression has ended are asked again."""
    reopened = 0
    for pair in session.scalars(
        select(IdentityCandidate).where(
            IdentityCandidate.answer == "not_sure",
            IdentityCandidate.suppressed_until <= now,
            IdentityCandidate.status == "separate",
        )
    ):
        pair.status, pair.answer, pair.suppressed_until = "needs_review", None, None
        pair.decided_at, pair.decided_by = None, None
        pair.updated_at, pair.row_version = now, pair.row_version + 1
        session.flush()
        announce(session, [pair], now)
        reopened += 1
    return reopened


def _sides(session: Session, pair: IdentityCandidate) -> tuple[Entity, Entity] | None:
    a = session.get(Entity, canonical_id(session, pair.entity_id))
    b = session.get(Entity, canonical_id(session, pair.candidate_entity_id))
    if a is None or b is None or a.id == b.id or a.status != "active" or b.status != "active":
        return None
    return a, b


def queue(session: Session, now: datetime) -> list[ReviewPair]:
    """The pairs waiting for the user, oldest first."""
    reopen_expired(session, now)
    out: list[tuple[IdentityCandidate, tuple[Entity, Entity]]] = []
    for pair in session.scalars(
        select(IdentityCandidate)
        .where(IdentityCandidate.status == "needs_review")
        .order_by(IdentityCandidate.created_at, IdentityCandidate.id)
    ):
        sides = _sides(session, pair)
        if sides is None:
            pair.status, pair.decided_at, pair.decided_by = "rejected", now, "system"
            pair.updated_at, pair.row_version = now, pair.row_version + 1
            close_feed_items(session, pair.id, now, withdraw=True)
            continue
        out.append((pair, sides))
    session.flush()
    grouped = questions(session)
    return [ReviewPair(p, *sides, question_id=grouped.get(p.id, p.id)) for p, sides in out]


def answer(
    session: Session,
    user_id: UUID,
    candidate_id: UUID,
    choice: str,
    now: datetime,
    *,
    policy: Policy | None = None,
) -> IdentityCandidate:
    """Record the user's answer to one pair."""
    policy = policy or load_policy()
    if choice not in ANSWERS:
        raise ReviewError("invalid_answer")
    lock_identity(session, user_id)  # before the pair's row lock: one identity writer per user
    pair = session.get(IdentityCandidate, candidate_id, with_for_update=True)
    if pair is None:
        raise ReviewError("not_found")
    if pair.status != "needs_review":
        raise ReviewError("already_answered")
    sides = _sides(session, pair)
    if sides is None:
        raise ReviewError("nothing_to_ask")
    first, second = sides
    if choice == "same":
        # The entity known first is kept; the newer one is merged into it.
        merge_entities(
            session, user_id, second.id, first.id, now,
            actor="user", reason="USER_SAME", candidate_id=pair.id,
        )  # fmt: skip
        session.refresh(pair)
        return pair
    pair.status, pair.answer = "separate", choice
    pair.decided_at, pair.decided_by = now, "user"
    pair.suppressed_until = (
        now + timedelta(days=policy.not_sure_suppression_days) if choice == "not_sure" else None
    )
    pair.updated_at, pair.row_version = now, pair.row_version + 1
    decide(
        session, user_id, "keep_separate" if choice == "different" else "not_sure",
        [first.id, second.id], "USER_DIFFERENT" if choice == "different" else "USER_NOT_SURE",
        now, actor="user", policy_version=pair.policy_version, candidate_id=pair.id,
    )  # fmt: skip
    close_feed_items(session, pair.id, now, withdraw=False)
    session.flush()
    return pair
