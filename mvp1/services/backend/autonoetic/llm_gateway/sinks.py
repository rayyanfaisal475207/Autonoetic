"""Where the gateway reports usage and refusals.

* Usage (E26 latency, E28 cost): every call produces a ``CallRecord`` with no content.
* Audit: every refused call is written to ``audit_log`` in **its own transaction**, so the
  record survives even when the caller's transaction rolls back after the refusal.
"""

from collections import defaultdict
from typing import Any, Protocol

from sqlalchemy import Engine

from autonoetic.db.engine import anonymous_transaction, tenant_transaction
from autonoetic.llm_gateway.types import CallRecord
from autonoetic.policy.audit import Actor, write_audit

BLOCKED_ACTION = "llm.call_blocked"


class UsageSink(Protocol):
    def record(self, record: CallRecord) -> None: ...


class AuditSink(Protocol):
    def blocked(self, record: CallRecord) -> None: ...


class UsageLog:
    """Keeps every record in memory; ``summary`` totals them for reports."""

    def __init__(self) -> None:
        self.records: list[CallRecord] = []

    def record(self, record: CallRecord) -> None:
        self.records.append(record)

    def summary(self) -> dict[str, Any]:
        by_model: dict[str, dict[str, Any]] = defaultdict(
            lambda: {"calls": 0, "input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0}
        )
        outcomes: dict[str, int] = defaultdict(int)
        for r in self.records:
            row = by_model[f"{r.adapter}/{r.model}"]
            row["calls"] += 1
            row["input_tokens"] += r.input_tokens
            row["output_tokens"] += r.output_tokens
            row["cost_usd"] += r.cost_usd
            outcomes[r.outcome.value] += 1
        latencies = sorted(r.latency_ms for r in self.records if r.attempts)
        return {
            "calls": len(self.records),
            "outcomes": dict(sorted(outcomes.items())),
            "by_model": {k: by_model[k] for k in sorted(by_model)},
            "cost_usd": sum(r.cost_usd for r in self.records),
            "latency_ms_p50": latencies[len(latencies) // 2] if latencies else None,
        }


class MetricsSink:
    """Reports each call to the Prometheus metrics (route, adapter and outcome codes only)."""

    def record(self, record: CallRecord) -> None:
        from autonoetic.metrics import MODEL_CALLS, MODEL_CHAIN_STEPS, MODEL_SECONDS, MODEL_TOKENS

        MODEL_CALLS.labels(record.route, record.adapter, record.outcome.value).inc()
        MODEL_CHAIN_STEPS.labels(record.route, record.step, record.outcome.value).inc()
        if record.attempts:
            MODEL_SECONDS.labels(record.route, record.adapter).observe(record.latency_ms / 1000)
        MODEL_TOKENS.labels(record.route, "input").inc(record.input_tokens)
        MODEL_TOKENS.labels(record.route, "output").inc(record.output_tokens)


METRICS = MetricsSink()


class RecordingAuditSink:
    """For tests and tools without a database: keeps the refused calls in memory."""

    def __init__(self) -> None:
        self.records: list[CallRecord] = []

    def blocked(self, record: CallRecord) -> None:
        self.records.append(record)


class DatabaseAuditSink:
    """Writes each refused call to ``audit_log`` (IDs and short codes only)."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def blocked(self, record: CallRecord) -> None:
        scope = (
            tenant_transaction(self._engine, record.user_id)
            if record.user_id is not None
            else anonymous_transaction(self._engine)
        )
        with scope as session:
            write_audit(
                session,
                at=record.at,
                actor=Actor.SYSTEM,
                action=BLOCKED_ACTION,
                user_id=record.user_id,
                target_type="model_route",
                target_id=record.route,
                details={
                    "reason": record.reason,
                    "outcome": record.outcome.value,
                    "adapter": record.adapter,
                    "provider_kind": record.provider_kind.value,
                    "model": record.model,
                    "data_class": record.data_class.value,
                    "purpose": record.purpose,
                    "prompt_id": record.prompt_id,
                    "prompt_version": record.prompt_version,
                },
            )
