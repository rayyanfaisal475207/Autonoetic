"""Celery app, worker dependencies from settings, and the outbox relay process.

* Worker (in Docker; Celery does not support Windows natively). Queues ``celery`` (outbox
  events) and ``maintenance`` (scheduled job runs, MVP3 M3-01)::

      celery -A autonoetic.workers.runtime worker -Q celery,maintenance --concurrency=2

* Maintenance worker (the ``proactivity`` profile, MVP3 M3-01): scheduled job runs only::

      celery -A autonoetic.workers.runtime worker -Q maintenance --loglevel=info --concurrency=1

* Graph worker (MVP2 3; queue ``graph``: graph-relevant events and backlog drains)::

      celery -A autonoetic.workers.runtime worker -Q graph --loglevel=info --concurrency=1

* Relay::

      python -m autonoetic.workers.runtime relay

* Scheduler (claims due polls and reconciliations, A5; when push is on, push channels due
  for renewal, MVP2 11; once a night, one derived-store reconciliation per user, MVP2 3;
  with the graph on, a drain for each user with a graph backlog, MVP2 3; every 60 s, the due
  per-user scheduled jobs, sent to queue ``maintenance``, MVP3 M3-01)::

      python -m autonoetic.workers.runtime scheduler

Durable state lives in PostgreSQL (outbox, offsets, scheduled job runs), so losing Redis loses
no work: unpublished or unacknowledged events are published again, and a scheduled run that
was sent but not started is sent again.
"""

import argparse
import contextlib
import logging
import signal
import threading
import time
from collections.abc import Callable
from functools import cache
from pathlib import Path
from types import FrameType
from typing import Any
from uuid import UUID

from autonoetic_contracts.events import (
    EventEnvelope,
    UnsupportedSchemaVersionError,
    accept_event,
)
from celery import Celery
from celery.signals import after_setup_logger, task_failure, worker_init
from redis import Redis
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from autonoetic.briefs.triggers import BriefSchedule, pregenerate_due
from autonoetic.calendar.schedule import claim_and_request
from autonoetic.clock import Clock, system_clock
from autonoetic.config import Settings, get_settings
from autonoetic.connectors.config import (
    calendar_runtime_from,
    contacts_runtime_from,
    drive_runtime_from,
    github_runtime_from,
    gmail_runtime_from,
    tasks_runtime_from,
)
from autonoetic.db.engine import make_engine
from autonoetic.db.models import OutboxEvent
from autonoetic.feedback.store import FeedbackReconciler
from autonoetic.ingestion.objects import FilesystemObjectStore
from autonoetic.llm_gateway import build_gateway
from autonoetic.logging_policy import quiet_http_client_logs
from autonoetic.metrics import (
    DEAD_LETTERS,
    OUTBOX_BACKLOG,
    OUTBOX_OLDEST_SECONDS,
    OUTBOX_PUBLISH_FAILURES,
    QUEUE_DEPTH,
    reset_multiprocess_dir,
    serve,
)
from autonoetic.observability import ContextFilter, JsonFormatter, configure_logging
from autonoetic.plans.decompose import planning_model
from autonoetic.projection.embeddings import Embedder, embedder_from
from autonoetic.projection.graph.drain import GraphDrainSchedule, drain_user, pending_listing
from autonoetic.projection.graph.repository import graph_repository_from
from autonoetic.projection.nightly import TASK as RECONCILE_TASK
from autonoetic.projection.nightly import (
    NightlySchedule,
    SyncUserDirectory,
    nightly_reconcilers,
    reconcile_nightly,
)
from autonoetic.projection.vector_store import ChromaVectorStore
from autonoetic.projections.relay import relay_once
from autonoetic.push.channels import PushConfig, claim_and_request_renewals
from autonoetic.scheduling.config import default_config as scheduling_config
from autonoetic.scheduling.handlers import default_registry, deliver_notifications
from autonoetic.scheduling.jobs import Dispatch, execute_run
from autonoetic.scheduling.registry import JobRegistry
from autonoetic.scheduling.scheduler import JobScheduler, sync_user_ids
from autonoetic.scheduling.status import instance_name
from autonoetic.suggestions.detector import Detection
from autonoetic.workers.dispatch import GRAPH_EVENTS, WorkerDeps, dispatch, dispatch_graph

TASK = "autonoetic.handle_event"
QUEUE = "celery"  # Celery's default queue: a Redis list
# The graph worker's queue (MVP2 3): graph-relevant events and per-user backlog drains, so a
# slow or stopped Neo4j never holds up parsing, extraction or deletion on the main queue.
GRAPH_TASK = "autonoetic.handle_graph_event"
GRAPH_DRAIN_TASK = "autonoetic.drain_graph"
GRAPH_QUEUE = "graph"
BRIEF_TASK = "autonoetic.pregenerate_briefs"  # background meeting briefs (MVP2 8)
# Scheduled job runs (MVP3 M3-01): the queue of the proactivity profile's maintenance worker,
# also consumed by the main worker. The run rows in PostgreSQL are the record; a message here
# is only a copy, sent again by the scheduler when it is lost.
JOB_TASK = "autonoetic.run_scheduled_job"
MAINTENANCE_QUEUE = "maintenance"


def make_embedder(settings: Settings) -> Embedder:
    return embedder_from(settings)


@cache
def worker_deps() -> WorkerDeps:
    settings = get_settings()
    engine = make_engine(settings.sync_database_url)
    return WorkerDeps(
        engine=engine,
        objects=FilesystemObjectStore(Path(settings.object_store_root)),
        vectors=ChromaVectorStore(settings.chroma_url),
        embedder=make_embedder(settings),
        clock=system_clock,
        calendar=calendar_runtime_from(settings),
        drive=drive_runtime_from(settings),
        gmail=gmail_runtime_from(settings),
        tasks=tasks_runtime_from(settings),
        contacts=contacts_runtime_from(settings),
        github=github_runtime_from(settings),
        push=PushConfig.from_settings(settings),
        gateway=build_gateway(settings, clock=system_clock, engine=engine),
        injection_scan=settings.injection_scan,
        extraction_prompt_version=settings.extraction_prompt_version,
        extraction_steps=frozenset(settings.extraction_steps),
        extraction_value_pass=settings.extraction_value_pass,
        extraction_email_section=settings.extraction_email_section,
        extraction_relations=settings.extraction_relations,
        extraction_commitments=settings.extraction_commitments,
        graph=graph_repository_from(settings),
        need_detector=settings.need_detector,
        timing_engine=settings.timing_engine,
        suggestion_generator=settings.suggestion_generator,
    )


quiet_http_client_logs()  # the relay and scheduler processes, and the worker before setup


def _quiet_after_celery_logging(logger: logging.Logger | None = None, **_: Any) -> None:
    quiet_http_client_logs()  # Celery configures logging after import; hold the rule again
    for handler in logger.handlers if logger is not None else []:
        # JSON lines with the trace and run IDs, like the API (MC6).
        handler.setFormatter(JsonFormatter())
        handler.addFilter(ContextFilter())


after_setup_logger.connect(_quiet_after_celery_logging)


@worker_init.connect  # type: ignore[untyped-decorator]
def _serve_worker_metrics(**_: Any) -> None:
    """In the parent process: the children write multiprocess files, served merged here."""
    reset_multiprocess_dir()
    serve(get_settings().worker_metrics_port)


@worker_init.connect  # type: ignore[untyped-decorator]
def _ensure_graph_schema(**_: Any) -> None:
    """Graph constraints and indexes (MVP2 3) before anything is projected. Off or with Neo4j
    down this reports and returns: the worker starts either way."""
    graph = graph_repository_from(get_settings())
    try:
        graph.ensure_schema()
    finally:
        graph.close()


@task_failure.connect  # type: ignore[untyped-decorator]
def _count_dead_letter(sender: Any = None, args: Any = None, **_: Any) -> None:
    """A task fails here only once its retries are spent: the event's work was not done."""
    event_type = "unknown"
    if getattr(sender, "name", None) == RECONCILE_TASK:
        event_type = "reconcile_nightly"
    elif getattr(sender, "name", None) == GRAPH_DRAIN_TASK:
        event_type = "drain_graph"
    elif getattr(sender, "name", None) == BRIEF_TASK:
        event_type = "pregenerate_briefs"
    elif getattr(sender, "name", None) == JOB_TASK:
        event_type = "scheduled_job"
    elif getattr(sender, "name", None) in (TASK, GRAPH_TASK) and args:
        with contextlib.suppress(ValueError):
            event_type = EventEnvelope.model_validate_json(args[0]).event_type.value
    DEAD_LETTERS.labels(event_type).inc()


celery_app = Celery("autonoetic", broker=get_settings().redis_url)
celery_app.conf.update(
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_serializer="json",
    accept_content=["json"],
    broker_connection_retry_on_startup=True,
    task_routes={
        GRAPH_TASK: {"queue": GRAPH_QUEUE},
        GRAPH_DRAIN_TASK: {"queue": GRAPH_QUEUE},
        JOB_TASK: {"queue": MAINTENANCE_QUEUE},
    },
)


@celery_app.task(  # type: ignore[untyped-decorator]
    name=TASK,
    bind=True,
    autoretry_for=(Exception,),
    dont_autoretry_for=(UnsupportedSchemaVersionError,),
    retry_backoff=True,
    retry_backoff_max=64,
    retry_jitter=True,
    max_retries=5,
)
def handle_event(self: Any, envelope_json: str) -> list[str]:
    # N and N−1 accepted, an unknown major refused without retries (SDS 8.4, TC-QUAL-01).
    event = accept_event(envelope_json)
    return dispatch(worker_deps(), event)


@celery_app.task(  # type: ignore[untyped-decorator]
    name=RECONCILE_TASK,
    bind=True,
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_backoff_max=600,
    retry_jitter=True,
    max_retries=5,
)
def reconcile_nightly_task(self: Any, user_id: str) -> dict[str, float | None]:
    """One user's nightly reconciliation of every derived store; the drift per store, or
    ``None`` where tonight's run was already done."""
    deps = worker_deps()
    reconcilers = [
        *nightly_reconcilers(deps.engine, deps.vectors, deps.embedder, deps.graph),
        FeedbackReconciler(deps.engine, deps.embedder),  # MVP2 10 rebuild-and-compare
    ]
    results = reconcile_nightly(
        deps.engine,
        reconcilers,
        user_id=UUID(user_id),
        now=deps.clock.now(),
    )
    return {store: None if r is None else r.drift for store, r in results.items()}


def request_reconciliation(user_id: UUID) -> None:
    celery_app.send_task(RECONCILE_TASK, args=[str(user_id)])


@celery_app.task(  # type: ignore[untyped-decorator]
    name=GRAPH_TASK,
    bind=True,
    autoretry_for=(Exception,),
    dont_autoretry_for=(UnsupportedSchemaVersionError,),
    retry_backoff=True,
    retry_backoff_max=64,
    retry_jitter=True,
    max_retries=5,
)
def handle_graph_event(self: Any, envelope_json: str) -> list[str]:
    event = accept_event(envelope_json)
    return dispatch_graph(worker_deps(), event)


@celery_app.task(  # type: ignore[untyped-decorator]
    name=GRAPH_DRAIN_TASK,
    bind=True,
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_backoff_max=600,
    retry_jitter=True,
    max_retries=3,
)
def drain_graph_task(self: Any, user_id: str) -> dict[str, Any]:
    """One user's graph backlog; Neo4j still down is not a failure (the rows stay pending)."""
    deps = worker_deps()
    if deps.graph is None or not deps.graph.enabled:
        return {"status": "disabled"}
    result, residue = drain_user(
        deps.engine, deps.graph, user_id=UUID(user_id), now=deps.clock.now()
    )
    return {
        "status": result.status,
        "written": result.written,
        "pending": result.pending,
        "deletion_residue": residue,
    }


@celery_app.task(  # type: ignore[untyped-decorator]
    name=BRIEF_TASK,
    bind=True,
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_backoff_max=600,
    retry_jitter=True,
    max_retries=3,
)
def pregenerate_briefs_task(self: Any, user_id: str) -> list[str]:
    """One user's background briefs for meetings in the next 24 hours (MVP2 8)."""
    deps = worker_deps()
    gateway = deps.gateway or build_gateway(get_settings(), clock=deps.clock)
    made = pregenerate_due(
        deps.engine, gateway, deps.clock, user_id=UUID(user_id), detection=deps.detection
    )
    return [str(b) for b in made]


@cache
def job_registry() -> JobRegistry:
    settings = get_settings()
    deps = worker_deps()
    return default_registry(
        deps.detection,
        settings.timing_engine,
        settings.suggestion_generator,
        planning_model(deps.gateway),
    )


@celery_app.task(name=JOB_TASK, bind=True)  # type: ignore[untyped-decorator]
def run_scheduled_job(self: Any, user_id: str, run_id: str) -> str:
    """One scheduled job run, at most one attempt at a time. No Celery retries: a failed
    attempt goes back to ``queued`` in PostgreSQL and the scheduler sends it again."""
    deps = worker_deps()
    return execute_run(
        deps.engine,
        job_registry(),
        deps.clock,
        scheduling_config(),
        user_id=UUID(user_id),
        run_id=UUID(run_id),
    )


# Kinds the scheduler runs itself when the broker is down (MVP3 M3-13): the insight feed is
# the guaranteed channel, and its delivery needs only PostgreSQL (REQ-4.16-04, OTH-08).
INLINE_WHEN_BROKER_DOWN = frozenset({"notification_delivery"})


def send_job_run(
    send_task: Any, inline: Callable[[Dispatch], object] | None = None
) -> Callable[[Dispatch], None]:
    """Send a run to the ``maintenance`` queue. With ``inline``, a run of a kind in
    :data:`INLINE_WHEN_BROKER_DOWN` whose send fails (Redis is down) is executed here, from
    its PostgreSQL row; it stays at most once by the run row and the derived IDs."""

    def send(item: Dispatch) -> None:
        try:
            send_task(JOB_TASK, args=[str(item.user_id), str(item.run_id)], queue=MAINTENANCE_QUEUE)
        except Exception:
            if inline is None or item.job_kind not in INLINE_WHEN_BROKER_DOWN:
                raise
            logging.getLogger(__name__).warning(
                "broker unavailable: %s run executed by the scheduler", item.job_kind
            )
            inline(item)

    return send


def notification_registry(settings: Settings) -> JobRegistry:
    """The scheduler's own registry: only the kinds it may run when the broker is down."""
    registry = JobRegistry()
    registry.register(
        "notification_delivery",
        deliver_notifications(
            Detection(settings.need_detector, None),
            settings.timing_engine,
            settings.suggestion_generator,
        ),
    )
    return registry


def run_inline(
    engine: Engine, registry: JobRegistry, clock: Clock = system_clock
) -> Callable[[Dispatch], object]:
    """Execute a claimed run here, from its PostgreSQL row (the scheduler's fallback)."""

    def inline(item: Dispatch) -> object:
        return execute_run(
            engine,
            registry,
            clock,
            scheduling_config(),
            user_id=item.user_id,
            run_id=item.run_id,
        )

    return inline


def job_scheduler_from(
    engine: Engine, send_task: Any, inline: Callable[[Dispatch], object] | None = None
) -> JobScheduler:
    return JobScheduler(
        engine=engine,
        config=scheduling_config(),
        send=send_job_run(send_task, inline),
        instance=instance_name(),
        user_ids=lambda: sync_user_ids(engine),
    )


def request_briefs(user_id: UUID) -> None:
    celery_app.send_task(BRIEF_TASK, args=[str(user_id)])


def request_graph_drain(user_id: UUID) -> None:
    celery_app.send_task(GRAPH_DRAIN_TASK, args=[str(user_id)], queue=GRAPH_QUEUE)


def nightly_schedule_from(settings: Settings, engine: Engine) -> NightlySchedule:
    """The scheduler's nightly reconciliation; users are listed with ``sync_user_ids()``."""
    return NightlySchedule(
        SyncUserDirectory(engine),
        request_reconciliation,
        hour_utc=settings.reconcile_nightly_hour_utc,
    )


def publisher(send_task: Any, *, graph_enabled: bool) -> Callable[[EventEnvelope], None]:
    """Every event to the main queue; with the graph on, graph-relevant events also to queue
    ``graph``. A failed second send fails the publish: the relay retries both, and consumer
    offsets skip the copy the main queue already had."""

    def publish(event: EventEnvelope) -> None:
        body = event.model_dump_json()
        send_task(TASK, args=[body])
        if graph_enabled and event.event_type in GRAPH_EVENTS:
            send_task(GRAPH_TASK, args=[body], queue=GRAPH_QUEUE)

    return publish


def observe_outbox(engine: Any, *, now: Any, redis: Redis | None = None) -> None:
    """Backlog and the oldest unpublished event's age; the worker queue's depth."""
    with Session(engine) as session:
        count, oldest = session.execute(
            select(func.count(), func.min(OutboxEvent.created_at)).where(
                OutboxEvent.published_at.is_(None)
            )
        ).one()
    OUTBOX_BACKLOG.set(count)
    OUTBOX_OLDEST_SECONDS.set(max((now - oldest).total_seconds(), 0.0) if oldest else 0.0)
    if redis is not None:
        for queue in (QUEUE, GRAPH_QUEUE, MAINTENANCE_QUEUE):
            QUEUE_DEPTH.labels(queue).set(int(redis.llen(queue)))


def run_relay(poll_s: float = 1.0) -> None:
    settings = get_settings()
    configure_logging()
    serve(settings.relay_metrics_port)
    engine = make_engine(settings.relay_database_url)
    redis = Redis.from_url(settings.redis_url)
    publish = publisher(celery_app.send_task, graph_enabled=settings.graph_enabled)
    stopping = False

    def stop(_signum: int, _frame: FrameType | None) -> None:
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    while not stopping:
        result = relay_once(engine, publish, now=system_clock.now())
        OUTBOX_PUBLISH_FAILURES.inc(result.failed)
        with contextlib.suppress(Exception):  # metrics never stop the relay
            observe_outbox(engine, now=system_clock.now(), redis=redis)
        if result.published == 0:
            time.sleep(poll_s)


def run_scheduler(poll_s: float = 30.0) -> None:
    settings = get_settings()
    configure_logging()
    serve(settings.scheduler_metrics_port)
    engine = make_engine(settings.sync_database_url)
    nightly = nightly_schedule_from(settings, engine)
    graph_drain = (
        GraphDrainSchedule(pending_listing(engine), request_graph_drain)
        if settings.graph_enabled
        else None
    )
    briefs = BriefSchedule(SyncUserDirectory(engine).user_ids, request_briefs)
    jobs = (
        job_scheduler_from(
            engine, celery_app.send_task, run_inline(engine, notification_registry(settings))
        )
        if settings.scheduled_jobs_enabled
        else None
    )
    # An event, not a flag: a stop wakes the wait at once, so the heartbeat is removed before
    # Docker's stop timeout (10 s) ends the process.
    stopping = threading.Event()

    def stop(_signum: int, _frame: FrameType | None) -> None:
        stopping.set()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    while not stopping.is_set():
        if jobs is not None:
            jobs.tick(system_clock.now())  # never raises: failures go in the heartbeat
        claim_and_request(engine, now=system_clock.now())
        try:
            briefs.tick(system_clock.now())  # background briefs, hourly (MVP2 8)
        except Exception as exc:  # noqa: BLE001 - polling goes on; retried next hour
            logging.getLogger(__name__).warning("brief scheduling failed: %s", type(exc).__name__)
        try:
            nightly.tick(system_clock.now())
        except Exception as exc:  # noqa: BLE001 - polling goes on; retried next round
            logging.getLogger(__name__).warning(
                "nightly reconciliation request failed: %s", type(exc).__name__
            )
        if graph_drain is not None:
            try:
                graph_drain.tick(system_clock.now())
            except Exception as exc:  # noqa: BLE001 - polling goes on; the backlog is durable
                logging.getLogger(__name__).warning(
                    "graph drain scan failed: %s", type(exc).__name__
                )
        if settings.push_enabled:
            try:
                claim_and_request_renewals(engine, now=system_clock.now())
            except Exception as exc:  # noqa: BLE001 - polling goes on; the scan runs again next round
                logging.getLogger(__name__).warning(
                    "push renewal scan failed: %s", type(exc).__name__
                )
        stopping.wait(poll_s)
    if jobs is not None:
        jobs.stop()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["relay", "scheduler"])
    args = parser.parse_args()
    if args.command == "scheduler":
        run_scheduler()
    else:
        run_relay()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
