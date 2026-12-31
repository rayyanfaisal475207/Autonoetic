"""The user's controls on a commitment (REQ-4.19-04): confirm owner and due date (the edit),
"Not mine", status (done, cancelled, open again) and delete. Each is audited (IDs and codes
only). Links and status from evidence are in ``evidence``.

* **Confirm** is the confirmation point. An uncertain owner must be named: confirming without an
  owner is refused (``OwnerRequiredError``), so nothing is assigned silently. Naming the user
  makes it ``mine``; naming someone else makes it ``awaiting_others``. A due date given here is
  read like a corrected date and becomes the confirmed due date.
* **Not mine** with no owner: the user's own entity is no longer the owner (the owner is unclear
  again) and the commitment is ``not_mine``. With an owner: that person owns it, confirmed, and
  it is ``awaiting_others``. Never the user's own entity.
* **Status** set by the user is kept: later evidence does not change it back.

Confirm and Not mine also settle the commitment's pending extraction proposals, so the
confirmation queue doesn't ask again. Nobody but the user is ever told anything.
"""

from collections.abc import Callable
from datetime import datetime
from typing import Literal
from uuid import UUID

from autonoetic_contracts.extraction import TemporalPrecision
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from autonoetic.db.models import Commitment, Entity, ExtractionProposalRow, User
from autonoetic.extraction import dates
from autonoetic.identity.features import canonical_id
from autonoetic.memory.entities import self_entity
from autonoetic.policy.audit import Actor, write_audit

Status = Literal["open", "done", "cancelled"]
# A route's action on a locked commitment: (session, commitment, now, expected row version).
Action = Callable[[Session, Commitment, datetime, int | None], None]


class CommitmentNotFoundError(Exception):
    pass


class StaleCommitmentError(Exception):
    """The commitment changed since the client read it (``row_version``)."""


class OwnerRequiredError(Exception):
    """The owner is uncertain: the user has to say who owns it."""


class UnknownOwnerError(Exception):
    """Not one of the user's people (or the user's own entity where that isn't allowed)."""


class UnreadableDueError(Exception):
    pass


def locked(session: Session, commitment_id: UUID) -> Commitment:
    commitment = session.scalar(
        select(Commitment).where(Commitment.id == commitment_id).with_for_update()
    )
    if commitment is None or commitment.confirmation == "rejected":
        raise CommitmentNotFoundError(str(commitment_id))
    return commitment


def _check(commitment: Commitment, expected_row_version: int | None) -> None:
    if expected_row_version is not None and expected_row_version != commitment.row_version:
        raise StaleCommitmentError(str(commitment.id))


def _person(session: Session, entity_id: UUID) -> Entity:
    found = session.get(Entity, canonical_id(session, entity_id))
    if found is None or found.entity_type != "person" or found.status != "active":
        raise UnknownOwnerError(str(entity_id))
    return found


def _timezone(session: Session, user_id: UUID) -> str:
    user = session.get(User, user_id)
    return user.timezone if user else "UTC"


def _set_due(commitment: Commitment, text_value: str, *, now: datetime, timezone: str) -> None:
    resolved = dates.resolve(text_value, None, anchor=now, timezone=timezone)
    if resolved is None or resolved.temporal.value is None:
        raise UnreadableDueError(text_value)
    value = resolved.temporal.value
    if resolved.temporal.precision is TemporalPrecision.DATETIME and isinstance(value, datetime):
        commitment.due_at, commitment.due_date = value, None
        commitment.due_precision = "datetime"
    else:
        commitment.due_at = None
        commitment.due_date = value.date() if isinstance(value, datetime) else value
        commitment.due_precision = "date"
    commitment.due_confirmed_at = now


def _settle_proposals(session: Session, commitment: Commitment, now: datetime) -> int:
    result = session.execute(
        update(ExtractionProposalRow)
        .where(
            ExtractionProposalRow.commitment_id == commitment.id,
            ExtractionProposalRow.status == "pending",
        )
        .values(status="accepted", decided_by="user", decided_at=now)
    )
    return int(getattr(result, "rowcount", 0) or 0)


def _touch(commitment: Commitment, now: datetime) -> None:
    commitment.updated_at = now
    commitment.row_version += 1


def confirm(
    session: Session,
    *,
    user_id: UUID,
    commitment: Commitment,
    now: datetime,
    owner_entity_id: UUID | None = None,
    owner_is_me: bool = False,
    due: str | None = None,
    expected_row_version: int | None = None,
) -> Commitment:
    _check(commitment, expected_row_version)
    if owner_is_me:
        owner = self_entity(session, user_id, now)
    elif owner_entity_id is not None:
        owner = _person(session, owner_entity_id)
    elif commitment.uncertain or commitment.owner_entity_id is None:
        raise OwnerRequiredError(str(commitment.id))
    else:
        owner = _person(session, commitment.owner_entity_id)
    if due is not None:
        _set_due(commitment, due, now=now, timezone=_timezone(session, user_id))
    commitment.owner_entity_id = owner.id
    commitment.owner_confirmed_at = now
    commitment.uncertain = False
    commitment.responsibility = "mine" if owner.is_self else "awaiting_others"
    commitment.confirmation = "confirmed"
    _touch(commitment, now)
    settled = _settle_proposals(session, commitment, now)
    write_audit(
        session,
        at=now,
        actor=Actor.USER,
        action="commitment.confirmed",
        user_id=user_id,
        target_type="commitment",
        target_id=str(commitment.id),
        details={
            "owner": "self" if owner.is_self else "other",
            "due_set": due is not None,
            "proposals_settled": settled,
        },
    )
    return commitment


def not_mine(
    session: Session,
    *,
    user_id: UUID,
    commitment: Commitment,
    now: datetime,
    owner_entity_id: UUID | None = None,
    expected_row_version: int | None = None,
) -> Commitment:
    _check(commitment, expected_row_version)
    if owner_entity_id is not None:
        owner = _person(session, owner_entity_id)
        if owner.is_self:
            raise UnknownOwnerError("the owner of a commitment that isn't yours can't be you")
        commitment.owner_entity_id = owner.id
        commitment.owner_confirmed_at = now
        commitment.uncertain = False
        commitment.responsibility = "awaiting_others"
    else:
        current = (
            session.get(Entity, canonical_id(session, commitment.owner_entity_id))
            if commitment.owner_entity_id
            else None
        )
        if current is None or current.is_self:
            commitment.owner_entity_id = None
            commitment.owner_confirmed_at = None
            commitment.uncertain = True  # whose it is stays unclear; it is not the user's
        commitment.responsibility = "not_mine"
    commitment.confirmation = "confirmed"
    _touch(commitment, now)
    settled = _settle_proposals(session, commitment, now)
    write_audit(
        session,
        at=now,
        actor=Actor.USER,
        action="commitment.not_mine",
        user_id=user_id,
        target_type="commitment",
        target_id=str(commitment.id),
        details={
            "responsibility": commitment.responsibility,
            "owner_named": owner_entity_id is not None,
            "proposals_settled": settled,
        },
    )
    return commitment


def set_status(
    session: Session,
    *,
    user_id: UUID,
    commitment: Commitment,
    status: Status,
    now: datetime,
    expected_row_version: int | None = None,
) -> Commitment:
    _check(commitment, expected_row_version)
    if commitment.status != status:
        commitment.status = status
        commitment.status_set_by = "user"
        commitment.status_changed_at = now
        # The user's mark is the evidence of a closed status (REQ-4.19-04); open again has none.
        commitment.status_evidence = None if status == "open" else "user_mark"
        commitment.status_evidence_ref = None
        _touch(commitment, now)
        write_audit(
            session,
            at=now,
            actor=Actor.USER,
            action="commitment.status_set",
            user_id=user_id,
            target_type="commitment",
            target_id=str(commitment.id),
            details={"status": status},
        )
    return commitment


def delete(
    session: Session,
    *,
    user_id: UUID,
    commitment: Commitment,
    now: datetime,
    expected_row_version: int | None = None,
) -> Commitment:
    """The user's Delete: the commitment is rejected, no longer listed, briefed or reminded of.
    Its evidence stays with the source it came from; extraction does not bring it back."""
    _check(commitment, expected_row_version)
    commitment.confirmation = "rejected"
    _touch(commitment, now)
    result = session.execute(
        update(ExtractionProposalRow)
        .where(
            ExtractionProposalRow.commitment_id == commitment.id,
            ExtractionProposalRow.status == "pending",
        )
        .values(status="rejected", reject_reason="user_deleted", decided_by="user", decided_at=now)
    )
    settled = int(getattr(result, "rowcount", 0) or 0)
    write_audit(
        session,
        at=now,
        actor=Actor.USER,
        action="commitment.deleted",
        user_id=user_id,
        target_type="commitment",
        target_id=str(commitment.id),
        details={"proposals_settled": settled},
    )
    return commitment
