"""The Neo4j projector (MVP2 3, C15; mvp2/README.md §7.4; ADR 006).

The only writer of the graph. For one user it reads the canonical graph from PostgreSQL
(:func:`~autonoetic.projection.graph.source.load_graph`), compares it with ``projection_status``
(what was last written, by row version and fingerprint) and writes only the difference:

1. relationships, then nodes, that PostgreSQL no longer holds are removed;
2. new or changed nodes are upserted, then new or changed edges.

Each written item's ``projection_status`` row is updated in the same PostgreSQL transaction,
which also holds a per-user advisory lock, so two workers never project one user at once.

**Version checks.** An item whose fingerprint matches its status row is skipped. Neo4j checks
``row_version`` again on every write; if it already holds a newer version than PostgreSQL (a
restore, a hand edit), PostgreSQL wins: the item is deleted and written again.

**Neo4j off or down.** With the capability off nothing is written and nothing recorded (a later
``autonoetic-admin backfill --store neo4j`` fills the graph). With Neo4j unavailable the work
that could not be done is recorded as ``pending`` rows and the call returns normally: ingestion
never waits for the graph, and the pending rows are the durable backlog that the scheduler's
drain projects once Neo4j answers again.
"""

import logging
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

from sqlalchemy import Engine, delete, func, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import ProjectionStatus
from autonoetic.metrics import GRAPH_PROJECTION_ITEMS
from autonoetic.projection.graph.model import GraphStatus, NodeLabel, RelType
from autonoetic.projection.graph.repository import GraphConflictError, GraphRepository
from autonoetic.projection.graph.source import (
    CanonicalGraph,
    EdgeSpec,
    ItemKey,
    NodeSpec,
    load_graph,
)

log = logging.getLogger(__name__)

STORE = "neo4j"
PROJECTED = "projected"
PENDING = "pending"


class GraphUnavailableError(Exception):
    """Neo4j did not answer; the caller retries later (the work is recorded as pending)."""


@dataclass(frozen=True)
class ProjectionResult:
    status: GraphStatus  # ok, or why nothing (or not everything) was written
    written: int = 0  # nodes and edges upserted
    removed: int = 0  # nodes and edges deleted from the graph
    unchanged: int = 0  # skipped: the status row already matched
    pending: int = 0  # left for the drain: Neo4j went away mid-run

    @property
    def complete(self) -> bool:
        return self.status == "ok" and self.pending == 0


def lock_user(session: Session, user_id: UUID) -> None:
    """Serialize graph work for one user (projection, rebuild, reconciliation)."""
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"graph-projection:{user_id}"},
    )


def status_rows(session: Session) -> dict[ItemKey, ProjectionStatus]:
    rows = session.scalars(select(ProjectionStatus).where(ProjectionStatus.store == STORE))
    return {(r.item_kind, r.item_type, r.canonical_id): r for r in rows}


def _matches(row: ProjectionStatus | None, spec: NodeSpec | EdgeSpec) -> bool:
    return row is not None and row.state == PROJECTED and row.fingerprint == spec.fingerprint


def _save(
    session: Session,
    user_id: UUID,
    key: ItemKey,
    *,
    row_version: int,
    fingerprint: str,
    state: str,
    now: datetime,
) -> None:
    values = {
        "user_id": user_id,
        "store": STORE,
        "item_kind": key[0],
        "item_type": key[1],
        "canonical_id": key[2],
        "row_version": row_version,
        "fingerprint": fingerprint,
        "state": state,
        "updated_at": now,
    }
    session.execute(
        insert(ProjectionStatus)
        .values(**values)
        .on_conflict_do_update(
            index_elements=["user_id", "store", "item_kind", "item_type", "canonical_id"],
            set_={k: values[k] for k in ("row_version", "fingerprint", "state", "updated_at")},
        )
    )


def _forget(session: Session, keys: Iterable[ItemKey]) -> None:
    for kind, item_type, canonical_id in keys:
        session.execute(
            delete(ProjectionStatus).where(
                ProjectionStatus.store == STORE,
                ProjectionStatus.item_kind == kind,
                ProjectionStatus.item_type == item_type,
                ProjectionStatus.canonical_id == canonical_id,
            )
        )


def mark_pending(session: Session, canonical_ids: Iterable[UUID], now: datetime) -> int:
    """Flag the graph items with these canonical IDs as pending, so the drain looks at the
    user again (a deletion that could not reach Neo4j). ``session`` is a tenant transaction."""
    ids = list(canonical_ids)
    if not ids:
        return 0
    result = session.execute(
        update(ProjectionStatus)
        .where(ProjectionStatus.store == STORE, ProjectionStatus.canonical_id.in_(ids))
        .values(state=PENDING, updated_at=now)
    )
    return int(getattr(result, "rowcount", 0) or 0)


def pending_count(session: Session) -> int:
    return int(
        session.scalar(
            select(func.count())
            .select_from(ProjectionStatus)
            .where(ProjectionStatus.store == STORE, ProjectionStatus.state == PENDING)
        )
        or 0
    )


@dataclass
class _Run:
    """One projection pass: writes to Neo4j and records each outcome in ``projection_status``."""

    session: Session
    graph: GraphRepository
    user_id: UUID
    desired: CanonicalGraph
    status: dict[ItemKey, ProjectionStatus]
    now: datetime
    degraded: GraphStatus | None = None
    written: int = 0
    removed: int = 0
    pending: int = 0
    forced_edges: set[ItemKey] = field(default_factory=set)

    # -- outcomes ---------------------------------------------------------------------------

    def _down(self, status: GraphStatus) -> None:
        self.degraded = status

    def _projected(self, spec: NodeSpec | EdgeSpec) -> None:
        _save(
            self.session,
            self.user_id,
            spec.key,
            row_version=spec.row_version,
            fingerprint=spec.fingerprint,
            state=PROJECTED,
            now=self.now,
        )
        self.written += 1

    def _left_pending(self, key: ItemKey) -> None:
        spec = self.desired.spec(key)
        row = self.status.get(key)
        if spec is not None:
            version, fingerprint = spec.row_version, spec.fingerprint
        elif row is not None:  # still to be removed
            version, fingerprint = row.row_version, row.fingerprint
        else:
            return
        _save(
            self.session,
            self.user_id,
            key,
            row_version=version,
            fingerprint=fingerprint,
            state=PENDING,
            now=self.now,
        )
        self.pending += 1

    # -- removals ---------------------------------------------------------------------------

    def remove(self, keys: list[ItemKey]) -> None:
        by_type: dict[tuple[str, str], list[ItemKey]] = {}
        for key in keys:
            by_type.setdefault((key[0], key[1]), []).append(key)
        # Edges before nodes (a node deletion takes its edges anyway; this keeps counts exact).
        for (kind, item_type), group in sorted(by_type.items(), key=lambda kv: kv[0][0] != "edge"):
            if self.degraded:
                for key in group:
                    self._left_pending(key)
                continue
            ids = [k[2] for k in group]
            if kind == "edge":
                result = self.graph.delete_edges(self.user_id, RelType(item_type), ids)
            else:
                result = self.graph.delete_nodes(self.user_id, NodeLabel(item_type), ids)
            if result.degraded:
                self._down(result.status)
                for key in group:
                    self._left_pending(key)
                continue
            _forget(self.session, group)
            self.removed += result.count

    # -- writes -----------------------------------------------------------------------------

    def write_node(self, spec: NodeSpec) -> bool:
        if self.degraded:
            self._left_pending(spec.key)
            return False
        result = self.graph.upsert_node(
            self.user_id,
            spec.label,
            spec.canonical_id,
            row_version=spec.row_version,
            claim_status=spec.claim_status,
            properties=spec.properties,
        )
        if result.applied:
            self._projected(spec)
            return True
        if result.degraded:
            self._down(result.status)
            self._left_pending(spec.key)
            return False
        # Stale: Neo4j holds a newer version than PostgreSQL. PostgreSQL wins: re-create the
        # node; its deletion took the node's edges, so every desired edge on it is rewritten.
        log.warning("graph node ahead of PostgreSQL; re-creating it")
        if self.graph.delete_nodes(self.user_id, spec.label, [spec.canonical_id]).degraded:
            self._down("unavailable")
            self._left_pending(spec.key)
            return False
        self.forced_edges |= {
            e.key for e in self.desired.edges.values() if spec.key in e.endpoint_keys
        }
        again = self.graph.upsert_node(
            self.user_id,
            spec.label,
            spec.canonical_id,
            row_version=spec.row_version,
            claim_status=spec.claim_status,
            properties=spec.properties,
        )
        if again.applied:
            self._projected(spec)
            return True
        self._down(again.status if again.degraded else "unavailable")
        self._left_pending(spec.key)
        return False

    def _upsert_edge(self, spec: EdgeSpec) -> tuple[bool, str | None, GraphStatus]:
        try:
            result = self.graph.upsert_edge(
                self.user_id,
                spec.rel_type,
                spec.canonical_id,
                source=spec.source,
                target=spec.target,
                row_version=spec.row_version,
                claim_status=spec.claim_status,
                properties=spec.properties,
            )
        except GraphConflictError:
            # The relationship exists between other endpoints (an entity was merged or
            # unmerged): delete it and create it where PostgreSQL now says it is.
            return False, "conflict", "ok"
        return result.applied, result.detail, result.status

    def write_edge(self, spec: EdgeSpec) -> None:
        if self.degraded:
            self._left_pending(spec.key)
            return
        applied, detail, status = self._upsert_edge(spec)
        if not applied and status == "ok" and detail == "missing_endpoint":
            # The graph lost an endpoint its status row says is there: write both again.
            for key in spec.endpoint_keys:
                node = self.desired.nodes.get(key)
                if node is not None and not self.write_node(node):
                    self._left_pending(spec.key)
                    return
            applied, detail, status = self._upsert_edge(spec)
        if not applied and status == "ok" and detail in ("conflict", "stale"):
            if self.graph.delete_edges(self.user_id, spec.rel_type, [spec.canonical_id]).degraded:
                status = "unavailable"
            else:
                applied, detail, status = self._upsert_edge(spec)
        if applied:
            self._projected(spec)
        elif status != "ok":
            self._down(status)
            self._left_pending(spec.key)
        else:
            log.warning("graph edge could not be written (%s); left pending", detail)
            self._left_pending(spec.key)


def _apply(run: _Run) -> ProjectionResult:
    desired, status = run.desired, run.status
    removals = sorted(set(status) - desired.keys, key=lambda k: (k[0], k[1], str(k[2])))
    nodes = [
        s for k, s in sorted(desired.nodes.items(), key=_order) if not _matches(status.get(k), s)
    ]
    run.remove(removals)
    for node in nodes:
        run.write_node(node)
    edges = {
        k: s
        for k, s in desired.edges.items()
        if not _matches(status.get(k), s) or k in run.forced_edges
    }
    for _, edge in sorted(edges.items(), key=_order):
        run.write_edge(edge)
    for key in sorted(run.forced_edges - edges.keys(), key=lambda k: (k[1], str(k[2]))):
        run.write_edge(desired.edges[key])  # forced by a node re-created after the edge pass
    changed = len(nodes) + len(edges)
    GRAPH_PROJECTION_ITEMS.labels("written").inc(run.written)
    GRAPH_PROJECTION_ITEMS.labels("removed").inc(run.removed)
    GRAPH_PROJECTION_ITEMS.labels("pending").inc(run.pending)
    return ProjectionResult(
        run.degraded or "ok",
        run.written,
        run.removed,
        len(desired.nodes) + len(desired.edges) - changed,
        run.pending,
    )


def _order(item: tuple[ItemKey, NodeSpec | EdgeSpec]) -> tuple[str, str]:
    key = item[0]
    return key[1], str(key[2])


def project_user(
    engine: Engine, graph: GraphRepository, *, user_id: UUID, now: datetime
) -> ProjectionResult:
    """Bring the user's graph in line with PostgreSQL, writing only what changed. Never raises
    for Neo4j being off or down: the result says so and the backlog is recorded as pending."""
    if not graph.enabled:
        return ProjectionResult("disabled")
    with tenant_transaction(engine, user_id) as session:
        lock_user(session, user_id)
        run = _Run(session, graph, user_id, load_graph(session), status_rows(session), now)
        result = _apply(run)
    if result.status != "ok":
        log.info("graph projection deferred: %d items pending", result.pending)
    return result
