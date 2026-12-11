"""World state (C13, MVP 1 basic): turn verified claims into facts and versions.

The only writer of ``facts`` and ``fact_versions``. Versions are never overwritten; a new value
is a new version, and the older one becomes ``superseded`` or ``disputed`` with a reason code.

The MVP 1 subset of the conflict algorithm (implementation plan, "Global conflict hierarchy"):

1. Same value as the current (or a disputed) version → attach the evidence (``REINFORCED``).
   A value restated after being superseded, or newly confirmed by the user, is a new version.
2. Against the incumbent (the current version, or the disputed versions when there is none):
   * new one confirmed by the user → it wins (``USER_CONFIRMED``), also over an older decision;
   * incumbent confirmed by the user (a correction), new one not: newer authoritative evidence
     (rank ≤ system of record) reopens the question: the new version is ``pending_verification``,
     the fact ``disputed``, the correction stays current and the user is asked
     (``CORRECTION_CHALLENGED_BY_AUTHORITY``); anything else is ``disputed``
     (``BELOW_USER_CONFIRMED``);
   * all of the incumbent's evidence is an older version of the same document → the newer
     version wins (``SAME_SOURCE_NEWER_VERSION``), and the reverse is ``OLDER_SOURCE_VERSION``;
   * higher authority wins (``HIGHER_AUTHORITY``), lower is ``disputed`` (``LOWER_AUTHORITY``);
   * equal authority: for time-sensitive claims the newer evidence wins
     (``NEWER_EQUAL_AUTHORITY``, or ``OLDER_EQUAL_AUTHORITY`` for the older one); for stable
     claims both become ``disputed`` and the fact has no current version
     (``UNRESOLVED_CONFLICT``: ask the user).

Transitions (MVP1 5): ``apply_correction`` (the user's value, ``USER_CORRECTION``),
``supersede_missing`` (a fact not restated in a document's new version stops being current,
``MISSING_FROM_NEW_VERSION``), ``reselect_current`` (after a deletion or retirement, the best
version still stated becomes current) and ``delete_fact`` (content removed, claim-key
tombstone so the claim is not learned again).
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
from sqlalchemy import delete, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from autonoetic.db.models import (
    DocumentVersion,
    Evidence,
    Fact,
    FactVersion,
    FactVersionEvidence,
    Tombstone,
)
from autonoetic.db.outbox import add_event
from autonoetic.db.stored_responses import forget_stored_responses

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


def _status_events(session: Session, fact: Fact, changed: list[FactVersion], now: datetime) -> None:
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
            add_event(session, _event(kind, fact, old, now), created_at=now)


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
    if new_confirmed:
        return "USER_CONFIRMED"  # the user's newest decision wins, also over an older one
    if old_confirmed:
        # A user correction outranks the evidence available when it was made. Later evidence
        # from an authoritative source reopens the question instead of overriding the user.
        challenged = _rank(new) <= CHALLENGE_RANK and new.evidence_time > incumbent.created_at
        return "CORRECTION_CHALLENGED_BY_AUTHORITY" if challenged else "BELOW_USER_CONFIRMED"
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


CHALLENGE_RANK = AUTHORITY_RANK[SourceAuthority.SYSTEM_OF_RECORD.value]


class ClaimSuppressedError(Exception):
    """The user deleted this fact: the same claim is not learned again (claim-key tombstone)."""


WINS = {"USER_CONFIRMED", "SAME_SOURCE_NEWER_VERSION", "HIGHER_AUTHORITY", "NEWER_EQUAL_AUTHORITY"}
LOSES_SUPERSEDED = {"OLDER_SOURCE_VERSION", "OLDER_EQUAL_AUTHORITY"}
LOSES_DISPUTED = {"BELOW_USER_CONFIRMED", "LOWER_AUTHORITY"}


def apply_claim(session: Session, claim: ClaimInput, now: datetime) -> Applied:
    key = claim_key(claim.subject_entity_id, claim.predicate, claim.qualifier_key)
    if claim.created_by == "system" and _suppressed(session, claim.user_id, key):
        raise ClaimSuppressedError(key)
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
            and existing.claim_status in ("current", "disputed", "pending_verification")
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
        elif "CORRECTION_CHALLENGED_BY_AUTHORITY" in reasons and current is not None:
            # The correction stays current; the challenger waits for the user's decision.
            reason = "CORRECTION_CHALLENGED_BY_AUTHORITY"
            version.claim_status = "pending_verification"
            fact.group_status = "disputed"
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
    if current is not None and version.claim_status in ("disputed", "pending_verification"):
        _attach(session, current, claim.evidence_ids, "contradicts")
    fact.updated_at = now
    fact.row_version += 1
    session.flush()
    add_event(session, _event(EventType.FACT_VERSION_CREATED, fact, version, now), created_at=now)
    _status_events(session, fact, changed, now)
    return Applied(fact, version, reason, changed)


def _live(session: Session, version: FactVersion) -> bool:
    """Still stated somewhere usable: by the user, or in the current version of an active item."""
    if version.created_by == "user":
        return True
    return bool(
        session.execute(
            text(
                "SELECT EXISTS (SELECT 1 FROM fact_version_evidence fe"
                " JOIN evidence e ON e.id = fe.evidence_id"
                " JOIN source_items i ON i.id = e.source_item_id"
                " WHERE fe.fact_version_id = :v AND fe.role = 'supports' AND i.status = 'active'"
                " AND document_version_is_current(e.document_version_id))"
            ),
            {"v": version.id},
        ).scalar_one()
    )


def reselect_current(session: Session, fact: Fact, now: datetime, reason: str) -> str:
    """Choose the fact's current version again from the versions that are still stated.

    The candidates compete under the same order as new claims: user-confirmed first, then
    authority, then the newest evidence. Equal stable claims with different values leave the
    fact disputed. A version no longer stated anywhere stops being current (``reason``). A fact
    with no versions left is deleted; one whose versions are all historical has no current one.
    """
    versions = session.scalars(select(FactVersion).where(FactVersion.fact_id == fact.id)).all()
    if not versions:
        session.delete(fact)
        return "FACT_REMOVED"
    remaining = [v for v in versions if v.claim_status not in ("deleted", "pending_verification")]
    live = [v for v in remaining if _live(session, v)]
    fact.updated_at = now
    fact.row_version += 1
    dropped = [
        v for v in remaining if v not in live and v.claim_status in ("current", "disputed")
    ]
    for version in dropped:
        version.claim_status = "superseded"
        version.selection_reason_code = reason
    if dropped:
        # One event at the fact's new row version, naming the first version it retires: the
        # outbox key is (event type, fact, row version), so one event per version (or one at
        # the old row version, which the change before may have used) would repeat a key and
        # roll the whole extraction back.
        add_event(
            session, _event(EventType.FACT_SUPERSEDED, fact, dropped[0], now), created_at=now
        )
    if not live:
        fact.current_version_id = None
        fact.group_status = "unresolved"
        return "NO_CURRENT_EVIDENCE"
    ordered = sorted(
        live,
        key=lambda v: (v.verification != "user_confirmed", _rank(v), -v.evidence_time.timestamp()),
    )
    best = ordered[0]
    ties = [
        v
        for v in ordered
        if v.verification == best.verification
        and _rank(v) == _rank(best)
        and v.value_hash != best.value_hash
    ]
    if ties and best.claim_stability == ClaimStability.STABLE.value:
        for version in [best, *ties]:
            version.claim_status = "disputed"
            version.selection_reason_code = "UNRESOLVED_CONFLICT"
        fact.current_version_id = None
        fact.group_status = "disputed"
        return "UNRESOLVED_CONFLICT"
    if best.claim_status != "current":
        best.claim_status = "current"
        best.superseded_by_version_id = None
        best.selection_reason_code = "RESELECTED"
    for version in live:
        if version is not best and version.claim_status == "current":
            version.claim_status = "superseded"
            version.superseded_by_version_id = best.id
    fact.current_version_id = best.id
    fact.group_status = "resolved"
    return "RESELECTED"


def recompute_after_removal(session: Session, fact: Fact, now: datetime) -> str:
    """After versions lost all their evidence (a document was deleted)."""
    return reselect_current(session, fact, now, "NO_CURRENT_EVIDENCE")


def supersede_missing(
    session: Session, *, item_id: UUID, version_no: int, now: datetime
) -> list[FactVersion]:
    """After version ``version_no`` of an item was fully extracted: facts stated only in its
    older versions, and not again in this one, stop being current
    (``MISSING_FROM_NEW_VERSION``). A fact also stated elsewhere is re-decided from that."""
    candidates = session.scalars(
        select(FactVersion)
        .join(FactVersionEvidence, FactVersionEvidence.fact_version_id == FactVersion.id)
        .join(Evidence, Evidence.id == FactVersionEvidence.evidence_id)
        .where(
            Evidence.source_item_id == item_id,
            FactVersionEvidence.role == "supports",
            FactVersion.claim_status.in_(("current", "disputed")),
            FactVersion.created_by == "system",
        )
        .distinct()
    ).all()
    retired = []
    for version in candidates:
        sources = _sources(session, version.id)
        if sources and all(item == item_id and number < version_no for item, number in sources):
            retired.append(version)
    for fact_id in {v.fact_id for v in retired}:
        fact = session.get(Fact, fact_id)
        if fact is not None:
            reselect_current(session, fact, now, "MISSING_FROM_NEW_VERSION")
    return retired


def _tombstone_hash(key: str) -> str:
    return "sha256:" + hashlib.sha256(key.encode("utf-8")).hexdigest()


def _suppressed(session: Session, user_id: UUID, key: str) -> bool:
    found = session.scalar(
        select(Tombstone.id).where(
            Tombstone.user_id == user_id,
            Tombstone.kind == "claim_key",
            Tombstone.key_hash == _tombstone_hash(key),
        )
    )
    return found is not None


def apply_correction(
    session: Session,
    fact: Fact,
    *,
    value: dict[str, Any],
    value_display: str,
    note: str | None,
    timezone: str,
    now: datetime,
) -> Applied:
    """The user states the right value: a new ``user_confirmed`` version with
    ``user_correction`` authority becomes current, every other live version is superseded
    (``USER_CORRECTION``), and the history stays."""
    predicate = Predicate(fact.predicate)
    valid_until, stale_after = validity(predicate, value, now, timezone)
    version = FactVersion(
        id=uuid7(now),
        user_id=fact.user_id,
        fact_id=fact.id,
        value=value,
        value_display=value_display[:500],
        value_hash=value_hash(value),
        info_type="asserted_fact",
        valid_from=None,
        valid_until=valid_until,
        evidence_time=now,
        claim_status="current",
        claim_stability=PREDICATE_STABILITY[predicate].value,
        verification="user_confirmed",
        retention_tier="durable",
        source_authority=SourceAuthority.USER_CORRECTION.value,
        source_reliability=1.0,
        confidence=1.0,
        confidence_components={"user": 1.0},
        independent_support_count=0,
        supersedes_version_id=fact.current_version_id,
        superseded_by_version_id=None,
        selection_reason_code="USER_CORRECTION",
        selection_reason_detail=note[:300] if note else None,
        stale_after=stale_after,
        sensitivity="normal",
        extraction_run_id=None,
        created_by="user",
        created_at=now,
    )
    session.add(version)
    session.flush()
    changed = []
    for old in session.scalars(
        select(FactVersion).where(
            FactVersion.fact_id == fact.id,
            FactVersion.id != version.id,
            FactVersion.claim_status.in_(("current", "disputed", "pending_verification")),
        )
    ):
        old.claim_status = "superseded"
        old.superseded_by_version_id = version.id
        old.selection_reason_code = "USER_CORRECTION"
        changed.append(old)
    fact.current_version_id = version.id
    fact.group_status = "resolved"
    fact.updated_at = now
    fact.row_version += 1
    session.flush()
    add_event(session, _event(EventType.FACT_VERSION_CREATED, fact, version, now), created_at=now)
    _status_events(session, fact, changed, now)
    return Applied(fact, version, "USER_CORRECTION", changed)


def delete_fact(session: Session, fact: Fact, now: datetime) -> int:
    """The user deletes what the assistant knows: every version's content is removed, the
    evidence links go, and a claim-key tombstone stops the same claim being learned again."""
    versions = session.scalars(select(FactVersion).where(FactVersion.fact_id == fact.id)).all()
    if versions:
        session.execute(
            delete(FactVersionEvidence).where(
                FactVersionEvidence.fact_version_id.in_([v.id for v in versions])
            )
        )
    for version in versions:
        version.claim_status = "deleted"
        version.value = None
        version.value_display = None
        version.superseded_by_version_id = None
    fact.current_version_id = None
    fact.group_status = "unresolved"
    fact.pinned_at = None  # a pin lasts until the memory is changed or deleted
    forget_stored_responses(session, fact.user_id)
    fact.updated_at = now
    fact.row_version += 1
    session.execute(
        insert(Tombstone)
        .values(
            id=uuid7(now),
            user_id=fact.user_id,
            kind="claim_key",
            key_hash=_tombstone_hash(fact.claim_key),
            reason="user_delete",
            created_at=now,
        )
        .on_conflict_do_nothing(index_elements=["user_id", "kind", "key_hash"])
    )
    session.flush()
    if versions:
        add_event(session, _event(EventType.FACT_DELETED, fact, versions[-1], now), created_at=now)
    return len(versions)
