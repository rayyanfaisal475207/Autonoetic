"""Undoing a user correction within 10 minutes (REQ-4.7-17).

A correction records the state it replaced: which version was current, the fact's group status
and the status of every version it superseded. Undo puts that state back, as long as it is
within ten minutes and nothing has changed the fact since (the correction is still current).
The correction's version stays in the history as superseded (``CORRECTION_UNDONE``); the
record keeps when it was undone. A correction is undone at most once.
"""

from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from autonoetic_contracts.events import EventType
from autonoetic_contracts.ids import uuid7
from sqlalchemy import select
from sqlalchemy.orm import Session

from autonoetic.db.models import Fact, FactCorrection, FactVersion
from autonoetic.db.outbox import add_event
from autonoetic.world_state import conflicts, dependents, relationships
from autonoetic.world_state.versions import fact_event

UNDO_WINDOW = timedelta(minutes=10)


class CorrectionNotFoundError(Exception):
    pass


class UndoExpiredError(Exception):
    """More than ten minutes have passed, or the correction was already undone."""


class FactChangedSinceError(Exception):
    """Something changed the fact after the correction; undoing would lose that change."""


def record_correction(
    session: Session,
    fact: Fact,
    *,
    correction: FactVersion,
    previous_current_id: UUID | None,
    previous_group_status: str,
    superseded: list[tuple[FactVersion, dict[str, Any]]],
    now: datetime,
) -> FactCorrection:
    """Keep what a correction replaced (``superseded``: each version and its state before)."""
    row = FactCorrection(
        id=uuid7(now),
        user_id=fact.user_id,
        fact_id=fact.id,
        correction_version_id=correction.id,
        previous_current_version_id=previous_current_id,
        previous_group_status=previous_group_status,
        previous_states=[{"version_id": str(v.id), **state} for v, state in superseded],
        created_at=now,
        undo_until=now + UNDO_WINDOW,
    )
    session.add(row)
    session.flush()
    return row


def state_of(version: FactVersion) -> dict[str, Any]:
    return {
        "claim_status": version.claim_status,
        "superseded_by_version_id": str(version.superseded_by_version_id)
        if version.superseded_by_version_id
        else None,
        "selection_reason_code": version.selection_reason_code,
    }


def undoable(session: Session, fact: Fact, now: datetime) -> FactCorrection | None:
    """The correction that can still be undone on this fact, if any."""
    if fact.current_version_id is None:
        return None
    row = session.scalar(
        select(FactCorrection).where(
            FactCorrection.fact_id == fact.id,
            FactCorrection.correction_version_id == fact.current_version_id,
            FactCorrection.undone_at.is_(None),
        )
    )
    return row if row is not None and now <= row.undo_until else None


def undo_correction(
    session: Session, *, user_id: UUID, correction_id: UUID, now: datetime
) -> tuple[Fact, FactCorrection]:
    row = session.get(FactCorrection, correction_id, with_for_update=True)
    if row is None or row.user_id != user_id:
        raise CorrectionNotFoundError(str(correction_id))
    if row.undone_at is not None or now > row.undo_until:
        raise UndoExpiredError(str(correction_id))
    fact = session.scalar(select(Fact).where(Fact.id == row.fact_id).with_for_update())
    if fact is None:
        raise CorrectionNotFoundError(str(correction_id))
    if fact.current_version_id != row.correction_version_id:
        raise FactChangedSinceError(str(fact.id))
    correction = session.get(FactVersion, row.correction_version_id)
    if correction is None or correction.claim_status != "current":
        raise FactChangedSinceError(str(fact.id))

    for state in row.previous_states:
        version = session.get(FactVersion, UUID(state["version_id"]))
        if version is None or version.claim_status == "deleted":
            continue  # its evidence went in the meantime: there is nothing to restore
        version.claim_status = state["claim_status"]
        superseded_by = state.get("superseded_by_version_id")
        version.superseded_by_version_id = UUID(superseded_by) if superseded_by else None
        version.selection_reason_code = state["selection_reason_code"]
    restored = (
        session.get(FactVersion, row.previous_current_version_id)
        if row.previous_current_version_id
        else None
    )
    correction.claim_status = "superseded"
    correction.superseded_by_version_id = restored.id if restored is not None else None
    correction.selection_reason_code = "CORRECTION_UNDONE"
    usable = restored is not None and restored.claim_status == "current"
    fact.current_version_id = restored.id if usable and restored is not None else None
    keep = usable or row.previous_group_status == "disputed"
    fact.group_status = row.previous_group_status if keep else "unresolved"
    fact.updated_at = now
    fact.row_version += 1
    row.undone_at = now
    session.flush()
    add_event(session, fact_event(EventType.FACT_SUPERSEDED, fact, correction, now), created_at=now)
    conflicts.resolve_open(
        session, fact, resolution="correction_undone", reason="CORRECTION_UNDONE", now=now
    )
    if fact.group_status == "disputed":
        rivals = session.scalars(
            select(FactVersion.id).where(
                FactVersion.fact_id == fact.id,
                FactVersion.claim_status.in_(("disputed", "pending_verification")),
            )
        ).all()
        if rivals:
            conflicts.open_review(
                session,
                fact,
                kind="value_conflict",
                reason="CORRECTION_UNDONE",
                version_ids=list(rivals),
                now=now,
            )
    relationships.sync(session, fact, now)
    dependents.notify(
        session,
        dependents.FactChange(
            user_id=fact.user_id,
            fact_id=fact.id,
            kind=dependents.ChangeKind.UNDONE,
            previous_version_id=correction.id,
            current_version_id=fact.current_version_id,
            reason="CORRECTION_UNDONE",
            at=now,
        ),
    )
    return fact, row
