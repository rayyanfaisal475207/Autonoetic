"""The user's direct actions on memory: correct a fact, forget a fact.

One implementation for the memory routes and for typed feedback, so both behave identically:
the change applies at once, inside the caller's transaction, and is audited.
"""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from autonoetic.db.models import Fact, FactVersion, User
from autonoetic.extraction import dates
from autonoetic.memory.entities import resolve_entity
from autonoetic.memory.world_state import Applied, apply_correction, delete_fact
from autonoetic.policy.audit import Actor, write_audit

ENTITY_TYPE_OF_OBJECT = {
    "supervised_by": "person",
    "member_of": "organization",
    "works_on": "project",
}
SCHEDULE_PREDICATES = {"has_deadline", "due_date", "event_time"}


class FactDeletedError(Exception):
    """Every version of this fact was deleted; there is nothing to correct."""


class StaleFactError(Exception):
    """The fact changed since the caller read it (If-Match mismatch)."""


def is_deleted(session: Session, fact: Fact) -> bool:
    live = session.scalar(
        select(FactVersion.id).where(
            FactVersion.fact_id == fact.id, FactVersion.claim_status != "deleted"
        )
    )
    return live is None


def corrected_value(
    session: Session, fact: Fact, text_value: str, *, user_id: UUID, timezone: str, now: datetime
) -> dict[str, Any]:
    """A schedule value is read as a date; a person or organization resolves to an entity."""
    if fact.predicate in SCHEDULE_PREDICATES:
        resolved = dates.resolve(text_value, None, anchor=now, timezone=timezone)
        if resolved is not None and resolved.temporal.value is not None:
            return {
                "type": "temporal",
                "precision": resolved.temporal.precision.value,
                "value": resolved.temporal.value.isoformat(),
                "text": text_value,
                "method": "parser",
            }
    if fact.predicate in ENTITY_TYPE_OF_OBJECT:
        entity = resolve_entity(
            session,
            user_id,
            name=text_value,
            entity_type=ENTITY_TYPE_OF_OBJECT[fact.predicate],
            email=None,
            is_self=False,
            now=now,
        )
        return {"type": "entity", "entity_id": str(entity.id), "name": entity.display_name}
    return {"type": "text", "text": text_value}


def correct(
    session: Session,
    *,
    user_id: UUID,
    fact: Fact,
    value: str,
    note: str | None,
    now: datetime,
    expected_row_version: int | None = None,
) -> Applied:
    if expected_row_version is not None and expected_row_version != fact.row_version:
        raise StaleFactError(str(fact.id))
    if is_deleted(session, fact):
        raise FactDeletedError(str(fact.id))
    user = session.get(User, user_id)
    timezone = user.timezone if user else "UTC"
    stored = corrected_value(session, fact, value, user_id=user_id, timezone=timezone, now=now)
    display = str(stored.get("name") or value)
    applied = apply_correction(
        session, fact, value=stored, value_display=display, note=note, timezone=timezone, now=now
    )
    write_audit(
        session,
        at=now,
        actor=Actor.USER,
        action="fact.corrected",
        user_id=user_id,
        target_type="fact",
        target_id=str(fact.id),
        details={"version_id": str(applied.version.id), "superseded": len(applied.changed)},
    )
    return applied


def forget(session: Session, *, user_id: UUID, fact: Fact, now: datetime) -> int:
    count = delete_fact(session, fact, now)
    write_audit(
        session,
        at=now,
        actor=Actor.USER,
        action="fact.deleted",
        user_id=user_id,
        target_type="fact",
        target_id=str(fact.id),
        details={"versions": count},
    )
    return count
