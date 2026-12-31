# ruff: noqa: F811 - the fixtures imported from test_memory are parameters here
"""MVP3 M3-13 done-when, on Notification service v1 (timing engine and generator v1):

* TC-4.16-02: in Balanced mode a 4th interruption in a day and a second same-topic item within
  24 hours become feed items, an 11th insight is suppressed; an interruption due in quiet hours
  is rescheduled to their end and delivered from the schedule.
* TC-4.16-03: a scheduled notification is delivered once from the durable PostgreSQL schedule
  with Redis and the workers down (the scheduler runs the delivery itself), and once when
  Redis and the workers restart and the run is sent again; its ID is derived and stable.
* TC-4.16-04: completing the goal behind a pending notification cancels it with
  ``STATE_CHANGED``, as do a completed task, a cancelled event, a disconnected source and a new
  fact version; a sent item never delivered becomes ``unknown`` at the hourly reconciliation;
  feed items archive after 14 days.
* TC-PERF-05 on the simulated clock: trigger to feed within 5 minutes (normal) and 1 minute
  (time-critical); and on a real local run (``AUTONOETIC_PERF_REAL=1``): the relay, the
  worker's dispatch and the scheduler's loop on a clock that moves with the wall clock.

Times: the tenant is in Asia/Karachi (UTC+5) and the clock starts on Monday 5 January 2026,
09:00 UTC (14:00 local). The proposal's deadline is Thursday 8 January, 17:00 local.
"""

import dataclasses
import os
import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import pytest
from autonoetic_contracts.events import EventEnvelope, NotificationCancelledPayload
from autonoetic_contracts.notifications import NotificationChannel, notification_id_for
from celery import Celery
from redis import Redis
from sqlalchemy import text

from autonoetic.config import Settings
from autonoetic.db.engine import tenant_transaction
from autonoetic.ingestion.service import upload_document
from autonoetic.notifications.delivery import run_delivery
from autonoetic.notifications.schedule import cancel_for_subjects, reconcile
from autonoetic.projections.relay import relay_once
from autonoetic.scheduling.config import load_config as schedules
from autonoetic.scheduling.handlers import default_registry
from autonoetic.scheduling.jobs import ClaimedRun, Dispatch, claim_due, execute_run
from autonoetic.scheduling.scheduler import JobScheduler
from autonoetic.suggestions.detector import V0
from autonoetic.workers.dispatch import dispatch
from autonoetic.workers.runtime import (
    MAINTENANCE_QUEUE,
    notification_registry,
    run_inline,
    send_job_run,
)
from tests.integration.helpers import Tenant, owner_rows
from tests.integration.test_memory import (  # noqa: F401 - fixtures
    Script,
    pipe,
    script,
    tenant,
)
from tests.integration.test_pipeline import Pipeline
from tests.integration.test_scheduled_jobs import _messages, only
from tests.integration.test_suggestion_generator import FULL, _scheduled
from tests.integration.test_suggestions import (
    PROPOSAL,
    add_event,
    proposal_draft,
    sign_in,
    with_proposal,
)

pytestmark = pytest.mark.integration

CONFIG = schedules()
IN_APP = NotificationChannel.IN_APP
SLOT = datetime(2026, 1, 6, 2, 0, tzinfo=UTC)  # Tuesday 07:00 local, the end of quiet hours
V1 = {"timing_engine": "v1", "suggestion_generator": "v1"}


def scheduled(pipe: Pipeline, tenant: Tenant) -> list[dict[str, Any]]:
    rows = owner_rows(
        pipe.db,
        "SELECT notification_id, suggestion_id, status, cancel_reason, failed_gate, interrupt,"
        " critical, scheduled_for, topic_key, subject_ids, row_version, cancelled_at"
        " FROM scheduled_notifications"
        " WHERE user_id = :u ORDER BY created_at, notification_id",
        u=tenant.user_id,
    )
    return [r._asdict() for r in rows]


def feed(pipe: Pipeline, tenant: Tenant) -> list[dict[str, Any]]:
    rows = owner_rows(
        pipe.db,
        "SELECT id, suggestion_id, topic_key, interrupt, scheduled_for, created_at, delivered_at,"
        " reason_codes, archived_at, status FROM notifications WHERE user_id = :u"
        " AND kind = 'suggestion' AND suggestion_id IS NOT NULL ORDER BY created_at, id",
        u=tenant.user_id,
    )
    return [r._asdict() for r in rows]


def receipts(pipe: Pipeline, nid: UUID) -> list[str]:
    return [
        str(r[0])
        for r in owner_rows(
            pipe.db,
            "SELECT status FROM delivery_receipts WHERE notification_id = :n ORDER BY at,"
            " array_position(ARRAY['queued', 'sent', 'delivered', 'opened', 'acted', 'cancelled',"
            " 'failed', 'unknown'], status)",
            n=nid,
        )
    ]


def events(pipe: Pipeline, tenant: Tenant, event_type: str) -> int:
    [(n,)] = owner_rows(
        pipe.db,
        "SELECT count(*) FROM outbox_events WHERE user_id = :u AND event_type = :t",
        u=tenant.user_id,
        t=event_type,
    )
    return int(n)


def next_delivery(pipe: Pipeline, tenant: Tenant) -> datetime:
    [(at,)] = owner_rows(
        pipe.db,
        "SELECT next_run_at FROM scheduled_jobs"
        " WHERE user_id = :u AND job_kind = 'notification_delivery'",
        u=tenant.user_id,
    )
    return at  # type: ignore[no-any-return]


def tick(pipe: Pipeline, tenant: Tenant) -> list[tuple[str, str]]:
    """One claim round of M3-01's scheduler for this tenant, each run executed as the
    maintenance worker would: (kind, outcome)."""
    registry = default_registry(V0, "v1", "v1")
    out = []
    for _ in range(20):  # claims are oldest first and capped: other tests' jobs may come first
        batch = claim_due(pipe.db.sync, CONFIG, now=pipe.clock.now())
        mine = [c for c in batch if c.user_id == tenant.user_id]
        if mine or len(batch) < CONFIG.claim_limit:
            break
    for claimed in mine:
        status = execute_run(
            pipe.db.sync,
            registry,
            pipe.clock,
            CONFIG,
            user_id=claimed.user_id,
            run_id=claimed.run_id,
        )
        assert status == "succeeded", status
        [(outcome,)] = owner_rows(
            pipe.db, "SELECT outcome FROM scheduled_job_runs WHERE id = :r", r=claimed.run_id
        )
        out.append((claimed.job_kind, str(outcome)))
    return out


def seed_interruptions(pipe: Pipeline, tenant: Tenant, topics: list[str], at: datetime) -> None:
    """Interruptions already delivered (feed items with no suggestion of their own)."""
    with pipe.db.owner.begin() as conn:
        for topic in topics:
            conn.execute(
                text(
                    "INSERT INTO notifications (id, user_id, kind, need_type, topic_key, title,"
                    " body, channel, status, created_at, interrupt, scheduled_for)"
                    " VALUES (gen_random_uuid(), :u, 'suggestion', 'deadline_at_risk', :t,"
                    " 'Earlier', 'Earlier', 'in_app', 'read', :at, true, :at)"
                ),
                {"u": tenant.user_id, "t": topic, "at": at},
            )


def seed_insights(pipe: Pipeline, tenant: Tenant, count: int, at: datetime) -> None:
    """Suggestions already delivered today (test_suggestions' daily-cap seed)."""
    with tenant_transaction(pipe.db.app, tenant.user_id) as session:
        for i in range(count):
            session.execute(
                text(
                    "INSERT INTO suggestions (id, user_id, auth_session_id, rule, topic_key,"
                    " state_hash, title, body, why_now, score, components, status, due_at,"
                    " delivered_at, updated_at) VALUES (gen_random_uuid(), :u, gen_random_uuid(),"
                    " 'deadline_at_risk', :t, 'sha256:x', 'Earlier', 'Earlier', 'Earlier', 0.7,"
                    " '{}'::jsonb, 'accepted', :d, :n, :n)"
                ),
                {"u": tenant.user_id, "t": f"other:{i}", "d": at + timedelta(days=1), "n": at},
            )


# --- TC-4.16-02 ---------------------------------------------------------------------------------


def test_tc_4_16_02_quiet_hours_reschedule_to_their_end_and_the_schedule_delivers(
    pipe: Pipeline, tenant: Tenant, script: Script
) -> None:
    at = _scheduled(pipe, tenant, script)
    assert at == SLOT
    [row] = scheduled(pipe, tenant)
    assert (row["status"], row["interrupt"], row["scheduled_for"]) == ("pending", True, SLOT)
    assert row["notification_id"] == notification_id_for(row["suggestion_id"], IN_APP, SLOT)
    assert receipts(pipe, row["notification_id"]) == ["queued"]
    assert events(pipe, tenant, "notification.scheduled") == 1
    assert row["subject_ids"]  # the fact and the source it rests on
    # The delivery job runs by the slot at the latest (its hourly sweep comes first here).
    assert next_delivery(pipe, tenant) <= SLOT
    assert feed(pipe, tenant) == []

    # A sweep inside quiet hours delivers nothing; the next run is the slot itself.
    pipe.clock.set(SLOT - timedelta(minutes=1))
    assert tick(pipe, tenant) == [("notification_delivery", "delivered_0.interrupts_0")]
    assert feed(pipe, tenant) == [] and next_delivery(pipe, tenant) == SLOT
    [kept] = scheduled(pipe, tenant)
    assert (kept["notification_id"], kept["status"]) == (row["notification_id"], "pending")
    pipe.clock.set(SLOT + timedelta(seconds=30))  # the next claim round
    [(kind, outcome)] = tick(pipe, tenant)
    assert kind == "notification_delivery" and outcome.startswith("delivered_1.")
    [item] = feed(pipe, tenant)
    # The feed item is the scheduled one: its suggestion, its ID, its time.
    assert item["suggestion_id"] == row["suggestion_id"]
    assert item["id"] == row["notification_id"]
    assert item["scheduled_for"] == SLOT and "SCHEDULED" in item["reason_codes"]
    assert item["created_at"] - SLOT <= timedelta(minutes=1)
    [after] = scheduled(pipe, tenant)
    assert after["status"] == "sent"
    assert receipts(pipe, row["notification_id"]) == ["queued", "sent"]

    # Listing the feed is its delivery to the client: ``delivered`` once.
    with sign_in(pipe, tenant, **FULL) as client:
        listed = client.get("/api/v1/notifications").json()
        assert [n["id"] for n in listed["items"]] == [str(row["notification_id"])]
        assert listed["items"][0]["interrupt"] == item["interrupt"]
        client.get("/api/v1/notifications")
    assert receipts(pipe, row["notification_id"]) == ["queued", "sent", "delivered"]


def test_tc_4_16_02_a_fourth_interruption_in_a_balanced_day_is_a_feed_item(
    pipe: Pipeline, tenant: Tenant, script: Script
) -> None:
    _scheduled(pipe, tenant, script)
    seed_interruptions(pipe, tenant, ["a", "b", "c"], SLOT - timedelta(hours=1))
    pipe.clock.set(SLOT + timedelta(seconds=30))
    [(_, outcome)] = tick(pipe, tenant)
    assert outcome == "delivered_1.interrupts_0"
    [item] = feed(pipe, tenant)
    assert not item["interrupt"]
    [(decision, reason)] = owner_rows(
        pipe.db,
        "SELECT decision, reason FROM timing_decisions WHERE suggestion_id = :s",
        s=item["suggestion_id"],
    )
    # The Timing Engine already counts the day's interruptions (its budget, M3-12).
    assert (decision, reason) == ("in_app_only", "BUDGET_EXHAUSTED")


def test_tc_4_16_02_a_second_same_topic_interruption_within_24_hours_is_a_feed_item(
    pipe: Pipeline, tenant: Tenant, script: Script
) -> None:
    _scheduled(pipe, tenant, script)
    [row] = scheduled(pipe, tenant)
    seed_interruptions(pipe, tenant, [row["topic_key"]], SLOT - timedelta(hours=20))
    pipe.clock.set(SLOT + timedelta(seconds=30))
    [(_, outcome)] = tick(pipe, tenant)
    assert outcome == "delivered_1.interrupts_0"
    [item] = feed(pipe, tenant)
    assert not item["interrupt"] and "SAME_TOPIC_WITHIN_24H" in item["reason_codes"]


def test_tc_4_16_02_an_eleventh_insight_is_suppressed_and_its_schedule_cancelled(
    pipe: Pipeline, tenant: Tenant, script: Script
) -> None:
    _scheduled(pipe, tenant, script)
    seed_insights(pipe, tenant, 10, SLOT - timedelta(hours=2))
    pipe.clock.set(SLOT + timedelta(seconds=30))
    [(_, outcome)] = tick(pipe, tenant)
    assert outcome == "delivered_0.interrupts_0"
    assert feed(pipe, tenant) == []
    [row] = scheduled(pipe, tenant)
    assert (row["status"], row["cancel_reason"], row["failed_gate"]) == (
        "cancelled",
        "GATE_BUDGET",
        "BUDGET",
    )
    assert receipts(pipe, row["notification_id"]) == ["queued", "cancelled"]
    # Nothing left pending: the job goes back to its hourly sweep.
    assert next_delivery(pipe, tenant) > pipe.clock.now() + timedelta(minutes=30)


# --- TC-4.16-03 ---------------------------------------------------------------------------------


@pytest.fixture
def dead_broker() -> Celery:
    """A broker that is down: nothing listens on the port, and sends fail at once."""
    app = Celery("m3-13-redis-down", broker="redis://127.0.0.1:1/0")
    app.conf.broker_connection_retry = False
    app.conf.broker_connection_max_retries = 0
    app.conf.broker_connection_timeout = 1
    app.conf.task_publish_retry = False
    return app


@pytest.fixture
def live_broker(redis_url: str) -> Iterator[tuple[Celery, Redis]]:
    app = Celery("m3-13-test", broker=redis_url)
    redis = Redis.from_url(redis_url)
    redis.delete(MAINTENANCE_QUEUE)
    try:
        yield app, redis
    finally:
        redis.delete(MAINTENANCE_QUEUE)
        redis.close()


def _scheduler(pipe: Pipeline, tenant: Tenant, send_task: Any, instance: str) -> JobScheduler:
    """M3-01's scheduler with the production send. The database is shared by every test module,
    so other tests' users have due jobs too: theirs are left alone, as another scheduler's."""
    settings = Settings(environment="test", **V1)
    inline = run_inline(pipe.db.sync, notification_registry(settings), pipe.clock)
    real = send_job_run(send_task, inline)

    def send(item: Dispatch) -> None:
        if item.user_id == tenant.user_id:
            real(item)

    return JobScheduler(
        engine=pipe.db.sync,
        config=CONFIG,
        send=send,
        instance=instance,
        user_ids=lambda: [tenant.user_id],
    )


def _round(sched: JobScheduler, tenant: Tenant, now: datetime) -> tuple[list[ClaimedRun], int]:
    """Scheduler rounds at `now` until this tenant's due run is sent: (its claimed runs, failed
    sends). Claims and sends are oldest first and capped per round, so other tests' older due
    jobs may come first, as a backlog would in production."""
    failed = 0
    mine: list[ClaimedRun] = []
    for _ in range(20):
        sched.last_claim = None  # claim in this round
        result = sched.tick(now)
        failed += result.send_failed
        mine += [c for c in result.claimed if c.user_id == tenant.user_id]
        if any(d.user_id == tenant.user_id for d in result.sent):
            break
        if len(result.claimed) < CONFIG.claim_limit and len(result.sent) < CONFIG.dispatch_limit:
            break
    return mine, failed


def test_tc_4_16_03_with_redis_and_the_workers_down_the_schedule_delivers_once(
    pipe: Pipeline, tenant: Tenant, script: Script, dead_broker: Celery
) -> None:
    _scheduled(pipe, tenant, script)
    [row] = scheduled(pipe, tenant)
    sched = _scheduler(pipe, tenant, dead_broker.send_task, "m313-host:1")
    sched.provision(pipe.clock.now())
    only(pipe.db, tenant, "notification_delivery", now=pipe.clock.now())

    pipe.clock.set(SLOT + timedelta(seconds=20))
    mine, failed = _round(sched, tenant, pipe.clock.now())
    assert [c.job_kind for c in mine] == ["notification_delivery"]
    # The send failed (Redis is down), so the scheduler ran the delivery from PostgreSQL.
    assert failed == 0
    [item] = feed(pipe, tenant)
    assert item["id"] == row["notification_id"]
    assert item["id"] == notification_id_for(row["suggestion_id"], IN_APP, SLOT)

    # The scheduler restarts (a new process), Redis still down: nothing is delivered again.
    sched = _scheduler(pipe, tenant, dead_broker.send_task, "m313-host:2")
    for _ in range(3):
        pipe.clock.advance(CONFIG.redispatch_after)
        sched.tick(pipe.clock.now())
    # A delivery pass run again by hand (a duplicate message, a retry) adds nothing either.
    with_v1 = run_delivery(
        pipe.db.sync,
        user_id=tenant.user_id,
        now=pipe.clock.now(),
        detection=V0,
        timing="v1",
        generator="v1",
    )
    assert with_v1 in ("nothing_due", "delivered_0.interrupts_0")
    assert [n["id"] for n in feed(pipe, tenant)] == [row["notification_id"]]
    assert receipts(pipe, row["notification_id"]) == ["queued", "sent"]
    [(runs,)] = owner_rows(
        pipe.db,
        "SELECT count(*) FROM scheduled_job_runs WHERE user_id = :u"
        " AND job_kind = 'notification_delivery' AND outcome LIKE 'delivered_1%'",
        u=tenant.user_id,
    )
    assert runs == 1


def test_tc_4_16_03_after_a_redis_and_worker_restart_the_run_is_sent_again_and_delivers_once(
    pipe: Pipeline, tenant: Tenant, script: Script, live_broker: tuple[Celery, Redis]
) -> None:
    app, redis = live_broker
    _scheduled(pipe, tenant, script)
    [row] = scheduled(pipe, tenant)
    sched = _scheduler(pipe, tenant, app.send_task, "m313-host:1")
    sched.provision(pipe.clock.now())
    only(pipe.db, tenant, "notification_delivery", now=pipe.clock.now())

    pipe.clock.set(SLOT + timedelta(seconds=20))
    [claimed], _ = _round(sched, tenant, pipe.clock.now())
    run_id = str(claimed.run_id)
    assert (str(tenant.user_id), run_id) in _messages(redis, MAINTENANCE_QUEUE)
    # Redis restarts and loses the queue; the workers were stopped and took nothing.
    redis.delete(MAINTENANCE_QUEUE)
    assert feed(pipe, tenant) == []

    sched = _scheduler(pipe, tenant, app.send_task, "m313-host:2")
    pipe.clock.advance(CONFIG.redispatch_after)
    sched.tick(pipe.clock.now())
    [message] = [m for m in _messages(redis, MAINTENANCE_QUEUE) if m[1] == run_id]
    # The workers are back: the message runs, and a redelivered copy does nothing.
    registry = default_registry(V0, "v1", "v1")
    outcomes = [
        execute_run(
            pipe.db.sync,
            registry,
            pipe.clock,
            CONFIG,
            user_id=UUID(message[0]),
            run_id=UUID(message[1]),
        )
        for _ in range(2)
    ]
    assert outcomes == ["succeeded", "duplicate"]
    [item] = feed(pipe, tenant)
    assert item["id"] == row["notification_id"]
    # Delivered 2 claim rounds after its slot: the restart's cost, within PERF-05's 5 minutes.
    assert item["created_at"] - SLOT <= timedelta(minutes=6)
    assert receipts(pipe, row["notification_id"]) == ["queued", "sent"]


# --- TC-4.16-04 ---------------------------------------------------------------------------------


def _add_subject(pipe: Pipeline, tenant: Tenant, subject: UUID) -> None:
    """The pending item also rests on ``subject`` (as a need on a milestone rests on its goal)."""
    with pipe.db.owner.begin() as conn:
        conn.execute(
            text(
                "UPDATE scheduled_notifications SET subject_ids = subject_ids || :s"
                " WHERE user_id = :u AND status = 'pending'"
            ),
            {"s": [subject], "u": tenant.user_id},
        )


def _owner(pipe: Pipeline, sql: str, **params: Any) -> None:
    with pipe.db.owner.begin() as conn:
        conn.execute(text(sql), params)


def _goal(pipe: Pipeline, tenant: Tenant) -> None:
    with sign_in(pipe, tenant, **FULL) as client:
        made = client.post("/api/v1/goals", json={"title": "Submit the FYP proposal"})
        assert made.status_code == 201, made.text
        goal_id = made.json()["goal"]["goal_id"]
        body = {"completion_condition": "It is submitted"}
        assert client.put(f"/api/v1/goals/{goal_id}", json=body).status_code == 200
        confirm = {"confirm_completion_condition": True}
        assert client.post(f"/api/v1/goals/{goal_id}/confirm", json=confirm).status_code == 200
        _add_subject(pipe, tenant, UUID(goal_id))
        done = client.post(f"/api/v1/goals/{goal_id}/status", json={"status": "completed"})
        assert done.status_code == 200, done.text


def _task(pipe: Pipeline, tenant: Tenant) -> None:
    now = pipe.clock.now()
    task_id = UUID(int=0x1313)
    _owner(
        pipe,
        "INSERT INTO tasks (id, user_id, title, status, due_precision, created_at, updated_at)"
        " VALUES (:i, :u, 'Print the proposal', 'open', 'none', :n, :n)",
        i=task_id,
        u=tenant.user_id,
        n=now,
    )
    _add_subject(pipe, tenant, task_id)
    _owner(
        pipe,
        "UPDATE tasks SET status = 'done', completed_at = :n, updated_at = :n WHERE id = :i",
        i=task_id,
        n=now,
    )


def _event(pipe: Pipeline, tenant: Tenant) -> None:
    event_id = add_event(
        pipe, tenant, "FYP proposal review", "2026-01-06T09:00:00Z", "2026-01-06T10:00:00Z"
    )
    _add_subject(pipe, tenant, event_id)
    _owner(
        pipe,
        "UPDATE calendar_events SET status = 'cancelled', updated_at = :n WHERE id = :i",
        i=event_id,
        n=pipe.clock.now(),
    )


def _source(pipe: Pipeline, tenant: Tenant) -> None:
    # The upload source the deadline came from is already a subject (subjects_of).
    _owner(
        pipe,
        "UPDATE sources SET connection_status = 'disconnected', collection_stopped_at = :n"
        " WHERE user_id = :u AND source_type = 'upload'",
        u=tenant.user_id,
        n=pipe.clock.now(),
    )


def _fact(pipe: Pipeline, tenant: Tenant) -> None:
    # A new version of the deadline's fact (a copy of its current one, as a re-read would add).
    _owner(
        pipe,
        "INSERT INTO fact_versions SELECT (jsonb_populate_record(v, jsonb_build_object("
        "'id', gen_random_uuid(), 'created_at', CAST(:n AS timestamptz)))).* FROM fact_versions v"
        " WHERE v.user_id = :u ORDER BY v.created_at DESC LIMIT 1",
        u=tenant.user_id,
        n=pipe.clock.now(),
    )


def assert_one_cancelled_event(pipe: Pipeline, tenant: Tenant, row: dict[str, Any]) -> None:
    """Exactly one ``notification.cancelled`` for the item, valid as the relay reads it, at
    the item's version after the cancel and after its ``notification.scheduled``."""
    rows = owner_rows(
        pipe.db,
        "SELECT seq, event_id, event_type, schema_version, user_id, aggregate_type, aggregate_id,"
        " aggregate_version, occurred_at, trace_id, idempotency_key, payload"
        " FROM outbox_events WHERE aggregate_id = :n ORDER BY seq",
        n=row["notification_id"],
    )
    cancelled = [r for r in rows if r.event_type == "notification.cancelled"]
    assert len(cancelled) == 1
    [event] = cancelled
    envelope = EventEnvelope.model_validate(
        {k: v for k, v in event._mapping.items() if k != "seq"}  # as the relay reads it
    )
    assert envelope.event_id.version == 7
    assert envelope.user_id == tenant.user_id
    assert envelope.aggregate_type == "scheduled_notification"
    assert envelope.aggregate_version == row["row_version"]
    assert envelope.occurred_at == row["cancelled_at"]
    payload = NotificationCancelledPayload.model_validate(envelope.payload)
    assert payload.notification_id == row["notification_id"]
    assert payload.reason_code == "STATE_CHANGED"
    assert payload.failed_gate is None
    assert payload.subject_ids and set(payload.subject_ids) <= set(row["subject_ids"])
    scheduled_at = [r.seq for r in rows if r.event_type == "notification.scheduled"]
    assert scheduled_at and max(scheduled_at) < event.seq
    versions = [r.aggregate_version for r in rows]
    assert versions == sorted(versions)


CHANGES = {"goal": _goal, "task": _task, "event": _event, "source": _source, "fact": _fact}


@pytest.mark.parametrize("change", list(CHANGES))
def test_tc_4_16_04_a_state_change_cancels_the_pending_notification(
    pipe: Pipeline, tenant: Tenant, script: Script, change: str
) -> None:
    _scheduled(pipe, tenant, script)
    pipe.clock.advance(timedelta(minutes=10))
    CHANGES[change](pipe, tenant)
    [row] = scheduled(pipe, tenant)
    assert (row["status"], row["cancel_reason"]) == ("cancelled", "STATE_CHANGED")
    assert receipts(pipe, row["notification_id"]) == ["queued", "cancelled"]
    assert_one_cancelled_event(pipe, tenant, row)
    # Changing it again cancels nothing more and emits nothing more.
    with tenant_transaction(pipe.db.app, tenant.user_id) as session:
        again = cancel_for_subjects(
            session, tenant.user_id, row["subject_ids"], pipe.clock.now(), "STATE_CHANGED"
        )
    assert again == 0
    assert_one_cancelled_event(pipe, tenant, row)
    # At the slot nothing is delivered from the cancelled item.
    pipe.clock.set(SLOT + timedelta(seconds=30))
    tick(pipe, tenant)
    assert all(n["id"] != row["notification_id"] for n in feed(pipe, tenant))


def test_tc_4_16_04_a_sent_item_never_delivered_is_unknown_and_the_feed_archives(
    pipe: Pipeline, tenant: Tenant, script: Script
) -> None:
    _scheduled(pipe, tenant, script)
    pipe.clock.set(SLOT + timedelta(seconds=30))
    tick(pipe, tenant)
    [item] = feed(pipe, tenant)
    assert receipts(pipe, item["id"]) == ["queued", "sent"] and item["delivered_at"] is None

    def reconciled(at: datetime) -> str:
        pipe.clock.set(at)
        with tenant_transaction(pipe.db.app, tenant.user_id) as session:
            return reconcile(session, user_id=tenant.user_id, now=at).outcome

    assert reconciled(item["created_at"] + timedelta(hours=23)).startswith("unknown_0.")
    assert reconciled(item["created_at"] + timedelta(hours=24, minutes=1)).startswith("unknown_1.")
    assert reconciled(item["created_at"] + timedelta(hours=25)).startswith("unknown_0.")
    assert receipts(pipe, item["id"]) == ["queued", "sent", "unknown"]

    assert "archived_0" in reconciled(item["created_at"] + timedelta(days=13, hours=23))
    assert "archived_1" in reconciled(item["created_at"] + timedelta(days=14))
    [archived] = feed(pipe, tenant)
    assert archived["archived_at"] is not None
    with sign_in(pipe, tenant, **FULL) as client:
        assert client.get("/api/v1/notifications").json() == {"items": [], "unread": 0}


# --- TC-PERF-05 on the simulated clock ----------------------------------------------------------


@pytest.fixture
def v1_pipe(pipe: Pipeline) -> Pipeline:
    pipe.deps = dataclasses.replace(
        pipe.deps, need_detector="v1", timing_engine="v1", suggestion_generator="v1"
    )
    return pipe


def test_tc_perf_05_an_event_reaches_the_feed_within_its_limit(
    v1_pipe: Pipeline, tenant: Tenant, script: Script
) -> None:
    """The trigger is the proposal's upload (a new fact): the detection pass it starts delivers
    at once, in the same worker, so the item is in the feed one relay round later."""
    v1_pipe.clock.advance(timedelta(hours=4))  # the deadline is inside its 72 h lead window
    trigger = v1_pipe.clock.now()
    with_proposal(v1_pipe, tenant, script)
    [item] = feed(v1_pipe, tenant)
    [(band,)] = owner_rows(
        v1_pipe.db,
        "SELECT delivery_band FROM suggestion_candidates WHERE id = (SELECT candidate_id"
        " FROM timing_decisions WHERE suggestion_id = :s)",
        s=item["suggestion_id"],
    )
    limit = timedelta(minutes=1) if band == "critical" else timedelta(minutes=5)
    assert item["created_at"] - trigger <= limit


# --- TC-PERF-05 on a real local run (the wall clock) --------------------------------------------

REAL = os.environ.get("AUTONOETIC_PERF_REAL") == "1"
real_run = pytest.mark.skipif(not REAL, reason="real time: set AUTONOETIC_PERF_REAL=1 (~3 min)")
POLL = timedelta(seconds=30)  # run_scheduler's poll


class RunningClock:
    """The world's dates, moving at the wall clock's speed: a real run on the world's data."""

    def __init__(self, start: datetime) -> None:
        self.base, self.t0 = start, time.monotonic()

    def now(self) -> datetime:
        return self.base + timedelta(seconds=time.monotonic() - self.t0)

    def advance(self, by: timedelta) -> datetime:
        self.base += by
        return self.now()

    def set(self, moment: datetime) -> datetime:
        self.base, self.t0 = moment, time.monotonic()
        return moment


def _work(pipe: Pipeline, redis: Redis) -> int:
    """The maintenance worker: run every queued job message once."""
    registry = default_registry(V0, "v1", "v1")
    ran = 0
    for user_id, run_id in _messages(redis, MAINTENANCE_QUEUE):
        execute_run(
            pipe.db.sync, registry, pipe.clock, CONFIG, user_id=UUID(user_id), run_id=UUID(run_id)
        )
        ran += 1
    redis.delete(MAINTENANCE_QUEUE)
    return ran


@real_run
def test_tc_perf_05_real_run_an_event_reaches_the_feed_in_real_time(
    v1_pipe: Pipeline, tenant: Tenant, script: Script
) -> None:
    """Upload, then the relay and the worker's dispatch in a loop as the processes run them,
    on a clock that moves with the wall clock."""
    v1_pipe.clock.advance(timedelta(hours=4))
    clock = RunningClock(v1_pipe.clock.now())
    v1_pipe.clock = clock  # type: ignore[assignment]
    v1_pipe.deps = dataclasses.replace(v1_pipe.deps, clock=clock)
    script.on("FYP Proposal", proposal_draft())
    started, trigger = time.monotonic(), clock.now()
    upload_document(
        v1_pipe.db.app,
        v1_pipe.objects,
        v1_pipe.ctx(tenant),
        PROPOSAL.encode(),
        "FYP proposal.txt",
        now=trigger,
    )
    while not feed(v1_pipe, tenant) and time.monotonic() - started < 300:
        result = relay_once(v1_pipe.db.relay, lambda e: dispatch(v1_pipe.deps, e), now=clock.now())
        if result.published == 0:
            time.sleep(1.0)  # run_relay's poll
    wall = time.monotonic() - started
    [item] = feed(v1_pipe, tenant)
    print(f"\nPERF-05 real run, event: trigger to feed {wall:.2f} s (wall)")
    assert item["created_at"] - trigger <= timedelta(minutes=5) and wall <= 300


@real_run
def test_tc_perf_05_real_run_a_scheduled_item_reaches_the_feed_in_real_time(
    pipe: Pipeline, tenant: Tenant, script: Script, live_broker: tuple[Celery, Redis]
) -> None:
    """The scheduler's loop (30 s poll, 60 s claim) and the worker, on the wall clock, from 10
    seconds before the slot."""
    app, redis = live_broker
    _scheduled(pipe, tenant, script)
    sched = _scheduler(pipe, tenant, app.send_task, "m313-real:1")
    sched.provision(pipe.clock.now())
    only(pipe.db, tenant, "notification_delivery", now=pipe.clock.now())
    clock = RunningClock(SLOT - timedelta(seconds=10))
    pipe.clock = clock  # type: ignore[assignment]
    started = time.monotonic()
    while not feed(pipe, tenant) and time.monotonic() - started < 180:
        sched.tick(clock.now())
        _work(pipe, redis)
        if not feed(pipe, tenant):
            time.sleep(POLL.total_seconds())
    [item] = feed(pipe, tenant)
    late = item["created_at"] - SLOT
    print(f"\nPERF-05 real run, scheduled: slot to feed {late.total_seconds():.2f} s")
    assert late <= CONFIG.claim_interval + timedelta(seconds=5)  # within 1 minute
