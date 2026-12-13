"""Answering a conflict card (REQ-4.11-07, REQ-4.19-03): the choice becomes a user correction.

* ``keep``: the current value, restated as the user's correction;
* ``choose``: another version's value (one of the card's versions) becomes the user's correction;
* ``both_wrong``: the value the user types (read like any correction: a date, a person, or text)
  with an optional note.

Each goes through ``world_state.apply_correction``: a new ``user_confirmed`` version with
``user_correction`` authority is current; every other live version is superseded
(``USER_CORRECTION``) and keeps its row, value and evidence, so nothing is overwritten silently;
the correction can be undone within ten minutes (``fact_corrections``); dependents (suggestions,
later briefs) are re-evaluated. The card's group is closed as ``user_correction`` and a
``conflict_resolutions`` row records the answer.

Only the fact's latest card can be answered: once a newer episode exists, an older card is
history. ``expected_row_version`` (the card's ``row_version``) refuses an answer to a card that
changed since the user saw it.
"""

from datetime import datetime
from typing import Literal
from uuid import UUID

from autonoetic_contracts.ids import uuid7
from sqlalchemy import select
from sqlalchemy.orm import Session

from autonoetic.conflicts.cards import latest_group_id
from autonoetic.db.models import (
    ConflictGroup,
    ConflictResolution,
    Fact,
    FactCorrection,
    FactVersion,
    User,
)
from autonoetic.memory.user_actions import corrected_value, is_deleted
from autonoetic.policy.audit import Actor, write_audit
from autonoetic.world_state import apply_correction, conflicts

Choice = Literal["keep", "choose", "both_wrong"]


class CardNotFoundError(Exception):
    pass


class CardSupersededError(Exception):
    """A newer conflict episode replaced this card, or the fact was deleted."""


class StaleCardError(Exception):
    """The fact changed since the card was read."""


class InvalidChoiceError(Exception):
    """Keep with no current value, a version that isn't on the card, or no value."""


def resolve(
    session: Session,
    *,
    user_id: UUID,
    group_id: UUID,
    choice: Choice,
    now: datetime,
    version_id: UUID | None = None,
    value: str | None = None,
    note: str | None = None,
    expected_row_version: int | None = None,
) -> ConflictResolution:
    group = session.get(ConflictGroup, group_id)
    if group is None or group.user_id != user_id:
        raise CardNotFoundError(str(group_id))
    fact = session.scalar(select(Fact).where(Fact.id == group.fact_id).with_for_update())
    if fact is None or is_deleted(session, fact):
        raise CardSupersededError(str(group_id))
    if latest_group_id(session, fact.id) != group.id:
        raise CardSupersededError(str(group_id))
    if expected_row_version is not None and expected_row_version != fact.row_version:
        raise StaleCardError(str(fact.id))
    user = session.get(User, user_id)
    timezone = user.timezone if user else "UTC"
    current = (
        session.get(FactVersion, fact.current_version_id)
        if fact.current_version_id and fact.group_status != "disputed"
        else None
    )
    chosen: FactVersion | None = None
    if choice == "keep":
        if current is None or current.value is None or current.value_display is None:
            raise InvalidChoiceError("there is no current value to keep")
        chosen = current
        stored, display = dict(current.value), current.value_display
    elif choice == "choose":
        on_card = set(group.version_ids) | ({current.id} if current else set())
        chosen = session.get(FactVersion, version_id) if version_id else None
        if (
            chosen is None
            or chosen.id not in on_card
            or chosen.fact_id != fact.id
            or chosen.value is None
            or chosen.value_display is None
            or chosen.claim_status == "deleted"
        ):
            raise InvalidChoiceError("choose one of the values on the card")
        stored, display = dict(chosen.value), chosen.value_display
    else:
        if not value:
            raise InvalidChoiceError("give the right value")
        stored = corrected_value(session, fact, value, user_id=user_id, timezone=timezone, now=now)
        display = str(stored.get("name") or value)
    applied = apply_correction(
        session,
        fact,
        value=stored,
        value_display=display,
        note=note,
        timezone=timezone,
        now=now,
    )
    # The correction closes the open group when it replaced a different value; close it here
    # when it didn't (keep on an open card whose rivals were already superseded).
    conflicts.resolve_open(
        session, fact, resolution="user_correction", reason="USER_CORRECTION", now=now
    )
    correction = session.scalar(
        select(FactCorrection).where(FactCorrection.correction_version_id == applied.version.id)
    )
    if correction is None:  # apply_correction always records one
        raise RuntimeError("the correction was not recorded")
    row = ConflictResolution(
        id=uuid7(now),
        user_id=user_id,
        group_id=group.id,
        fact_id=fact.id,
        choice=choice,
        chosen_version_id=chosen.id if chosen is not None else None,
        correction_version_id=applied.version.id,
        correction_id=correction.id,
        note=note[:300] if note else None,
        created_at=now,
    )
    session.add(row)
    session.flush()
    write_audit(
        session,
        at=now,
        actor=Actor.USER,
        action="conflict.resolved",
        user_id=user_id,
        target_type="fact",
        target_id=str(fact.id),
        details={
            "group_id": str(group.id),
            "choice": choice,
            "version_id": str(applied.version.id),
            "superseded": len(applied.changed),
        },
    )
    return row
