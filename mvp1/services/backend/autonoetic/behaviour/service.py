"""The behaviour observation service (C37): recompute, and what the user does with an
observation (SRS 4.14, Table 42).

:func:`refresh` normalizes the approved sources, then :func:`recompute` rebuilds the user's
features from the activity in the window and brings every observation up to date: rules
create observations that meet their minimum, the lifecycle moves the others
(``behaviour.lifecycle``). It is deterministic for the same activity and time, and one pass
per user runs at a time (an advisory lock), so a nightly run and an event-driven one never
interleave.

The user can (REQ-4.14-07):

* **correct** an observation: an explicit preference is stored and takes precedence, the
  observation becomes ``user_corrected`` and passive evidence cannot reactivate it for 30 days;
* **suppress** it: it stays visible with its support, but is never used;
* **delete** it: it is removed, and a suppression rule keeps it from being derived again;
* **lift** a suppression rule: the next pass may derive the observation again.
"""

import hashlib
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from autonoetic_contracts.behaviour import (
    MAX_FEATURE_SOURCE_EVENTS,
    Observation,
    ObservationStatus,
    ObservationType,
)
from autonoetic_contracts.events import ObservationChange
from autonoetic_contracts.ids import uuid7
from sqlalchemy import delete, false, or_, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from autonoetic.behaviour import features as feature_rules
from autonoetic.behaviour import ingest, rules
from autonoetic.behaviour.activity import Activity, subject_columns, weeks_until
from autonoetic.behaviour.config import BehaviourConfig, default_config
from autonoetic.behaviour.lifecycle import assess
from autonoetic.behaviour.store import announce, as_activity, as_observation
from autonoetic.behaviour.templates import TemplateSet, default_templates, render
from autonoetic.db.models import (
    ActivityEventRow,
    BehaviourFeatureRow,
    BehaviourObservationRow,
    BehaviourPreference,
    BehaviourSuppression,
    CheckpointRow,
    Commitment,
    DeliveryReceipt,
    FeatureSupport,
    Notification,
    Suggestion,
    UserProfile,
)
from autonoetic.policy.audit import Actor, write_audit

FEATURE_NAMESPACE = uuid.UUID("0d4b6f3c-2a51-5c8e-8f61-4b7e1c9a3e52")
WORK_TIMES = ("morning", "afternoon", "evening")  # user_profiles.preferred_work_times values

Key = tuple[str, str, str]  # observation type, variant, subject key


class ObservationNotFoundError(LookupError):
    pass


class PreferenceValueError(ValueError):
    """The correction's value does not fit the observation's type."""


@dataclass(frozen=True)
class Outcome:
    events: int
    features: int
    created: int
    changed: int  # status changes, creations included

    def code(self) -> str:
        return f"events:{self.events};features:{self.features};changed:{self.changed}"


def _key(row: BehaviourObservationRow | BehaviourSuppression) -> Key:
    return (row.observation_type, row.variant, row.subject_key)


def _lock(session: Session, user_id: UUID) -> None:
    digest = hashlib.sha256(f"behaviour:{user_id}".encode()).digest()
    session.execute(
        text("SELECT pg_advisory_xact_lock(:k)"),
        {"k": int.from_bytes(digest[:8], "big", signed=True)},
    )


def window_activity(
    session: Session, *, user_id: UUID, now: datetime, config: BehaviourConfig
) -> list[Activity]:
    """The activity features and rules may read now: inside the window, from an approved
    source that is still eligible for planning (or the app itself)."""
    if not ingest.consent_active(session):
        return []
    eligible = list(ingest.eligible_sources(session, config))
    approved = [s.value for s in config.approved_sources]
    rows = session.scalars(
        select(ActivityEventRow)
        .where(
            ActivityEventRow.user_id == user_id,
            ActivityEventRow.occurred_at >= now - config.lookback,
            ActivityEventRow.occurred_at <= now,
            ActivityEventRow.source_type.in_(approved),
            or_(
                ActivityEventRow.source_id.is_(None),
                ActivityEventRow.source_id.in_(eligible) if eligible else false(),
            ),
        )
        .order_by(ActivityEventRow.occurred_at, ActivityEventRow.id)
    )
    return [as_activity(r) for r in rows]


def _outcome(s: Suggestion) -> str:
    """What became of a shown suggestion, in ``features.OUTCOMES`` terms."""
    if s.engagement in ("acted", "completed"):
        return "acted"
    if s.engagement == "ignored":
        return "ignored"
    if s.status in ("accepted", "dismissed", "snoozed"):
        return s.status
    return "no_response"


def product_records(
    session: Session, *, user_id: UUID, now: datetime, config: BehaviourConfig
) -> feature_rules.Records:
    """What the product recorded itself, for the features that read it (REQ-4.14-02): shown
    suggestions and their outcomes, delivered feed items and when they were answered, the open
    commitments and the checkpoints. Nothing while product-use consent is withdrawn."""
    if not ingest.consent_active(session):
        return feature_rules.Records()
    since = now - config.lookback
    suggestions = session.scalars(
        select(Suggestion)
        .where(
            Suggestion.user_id == user_id,
            Suggestion.delivered_at >= since,
            Suggestion.delivered_at <= now,
            Suggestion.status != "withdrawn",  # taken back by the product, not the user's answer
        )
        .order_by(Suggestion.delivered_at, Suggestion.id)
    ).all()
    delivered = session.scalars(
        select(Notification)
        .where(
            Notification.user_id == user_id,
            Notification.delivered_at.is_not(None),
            Notification.delivered_at >= since,
            Notification.delivered_at <= now,
        )
        .order_by(Notification.delivered_at, Notification.id)
    ).all()
    acted: dict[UUID, datetime] = {}
    if delivered:
        for nid, at in session.execute(
            select(DeliveryReceipt.notification_id, DeliveryReceipt.at).where(
                DeliveryReceipt.notification_id.in_([n.id for n in delivered]),
                DeliveryReceipt.status == "acted",
            )
        ):
            acted[nid] = min(at, acted.get(nid, at))

    def answered(n: Notification) -> datetime | None:
        times = [t for t in (n.read_at, acted.get(n.id)) if t is not None]
        return min(times) if times else None

    commitments = session.scalars(
        select(Commitment)
        .where(
            Commitment.user_id == user_id,
            Commitment.status.in_(("open", "uncertain")),
            Commitment.confirmation != "rejected",
        )
        .order_by(Commitment.created_at, Commitment.id)
    ).all()
    checkpoints = session.scalars(
        select(CheckpointRow)
        .where(CheckpointRow.user_id == user_id)
        .order_by(CheckpointRow.planned_for, CheckpointRow.id)
    ).all()
    return feature_rules.Records(
        user_tz=_timezone(session, user_id),
        suggestions=tuple(
            feature_rules.ShownSuggestion(s.delivered_at, _outcome(s)) for s in suggestions
        ),
        deliveries=tuple(
            feature_rules.Delivery(n.delivered_at, answered(n))
            for n in delivered
            if n.delivered_at is not None
        ),
        commitments=tuple(feature_rules.OpenCommitment(c.created_at, _due(c)) for c in commitments),
        checkpoints=tuple(
            feature_rules.Checkpoint(c.goal_id, c.planned_for, c.status) for c in checkpoints
        ),
    )


def _due(c: Commitment) -> datetime | None:
    if c.due_at is not None:
        return c.due_at
    if c.due_date is not None:  # a date-only due counts until the end of that day (UTC)
        return datetime.combine(c.due_date, datetime.max.time(), tzinfo=c.created_at.tzinfo)
    return None


def _timezone(session: Session, user_id: UUID) -> str:
    zone = session.scalar(text("SELECT timezone FROM users WHERE id = :u"), {"u": user_id})
    return str(zone) if zone else "UTC"


def _store_features(
    session: Session,
    user_id: UUID,
    found: Sequence[feature_rules.Feature],
    now: datetime,
    config: BehaviourConfig,
) -> dict[str, UUID]:
    """Replace the user's features. Returns feature key and subject key -> feature ID."""
    session.execute(delete(BehaviourFeatureRow).where(BehaviourFeatureRow.user_id == user_id))
    ids: dict[str, UUID] = {}
    for feature in found:
        columns = subject_columns(feature.subject)
        feature_id = uuid.uuid5(
            FEATURE_NAMESPACE,
            f"{user_id}:{feature.key.value}:{columns['subject_key']}:{now.isoformat()}",
        )
        ids[f"{feature.key.value}|{columns['subject_key']}"] = feature_id
        session.add(
            BehaviourFeatureRow(
                id=feature_id,
                user_id=user_id,
                feature_key=feature.key.value,
                **columns,
                window_start=feature.window_start,
                window_end=feature.window_end,
                value=dict(feature.value),
                support_count=feature.support_count,
                duration_kind=feature.duration_kind.value if feature.duration_kind else None,
                source_event_ids=[e.id for e in feature.support[-MAX_FEATURE_SOURCE_EVENTS:]],
                computed_at=now,
                config_version=config.version,
                retention_expires_at=now + config.feature_retention,
            )
        )
    session.flush()
    for feature in found:
        columns = subject_columns(feature.subject)
        feature_id = ids[f"{feature.key.value}|{columns['subject_key']}"]
        session.add_all(
            FeatureSupport(
                feature_id=feature_id,
                activity_event_id=e.id,
                user_id=user_id,
                source_item_id=e.source_item_id,
            )
            for e in feature.support
        )
    session.flush()
    return ids


def _feature_ids(pattern: rules.Pattern, ids: dict[str, UUID]) -> list[UUID]:
    found = []
    for key in pattern.feature_keys:
        feature_id = ids.get(f"{key.value}|{pattern.key[2]}")
        if feature_id is not None:
            found.append(feature_id)
    return found


def _text(templates: TemplateSet, template_id: str, parameters: dict[str, Any]) -> str:
    return render(templates.get(template_id), parameters)


def recompute(
    session: Session,
    *,
    user_id: UUID,
    now: datetime,
    config: BehaviourConfig | None = None,
    templates: TemplateSet | None = None,
) -> Outcome:
    """Features and observations from the activity in the window, now. Under the user's
    tenant. Safe to repeat."""
    config = config or default_config()
    templates = templates or default_templates()
    _lock(session, user_id)
    events = window_activity(session, user_id=user_id, now=now, config=config)
    records = product_records(session, user_id=user_id, now=now, config=config)
    found = feature_rules.compute(events, now, config, records)
    ids = _store_features(session, user_id, found, now, config)
    patterns = {p.key: p for p in rules.evaluate(events, now, config)}
    existing = {
        _key(r): r
        for r in session.scalars(
            select(BehaviourObservationRow).where(BehaviourObservationRow.user_id == user_id)
        )
    }
    suppressed = {
        _key(r): r
        for r in session.scalars(
            select(BehaviourSuppression).where(BehaviourSuppression.user_id == user_id)
        )
    }
    created = changed = 0
    for key in sorted(set(patterns) | set(existing)):
        pattern, row = patterns.get(key), existing.get(key)
        if row is None:
            if pattern is None or not pattern.meets_minimum or key in suppressed:
                continue  # a burst, or one the user deleted (REQ-4.14-03, -07)
            row = _create(session, user_id, pattern, ids, now, config, templates)
            created += 1
            changed += 1
            continue
        if _update(session, row, pattern, ids, now, config, templates):
            changed += 1
    session.flush()
    return Outcome(len(events), len(found), created, changed)


def _retention(last: datetime, config: BehaviourConfig) -> datetime:
    return last + config.expired_after + config.observation_after_expiry


def _create(
    session: Session,
    user_id: UUID,
    pattern: rules.Pattern,
    ids: dict[str, UUID],
    now: datetime,
    config: BehaviourConfig,
    templates: TemplateSet,
) -> BehaviourObservationRow:
    judged = assess(
        pattern, now=now, config=config, previous_status=None, previous_reinforced_at=None
    )
    row = BehaviourObservationRow(
        id=uuid7(now),
        user_id=user_id,
        observation_type=pattern.kind.value,
        variant=pattern.variant,
        **subject_columns(pattern.subject),
        statement_template_id=pattern.template_id,
        parameters=dict(pattern.parameters),
        display_text=_text(templates, pattern.template_id, pattern.parameters),
        support_count=pattern.support_count,
        distinct_periods=pattern.distinct_periods,
        periods_in_window=pattern.periods_in_window,
        window_start=pattern.window_start,
        window_end=pattern.window_end,
        feature_ids=_feature_ids(pattern, ids),
        confidence=judged.confidence,
        support_score=judged.components.support,
        consistency_score=judged.components.consistency,
        recency_score=judged.components.recency,
        first_observed_at=pattern.first_at,
        last_reinforced_at=judged.last_reinforced_at,
        status=judged.status.value,
        reactivation_blocked_until=None,
        config_version=config.version,
        retention_expires_at=_retention(judged.last_reinforced_at, config),
        created_at=now,
        updated_at=now,
        row_version=1,
    )
    session.add(row)
    session.flush()
    announce(session, row, ObservationChange.CREATED, now)
    return row


def _update(
    session: Session,
    row: BehaviourObservationRow,
    pattern: rules.Pattern | None,
    ids: dict[str, UUID],
    now: datetime,
    config: BehaviourConfig,
    templates: TemplateSet,
) -> bool:
    """Bring a stored observation up to date. True if its status changed."""
    previous = ObservationStatus(row.status)
    judged = assess(
        pattern,
        now=now,
        config=config,
        previous_status=previous,
        previous_reinforced_at=row.last_reinforced_at,
        previous_counts=(row.support_count, row.distinct_periods, row.periods_in_window),
        blocked_until=row.reactivation_blocked_until,
    )
    if pattern is not None:
        row.statement_template_id = pattern.template_id
        row.parameters = dict(pattern.parameters)
        row.support_count = pattern.support_count
        row.distinct_periods = pattern.distinct_periods
        row.periods_in_window = pattern.periods_in_window
        row.window_start = pattern.window_start
        row.window_end = pattern.window_end
        row.feature_ids = _feature_ids(pattern, ids)
        row.first_observed_at = min(row.first_observed_at, pattern.first_at)
    else:  # nothing behind it any more: its numbers say so, its window and wording stay
        params = dict(row.parameters)
        params["weeks"] = weeks_until(row.window_start, now)
        row.parameters = params
        row.support_count = 0
        row.distinct_periods = 0
        row.feature_ids = []
    row.display_text = _text(templates, row.statement_template_id, row.parameters)
    row.last_reinforced_at = max(row.first_observed_at, judged.last_reinforced_at)
    row.confidence = judged.confidence
    row.support_score = judged.components.support
    row.consistency_score = judged.components.consistency
    row.recency_score = judged.components.recency
    row.status = judged.status.value
    row.reactivation_blocked_until = judged.reactivation_blocked_until
    row.retention_expires_at = _retention(row.last_reinforced_at, config)
    row.config_version = config.version
    row.updated_at = now
    if judged.status is previous:
        return False
    row.row_version += 1
    session.flush()
    announce(session, row, ObservationChange.STATUS_CHANGED, now, previous=previous)
    return True


def refresh(
    session: Session, *, user_id: UUID, now: datetime, config: BehaviourConfig | None = None
) -> Outcome:
    """Normalize the approved sources, then recompute (the nightly and event-driven pass)."""
    config = config or default_config()
    _lock(session, user_id)
    ingest.normalize_user(session, user_id=user_id, now=now, config=config)
    return recompute(session, user_id=user_id, now=now, config=config)


# --- What the user does ---------------------------------------------------------------------------


def owned(session: Session, observation_id: UUID) -> BehaviourObservationRow:
    row = session.get(BehaviourObservationRow, observation_id)  # RLS: another user's is not found
    if row is None:
        raise ObservationNotFoundError(str(observation_id))
    return row


def suppression_of(session: Session, row: BehaviourObservationRow) -> BehaviourSuppression | None:
    return session.scalar(
        select(BehaviourSuppression).where(
            BehaviourSuppression.observation_type == row.observation_type,
            BehaviourSuppression.variant == row.variant,
            BehaviourSuppression.subject_key == row.subject_key,
        )
    )


def preference_value(kind: ObservationType, value: dict[str, Any]) -> dict[str, Any]:
    """The explicit preference a correction states, checked against the observation's type."""

    def whole(name: str, high: int) -> int:
        raw = value.get(name)
        if not isinstance(raw, int) or isinstance(raw, bool) or not 0 <= raw <= high:
            raise PreferenceValueError(f"Enter a whole number from 0 to {high}.")
        return raw

    if kind is ObservationType.PREFERRED_WORK_WINDOW:
        part = value.get("part_of_day")
        if part not in ("morning", "afternoon", "evening", "night") or set(value) != {
            "part_of_day"
        }:
            raise PreferenceValueError("Choose morning, afternoon, evening or night.")
        return {"part_of_day": part}
    if kind is ObservationType.RECURRING_PROJECT_SESSIONS:
        if set(value) != {"sessions_per_week"}:
            raise PreferenceValueError("Enter how many sessions a week.")
        return {"sessions_per_week": whole("sessions_per_week", 14)}
    if kind is ObservationType.TASK_COMPLETION_PATTERN:
        if set(value) != {"lead_days"}:
            raise PreferenceValueError("Enter how many days before the due date.")
        return {"lead_days": whole("lead_days", 60)}
    raise PreferenceValueError(
        "You can't correct this kind of pattern. You can stop using it or delete it."
    )  # pragma: no cover


def _audit(session: Session, row: BehaviourObservationRow, action: str, now: datetime) -> None:
    write_audit(
        session,
        at=now,
        actor=Actor.USER,
        action=f"observation.{action}",
        user_id=row.user_id,
        target_type="observation",
        target_id=str(row.id),
        details={"observation_type": row.observation_type},
    )


def correct(
    session: Session,
    *,
    observation_id: UUID,
    value: dict[str, Any],
    now: datetime,
    config: BehaviourConfig | None = None,
) -> tuple[BehaviourObservationRow, BehaviourPreference]:
    """The user says the observation is not right: their preference is stored and wins, and
    passive evidence cannot reactivate the observation for ``correction_block_days``."""
    config = config or default_config()
    row = owned(session, observation_id)
    stated = preference_value(ObservationType(row.observation_type), value)
    columns = {
        "subject_kind": row.subject_kind,
        "subject_goal_id": row.subject_goal_id,
        "subject_project_id": row.subject_project_id,
        "subject_key": row.subject_key,
    }
    session.execute(
        insert(BehaviourPreference)
        .values(
            id=uuid7(now),
            user_id=row.user_id,
            observation_type=row.observation_type,
            **columns,
            value=stated,
            observation_id=row.id,
            created_at=now,
            updated_at=now,
        )
        .on_conflict_do_update(
            index_elements=["user_id", "observation_type", "subject_key"],
            set_={
                "value": stated,
                "observation_id": row.id,
                "updated_at": now,
                "row_version": BehaviourPreference.row_version + 1,
            },
        )
    )
    if row.observation_type == ObservationType.PREFERRED_WORK_WINDOW.value:
        part = stated["part_of_day"]
        profile = session.get(UserProfile, row.user_id)
        if profile is not None and part in WORK_TIMES:
            profile.preferred_work_times = [part]  # what planning reads (M3-05, M3-08)
            profile.row_version += 1
    previous = ObservationStatus(row.status)
    row.status = ObservationStatus.USER_CORRECTED.value
    row.reactivation_blocked_until = now + config.correction_block
    row.updated_at = now
    row.row_version += 1
    session.flush()
    announce(session, row, ObservationChange.CORRECTED, now, previous=previous)
    _audit(session, row, "corrected", now)
    preference = session.scalar(
        select(BehaviourPreference).where(
            BehaviourPreference.observation_type == row.observation_type,
            BehaviourPreference.subject_key == row.subject_key,
        )
    )
    if preference is None:  # pragma: no cover - written above, in this transaction
        raise ObservationNotFoundError(str(observation_id))
    return row, preference


def suppress(session: Session, *, observation_id: UUID, now: datetime) -> BehaviourSuppression:
    """Keep the observation visible, never use it. Safe to repeat."""
    row = owned(session, observation_id)
    rule = suppression_of(session, row)
    if rule is not None:
        return rule
    rule = BehaviourSuppression(
        id=uuid7(now),
        user_id=row.user_id,
        mode="suppress",
        observation_type=row.observation_type,
        variant=row.variant,
        subject_kind=row.subject_kind,
        subject_goal_id=row.subject_goal_id,
        subject_project_id=row.subject_project_id,
        subject_key=row.subject_key,
        observation_id=row.id,
        created_at=now,
    )
    session.add(rule)
    row.row_version += 1
    row.updated_at = now
    session.flush()
    announce(session, row, ObservationChange.SUPPRESSED, now)
    _audit(session, row, "suppressed", now)
    return rule


def delete_observation(
    session: Session, *, observation_id: UUID, now: datetime
) -> BehaviourSuppression:
    """Remove the observation and keep it from being derived again until the user lifts the
    returned rule. Its preference, if any, stays: it is the user's own statement."""
    row = owned(session, observation_id)
    rule = suppression_of(session, row)
    if rule is not None:
        session.delete(rule)
        session.flush()
    rule = BehaviourSuppression(
        id=uuid7(now),
        user_id=row.user_id,
        mode="delete",
        observation_type=row.observation_type,
        variant=row.variant,
        subject_kind=row.subject_kind,
        subject_goal_id=row.subject_goal_id,
        subject_project_id=row.subject_project_id,
        subject_key=row.subject_key,
        observation_id=None,
        created_at=now,
    )
    session.add(rule)
    _audit(session, row, "deleted", now)
    announce(
        session,
        row,
        ObservationChange.DELETED,
        now,
        status=ObservationStatus.DELETED,
        previous=ObservationStatus(row.status),
        version=row.row_version + 1,
    )
    session.delete(row)
    session.flush()
    return rule


def lift(session: Session, *, suppression_id: UUID, now: datetime) -> None:
    """Lift a suppression rule; the observation may be derived (or used) again at once."""
    rule = session.get(BehaviourSuppression, suppression_id)
    if rule is None:
        raise ObservationNotFoundError(str(suppression_id))
    user_id = rule.user_id
    write_audit(
        session,
        at=now,
        actor=Actor.USER,
        action="observation.suppression_lifted",
        user_id=user_id,
        target_type="behaviour_suppression",
        target_id=str(rule.id),
        details={"observation_type": rule.observation_type, "mode": rule.mode},
    )
    session.delete(rule)
    session.flush()
    recompute(session, user_id=user_id, now=now)


# --- What planning and timing may use (REQ-4.14-05) -----------------------------------------------


def scheduling_observations(session: Session) -> list[Observation]:
    """The observations scheduling may use: active, and not suppressed. Read under the user's
    tenant (M3-06 planning, M3-12 timing). The user's explicit preferences
    (:func:`preferences`) take precedence over any of them."""
    blocked = {
        (r.observation_type, r.variant, r.subject_key)
        for r in session.scalars(select(BehaviourSuppression))
    }
    rows = session.scalars(
        select(BehaviourObservationRow)
        .where(BehaviourObservationRow.status == ObservationStatus.ACTIVE.value)
        .order_by(BehaviourObservationRow.observation_type, BehaviourObservationRow.id)
    )
    out = []
    for row in rows:
        if _key(row) in blocked:
            continue
        out.append(as_observation(row))
    return out


def preferences(session: Session) -> list[BehaviourPreference]:
    return list(
        session.scalars(
            select(BehaviourPreference).order_by(
                BehaviourPreference.observation_type, BehaviourPreference.subject_key
            )
        )
    )
