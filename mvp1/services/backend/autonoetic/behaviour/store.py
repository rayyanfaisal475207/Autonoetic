"""Rows to contracts, and the outbox events of observations."""

from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from autonoetic_contracts.behaviour import (
    ActivityType,
    BehaviourFeature,
    DurationKind,
    FeatureKey,
    Observation,
    ObservationConfidence,
    ObservationStatus,
    ObservationType,
)
from autonoetic_contracts.enums import ClaimStability, RetentionTier, Verification
from autonoetic_contracts.events import (
    EventEnvelope,
    EventType,
    ObservationChange,
    ObservationChangedPayload,
)
from autonoetic_contracts.ids import uuid7
from sqlalchemy import select
from sqlalchemy.orm import Session

from autonoetic.behaviour.activity import Activity, Subject, subject_of
from autonoetic.db.models import (
    ActivityEventRow,
    BehaviourFeatureRow,
    BehaviourObservationRow,
    BehaviourPreference,
    BehaviourSuppression,
)
from autonoetic.db.outbox import add_event


def subject(
    row: BehaviourObservationRow | BehaviourFeatureRow | BehaviourSuppression | BehaviourPreference,
) -> Subject | None:
    return subject_of(row.subject_kind, row.subject_goal_id, row.subject_project_id)


def as_activity(row: ActivityEventRow) -> Activity:
    return Activity(
        id=row.id,
        event_type=ActivityType(row.event_type),
        occurred_at=row.occurred_at,
        user_tz=row.user_tz,
        duration_kind=DurationKind(row.duration_kind),
        duration_s=row.duration_s,
        goal_id=row.goal_id,
        project_entity_id=row.project_entity_id,
        source_item_id=row.source_item_id,
        attributes=dict(row.attributes or {}),
        task_id=row.task_id,
    )


def as_observation(row: BehaviourObservationRow) -> Observation:
    found = subject(row)
    return Observation(
        observation_id=row.id,
        observation_type=ObservationType(row.observation_type),
        subject=found.contract() if found else None,
        statement_template_id=row.statement_template_id,
        parameters=dict(row.parameters),
        display_text=row.display_text,
        support_count=row.support_count,
        distinct_periods=row.distinct_periods,
        window_start=row.window_start,
        window_end=row.window_end,
        feature_ids=list(row.feature_ids),
        confidence=row.confidence,
        confidence_components=ObservationConfidence(
            support=row.support_score,
            consistency=row.consistency_score,
            recency=row.recency_score,
        ),
        first_observed_at=row.first_observed_at,
        last_reinforced_at=row.last_reinforced_at,
        status=ObservationStatus(row.status),
        retention_tier=RetentionTier(row.retention_tier),
        claim_stability=ClaimStability(row.claim_stability),
        verification=Verification(row.verification),
        reactivation_blocked_until=row.reactivation_blocked_until,
        supersedes_observation_id=row.supersedes_observation_id,
        config_version=row.config_version,
    )


def as_feature(row: BehaviourFeatureRow) -> BehaviourFeature:
    found = subject(row)
    return BehaviourFeature(
        feature_id=row.id,
        feature_key=FeatureKey(row.feature_key),
        subject=found.contract() if found else None,
        window_start=row.window_start,
        window_end=row.window_end,
        value=dict(row.value),
        support_count=row.support_count,
        duration_kind=DurationKind(row.duration_kind) if row.duration_kind else None,
        source_event_ids=list(row.source_event_ids),
        computed_at=row.computed_at,
        config_version=row.config_version,
    )


def features_of(session: Session, ids: Sequence[UUID]) -> list[BehaviourFeatureRow]:
    if not ids:
        return []
    return list(
        session.scalars(
            select(BehaviourFeatureRow)
            .where(BehaviourFeatureRow.id.in_(list(ids)))
            .order_by(BehaviourFeatureRow.feature_key, BehaviourFeatureRow.subject_key)
        )
    )


def announce(
    session: Session,
    row: BehaviourObservationRow,
    change: ObservationChange,
    now: datetime,
    *,
    status: ObservationStatus | None = None,
    previous: ObservationStatus | None = None,
    version: int | None = None,
) -> None:
    """``observation.changed``: IDs and enums only (SRS 3.4)."""
    payload = ObservationChangedPayload(
        observation_id=row.id,
        observation_type=ObservationType(row.observation_type),
        change=change,
        status=status or ObservationStatus(row.status),
        previous_status=previous,
    )
    add_event(
        session,
        EventEnvelope.create(
            event_id=uuid7(now),
            event_type=EventType.OBSERVATION_CHANGED,
            user_id=row.user_id,
            aggregate_type="observation",
            aggregate_id=row.id,
            aggregate_version=version or row.row_version,
            occurred_at=now,
            payload=payload.to_payload(),
        ),
        created_at=now,
    )
