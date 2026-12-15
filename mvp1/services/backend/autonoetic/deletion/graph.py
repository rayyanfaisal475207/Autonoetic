"""The graph store in deletion and its verification (MVP2 3; E12; ADR 006 "Consequences").

Deleting a document or a person removes their nodes (and with them every relationship on
those nodes) from Neo4j, then counts what is left. The graph targets are computed from
PostgreSQL before the canonical rows go and kept in the request's report, so a retry or a late
verification still knows them.

* **Capability off**: nothing to remove, nothing left (``graph: not_deployed`` in the report).
* **Neo4j down**: the residue is **unknown**, which E12 counts as residue, never as zero: the
  ``neo4j`` task stays open (``pending``, error ``graph_unavailable``), the request is
  ``partially_failed``, and the nodes' ``projection_status`` rows are flagged pending so the
  drain removes them when Neo4j is back (the projector removes every node PostgreSQL no
  longer holds). :func:`verify_graph_deletions` then counts again and completes the request.
"""

from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import CalendarEvent, DeletionRequest, DeletionTask
from autonoetic.policy.audit import Actor, write_audit
from autonoetic.projection.graph.model import NodeLabel
from autonoetic.projection.graph.projector import mark_pending
from autonoetic.projection.graph.repository import GraphRepository

GRAPH_STORE = "neo4j"
UNAVAILABLE = "graph_unavailable"
Target = tuple[NodeLabel, UUID]


class GraphUnavailableForDeletionError(Exception):
    pass


def item_targets(session: Session, item_id: UUID) -> list[Target]:
    """The nodes a source item is projected as: its Document, or its calendar Events."""
    events = session.scalars(
        select(CalendarEvent.id).where(CalendarEvent.source_item_id == item_id)
    )
    return [(NodeLabel.DOCUMENT, item_id), *((NodeLabel.EVENT, e) for e in events)]


def encode(targets: Sequence[Target]) -> list[list[str]]:
    return [[label.value, str(cid)] for label, cid in targets]


def decode(raw: object) -> list[Target]:
    if not isinstance(raw, list):
        return []
    return [(NodeLabel(label), UUID(cid)) for label, cid in raw]


def _grouped(targets: Sequence[Target]) -> dict[NodeLabel, list[UUID]]:
    by_label: dict[NodeLabel, list[UUID]] = {}
    for label, cid in targets:
        by_label.setdefault(label, []).append(cid)
    return by_label


def remove(graph: GraphRepository | None, user_id: UUID, targets: Sequence[Target]) -> int:
    """Delete the target nodes and their relationships; the number of nodes removed. Raises
    :class:`GraphUnavailableForDeletionError` when Neo4j is down."""
    if graph is None or not graph.enabled:
        return 0
    removed = 0
    for label, ids in _grouped(targets).items():
        result = graph.delete_nodes(user_id, label, ids)
        if result.degraded:
            raise GraphUnavailableForDeletionError(result.status)
        removed += result.count
    return removed


def residue(graph: GraphRepository | None, user_id: UUID, targets: Sequence[Target]) -> int | None:
    """Target nodes still in the graph; ``None`` when unknown (Neo4j down)."""
    if graph is None or not graph.enabled or not targets:
        return 0
    left = 0
    for label, ids in _grouped(targets).items():
        count = graph.residue(user_id, label, ids)
        if count.degraded:
            return None
        left += count.count
    return left


class GraphEntityDeletion:
    """``deletion.person.GraphDeletion`` backed by the graph repository."""

    def __init__(self, graph: GraphRepository | None) -> None:
        self.graph = graph
        self.enabled = graph is not None and graph.enabled

    def delete_entities(self, user_id: UUID, entity_ids: list[UUID]) -> tuple[int, int | None]:
        targets = [(NodeLabel.PERSON, e) for e in entity_ids]
        try:
            removed = remove(self.graph, user_id, targets)
        except GraphUnavailableForDeletionError:
            return 0, None
        return removed, residue(self.graph, user_id, targets)


def flag_unverified(session: Session, targets: Sequence[Target], now: datetime) -> None:
    """Neo4j could not be reached: make sure the drain revisits these nodes."""
    mark_pending(session, [cid for _, cid in targets], now)


def _targets_of(request: DeletionRequest) -> list[Target]:
    report = request.report or {}
    if request.scope == "item":
        return decode(report.get("targets", {}).get("graph"))
    return decode(report.get("graph_targets"))


def verify_graph_deletions(
    engine: Engine, graph: GraphRepository | None, *, user_id: UUID, now: datetime
) -> int:
    """Count the graph residue of the user's deletions that Neo4j could not verify, and
    complete those now at zero. Run after the drain or reconciliation removed the nodes.
    Returns the number of requests completed."""
    if graph is None or not graph.enabled:
        return 0
    completed = 0
    with tenant_transaction(engine, user_id) as session:
        tasks = session.scalars(
            select(DeletionTask)
            .where(DeletionTask.store == GRAPH_STORE, DeletionTask.verified.is_(False))
            .with_for_update()
        ).all()
        for task in tasks:
            request = session.get(DeletionRequest, task.request_id, with_for_update=True)
            if request is None or request.status == "pending":
                continue  # the coordinator has not run yet: it verifies the graph itself
            targets = _targets_of(request)
            left = residue(graph, user_id, targets)
            if left is None:
                return completed  # still down; try again after the next drain
            if left:
                remove(graph, user_id, targets)
                left = residue(graph, user_id, targets)
                if left != 0:
                    continue
            task.status, task.verified, task.last_error, task.updated_at = "done", True, None, now
            task.attempts += 1
            session.flush()
            others = session.scalars(
                select(DeletionTask).where(
                    DeletionTask.request_id == request.id, DeletionTask.verified.is_(False)
                )
            ).all()
            report = dict(request.report or {})
            report["residue"] = {**report.get("residue", {}), GRAPH_STORE: 0}
            report["unknown"] = [s for s in report.get("unknown", []) if s != GRAPH_STORE]
            errors = {k: v for k, v in report.get("errors", {}).items() if k != GRAPH_STORE}
            report["errors"] = errors
            request.report = report
            if not others and not errors and all(v == 0 for v in report["residue"].values()):
                request.status, request.verified_at = "completed", now
                completed += 1
                write_audit(
                    session,
                    at=now,
                    actor=Actor.SYSTEM,
                    action="deletion.graph_verified",
                    user_id=user_id,
                    target_type="deletion_request",
                    target_id=str(request.id),
                    details={"residue_total": 0},
                )
    return completed
