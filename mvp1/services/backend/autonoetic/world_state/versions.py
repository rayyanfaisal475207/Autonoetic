"""Fact versions: the claim a writer hands the world state, value identity, validity, evidence
links and the outbox events a change emits."""

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from autonoetic_contracts.events import EventEnvelope, EventType
from autonoetic_contracts.extraction import Predicate, TemporalPrecision
from autonoetic_contracts.ids import uuid7
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from autonoetic.db.models import (
    DocumentVersion,
    Evidence,
    Fact,
    FactVersion,
    FactVersionEvidence,
)
from autonoetic.db.outbox import add_event

SCHEDULE = {Predicate.HAS_DEADLINE, Predicate.DUE_DATE, Predicate.EVENT_TIME}
STATUS = {Predicate.PROJECT_STATUS, Predicate.MILESTONE_STATUS}
ROLE = {Predicate.SUPERVISED_BY, Predicate.MEMBER_OF, Predicate.WORKS_ON}
CONTACT = {Predicate.EMAIL_OF, Predicate.HANDLE_OF}
STALE_AFTER = {
    "status": timedelta(days=30),
    "role": timedelta(days=180),
    "contact": timedelta(days=365),
}


@dataclass(frozen=True)
class ClaimInput:
    user_id: UUID
    subject_entity_id: UUID
    predicate: Predicate
    qualifier_key: str | None
    value: dict[str, Any]
    value_display: str
    info_type: str
    evidence_ids: list[UUID]
    evidence_time: datetime
    source_item_id: UUID
    version_no: int
    source_authority: str
    source_reliability: float
    confidence: float
    confidence_components: dict[str, float]
    sensitivity: str
    timezone: str
    extraction_run_id: UUID | None
    verification: str = "unverified"
    created_by: str = "system"
    authoritative_tag: bool = False  # stated by a source the user tagged authoritative
    hedged: bool = False  # "possibly": waits as a possible value, never becomes current alone
    valid_from: datetime | None = None  # when the stated value took effect, if the text says


@dataclass
class Applied:
    fact: Fact
    version: FactVersion
    reason: str
    changed: list[FactVersion] = field(default_factory=list)  # versions whose status changed


def value_hash(value: dict[str, Any]) -> str:
    kind = value.get("type")
    if kind == "temporal":
        identity: dict[str, Any] = {"t": value.get("precision"), "v": value.get("value")}
    elif kind == "entity":
        identity = {"e": value.get("entity_id")}
    else:
        identity = {"x": " ".join(str(value.get("text", "")).casefold().split())}
    raw = json.dumps(identity, sort_keys=True, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()


def agrees(a: dict[str, Any], b: dict[str, Any]) -> bool:
    """Two values say the same thing: the same value, or a date and a time on that date
    ("Friday 13 March" and "Friday 13 March 2026, 12:00" are not a conflict)."""
    if value_hash(a) == value_hash(b):
        return True
    if a.get("type") != "temporal" or b.get("type") != "temporal":
        return False
    precisions = {a.get("precision"), b.get("precision")}
    if precisions != {TemporalPrecision.DATE.value, TemporalPrecision.DATETIME.value}:
        return False
    try:
        days = {datetime.fromisoformat(str(v["value"])).date() for v in (a, b)}
    except (KeyError, ValueError):
        return False
    return len(days) == 1


def validity(
    predicate: Predicate, value: dict[str, Any], evidence_time: datetime, timezone: str
) -> tuple[datetime | None, datetime | None]:
    """(valid_until, stale_after) from the predicate class."""
    if predicate in SCHEDULE and value.get("type") == "temporal" and value.get("value"):
        if value.get("precision") == TemporalPrecision.DATETIME.value:
            moment = datetime.fromisoformat(str(value["value"]))
        else:
            day = datetime.fromisoformat(str(value["value"])).date()
            moment = datetime.combine(day + timedelta(days=1), time(0), ZoneInfo(timezone))
        return moment, moment
    if predicate in STATUS:
        return None, evidence_time + STALE_AFTER["status"]
    if predicate in ROLE:
        return None, evidence_time + STALE_AFTER["role"]
    if predicate in CONTACT:
        return None, evidence_time + STALE_AFTER["contact"]
    return None, None


def fact_event(
    event_type: EventType, fact: Fact, version: FactVersion, now: datetime
) -> EventEnvelope:
    return EventEnvelope.create(
        event_id=uuid7(now),
        event_type=event_type,
        user_id=fact.user_id,
        aggregate_type="fact",
        aggregate_id=fact.id,
        aggregate_version=fact.row_version,
        occurred_at=now,
        payload={
            "fact_id": str(fact.id),
            "version_id": str(version.id),
            "claim_status": version.claim_status,
            "supersedes_version_id": str(version.supersedes_version_id)
            if version.supersedes_version_id
            else None,
        },
    )


def status_events(session: Session, fact: Fact, changed: list[FactVersion], now: datetime) -> None:
    """One ``fact.superseded`` and one ``fact.disputed`` event at most per change.

    The outbox key is (event type, fact, row version), so a change that supersedes several
    versions at once (the user confirming one of several disputed values, or correcting a
    disputed fact) is one event naming the first of them; the fact's versions hold the rest.
    """
    emitted: set[EventType] = set()
    for old in changed:
        kind = (
            EventType.FACT_SUPERSEDED
            if old.claim_status == "superseded"
            else EventType.FACT_DISPUTED
        )
        if kind not in emitted:
            emitted.add(kind)
            add_event(session, fact_event(kind, fact, old, now), created_at=now)


def attach(session: Session, version: FactVersion, evidence_ids: list[UUID], role: str) -> None:
    for evidence_id in evidence_ids:
        session.execute(
            insert(FactVersionEvidence)
            .values(
                fact_version_id=version.id,
                evidence_id=evidence_id,
                user_id=version.user_id,
                role=role,
            )
            .on_conflict_do_nothing()
        )


def support_count(session: Session, version_id: UUID) -> int:
    fingerprints = session.scalars(
        select(Evidence.origin_fingerprint)
        .join(FactVersionEvidence, FactVersionEvidence.evidence_id == Evidence.id)
        .where(
            FactVersionEvidence.fact_version_id == version_id,
            FactVersionEvidence.role == "supports",
        )
        .distinct()
    ).all()
    return len(fingerprints)


def sources(session: Session, version_id: UUID) -> set[tuple[UUID, int]]:
    rows = session.execute(
        select(Evidence.source_item_id, DocumentVersion.version_no)
        .join(FactVersionEvidence, FactVersionEvidence.evidence_id == Evidence.id)
        .join(DocumentVersion, DocumentVersion.id == Evidence.document_version_id)
        .where(
            FactVersionEvidence.fact_version_id == version_id,
            FactVersionEvidence.role == "supports",
        )
    ).all()
    return {(row[0], row[1]) for row in rows}
