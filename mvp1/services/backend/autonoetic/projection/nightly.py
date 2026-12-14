"""Nightly per-user reconciliation of the derived stores (REQ-4.8-10; MVP2 3).

* **Scheduler** (``python -m autonoetic.workers.runtime scheduler``): once a day, at
  ``AUTONOETIC_RECONCILE_NIGHTLY_HOUR_UTC`` or at the first round after it, lists the users
  (:class:`UserDirectory`) and sends one ``autonoetic.reconcile_nightly`` task per user.
* **Worker**: :func:`reconcile_nightly` runs every store's reconciler for that user, as the
  sync role under the user's RLS tenant. Each run is recorded in ``reconciliation_runs`` and
  observed in Prometheus (:func:`autonoetic.projection.reconcile.record_run`). A store
  reconciled for the user within :data:`DEDUPE_WINDOW` is skipped, so a scheduler restart or a
  task redelivery never reconciles twice in one night.

**Drift** per store and run is ``(missing + stale + orphaned) / (checked + orphaned)``, the
share of IDs in either store that disagreed (:func:`autonoetic.projection.reconcile.drift_ratio`,
computed from the ``reconciliation_runs`` columns). The ``ReconciliationDrift`` alert (the
sixth MC6 rule, ``infra/observability/alerts.yml``) fires when a run's drift exceeds
:data:`DRIFT_ALERT` (0.5%, provisional) or any orphan belonged to deleted data.

**Neo4j.** When the graph capability is on, :func:`nightly_reconcilers` adds the graph's
reconciler (:class:`autonoetic.projection.graph.reconcile.GraphReconciler`, ``store =
"neo4j"``): recording, drift, metrics and the alert apply to it unchanged. With Neo4j down
its run fails and is retried; Chroma's run is not affected.

**Feedback (MVP2 10).** The worker's nightly task adds
:class:`autonoetic.feedback.store.FeedbackReconciler` (``store = "feedback"``): query signatures,
relevance weights, explanation trust and suggestion acceptance statistics are rebuilt from
``feedback_events``, compared with the stored rows, and mismatches are logged, recorded as drift
and repaired (TC-4.17-05).

**Listing users.** RLS hides other users from the sync role, by design. The scheduler lists
them with ``sync_user_ids()`` (migration 0032), a SECURITY DEFINER function that returns the
active users' IDs and nothing else, executable by the sync worker login only
(:class:`SyncUserDirectory`). It replaced a separate evaluation login that saw synthetic users
only.
"""

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any, Protocol
from uuid import UUID

from sqlalchemy import Engine, exists, select, text
from sqlalchemy.orm import Session

from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import ReconciliationRun
from autonoetic.metrics import RECONCILIATION_RUNS
from autonoetic.projection.embeddings import Embedder
from autonoetic.projection.graph.reconcile import GraphReconciler
from autonoetic.projection.graph.repository import GraphRepository
from autonoetic.projection.reconcile import ReconcileResult, reconcile_user
from autonoetic.projection.vector_store import VectorStore

log = logging.getLogger(__name__)

TASK = "autonoetic.reconcile_nightly"
DRIFT_ALERT = 0.005  # provisional; the alert rule holds the same number
DEDUPE_WINDOW = timedelta(hours=20)


class StoreReconciler(Protocol):
    """Compares one derived store with PostgreSQL for one user, repairs it, and records the
    run (``record_run``)."""

    @property
    def store(self) -> str: ...

    def reconcile(self, user_id: UUID, now: datetime) -> ReconcileResult: ...


@dataclass(frozen=True)
class ChromaReconciler:
    engine: Engine
    vectors: VectorStore
    embedder: Embedder
    store: str = "chroma"

    def reconcile(self, user_id: UUID, now: datetime) -> ReconcileResult:
        return reconcile_user(self.engine, self.vectors, self.embedder, user_id=user_id, now=now)


def nightly_reconcilers(
    engine: Engine,
    vectors: VectorStore,
    embedder: Embedder,
    graph: GraphRepository | None = None,
) -> list[StoreReconciler]:
    """The stores reconciled each night: Chroma, and Neo4j when the graph capability is on."""
    reconcilers: list[StoreReconciler] = [ChromaReconciler(engine, vectors, embedder)]
    if graph is not None and graph.enabled:
        reconcilers.append(GraphReconciler(engine, graph))
    return reconcilers


def ran_recently(engine: Engine, user_id: UUID, store: str, now: datetime) -> bool:
    with tenant_transaction(engine, user_id) as session:
        return bool(
            session.scalar(
                select(
                    exists().where(
                        ReconciliationRun.user_id == user_id,
                        ReconciliationRun.store == store,
                        ReconciliationRun.started_at > now - DEDUPE_WINDOW,
                    )
                )
            )
        )


class ReconciliationFailedError(Exception):
    """One or more stores could not be reconciled; the task is retried (done stores skip)."""


def reconcile_nightly(
    engine: Engine,
    reconcilers: Sequence[StoreReconciler],
    *,
    user_id: UUID,
    now: datetime,
) -> dict[str, ReconcileResult | None]:
    """Reconcile every store for one user. ``None`` for a store already reconciled within
    the dedupe window. Every store is attempted even if an earlier one fails."""
    results: dict[str, ReconcileResult | None] = {}
    failed: list[str] = []
    for reconciler in reconcilers:
        if ran_recently(engine, user_id, reconciler.store, now):
            RECONCILIATION_RUNS.labels(reconciler.store, "skipped").inc()
            results[reconciler.store] = None
            continue
        try:
            results[reconciler.store] = reconciler.reconcile(user_id, now)
        except Exception as exc:  # noqa: BLE001 - the other stores still run; raised below
            RECONCILIATION_RUNS.labels(reconciler.store, "failed").inc()
            log.warning("reconciliation of %s failed: %s", reconciler.store, type(exc).__name__)
            failed.append(reconciler.store)
    if failed:
        raise ReconciliationFailedError(", ".join(failed))
    return results


class UserDirectory(Protocol):
    def user_ids(self) -> list[UUID]: ...


@dataclass(frozen=True)
class SyncUserDirectory:
    """Active users' IDs through ``sync_user_ids()`` on the sync worker's engine."""

    engine: Engine

    def user_ids(self) -> list[UUID]:
        with Session(self.engine) as session:
            return [UUID(str(u)) for u in session.scalars(text("SELECT sync_user_ids()"))]


def user_directory_from(settings: Any) -> UserDirectory:
    """The directory the scheduler and ``autonoetic-admin`` list users with."""
    from autonoetic.db.engine import make_engine

    return SyncUserDirectory(make_engine(settings.sync_database_url))


@dataclass
class NightlySchedule:
    """Once per UTC day, from ``hour_utc`` on. In memory: a restart may send the day's
    requests again, and the worker's dedupe skips them."""

    directory: UserDirectory
    send: Callable[[UUID], None]
    hour_utc: int = 2
    last_day: date | None = field(default=None)

    def due(self, now: datetime) -> bool:
        current = now.astimezone(UTC)
        return current.hour >= self.hour_utc and self.last_day != current.date()

    def tick(self, now: datetime) -> int:
        """Send the night's requests if due; the number of users requested."""
        if not self.due(now):
            return 0
        users = self.directory.user_ids()
        for user_id in users:
            self.send(user_id)
        self.last_day = now.astimezone(UTC).date()
        log.info("nightly reconciliation requested for %d users", len(users))
        return len(users)
