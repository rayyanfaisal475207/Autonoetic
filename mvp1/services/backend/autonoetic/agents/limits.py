"""Run and delegation limits (REQ-4.22-10).

| Limit (interactive / background) | Value |
|---|---|
| Steps | 12 / 20 |
| Model calls | 10 / 16 |
| Wall clock | 30 / 120 s |
| Memory delegations | 3 / 4 |
| Retrieval rounds per delegation | 2 / 2 |
| Planning delegations | 2 / 3 |

A step is one node: a model decision, or one tool call. Model calls count the decisions and any
model call a tool makes inside its fixed steps. The wall clock counts active time only: a run
paused for a confirmation does not use it while it waits. Each limit allows exactly its value;
the next attempt raises :class:`LimitReachedError`, which ends the run with a recorded reason and a
disclosed partial answer or an abstention.

Limits are checked before every step and model call and after every tool call, so one blocking
call can overrun the wall clock by its own length; the model gateway's timeouts bound that.
"""

from collections.abc import Mapping
from dataclasses import asdict, dataclass, fields
from datetime import datetime
from enum import StrEnum
from types import MappingProxyType
from typing import Any

from autonoetic.agents.errors import LimitReachedError
from autonoetic.agents.roles import AgentRole
from autonoetic.clock import Clock


class RunMode(StrEnum):
    INTERACTIVE = "interactive"
    BACKGROUND = "background"


@dataclass(frozen=True, slots=True)
class RunLimits:
    steps: int
    model_calls: int
    wall_clock_s: float
    memory_delegations: int
    retrieval_rounds: int  # per delegation
    planning_delegations: int

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


LIMITS: Mapping[RunMode, RunLimits] = MappingProxyType(
    {
        RunMode.INTERACTIVE: RunLimits(
            steps=12,
            model_calls=10,
            wall_clock_s=30,
            memory_delegations=3,
            retrieval_rounds=2,
            planning_delegations=2,
        ),
        RunMode.BACKGROUND: RunLimits(
            steps=20,
            model_calls=16,
            wall_clock_s=120,
            memory_delegations=4,
            retrieval_rounds=2,
            planning_delegations=3,
        ),
    }
)


@dataclass
class Counters:
    """What a run has used so far (``agent_runs.limits_used``; saved in every checkpoint)."""

    steps: int = 0
    model_calls: int = 0
    memory_delegations: int = 0
    planning_delegations: int = 0
    retrieval_rounds: int = 0  # over the whole run
    active_s: float = 0.0
    tokens_in: int = 0
    tokens_out: int = 0

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "Counters":
        names = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in data.items() if k in names})


class RunBudget:
    """Counts one run segment against its limits. A segment runs from a start or a resume
    until the run pauses, finishes or crashes; the active time of earlier segments is in
    ``counters.active_s``."""

    def __init__(self, limits: RunLimits, counters: Counters, clock: Clock) -> None:
        self.limits = limits
        self.counters = counters
        self._clock = clock
        self._segment_start: datetime = clock.now()
        self._base_s = counters.active_s

    def elapsed_s(self) -> float:
        return self._base_s + (self._clock.now() - self._segment_start).total_seconds()

    def sync_clock(self) -> None:
        """Write the active time so far into the counters (before every checkpoint)."""
        self.counters.active_s = round(self.elapsed_s(), 3)

    def check_clock(self) -> None:
        self.sync_clock()
        if self.counters.active_s > self.limits.wall_clock_s:
            raise LimitReachedError("WALL_CLOCK_LIMIT", "wall_clock_s", self.limits.wall_clock_s)

    def take_step(self) -> None:
        self.check_clock()
        if self.counters.steps >= self.limits.steps:
            raise LimitReachedError("STEP_LIMIT", "steps", self.limits.steps)
        self.counters.steps += 1

    def take_model_call(self) -> None:
        self.check_clock()
        if self.counters.model_calls >= self.limits.model_calls:
            raise LimitReachedError("MODEL_CALL_LIMIT", "model_calls", self.limits.model_calls)
        self.counters.model_calls += 1

    def take_decision(self) -> None:
        """One ``decide`` step: a step and a model call, both checked before either counts."""
        self.check_clock()
        if self.counters.steps >= self.limits.steps:
            raise LimitReachedError("STEP_LIMIT", "steps", self.limits.steps)
        if self.counters.model_calls >= self.limits.model_calls:
            raise LimitReachedError("MODEL_CALL_LIMIT", "model_calls", self.limits.model_calls)
        self.counters.steps += 1
        self.counters.model_calls += 1

    def take_delegation(self, target: AgentRole) -> None:
        if target is AgentRole.MEMORY:
            if self.counters.memory_delegations >= self.limits.memory_delegations:
                raise LimitReachedError(
                    "MEMORY_DELEGATION_LIMIT",
                    "memory_delegations",
                    self.limits.memory_delegations,
                )
            self.counters.memory_delegations += 1
        elif target is AgentRole.PLANNING:
            if self.counters.planning_delegations >= self.limits.planning_delegations:
                raise LimitReachedError(
                    "PLANNING_DELEGATION_LIMIT",
                    "planning_delegations",
                    self.limits.planning_delegations,
                )
            self.counters.planning_delegations += 1

    def take_retrieval_round(self, rounds_in_delegation: int) -> None:
        """``rounds_in_delegation``: rounds already used by the current delegation."""
        if rounds_in_delegation >= self.limits.retrieval_rounds:
            raise LimitReachedError(
                "RETRIEVAL_ROUND_LIMIT", "retrieval_rounds", self.limits.retrieval_rounds
            )
        self.counters.retrieval_rounds += 1
