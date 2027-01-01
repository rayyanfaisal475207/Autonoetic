"""The user's direct actions on memory: correct, confirm, pin and forget a fact.

One implementation for the memory routes and for typed feedback, so both behave identically:
the change applies at once, inside the caller's transaction, and is audited.

* **Confirm** (REQ-4.11-04): the chosen version (the current one by default, or one of the
  disputed ones) is restated as a new ``user_confirmed`` version with the same value and
  evidence. The world state ranks user-confirmed versions above any passive evidence, so a
  later document can only dispute it or, if authoritative and newer, ask the user again; it
  never silently replaces it. The confirmed version keeps its document evidence and stays a
  ``system`` version, so deleting that document still removes it (the user vouched for the
  value; they did not state it, as a correction does).
* **Pin** (REQ-4.11-08): ``facts.pinned_at`` is set; while pinned, every version of the fact is
  ``durable`` (enforced by the database). A pin never changes what is current or eligible.
  Deleting the fact removes the pin.
"""

from datetime import datetime
from typing import Any
from uuid import UUID

from autonoetic_contracts.extraction import Predicate
from sqlalchemy import select
from sqlalchemy.orm import Session

from autonoetic.db.models import (
    DocumentVersion,
    Evidence,
    Fact,
    FactVersion,
    FactVersionEvidence,
    User,
)
from autonoetic.extraction import dates
from autonoetic.memory.entities import resolve_entity
from autonoetic.policy.audit import Actor, write_audit
from autonoetic.world_state import (
    Applied,
    ClaimInput,
    apply_claim,
    apply_correction,
    delete_fact,
)
from autonoetic.world_state.corrections import undo_correction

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


class NothingToConfirmError(Exception):
    """No current version (or the chosen version is not current or disputed)."""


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


def _check(session: Session, fact: Fact, expected_row_version: int | None) -> None:
    if expected_row_version is not None and expected_row_version != fact.row_version:
        raise StaleFactError(str(fact.id))
    if is_deleted(session, fact):
        raise FactDeletedError(str(fact.id))


def correct(
    session: Session,
    *,
    user_id: UUID,
    fact: Fact,
    value: str,
    note: str | None,
    now: datetime,
    expected_row_version: int | None = None,
    valid_from: datetime | None = None,
    valid_until: datetime | None = None,
) -> Applied:
    _check(session, fact, expected_row_version)
    user = session.get(User, user_id)
    timezone = user.timezone if user else "UTC"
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
        valid_from=valid_from,
        valid_until=valid_until,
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


def undo(session: Session, *, user_id: UUID, correction_id: UUID, now: datetime) -> Fact:
    """Undo a correction within ten minutes (REQ-4.7-17): the previous value is current again
    and the correction stays in the history (world_state/corrections.py)."""
    fact, row = undo_correction(session, user_id=user_id, correction_id=correction_id, now=now)
    write_audit(
        session,
        at=now,
        actor=Actor.USER,
        action="fact.correction_undone",
        user_id=user_id,
        target_type="fact",
        target_id=str(fact.id),
        details={
            "correction_id": str(row.id),
            "restored_version_id": str(fact.current_version_id)
            if fact.current_version_id
            else None,
        },
    )
    return fact


def confirm(
    session: Session,
    *,
    user_id: UUID,
    fact: Fact,
    now: datetime,
    version_id: UUID | None = None,
    expected_row_version: int | None = None,
) -> Applied:
    """Restate the chosen version as ``user_confirmed`` (see the module docstring). Confirming
    a version that is already confirmed and current changes nothing (``ALREADY_CONFIRMED``)."""
    _check(session, fact, expected_row_version)
    chosen = version_id or fact.current_version_id
    target = session.get(FactVersion, chosen) if chosen is not None else None
    if (
        target is None
        or target.fact_id != fact.id
        or target.claim_status not in ("current", "disputed")
    ):
        raise NothingToConfirmError(str(fact.id))
    if target.verification == "user_confirmed" and target.claim_status == "current":
        return Applied(fact, target, "ALREADY_CONFIRMED")
    support = session.execute(
        select(Evidence.id, Evidence.source_item_id, DocumentVersion.version_no)
        .join(FactVersionEvidence, FactVersionEvidence.evidence_id == Evidence.id)
        .join(DocumentVersion, DocumentVersion.id == Evidence.document_version_id)
        .where(
            FactVersionEvidence.fact_version_id == target.id,
            FactVersionEvidence.role == "supports",
        )
        .order_by(DocumentVersion.version_no.desc(), Evidence.id)
    ).all()
    if not support or target.value is None or target.value_display is None:
        raise NothingToConfirmError(str(fact.id))  # nothing left that states it
    user = session.get(User, user_id)
    applied = apply_claim(
        session,
        ClaimInput(
            user_id=user_id,
            subject_entity_id=fact.subject_entity_id,
            predicate=Predicate(fact.predicate),
            qualifier_key=fact.qualifier_key,
            value=dict(target.value),
            value_display=target.value_display,
            info_type=target.info_type,
            evidence_ids=[row[0] for row in support],
            evidence_time=target.evidence_time,
            source_item_id=support[0][1],
            version_no=support[0][2],
            source_authority=target.source_authority,
            source_reliability=target.source_reliability,
            confidence=target.confidence,
            confidence_components=dict(target.confidence_components),
            sensitivity=target.sensitivity,
            timezone=user.timezone if user else "UTC",
            extraction_run_id=target.extraction_run_id,
            verification="user_confirmed",
        ),
        now,
    )
    if target.id != applied.version.id:
        # The confirmed restatement replaces the version the user chose (a disputed one is
        # not among the incumbents the world state supersedes, so it is done here).
        target.claim_status = "superseded"
        target.superseded_by_version_id = applied.version.id
        target.selection_reason_code = "RESTATED_AS_CONFIRMED"
    write_audit(
        session,
        at=now,
        actor=Actor.USER,
        action="fact.confirmed",
        user_id=user_id,
        target_type="fact",
        target_id=str(fact.id),
        details={"version_id": str(applied.version.id), "confirmed_version_id": str(target.id)},
    )
    return applied


def pin(
    session: Session,
    *,
    user_id: UUID,
    fact: Fact,
    pinned: bool,
    now: datetime,
    expected_row_version: int | None = None,
) -> bool:
    """Pin or unpin; True if this changed anything. Never touches versions or eligibility."""
    _check(session, fact, expected_row_version)
    if (fact.pinned_at is not None) == pinned:
        return False
    fact.pinned_at = now if pinned else None
    fact.updated_at = now
    fact.row_version += 1
    write_audit(
        session,
        at=now,
        actor=Actor.USER,
        action="fact.pinned" if pinned else "fact.unpinned",
        user_id=user_id,
        target_type="fact",
        target_id=str(fact.id),
        details={},
    )
    session.flush()
    return True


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
