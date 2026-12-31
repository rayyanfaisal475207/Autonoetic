"""Document deletion (Spec §14.8; implementation plan "Deletion orchestration (C29)").

1. **Request** (API, one transaction):
   * the item becomes ``deleted``, so ``chunk_eligible`` blocks every chunk at once;
   * content-hash and provider-item tombstones are written, so a re-upload asks for confirmation;
   * a ``deletion_requests`` row with one task per store, an audit row and a ``deletion.requested``
     outbox event are added.
2. **Coordinator** (worker, consumer of ``deletion.requested``): computes targets from
   PostgreSQL at run time, so chunks or vectors created by a parse or projection still in flight
   are included. It removes vectors, then the item's graph nodes (MVP2 3: its Document or
   calendar Events, with their relationships), then objects, then canonical rows, and verifies
   each store. With the graph capability off the graph has nothing to remove; with Neo4j down
   its residue is unknown and counted as residue (``autonoetic.deletion.graph``).
3. **Verification (E12)**: the request is ``completed`` only when every store reports zero
   residue. Otherwise it is ``partially_failed`` and the worker retries. Steps already done are
   skipped, and deleting something already gone is harmless.

**Source scope** (REQ-4.21-01, REQ-4.2-14): "delete this source's data", from a connector's
Stop and Delete or ``POST /sources/{id}/deletion``. One transaction stops collection, blocks
the source (``delete_requested``, ``deleting``) and every item in it, and queues one
``source`` request with one ``item`` request per item. The item requests carry ``parent`` and
no event of their own: the coordinator runs them from the source request, adds any item that
arrived meanwhile, and completes the source request only when every item request is verified
at zero residue and the source has no item left. Its tasks and residue are its items' totals.
The source row stays, with its policy, so the connector can collect again afresh; the upload
source, which has no connector, is reopened when it is empty.

**Retry** (REQ-4.21-01): the worker retries an incomplete request by itself; the user may also
ask for it (``retry_deletion``), which queues the request again.

The audit log, the tombstones and the deletion records themselves are kept. They hold IDs and
hashes only.
"""

import hashlib
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from autonoetic_contracts.events import EventEnvelope, EventType
from autonoetic_contracts.ids import uuid7
from sqlalchemy import Engine, delete, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from autonoetic.answers.cleanup import citation_residue, redact_item_answers
from autonoetic.behaviour.cleanup import behaviour_residue, remove_item_activity
from autonoetic.briefing.service import briefing_residue
from autonoetic.briefing.service import forget_item as forget_item_briefings
from autonoetic.briefs.store import brief_residue
from autonoetic.briefs.store import redact_item as redact_item_briefs
from autonoetic.calendar.cleanup import calendar_residue, remove_item_calendar
from autonoetic.contacts.cleanup import contact_residue, remove_item_contacts
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import (
    Artifact,
    ChunkRow,
    DeletionRequest,
    DeletionTask,
    DocumentVersion,
    EmbeddingRef,
    GmailAttachment,
    GmailLabelChange,
    GmailMessage,
    IdentityObservation,
    Source,
    SourceItem,
    Tombstone,
)
from autonoetic.db.outbox import add_event
from autonoetic.db.stored_responses import forget_stored_responses
from autonoetic.deletion import graph as graph_store
from autonoetic.feedback.store import remove_item_weights, weight_residue
from autonoetic.github.cleanup import github_residue, remove_item_github
from autonoetic.goals.cleanup import goal_residue, remove_item_goals
from autonoetic.ingestion.objects import ObjectStore
from autonoetic.memory.cleanup import memory_residue, remove_item_memory
from autonoetic.plans.cleanup import plan_residue
from autonoetic.policy.audit import Actor, write_audit
from autonoetic.policy.context import AuthContext
from autonoetic.projection.graph.repository import GraphRepository
from autonoetic.projection.vector_store import VectorStore, chunk_collection
from autonoetic.suggestions.service import suggestion_residue, withdraw_item
from autonoetic.tasks.cleanup import remove_item_tasks, task_residue

STORES = ("chroma", "neo4j", "object", "postgres")


class DeletionTargetNotFoundError(Exception):
    pass


def _event(
    event_type: EventType,
    user_id: UUID,
    request_id: UUID,
    now: datetime,
    payload: dict[str, Any],
    *,
    version: int | None = None,
) -> EventEnvelope:
    return EventEnvelope.create(
        event_id=uuid7(now),
        event_type=event_type,
        user_id=user_id,
        aggregate_type="deletion_request",
        aggregate_id=request_id,
        aggregate_version=version or (1 if event_type is EventType.DELETION_REQUESTED else 2),
        occurred_at=now,
        payload=payload,
    )


def _tombstone(session: Session, user_id: UUID, kind: str, key_hash: str, now: datetime) -> None:
    session.execute(
        insert(Tombstone)
        .values(
            id=uuid7(now),
            user_id=user_id,
            kind=kind,
            key_hash=key_hash,
            reason="user_delete",
            created_at=now,
        )
        .on_conflict_do_nothing(index_elements=["user_id", "kind", "key_hash"])
    )


def _block_item(session: Session, user_id: UUID, item: SourceItem, now: datetime) -> None:
    """The item becomes ``deleted`` (``chunk_eligible`` blocks every chunk at once) and its
    content-hash and provider-item tombstones are written (a re-upload asks first)."""
    item.status = "deleted"
    item.row_version += 1
    for sha in session.scalars(select(Artifact.sha256).where(Artifact.source_item_id == item.id)):
        _tombstone(session, user_id, "content_hash", sha, now)
    provider_hash = hashlib.sha256(f"{item.source_id}:{item.provider_item_id}".encode()).hexdigest()
    _tombstone(session, user_id, "provider_item", provider_hash, now)


def _new_request(
    session: Session,
    user_id: UUID,
    *,
    scope: str,
    target: str,
    now: datetime,
    report: dict[str, Any] | None = None,
    emit: bool = True,
) -> DeletionRequest:
    """A ``pending`` request with one task per store and, unless a parent runs it, its
    ``deletion.requested`` event."""
    request = DeletionRequest(
        id=uuid7(now),
        user_id=user_id,
        scope=scope,
        target=target,
        requested_at=now,
        status="pending",
        report=report or {},
    )
    session.add(request)
    session.flush()
    for store in STORES:
        session.add(
            DeletionTask(
                id=uuid7(now),
                user_id=user_id,
                request_id=request.id,
                store=store,
                status="pending",
                removed=0,
                attempts=0,
                verified=False,
                updated_at=now,
            )
        )
    if emit:
        _queue(session, user_id, request, now)
    return request


def _queue(session: Session, user_id: UUID, request: DeletionRequest, now: datetime) -> None:
    """Emit ``deletion.requested``. Each queueing of the same request (a retry) is its own
    event: the version counts them, so the outbox's idempotency key stays unique."""
    report = dict(request.report or {})
    queued = int(report.get("queued", 0)) + 1
    request.report = {**report, "queued": queued}
    add_event(
        session,
        _event(
            EventType.DELETION_REQUESTED,
            user_id,
            request.id,
            now,
            {
                "deletion_request_id": str(request.id),
                "scope": request.scope,
                "target": request.target,
            },
            version=queued,
        ),
        created_at=now,
    )


def request_document_deletion(
    engine: Engine, ctx: AuthContext, item_id: UUID, *, now: datetime
) -> UUID:
    """Block the document now and queue its cleanup. Repeating the request returns the same ID."""
    with tenant_transaction(engine, ctx.user_id) as session:
        item = session.get(SourceItem, item_id, with_for_update=True)
        if item is None:
            raise DeletionTargetNotFoundError(str(item_id))
        existing = session.scalar(
            select(DeletionRequest.id).where(
                DeletionRequest.scope == "item", DeletionRequest.target == str(item_id)
            )
        )
        if item.status == "deleted" and existing is not None:
            return existing
        _block_item(session, ctx.user_id, item, now)
        forget_stored_responses(session, ctx.user_id)
        request = _new_request(session, ctx.user_id, scope="item", target=str(item_id), now=now)
        write_audit(
            session,
            at=now,
            actor=Actor.USER,
            action="document.deletion_requested",
            user_id=ctx.user_id,
            target_type="source_item",
            target_id=str(item_id),
            details={"deletion_request_id": str(request.id)},
        )
        return request.id


def _live_items(session: Session, source_id: UUID) -> list[SourceItem]:
    return list(
        session.scalars(
            select(SourceItem)
            .where(SourceItem.source_id == source_id, SourceItem.status != "deleted")
            .order_by(SourceItem.id)
            .with_for_update()
        )
    )


def _adopt_items(
    session: Session, user_id: UUID, parent: DeletionRequest, source_id: UUID, now: datetime
) -> list[str]:
    """Block every item of the source not yet blocked and give it an item request run by
    ``parent``. Returns the new item requests' IDs."""
    added: list[str] = []
    for item in _live_items(session, source_id):
        _block_item(session, user_id, item, now)
        child = _new_request(
            session,
            user_id,
            scope="item",
            target=str(item.id),
            now=now,
            report={"parent": str(parent.id)},
            emit=False,
        )
        added.append(str(child.id))
    return added


def queue_source_deletion(
    session: Session, user_id: UUID, source: Source, *, now: datetime, actor: Actor = Actor.USER
) -> UUID:
    """Stop collecting the source, block it and its items now, and queue their deletion, in the
    caller's transaction. Asking again while a request for the source is unfinished returns it
    (with any item that arrived since added to it)."""
    source.connection_status = "disconnected"
    source.collection_stopped_at = source.collection_stopped_at or now
    source.retained_data_policy = "delete_requested"
    source.retrieval_blocked_reason = "deleting"
    source.row_version += 1
    forget_stored_responses(session, user_id)
    open_request = session.scalar(
        select(DeletionRequest)
        .where(
            DeletionRequest.scope == "source",
            DeletionRequest.target == str(source.id),
            DeletionRequest.status != "completed",
        )
        .order_by(DeletionRequest.requested_at.desc())
        .limit(1)
        .with_for_update()
    )
    parent = open_request or _new_request(
        session, user_id, scope="source", target=str(source.id), now=now, report={"children": []}
    )
    children = list((parent.report or {}).get("children", []))
    children += _adopt_items(session, user_id, parent, source.id, now)
    parent.report = {**(parent.report or {}), "children": children}
    if open_request is not None and open_request.status == "partially_failed":
        _queue(session, user_id, open_request, now)
    write_audit(
        session,
        at=now,
        actor=actor,
        action="source.deletion_requested",
        user_id=user_id,
        target_type="source",
        target_id=str(source.id),
        details={"deletion_request_id": str(parent.id), "items": len(children)},
    )
    return parent.id


def source_deletion_pending(session: Session, source_id: UUID) -> bool:
    """A source request for the source is unfinished, or one of its items is still blocked:
    collecting it again must wait, or the new sync would meet the doomed items."""
    unfinished = session.scalar(
        select(DeletionRequest.id)
        .where(
            DeletionRequest.scope == "source",
            DeletionRequest.target == str(source_id),
            DeletionRequest.status != "completed",
        )
        .limit(1)
    )
    blocked = session.scalar(
        select(SourceItem.id)
        .where(SourceItem.source_id == source_id, SourceItem.status == "deleted")
        .limit(1)
    )
    return unfinished is not None or blocked is not None


def request_source_deletion(
    engine: Engine, ctx: AuthContext, source_id: UUID, *, now: datetime
) -> UUID:
    """``POST /sources/{id}/deletion``: delete the source's data (REQ-4.21-01)."""
    with tenant_transaction(engine, ctx.user_id) as session:
        source = session.get(Source, source_id, with_for_update=True)
        if source is None:
            raise DeletionTargetNotFoundError(str(source_id))
        return queue_source_deletion(session, ctx.user_id, source, now=now)


class DeletionNotRetryableError(Exception):
    """Only an unfinished item or source request can be retried."""


RETRYABLE_SCOPES = frozenset({"item", "source"})


def retry_deletion(engine: Engine, ctx: AuthContext, request_id: UUID, *, now: datetime) -> str:
    """The user's retry (REQ-4.21-01): queue an incomplete request again. An item request run
    by a source request is retried through its parent."""
    with tenant_transaction(engine, ctx.user_id) as session:
        request = session.get(DeletionRequest, request_id, with_for_update=True)
        if request is None:
            raise DeletionTargetNotFoundError(str(request_id))
        parent_id = (request.report or {}).get("parent")
        if parent_id is not None:
            parent = session.get(DeletionRequest, UUID(parent_id), with_for_update=True)
            if parent is not None:
                request = parent
        if request.scope not in RETRYABLE_SCOPES or request.status == "completed":
            raise DeletionNotRetryableError(request.status)
        _queue(session, ctx.user_id, request, now)
        write_audit(
            session,
            at=now,
            actor=Actor.USER,
            action="deletion.retry_requested",
            user_id=ctx.user_id,
            target_type="deletion_request",
            target_id=str(request.id),
            details={"status": request.status},
        )
        return request.status


@dataclass(frozen=True)
class Targets:
    version_ids: list[UUID]
    chunk_ids: list[str]
    object_keys: list[str]
    collections: list[str]


def _targets(session: Session, item_id: UUID, user_id: UUID, model_versions: list[str]) -> Targets:
    version_ids = list(
        session.scalars(select(DocumentVersion.id).where(DocumentVersion.source_item_id == item_id))
    )
    chunk_ids = (
        [
            str(c)
            for c in session.scalars(
                select(ChunkRow.id).where(ChunkRow.document_version_id.in_(version_ids))
            )
        ]
        if version_ids
        else []
    )
    object_keys = list(
        session.scalars(select(Artifact.object_key).where(Artifact.source_item_id == item_id))
    )
    collections = (
        set(
            session.scalars(
                select(EmbeddingRef.collection).where(
                    EmbeddingRef.owner_type == "chunk",
                    EmbeddingRef.owner_id.in_([UUID(c) for c in chunk_ids]),
                )
            )
        )
        if chunk_ids
        else set()
    )
    collections.update(chunk_collection(user_id, m) for m in model_versions)
    return Targets(version_ids, chunk_ids, object_keys, sorted(collections))


def residue(
    engine: Engine,
    objects: ObjectStore,
    vectors: VectorStore,
    *,
    user_id: UUID,
    item_id: UUID,
    chunk_ids: list[str],
    object_keys: list[str],
    collections: list[str],
    graph: GraphRepository | None = None,
    graph_targets: list[graph_store.Target] | None = None,
) -> dict[str, int | None]:
    """E12: what is still retrievable anywhere for the deleted item. Must be all zero.
    ``neo4j`` is ``None`` when the graph could not be asked (unknown, never zero)."""
    with tenant_transaction(engine, user_id) as session:
        versions = list(
            session.scalars(
                select(DocumentVersion.id).where(DocumentVersion.source_item_id == item_id)
            )
        )
        postgres = (
            memory_residue(session, item_id)
            + citation_residue(session, item_id)
            + suggestion_residue(session, item_id)
            + brief_residue(session, item_id)
            + briefing_residue(session, item_id)
            + goal_residue(session, item_id)
            + plan_residue(session, item_id)
            + behaviour_residue(session, item_id)
            + task_residue(session, item_id)
            + contact_residue(session, item_id)
            + github_residue(session, item_id)
            + calendar_residue(session, item_id)
            + weight_residue(session, item_id, [UUID(c) for c in chunk_ids])
            + int(
                session.scalar(
                    select(func.count()).select_from(SourceItem).where(SourceItem.id == item_id)
                )
                or 0
            )
            + len(versions)
            + int(
                session.scalar(
                    select(func.count())
                    .select_from(Artifact)
                    .where(Artifact.source_item_id == item_id)
                )
                or 0
            )
            + int(
                session.scalar(
                    select(func.count())
                    .select_from(IdentityObservation)
                    .where(IdentityObservation.source_item_id == item_id)
                )
                or 0
            )
            + _gmail_residue(session, item_id)
            + int(
                session.scalar(
                    select(func.count())
                    .select_from(ChunkRow)
                    .where(ChunkRow.id.in_([UUID(c) for c in chunk_ids]))
                )
                or 0
                if chunk_ids
                else 0
            )
            + int(
                session.scalar(
                    select(func.count())
                    .select_from(EmbeddingRef)
                    .where(EmbeddingRef.owner_id.in_([UUID(c) for c in chunk_ids]))
                )
                or 0
                if chunk_ids
                else 0
            )
        )
    chroma = sum(len(vectors.get(c, chunk_ids)) for c in collections) if chunk_ids else 0
    stored = sum(1 for key in object_keys if objects.exists(key))
    nodes = graph_store.residue(graph, user_id, graph_targets or [])
    return {"postgres": postgres, "chroma": chroma, "neo4j": nodes, "object": stored}


@dataclass(frozen=True)
class DeletionOutcome:
    status: str
    residue: dict[str, int]


def run_deletion(
    engine: Engine,
    objects: ObjectStore,
    vectors: VectorStore,
    *,
    user_id: UUID,
    request_id: UUID,
    model_versions: list[str],
    now: datetime,
    graph: GraphRepository | None = None,
) -> DeletionOutcome:
    with tenant_transaction(engine, user_id) as session:
        request = session.get(DeletionRequest, request_id)
        if request is None or request.status == "completed":
            return DeletionOutcome(request.status if request else "missing", {})
        scope = request.scope
    if scope == "source":
        return _run_source(
            engine,
            objects,
            vectors,
            user_id=user_id,
            request_id=request_id,
            model_versions=model_versions,
            now=now,
            graph=graph,
        )
    return _run_item(
        engine,
        objects,
        vectors,
        user_id=user_id,
        request_id=request_id,
        model_versions=model_versions,
        now=now,
        graph=graph,
    )


def _run_source(
    engine: Engine,
    objects: ObjectStore,
    vectors: VectorStore,
    *,
    user_id: UUID,
    request_id: UUID,
    model_versions: list[str],
    now: datetime,
    graph: GraphRepository | None,
) -> DeletionOutcome:
    """A source request: adopt items that arrived since it was asked, run each unfinished item
    request, then total their tasks and residue. Completed only when every item request is
    verified and no item of the source is left (E12)."""
    with tenant_transaction(engine, user_id) as session:
        request = session.get(DeletionRequest, request_id, with_for_update=True)
        if request is None or request.status == "completed":
            return DeletionOutcome(request.status if request else "missing", {})
        source_id = UUID(request.target)
        request.status = "in_progress"
        children = list((request.report or {}).get("children", []))
        children += _adopt_items(session, user_id, request, source_id, now)
        request.report = {**(request.report or {}), "children": children}
    for child in children:
        _run_item(
            engine,
            objects,
            vectors,
            user_id=user_id,
            request_id=UUID(child),
            model_versions=model_versions,
            now=now,
            graph=graph,
        )
    with tenant_transaction(engine, user_id) as session:
        request = session.get(DeletionRequest, request_id, with_for_update=True)
        if request is None:
            raise LookupError("deletion request disappeared")
        ids = [UUID(c) for c in children]
        rows = list(session.scalars(select(DeletionRequest).where(DeletionRequest.id.in_(ids))))
        child_tasks = (
            list(session.scalars(select(DeletionTask).where(DeletionTask.request_id.in_(ids))))
            if ids
            else []
        )
        left = dict.fromkeys(STORES, 0)
        errors: dict[str, str] = {}
        graph_targets: list[Any] = []
        for row in rows:
            report = row.report or {}
            for store, count in report.get("residue", {}).items():
                left[store] = left.get(store, 0) + int(count)
            for store, error in report.get("errors", {}).items():
                errors.setdefault(store, error)
            graph_targets += report.get("targets", {}).get("graph", [])
        if any(row.status == "pending" for row in rows):
            errors.setdefault("postgres", "an item request has not run")
        remaining = int(
            session.scalar(
                select(func.count())
                .select_from(SourceItem)
                .where(SourceItem.source_id == source_id)
            )
            or 0
        )
        left["postgres"] = left.get("postgres", 0) + remaining
        done = (
            not errors
            and all(v == 0 for v in left.values())
            and all(row.status == "completed" for row in rows)
        )
        for task in session.scalars(
            select(DeletionTask).where(DeletionTask.request_id == request_id)
        ):
            mine = [t for t in child_tasks if t.store == task.store]
            task.attempts += 1
            task.removed = sum(t.removed for t in mine)
            task.verified = left.get(task.store, 0) == 0 and all(t.verified for t in mine)
            task.status = "done" if task.verified else "failed"
            task.last_error = errors.get(task.store)
            task.updated_at = now
        request.status = "completed" if done else "partially_failed"
        request.verified_at = now if done else None
        request.report = {
            **request.report,
            "residue": left,
            "errors": errors,
            "items": len(children),
            "items_completed": sum(1 for row in rows if row.status == "completed"),
            "graph_targets": graph_targets,  # verify_graph_deletions reads these
        }
        source = session.get(Source, source_id)
        if done and source is not None and source.connected_account_id is None:
            # The upload source has no connector to collect again: reopen it, now empty.
            source.retained_data_policy, source.retrieval_blocked_reason = "usable", "none"
            source.connection_status = "connected"
            source.collection_started_at, source.collection_stopped_at = now, None
            source.row_version += 1
        write_audit(
            session,
            at=now,
            actor=Actor.SYSTEM,
            action="source.deletion_completed" if done else "source.deletion_incomplete",
            user_id=user_id,
            target_type="deletion_request",
            target_id=str(request_id),
            details={"residue_total": sum(left.values()), "items": len(children)},
        )
        if done:
            add_event(
                session,
                _event(
                    EventType.DELETION_COMPLETED,
                    user_id,
                    request_id,
                    now,
                    {"deletion_request_id": str(request_id), "target": str(source_id)},
                ),
                created_at=now,
            )
        return DeletionOutcome(request.status, left)


def _run_item(
    engine: Engine,
    objects: ObjectStore,
    vectors: VectorStore,
    *,
    user_id: UUID,
    request_id: UUID,
    model_versions: list[str],
    now: datetime,
    graph: GraphRepository | None,
) -> DeletionOutcome:
    with tenant_transaction(engine, user_id) as session:
        request = session.get(DeletionRequest, request_id, with_for_update=True)
        if request is None or request.status == "completed":
            return DeletionOutcome(request.status if request else "missing", {})
        item_id = UUID(request.target)
        request.status = "in_progress"
        targets = _targets(session, item_id, user_id, model_versions)
        previous = dict(request.report.get("targets", {}))
        # Keep the largest known target sets across retries (rows may already be gone).
        chunk_ids = sorted(set(targets.chunk_ids) | set(previous.get("chunk_ids", [])))
        object_keys = sorted(set(targets.object_keys) | set(previous.get("object_keys", [])))
        collections = sorted(set(targets.collections) | set(previous.get("collections", [])))
        nodes = sorted(
            set(graph_store.item_targets(session, item_id))
            | set(graph_store.decode(previous.get("graph"))),
            key=lambda t: (t[0].value, str(t[1])),
        )
        request.report = {
            **request.report,
            "targets": {
                "chunk_ids": chunk_ids,
                "object_keys": object_keys,
                "collections": collections,
                "graph": graph_store.encode(nodes),
            },
        }

    errors: dict[str, str] = {}
    removed: dict[str, int] = {}
    steps = {
        "chroma": lambda: _delete_vectors(vectors, collections, chunk_ids),
        "neo4j": lambda: graph_store.remove(graph, user_id, nodes),
        "object": lambda: _delete_objects(objects, object_keys),
        "postgres": lambda: _delete_rows(engine, user_id, item_id, chunk_ids, now),
    }
    for store in STORES:  # derived stores first, canonical rows last
        try:
            removed[store] = steps[store]()
        except Exception as exc:  # noqa: BLE001 - record it, verify, then let the worker retry
            errors[store] = f"{type(exc).__name__}: {exc}"[:200]

    found = residue(
        engine,
        objects,
        vectors,
        user_id=user_id,
        item_id=item_id,
        chunk_ids=chunk_ids,
        object_keys=object_keys,
        collections=collections,
        graph=graph,
        graph_targets=nodes,
    )
    unknown = [store for store, count in found.items() if count is None]
    for store in unknown:
        errors.setdefault(store, graph_store.UNAVAILABLE)
    left = {store: 1 if count is None else count for store, count in found.items()}
    done = not errors and all(v == 0 for v in left.values())
    with tenant_transaction(engine, user_id) as session:
        request = session.get(DeletionRequest, request_id)
        if request is None:
            raise LookupError("deletion request disappeared")
        if unknown:
            graph_store.flag_unverified(session, nodes, now)
        for task in session.scalars(
            select(DeletionTask).where(DeletionTask.request_id == request_id)
        ):
            task.attempts += 1
            task.removed += removed.get(task.store, 0)
            task.verified = left.get(task.store, 0) == 0 and task.store not in errors
            task.status = "done" if task.verified else "failed"
            task.last_error = errors.get(task.store)
            task.updated_at = now
        request.status = "completed" if done else "partially_failed"
        request.verified_at = now if done else None
        request.report = {
            **request.report,
            "residue": left,
            "removed": removed,
            "errors": errors,
            "unknown": unknown,
        }
        write_audit(
            session,
            at=now,
            actor=Actor.SYSTEM,
            action="document.deletion_completed" if done else "document.deletion_incomplete",
            user_id=user_id,
            target_type="deletion_request",
            target_id=str(request_id),
            details={"residue_total": sum(left.values())},
        )
        if done:
            add_event(
                session,
                _event(
                    EventType.DELETION_COMPLETED,
                    user_id,
                    request_id,
                    now,
                    {"deletion_request_id": str(request_id), "target": str(item_id)},
                ),
                created_at=now,
            )
    return DeletionOutcome(request.status, left)


def _delete_vectors(vectors: VectorStore, collections: list[str], chunk_ids: list[str]) -> int:
    for collection in collections:
        vectors.delete(collection, chunk_ids)
    return len(chunk_ids) if collections else 0


def _delete_objects(objects: ObjectStore, keys: list[str]) -> int:
    present = [key for key in keys if objects.exists(key)]
    for key in present:
        objects.delete(key)
    return len(present)


def _delete_rows(
    engine: Engine, user_id: UUID, item_id: UUID, chunk_ids: list[str], now: datetime
) -> int:
    with tenant_transaction(engine, user_id) as session:
        ids = [UUID(c) for c in chunk_ids]
        versions = list(
            session.scalars(
                select(DocumentVersion.id).where(DocumentVersion.source_item_id == item_id)
            )
        )
        # Answers, suggestions and brief items that cited the item are redacted (a brief that
        # lost an item is outdated); then memory: evidence points at chunks, and facts may
        # survive from other evidence.
        count = redact_item_answers(session, item_id=item_id)
        count += withdraw_item(session, item_id=item_id, now=now)
        count += redact_item_briefs(session, item_id, now)
        count += forget_item_briefings(session, item_id)  # daily briefings (MVP3 M3-18)
        count += remove_item_weights(session, item_id, ids)
        # Goals resting on the item go before its evidence does (REQ-4.21-06).
        count += remove_item_goals(session, item_id=item_id, now=now)
        # Its activity, then the user's features and observations without it (REQ-4.14-11).
        count += remove_item_activity(session, user_id=user_id, item_id=item_id, now=now)
        # A Google task and its versions (MVP3 M3-02).
        count += remove_item_tasks(session, item_id=item_id)
        # A Google contact, and the merges it made, before the item's aliases go (MVP3 M3-03).
        count += remove_item_contacts(session, user_id=user_id, item_id=item_id, now=now)
        # A GitHub issue's, pull request's, commit's or release's record (MVP3 M3-04).
        count += remove_item_github(session, item_id=item_id)
        # A calendar event and its meeting briefs (REQ-4.2-14).
        count += remove_item_calendar(session, item_id=item_id)
        count += remove_item_memory(
            session, user_id=user_id, item_id=item_id, version_ids=versions, now=now
        )
        if ids:
            count += session.execute(
                delete(EmbeddingRef).where(EmbeddingRef.owner_id.in_(ids))
            ).rowcount  # type: ignore[attr-defined]
            count += session.execute(delete(ChunkRow).where(ChunkRow.id.in_(ids))).rowcount  # type: ignore[attr-defined]
        if versions:
            count += session.execute(
                delete(ChunkRow).where(ChunkRow.document_version_id.in_(versions))
            ).rowcount  # type: ignore[attr-defined]
            count += session.execute(
                delete(DocumentVersion).where(DocumentVersion.id.in_(versions))
            ).rowcount  # type: ignore[attr-defined]
        count += session.execute(
            delete(Artifact).where(Artifact.source_item_id == item_id)
        ).rowcount  # type: ignore[attr-defined]
        # People as the item named them (a Drive file's owner and last editor, MVP2 4; an
        # email's From, To and Cc, MVP2 5).
        count += session.execute(
            delete(IdentityObservation).where(IdentityObservation.source_item_id == item_id)
        ).rowcount  # type: ignore[attr-defined]
        count += _delete_gmail_rows(session, item_id)
        count += session.execute(delete(SourceItem).where(SourceItem.id == item_id)).rowcount  # type: ignore[attr-defined]
        return int(count)


def _gmail_statements(item_id: UUID) -> list[Any]:
    """The Gmail rows of an item (MVP2 5): a message's row and label history, and the
    attachment links where it is the attachment or the message (an attachment is its own
    item, deleted by its own request; the link goes with whichever is deleted first)."""
    return [
        delete(GmailLabelChange).where(GmailLabelChange.source_item_id == item_id),
        delete(GmailAttachment).where(
            or_(
                GmailAttachment.source_item_id == item_id,
                GmailAttachment.message_item_id == item_id,
            )
        ),
        delete(GmailMessage).where(GmailMessage.source_item_id == item_id),
    ]


def _delete_gmail_rows(session: Session, item_id: UUID) -> int:
    removed = 0
    for statement in _gmail_statements(item_id):
        result: Any = session.execute(statement)
        removed += int(result.rowcount)
    return removed


def _gmail_residue(session: Session, item_id: UUID) -> int:
    counts = [
        select(func.count())
        .select_from(GmailLabelChange)
        .where(GmailLabelChange.source_item_id == item_id),
        select(func.count())
        .select_from(GmailAttachment)
        .where(
            or_(
                GmailAttachment.source_item_id == item_id,
                GmailAttachment.message_item_id == item_id,
            )
        ),
        select(func.count())
        .select_from(GmailMessage)
        .where(GmailMessage.source_item_id == item_id),
    ]
    return sum(int(session.scalar(statement) or 0) for statement in counts)


class DeletionIncompleteError(Exception):
    """Raised by the worker consumer so the delivery is retried."""
