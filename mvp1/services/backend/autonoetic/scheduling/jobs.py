"""Durable job rows and runs: provisioning, claims, dispatch, execution and deletion.

The flow (one scheduler round, every ``claim_interval``, REQ-4.16-04):

1. :func:`claim_due` (scheduler, one transaction): ``claim_due_jobs`` locks the due jobs across
   users (``SKIP LOCKED``); for each, under the user's tenant, a run row is inserted with a
   derived ID (or ``missed`` when later than the kind's grace) and the job's ``next_run_at``
   moves to the next local time in the user's zone. A second scheduler skips locked rows, and
   a job already advanced is no longer due, so a run is recorded once.
2. :func:`claim_dispatches` (scheduler): ``claim_job_dispatches`` stamps the runs to send:
   never sent, sent ``redispatch_after`` ago without starting (Redis or a worker lost the
   message), or running past their lease (the worker died). The scheduler then sends each to
   the ``maintenance`` queue. Redis holds only that copy: losing it costs one redispatch delay.
3. :func:`execute_run` (maintenance worker): starts the run only if it is queued, or running
   with an expired lease, and has attempts left; calls the kind's handler; records the result.
   A duplicate delivery finds the run started or finished and does nothing.

Failures are retried from PostgreSQL, not from Celery: a failed attempt goes back to
``queued`` and is sent again after ``redispatch_after``, until ``max_attempts`` (then
``failed``, counted as a dead letter).
"""

import logging
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from uuid import UUID, uuid5

from autonoetic_contracts.ids import uuid7
from sqlalchemy import Engine, and_, delete, func, or_, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from autonoetic.clock import Clock
from autonoetic.db.engine import set_tenant, tenant_transaction
from autonoetic.db.models import ScheduledJob, ScheduledJobRun, User
from autonoetic.metrics import SCHEDULED_JOB_RUNS
from autonoetic.scheduling.config import JobSpec, SchedulingConfig
from autonoetic.scheduling.recurrence import Recurrence, next_run
from autonoetic.scheduling.registry import JobContext, JobRegistry

log = logging.getLogger(__name__)

NAMESPACE = UUID("3b0f6f7e-2d55-4c1a-9d8e-5a7c2b9e1f40")
TERMINAL = ("succeeded", "skipped", "missed", "failed")


class UnknownJobError(LookupError):
    """No such job for this user."""


@dataclass(frozen=True)
class ClaimedRun:
    run_id: UUID
    user_id: UUID
    job_kind: str
    scheduled_for: datetime
    status: str  # queued | missed


@dataclass(frozen=True)
class Dispatch:
    run_id: UUID
    user_id: UUID
    job_kind: str


def run_id_for(job_id: UUID, trigger: str, scheduled_for: datetime) -> UUID:
    """Deterministic: the same job, trigger and time always name the same run."""
    return uuid5(NAMESPACE, f"{job_id}:{trigger}:{scheduled_for.isoformat()}")


def rule_of(job: ScheduledJob) -> Recurrence:
    interval = None if job.interval_s is None else timedelta(seconds=job.interval_s)
    return Recurrence(job.recurrence, job.local_time, job.weekday, interval)


def _columns(rule: Recurrence) -> dict[str, object]:
    return {
        "recurrence": rule.kind,
        "local_time": rule.local_time,
        "weekday": rule.weekday,
        "interval_s": None if rule.interval is None else int(rule.interval.total_seconds()),
    }


def _first_run(rule: Recurrence, now: datetime, time_zone: str) -> datetime:
    return next_run(rule, after=now, time_zone=time_zone)


# --- Rows: created by the scheduler (per user) or by the module that owns a connector ---------


def ensure_job(
    session: Session,
    config: SchedulingConfig,
    *,
    user_id: UUID,
    kind: str,
    time_zone: str,
    now: datetime,
    key: str = "",
    source_id: UUID | None = None,
) -> ScheduledJob:
    """The user's job of ``kind`` (and ``key``), created with the kind's default schedule if
    missing. Under the user's tenant. A per-source kind (``github_reconcile``) is created by
    its connector with ``key=str(source_id)`` and ``source_id``; deleting the source deletes it."""
    spec = config.spec(kind)
    if (spec.per == "source") != (source_id is not None):
        raise ValueError(f"{kind} is per {spec.per}")
    session.execute(
        insert(ScheduledJob)
        .values(
            id=uuid7(now),
            user_id=user_id,
            job_kind=kind,
            job_key=key,
            source_id=source_id,
            **_columns(spec.recurrence),
            time_zone=time_zone,
            enabled=spec.enabled,
            next_run_at=_first_run(spec.recurrence, now, time_zone) if spec.enabled else None,
            config_version=config.version,
            created_at=now,
            updated_at=now,
        )
        .on_conflict_do_nothing(index_elements=["user_id", "job_kind", "job_key"])
    )
    job = session.scalar(
        select(ScheduledJob).where(
            ScheduledJob.user_id == user_id,
            ScheduledJob.job_kind == kind,
            ScheduledJob.job_key == key,
        )
    )
    if job is None:  # pragma: no cover - inserted or present above, in this transaction
        raise UnknownJobError(kind)
    return job


def provision_user(
    session: Session, config: SchedulingConfig, *, user_id: UUID, now: datetime
) -> int:
    """Create the user's missing per-user jobs and re-align any job whose zone is not the
    user's current one (:func:`realign_user`). Under the user's tenant. The number changed."""
    user = session.get(User, user_id)
    if user is None or user.status != "active":
        return 0
    have = set(
        session.scalars(
            select(ScheduledJob.job_kind).where(
                ScheduledJob.user_id == user_id, ScheduledJob.job_key == ""
            )
        )
    )
    created = 0
    for spec in config.per_user():
        if spec.kind not in have:
            ensure_job(
                session,
                config,
                user_id=user_id,
                kind=spec.kind,
                time_zone=user.timezone,
                now=now,
            )
            created += 1
    return created + realign_user(session, user_id=user_id, time_zone=user.timezone, now=now)


def realign_user(session: Session, *, user_id: UUID, time_zone: str, now: datetime) -> int:
    """After a time-zone change: every job in another zone takes the new zone and its next
    local time from now. Call it in the transaction that changes ``users.timezone``."""
    changed = 0
    jobs = session.scalars(
        select(ScheduledJob).where(
            ScheduledJob.user_id == user_id, ScheduledJob.time_zone != time_zone
        )
    )
    for job in jobs:
        job.time_zone = time_zone
        if job.enabled and job.recurrence != "interval":
            job.next_run_at = next_run(rule_of(job), after=now, time_zone=time_zone)
        job.updated_at = now
        changed += 1
    return changed


def set_schedule(
    session: Session,
    *,
    user_id: UUID,
    kind: str,
    now: datetime,
    key: str = "",
    enabled: bool | None = None,
    local_time: time | None = None,
    weekday: int | None = None,
    interval: timedelta | None = None,
) -> ScheduledJob:
    """Change one job's schedule (a user's briefing time or planning window; the daily check
    on or off). Unchanged fields keep their values; the next run is recomputed from now."""
    job = session.scalar(
        select(ScheduledJob).where(
            ScheduledJob.user_id == user_id,
            ScheduledJob.job_kind == kind,
            ScheduledJob.job_key == key,
        )
    )
    if job is None:
        raise UnknownJobError(kind)
    current = rule_of(job)
    rule = Recurrence(
        current.kind,
        local_time if local_time is not None else current.local_time,
        weekday if weekday is not None else current.weekday,
        interval if interval is not None else current.interval,
    )
    for column, value in _columns(rule).items():
        setattr(job, column, value)
    if enabled is not None:
        job.enabled = enabled
    job.next_run_at = _first_run(rule, now, job.time_zone) if job.enabled else None
    job.updated_at = now
    return job


def request_run_now(
    session: Session,
    config: SchedulingConfig,
    *,
    user_id: UUID,
    kind: str,
    now: datetime,
    key: str = "",
) -> UUID:
    """A manual run now ("Plan my week", a refresh button), beside the schedule, which is left
    as it is. The next scheduler round sends it. Requested twice at the same instant: once."""
    job = session.scalar(
        select(ScheduledJob).where(
            ScheduledJob.user_id == user_id,
            ScheduledJob.job_kind == kind,
            ScheduledJob.job_key == key,
        )
    )
    if job is None:
        raise UnknownJobError(kind)
    run_id = run_id_for(job.id, "manual", now)
    session.execute(
        insert(ScheduledJobRun)
        .values(
            id=run_id,
            user_id=user_id,
            job_id=job.id,
            job_kind=kind,
            trigger="manual",
            scheduled_for=now,
            status="queued",
            config_version=config.version,
            created_at=now,
        )
        .on_conflict_do_nothing(index_elements=["id"])
    )
    return run_id


# --- Scheduler: claim due jobs, then send their runs ----------------------------------------------


def _late(spec: JobSpec | None, scheduled_for: datetime, now: datetime) -> bool:
    return (
        spec is not None
        and spec.misfire_grace is not None
        and (now - scheduled_for > spec.misfire_grace)
    )


def claim_due(engine: Engine, config: SchedulingConfig, *, now: datetime) -> list[ClaimedRun]:
    """Claim the due jobs across users and record their runs, in one transaction (sync role)."""
    claimed: list[ClaimedRun] = []
    with Session(engine, expire_on_commit=False) as session, session.begin():
        rows = session.execute(
            text(
                "SELECT job_id, user_id, job_kind, next_run_at, user_time_zone"
                " FROM claim_due_jobs(:now, :limit)"
            ),
            {"now": now, "limit": config.claim_limit},
        ).all()
        for row in rows:
            set_tenant(session, row.user_id)  # each run row under its own tenant
            job = session.get(ScheduledJob, row.job_id)
            if job is None:  # pragma: no cover - locked above, so it cannot have gone
                continue
            scheduled_for: datetime = row.next_run_at
            job.time_zone = row.user_time_zone  # the user's zone now (AS-12)
            missed = _late(config.kinds.get(job.job_kind), scheduled_for, now)
            status = "missed" if missed else "queued"
            run_id = run_id_for(job.id, "schedule", scheduled_for)
            session.execute(
                insert(ScheduledJobRun)
                .values(
                    id=run_id,
                    user_id=job.user_id,
                    job_id=job.id,
                    job_kind=job.job_kind,
                    trigger="schedule",
                    scheduled_for=scheduled_for,
                    status=status,
                    finished_at=now if missed else None,
                    outcome="late" if missed else None,
                    config_version=config.version,
                    created_at=now,
                )
                .on_conflict_do_nothing(index_elements=["id"])
            )
            job.next_run_at = next_run(
                rule_of(job), after=now, time_zone=job.time_zone, previous=scheduled_for
            )
            job.last_scheduled_for = scheduled_for
            job.last_claimed_at = now
            job.updated_at = now
            session.flush()  # under this tenant, before the next row's
            SCHEDULED_JOB_RUNS.labels(job.job_kind, status).inc()
            claimed.append(ClaimedRun(run_id, job.user_id, job.job_kind, scheduled_for, status))
    return claimed


def claim_dispatches(engine: Engine, config: SchedulingConfig, *, now: datetime) -> list[Dispatch]:
    """The runs to send to the maintenance queue now, stamped as sent (sync role)."""
    with Session(engine) as session, session.begin():
        rows = session.execute(
            text(
                "SELECT run_id, user_id, job_kind"
                " FROM claim_job_dispatches(:now, :redispatch, :limit)"
            ),
            {"now": now, "redispatch": config.redispatch_after, "limit": config.dispatch_limit},
        ).all()
    return [Dispatch(r.run_id, r.user_id, r.job_kind) for r in rows]


# --- Maintenance worker: run once ---------------------------------------------------------------


def execute_run(
    engine: Engine,
    registry: JobRegistry,
    clock: Clock,
    config: SchedulingConfig,
    *,
    user_id: UUID,
    run_id: UUID,
) -> str:
    """Run one delivered job run, at most one attempt at a time; the run's status after it, or
    ``duplicate`` when it was already started or finished (a redelivered message)."""
    now = clock.now()
    run = ScheduledJobRun
    startable = and_(
        run.id == run_id,
        run.attempts < config.max_attempts,
        or_(run.status == "queued", and_(run.status == "running", run.lease_until <= now)),
    )
    with tenant_transaction(engine, user_id) as session:
        started = session.execute(
            update(run)
            .where(startable)
            .values(
                status="running",
                started_at=now,
                lease_until=now + config.lease,
                attempts=run.attempts + 1,
            )
            .returning(run.job_id, run.job_kind, run.trigger, run.scheduled_for, run.attempts)
        ).first()
        if started is None:
            return _not_started(session, run_id, now, config)
        job = session.get(ScheduledJob, started.job_id)
        if job is None:  # pragma: no cover - the run cascades from its job
            raise UnknownJobError(str(started.job_id))
        spec = config.kinds.get(job.job_kind)
        ctx = JobContext(
            engine=engine,
            clock=clock,
            user_id=user_id,
            run_id=run_id,
            job_id=job.id,
            job_kind=job.job_kind,
            job_key=job.job_key,
            source_id=job.source_id,
            trigger=started.trigger,
            scheduled_for=started.scheduled_for,
            time_zone=job.time_zone,
            attempt=started.attempts,
            config_version=config.version,
            params=dict(spec.params) if spec else {},
        )
    handler = registry.handler(ctx.job_kind)
    status: str = "skipped"
    outcome: str | None = "no_handler"
    if handler is not None:
        try:
            status, outcome = "succeeded", handler(ctx)
        except Exception as exc:  # noqa: BLE001 - recorded on the run and retried from PostgreSQL
            log.warning("scheduled job %s failed: %s", ctx.job_kind, type(exc).__name__)
            retry = ctx.attempt < config.max_attempts
            status, outcome = ("queued" if retry else "failed"), type(exc).__name__[:100]
    _finish(engine, ctx, started_at=now, status=status, outcome=outcome, clock=clock)
    SCHEDULED_JOB_RUNS.labels(ctx.job_kind, "retried" if status == "queued" else status).inc()
    return status


def _not_started(session: Session, run_id: UUID, now: datetime, config: SchedulingConfig) -> str:
    row = session.get(ScheduledJobRun, run_id)
    if row is None:
        return "duplicate"
    reclaimable = row.status == "queued" or (
        row.status == "running" and row.lease_until is not None and row.lease_until <= now
    )
    if reclaimable and row.attempts >= config.max_attempts:
        # Every attempt died with its worker: a dead letter, never run again.
        row.status, row.outcome, row.finished_at, row.lease_until = (
            "failed",
            "attempts_exhausted",
            now,
            None,
        )
        SCHEDULED_JOB_RUNS.labels(row.job_kind, "failed").inc()
        return "failed"
    SCHEDULED_JOB_RUNS.labels(row.job_kind, "duplicate").inc()
    return "duplicate"


def _finish(
    engine: Engine,
    ctx: JobContext,
    *,
    started_at: datetime,
    status: str,
    outcome: str | None,
    clock: Clock,
) -> None:
    now = clock.now()
    run = ScheduledJobRun
    values: dict[str, object] = {"status": status, "outcome": outcome, "lease_until": None}
    if status in TERMINAL:
        values["finished_at"] = now
    else:  # back to queued: sent again after redispatch_after (the backoff)
        values["dispatched_at"] = now
    with tenant_transaction(engine, ctx.user_id) as session:
        # Only this attempt's own row: a later attempt (after a lost lease) is left alone.
        session.execute(
            update(run)
            .where(
                run.id == ctx.run_id,
                run.status == "running",
                run.started_at == started_at,
            )
            .values(**values)
        )


# --- Retention and deletion -------------------------------------------------------------------


def prune_runs(session: Session, *, user_id: UUID, before: datetime) -> int:
    """Remove the user's finished runs older than ``before``; schedules are kept."""
    result = session.execute(
        delete(ScheduledJobRun).where(
            ScheduledJobRun.user_id == user_id,
            ScheduledJobRun.finished_at.is_not(None),
            ScheduledJobRun.finished_at < before,
        )
    )
    return int(getattr(result, "rowcount", 0) or 0)


def remove_source_jobs(session: Session, source_id: UUID) -> int:
    """Delete a connection's jobs and their runs (the source's own deletion cascades too)."""
    result = session.execute(delete(ScheduledJob).where(ScheduledJob.source_id == source_id))
    return int(getattr(result, "rowcount", 0) or 0)


def source_job_residue(session: Session, source_id: UUID) -> int:
    """Job and run rows left for a source (E12: 0 after its deletion)."""
    jobs = select(ScheduledJob.id).where(ScheduledJob.source_id == source_id)
    return int(
        (session.scalar(select(func.count()).select_from(jobs.subquery())) or 0)
        + (
            session.scalar(
                select(func.count())
                .select_from(ScheduledJobRun)
                .where(ScheduledJobRun.job_id.in_(jobs))
            )
            or 0
        )
    )


def user_job_residue(session: Session, user_id: UUID) -> int:
    """Job and run rows left for a user (account deletion, MVP 4; E12: 0)."""
    jobs = session.scalar(
        select(func.count()).select_from(ScheduledJob).where(ScheduledJob.user_id == user_id)
    )
    runs = session.scalar(
        select(func.count()).select_from(ScheduledJobRun).where(ScheduledJobRun.user_id == user_id)
    )
    return int((jobs or 0) + (runs or 0))
