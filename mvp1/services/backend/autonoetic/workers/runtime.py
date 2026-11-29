"""Celery app, worker dependencies from settings, and the outbox relay process.

* Worker (in Docker; Celery does not support Windows natively)::

      celery -A autonoetic.workers.runtime worker --loglevel=info --concurrency=2

* Relay::

      python -m autonoetic.workers.runtime relay

* Scheduler (claims due calendar polls and reconciliations, A5)::

      python -m autonoetic.workers.runtime scheduler

Durable state lives in PostgreSQL (outbox, offsets), so losing Redis loses no work: unpublished
or unacknowledged events are published again.
"""

import argparse
import signal
import time
from functools import cache
from pathlib import Path
from types import FrameType
from typing import Any

from autonoetic_contracts.events import EventEnvelope
from celery import Celery
from celery.signals import after_setup_logger

from autonoetic.calendar.schedule import claim_and_request
from autonoetic.clock import system_clock
from autonoetic.config import Settings, get_settings
from autonoetic.connectors.config import calendar_runtime_from
from autonoetic.db.engine import make_engine
from autonoetic.ingestion.objects import FilesystemObjectStore
from autonoetic.llm_gateway import build_gateway
from autonoetic.logging_policy import quiet_http_client_logs
from autonoetic.projection.embeddings import Embedder, embedder_from
from autonoetic.projection.vector_store import ChromaVectorStore
from autonoetic.projections.relay import relay_once
from autonoetic.workers.dispatch import WorkerDeps, dispatch

TASK = "autonoetic.handle_event"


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
        gateway=build_gateway(settings, clock=system_clock, engine=engine),
    )


quiet_http_client_logs()  # the relay and scheduler processes, and the worker before setup


def _quiet_after_celery_logging(**_: Any) -> None:
    quiet_http_client_logs()  # Celery configures logging after import; hold the rule again


after_setup_logger.connect(_quiet_after_celery_logging)


celery_app = Celery("autonoetic", broker=get_settings().redis_url)
celery_app.conf.update(
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_serializer="json",
    accept_content=["json"],
    broker_connection_retry_on_startup=True,
)


@celery_app.task(  # type: ignore[untyped-decorator]
    name=TASK,
    bind=True,
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_backoff_max=64,
    retry_jitter=True,
    max_retries=5,
)
def handle_event(self: Any, envelope_json: str) -> list[str]:
    return dispatch(worker_deps(), EventEnvelope.model_validate_json(envelope_json))


def publish(event: EventEnvelope) -> None:
    celery_app.send_task(TASK, args=[event.model_dump_json()])


def run_relay(poll_s: float = 1.0) -> None:
    settings = get_settings()
    engine = make_engine(settings.relay_database_url)
    stopping = False

    def stop(_signum: int, _frame: FrameType | None) -> None:
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    while not stopping:
        result = relay_once(engine, publish, now=system_clock.now())
        if result.published == 0:
            time.sleep(poll_s)


def run_scheduler(poll_s: float = 30.0) -> None:
    settings = get_settings()
    engine = make_engine(settings.sync_database_url)
    stopping = False

    def stop(_signum: int, _frame: FrameType | None) -> None:
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    while not stopping:
        claim_and_request(engine, now=system_clock.now())
        time.sleep(poll_s)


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
