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
from autonoetic.config.settings import Settings
from autonoetic.connectors.sdk.runner import SyncOutcome
from autonoetic.contacts.service import ContactsRuntime, sync_contacts_source
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import ConsumerOffset
from autonoetic.deletion.service import DeletionIncompleteError, run_deletion
from autonoetic.drive.service import DriveRuntime, source_type
from autonoetic.drive.service import sync_source as sync_drive_source
from autonoetic.extraction.prompt import PROMPT_VERSION as EXTRACTION_PROMPT_VERSION
from autonoetic.extraction.service import extract_document_version
from autonoetic.github.service import GitHubRuntime, sync_github_source
from autonoetic.gmail.service import GmailRuntime
from autonoetic.gmail.service import sync_source as sync_gmail_source
from autonoetic.ingestion.objects import ObjectStore
from autonoetic.llm_gateway import DEFAULT_ROUTES, LlmGateway
from autonoetic.llm_gateway.adapters.stub import StubAdapter
from autonoetic.metrics import PROJECTION_LAG, WORKER_EVENTS
from autonoetic.observability import trace_scope
from autonoetic.parsing.service import parse_document_version
from autonoetic.projection.chunks import project_version
from autonoetic.projection.embedding_versions import live_model_versions
from autonoetic.projection.embeddings import Embedder
from autonoetic.projection.graph.drain import drain_user
from autonoetic.projection.graph.repository import GraphRepository
from autonoetic.projection.vector_store import VectorStore
from autonoetic.push.channels import (
    PushConfig,
    PushRuntimes,
    ensure_push_channel,
    maintain_channel,
    stop_account_channels,
    stop_channel,
)
from autonoetic.suggestions.detector import Detection, DetectorVersion
from autonoetic.suggestions.generator import GeneratorVersion
from autonoetic.tasks.service import TasksRuntime, sync_tasks_source
from autonoetic.timing.config import TimingVersion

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
    tasks: TasksRuntime | None = None  # None where Google isn't configured (MVP3 M3-02)
    contacts: ContactsRuntime | None = None  # None where Google isn't configured (MVP3 M3-03)
    github: GitHubRuntime | None = None  # None where the GitHub App isn't configured (M3-04)
    push: PushConfig | None = None  # None: push is off (no public webhook URL), polling only
    graph: GraphRepository | None = None  # None or disabled: capability.graph is off
    injection_scan: str = "email"  # AUTONOETIC_INJECTION_SCAN: "all" checks every chunk
    extraction_prompt_version: str = EXTRACTION_PROMPT_VERSION
    extraction_steps: frozenset[str] = frozenset()  # AUTONOETIC_EXTRACTION_STEPS
    extraction_value_pass: bool = False  # AUTONOETIC_EXTRACTION_VALUE_PASS
    extraction_email_section: str = "off"  # AUTONOETIC_EXTRACTION_EMAIL_SECTION
    extraction_relations: str = "off"  # AUTONOETIC_EXTRACTION_RELATIONS
    extraction_commitments: str = "1"  # AUTONOETIC_EXTRACTION_COMMITMENTS
    # The proactive stages default as Settings does (v1 since M3-26), so a WorkerDeps built
    # without them runs what the product runs; the workers pass the configured values.
    need_detector: DetectorVersion = Settings.model_fields["need_detector"].default
    # The background delivery after a detection pass (MVP3 M3-13) needs both v1.
    timing_engine: TimingVersion = Settings.model_fields["timing_engine"].default
    suggestion_generator: GeneratorVersion = Settings.model_fields["suggestion_generator"].default

    @property
    def detection(self) -> Detection:
        return Detection(self.need_detector, self.graph)

    def push_runtimes(self) -> PushRuntimes:
        return PushRuntimes(self.push, calendar=self.calendar, drive=self.drive, gmail=self.gmail)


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
        injection_scan=deps.injection_scan,
        prompt_version=deps.extraction_prompt_version,
        extraction_steps=deps.extraction_steps,
        value_pass=deps.extraction_value_pass,
        email_section=deps.extraction_email_section,
        relations=deps.extraction_relations,
        commitments=deps.extraction_commitments,
    )


def _refresh_briefs(deps: WorkerDeps, event: EventEnvelope) -> None:
    """The brief change trigger (MVP2 8): after extraction, briefs for meetings in the next
    72 hours that the new version changes are remade."""
    from autonoetic.briefs.triggers import refresh_after_version

    gateway = deps.gateway or LlmGateway(
        adapters={"stub": StubAdapter()}, routes=DEFAULT_ROUTES, clock=deps.clock
    )
    refresh_after_version(
        deps.engine,
        gateway,
        deps.clock,
        user_id=event.user_id,
        document_version_id=event.aggregate_id,
    )


def _delete(deps: WorkerDeps, event: EventEnvelope) -> None:
    outcome = run_deletion(
        deps.engine,
        deps.objects,
        deps.vectors,
        user_id=event.user_id,
        request_id=event.aggregate_id,
        # Every live embedding model's collections (REQ-4.3-13): during a model change the
        # user's vectors are in both the active and the new model's collections.
        model_versions=live_model_versions(deps.engine, deps.embedder),
        now=deps.clock.now(),
        graph=deps.graph,
    )
    if outcome.status not in ("completed", "missing"):
        # Not recorded as processed: the delivery is retried until verification passes.
        raise DeletionIncompleteError(f"residue after deletion: {outcome.residue}")


class ConnectorNotConfiguredError(Exception):
    """A connector request arrived but this worker has no Google configuration."""


def _calendar(deps: WorkerDeps, event: EventEnvelope) -> None:
    """Google sync requests (schedule, selection or pick, manual refresh, push), push channel
    upkeep, and disconnect revocations. The consumer keeps its MVP 1 name; it runs every Google
    connector, routed by the source's type (a picked Drive file, a Gmail mailbox, a task list,
    the contacts or a calendar). A GitHub repository's sync (MVP3 M3-04) comes the same way
    and needs only the GitHub App configured."""
    action = event.payload.get("action")
    if action == "sync" and _github_sync(deps, event):
        return
    if deps.calendar is None:
        raise ConnectorNotConfiguredError("set the Google OAuth client and token keys")
    if action == "sync":
        source_id, kind = event.payload.get("source_id"), event.payload.get("kind", "poll")
        if not (isinstance(source_id, str) and isinstance(kind, str)):
            return
        outcome = _sync(deps, event.user_id, UUID(source_id), kind)
        if outcome is not None and outcome.status in ("succeeded", "partial"):
            _push_upkeep(deps, event.user_id, UUID(source_id))
    elif action == "watch":
        source_id = event.payload.get("source_id")
        if isinstance(source_id, str):
            ensure_push_channel(
                deps.engine,
                deps.push_runtimes(),
                deps.clock,
                user_id=event.user_id,
                source_id=UUID(source_id),
            )
    elif action == "push_channel":
        channel_row_id = event.payload.get("channel_row_id")
        if isinstance(channel_row_id, str):
            maintain_channel(
                deps.engine,
                deps.push_runtimes(),
                deps.clock,
                user_id=event.user_id,
                channel_row_id=UUID(channel_row_id),
            )
    elif action == "stop_channel":
        channel_row_id, resource_id = (
            event.payload.get("channel_row_id"),
            event.payload.get("resource_id"),
        )
        if isinstance(channel_row_id, str):
            stop_channel(
                deps.engine,
                deps.push_runtimes(),
                deps.clock,
                user_id=event.user_id,
                channel_row_id=UUID(channel_row_id),
                resource_id=resource_id if isinstance(resource_id, str) else None,
                force=True,
            )
    elif action == "revoke":
        account_id = event.payload.get("account_id")
        if isinstance(account_id, str):
            # Channels first, while the grant still works (also after push was turned off).
            stop_account_channels(
                deps.engine,
                deps.push_runtimes(),
                deps.clock,
                user_id=event.user_id,
                account_id=UUID(account_id),
            )
            revoke_account(
                deps.engine, deps.calendar, user_id=event.user_id, account_id=UUID(account_id)
            )


def _github_sync(deps: WorkerDeps, event: EventEnvelope) -> bool:
    """Run the request if it is a GitHub repository's; False for any other source."""
    source_id, kind = event.payload.get("source_id"), event.payload.get("kind", "poll")
    if not (isinstance(source_id, str) and isinstance(kind, str)):
        return False
    if source_type(deps.engine, event.user_id, UUID(source_id)) != "github_repo":
        return False
    if deps.github is None:
        raise ConnectorNotConfiguredError("set the GitHub App ID, slug, private key and client")
    sync_github_source(
        deps.engine,
        deps.github,
        deps.clock,
        user_id=event.user_id,
        source_id=UUID(source_id),
        kind=kind,
    )
    return True


def _sync(deps: WorkerDeps, user_id: UUID, source_id: UUID, kind: str) -> SyncOutcome | None:
    if deps.calendar is None:
        raise ConnectorNotConfiguredError("set the Google OAuth client and token keys")
    kind_of_source = source_type(deps.engine, user_id, source_id)
    if kind_of_source == "contacts":
        if deps.contacts is None:
            raise ConnectorNotConfiguredError("set the Google OAuth client and token keys")
        return sync_contacts_source(
            deps.engine, deps.contacts, deps.clock, user_id=user_id, source_id=source_id, kind=kind
        )
    if kind_of_source == "gtasks_list":
        if deps.tasks is None:
            raise ConnectorNotConfiguredError("set the Google OAuth client and token keys")
        return sync_tasks_source(
            deps.engine, deps.tasks, deps.clock, user_id=user_id, source_id=source_id, kind=kind
        )
    if kind_of_source == "gmail_mailbox":
        if deps.gmail is None:
            raise ConnectorNotConfiguredError("set the Google OAuth client and token keys")
        return sync_gmail_source(
            deps.engine,
            deps.gmail,
            deps.objects,
            deps.clock,
            user_id=user_id,
            source_id=source_id,
            kind=kind,
        )
    if kind_of_source == "gdrive_file":
        if deps.drive is None:
            raise ConnectorNotConfiguredError("set the Google OAuth client and token keys")
        return sync_drive_source(
            deps.engine,
            deps.drive,
            deps.objects,
            deps.clock,
            user_id=user_id,
            source_id=source_id,
            kind=kind,
        )
    return sync_source(
        deps.engine, deps.calendar, deps.clock, user_id=user_id, source_id=source_id, kind=kind
    )


def _push_upkeep(deps: WorkerDeps, user_id: UUID, source_id: UUID) -> None:
    """After a sync: open the source's push channel if it wants one and has none (or stop one
    it no longer wants). Push is an optimisation over polling, so a failure here is logged and
    never fails the sync event."""
    if deps.push is None:
        return
    try:
        ensure_push_channel(
            deps.engine, deps.push_runtimes(), deps.clock, user_id=user_id, source_id=source_id
        )
    except Exception as exc:  # noqa: BLE001 - polling covers the source whatever happens here
        log.warning("push channel upkeep failed after a sync: %s", type(exc).__name__)


def _project_graph(deps: WorkerDeps, event: EventEnvelope) -> None:
    """Bring the event's user's graph in line with PostgreSQL (MVP2 3). Neo4j off or down is
    not a failure: the projector records the backlog as pending and the drain finishes it."""
    if deps.graph is None or not deps.graph.enabled:
        return
    # Once the graph is in line, deletions Neo4j could not verify earlier are counted again.
    drain_user(deps.engine, deps.graph, user_id=event.user_id, now=deps.clock.now())


class FeedbackHandlerFailedError(Exception):
    """A feedback event's handler failed and it is still pending: delivered again with backoff
    (the task's retries) until it is applied, rejected or dead-lettered."""


def _feedback(deps: WorkerDeps, event: EventEnvelope) -> None:
    """``feedback.accepted`` (REQ-4.17-07): one attempt at the event's typed handler, outside
    the event's own transaction. An event already applied, rejected or dead is left as it is.
    Still pending after a failed attempt raises, so the delivery is retried with backoff; the
    event counts its own attempts and is dead-lettered after its last, which ends the retries."""
    from autonoetic.feedback.handlers import HandlerContext, MissingFeedbackError, attempt

    feedback_id = event.payload.get("feedback_id")
    if not isinstance(feedback_id, str):
        return
    ctx = HandlerContext(embedder=lambda: deps.embedder, timing_engine=deps.timing_engine)
    try:
        done = attempt(deps.engine, event.user_id, UUID(feedback_id), ctx, deps.clock.now())
    except MissingFeedbackError:
        return  # deleted with its conversation: nothing left to apply
    if done.status == "pending":
        raise FeedbackHandlerFailedError(feedback_id)


CONSUMERS: dict[EventType, list[tuple[str, Consumer]]] = {
    EventType.SOURCE_ITEM_CHANGED: [("parser", _parse)],
    EventType.CHUNKS_CREATED: [("chroma_projector", _project)],
    # Briefs after extraction: the facts the new version states are in place by then.
    EventType.DOCUMENT_VERSION_PARSED: [
        ("extractor", _extract),
        ("brief_refresher", _refresh_briefs),
    ],
    EventType.DELETION_REQUESTED: [("deletion_coordinator", _delete)],
    EventType.SOURCE_CONNECTION_CHANGED: [("calendar_connector", _calendar)],
    EventType.FEEDBACK_ACCEPTED: [("feedback_handler", _feedback)],
}


def _behaviour_trigger(deps: WorkerDeps, event: EventEnvelope) -> None:
    """A change to the user's activity runs their behaviour refresh soon (MVP3 M3-07,
    REQ-4.14-02: within 5 minutes)."""
    from autonoetic.behaviour.triggers import on_event

    on_event(deps.engine, event, now=deps.clock.now())


# Events that can change a user's activity (``behaviour/triggers.py``), on the main queue.
BEHAVIOUR_EVENTS = frozenset(
    {EventType.SOURCE_ITEM_CHANGED, EventType.SOURCE_ITEM_DELETED, EventType.TASK_CHANGED}
)


def _planning_trigger(deps: WorkerDeps, event: EventEnvelope) -> None:
    """A deadline change or newly free time records a planning trigger (MVP3 M3-08,
    REQ-4.13-05); the user's ``plan_upkeep`` job then plans once."""
    from autonoetic.plans.triggers import on_event

    on_event(deps.engine, event, now=deps.clock.now())


# Events that can trigger planning (``plans/triggers.py``), on the main queue.
PLANNING_EVENTS = frozenset(
    {
        EventType.MILESTONE_CHANGED,
        EventType.TASK_CHANGED,
        EventType.SOURCE_ITEM_CHANGED,
        EventType.SOURCE_ITEM_DELETED,
    }
)


def _detect_needs(deps: WorkerDeps, event: EventEnvelope) -> None:
    """The change trigger of Need Detector v1 (MVP3 M3-10): the rules this event can affect.
    A pass that changed a need delivers what is due now (M3-13, PERF-05)."""
    from autonoetic.notifications.delivery import after_detection
    from autonoetic.suggestions.needs.triggers import on_event

    now = deps.clock.now()
    outcome = on_event(deps.engine, event, now=now, graph=deps.graph)
    after_detection(
        deps.engine,
        user_id=event.user_id,
        now=now,
        outcome=outcome,
        detection=deps.detection,
        timing=deps.timing_engine,
        generator=deps.suggestion_generator,
    )


# Added while AUTONOETIC_NEED_DETECTOR is "v1" (suggestions/needs/triggers.py says which need
# types each event can affect; ``consumers_for`` says on which queue).
NEED_EVENTS = frozenset(
    {
        EventType.SOURCE_ITEM_CHANGED,
        EventType.SOURCE_ITEM_DELETED,
        EventType.FACT_VERSION_CREATED,
        EventType.FACT_SUPERSEDED,
        EventType.FACT_DISPUTED,
        EventType.FACT_DELETED,
        EventType.CONFLICT_OPENED,
        EventType.CONFLICT_RESOLVED,
        EventType.GOAL_CREATED,
        EventType.GOAL_STATUS_CHANGED,
        EventType.MILESTONE_CHANGED,
        EventType.TASK_CHANGED,
        EventType.PLAN_SESSION_DECIDED,
        EventType.PLAN_STATUS_CHANGED,
    }
)


# Events that change what the graph should hold (mvp2/README.md §7.4). They also go to the
# Celery queue ``graph``, where the graph worker runs these consumers (``dispatch_graph``).
GRAPH_EVENTS = frozenset(
    {
        EventType.SOURCE_ITEM_CHANGED,
        EventType.SOURCE_ITEM_DELETED,
        EventType.EXTRACTION_PROPOSED,
        EventType.ENTITY_CREATED,
        EventType.ENTITY_MERGED,
        EventType.ENTITY_UNMERGED,
        EventType.FACT_VERSION_CREATED,
        EventType.FACT_SUPERSEDED,
        EventType.FACT_DISPUTED,
        EventType.FACT_DELETED,
        EventType.RELATIONSHIP_VERSION_CREATED,
        EventType.DELETION_COMPLETED,
    }
)
GRAPH_CONSUMERS: dict[EventType, list[tuple[str, Consumer]]] = {
    event_type: [("graph_projector", _project_graph)] for event_type in GRAPH_EVENTS
}


def _detects_after_projection(deps: WorkerDeps, event_type: EventType) -> bool:
    """The detector reads the graph, so for an event that changes it, it runs once the graph
    worker has projected that event. On the main queue it would read the graph from before."""
    return event_type in GRAPH_EVENTS and deps.graph is not None and deps.graph.enabled


def consumers_for(
    deps: WorkerDeps, event_type: EventType, *, graph_queue: bool = False
) -> list[tuple[str, Consumer]]:
    """The consumers of an event type, in order, on the main queue or on queue ``graph``."""
    found = (GRAPH_CONSUMERS if graph_queue else CONSUMERS).get(event_type, [])
    if not graph_queue and event_type in BEHAVIOUR_EVENTS:
        found = [*found, ("behaviour_trigger", _behaviour_trigger)]
    if not graph_queue and event_type in PLANNING_EVENTS:
        found = [*found, ("planning_trigger", _planning_trigger)]
    if (
        deps.need_detector == "v1"
        and event_type in NEED_EVENTS
        and _detects_after_projection(deps, event_type) is graph_queue
    ):
        return [*found, ("need_detector", _detect_needs)]
    return found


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


def dispatch(deps: WorkerDeps, event: EventEnvelope, *, graph_queue: bool = False) -> list[str]:
    """Run every consumer of ``event`` that hasn't processed it. Returns the consumers run."""
    ran = []
    with trace_scope(event.trace_id):
        for name, consumer in consumers_for(deps, event.event_type, graph_queue=graph_queue):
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


def dispatch_graph(deps: WorkerDeps, event: EventEnvelope) -> list[str]:
    """The graph worker's consumers (queue ``graph``) for ``event``."""
    return dispatch(deps, event, graph_queue=True)
