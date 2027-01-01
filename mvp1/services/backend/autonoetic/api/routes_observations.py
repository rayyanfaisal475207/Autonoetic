"""Behaviour observations (MVP3 M3-07; REQ-4.14-05, -07; SDS Table 14).

* ``GET /observations`` — the user's observations, each with its support, confidence and the
  three components, its state and whether scheduling may use it; ``?status=`` filters
  (``current``, the default, leaves out expired ones; ``all``; or one state).
* ``GET /observations/{observation_id}`` — one, with the features behind it, how many events
  of each type support them, and the user's preference if they corrected it.
* ``POST /observations/{observation_id}/correct`` — ``{"value": {...}}``: an explicit
  preference that takes precedence; passive evidence cannot reactivate the observation for 30
  days. The value depends on the type: ``{"part_of_day": "morning"}`` for a work window,
  ``{"sessions_per_week": 3}`` for recurring sessions, ``{"lead_days": 2}`` for completions.
* ``POST /observations/{observation_id}/suppress`` — kept and shown, never used.
* ``POST /observations/{observation_id}/delete`` — removed, with a suppression rule so it is
  not derived again; returns the rule.
* ``GET /observations/suppressions``, ``DELETE /observations/suppressions/{suppression_id}``
  — the user's rules, and lifting one.
* ``GET /observations/preferences`` — what the user stated in corrections.

Every write accepts ``Idempotency-Key``. Unknown or foreign IDs are 404 before the body is
checked. Observation text comes from templates only (REQ-4.14-06).
"""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from autonoetic_contracts.behaviour import (
    ActivityType,
    BehaviourFeature,
    BehaviourSubject,
    Observation,
    ObservationStatus,
    ObservationType,
)
from autonoetic_contracts.errors import ErrorCode
from fastapi import APIRouter, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from autonoetic.api.deps import ClockDep, ConsentedDep, EngineDep
from autonoetic.api.errors import ProblemError
from autonoetic.api.idempotency import IdempotentDep
from autonoetic.behaviour import service
from autonoetic.behaviour.store import as_feature, as_observation, features_of, subject
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import (
    ActivityEventRow,
    BehaviourObservationRow,
    BehaviourPreference,
    BehaviourSuppression,
    Entity,
    FeatureSupport,
    GoalRow,
)

router = APIRouter(prefix="/api/v1")

LIST_LIMIT = 500
Scalar = str | int | float | bool | None


class ObservationOut(BaseModel):
    observation: Observation
    subject_title: str | None  # the user's own goal or project, if it is about one
    suppressed: bool
    suppression_id: UUID | None
    usable_for_scheduling: bool  # active and not suppressed (REQ-4.14-05)


class SupportOut(BaseModel):
    activity_type: ActivityType
    events: int
    first_at: datetime
    last_at: datetime


class PreferenceOut(BaseModel):
    preference_id: UUID
    observation_type: ObservationType
    subject: BehaviourSubject | None
    value: dict[str, Scalar]
    observation_id: UUID | None
    updated_at: datetime


class ObservationDetailOut(ObservationOut):
    features: list[BehaviourFeature]
    support: list[SupportOut]
    preference: PreferenceOut | None


class SuppressionOut(BaseModel):
    suppression_id: UUID
    mode: Literal["suppress", "delete"]
    observation_type: ObservationType
    subject: BehaviourSubject | None
    observation_id: UUID | None
    created_at: datetime


class CorrectIn(BaseModel):
    # Optional so an unknown ID is a 404 before the body is checked.
    model_config = ConfigDict(extra="forbid")

    value: Annotated[dict[str, Scalar], Field(max_length=4)] | None = None


@contextmanager
def _problems() -> Iterator[None]:
    try:
        yield
    except service.ObservationNotFoundError as exc:
        raise ProblemError(
            404,
            ErrorCode.NOT_FOUND,
            "This observation doesn't exist or was deleted. Reload the page.",
        ) from exc
    except service.PreferenceValueError as exc:
        raise ProblemError(422, ErrorCode.VALIDATION_FAILED, str(exc)) from exc


def _title(session: Session, row: BehaviourObservationRow) -> str | None:
    if row.subject_goal_id is not None:
        goal = session.get(GoalRow, row.subject_goal_id)
        return goal.title if goal else None
    if row.subject_project_id is not None:
        entity = session.get(Entity, row.subject_project_id)
        return entity.display_name if entity else None
    return None


def _out(session: Session, row: BehaviourObservationRow) -> ObservationOut:
    rule = service.suppression_of(session, row)
    status = ObservationStatus(row.status)
    return ObservationOut(
        observation=as_observation(row),
        subject_title=_title(session, row),
        suppressed=rule is not None,
        suppression_id=rule.id if rule else None,
        usable_for_scheduling=status is ObservationStatus.ACTIVE and rule is None,
    )


def _preference_out(row: BehaviourPreference) -> PreferenceOut:
    found = subject(row)
    return PreferenceOut(
        preference_id=row.id,
        observation_type=ObservationType(row.observation_type),
        subject=found.contract() if found else None,
        value=dict(row.value),
        observation_id=row.observation_id,
        updated_at=row.updated_at,
    )


def _detail(session: Session, row: BehaviourObservationRow) -> ObservationDetailOut:
    features = features_of(session, row.feature_ids)
    support: list[SupportOut] = []
    if features:
        counts = session.execute(
            select(
                ActivityEventRow.event_type,
                func.count(func.distinct(ActivityEventRow.id)),
                func.min(ActivityEventRow.occurred_at),
                func.max(ActivityEventRow.occurred_at),
            )
            .join(FeatureSupport, FeatureSupport.activity_event_id == ActivityEventRow.id)
            .where(FeatureSupport.feature_id.in_([f.id for f in features]))
            .group_by(ActivityEventRow.event_type)
            .order_by(ActivityEventRow.event_type)
        )
        support = [
            SupportOut(activity_type=ActivityType(t), events=n, first_at=first, last_at=last)
            for t, n, first, last in counts
        ]
    preference = session.scalar(
        select(BehaviourPreference).where(
            BehaviourPreference.observation_type == row.observation_type,
            BehaviourPreference.subject_key == row.subject_key,
        )
    )
    return ObservationDetailOut(
        **dict(_out(session, row)),
        features=[as_feature(f) for f in features],
        support=support,
        preference=_preference_out(preference) if preference else None,
    )


def _suppression_out(rule: BehaviourSuppression) -> SuppressionOut:
    found = subject(rule)
    return SuppressionOut(
        suppression_id=rule.id,
        mode=rule.mode,
        observation_type=ObservationType(rule.observation_type),
        subject=found.contract() if found else None,
        observation_id=rule.observation_id,
        created_at=rule.created_at,
    )


@router.get("/observations", response_model=list[ObservationOut])
def list_observations(
    ctx: ConsentedDep,
    engine: EngineDep,
    status: Annotated[ObservationStatus | Literal["current", "all"], Query()] = "current",
) -> list[ObservationOut]:
    """The user's observations, active first, then by confidence."""
    with tenant_transaction(engine, ctx.user_id) as session:
        query = select(BehaviourObservationRow)
        if status == "current":
            query = query.where(BehaviourObservationRow.status != ObservationStatus.EXPIRED.value)
        elif status != "all":
            query = query.where(BehaviourObservationRow.status == status)
        rows = session.scalars(
            query.order_by(
                (BehaviourObservationRow.status != ObservationStatus.ACTIVE.value),
                BehaviourObservationRow.confidence.desc(),
                BehaviourObservationRow.id,
            ).limit(LIST_LIMIT)
        )
        return [_out(session, r) for r in rows]


@router.get("/observations/preferences", response_model=list[PreferenceOut])
def list_observation_preferences(ctx: ConsentedDep, engine: EngineDep) -> list[PreferenceOut]:
    """What the user stated when correcting observations; it takes precedence over them."""
    with tenant_transaction(engine, ctx.user_id) as session:
        return [_preference_out(p) for p in service.preferences(session)]


@router.get("/observations/suppressions", response_model=list[SuppressionOut])
def list_observation_suppressions(ctx: ConsentedDep, engine: EngineDep) -> list[SuppressionOut]:
    """The user's suppression rules: suppressed observations and deleted ones."""
    with tenant_transaction(engine, ctx.user_id) as session:
        rules = session.scalars(
            select(BehaviourSuppression)
            .order_by(BehaviourSuppression.created_at.desc(), BehaviourSuppression.id)
            .limit(LIST_LIMIT)
        )
        return [_suppression_out(r) for r in rules]


@router.delete(
    "/observations/suppressions/{suppression_id}",
    status_code=204,
    dependencies=[IdempotentDep],
)
def lift_observation_suppression(
    suppression_id: UUID, ctx: ConsentedDep, engine: EngineDep, clock: ClockDep
) -> Response:
    """Lift the rule: a suppressed observation may be used again, a deleted one derived again
    (at once, if the activity still supports it)."""
    with _problems(), tenant_transaction(engine, ctx.user_id) as session:
        service.lift(session, suppression_id=suppression_id, now=clock.now())
    return Response(status_code=204)


@router.get("/observations/{observation_id}", response_model=ObservationDetailOut)
def get_observation(
    observation_id: UUID, ctx: ConsentedDep, engine: EngineDep
) -> ObservationDetailOut:
    with _problems(), tenant_transaction(engine, ctx.user_id) as session:
        return _detail(session, service.owned(session, observation_id))


@router.post(
    "/observations/{observation_id}/correct",
    response_model=ObservationDetailOut,
    dependencies=[IdempotentDep],
)
def correct_observation(
    observation_id: UUID,
    ctx: ConsentedDep,
    engine: EngineDep,
    clock: ClockDep,
    body: CorrectIn | None = None,
) -> ObservationDetailOut:
    with _problems(), tenant_transaction(engine, ctx.user_id) as session:
        service.owned(session, observation_id)
        value: dict[str, Any] | None = body.value if body else None
        if value is None:
            raise ProblemError(422, ErrorCode.VALIDATION_FAILED, "Enter your preference.")
        row, _ = service.correct(
            session, observation_id=observation_id, value=value, now=clock.now()
        )
        return _detail(session, row)


@router.post(
    "/observations/{observation_id}/suppress",
    response_model=ObservationOut,
    dependencies=[IdempotentDep],
)
def suppress_observation(
    observation_id: UUID, ctx: ConsentedDep, engine: EngineDep, clock: ClockDep
) -> ObservationOut:
    with _problems(), tenant_transaction(engine, ctx.user_id) as session:
        service.suppress(session, observation_id=observation_id, now=clock.now())
        return _out(session, service.owned(session, observation_id))


@router.post(
    "/observations/{observation_id}/delete",
    response_model=SuppressionOut,
    dependencies=[IdempotentDep],
)
def delete_observation(
    observation_id: UUID, ctx: ConsentedDep, engine: EngineDep, clock: ClockDep
) -> SuppressionOut:
    with _problems(), tenant_transaction(engine, ctx.user_id) as session:
        rule = service.delete_observation(session, observation_id=observation_id, now=clock.now())
        return _suppression_out(rule)
