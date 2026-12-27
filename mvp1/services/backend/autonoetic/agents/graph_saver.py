"""LangGraph's checkpointer over ``agent_checkpoints`` (REQ-4.22-12; ADR 005, MVP3 M3-08).

ADR 005 left LangGraph out of MVP 2 and said the first workflow that needs it would add it
with a saver over the existing table, so every checkpoint keeps the table's row-level
security, its append-only trigger and the isolation suite's coverage. The Planning Agent
(``autonoetic.plans.workflow``) is that workflow. LangGraph's own PostgreSQL saver is not used:
it creates and migrates tables of its own, outside Alembic, with no ``user_id`` and no RLS.

A LangGraph thread is one agent run (``thread_id`` = ``agent_runs.id``). Each saver is bound
to one user, and every read and write runs in that user's tenant transaction, so a saver can
never read or write another user's run. Rows, in ``seq`` order:

* ``node = 'checkpoint'``: one LangGraph checkpoint (its ID, its parent, the serialized
  checkpoint and metadata) and the run's counters, which are copied onto ``agent_runs``;
* ``node = 'writes'``: the pending writes of one task against a checkpoint. A write to the
  interrupt channel records the interrupt's code in ``interrupt`` (a confirmation the run is
  waiting for).

Each append locks the run's ``agent_runs`` row, so the rows of one run are numbered one at a
time. Two workers cannot both continue one run: a checkpoint must follow the latest stored
checkpoint, so the second worker's is refused (``CHECKPOINT_CONFLICT``). Values are
serialized with LangGraph's serializer and kept base64-encoded in the ``jsonb`` state. The rows
exist only to resume the run: they are deleted when it finishes (``AgentStore.finish``).
"""

import base64
import re
from collections.abc import Iterator, Sequence
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import (
    WRITES_IDX_MAP,
    BaseCheckpointSaver,
    ChannelVersions,
    Checkpoint,
    CheckpointMetadata,
    CheckpointTuple,
    get_checkpoint_id,
    get_checkpoint_metadata,
    writes_sort_key,
)
from langgraph.checkpoint.serde.types import INTERRUPT
from sqlalchemy import Engine, delete, func, select

from autonoetic.agents.errors import RunNotResumableError
from autonoetic.clock import Clock
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import AgentCheckpoint, AgentRun

CHECKPOINT = "checkpoint"
WRITES = "writes"
INTERRUPT_CODE = re.compile(r"^[A-Z][A-Z0-9_]{0,63}$")
DEFAULT_INTERRUPT = "CONFIRMATION"


def _blob(typed: tuple[str, bytes]) -> dict[str, str]:
    kind, data = typed
    return {"t": kind, "b": base64.b64encode(data).decode("ascii")}


def _unblob(stored: dict[str, str]) -> tuple[str, bytes]:
    return stored["t"], base64.b64decode(stored["b"])


def _interrupt_code(value: Any) -> str:
    """The code of an interrupt LangGraph wrote (``interrupt({"code": ...})``)."""
    items = value if isinstance(value, list | tuple) else [value]
    for item in items:
        payload = getattr(item, "value", None)
        if isinstance(payload, dict):
            code = payload.get("code")
            if isinstance(code, str) and INTERRUPT_CODE.match(code):
                return code
    return DEFAULT_INTERRUPT


class AgentCheckpointSaver(BaseCheckpointSaver[int]):
    """A LangGraph checkpointer for one user's agent runs. Synchronous only."""

    def __init__(self, engine: Engine, user_id: UUID, clock: Clock) -> None:
        super().__init__()
        self._engine = engine
        self._user_id = user_id
        self._clock = clock

    # --- helpers --------------------------------------------------------------------------------

    @staticmethod
    def _run_id(config: RunnableConfig) -> UUID:
        return UUID(str(config["configurable"]["thread_id"]))

    @staticmethod
    def _ns(config: RunnableConfig) -> str:
        return str(config["configurable"].get("checkpoint_ns", ""))

    def _rows(self, run_id: UUID) -> list[AgentCheckpoint]:
        with tenant_transaction(self._engine, self._user_id) as session:
            return list(
                session.scalars(
                    select(AgentCheckpoint)
                    .where(AgentCheckpoint.run_id == run_id)
                    .order_by(AgentCheckpoint.seq)
                )
            )

    def _append(
        self,
        run_id: UUID,
        node: str,
        state: dict[str, Any],
        counters: dict[str, Any],
        interrupt: str | None,
    ) -> None:
        now: datetime = self._clock.now()
        with tenant_transaction(self._engine, self._user_id) as session:
            run = session.scalar(select(AgentRun).where(AgentRun.id == run_id).with_for_update())
            if run is None:
                raise RunNotResumableError("RUN_NOT_FOUND")
            if node == CHECKPOINT:
                # A checkpoint follows the latest one: a second worker continuing the same run
                # from an older state is refused. (A task's writes are not checked: LangGraph
                # stores them in the background, sometimes before their checkpoint.)
                latest = session.scalar(
                    select(AgentCheckpoint.state)
                    .where(AgentCheckpoint.run_id == run_id, AgentCheckpoint.node == CHECKPOINT)
                    .order_by(AgentCheckpoint.seq.desc())
                    .limit(1)
                )
                if (latest["checkpoint_id"] if latest else None) != state.get("parent_id"):
                    raise RunNotResumableError("CHECKPOINT_CONFLICT")
            seq = session.scalar(
                select(func.coalesce(func.max(AgentCheckpoint.seq), -1)).where(
                    AgentCheckpoint.run_id == run_id
                )
            )
            session.add(
                AgentCheckpoint(
                    id=uuid4(),
                    user_id=self._user_id,
                    run_id=run_id,
                    seq=int(seq if seq is not None else -1) + 1,
                    node=node,
                    state=state,
                    counters=counters,
                    interrupt=interrupt,
                    created_at=now,
                )
            )
            if node == CHECKPOINT and counters and run.finished_at is None:
                run.limits_used = dict(counters)
                run.model_calls = int(counters.get("model_calls", 0))

    def _tuple(
        self, run_id: UUID, ns: str, row: AgentCheckpoint, rows: Sequence[AgentCheckpoint]
    ) -> CheckpointTuple:
        state = row.state
        checkpoint_id = state["checkpoint_id"]
        found: dict[tuple[str, int], tuple[str, str, Any, str]] = {}
        for other in rows:
            s = other.state
            if s.get("kind") != WRITES or s["checkpoint_id"] != checkpoint_id or s["ns"] != ns:
                continue
            for write in s["writes"]:
                key = (s["task_id"], int(write["idx"]))
                if key[1] >= 0 and key in found:
                    continue  # the first write of a task wins, as in LangGraph's own savers
                found[key] = (
                    s["task_id"],
                    write["channel"],
                    self.serde.loads_typed(_unblob(write["value"])),
                    s["task_path"],
                )
        ordered = sorted(found.items(), key=lambda kv: writes_sort_key(kv[1][3], *kv[0]))
        thread = str(run_id)
        parent = state.get("parent_id")
        return CheckpointTuple(
            config={
                "configurable": {
                    "thread_id": thread,
                    "checkpoint_ns": ns,
                    "checkpoint_id": checkpoint_id,
                }
            },
            checkpoint=self.serde.loads_typed(_unblob(state["checkpoint"])),
            metadata=self.serde.loads_typed(_unblob(state["metadata"])),
            parent_config=(
                {
                    "configurable": {
                        "thread_id": thread,
                        "checkpoint_ns": ns,
                        "checkpoint_id": parent,
                    }
                }
                if parent
                else None
            ),
            pending_writes=[
                (task, channel, value) for task, channel, value, _ in (v for _, v in ordered)
            ],
        )

    # --- BaseCheckpointSaver --------------------------------------------------------------------

    def get_tuple(self, config: RunnableConfig) -> CheckpointTuple | None:
        run_id, ns = self._run_id(config), self._ns(config)
        rows = self._rows(run_id)
        points = [r for r in rows if r.state.get("kind") == CHECKPOINT and r.state.get("ns") == ns]
        wanted = get_checkpoint_id(config)
        if wanted:
            points = [r for r in points if r.state["checkpoint_id"] == wanted]
        if not points:
            return None
        return self._tuple(run_id, ns, points[-1], rows)

    def list(
        self,
        config: RunnableConfig | None,
        *,
        filter: dict[str, Any] | None = None,
        before: RunnableConfig | None = None,
        limit: int | None = None,
    ) -> Iterator[CheckpointTuple]:
        if config is None:
            return
        run_id, ns = self._run_id(config), self._ns(config)
        rows = self._rows(run_id)
        wanted = get_checkpoint_id(config)
        before_id = get_checkpoint_id(before) if before else None
        count = 0
        for row in reversed(rows):
            state = row.state
            if state.get("kind") != CHECKPOINT or state.get("ns") != ns:
                continue
            if wanted and state["checkpoint_id"] != wanted:
                continue
            if before_id and state["checkpoint_id"] >= before_id:
                continue
            found = self._tuple(run_id, ns, row, rows)
            if filter and any(found.metadata.get(k) != v for k, v in filter.items()):
                continue
            yield found
            count += 1
            if limit is not None and count >= limit:
                return

    def put(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> RunnableConfig:
        run_id, ns = self._run_id(config), self._ns(config)
        counters = checkpoint["channel_values"].get("counters")
        self._append(
            run_id,
            CHECKPOINT,
            {
                "kind": CHECKPOINT,
                "ns": ns,
                "checkpoint_id": checkpoint["id"],
                "parent_id": config["configurable"].get("checkpoint_id"),
                "checkpoint": _blob(self.serde.dumps_typed(checkpoint)),
                "metadata": _blob(
                    self.serde.dumps_typed(get_checkpoint_metadata(config, metadata))
                ),
            },
            dict(counters) if isinstance(counters, dict) else {},
            None,
        )
        return {
            "configurable": {
                "thread_id": str(run_id),
                "checkpoint_ns": ns,
                "checkpoint_id": checkpoint["id"],
            }
        }

    def put_writes(
        self,
        config: RunnableConfig,
        writes: Sequence[tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        if not writes:
            return
        run_id, ns = self._run_id(config), self._ns(config)
        stored = []
        interrupt: str | None = None
        for idx, (channel, value) in enumerate(writes):
            if channel == INTERRUPT:
                interrupt = _interrupt_code(value)
            stored.append(
                {
                    "idx": WRITES_IDX_MAP.get(channel, idx),
                    "channel": channel,
                    "value": _blob(self.serde.dumps_typed(value)),
                }
            )
        self._append(
            run_id,
            WRITES,
            {
                "kind": WRITES,
                "ns": ns,
                "checkpoint_id": config["configurable"]["checkpoint_id"],
                "task_id": task_id,
                "task_path": task_path,
                "writes": stored,
            },
            {},
            interrupt,
        )

    def delete_thread(self, thread_id: str) -> None:
        with tenant_transaction(self._engine, self._user_id) as session:
            session.execute(
                delete(AgentCheckpoint).where(AgentCheckpoint.run_id == UUID(str(thread_id)))
            )
