"""The hook later modules register on: one handler per job kind.

A handler is called by the maintenance worker for one run of one user's job, with a
:class:`JobContext`. It opens its own tenant transaction (``tenant_transaction(ctx.engine,
ctx.user_id)``) and must be **idempotent by ``ctx.run_id``**: a run is delivered at least once
(a worker that dies mid-run leaves it to be sent again once its lease ends), and the run row
guarantees only that two attempts never overlap and that a finished run is never started again.

Registering a handler::

    from autonoetic.scheduling.registry import JobContext, JobRegistry

    def plan_week(ctx: JobContext) -> str | None:
        ...  # returns an optional outcome code for the run row, such as "no_goals"

    registry.register("weekly_planning", plan_week)

The worker's registry is built by :func:`autonoetic.scheduling.handlers.default_registry`; a
module adds its handler there. A kind with no handler is recorded ``skipped`` (``no_handler``).
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Engine

from autonoetic.clock import Clock


@dataclass(frozen=True)
class JobContext:
    engine: Engine
    clock: Clock
    user_id: UUID
    run_id: UUID
    job_id: UUID
    job_kind: str
    job_key: str
    source_id: UUID | None
    trigger: str  # schedule | manual
    scheduled_for: datetime
    time_zone: str
    attempt: int
    config_version: str
    params: dict[str, Any] = field(default_factory=dict)


JobHandler = Callable[[JobContext], str | None]


class JobRegistry:
    """Job kind → handler. One handler per kind; registering twice is a programming error."""

    def __init__(self) -> None:
        self._handlers: dict[str, JobHandler] = {}

    def register(self, kind: str, handler: JobHandler) -> None:
        if kind in self._handlers:
            raise ValueError(f"a handler for {kind!r} is already registered")
        self._handlers[kind] = handler

    def handler(self, kind: str) -> JobHandler | None:
        return self._handlers.get(kind)

    def kinds(self) -> frozenset[str]:
        return frozenset(self._handlers)
