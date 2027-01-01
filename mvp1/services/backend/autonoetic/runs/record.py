"""Write run records: an ``agent_runs`` row and its decision trace.

A decision trace holds IDs, reason codes, labels such as ``E1``, numbers and timestamps, never
text from a document, a calendar or a question (REQ-4.9-14). :func:`check_trace` enforces it,
so a run cannot store a trace that breaks the rule.
"""

import re
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from autonoetic.db.models import AgentRun, DecisionTrace
from autonoetic.llm_gateway.types import CallRecord
from autonoetic.runs.config import register

# An ID, a code or a timestamp: no spaces, nothing long enough to carry a sentence.
_TOKEN = re.compile(r"^[A-Za-z0-9_:.+\-]{0,64}$")


class TraceTextError(ValueError):
    """A decision trace held something other than IDs, codes, numbers and timestamps."""


def check_trace(value: Any, path: str = "trace") -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str) or not _TOKEN.match(key):
                raise TraceTextError(f"{path}: key is not a code")
            check_trace(item, f"{path}.{key}")
    elif isinstance(value, list | tuple):
        for index, item in enumerate(value):
            check_trace(item, f"{path}[{index}]")
    elif isinstance(value, str):
        if not _TOKEN.match(value):
            raise TraceTextError(f"{path}: text is not an ID or a code")
    elif value is not None and not isinstance(value, bool | int | float):
        raise TraceTextError(f"{path}: unsupported value {type(value).__name__}")


@dataclass
class RunUsage:
    """Counts the model calls made for one run (set as ``CallContext.usage``)."""

    records: list[CallRecord] = field(default_factory=list)

    def record(self, record: CallRecord) -> None:
        self.records.append(record)

    @property
    def calls(self) -> int:
        return sum(1 for r in self.records if r.attempts)

    @property
    def tokens_in(self) -> int:
        return sum(r.input_tokens for r in self.records)

    @property
    def tokens_out(self) -> int:
        return sum(r.output_tokens for r in self.records)


@dataclass
class Steps:
    """Named steps of a run with how long each took (PERF-02/03 later read these)."""

    items: list[dict[str, Any]] = field(default_factory=list)

    @contextmanager
    def step(self, name: str, usage: "RunUsage | None" = None) -> Iterator[None]:
        """Times a step. With ``usage``, the step also lists the model calls made inside it:
        each call's time, tokens and, when the server reports them, its own load, prefill and
        decode times (PERF-03 profiling; numbers only)."""
        started = time.perf_counter()
        first = len(usage.records) if usage is not None else 0
        try:
            yield
        finally:
            self.add(name, (time.perf_counter() - started) * 1000)
            if usage is not None and len(usage.records) > first:
                self.items[-1]["calls"] = [
                    {
                        "ms": r.latency_ms,
                        "tokens_in": r.input_tokens,
                        "tokens_out": r.output_tokens,
                        **(r.timings or {}),
                        # The fallback chain beyond a champion that answered (REQ-4.22-06).
                        **(
                            {"step": r.step, "outcome": r.outcome.value}
                            if r.step != "champion" or r.outcome.value != "ok"
                            else {}
                        ),
                    }
                    for r in usage.records[first:]
                ]

    def add(self, name: str, ms: float) -> None:
        self.items.append({"name": name, "ms": round(ms, 3)})

    @property
    def names(self) -> list[str]:
        return [s["name"] for s in self.items]


@dataclass(frozen=True)
class RunSpec:
    """What is known when a run starts."""

    run_id: UUID
    user_id: UUID
    workflow: str  # cross_source_qa | memory_extraction | suggestion | chat_turn | ...
    trigger: str  # user | regenerate | system | evaluation
    config_version: str
    config: dict[str, Any]
    limits: dict[str, Any]
    condition: str | None = None
    # Agent runs only (migration 0034): fixed when the run starts, never changed after.
    role: str | None = None
    mode: str | None = None
    run_context: dict[str, Any] | None = None


def start_run(session: Session, spec: RunSpec, now: datetime) -> AgentRun:
    if spec.run_context is not None:
        check_trace(spec.run_context, "run_context")
    register(session, spec.config_version, spec.config, now)
    run = AgentRun(
        id=spec.run_id,
        user_id=spec.user_id,
        workflow=spec.workflow,
        trigger=spec.trigger,
        condition=spec.condition,
        config_version=spec.config_version,
        status="running",
        termination_reason=None,
        steps=[],
        model_calls=0,
        tokens_in=0,
        tokens_out=0,
        limits=spec.limits,
        latency_ms=None,
        started_at=now,
        finished_at=None,
        role=spec.role,
        mode=spec.mode,
        run_context=spec.run_context,
        limits_used={} if spec.role is not None else None,
    )
    session.add(run)
    session.flush()
    return run


def finish_run(
    session: Session,
    run: AgentRun,
    *,
    status: str,
    termination_reason: str | None,
    steps: list[dict[str, Any]],
    usage: RunUsage | None,
    latency_ms: float | None,
    trace: dict[str, Any],
    now: datetime,
) -> None:
    check_trace(trace)
    if termination_reason is not None:
        check_trace(termination_reason, "termination_reason")
    run.status = status
    run.termination_reason = termination_reason
    run.steps = steps
    if usage is not None:
        run.model_calls, run.tokens_in, run.tokens_out = (
            usage.calls,
            usage.tokens_in,
            usage.tokens_out,
        )
    run.latency_ms = latency_ms
    run.finished_at = now
    existing = session.get(DecisionTrace, run.id)
    if existing is None:
        session.add(DecisionTrace(run_id=run.id, user_id=run.user_id, trace=trace, created_at=now))
    else:
        existing.trace = trace
    session.flush()


def record_run(
    session: Session,
    spec: RunSpec,
    *,
    status: str,
    termination_reason: str | None,
    steps: list[dict[str, Any]],
    usage: RunUsage | None,
    latency_ms: float | None,
    trace: dict[str, Any],
    started_at: datetime,
    now: datetime,
) -> AgentRun:
    """Start and finish a run in one go (for runs whose result is known when it is stored)."""
    run = start_run(session, spec, started_at)
    finish_run(
        session,
        run,
        status=status,
        termination_reason=termination_reason,
        steps=steps,
        usage=usage,
        latency_ms=latency_ms,
        trace=trace,
        now=now,
    )
    return run
