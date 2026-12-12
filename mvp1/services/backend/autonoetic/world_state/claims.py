"""A new claim against a fact's live versions (C13): reinforce, win, lose or dispute."""

import hashlib
from datetime import datetime
from uuid import UUID

from autonoetic_contracts.events import EventType
from autonoetic_contracts.extraction import PREDICATE_STABILITY
from autonoetic_contracts.facts import claim_key
from autonoetic_contracts.ids import uuid7
from sqlalchemy import select
from sqlalchemy.orm import Session

from autonoetic.db.models import Fact, FactVersion, Tombstone
from autonoetic.db.outbox import add_event
from autonoetic.world_state import conflicts, dependents, relationships
from autonoetic.world_state.hierarchy import (
    CORROBORATION_MIN,
    LOSES_DISPUTED,
    LOSES_SUPERSEDED,
    WINS,
    compare,
    rank,
)
from autonoetic.world_state.versions import (
    Applied,
    ClaimInput,
    attach,
    fact_event,
    status_events,
    support_count,
    validity,
    value_hash,
)


class ClaimSuppressedError(Exception):
    """The user deleted this fact: the same claim is not learned again (claim-key tombstone)."""


def tombstone_hash(key: str) -> str:
    return "sha256:" + hashlib.sha256(key.encode("utf-8")).hexdigest()


def suppressed(session: Session, user_id: UUID, key: str) -> bool:
    found = session.scalar(
        select(Tombstone.id).where(
            Tombstone.user_id == user_id,
            Tombstone.kind == "claim_key",
            Tombstone.key_hash == tombstone_hash(key),
        )
    )
    return found is not None


def apply_claim(session: Session, claim: ClaimInput, now: datetime) -> Applied:
    key = claim_key(claim.subject_entity_id, claim.predicate, claim.qualifier_key)
    if claim.created_by == "system" and suppressed(session, claim.user_id, key):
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
            # A hedged statement ("possibly") never reinforces an established value.
            and not (claim.hedged and existing.claim_status == "current")
        ):
            attach(session, existing, claim.evidence_ids, "supports")
            session.flush()
            before = existing.independent_support_count
            existing.independent_support_count = support_count(session, existing.id)
            if existing.independent_support_count > before and existing.claim_status == "disputed":
                _corroborated(session, fact, existing, now)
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
        valid_from=claim.valid_from,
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

    if claim.hedged and claim.verification != "user_confirmed":
        # A hedged statement ("possibly") is kept as a possible value for the user; it never
        # replaces or disputes what is known.
        reason = "HEDGED_CLAIM"
        version.claim_status = "pending_verification"
    elif incumbents:
        reasons = [
            compare(session, version, source, old, new_tagged=claim.authoritative_tag)
            for old in incumbents
        ]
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
            if reason == "BELOW_USER_CONFIRMED" and not conflicts.material(
                session, fact, current, now
            ):
                reason = "BELOW_USER_CONFIRMED_MINOR"
            version.claim_status = "disputed"
    else:
        fact.current_version_id = version.id
        fact.group_status = "resolved"

    version.selection_reason_code = reason
    session.add(version)
    session.flush()
    attach(session, version, claim.evidence_ids, "supports")
    if current is not None and version.claim_status in ("disputed", "pending_verification"):
        attach(session, current, claim.evidence_ids, "contradicts")
    fact.updated_at = now
    fact.row_version += 1
    session.flush()
    add_event(
        session, fact_event(EventType.FACT_VERSION_CREATED, fact, version, now), created_at=now
    )
    status_events(session, fact, changed, now)
    conflicts.after_claim(
        session,
        fact,
        version,
        reason,
        incumbents,
        now=now,
    )
    relationships.sync(session, fact, now)
    previous = current.id if current is not None else None
    if incumbents and fact.current_version_id != previous:
        dependents.notify(
            session,
            dependents.FactChange(
                user_id=fact.user_id,
                fact_id=fact.id,
                kind=dependents.ChangeKind.SUPERSEDED,
                previous_version_id=previous,
                current_version_id=fact.current_version_id,
                reason=reason,
                at=now,
            ),
        )
    return Applied(fact, version, reason, changed)


def _corroborated(session: Session, fact: Fact, version: FactVersion, now: datetime) -> None:
    """A disputed value gained an independent origin. Equal rivals with no current value are
    chosen again (corroboration may now decide); a lower-authority value corroborated beyond
    the current one is put to the user, never applied by itself."""
    if fact.current_version_id is None:
        # Imported here: transitions builds on this module.
        from autonoetic.world_state.transitions import reselect_current

        reselect_current(session, fact, now, "NO_CURRENT_EVIDENCE")
        return
    current = session.get(FactVersion, fact.current_version_id)
    if (
        current is not None
        and current.verification != "user_confirmed"
        and rank(version) > rank(current)
        and version.independent_support_count >= CORROBORATION_MIN
        and version.independent_support_count > current.independent_support_count
    ):
        conflicts.open_review(
            session,
            fact,
            kind="corroborated_challenger",
            reason="CORROBORATED_CHALLENGER",
            version_ids=[current.id, version.id],
            now=now,
        )
