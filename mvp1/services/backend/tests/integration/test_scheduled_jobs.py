"""Durable per-user scheduled jobs (MVP3 M3-01; REQ-4.16-04, OTH-08).

* Jobs survive a Redis and worker restart and run once (TC-4.16-03's pattern: the run is in
  PostgreSQL, the message in Redis is a copy, a derived run ID prevents duplicates).
* DST-crossing schedules fire at each user's local time (TC-OTH-03's pattern), driven by the
  simulated clock.
* Two schedulers never claim the same job (``SKIP LOCKED``); only the sync role claims.
* Deletion: jobs cascade from their user and source, runs from their job; residue is zero.
* ``/healthz`` and ``/readyz`` report the scheduler (TC-QUAL-06).

The database is shared with the other integration modules, so every assertion reads this
module's own tenants' rows.
"""

import base64
import dataclasses
import json
from collections.abc import Iterator
from datetime import UTC, datetime, time, timedelta
from typing import Any
from uuid import UUID

import pytest
from celery import Celery
from fastapi.testclient import TestClient
from redis import Redis
from sqlalchemy import Engine, create_engine, select, text, update
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session

from autonoetic.api.app import create_app
from autonoetic.clock import SimulatedClock
from autonoetic.config import Settings
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import ScheduledJob, ScheduledJobRun, User
from autonoetic.scheduling.config import SchedulingConfig, load_config
from autonoetic.scheduling.handlers import default_registry
from autonoetic.scheduling.jobs import (
    Dispatch,
    claim_due,
    ensure_job,
    execute_run,
    remove_source_jobs,
    request_run_now,
    set_schedule,
    source_job_residue,
    user_job_residue,
)
from autonoetic.scheduling.registry import JobContext, JobRegistry
from autonoetic.scheduling.scheduler import JobScheduler
from autonoetic.workers.runtime import MAINTENANCE_QUEUE, send_job_run
from tests.integration.helpers import (
    PASSWORD,
    START,
    Database,
    Tenant,
    make_tenant,
    owner_rows,
)

pytestmark = pytest.mark.integration

CONFIG = load_config()
KARACHI = "Asia/Karachi"  # make_tenant's zone, UTC+5 and no DST
NEW_YORK = "America/New_York"  # DST from 2026-03-08 02:00 local
PER_USER = {"weekly_planning", "daily_check", "nightly_features", "notification_reconcile"}
PER_USER |= {"daily_briefing", "need_detection", "job_runs_prune", "goal_checkins"}
PER_USER |= {
    "snooze_reentry",
    "behaviour_refresh",
    "plan_upkeep",
    "goal_drift",
    "notification_delivery",
    "email_digest",  # M3-14: every user has it; it sends nothing until the digest is turned on
    "connection_expiry",  # R3: warns only from 24 hours before a Testing-mode expiry
}


def utc(*parts: int) -> datetime:
    return datetime(*parts, tzinfo=UTC)


def scheduler(
    database: Database,
    tenants: list[Tenant],
    send: Any,
    config: SchedulingConfig = CONFIG,
    instance: str = "test-host:1",
) -> JobScheduler:
    return JobScheduler(
        engine=database.sync,
        config=config,
        send=send,
        instance=instance,
        user_ids=lambda: [t.user_id for t in tenants],
    )


def only(database: Database, tenant: Tenant, *keep: str, now: datetime) -> None:
    """Disable every job of the tenant except ``keep``, so a test sees one schedule."""
    with tenant_transaction(database.app, tenant.user_id) as session:
        for kind in PER_USER - set(keep):
            set_schedule(session, user_id=tenant.user_id, kind=kind, now=now, enabled=False)


def jobs_of(database: Database, tenant: Tenant) -> dict[str, ScheduledJob]:
    with tenant_transaction(database.app, tenant.user_id) as session:
        return {j.job_kind: j for j in session.scalars(select(ScheduledJob))}


def runs_of(database: Database, tenant: Tenant, kind: str | None = None) -> list[ScheduledJobRun]:
    with tenant_transaction(database.app, tenant.user_id) as session:
        query = select(ScheduledJobRun).order_by(ScheduledJobRun.scheduled_for)
        if kind is not None:
            query = query.where(ScheduledJobRun.job_kind == kind)
        return list(session.scalars(query))


def set_zone(database: Database, tenant: Tenant, zone: str) -> None:
    with tenant_transaction(database.app, tenant.user_id) as session:
        session.execute(update(User).values(timezone=zone))


class Counting:
    """A handler that counts its calls per run (and can fail or die)."""

    def __init__(self, fail: BaseException | None = None) -> None:
        self.calls: list[UUID] = []
        self.fail = fail

    def __call__(self, ctx: JobContext) -> str | None:
        self.calls.append(ctx.run_id)
        if self.fail is not None:
            raise self.fail
        return "done"


def registry_with(kind: str, handler: Counting) -> JobRegistry:
    """The default handlers, with ``handler`` in place of the kind's own (M3-18 registers
    ``daily_briefing``; these tests count runs, not briefings)."""
    default = default_registry()
    registry = JobRegistry()
    for other in sorted(default.kinds() - {kind}):
        found = default.handler(other)
        if found is not None:
            registry.register(other, found)
    registry.register(kind, handler)
    return registry


@pytest.fixture
def tenant(database: Database) -> Tenant:
    return make_tenant(database.app, START, label="jobs")


# --- Provisioning ------------------------------------------------------------------------------


def test_each_active_user_gets_their_jobs_in_their_zone(database: Database, tenant: Tenant) -> None:
    sched = scheduler(database, [tenant], send=lambda d: None)
    assert sched.provision(START) == len(PER_USER)
    jobs = jobs_of(database, tenant)
    assert set(jobs) == PER_USER  # github_reconcile is per connection, created by M3-04
    assert {j.time_zone for j in jobs.values()} == {KARACHI}
    assert {j.config_version for j in jobs.values()} == {"scheduling-v1"}
    # START is Monday 2026-01-05 14:00 in Karachi: the briefing is tomorrow 08:00 local.
    assert jobs["daily_briefing"].next_run_at == utc(2026, 1, 6, 3)
    assert jobs["weekly_planning"].next_run_at == utc(2026, 1, 11, 13)  # Sunday 18:00 local
    assert jobs["notification_reconcile"].next_run_at == START + timedelta(hours=1)
    assert not jobs["daily_check"].enabled and jobs["daily_check"].next_run_at is None
    # Provisioning again changes nothing.
    assert sched.provision(START + timedelta(minutes=15)) == 0


def test_a_zone_change_moves_local_times(database: Database, tenant: Tenant) -> None:
    sched = scheduler(database, [tenant], send=lambda d: None)
    sched.provision(START)
    set_zone(database, tenant, NEW_YORK)
    assert sched.provision(START + timedelta(minutes=15)) == len(PER_USER)  # re-aligned
    jobs = jobs_of(database, tenant)
    assert {j.time_zone for j in jobs.values()} == {NEW_YORK}
    # 04:15 EST on 5 January: the briefing is at 08:00 EST the same day.
    assert jobs["daily_briefing"].next_run_at == utc(2026, 1, 5, 13)


def test_a_zone_change_through_the_profile_moves_local_times_at_once(
    database: Database, tenant: Tenant
) -> None:
    scheduler(database, [tenant], send=lambda d: None).provision(START)
    app = create_app(Settings(environment="test"), engine=database.app, clock=SimulatedClock(START))
    with TestClient(app) as client:
        login = client.post(
            "/api/v1/auth/login", json={"email": tenant.email, "password": PASSWORD}
        )
        assert login.status_code == 204
        response = client.patch("/api/v1/profile", json={"timezone": NEW_YORK})
        assert response.status_code == 200, response.text
    jobs = jobs_of(database, tenant)
    assert {j.time_zone for j in jobs.values()} == {NEW_YORK}  # no wait for provisioning
    assert jobs["daily_briefing"].next_run_at == utc(2026, 1, 5, 13)  # 08:00 EST
    assert jobs["weekly_planning"].next_run_at == utc(2026, 1, 11, 23)  # Sunday 18:00 EST


def test_set_schedule_and_a_manual_run(database: Database, tenant: Tenant) -> None:
    sched = scheduler(database, [tenant], send=lambda d: None)
    sched.provision(START)
    with tenant_transaction(database.app, tenant.user_id) as session:
        job = set_schedule(
            session, user_id=tenant.user_id, kind="daily_briefing", now=START, local_time=time(7)
        )
        assert job.next_run_at == utc(2026, 1, 6, 2)
        job = set_schedule(
            session, user_id=tenant.user_id, kind="daily_check", now=START, enabled=True
        )
        assert job.next_run_at == utc(2026, 1, 6, 2, 30)
        run_id = request_run_now(
            session, CONFIG, user_id=tenant.user_id, kind="weekly_planning", now=START
        )
        again = request_run_now(
            session, CONFIG, user_id=tenant.user_id, kind="weekly_planning", now=START
        )
    assert again == run_id  # "Plan my week" pressed twice at once: one run
    sent: list[Dispatch] = []
    sched.send = sent.append
    result = sched.tick(START + timedelta(seconds=5))
    assert [d.run_id for d in result.sent if d.user_id == tenant.user_id] == [run_id]
    (manual,) = runs_of(database, tenant, "weekly_planning")
    assert (manual.trigger, manual.status) == ("manual", "queued")
    # The weekly schedule itself is unchanged.
    assert jobs_of(database, tenant)["weekly_planning"].next_run_at == utc(2026, 1, 11, 13)


# --- Run once through Redis and worker restarts (TC-4.16-03 pattern) ---------------------------


def _messages(redis: Redis, queue: str) -> list[tuple[str, str]]:
    """The (user_id, run_id) of each Celery message waiting in ``queue``."""
    out = []
    for raw in redis.lrange(queue, 0, -1):
        message = json.loads(raw)
        args = json.loads(base64.b64decode(message["body"]))[0]
        out.append((args[0], args[1]))
    return out


@pytest.fixture
def broker(redis_url: str) -> Iterator[tuple[Celery, Redis]]:
    app = Celery("m3-01-test", broker=redis_url)
    redis = Redis.from_url(redis_url)
    redis.delete(MAINTENANCE_QUEUE)
    try:
        yield app, redis
    finally:
        redis.delete(MAINTENANCE_QUEUE)
        redis.close()


def test_a_job_survives_redis_and_worker_restarts_and_runs_once(
    database: Database, tenant: Tenant, broker: tuple[Celery, Redis]
) -> None:
    app, redis = broker
    send = send_job_run(app.send_task)
    sched = scheduler(database, [tenant], send=send)
    sched.provision(START)
    only(database, tenant, "daily_briefing", now=START)
    due = utc(2026, 1, 6, 3)  # 08:00 in Karachi
    clock = SimulatedClock(due + timedelta(seconds=20))

    result = sched.tick(clock.now())
    mine = [c for c in result.claimed if c.user_id == tenant.user_id]
    assert [(c.job_kind, c.status, c.scheduled_for) for c in mine] == [
        ("daily_briefing", "queued", due)
    ]
    run_id = str(mine[0].run_id)
    assert (str(tenant.user_id), run_id) in _messages(redis, MAINTENANCE_QUEUE)

    # Redis restarts and loses the queue; the worker was down and took nothing.
    redis.delete(MAINTENANCE_QUEUE)
    # The scheduler restarts too: a new process, nothing in memory.
    sched = scheduler(database, [tenant], send=send, instance="test-host:2")
    clock.advance(timedelta(minutes=1))
    result = sched.tick(clock.now())
    assert not [c for c in result.claimed if c.user_id == tenant.user_id]  # already advanced
    assert not [d for d in result.sent if d.user_id == tenant.user_id]  # within redispatch
    # After redispatch_after the run, still queued in PostgreSQL, is sent again.
    clock.advance(CONFIG.redispatch_after)
    sched.tick(clock.now())
    assert _messages(redis, MAINTENANCE_QUEUE).count((str(tenant.user_id), run_id)) == 1

    # The worker is back: it runs the message, and a redelivered copy does nothing.
    handler = Counting()
    registry = registry_with("daily_briefing", handler)
    (delivered,) = [m for m in _messages(redis, MAINTENANCE_QUEUE) if m[1] == run_id]
    outcomes = [
        execute_run(
            database.sync,
            registry,
            clock,
            CONFIG,
            user_id=UUID(delivered[0]),
            run_id=UUID(delivered[1]),
        )
        for _ in range(2)
    ]
    assert outcomes == ["succeeded", "duplicate"]
    assert handler.calls == [UUID(run_id)]
    (run,) = runs_of(database, tenant, "daily_briefing")
    assert (run.status, run.attempts, run.outcome) == ("succeeded", 1, "done")

    # Later rounds send nothing more for it; the next run is tomorrow's.
    clock.advance(CONFIG.redispatch_after * 3)
    result = sched.tick(clock.now())
    assert not [d for d in result.sent if d.user_id == tenant.user_id]
    assert jobs_of(database, tenant)["daily_briefing"].next_run_at == due + timedelta(days=1)


def test_a_worker_that_dies_mid_run_leaves_it_to_run_again_after_its_lease(
    database: Database, tenant: Tenant
) -> None:
    sent: list[Dispatch] = []
    sched = scheduler(database, [tenant], send=sent.append)
    sched.provision(START)
    only(database, tenant, "daily_briefing", now=START)
    clock = SimulatedClock(utc(2026, 1, 6, 3, 0, 30))
    sched.tick(clock.now())
    (dispatch,) = [d for d in sent if d.user_id == tenant.user_id]

    dying = Counting(fail=SystemExit(1))  # the worker process is killed mid-run
    with pytest.raises(SystemExit):
        execute_run(
            database.sync,
            registry_with("daily_briefing", dying),
            clock,
            CONFIG,
            user_id=tenant.user_id,
            run_id=dispatch.run_id,
        )
    (run,) = runs_of(database, tenant, "daily_briefing")
    assert (run.status, run.attempts) == ("running", 1)

    healthy = Counting()
    registry = registry_with("daily_briefing", healthy)
    # A copy delivered while the lease holds does not start a second attempt.
    assert (
        execute_run(
            database.sync, registry, clock, CONFIG, user_id=tenant.user_id, run_id=dispatch.run_id
        )
        == "duplicate"
    )
    sent.clear()
    clock.advance(CONFIG.claim_interval)
    sched.tick(clock.now())
    assert not [d for d in sent if d.user_id == tenant.user_id]  # the lease still holds
    clock.advance(CONFIG.lease)
    sched.tick(clock.now())
    assert [d.run_id for d in sent if d.user_id == tenant.user_id] == [dispatch.run_id]
    assert (
        execute_run(
            database.sync, registry, clock, CONFIG, user_id=tenant.user_id, run_id=dispatch.run_id
        )
        == "succeeded"
    )
    (run,) = runs_of(database, tenant, "daily_briefing")
    assert (run.status, run.attempts) == ("succeeded", 2)
    assert healthy.calls == [dispatch.run_id]


def test_a_failing_handler_is_retried_from_postgres_then_dead_lettered(
    database: Database, tenant: Tenant
) -> None:
    config = dataclasses.replace(CONFIG, max_attempts=2)
    sent: list[Dispatch] = []
    sched = scheduler(database, [tenant], send=sent.append, config=config)
    sched.provision(START)
    only(database, tenant, "daily_briefing", now=START)
    clock = SimulatedClock(utc(2026, 1, 6, 3, 0, 30))
    failing = Counting(fail=RuntimeError("provider down"))
    registry = registry_with("daily_briefing", failing)
    statuses = []
    for _ in range(3):
        sched.tick(clock.now())
        for d in [d for d in sent if d.user_id == tenant.user_id]:
            statuses.append(
                execute_run(
                    database.sync, registry, clock, config, user_id=d.user_id, run_id=d.run_id
                )
            )
        sent.clear()
        clock.advance(config.redispatch_after)
    assert statuses == ["queued", "failed"]
    (run,) = runs_of(database, tenant, "daily_briefing")
    assert (run.status, run.attempts, run.outcome) == ("failed", 2, "RuntimeError")


def test_a_kind_without_a_handler_is_recorded_skipped(database: Database, tenant: Tenant) -> None:
    sent: list[Dispatch] = []
    sched = scheduler(database, [tenant], send=sent.append)
    sched.provision(START)
    only(database, tenant, "notification_reconcile", now=START)
    clock = SimulatedClock(START + timedelta(hours=1, seconds=1))
    sched.tick(clock.now())
    (d,) = [d for d in sent if d.user_id == tenant.user_id]
    registry = JobRegistry()  # a kind whose owner has not registered its handler
    assert execute_run(
        database.sync, registry, clock, CONFIG, user_id=d.user_id, run_id=d.run_id
    ) == ("skipped")
    (run,) = runs_of(database, tenant, "notification_reconcile")
    assert (run.status, run.outcome) == ("skipped", "no_handler")


def test_a_run_found_past_its_grace_is_missed_not_run(database: Database, tenant: Tenant) -> None:
    sent: list[Dispatch] = []
    sched = scheduler(database, [tenant], send=sent.append)
    sched.provision(START)
    only(database, tenant, "daily_briefing", "notification_reconcile", now=START)
    # The scheduler was down from before 08:00 until 11:30: a briefing that late is not sent,
    # but the hourly reconciliation runs once and keeps its slots.
    result = sched.tick(utc(2026, 1, 6, 6, 30))
    mine = {c.job_kind: c.status for c in result.claimed if c.user_id == tenant.user_id}
    assert mine == {"daily_briefing": "missed", "notification_reconcile": "queued"}
    send_until_mine(sched, tenant, utc(2026, 1, 6, 6, 30), sent)
    assert [d.job_kind for d in sent if d.user_id == tenant.user_id] == ["notification_reconcile"]
    jobs = jobs_of(database, tenant)
    assert jobs["daily_briefing"].next_run_at == utc(2026, 1, 7, 3)
    assert jobs["notification_reconcile"].next_run_at == utc(2026, 1, 6, 7)
    (missed,) = runs_of(database, tenant, "daily_briefing")
    assert (missed.status, missed.outcome) == ("missed", "late")


def claim_until_mine(sched: JobScheduler, tenant: Tenant, now: datetime) -> None:
    """Scheduler rounds at `now` until this tenant's due run is sent. Claims and sends are
    oldest first and capped per round, and the database is shared with the other test
    modules: their users' older due jobs (M3-13's notification_delivery among them) can fill
    the first rounds, as a backlog would in production until it is worked off."""
    for _ in range(20):
        sched.last_claim = None  # claim in this round, not one claim interval later
        result = sched.tick(now)
        if any(d.user_id == tenant.user_id for d in result.sent):
            return
        if len(result.claimed) < CONFIG.claim_limit and len(result.sent) < CONFIG.dispatch_limit:
            return


def send_until_mine(
    sched: JobScheduler, tenant: Tenant, now: datetime, sent: list[Dispatch]
) -> None:
    """Scheduler rounds at ``now`` until this tenant's queued run is sent. Sends are oldest
    first and capped per round, so other modules' users' due runs in the shared database can
    fill the round that claimed it (M3-26: with v1 the default they have more)."""
    for _ in range(20):
        if any(d.user_id == tenant.user_id for d in sent):
            return
        sched.last_claim = None
        if not sched.tick(now).sent:
            return


def test_the_prune_job_removes_old_finished_runs(database: Database, tenant: Tenant) -> None:
    sent: list[Dispatch] = []
    sched = scheduler(database, [tenant], send=sent.append)
    sched.provision(START)
    only(database, tenant, "notification_reconcile", "job_runs_prune", now=START)
    clock = SimulatedClock(START + timedelta(hours=1, seconds=1))
    claim_until_mine(sched, tenant, clock.now())
    for d in [d for d in sent if d.user_id == tenant.user_id]:
        execute_run(
            database.sync, default_registry(), clock, CONFIG, user_id=d.user_id, run_id=d.run_id
        )
    assert [(r.status, r.outcome) for r in runs_of(database, tenant)] == [
        ("succeeded", "unknown_0.archived_0.expired_0.overdue_0")  # M3-13's reconciliation
    ]
    # 31 days later the prune runs at 04:00 local and removes that run, not its own.
    sent.clear()
    with tenant_transaction(database.app, tenant.user_id) as session:
        set_schedule(
            session,
            user_id=tenant.user_id,
            kind="notification_reconcile",
            now=clock.now(),
            enabled=False,
        )
    clock.set(utc(2026, 2, 6, 23, 0, 5))  # 04:00 on 7 February in Karachi
    claim_until_mine(sched, tenant, clock.now())
    (d,) = [d for d in sent if d.user_id == tenant.user_id]
    assert d.job_kind == "job_runs_prune"
    assert execute_run(
        database.sync, default_registry(), clock, CONFIG, user_id=d.user_id, run_id=d.run_id
    ) == ("succeeded")
    (left,) = runs_of(database, tenant)
    assert (left.job_kind, left.outcome) == ("job_runs_prune", "pruned:1")


# --- Claims: SKIP LOCKED, roles, connections ----------------------------------------------------


def test_two_schedulers_never_claim_the_same_job(database: Database, tenant: Tenant) -> None:
    scheduler(database, [tenant], send=lambda d: None).provision(START)
    only(database, tenant, "daily_briefing", now=START)
    now = utc(2026, 1, 6, 3, 0, 10)
    first = Session(database.sync)
    try:
        locked = first.execute(
            text("SELECT job_id, user_id FROM claim_due_jobs(:now, 1000)"), {"now": now}
        ).all()
        assert tenant.user_id in {r.user_id for r in locked}
        # A second scheduler at the same moment skips the locked rows.
        second = claim_due(database.sync, CONFIG, now=now)
        assert tenant.user_id not in {c.user_id for c in second}
    finally:
        first.rollback()  # the first scheduler dies before committing
        first.close()
    claimed = claim_due(database.sync, CONFIG, now=now)
    assert [c.job_kind for c in claimed if c.user_id == tenant.user_id] == ["daily_briefing"]
    again = claim_due(database.sync, CONFIG, now=now)
    assert not [c for c in again if c.user_id == tenant.user_id]
    assert len(runs_of(database, tenant, "daily_briefing")) == 1


def test_only_the_sync_role_claims_jobs(database: Database) -> None:
    for sql in (
        "SELECT * FROM claim_due_jobs(now(), 1)",
        "SELECT * FROM claim_job_dispatches(now(), interval '5 minutes', 1)",
    ):
        with pytest.raises(ProgrammingError, match="permission denied"):
            with Session(database.app) as session, session.begin():
                session.execute(text(sql)).all()
    with pytest.raises(ProgrammingError, match="permission denied"):
        with Session(database.app) as session, session.begin():
            session.execute(text("SELECT * FROM scheduler_heartbeats")).all()


def test_a_disconnected_sources_job_waits_until_it_is_connected(
    database: Database, tenant: Tenant
) -> None:
    with tenant_transaction(database.app, tenant.user_id) as session:
        ensure_job(
            session,
            CONFIG,
            user_id=tenant.user_id,
            kind="github_reconcile",
            time_zone=KARACHI,
            now=START,
            key=str(tenant.source_id),
            source_id=tenant.source_id,
        )
        session.execute(
            text("UPDATE sources SET connection_status = 'disconnected' WHERE id = :s"),
            {"s": tenant.source_id},
        )
    later = START + timedelta(hours=7)
    assert not [
        c for c in claim_due(database.sync, CONFIG, now=later) if c.user_id == tenant.user_id
    ]
    with tenant_transaction(database.app, tenant.user_id) as session:
        session.execute(
            text("UPDATE sources SET connection_status = 'connected' WHERE id = :s"),
            {"s": tenant.source_id},
        )
    claimed = [
        c for c in claim_due(database.sync, CONFIG, now=later) if c.user_id == tenant.user_id
    ]
    assert [c.job_kind for c in claimed] == ["github_reconcile"]  # once, on reconnection
    assert jobs_of(database, tenant)["github_reconcile"].next_run_at == START + timedelta(hours=12)


# --- DST-crossing schedules (TC-OTH-03 pattern) -------------------------------------------------


def test_dst_crossing_schedules_fire_at_local_time_for_two_zones(database: Database) -> None:
    ny = make_tenant(database.app, START, label="ny")
    khi = make_tenant(database.app, START, label="khi")
    set_zone(database, ny, NEW_YORK)
    sent: list[Dispatch] = []
    sched = scheduler(database, [ny, khi], send=sent.append)
    clock = SimulatedClock(utc(2026, 3, 6, 18))  # Friday; New York changes on Sunday 8 March
    sched.provision(clock.now())
    for t in (ny, khi):
        only(database, t, "daily_briefing", "weekly_planning", now=clock.now())

    # Expected fire times in UTC: 08:00 local daily, Sunday 18:00 local weekly.
    expected = {
        (ny.user_id, "daily_briefing"): [
            utc(2026, 3, 7, 13),
            utc(2026, 3, 8, 12),
            utc(2026, 3, 9, 12),
        ],
        (khi.user_id, "daily_briefing"): [
            utc(2026, 3, 7, 3),
            utc(2026, 3, 8, 3),
            utc(2026, 3, 9, 3),
        ],
        (ny.user_id, "weekly_planning"): [utc(2026, 3, 8, 22)],
        (khi.user_id, "weekly_planning"): [utc(2026, 3, 8, 13)],
    }
    moments = sorted({m for times in expected.values() for m in times})
    fired: dict[tuple[UUID, str], list[datetime]] = {}
    for moment in moments:
        # A minute before: nothing of these users is due (a fixed-offset bug would fire here
        # or an hour late).
        clock.set(moment - timedelta(minutes=1))
        early = sched.tick(clock.now())
        assert not [c for c in early.claimed if c.user_id in (ny.user_id, khi.user_id)]
        clock.set(moment + timedelta(seconds=30))
        for c in sched.tick(clock.now()).claimed:
            if c.user_id in (ny.user_id, khi.user_id):
                assert c.status == "queued"
                fired.setdefault((c.user_id, c.job_kind), []).append(c.scheduled_for)
    assert fired == expected


# --- Deletion ----------------------------------------------------------------------------------


def test_jobs_and_runs_are_in_the_deletion_cascade(database: Database, tenant: Tenant) -> None:
    rows = owner_rows(
        database,
        "SELECT conrelid::regclass::text AS child, confrelid::regclass::text AS parent,"
        " confdeltype FROM pg_constraint WHERE contype = 'f'"
        " AND conrelid::regclass::text IN ('scheduled_jobs', 'scheduled_job_runs')",
    )
    assert {(r.child, r.parent, r.confdeltype) for r in rows} == {
        ("scheduled_jobs", "users", "c"),
        ("scheduled_jobs", "sources", "c"),
        ("scheduled_job_runs", "scheduled_jobs", "c"),
    }
    sched = scheduler(database, [tenant], send=lambda d: None)
    sched.provision(START)
    with tenant_transaction(database.app, tenant.user_id) as session:
        ensure_job(
            session,
            CONFIG,
            user_id=tenant.user_id,
            kind="github_reconcile",
            time_zone=KARACHI,
            now=START,
            key=str(tenant.source_id),
            source_id=tenant.source_id,
        )
        request_run_now(
            session,
            CONFIG,
            user_id=tenant.user_id,
            kind="github_reconcile",
            key=str(tenant.source_id),
            now=START,
        )
        assert source_job_residue(session, tenant.source_id) == 2
        assert remove_source_jobs(session, tenant.source_id) == 1
        assert source_job_residue(session, tenant.source_id) == 0
        request_run_now(session, CONFIG, user_id=tenant.user_id, kind="daily_briefing", now=START)
        # Jobs and runs both count: account deletion (MVP 4) checks this is 0 afterwards.
        assert user_job_residue(session, tenant.user_id) == len(PER_USER) + 1


# --- /healthz and /readyz (TC-QUAL-06) ----------------------------------------------------------


@pytest.fixture
def health_client(database: Database) -> Iterator[tuple[TestClient, SimulatedClock]]:
    with database.owner.begin() as conn:
        conn.execute(text("DELETE FROM scheduler_heartbeats"))
    clock = SimulatedClock(START)  # no job of any module is due this early
    app = create_app(Settings(environment="test"), engine=database.app, clock=clock)
    app.state.redis_ping = lambda: True
    with TestClient(app) as client:
        yield client, clock
    with database.owner.begin() as conn:
        conn.execute(text("DELETE FROM scheduler_heartbeats"))


def test_healthz_is_liveness_only(health_client: tuple[TestClient, SimulatedClock]) -> None:
    client, _ = health_client
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert "/healthz" not in client.get("/openapi.json").json()["paths"]


def test_readyz_reports_the_scheduler(
    database: Database, health_client: tuple[TestClient, SimulatedClock]
) -> None:
    client, clock = health_client
    body = client.get("/readyz").json()
    assert body["status"] == "ok"
    assert body["components"]["database"]["status"] == "ok"
    assert body["components"]["scheduler"]["status"] == "not_running"

    sched = scheduler(database, [], send=lambda d: None, instance="health-host:7")
    sched.tick(clock.now())
    body = client.get("/readyz").json()
    scheduler_part = body["components"]["scheduler"]
    assert (body["status"], scheduler_part["status"]) == ("ok", "ok")
    assert scheduler_part["detail"]["instances"] == 1
    assert scheduler_part["detail"]["config_version"] == "scheduling-v1"

    # Killed without stopping: the heartbeat goes stale and readiness is degraded, not down.
    clock.advance(CONFIG.heartbeat_stale + timedelta(seconds=1))
    response = client.get("/readyz")
    assert response.status_code == 200
    assert response.json()["status"] == "degraded"
    assert response.json()["components"]["scheduler"]["status"] == "stale"

    # Back, then stopped cleanly: no heartbeat, nothing degraded.
    sched.tick(clock.now())
    assert client.get("/readyz").json()["status"] == "ok"
    sched.stop()
    assert client.get("/readyz").json()["components"]["scheduler"]["status"] == "not_running"


def test_readyz_is_degraded_without_redis_and_unavailable_without_the_database(
    database: Database, health_client: tuple[TestClient, SimulatedClock]
) -> None:
    client, _ = health_client
    client.app.state.redis_ping = lambda: False
    body = client.get("/readyz").json()
    assert (body["status"], body["components"]["redis"]["status"]) == ("degraded", "unavailable")

    broken: Engine = create_engine("postgresql+psycopg://nobody:nothing@127.0.0.1:1/none")
    app = create_app(Settings(environment="test"), engine=broken, clock=SimulatedClock(START))
    app.state.redis_ping = lambda: True
    with TestClient(app) as down:
        response = down.get("/readyz")
    assert response.status_code == 503
    assert response.json()["status"] == "unavailable"
    assert down.get("/healthz").status_code == 200
