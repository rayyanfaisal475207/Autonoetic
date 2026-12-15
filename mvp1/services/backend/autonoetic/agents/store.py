"""Where agent runs, their checkpoints and their tool calls are kept (REQ-4.22-12, REQ-4.22-13).

LangGraph decision (ADR 005, consequences): MVP 2 does not add ``langgraph``. The checkpointer
here is framework-neutral and shaped like LangGraph's ``BaseCheckpointSaver``: a run ID is its
``thread_id``, ``seq`` its ``checkpoint_id``, and :meth:`Checkpointer.put`,
:meth:`Checkpointer.latest` and :meth:`Checkpointer.history` correspond to ``put``,
``get_tuple`` and ``list``. When a workflow first needs LangGraph, a saver over the same
``agent_checkpoints`` table (with its RLS and isolation tests) plugs in behind this interface.

:class:`PostgresAgentStore` commits each write in its own tenant transaction, so a checkpoint is
durable as soon as :meth:`put` returns and a crashed worker resumes from it. The run's own
records are written here, never by an agent or a tool. :class:`MemoryAgentStore` keeps the same
records in memory for unit tests.
"""

import copy
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol
from uuid import UUID, uuid4

from autonoetic_contracts.enums import DataClass, SourcePurpose
from sqlalchemy import Engine, delete, select

from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import AgentCheckpoint, AgentRun, AgentToolCall
from autonoetic.policy.context import AuthContext
from autonoetic.policy.enforcer import PolicyEnforcer
from autonoetic.runs.record import RunSpec, finish_run, start_run


@dataclass(frozen=True, slots=True)
class Checkpoint:
    run_id: UUID
    user_id: UUID
    seq: int
    node: str
    state: dict[str, Any]
    counters: dict[str, Any]
    interrupt: str | None
    created_at: datetime


@dataclass(frozen=True, slots=True)
class StoredRun:
    run_id: UUID
    user_id: UUID
    workflow: str
    role: str | None
    mode: str | None
    config_version: str
    run_context: dict[str, Any] | None
    status: str


@dataclass(frozen=True, slots=True)
class ToolCallRecord:
    run_id: UUID
    user_id: UUID
    step: int
    role: str
    tool: str
    outcome: str
    reason_code: str | None
    at: datetime


@dataclass(frozen=True, slots=True)
class RunEnd:
    status: str
    termination_reason: str | None
    steps: list[dict[str, Any]]
    counters: dict[str, Any]
    trace: dict[str, Any]
    latency_ms: float
    at: datetime


class Checkpointer(Protocol):
    def put(self, checkpoint: Checkpoint) -> None:
        """Save a checkpoint durably (and the counters on the run record)."""

    def latest(self, user_id: UUID, run_id: UUID) -> Checkpoint | None:
        """The checkpoint with the highest ``seq``, or ``None``."""

    def history(self, user_id: UUID, run_id: UUID) -> list[Checkpoint]:
        """Every checkpoint of the run, oldest first."""


class AgentStore(Checkpointer, Protocol):
    def start(self, spec: RunSpec, now: datetime) -> None: ...

    def load(self, user_id: UUID, run_id: UUID) -> StoredRun | None: ...

    def record_call(self, call: ToolCallRecord) -> None: ...

    def set_status(self, user_id: UUID, run_id: UUID, status: str) -> None:
        """``running`` or ``paused`` (an unfinished run only)."""

    def finish(self, user_id: UUID, run_id: UUID, end: RunEnd) -> None:
        """Finish the run record and drop its checkpoints: they exist only to resume it, and
        they hold what the run found."""

    def eligible_sources(
        self, user_id: UUID, data_class: DataClass, purpose: SourcePurpose
    ) -> frozenset[UUID] | None:
        """Sources eligible for ``purpose`` now; ``None`` when product-use consent is off."""


def _checkpoint(row: AgentCheckpoint) -> Checkpoint:
    return Checkpoint(
        run_id=row.run_id,
        user_id=row.user_id,
        seq=row.seq,
        node=row.node,
        state=row.state,
        counters=row.counters,
        interrupt=row.interrupt,
        created_at=row.created_at,
    )


class PostgresAgentStore:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def start(self, spec: RunSpec, now: datetime) -> None:
        with tenant_transaction(self._engine, spec.user_id) as session:
            start_run(session, spec, now)

    def put(self, checkpoint: Checkpoint) -> None:
        with tenant_transaction(self._engine, checkpoint.user_id) as session:
            session.add(
                AgentCheckpoint(
                    id=uuid4(),
                    user_id=checkpoint.user_id,
                    run_id=checkpoint.run_id,
                    seq=checkpoint.seq,
                    node=checkpoint.node,
                    state=checkpoint.state,
                    counters=checkpoint.counters,
                    interrupt=checkpoint.interrupt,
                    created_at=checkpoint.created_at,
                )
            )
            run = session.get(AgentRun, checkpoint.run_id)
            if run is not None:
                _set_counters(run, checkpoint.counters)

    def latest(self, user_id: UUID, run_id: UUID) -> Checkpoint | None:
        with tenant_transaction(self._engine, user_id) as session:
            row = session.scalars(
                select(AgentCheckpoint)
                .where(AgentCheckpoint.run_id == run_id)
                .order_by(AgentCheckpoint.seq.desc())
                .limit(1)
            ).first()
            return _checkpoint(row) if row is not None else None

    def history(self, user_id: UUID, run_id: UUID) -> list[Checkpoint]:
        with tenant_transaction(self._engine, user_id) as session:
            rows = session.scalars(
                select(AgentCheckpoint)
                .where(AgentCheckpoint.run_id == run_id)
                .order_by(AgentCheckpoint.seq)
            )
            return [_checkpoint(r) for r in rows]

    def load(self, user_id: UUID, run_id: UUID) -> StoredRun | None:
        with tenant_transaction(self._engine, user_id) as session:
            run = session.get(AgentRun, run_id)
            if run is None:
                return None
            return StoredRun(
                run_id=run.id,
                user_id=run.user_id,
                workflow=run.workflow,
                role=run.role,
                mode=run.mode,
                config_version=run.config_version,
                run_context=run.run_context,
                status=run.status,
            )

    def record_call(self, call: ToolCallRecord) -> None:
        with tenant_transaction(self._engine, call.user_id) as session:
            session.add(
                AgentToolCall(
                    id=uuid4(),
                    user_id=call.user_id,
                    run_id=call.run_id,
                    step=call.step,
                    role=call.role,
                    tool=call.tool,
                    outcome=call.outcome,
                    reason_code=call.reason_code,
                    created_at=call.at,
                )
            )

    def set_status(self, user_id: UUID, run_id: UUID, status: str) -> None:
        with tenant_transaction(self._engine, user_id) as session:
            run = session.get(AgentRun, run_id)
            if run is not None:
                run.status = status

    def finish(self, user_id: UUID, run_id: UUID, end: RunEnd) -> None:
        with tenant_transaction(self._engine, user_id) as session:
            run = session.get(AgentRun, run_id)
            if run is None:
                return
            # Counters first: once finish_run marks it finished, an agent run is final.
            _set_counters(run, end.counters)
            finish_run(
                session,
                run,
                status=end.status,
                termination_reason=end.termination_reason,
                steps=end.steps,
                usage=None,
                latency_ms=end.latency_ms,
                trace=end.trace,
                now=end.at,
            )
            session.execute(delete(AgentCheckpoint).where(AgentCheckpoint.run_id == run_id))

    def eligible_sources(
        self, user_id: UUID, data_class: DataClass, purpose: SourcePurpose
    ) -> frozenset[UUID] | None:
        with tenant_transaction(self._engine, user_id) as session:
            enforcer = PolicyEnforcer(session, AuthContext(user_id, user_id, data_class))
            if not enforcer.product_consent_active():
                return None
            return frozenset(enforcer.eligible_source_ids(purpose))


def _set_counters(run: AgentRun, counters: dict[str, Any]) -> None:
    run.limits_used = dict(counters)
    run.model_calls = int(counters.get("model_calls", 0))
    run.tokens_in = int(counters.get("tokens_in", 0))
    run.tokens_out = int(counters.get("tokens_out", 0))


@dataclass
class MemoryAgentStore:
    """The same records in memory (unit tests). ``sources`` answers
    :meth:`eligible_sources`; by default every source a run was started with stays eligible."""

    sources: Callable[[UUID, SourcePurpose], frozenset[UUID] | None] | None = None
    runs: dict[UUID, dict[str, Any]] = field(default_factory=dict)
    checkpoints: dict[UUID, list[Checkpoint]] = field(default_factory=dict)
    calls: list[ToolCallRecord] = field(default_factory=list)

    def start(self, spec: RunSpec, now: datetime) -> None:
        self.runs[spec.run_id] = {
            "spec": spec,
            "status": "running",
            "termination_reason": None,
            "limits_used": {},
            "trace": None,
            "steps": [],
            "started_at": now,
            "finished_at": None,
        }

    def put(self, checkpoint: Checkpoint) -> None:
        self.checkpoints.setdefault(checkpoint.run_id, []).append(copy.deepcopy(checkpoint))
        self.runs[checkpoint.run_id]["limits_used"] = dict(checkpoint.counters)

    def latest(self, user_id: UUID, run_id: UUID) -> Checkpoint | None:
        if self._run(user_id, run_id) is None:
            return None
        saved = self.checkpoints.get(run_id, [])
        return copy.deepcopy(saved[-1]) if saved else None

    def history(self, user_id: UUID, run_id: UUID) -> list[Checkpoint]:
        if self._run(user_id, run_id) is None:
            return []
        return copy.deepcopy(self.checkpoints.get(run_id, []))

    def load(self, user_id: UUID, run_id: UUID) -> StoredRun | None:
        run = self._run(user_id, run_id)
        if run is None:
            return None
        spec: RunSpec = run["spec"]
        return StoredRun(
            run_id=spec.run_id,
            user_id=spec.user_id,
            workflow=spec.workflow,
            role=spec.role,
            mode=spec.mode,
            config_version=spec.config_version,
            run_context=copy.deepcopy(spec.run_context),
            status=run["status"],
        )

    def record_call(self, call: ToolCallRecord) -> None:
        self.calls.append(call)

    def set_status(self, user_id: UUID, run_id: UUID, status: str) -> None:
        run = self._run(user_id, run_id)
        if run is not None and run["finished_at"] is None:
            run["status"] = status

    def finish(self, user_id: UUID, run_id: UUID, end: RunEnd) -> None:
        run = self._run(user_id, run_id)
        if run is None or run["finished_at"] is not None:
            return
        run.update(
            status=end.status,
            termination_reason=end.termination_reason,
            limits_used=dict(end.counters),
            trace=end.trace,
            steps=end.steps,
            finished_at=end.at,
        )
        self.checkpoints.pop(run_id, None)

    def eligible_sources(
        self, user_id: UUID, data_class: DataClass, purpose: SourcePurpose
    ) -> frozenset[UUID] | None:
        if self.sources is not None:
            return self.sources(user_id, purpose)
        return frozenset(
            UUID(s)
            for run in self.runs.values()
            if run["spec"].user_id == user_id and run["spec"].run_context
            for s in run["spec"].run_context["allowed_source_ids"]
        )

    def _run(self, user_id: UUID, run_id: UUID) -> dict[str, Any] | None:
        run = self.runs.get(run_id)
        return run if run is not None and run["spec"].user_id == user_id else None
