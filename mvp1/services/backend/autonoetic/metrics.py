"""Prometheus metrics for the API and the worker processes (MC6; QUAL-10, PERF-01 to PERF-04,
PERF-13). The catalogue, with what each metric means and which alert reads it, is
``docs/operations/metrics.md``.

No label carries user data: routes are path templates (``/api/v1/documents/{item_id}``), never
the requested path, and every other label is a code (event type, consumer, outcome, stage).

* The API serves ``GET /metrics`` (not proxied by the web app, not in the OpenAPI schema).
* The Celery worker runs prefork children, so it uses the client's multiprocess mode
  (``PROMETHEUS_MULTIPROC_DIR``) and serves the merged values from the parent process.
* The relay and the scheduler are single processes and serve their own registry.
"""

import os
import shutil
import time
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from autonoetic_contracts.events import EventType
from autonoetic_contracts.feedback import FeedbackType
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    REGISTRY,
    CollectorRegistry,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
    multiprocess,
    start_http_server,
)
from sqlalchemy import Engine, text

__all__ = [
    "CONTENT_TYPE_LATEST",
    "exposition",
    "refresh_eval_regressions",
    "reset_multiprocess_dir",
    "serve",
]

# Seconds, around the PERF targets: 1 s (API), 2 s (retrieval), 3 s (first token), 10 s
# (simple answer) and 30 s (complex answer).
LATENCY_BUCKETS = (0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2, 3, 5, 10, 20, 30, 60, 120)

HTTP_REQUESTS = Counter(
    "autonoetic_http_requests",
    "API requests by method, route template and status code.",
    ["method", "route", "status"],
)
HTTP_SECONDS = Histogram(
    "autonoetic_http_request_duration_seconds",
    "API time to the response headers (a stream's body is not included).",
    ["method", "route"],
    buckets=LATENCY_BUCKETS,
)
ANSWER_STAGE_SECONDS = Histogram(
    "autonoetic_answer_stage_seconds",
    "Answer timing per stage: retrieval (PERF-02), first_token (PERF-03), answer (PERF-04).",
    ["stage", "trigger"],
    buckets=LATENCY_BUCKETS,
)
GROUNDING_FAILURES = Counter(
    "autonoetic_grounding_failures",
    "Answers whose claims failed grounding, by outcome (partial or unsupported).",
    ["outcome"],
)
MODEL_CALLS = Counter(
    "autonoetic_model_calls",
    "Model gateway calls by route, adapter and outcome.",
    ["route", "adapter", "outcome"],
)
MODEL_SECONDS = Histogram(
    "autonoetic_model_call_duration_seconds",
    "Model gateway call latency, retries included.",
    ["route", "adapter"],
    buckets=LATENCY_BUCKETS,
)
MODEL_TOKENS = Counter(
    "autonoetic_model_tokens",
    "Model tokens by route and direction (input or output).",
    ["route", "direction"],
)
# REQ-4.22-04/-06 (MVP3 R1): each route target's circuit (0 closed, 1 half-open, 2 open) and
# the fallback chain's steps (champion, fallback, template, abstain) by outcome.
MODEL_BREAKER_STATE = Gauge(
    "autonoetic_model_breaker_state",
    "Model gateway circuit per route target: 0 closed, 1 half-open, 2 open.",
    ["route", "target"],
    multiprocess_mode="max",
)
MODEL_CHAIN_STEPS = Counter(
    "autonoetic_model_chain_steps",
    "Model gateway fallback-chain steps by route, step and outcome.",
    ["route", "step", "outcome"],
)
WORKER_EVENTS = Counter(
    "autonoetic_worker_events",
    "Outbox events handled by a consumer, by event type and outcome.",
    ["event_type", "consumer", "outcome"],
)
PROJECTION_LAG = Histogram(
    "autonoetic_projection_lag_seconds",
    "Time from an event's commit to its consumer finishing it.",
    ["consumer"],
    buckets=(0.1, 0.5, 1, 2, 5, 10, 30, 60, 120, 300, 600, 1800),
)
DEAD_LETTERS = Counter(
    "autonoetic_dead_letters",
    "Events whose task failed for the last time (retries exhausted), by event type.",
    ["event_type"],
)
# Every series exists at 0 from the start: a series first seen at 1 has no increase(), so the
# DeadLetters alert would miss the first dead letter of each event type after a restart. The
# names besides the event types are the worker's own tasks (workers/runtime.py).
DEAD_LETTER_TASKS = (
    "reconcile_nightly",
    "drain_graph",
    "pregenerate_briefs",
    "scheduled_job",
    "unknown",
)
for _event_type in (*(e.value for e in EventType), *DEAD_LETTER_TASKS):
    DEAD_LETTERS.labels(_event_type)
FEEDBACK_DEAD_LETTERS = Counter(
    "autonoetic_feedback_dead_letters",
    "Feedback events dead-lettered: every attempt of their typed handler failed (REQ-4.17-07),"
    " by feedback type.",
    ["feedback_type"],
)
for _feedback_type in FeedbackType:
    FEEDBACK_DEAD_LETTERS.labels(_feedback_type.value)
OUTBOX_BACKLOG = Gauge(
    "autonoetic_outbox_backlog",
    "Outbox events committed but not yet published.",
    multiprocess_mode="max",
)
OUTBOX_OLDEST_SECONDS = Gauge(
    "autonoetic_outbox_oldest_unpublished_seconds",
    "Age of the oldest unpublished outbox event (0 when none).",
    multiprocess_mode="max",
)
OUTBOX_PUBLISH_FAILURES = Counter(
    "autonoetic_outbox_publish_failures",
    "Outbox events the relay failed to publish (each is retried).",
)
QUEUE_DEPTH = Gauge(
    "autonoetic_queue_depth",
    "Tasks waiting in the worker queue.",
    ["queue"],
    multiprocess_mode="max",
)
SCHEDULED_JOB_RUNS = Counter(
    "autonoetic_scheduled_job_runs",
    "Scheduled job runs by job kind and outcome: queued or missed when claimed (MVP3 M3-01);"
    " succeeded, skipped (no handler), retried, failed or duplicate when the worker ran it.",
    ["kind", "status"],
)
SCHEDULED_JOB_DISPATCHES = Counter(
    "autonoetic_scheduled_job_dispatches",
    "Runs the scheduler sent to the maintenance queue (sent) or could not (send_failed; the"
    " run stays in PostgreSQL and is sent again).",
    ["outcome"],
)
SCHEDULER_DUE_LAG = Gauge(
    "autonoetic_scheduler_due_lag_seconds",
    "Age of the oldest due, unclaimed scheduled job after the scheduler's round (0 when none).",
    multiprocess_mode="max",
)
WEBHOOK_DELIVERIES = Counter(
    "autonoetic_webhook_deliveries",
    "Push deliveries by webhook (google, pubsub or github) and outcome (sync_requested, accepted,"
    " duplicate, unknown, rejected, invalid, disabled).",
    ["webhook", "outcome"],
)
PUSH_CHANNEL_OPS = Counter(
    "autonoetic_push_channel_operations",
    "Push channel operations at Google by provider, operation (open, renew, stop) and outcome"
    " (ok or the error code).",
    ["provider", "operation", "outcome"],
)
GRAPH_DEGRADED = Counter(
    "autonoetic_graph_degraded",
    "Graph repository calls answered without Neo4j, by operation and reason (disabled: the"
    " capability flag is off; unavailable: Neo4j is down, slow or refused the login).",
    ["operation", "reason"],
)
GRAPH_TENANT_MISMATCHES = Counter(
    "autonoetic_graph_tenant_mismatches",
    "Graph records dropped because they carried another user's ID (stays 0 unless the graph"
    " is corrupt).",
)
GRAPH_REVALIDATION_DROPS = Counter(
    "autonoetic_graph_revalidation_drops",
    "Graph IDs that PostgreSQL did not confirm for the caller (stale, deleted, or not the"
    " caller's).",
)
GRAPH_PROJECTION_ITEMS = Counter(
    "autonoetic_graph_projection_items",
    "Graph nodes and edges handled by the projector, by outcome (written, removed, pending:"
    " left for the drain because Neo4j was off or down).",
    ["outcome"],
)
for _outcome in ("written", "removed", "pending"):
    GRAPH_PROJECTION_ITEMS.labels(_outcome)
GRAPH_FALLBACKS = Counter(
    "autonoetic_graph_fallback_traversals",
    "Graph traversals answered by the PostgreSQL fallback, by reason (disabled: the capability"
    " is off; unavailable: Neo4j is down).",
    ["reason"],
)
for _reason in ("disabled", "unavailable"):
    GRAPH_FALLBACKS.labels(_reason)
GRAPH_PROJECTION_BACKLOG = Gauge(
    "autonoetic_graph_projection_backlog",
    "Graph items pending in projection_status: not yet written to Neo4j (off or down). The"
    " scheduler sets it every poll; the graph worker drains it.",
    multiprocess_mode="max",
)
# Reconciliation of the derived stores (REQ-4.8-10): drift per run is
# (missing + stale + orphaned) / (checked + orphaned); the alert reads the 0.005 bucket.
RECONCILIATION_STORES = ("chroma", "neo4j", "feedback")
RECONCILIATION_RUNS = Counter(
    "autonoetic_reconciliation_runs",
    "Reconciliation runs per derived store and outcome (succeeded, skipped: already done"
    " tonight, failed).",
    ["store", "outcome"],
)
RECONCILIATION_DRIFT = Histogram(
    "autonoetic_reconciliation_drift_ratio",
    "Drift found by each reconciliation run, per derived store.",
    ["store"],
    buckets=(0.0, 0.001, 0.005, 0.01, 0.05, 0.1, 0.5, 1.0),
)
RECONCILIATION_DELETED_ORPHANS = Counter(
    "autonoetic_reconciliation_deleted_orphans",
    "Orphans of deleted data found (and removed) by reconciliation: deletion residue.",
    ["store"],
)
for _store in RECONCILIATION_STORES:  # every series exists from the start, so increase() sees
    RECONCILIATION_DRIFT.labels(_store)  # the first run
    RECONCILIATION_DELETED_ORPHANS.labels(_store)
EVAL_REGRESSIONS = Gauge(
    "autonoetic_eval_regressions",
    "Tracked metrics that dropped, or invariants not zero, in the latest recorded evaluation"
    " run of a world against the run before it (the nightly comparison's rule).",
    ["world"],
    multiprocess_mode="max",
)

# The nightly comparison's metrics and tolerance (eval/autonoetic_eval/scheduled.py), applied to
# the evaluation runs recorded in this database.
HIGHER_IS_BETTER = (
    "e06_recall_at_10",
    "e06_mrr",
    "e06_ndcg_at_10",
    "behaviour_accuracy",
    "answer_match_rate",
    "e08_grounded_rate",
    "citation_accuracy",
)
LOWER_IS_BETTER = ("e08_unsupported_rate", "forbidden_claims")
MUST_BE_ZERO = ("errors", "e12_residue", "e13_violations")
TOLERANCE = 0.005
EVAL_REFRESH_S = 60.0


def _worse(metric: str, before: Any, now: Any) -> bool:
    if not isinstance(before, int | float):
        return False
    if not isinstance(now, int | float):
        return True
    if metric in HIGHER_IS_BETTER:
        return now < before - TOLERANCE
    return now > before + TOLERANCE


def regressions(runs: Iterable[Mapping[Any, Any]]) -> dict[str, int]:
    """Findings per world: each condition's latest run against the one before it.

    ``runs`` are succeeded ``eval_runs`` rows (``world_id``, ``condition``, ``metrics``,
    ``started_at``) in any order. An MVP 2 ablation (C-graph, C-temporal) is stored as its base
    condition with ``metrics.provenance.run_condition`` (F13): it is compared with its own
    earlier runs, never with the base condition's."""
    by_key: dict[tuple[str, str], list[Mapping[Any, Any]]] = {}
    for run in runs:
        recorded = (run["metrics"] or {}).get("provenance") or {}
        condition = str(recorded.get("run_condition") or run["condition"])
        by_key.setdefault((run["world_id"], condition), []).append(run)
    found: dict[str, int] = {}
    for (world, _condition), rows in sorted(by_key.items()):
        rows = sorted(rows, key=lambda r: r["started_at"], reverse=True)
        latest = rows[0]["metrics"] or {}
        count = sum(1 for m in MUST_BE_ZERO if latest.get(m))
        if len(rows) > 1:
            before = rows[1]["metrics"] or {}
            count += sum(
                1
                for m in (*HIGHER_IS_BETTER, *LOWER_IS_BETTER)
                if _worse(m, before.get(m), latest.get(m))
            )
        found[world] = found.get(world, 0) + count
    return found


_eval_refreshed_at: list[float] = []


def refresh_eval_regressions(engine: Engine | None, *, force: bool = False) -> None:
    """Update ``autonoetic_eval_regressions`` from ``eval_runs`` (at most once a minute)."""
    if engine is None:
        return
    now = time.monotonic()
    if not force and _eval_refreshed_at and now - _eval_refreshed_at[-1] < EVAL_REFRESH_S:
        return
    _eval_refreshed_at[:] = [now]
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT world_id, condition, metrics, started_at FROM eval_runs"
                " WHERE status = 'succeeded'"
            )
        ).mappings()
        found = regressions(list(rows))
    EVAL_REGRESSIONS.clear()
    for world, count in found.items():
        EVAL_REGRESSIONS.labels(world=world).set(count)


def _registry() -> CollectorRegistry:
    directory = os.environ.get("PROMETHEUS_MULTIPROC_DIR")
    if not directory:
        return REGISTRY
    registry = CollectorRegistry()
    multiprocess.MultiProcessCollector(registry, path=directory)  # type: ignore[no-untyped-call]
    return registry


def exposition() -> bytes:
    """The current values in the Prometheus text format."""
    return generate_latest(_registry())


def reset_multiprocess_dir() -> None:
    """Start a worker with no values left from an earlier run (multiprocess mode only)."""
    directory = os.environ.get("PROMETHEUS_MULTIPROC_DIR")
    if not directory:
        return
    # Empty it, never remove it: in Compose it is a tmpfs mount point, which cannot be removed.
    path = Path(directory)
    path.mkdir(parents=True, exist_ok=True)
    for entry in path.iterdir():
        if entry.is_dir() and not entry.is_symlink():
            shutil.rmtree(entry)
        else:
            entry.unlink()


def serve(port: int) -> None:
    """Serve ``/metrics`` on ``port`` from a background thread (worker, relay, scheduler)."""
    start_http_server(port, registry=_registry())
