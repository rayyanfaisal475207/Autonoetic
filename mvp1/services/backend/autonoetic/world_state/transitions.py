"""Transitions after the fact (MVP1 5): re-selecting the current version, retiring what a new
document version no longer states, the user's correction and deletion."""

from datetime import datetime
from typing import Any
from uuid import UUID

from autonoetic_contracts.enums import ClaimStability, SourceAuthority
from autonoetic_contracts.events import EventType
from autonoetic_contracts.extraction import PREDICATE_STABILITY, Predicate
from autonoetic_contracts.ids import uuid7
from sqlalchemy import delete, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from autonoetic.db.models import Evidence, Fact, FactVersion, FactVersionEvidence, Tombstone
from autonoetic.db.outbox import add_event
from autonoetic.db.stored_responses import forget_stored_responses
from autonoetic.world_state.claims import tombstone_hash
from autonoetic.world_state.hierarchy import rank
from autonoetic.world_state.versions import (
    Applied,
    fact_event,
    sources,
    status_events,
    validity,
    value_hash,
)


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
    dropped = [v for v in remaining if v not in live and v.claim_status in ("current", "disputed")]
    for version in dropped:
        version.claim_status = "superseded"
        version.selection_reason_code = reason
    if dropped:
        # One event at the fact's new row version, naming the first version it retires: the
        # outbox key is (event type, fact, row version), so one event per version (or one at
        # the old row version, which the change before may have used) would repeat a key and
        # roll the whole extraction back.
        add_event(
            session, fact_event(EventType.FACT_SUPERSEDED, fact, dropped[0], now), created_at=now
        )
    if not live:
        fact.current_version_id = None
        fact.group_status = "unresolved"
        return "NO_CURRENT_EVIDENCE"
    ordered = sorted(
        live,
        key=lambda v: (v.verification != "user_confirmed", rank(v), -v.evidence_time.timestamp()),
    )
    best = ordered[0]
    ties = [
        v
        for v in ordered
        if v.verification == best.verification
        and rank(v) == rank(best)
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
        stated_in = sources(session, version.id)
        if stated_in and all(item == item_id and number < version_no for item, number in stated_in):
            retired.append(version)
    for fact_id in {v.fact_id for v in retired}:
        fact = session.get(Fact, fact_id)
        if fact is not None:
            reselect_current(session, fact, now, "MISSING_FROM_NEW_VERSION")
    return retired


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
    add_event(
        session, fact_event(EventType.FACT_VERSION_CREATED, fact, version, now), created_at=now
    )
    status_events(session, fact, changed, now)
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
            key_hash=tombstone_hash(fact.claim_key),
            reason="user_delete",
            created_at=now,
        )
        .on_conflict_do_nothing(index_elements=["user_id", "kind", "key_hash"])
    )
    session.flush()
    if versions:
        add_event(
            session, fact_event(EventType.FACT_DELETED, fact, versions[-1], now), created_at=now
        )
    return len(versions)
