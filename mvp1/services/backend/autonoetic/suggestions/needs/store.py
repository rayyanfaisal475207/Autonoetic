"""The ``need_predictions`` records of v1 and their lifecycle (REQ-4.15-01, REQ-4.15-17).

A topic has at most one open record. Detecting the same need again (same state, status and
configuration) writes nothing, so hourly ticks and repeated events do not pile up rows and
downstream stages keep one stable need ID. A record closes when:

* it is replaced: the need is there, but what it was derived from or its status changed;
* the need is gone: ``resolved`` (a ``no_need`` record keeps its status);
* its validity ended: ``expired``;
* its evidence was deleted: ``withdrawn`` (``service.withdraw_item``).

A pass closes only needs of the types it evaluated. A need "Suggest now" found beyond its lead
window stays open until its window opens or its validity ends, since an ordinary pass does not
look that far.
"""

from collections.abc import Collection, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from uuid import UUID

from autonoetic_contracts.events import EventEnvelope, EventType
from autonoetic_contracts.ids import uuid7
from autonoetic_contracts.proactive import (
    NeedComponents,
    NeedPrediction,
    NeedStatus,
    NeedType,
    SubjectKind,
    SubjectRef,
)
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from autonoetic.db.models import NeedPrediction as NeedRow
from autonoetic.db.outbox import add_event
from autonoetic.suggestions.needs.base import Finding
from autonoetic.suggestions.needs.engine import BEYOND_LEAD, Evaluated

V1 = "v1"
PLANNING_NEEDS = frozenset(
    {NeedType.GOAL_STALLED, NeedType.MISSING_MILESTONE, NeedType.SCHEDULE_CONFLICT}
)  # the goal needs that trigger the Planning Agent (M3-08)
OPEN_NEED = (NeedStatus.DETECTED.value, NeedStatus.UNCERTAIN.value)


@dataclass
class Changes:
    """What a pass has to write."""

    keep: dict[str, UUID] = field(default_factory=dict)  # topic → its open record
    insert: list[Evaluated] = field(default_factory=list)
    close: list[tuple[NeedRow, str]] = field(default_factory=list)  # and the status to set

    def __bool__(self) -> bool:
        return bool(self.insert or self.close)


def lock_user(session: Session, user_id: UUID) -> None:
    """One detection pass per user at a time (a tick, an event and a card may coincide)."""
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"),
        {"k": f"need_detector:{user_id}"},
    )


def _closed_as(row: NeedRow, now: datetime) -> str:
    if row.status not in OPEN_NEED:
        return row.status
    expired = row.valid_until is not None and row.valid_until <= now
    return NeedStatus.EXPIRED.value if expired else NeedStatus.RESOLVED.value


def compare(
    session: Session,
    evaluated: Sequence[Evaluated],
    *,
    types: Collection[NeedType],
    config_version: str,
    now: datetime,
    requested: bool,
) -> Changes:
    """The difference between what is open and what this pass found."""
    changes = Changes()
    found = {e.finding.topic_key: e for e in evaluated}
    rows = session.scalars(
        select(NeedRow)
        .where(NeedRow.detector == V1, NeedRow.closed_at.is_(None))
        .order_by(NeedRow.created_at, NeedRow.id)
    ).all()
    evaluated_types = {t.value for t in types}
    for row in rows:
        ended = row.valid_until is not None and row.valid_until <= now
        got = found.get(row.topic_key)
        if got is None:
            unseen = not requested and BEYOND_LEAD in row.reason_codes
            if ended or (row.need_type in evaluated_types and not unseen):
                changes.close.append((row, _closed_as(row, now)))
            continue
        same = (row.state_hash, row.status, row.config_version) == (
            got.finding.state_hash,
            got.status.value,
            config_version,
        )
        # Once the window opens the need is no longer "ahead": it is recorded as due.
        same = same and (BEYOND_LEAD in row.reason_codes) == got.finding.beyond_lead
        if same and not ended:
            changes.keep[row.topic_key] = row.id
        else:
            changes.close.append((row, _closed_as(row, now)))
    changes.insert = [e for topic, e in found.items() if topic not in changes.keep]
    return changes


def _evidence(e: Evaluated) -> list[dict[str, Any]]:
    if "SOURCE_NOT_PERMITTED" in e.reasons:
        return []  # nothing may point at a source the user keeps out of suggestions
    return [
        {
            "kind": s.kind,
            "ref": str(s.ref),
            "source_item_id": str(s.source_item_id) if s.source_item_id else None,
        }
        for s in e.finding.signals
    ]


def _event(row: NeedRow, now: datetime) -> EventEnvelope:
    return EventEnvelope.create(
        event_id=uuid7(now),
        event_type=EventType.NEED_DETECTED,
        user_id=row.user_id,
        aggregate_type="need",
        aggregate_id=row.id,
        aggregate_version=1,
        occurred_at=now,
        payload={"need_id": str(row.id), "need_type": row.need_type, "status": row.status},
    )


def apply(
    session: Session,
    changes: Changes,
    *,
    user_id: UUID,
    run_id: UUID,
    config_version: str,
    now: datetime,
) -> dict[str, UUID]:
    """Close and insert; every found topic's open record afterwards. A detected or uncertain
    need is announced with ``need.detected``."""
    for row, status in changes.close:
        row.status = status
        row.closed_at = now
    session.flush()  # before the inserts: a topic has one open record
    ids = dict(changes.keep)
    for e in changes.insert:
        card = e.finding.card
        row = NeedRow(
            id=uuid7(now),
            user_id=user_id,
            run_id=run_id,
            detector=V1,
            need_type=e.finding.need_type.value,
            topic_key=e.finding.topic_key,
            state_hash=e.finding.state_hash,
            subject_refs=[s.model_dump(mode="json") for s in e.finding.subjects],
            need_confidence=e.scored.need_confidence,
            components={
                "rule_strength": e.scored.rule_strength,
                "evidence_confidence": e.scored.evidence_confidence,
                "entity_confidence": e.scored.entity_confidence,
            },
            reason_codes=list(e.reasons),
            evidence=_evidence(e),
            due_at=card.due_at if card is not None else e.finding.valid_until,
            valid_until=e.finding.valid_until,
            config_version=config_version,
            status=e.status.value,
            created_at=now,
            closed_at=None,
        )
        session.add(row)
        session.flush()
        ids[row.topic_key] = row.id
        if row.status in OPEN_NEED:
            add_event(session, _event(row, now), created_at=now)
        if row.status == NeedStatus.DETECTED.value and not e.finding.check_in_only:
            _request_planning(session, row, e.finding, now)
    return ids


def _request_planning(session: Session, row: NeedRow, finding: Finding, now: datetime) -> None:
    """A new detected goal need (``goal_stalled``, ``missing_milestone``, ``schedule_conflict``)
    is a planning trigger (REQ-4.13-05): M3-08's hook, once per need record. A check-in-only
    need is not: the goal is waiting for the user's decision, not for a plan."""
    if finding.need_type not in PLANNING_NEEDS:
        return
    goal = next((s.id for s in finding.subjects if s.kind is SubjectKind.GOAL), None)
    if goal is None:
        return
    from autonoetic_contracts.planning import PlanTrigger

    # Imported here, as the goal store does: the planning package loads its agent's
    # configuration, which the need detector has no other use for.
    from autonoetic.plans.requests import goal_need

    trigger = PlanTrigger(finding.need_type.value)
    goal_need(session, user_id=row.user_id, need=trigger, goal_id=goal, need_id=row.id, now=now)


def to_contract(row: NeedRow) -> NeedPrediction:
    """A v1 record as ``NeedPrediction`` v1. A withdrawn record has no contract form."""
    if row.detector != V1 or row.status == "withdrawn":
        raise ValueError("only a live v1 record is a NeedPrediction")
    if row.need_confidence is None or row.valid_until is None or row.config_version is None:
        raise ValueError("a v1 record has its confidence, validity end and configuration")
    return NeedPrediction(
        need_id=row.id,
        need_type=NeedType(row.need_type),
        subject_refs=[SubjectRef.model_validate(s) for s in row.subject_refs],
        need_confidence=row.need_confidence,
        components=NeedComponents.model_validate(row.components),
        reason_codes=list(row.reason_codes),
        evidence_ids=[UUID(str(e["ref"])) for e in row.evidence],
        status=NeedStatus(row.status),
        detected_at=row.created_at,
        valid_until=row.valid_until,
        run_id=row.run_id,
        config_version=row.config_version,
    )


def open_needs(session: Session, now: datetime) -> list[NeedPrediction]:
    """The user's needs that hold now, soonest end first: what the next stage works on."""
    rows = session.scalars(
        select(NeedRow)
        .where(
            NeedRow.detector == V1,
            NeedRow.closed_at.is_(None),
            NeedRow.status.in_(OPEN_NEED),
            NeedRow.valid_until > now,
        )
        .order_by(NeedRow.valid_until, NeedRow.id)
    ).all()
    return [to_contract(row) for row in rows]
