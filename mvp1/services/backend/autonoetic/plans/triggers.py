"""When the Planning Agent runs (REQ-4.13-05).

* weekly window: the ``weekly_planning`` job, Sunday 18:00 local (PROPOSED); background.
* optional daily check: the ``daily_check`` job, off by default; plans only when the last plan
  is not recent; background.
* deadline change: a milestone's or linked task's due date changed (``milestone.changed``,
  ``task.changed``) or a goal's target date changed (``goals.store``); background.
* ``goal_stalled``, ``missing_milestone``, ``schedule_conflict``: M3-09's goal needs, through
  :func:`goal_need` (M3-09 is not built yet); background.
* 2 hours or more newly free within 48 hours: a calendar event changed or was removed
  (``source_item.*``), measured by :func:`newly_free_hours`; background.
* "Plan my week": ``POST /plans``; interactive.

Event triggers do not plan at once: :func:`request_planning` records a ``plan_triggers`` row
(one per deduplication key) and pulls the user's ``plan_upkeep`` job forward by the debounce,
so a burst of changes makes one plan. ``plan_upkeep`` (hourly, and when pulled forward):

1. expires plans whose confirmation lifetime passed and ends their runs (SDS 6.6);
2. ends runs whose plan was closed while the run was not resumed (a crash after a decision);
3. opens the session-end checkpoint of every accepted session that has ended (M3-05's
   ``open_session_checkpoint``, once per session);
4. plans once for the pending triggers, unless the last plan is newer than
   ``min_replan_interval`` (the triggers then wait for the next pass).

Every handler is idempotent by its job run: a run delivered twice plans once.
"""

from collections.abc import Callable, Iterable
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from autonoetic_contracts.enums import SourcePurpose
from autonoetic_contracts.events import EventEnvelope, EventType, MilestoneChange, TaskChange
from autonoetic_contracts.goals import CheckpointTrigger
from autonoetic_contracts.ids import uuid7
from autonoetic_contracts.planning import PlanSessionStatus, PlanStatus, PlanTrigger
from sqlalchemy import Engine, and_, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import (
    AgentRun,
    CheckpointRow,
    PlanProposalRow,
    PlanSessionRow,
    PlanTriggerRow,
    ScheduledJob,
    Source,
    SourceItem,
    User,
    UserProfile,
)
from autonoetic.planning import availability as av
from autonoetic.plans import store
from autonoetic.plans.config import PlanAgentConfig
from autonoetic.plans.config import default_config as agent_config
from autonoetic.plans.tools import busy_from_calendar, read_quiet
from autonoetic.plans.workflow import WORKFLOW, PlanningAgent, PlanRun
from autonoetic.policy.context import AuthContext
from autonoetic.policy.enforcer import PolicyEnforcer
from autonoetic.scheduling.config import SchedulingConfig
from autonoetic.scheduling.config import default_config as scheduling_config
from autonoetic.scheduling.jobs import ensure_job
from autonoetic.scheduling.registry import JobContext

WEEKLY = "weekly_planning"
DAILY = "daily_check"
UPKEEP = "plan_upkeep"

GOAL_NEEDS = frozenset(
    {PlanTrigger.GOAL_STALLED, PlanTrigger.MISSING_MILESTONE, PlanTrigger.SCHEDULE_CONFLICT}
)
EVENT_TRIGGERS = GOAL_NEEDS | {PlanTrigger.DEADLINE_CHANGED, PlanTrigger.FREE_TIME}
# Which pending trigger a plan is recorded under when several wait together.
PRIORITY = (
    PlanTrigger.DEADLINE_CHANGED,
    PlanTrigger.SCHEDULE_CONFLICT,
    PlanTrigger.MISSING_MILESTONE,
    PlanTrigger.GOAL_STALLED,
    PlanTrigger.FREE_TIME,
)
RELEVANT = frozenset(
    {
        EventType.MILESTONE_CHANGED,
        EventType.TASK_CHANGED,
        EventType.SOURCE_ITEM_CHANGED,
        EventType.SOURCE_ITEM_DELETED,
    }
)

AgentFactory = Callable[[Engine, Any], PlanningAgent]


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


# --- newly free time ----------------------------------------------------------------------------


def _intervals(raw: Iterable[Iterable[str]]) -> list[tuple[datetime, datetime]]:
    out = []
    for pair in raw:
        start, end = (datetime.fromisoformat(v) for v in pair)
        out.append((start, end))
    return out


def planning_calendar_sources(session: Session, user_id: UUID) -> set[UUID]:
    enforcer = PolicyEnforcer(session, AuthContext(user_id, user_id, _data_class(session, user_id)))
    if not enforcer.product_consent_active():
        return set()
    return enforcer.eligible_source_ids(SourcePurpose.PLANNING)


def _data_class(session: Session, user_id: UUID) -> Any:
    from autonoetic_contracts.enums import DataClass

    user = session.get(User, user_id)
    return DataClass(user.data_class) if user is not None else DataClass.SYNTHETIC


def latest_plan(session: Session) -> PlanProposalRow | None:
    return session.scalar(
        select(PlanProposalRow).order_by(PlanProposalRow.created_at.desc()).limit(1)
    )


def newly_free_hours(
    session: Session, *, user_id: UUID, now: datetime, config: PlanAgentConfig | None = None
) -> tuple[float, PlanProposalRow | None]:
    """Hours in the next ``free_time.within_hours`` that the last plan was made around as busy
    and that are free now, outside quiet hours (REQ-4.13-05)."""
    config = config or agent_config()
    plan = latest_plan(session)
    if plan is None:
        return 0.0, None
    end = now + config.free_within
    before = av.clip(av.normalize(_intervals(plan.busy_basis)), now, end)
    if not before:
        return 0.0, plan
    current = busy_from_calendar(session, planning_calendar_sources(session, user_id), now, end)
    freed = av.subtract(before, [(b.start, b.end) for b in current])
    user = session.get(User, user_id)
    zone = user.timezone if user is not None else "UTC"
    quiet = read_quiet(session.get(UserProfile, user_id))
    if quiet is not None:
        freed = av.subtract(freed, av.quiet_intervals(quiet, ZoneInfo(zone), now, end))
    return av.hours(freed), plan


def _calendar_item(session: Session, item_id: UUID) -> bool:
    kind = session.scalar(
        select(Source.source_type)
        .join(SourceItem, SourceItem.source_id == Source.id)
        .where(SourceItem.id == item_id)
    )
    return kind == "gcal_calendar"


def on_event(engine: Engine, event: EventEnvelope, *, now: datetime) -> bool:
    """The worker's ``planning_trigger`` consumer. True when a trigger was recorded."""
    if event.event_type not in RELEVANT:
        return False
    payload = event.payload
    with tenant_transaction(engine, event.user_id) as session:
        if event.event_type is EventType.MILESTONE_CHANGED:
            if payload.get("change") != MilestoneChange.DUE_CHANGED.value:
                return False
            return deadline_changed(
                session,
                user_id=event.user_id,
                subject_id=event.aggregate_id,
                version=str(event.aggregate_version),
                now=now,
            )
        if event.event_type is EventType.TASK_CHANGED:
            if payload.get("change") != TaskChange.DUE_CHANGED.value:
                return False
            if not (payload.get("goal_id") or payload.get("milestone_id")):
                return False  # a task no goal rests on does not move a plan
            return deadline_changed(
                session,
                user_id=event.user_id,
                subject_id=event.aggregate_id,
                version=str(event.aggregate_version),
                now=now,
            )
        if payload.get("item_kind") not in (None, "calendar_event"):
            return False
        if event.event_type is EventType.SOURCE_ITEM_CHANGED and not _calendar_item(
            session, event.aggregate_id
        ):
            return False
        hours, plan = newly_free_hours(session, user_id=event.user_id, now=now)
        if plan is None or hours < agent_config().free_min_hours:
            return False
        return request_planning(
            session,
            user_id=event.user_id,
            trigger=PlanTrigger.FREE_TIME,
            dedup_key=f"free:{plan.id}:{event.event_id}",
            now=now,
        )


# --- the jobs -----------------------------------------------------------------------------------


def _claim_job_run(session: Session, ctx: JobContext, trigger: PlanTrigger) -> bool:
    """A job run plans at most once, however often it is delivered."""
    inserted = session.execute(
        insert(PlanTriggerRow)
        .values(
            id=uuid7(ctx.clock.now()),
            user_id=ctx.user_id,
            trigger=trigger.value,
            dedup_key=f"job:{ctx.run_id}",
            requested_at=ctx.clock.now(),
            consumed_at=ctx.clock.now(),
        )
        .on_conflict_do_nothing(index_elements=["user_id", "dedup_key"])
        .returning(PlanTriggerRow.id)
    ).scalar_one_or_none()
    return inserted is not None


def _outcome(run: PlanRun) -> str:
    return f"{run.status}:{run.termination_reason or 'ok'}"


def scheduled_planning(trigger: PlanTrigger, agent: AgentFactory) -> Callable[[JobContext], str]:
    """The ``weekly_planning`` and ``daily_check`` handlers."""

    def handler(ctx: JobContext) -> str:
        now = ctx.clock.now()
        with tenant_transaction(ctx.engine, ctx.user_id) as session:
            if trigger is PlanTrigger.DAILY_CHECK:
                last = latest_plan(session)
                if last is not None and now - last.created_at < timedelta(hours=20):
                    return "recent_plan"
            if not _claim_job_run(session, ctx, trigger):
                return "already_planned"
        return _outcome(agent(ctx.engine, ctx.clock).start(ctx.user_id, trigger=trigger))

    return handler


# A run still ``running`` this long after it started died with its worker: upkeep resumes it.
STALE_RUN = timedelta(minutes=10)
# Ended sessions upkeep looks at for their session-end checkpoint.
CHECKPOINT_LOOKBACK = timedelta(days=7)


def _paused_runs(session: Session, now: datetime) -> list[UUID]:
    """Runs waiting for a decision, and runs whose worker died (never one still running)."""
    return list(
        session.scalars(
            select(AgentRun.id).where(
                AgentRun.workflow == WORKFLOW,
                or_(
                    AgentRun.status == "paused",
                    and_(AgentRun.status == "running", AgentRun.started_at < now - STALE_RUN),
                ),
            )
        )
    )


def upkeep(
    agent: AgentFactory, config: PlanAgentConfig | None = None
) -> Callable[[JobContext], str]:
    """The ``plan_upkeep`` handler."""

    def handler(ctx: JobContext) -> str:
        cfg = config or agent_config()
        now = ctx.clock.now()
        planner = agent(ctx.engine, ctx.clock)
        from autonoetic.goals.checkpoints import open_session_checkpoint

        opened = 0
        with tenant_transaction(ctx.engine, ctx.user_id) as session:
            for plan in store.open_plans(session):
                store.expire(session, plan, now)
            ended = session.scalars(
                select(PlanSessionRow).where(
                    PlanSessionRow.status == PlanSessionStatus.SCHEDULED.value,
                    PlanSessionRow.end_at <= now,
                    PlanSessionRow.end_at > now - CHECKPOINT_LOOKBACK,
                )
            )
            ended_rows = list(ended)
            asked = set(
                session.scalars(
                    select(CheckpointRow.session_id).where(
                        CheckpointRow.trigger == CheckpointTrigger.SESSION_END.value,
                        CheckpointRow.session_id.in_([r.id for r in ended_rows]),
                    )
                )
            )
            for row in ended_rows:
                if row.id in asked:
                    continue  # asked once (REQ-4.13-12)
                if open_session_checkpoint(session, plan_session=store.as_session(row), now=now):
                    opened += 1
            runs = _paused_runs(session, now)
            open_runs = {
                p.agent_run_id
                for p in session.scalars(
                    select(PlanProposalRow).where(
                        PlanProposalRow.status == PlanStatus.PROPOSED.value
                    )
                )
            }
        closed = 0
        for run_id in runs:
            if run_id not in open_runs and planner.close(ctx.user_id, run_id) is not None:
                closed += 1
        planned = "none"
        with tenant_transaction(ctx.engine, ctx.user_id) as session:
            pending = list(
                session.scalars(
                    select(PlanTriggerRow)
                    .where(PlanTriggerRow.consumed_at.is_(None))
                    .order_by(PlanTriggerRow.requested_at)
                    .with_for_update(skip_locked=True)
                )
            )
            last = latest_plan(session)
            recent = last is not None and now - last.created_at < cfg.min_replan_interval
            if not pending or recent:
                planned = "waiting" if pending else "none"
                pending = []
            else:
                for wanted in pending:
                    wanted.consumed_at = now
        if pending:
            kinds = {PlanTrigger(p.trigger) for p in pending}
            trigger = next(t for t in PRIORITY if t in kinds)
            subjects = [p.subject_id for p in pending if p.subject_id is not None]
            run = planner.start(ctx.user_id, trigger=trigger, subject_ids=subjects)
            with tenant_transaction(ctx.engine, ctx.user_id) as session:
                for done in session.scalars(
                    select(PlanTriggerRow).where(PlanTriggerRow.id.in_([p.id for p in pending]))
                ):
                    done.plan_id = run.plan_id
            planned = _outcome(run)
        return f"checkpoints:{opened} closed:{closed} plan:{planned}"

    return handler
