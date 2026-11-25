"""World state (C13, MVP 1 basic): turn verified claims into facts and versions.

The only writer of ``facts`` and ``fact_versions``. Versions are never overwritten; a new value
is a new version, and the older one becomes ``superseded`` or ``disputed`` with a reason code.

The MVP 1 subset of the conflict algorithm (implementation plan, "Global conflict hierarchy"):

1. Same value as the current (or a disputed) version → attach the evidence (``REINFORCED``).
   A value restated after being superseded, or newly confirmed by the user, is a new version.
2. Against the incumbent (the current version, or the disputed versions when there is none):
   * incumbent confirmed by the user, new one not → new is ``disputed`` (``BELOW_USER_CONFIRMED``);
   * new one confirmed by the user → it wins (``USER_CONFIRMED``);
   * all of the incumbent's evidence is an older version of the same document → the newer
     version wins (``SAME_SOURCE_NEWER_VERSION``), and the reverse is ``OLDER_SOURCE_VERSION``;
   * higher authority wins (``HIGHER_AUTHORITY``), lower is ``disputed`` (``LOWER_AUTHORITY``);
   * equal authority: for time-sensitive claims the newer evidence wins
     (``NEWER_EQUAL_AUTHORITY``, or ``OLDER_EQUAL_AUTHORITY`` for the older one); for stable
     claims both become ``disputed`` and the fact has no current version
     (``UNRESOLVED_CONFLICT``: ask the user).

Corrections, supersession of facts missing from a new document version, and the remaining
rules belong to MVP1 5.
"""

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from autonoetic_contracts.enums import ClaimStability, SourceAuthority
from autonoetic_contracts.events import EventEnvelope, EventType
from autonoetic_contracts.extraction import PREDICATE_STABILITY, Predicate, TemporalPrecision
from autonoetic_contracts.facts import claim_key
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

AUTHORITY_RANK: dict[str, int] = {
    SourceAuthority.USER_CORRECTION.value: 0,
    SourceAuthority.USER_EXPLICIT.value: 1,
    SourceAuthority.AUTHORITATIVE_ISSUER.value: 2,
    SourceAuthority.SYSTEM_OF_RECORD.value: 2,
    SourceAuthority.DIRECT_PARTICIPANT.value: 3,
    SourceAuthority.INFORMAL_THIRD_PARTY.value: 4,
    SourceAuthority.DERIVED_INFERENCE.value: 5,
    SourceAuthority.UNKNOWN.value: 6,
}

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


def _event(event_type: EventType, fact: Fact, version: FactVersion, now: datetime) -> EventEnvelope:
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


def _attach(session: Session, version: FactVersion, evidence_ids: list[UUID], role: str) -> None:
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


def _sources(session: Session, version_id: UUID) -> set[tuple[UUID, int]]:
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


def _rank(version: FactVersion) -> int:
    return AUTHORITY_RANK.get(version.source_authority, AUTHORITY_RANK["unknown"])


def _compare(
    session: Session, new: FactVersion, new_source: tuple[UUID, int], incumbent: FactVersion
) -> str:
    """The reason code for how ``new`` relates to ``incumbent``."""
    new_confirmed = new.verification == "user_confirmed"
    old_confirmed = incumbent.verification == "user_confirmed"
    if old_confirmed and not new_confirmed:
        return "BELOW_USER_CONFIRMED"
    if new_confirmed and not old_confirmed:
        return "USER_CONFIRMED"
    sources = _sources(session, incumbent.id)
    if sources and all(item == new_source[0] for item, _ in sources):
        if all(number < new_source[1] for _, number in sources):
            return "SAME_SOURCE_NEWER_VERSION"
        if all(number > new_source[1] for _, number in sources):
            return "OLDER_SOURCE_VERSION"
    if _rank(new) < _rank(incumbent):
        return "HIGHER_AUTHORITY"
    if _rank(new) > _rank(incumbent):
        return "LOWER_AUTHORITY"
    if new.claim_stability == ClaimStability.TIME_SENSITIVE.value:
        return (
            "NEWER_EQUAL_AUTHORITY"
            if new.evidence_time > incumbent.evidence_time
            else "OLDER_EQUAL_AUTHORITY"
        )
    return "UNRESOLVED_CONFLICT"


WINS = {"USER_CONFIRMED", "SAME_SOURCE_NEWER_VERSION", "HIGHER_AUTHORITY", "NEWER_EQUAL_AUTHORITY"}
LOSES_SUPERSEDED = {"OLDER_SOURCE_VERSION", "OLDER_EQUAL_AUTHORITY"}
LOSES_DISPUTED = {"BELOW_USER_CONFIRMED", "LOWER_AUTHORITY"}


def apply_claim(session: Session, claim: ClaimInput, now: datetime) -> Applied:
    key = claim_key(claim.subject_entity_id, claim.predicate, claim.qualifier_key)
    fact = session.scalar(
        select(Fact).where(Fact.user_id == claim.user_id, Fact.claim_key == key).with_for_update()
    )
    if fact is None:
        fact = Fact(
            id=uuid7(now),
            user_id=claim.user_id,
            subject_entity_id=claim.subject_entity_id,
            predicate=claim.predicate.value,
            qualifier_key=claim.qualifier_key,
            claim_key=key,
            group_status="resolved",
            current_version_id=None,
            created_at=now,
            updated_at=now,
            row_version=1,
        )
        session.add(fact)
        session.flush()

    live = session.scalars(
        select(FactVersion).where(
            FactVersion.fact_id == fact.id, FactVersion.claim_status != "deleted"
        )
    ).all()
    digest = value_hash(claim.value)
    for existing in live:
        # Reinforce only a live statement of the same value. A value restated after it was
        # superseded is a new statement and competes again; a user confirmation of an
        # unconfirmed value becomes its own confirmed version.
        if (
            existing.value_hash == digest
            and existing.claim_status in ("current", "disputed")
            and not (
                claim.verification == "user_confirmed" and existing.verification != "user_confirmed"
            )
        ):
            _attach(session, existing, claim.evidence_ids, "supports")
            session.flush()
            existing.independent_support_count = support_count(session, existing.id)
            return Applied(fact, existing, "REINFORCED")

    valid_until, stale_after = validity(
        claim.predicate, claim.value, claim.evidence_time, claim.timezone
    )
    version = FactVersion(
        id=uuid7(now),
        user_id=claim.user_id,
        fact_id=fact.id,
        value=claim.value,
        value_display=claim.value_display[:500],
        value_hash=digest,
        info_type=claim.info_type,
        valid_from=None,
        valid_until=valid_until,
        evidence_time=claim.evidence_time,
        claim_status="current",
        claim_stability=PREDICATE_STABILITY[claim.predicate].value,
        verification=claim.verification,
        retention_tier="durable",
        source_authority=claim.source_authority,
        source_reliability=claim.source_reliability,
        confidence=claim.confidence,
        confidence_components=claim.confidence_components,
        independent_support_count=1,
        supersedes_version_id=None,
        superseded_by_version_id=None,
        selection_reason_code="FIRST_EVIDENCE",
        selection_reason_detail=None,
        stale_after=stale_after,
        sensitivity=claim.sensitivity,
        extraction_run_id=claim.extraction_run_id,
        created_by=claim.created_by,
        created_at=now,
    )
    current = next((v for v in live if v.id == fact.current_version_id), None)
    disputed = [v for v in live if v.claim_status == "disputed"] if current is None else []
    incumbents = [current] if current is not None else disputed
    changed: list[FactVersion] = []
    reason = "FIRST_EVIDENCE"
    source = (claim.source_item_id, claim.version_no)

    if incumbents:
        reasons = [_compare(session, version, source, old) for old in incumbents]
        if all(r in WINS for r in reasons):
            reason = reasons[0]
            for old in incumbents:
                old.claim_status = "superseded"
                old.superseded_by_version_id = version.id
                changed.append(old)
            version.supersedes_version_id = incumbents[0].id
            fact.current_version_id = version.id
            fact.group_status = "resolved"
        elif any(r in LOSES_SUPERSEDED for r in reasons) and current is not None:
            reason = reasons[0]
            version.claim_status = "superseded"
            version.superseded_by_version_id = current.id
        elif any(r == "UNRESOLVED_CONFLICT" for r in reasons) or current is None:
            reason = "UNRESOLVED_CONFLICT" if "UNRESOLVED_CONFLICT" in reasons else reasons[0]
            version.claim_status = "disputed"
            if reason == "UNRESOLVED_CONFLICT":
                for old in incumbents:
                    if old.claim_status != "disputed":
                        old.claim_status = "disputed"
                        old.selection_reason_code = "UNRESOLVED_CONFLICT"
                        changed.append(old)
                fact.current_version_id = None
                fact.group_status = "disputed"
        else:  # LOSES_DISPUTED against a current version
            reason = next(r for r in reasons if r in LOSES_DISPUTED)
            version.claim_status = "disputed"
    else:
        fact.current_version_id = version.id
        fact.group_status = "resolved"

    version.selection_reason_code = reason
    session.add(version)
    session.flush()
    _attach(session, version, claim.evidence_ids, "supports")
    if current is not None and version.claim_status == "disputed":
        _attach(session, current, claim.evidence_ids, "contradicts")
    fact.updated_at = now
    fact.row_version += 1
    session.flush()
    add_event(session, _event(EventType.FACT_VERSION_CREATED, fact, version, now), created_at=now)
    for old in changed:
        kind = (
            EventType.FACT_SUPERSEDED
            if old.claim_status == "superseded"
            else EventType.FACT_DISPUTED
        )
        add_event(session, _event(kind, fact, old, now), created_at=now)
    return Applied(fact, version, reason, changed)


def recompute_after_removal(session: Session, fact: Fact, now: datetime) -> str:
    """Choose the fact's current version again after versions lost all their evidence.

    The remaining versions compete under the same order: user-confirmed first, then
    authority, then (for time-sensitive claims) the newest evidence. Equal stable claims with
    different values leave the fact disputed. A fact with no versions left is deleted.
    """
    remaining = session.scalars(
        select(FactVersion).where(
            FactVersion.fact_id == fact.id, FactVersion.claim_status != "deleted"
        )
    ).all()
    if not remaining:
        session.delete(fact)
        return "FACT_REMOVED"
    ordered = sorted(
        remaining,
        key=lambda v: (
            v.verification != "user_confirmed",
            _rank(v),
            -v.evidence_time.timestamp(),
        ),
    )
    best = ordered[0]
    ties = [
        v
        for v in ordered
        if v.verification == best.verification
        and _rank(v) == _rank(best)
        and v.value_hash != best.value_hash
    ]
    stable = best.claim_stability == ClaimStability.STABLE.value
    if ties and stable:
        for version in [best, *ties]:
            version.claim_status = "disputed"
            version.selection_reason_code = "UNRESOLVED_CONFLICT"
        fact.current_version_id = None
        fact.group_status = "disputed"
        reason = "UNRESOLVED_CONFLICT"
    else:
        if best.claim_status != "current":
            best.claim_status = "current"
            best.superseded_by_version_id = None
            best.selection_reason_code = "RECOMPUTED_AFTER_DELETION"
        fact.current_version_id = best.id
        fact.group_status = "resolved"
        reason = "RECOMPUTED_AFTER_DELETION"
    fact.updated_at = now
    fact.row_version += 1
    return reason
