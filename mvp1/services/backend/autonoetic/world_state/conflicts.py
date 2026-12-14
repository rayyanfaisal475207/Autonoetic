"""Conflict groups (REQ-4.7-09, REQ-4.7-11): every time a fact's values disagreed, how it was
decided and whether the user has to decide it.

A group is the record of one episode of disagreement about one fact:

* the hierarchy decided it (a higher authority, a tagged source, newer time-sensitive
  evidence, corroboration, or the user): the group is written already ``resolved``, with the
  resolution, so the decision stays explainable after the losing value is gone from view;
* nothing decided it (equal stable claims), a source of record challenges the user's
  correction, or lower evidence contradicts a correction the user relies on (a material fact):
  the group stays ``open`` with ``needs_review`` until the user, new evidence or an undo
  closes it.

A fact has at most one open group (a partial unique index). The transitions are recorded on
the group (``opened_at`` and ``resolved_at``) and, in the same transaction, as outbox events
(contracts 1.6.0): ``conflict.opened`` when a group starts and ``conflict.resolved`` when it
closes; a group the hierarchy decided at once gets both. Adding versions to a group already
open, or finding no open group to close, is not a transition and emits nothing. The payloads
name the values by their version IDs, never by their text.
"""

from datetime import datetime
from uuid import UUID

from autonoetic_contracts.events import (
    ConflictGroupKind,
    ConflictGroupResolution,
    ConflictOpenedPayload,
    ConflictResolvedPayload,
    EventEnvelope,
    EventType,
)
from autonoetic_contracts.ids import uuid7
from sqlalchemy import select
from sqlalchemy.orm import Session

from autonoetic.db.models import ConflictGroup, Fact, FactVersion, Suggestion, SuggestionEvidence
from autonoetic.db.outbox import add_event
from autonoetic.world_state.versions import SCHEDULE, agrees

MAX_VERSIONS = 64  # the table's limit on version_ids

# Decided by the hierarchy: reason code → resolution.
RESOLUTION = {
    "HIGHER_AUTHORITY": "authority",
    "LOWER_AUTHORITY": "authority",
    "AUTHORITATIVE_TAG": "authority",
    "BELOW_AUTHORITATIVE_TAG": "authority",
    "NEWER_EQUAL_AUTHORITY": "recency",
    "OLDER_EQUAL_AUTHORITY": "recency",
    "INDEPENDENT_CORROBORATION": "corroboration",
    "LESS_CORROBORATED": "corroboration",
    "USER_CONFIRMED": "user_correction",
    "USER_CORRECTION": "user_correction",
    "BELOW_USER_CONFIRMED_MINOR": "user_correction",
}
# Left to the user: reason code → group kind.
REVIEW = {
    "UNRESOLVED_CONFLICT": "value_conflict",
    "CORRECTION_CHALLENGED_BY_AUTHORITY": "correction_challenged",
}


def material(session: Session, fact: Fact, version: FactVersion, now: datetime) -> bool:
    """The user relies on this value: a pinned fact, an upcoming date or deadline, or a
    pending suggestion built on it (implementation plan, "Global conflict hierarchy")."""
    if fact.pinned_at is not None:
        return True
    if (
        fact.predicate in {p.value for p in SCHEDULE}
        and version.valid_until is not None
        and version.valid_until > now
    ):
        return True
    cited = session.scalar(
        select(Suggestion.id)
        .join(SuggestionEvidence, SuggestionEvidence.suggestion_id == Suggestion.id)
        .where(
            SuggestionEvidence.evidence_kind == "fact_version",
            SuggestionEvidence.evidence_ref == version.id,
            Suggestion.status.in_(("shown", "snoozed")),
        )
        .limit(1)
    )
    return cited is not None


def _event(
    event_type: EventType,
    group: ConflictGroup,
    payload: ConflictOpenedPayload | ConflictResolvedPayload,
    now: datetime,
) -> EventEnvelope:
    return EventEnvelope.create(
        event_id=uuid7(now),
        event_type=event_type,
        user_id=group.user_id,
        aggregate_type="conflict_group",
        aggregate_id=group.id,
        aggregate_version=group.row_version,
        occurred_at=now,
        payload=payload.to_payload(),
    )


def _emit_opened(session: Session, fact: Fact, group: ConflictGroup, now: datetime) -> None:
    payload = ConflictOpenedPayload(
        group_id=group.id,
        fact_id=fact.id,
        claim_key=fact.claim_key,
        predicate=fact.predicate,
        kind=ConflictGroupKind(group.kind),
        version_ids=list(group.version_ids),
        reason_code=group.opened_reason,
        needs_review=group.needs_review,
    )
    add_event(session, _event(EventType.CONFLICT_OPENED, group, payload, now), created_at=now)


def _emit_resolved(session: Session, fact: Fact, group: ConflictGroup, now: datetime) -> None:
    if group.resolution is None or group.resolved_reason is None:
        raise ValueError("a resolved conflict group names its resolution and reason")
    payload = ConflictResolvedPayload(
        group_id=group.id,
        fact_id=fact.id,
        claim_key=fact.claim_key,
        predicate=fact.predicate,
        kind=ConflictGroupKind(group.kind),
        version_ids=list(group.version_ids),
        opened_reason=group.opened_reason,
        resolution=ConflictGroupResolution(group.resolution),
        reason_code=group.resolved_reason,
        selected_version_id=group.selected_version_id,
    )
    add_event(session, _event(EventType.CONFLICT_RESOLVED, group, payload, now), created_at=now)


def open_group(session: Session, fact_id: UUID) -> ConflictGroup | None:
    return session.scalar(
        select(ConflictGroup)
        .where(ConflictGroup.fact_id == fact_id, ConflictGroup.status == "open")
        .with_for_update()
    )


def _add(group: ConflictGroup, version_ids: list[UUID]) -> None:
    merged = list(group.version_ids)
    for version_id in version_ids:
        if version_id not in merged:
            merged.append(version_id)
    group.version_ids = merged[-MAX_VERSIONS:]


def open_review(
    session: Session,
    fact: Fact,
    *,
    kind: str,
    reason: str,
    version_ids: list[UUID],
    now: datetime,
    needs_review: bool = True,
) -> ConflictGroup:
    """Open a group the user decides (or add the versions to the one already open)."""
    group = open_group(session, fact.id)
    if group is not None:
        _add(group, version_ids)
        group.needs_review = group.needs_review or needs_review
        group.row_version += 1
        return group
    group = ConflictGroup(
        id=uuid7(now),
        user_id=fact.user_id,
        fact_id=fact.id,
        kind=kind,
        status="open",
        needs_review=needs_review,
        opened_reason=reason,
        version_ids=list(dict.fromkeys(version_ids))[-MAX_VERSIONS:],
        selected_version_id=None,
        resolution=None,
        resolved_reason=None,
        opened_at=now,
        resolved_at=None,
        row_version=1,
    )
    session.add(group)
    session.flush()
    _emit_opened(session, fact, group, now)
    return group


def resolve_open(
    session: Session,
    fact: Fact,
    *,
    resolution: str,
    reason: str,
    now: datetime,
    version_ids: list[UUID] | None = None,
) -> ConflictGroup | None:
    """Close the fact's open group, if any, naming what is current now."""
    group = open_group(session, fact.id)
    if group is None:
        return None
    if version_ids:
        _add(group, version_ids)
    group.status = "resolved"
    group.resolution = resolution
    group.resolved_reason = reason
    group.selected_version_id = fact.current_version_id
    group.resolved_at = now
    group.row_version += 1
    _emit_resolved(session, fact, group, now)
    return group


def record_decided(
    session: Session, fact: Fact, *, reason: str, version_ids: list[UUID], now: datetime
) -> ConflictGroup:
    """A disagreement the hierarchy decided at once: closes the open group, if there is one,
    otherwise is written already resolved."""
    resolution = RESOLUTION[reason]
    closed = resolve_open(
        session, fact, resolution=resolution, reason=reason, now=now, version_ids=version_ids
    )
    if closed is not None:
        return closed
    group = ConflictGroup(
        id=uuid7(now),
        user_id=fact.user_id,
        fact_id=fact.id,
        kind="value_conflict",
        status="resolved",
        needs_review=False,
        opened_reason=reason,
        version_ids=list(dict.fromkeys(version_ids))[-MAX_VERSIONS:],
        selected_version_id=fact.current_version_id,
        resolution=resolution,
        resolved_reason=reason,
        opened_at=now,
        resolved_at=now,
        row_version=1,
    )
    session.add(group)
    session.flush()
    # Decided at once: the episode opened and closed in this transaction.
    _emit_opened(session, fact, group, now)
    _emit_resolved(session, fact, group, now)
    return group


def after_claim(
    session: Session,
    fact: Fact,
    version: FactVersion,
    reason: str,
    incumbents: list[FactVersion],
    *,
    now: datetime,
) -> ConflictGroup | None:
    """Record what a new claim did to the fact's conflict state."""
    rivals = [
        v.id
        for v in incumbents
        if v.value_hash != version.value_hash
        and not (
            v.value is not None and version.value is not None and agrees(v.value, version.value)
        )
    ]
    if not rivals:
        return None  # no disagreement: a first value, a same-source update or a restatement
    ids = [*rivals, version.id]
    if reason in REVIEW:
        kind = REVIEW[reason]
        return open_review(session, fact, kind=kind, reason=reason, version_ids=ids, now=now)
    if reason == "BELOW_USER_CONFIRMED":
        # A material fact: the correction stays current, and the user is told that something
        # they rely on is contradicted (a minor one is BELOW_USER_CONFIRMED_MINOR).
        return open_review(
            session, fact, kind="below_user_confirmed", reason=reason, version_ids=ids, now=now
        )
    if reason in RESOLUTION:
        if reason in ("LOWER_AUTHORITY", "BELOW_AUTHORITATIVE_TAG", "BELOW_USER_CONFIRMED_MINOR"):
            group = open_group(session, fact.id)
            if group is not None:  # a loser joins the episode still open; it doesn't close it
                _add(group, [version.id])
                group.row_version += 1
                return group
        return record_decided(session, fact, reason=reason, version_ids=ids, now=now)
    return None


def after_reselect(
    session: Session,
    fact: Fact,
    result: str,
    version_ids: list[UUID],
    now: datetime,
    *,
    changed: bool,
) -> ConflictGroup | None:
    """After the current version was chosen again (evidence removed, a new document version,
    a changed tag, corroboration): open a group for a dispute; a decision by tag or
    corroboration that changed the current value is recorded; otherwise the open group is
    closed once nothing in it is contested."""
    if result == "UNRESOLVED_CONFLICT":
        return open_review(
            session, fact, kind="value_conflict", reason=result, version_ids=version_ids, now=now
        )
    if result in ("INDEPENDENT_CORROBORATION", "AUTHORITATIVE_TAG") and (
        changed or open_group(session, fact.id) is not None
    ):
        return record_decided(session, fact, reason=result, version_ids=version_ids, now=now)
    group = open_group(session, fact.id)
    if group is None or fact.group_status == "disputed":
        return None
    if group.kind != "value_conflict" and contested(session, group, fact):
        return group  # the challenger or the contradicted correction is still there
    return resolve_open(session, fact, resolution="evidence_changed", reason=result, now=now)


def contested(session: Session, group: ConflictGroup, fact: Fact) -> bool:
    """A version of the group other than the current one is still waiting or disputed."""
    found = session.scalar(
        select(FactVersion.id).where(
            FactVersion.id.in_(group.version_ids),
            FactVersion.id != fact.current_version_id,
            FactVersion.claim_status.in_(("pending_verification", "disputed")),
        )
    )
    return found is not None


def history(session: Session, fact_id: UUID) -> list[ConflictGroup]:
    return list(
        session.scalars(
            select(ConflictGroup)
            .where(ConflictGroup.fact_id == fact_id)
            .order_by(ConflictGroup.opened_at, ConflictGroup.id)
        )
    )
