"""Recording a planning trigger (REQ-4.13-05): what other modules call to ask for a plan.

Kept apart from ``plans.triggers`` (which runs the Planning Agent) so that the goal store and
the need detector can record a trigger without importing the agent, its workflow or the model
gateway (``tests/unit/test_no_outbound.py``). :func:`request_planning` records a
``plan_triggers`` row (one per deduplication key) and pulls the user's ``plan_upkeep`` job
forward by the debounce; ``plan_upkeep`` plans once for the pending triggers.
"""

from datetime import datetime
from typing import Any
from uuid import UUID

from autonoetic_contracts.enums import SourcePurpose
from autonoetic_contracts.ids import uuid7
from autonoetic_contracts.planning import PlanTrigger
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from autonoetic.db.models import PlanTriggerRow, ScheduledJob, User
from autonoetic.plans.config import PlanAgentConfig
from autonoetic.plans.config import default_config as agent_config
from autonoetic.policy.context import AuthContext
from autonoetic.policy.enforcer import PolicyEnforcer
from autonoetic.scheduling.config import SchedulingConfig
from autonoetic.scheduling.config import default_config as scheduling_config
from autonoetic.scheduling.jobs import ensure_job

UPKEEP = "plan_upkeep"

GOAL_NEEDS = frozenset(
    {PlanTrigger.GOAL_STALLED, PlanTrigger.MISSING_MILESTONE, PlanTrigger.SCHEDULE_CONFLICT}
)
EVENT_TRIGGERS = GOAL_NEEDS | {
    PlanTrigger.DEADLINE_CHANGED,
    PlanTrigger.FREE_TIME,
    PlanTrigger.EVIDENCE_CHANGED,
}


# --- recording a trigger ------------------------------------------------------------------------


def request_planning(
    session: Session,
    *,
    user_id: UUID,
    trigger: PlanTrigger,
    dedup_key: str,
    now: datetime,
    subject_id: UUID | None = None,
    config: PlanAgentConfig | None = None,
    scheduling: SchedulingConfig | None = None,
) -> bool:
    """Record an event trigger (once per ``dedup_key``) and pull the user's ``plan_upkeep``
    forward. Under the user's tenant. True when the trigger is new."""
    if trigger not in EVENT_TRIGGERS:
        raise ValueError(f"{trigger.value} is not an event trigger")
    config = config or agent_config()
    inserted = session.execute(
        insert(PlanTriggerRow)
        .values(
            id=uuid7(now),
            user_id=user_id,
            trigger=trigger.value,
            subject_id=subject_id,
            dedup_key=dedup_key[:300],
            requested_at=now,
        )
        .on_conflict_do_nothing(index_elements=["user_id", "dedup_key"])
        .returning(PlanTriggerRow.id)
    ).scalar_one_or_none()
    if inserted is None:
        return False
    user = session.get(User, user_id)
    if user is None or user.status != "active":
        return True
    job: ScheduledJob = ensure_job(
        session,
        scheduling or scheduling_config(),
        user_id=user_id,
        kind=UPKEEP,
        time_zone=user.timezone,
        now=now,
    )
    if job.enabled:
        at = now + config.event_debounce
        if job.next_run_at is None or at < job.next_run_at:
            job.next_run_at = at
            job.updated_at = now
    return True


def deadline_changed(
    session: Session, *, user_id: UUID, subject_id: UUID, version: str, now: datetime
) -> bool:
    """A goal's, milestone's or linked task's due date changed."""
    return request_planning(
        session,
        user_id=user_id,
        trigger=PlanTrigger.DEADLINE_CHANGED,
        dedup_key=f"deadline:{subject_id}:{version}",
        subject_id=subject_id,
        now=now,
    )


def evidence_changed(
    session: Session, *, user_id: UUID, plan_id: UUID, fact_id: UUID, version: str, now: datetime
) -> bool:
    """A fact the open plan ``plan_id`` cites changed (REQ-4.7-16): plan again, once per change."""
    return request_planning(
        session,
        user_id=user_id,
        trigger=PlanTrigger.EVIDENCE_CHANGED,
        dedup_key=f"evidence:{plan_id}:{fact_id}:{version}",
        subject_id=plan_id,
        now=now,
    )


def goal_need(
    session: Session,
    *,
    user_id: UUID,
    need: PlanTrigger,
    goal_id: UUID,
    need_id: UUID,
    now: datetime,
) -> bool:
    """The hook for M3-09's goal needs (``goal_stalled``, ``missing_milestone``,
    ``schedule_conflict``): one planning trigger per need prediction. For
    ``missing_milestone`` the goal is the first one the agent proposes milestones for."""
    if need not in GOAL_NEEDS:
        raise ValueError(f"{need.value} is not a goal need")
    return request_planning(
        session,
        user_id=user_id,
        trigger=need,
        dedup_key=f"need:{need_id}",
        subject_id=goal_id,
        now=now,
    )


def planning_calendar_sources(session: Session, user_id: UUID) -> set[UUID]:
    enforcer = PolicyEnforcer(session, AuthContext(user_id, user_id, _data_class(session, user_id)))
    if not enforcer.product_consent_active():
        return set()
    return enforcer.eligible_source_ids(SourcePurpose.PLANNING)


def _data_class(session: Session, user_id: UUID) -> Any:
    from autonoetic_contracts.enums import DataClass

    user = session.get(User, user_id)
    return DataClass(user.data_class) if user is not None else DataClass.SYNTHETIC
