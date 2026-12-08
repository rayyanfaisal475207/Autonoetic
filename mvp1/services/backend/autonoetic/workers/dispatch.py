"""Route outbox events to consumers, exactly-once in effect.

Delivery is at-least-once (relay and Celery may redeliver). Each consumer records the event ID
in ``consumer_offsets`` after it succeeds, and skips events it has already processed. Consumers
are also idempotent on their own, so a crash between work and offset is harmless.

Consumers run as the sync worker role with the event's user as RLS tenant: an event can only
ever touch its own user's rows.
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from uuid import UUID

from autonoetic_contracts.events import EventEnvelope, EventType
from sqlalchemy import Engine
from sqlalchemy.dialects.postgresql import insert

from autonoetic.calendar.service import CalendarRuntime, revoke_account, sync_source
from autonoetic.clock import Clock
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import ConsumerOffset
from autonoetic.deletion.service import DeletionIncompleteError, run_deletion
from autonoetic.drive.service import DriveRuntime, source_type
from autonoetic.drive.service import sync_source as sync_drive_source
from autonoetic.extraction.service import extract_document_version
from autonoetic.gmail.service import GmailRuntime
from autonoetic.gmail.service import sync_source as sync_gmail_source
from autonoetic.ingestion.objects import ObjectStore
from autonoetic.llm_gateway import DEFAULT_ROUTES, LlmGateway
from autonoetic.llm_gateway.adapters.stub import StubAdapter
from autonoetic.metrics import PROJECTION_LAG, WORKER_EVENTS
from autonoetic.observability import trace_scope
from autonoetic.parsing.service import parse_document_version
from autonoetic.projection.chunks import project_version
from autonoetic.projection.embeddings import Embedder
from autonoetic.projection.vector_store import VectorStore

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class WorkerDeps:
    engine: Engine
    objects: ObjectStore
    vectors: VectorStore
    embedder: Embedder
    clock: Clock
    calendar: CalendarRuntime | None = None  # None where Google isn't configured
    gateway: LlmGateway | None = None  # None: extraction runs on the deterministic stub
    drive: DriveRuntime | None = None  # None where Google isn't configured
    gmail: GmailRuntime | None = None  # None where Google isn't configured


Consumer = Callable[[WorkerDeps, EventEnvelope], None]


def _parse(deps: WorkerDeps, event: EventEnvelope) -> None:
    version = event.payload.get("document_version_id")
    if isinstance(version, str):
        parse_document_version(
            deps.engine,
            deps.objects,
            user_id=event.user_id,
            document_version_id=UUID(version),
            now=deps.clock.now(),
        )


def _project(deps: WorkerDeps, event: EventEnvelope) -> None:
    project_version(
        deps.engine,
        deps.vectors,
        deps.embedder,
        user_id=event.user_id,
        document_version_id=event.aggregate_id,
        now=deps.clock.now(),
    )


def _extract(deps: WorkerDeps, event: EventEnvelope) -> None:
    gateway = deps.gateway or LlmGateway(
        adapters={"stub": StubAdapter()}, routes=DEFAULT_ROUTES, clock=deps.clock
    )
    if event.payload.get("chunk_count") == 0:
        return  # nothing to read: failed parse or no text
    extract_document_version(
        deps.engine,
        gateway,
        user_id=event.user_id,
        document_version_id=event.aggregate_id,
        now=deps.clock.now(),
    )


def _delete(deps: WorkerDeps, event: EventEnvelope) -> None:
    outcome = run_deletion(
        deps.engine,
        deps.objects,
        deps.vectors,
        user_id=event.user_id,
        request_id=event.aggregate_id,
        model_versions=[deps.embedder.model_version],
        now=deps.clock.now(),
    )
    if outcome.status not in ("completed", "missing"):
        # Not recorded as processed: the delivery is retried until verification passes.
        raise DeletionIncompleteError(f"residue after deletion: {outcome.residue}")


class ConnectorNotConfiguredError(Exception):
    """A connector request arrived but this worker has no Google configuration."""


def _calendar(deps: WorkerDeps, event: EventEnvelope) -> None:
    """Google sync requests (schedule, selection or pick, manual refresh) and disconnect
    revocations. The consumer keeps its MVP 1 name; it runs every Google connector, routed by
    the source's type (a picked Drive file, a Gmail mailbox or a calendar)."""
    if deps.calendar is None:
        raise ConnectorNotConfiguredError("set the Google OAuth client and token keys")
    action = event.payload.get("action")
    if action == "sync":
        source_id, kind = event.payload.get("source_id"), event.payload.get("kind", "poll")
        if not (isinstance(source_id, str) and isinstance(kind, str)):
            return
        kind_of_source = source_type(deps.engine, event.user_id, UUID(source_id))
        if kind_of_source == "gmail_mailbox":
            if deps.gmail is None:
                raise ConnectorNotConfiguredError("set the Google OAuth client and token keys")
            sync_gmail_source(
                deps.engine,
                deps.gmail,
                deps.objects,
                deps.clock,
                user_id=event.user_id,
                source_id=UUID(source_id),
                kind=kind,
            )
        elif kind_of_source == "gdrive_file":
            if deps.drive is None:
                raise ConnectorNotConfiguredError("set the Google OAuth client and token keys")
            sync_drive_source(
                deps.engine,
                deps.drive,
                deps.objects,
                deps.clock,
                user_id=event.user_id,
                source_id=UUID(source_id),
                kind=kind,
            )
        else:
            sync_source(
                deps.engine,
                deps.calendar,
                deps.clock,
                user_id=event.user_id,
                source_id=UUID(source_id),
                kind=kind,
            )
    elif action == "revoke":
        account_id = event.payload.get("account_id")
        if isinstance(account_id, str):
            revoke_account(
                deps.engine, deps.calendar, user_id=event.user_id, account_id=UUID(account_id)
            )


CONSUMERS: dict[EventType, list[tuple[str, Consumer]]] = {
    EventType.SOURCE_ITEM_CHANGED: [("parser", _parse)],
    EventType.CHUNKS_CREATED: [("chroma_projector", _project)],
    EventType.DOCUMENT_VERSION_PARSED: [("extractor", _extract)],
    EventType.DELETION_REQUESTED: [("deletion_coordinator", _delete)],
    EventType.SOURCE_CONNECTION_CHANGED: [("calendar_connector", _calendar)],
}


def _processed(deps: WorkerDeps, consumer: str, event: EventEnvelope) -> bool:
    with tenant_transaction(deps.engine, event.user_id) as session:
        return session.get(ConsumerOffset, (consumer, event.event_id)) is not None


def _mark(deps: WorkerDeps, consumer: str, event: EventEnvelope) -> None:
    with tenant_transaction(deps.engine, event.user_id) as session:
        session.execute(
            insert(ConsumerOffset)
            .values(
                consumer=consumer,
                event_id=event.event_id,
                user_id=event.user_id,
                processed_at=deps.clock.now(),
            )
            .on_conflict_do_nothing()
        )


def dispatch(deps: WorkerDeps, event: EventEnvelope) -> list[str]:
    """Run every consumer of ``event`` that hasn't processed it. Returns the consumers run."""
    ran = []
    with trace_scope(event.trace_id):
        for name, consumer in CONSUMERS.get(event.event_type, []):
            if _processed(deps, name, event):
                WORKER_EVENTS.labels(event.event_type.value, name, "skipped").inc()
                continue
            try:
                consumer(deps, event)
            except Exception:
                WORKER_EVENTS.labels(event.event_type.value, name, "failed").inc()
                # Codes only: the error field names the exception class, never its text.
                log.warning("%s failed on %s", name, event.event_type.value, exc_info=True)
                raise
            _mark(deps, name, event)
            WORKER_EVENTS.labels(event.event_type.value, name, "done").inc()
            lag = (deps.clock.now() - event.occurred_at).total_seconds()
            PROJECTION_LAG.labels(name).observe(max(lag, 0.0))
            log.info("%s handled %s (lag %.0f ms)", name, event.event_type.value, lag * 1000)
            ran.append(name)
    return ran
