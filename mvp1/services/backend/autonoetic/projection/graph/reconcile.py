"""Reconcile the graph with PostgreSQL, rebuild it, and drain its backlog (MVP2 3; REQ-4.8-10).

* :func:`reconcile_graph` (nightly, per user, the ``neo4j`` :class:`StoreReconciler`): reads
  every node and edge Neo4j holds for the user (canonical ID and row version) and compares them
  with the canonical graph. **Missing** (in PostgreSQL, not in Neo4j), **stale** (another row
  version) and **orphaned** (in Neo4j, not in PostgreSQL) items are repaired through the
  projector, and the run is recorded like Chroma's (``reconciliation_runs``, drift metric,
  ``ReconciliationDrift`` alert). An orphan node whose data was deleted (entity or document
  deleted, row gone) is deletion residue and counted as such.
* :func:`rebuild_graph`: deletes the user's graph and status rows and projects everything
  again. ``autonoetic-admin backfill --store neo4j`` runs it per user.
* :func:`drain_graph`: projects the pending backlog after an outage (the scheduler sends it).

Reconciliation sees what the projector's status rows cannot: a node edited or removed by hand,
a lost volume, a write that landed after its status row said otherwise. An edge whose ID and
version match but whose endpoints were changed by hand is not detected (the repository reads
IDs and versions only); a rebuild fixes that.
"""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import Engine, delete
from sqlalchemy.orm import Session

from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import ProjectionStatus
from autonoetic.projection.graph.model import NodeLabel, RelType
from autonoetic.projection.graph.projector import (
    PENDING,
    STORE,
    GraphUnavailableError,
    ProjectionResult,
    _apply,
    _forget,
    _Run,
    _save,
    lock_user,
    project_user,
    status_rows,
)
from autonoetic.projection.graph.repository import GraphRepository
from autonoetic.projection.graph.source import ItemKey, deleted_ids, load_graph
from autonoetic.projection.reconcile import ReconcileResult, record_run

# A status row for an orphan the projector must remove: no spec in PostgreSQL to hash.
ORPHAN_FINGERPRINT = "0" * 64


def graph_versions(graph: GraphRepository, user_id: UUID) -> dict[ItemKey, int | None]:
    """Every node and edge Neo4j holds for the user, with its row version. Raises
    :class:`GraphUnavailableError` if any read is degraded: a partial read is not a count."""
    held: dict[ItemKey, int | None] = {}
    for label in NodeLabel:
        read = graph.node_versions(user_id, label)
        if read.degraded:
            raise GraphUnavailableError(read.status)
        held.update((("node", label.value, v.canonical_id), v.row_version) for v in read.items)
    for rel in RelType:
        read = graph.edge_versions(user_id, rel)
        if read.degraded:
            raise GraphUnavailableError(read.status)
        held.update((("edge", rel.value, v.canonical_id), v.row_version) for v in read.items)
    return held


def _deleted_orphans(session: Session, orphans: set[ItemKey]) -> int:
    gone = deleted_ids(session, orphans)
    return sum(1 for kind, _, cid in orphans if kind == "node" and cid in gone)


def reconcile_graph(
    engine: Engine, graph: GraphRepository, *, user_id: UUID, now: datetime
) -> ReconcileResult:
    """Compare the user's graph with PostgreSQL, repair it and record the run."""
    held = graph_versions(graph, user_id)
    with tenant_transaction(engine, user_id) as session:
        lock_user(session, user_id)
        desired = load_graph(session)
        wanted = {k: s.row_version for k, s in desired.nodes.items()}
        wanted.update((k, s.row_version) for k, s in desired.edges.items())
        missing = wanted.keys() - held.keys()
        stale = {k for k in wanted.keys() & held.keys() if held[k] != wanted[k]}
        orphans = held.keys() - wanted.keys()
        deleted_orphans = _deleted_orphans(session, orphans)
        # Make the status rows say what Neo4j really holds, then let the projector repair.
        _forget(session, missing | stale)
        for key in orphans:
            _save(
                session,
                user_id,
                key,
                row_version=held[key] or 0,
                fingerprint=ORPHAN_FINGERPRINT,
                state=PENDING,
                now=now,
            )
        repaired = _apply(_Run(session, graph, user_id, desired, status_rows(session), now))
    if repaired.status != "ok":
        raise GraphUnavailableError(repaired.status)
    result = ReconcileResult(
        checked=len(wanted),
        missing=len(missing),
        stale=len(stale),
        orphaned=len(orphans),
        repaired=repaired.written + repaired.removed,
        deleted_orphans=deleted_orphans,
    )
    record_run(engine, user_id=user_id, store=STORE, result=result, started_at=now, finished_at=now)
    return result


@dataclass(frozen=True)
class GraphReconciler:
    """The nightly job's Neo4j reconciler (``StoreReconciler`` with ``store = "neo4j"``)."""

    engine: Engine
    graph: GraphRepository
    store: str = STORE

    def reconcile(self, user_id: UUID, now: datetime) -> ReconcileResult:
        return reconcile_graph(self.engine, self.graph, user_id=user_id, now=now)


def rebuild_graph(
    engine: Engine, graph: GraphRepository, *, user_id: UUID, now: datetime
) -> ProjectionResult:
    """Drop the user's graph and project it again from PostgreSQL. Raises
    :class:`GraphUnavailableError` if Neo4j is down (whatever was not written is pending)."""
    if not graph.enabled:
        raise GraphUnavailableError("disabled")
    with tenant_transaction(engine, user_id) as session:
        lock_user(session, user_id)
        cleared = graph.delete_user(user_id)
        if cleared.degraded:
            raise GraphUnavailableError(cleared.status)
        session.execute(delete(ProjectionStatus).where(ProjectionStatus.store == STORE))
        result = _apply(_Run(session, graph, user_id, load_graph(session), {}, now))
    if not result.complete:
        raise GraphUnavailableError(result.status)
    return result


def drain_graph(
    engine: Engine, graph: GraphRepository, *, user_id: UUID, now: datetime
) -> ProjectionResult:
    """Project the user's pending backlog (and anything else that changed)."""
    return project_user(engine, graph, user_id=user_id, now=now)
