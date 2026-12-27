"""Agent tools: read-only, registered once, called only through the policy gate.

A workflow that introduces an agent registers its tools in a :class:`ToolRegistry` when it is
built. Every tool:

* is named on at least one role's allow-list (:data:`autonoetic.agents.roles.ALL_TOOLS`), so a
  tool can't exist outside the registry;
* is read-only (``effect="read"``): a tool spec with any other effect is refused, and the
  session a tool gets is a read-only transaction (:mod:`autonoetic.agents.policy`);
* returns findings, each with at least one evidence ID (REQ-4.22-11: no fact without evidence).
  Changes an agent wants made are returned to the workflow, which hands them to the world-state
  service; an agent never writes them itself.
"""

import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from autonoetic.agents.context import RunContext
from autonoetic.agents.errors import CanonicalWriteRefused
from autonoetic.agents.roles import ALL_TOOLS

TOOL_NAME = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
READ = "read"


@dataclass(frozen=True, slots=True)
class Finding:
    """One thing a tool found, with the evidence it rests on and the sources that evidence
    came from (each must be one the call was allowed to read)."""

    text: str
    evidence_ids: tuple[UUID, ...]
    source_ids: tuple[UUID, ...]

    def __post_init__(self) -> None:
        if not self.text.strip():
            raise ValueError("a finding needs text")
        if not self.evidence_ids:
            raise ValueError("a finding needs at least one evidence ID")
        if not self.source_ids:
            raise ValueError("a finding needs the source its evidence came from")

    def as_dict(self) -> dict[str, Any]:
        return {
            "text": self.text,
            "evidence_ids": [str(e) for e in self.evidence_ids],
            "source_ids": [str(s) for s in self.source_ids],
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "Finding":
        return cls(
            str(data["text"]),
            tuple(UUID(str(e)) for e in data["evidence_ids"]),
            tuple(UUID(str(s)) for s in data["source_ids"]),
        )


@dataclass(frozen=True, slots=True)
class ToolResult:
    """What a tool returns. ``findings`` are facts with evidence, for a model to read;
    ``data`` holds the plain values a deterministic tool hands back to its own workflow (the
    Planning Agent's inputs and draft plan, M3-08). Neither is ever written by the tool."""

    findings: tuple[Finding, ...] = ()
    data: Mapping[str, Any] = MappingProxyType({})


@dataclass(frozen=True, slots=True)
class ToolCall:
    """What a tool receives: the frozen run context, a read-only tenant session (``None`` with
    the in-memory store), its arguments (read-only) and the sources it may read, which are
    always a subset of the context's allowed sources."""

    ctx: RunContext
    session: Session | None
    args: Mapping[str, Any]
    source_ids: frozenset[UUID]
    charge_model_call: Callable[[], None]


ToolFn = Callable[[ToolCall], ToolResult]


@dataclass(frozen=True, slots=True)
class ToolSpec:
    name: str
    fn: ToolFn
    effect: str = READ

    def __post_init__(self) -> None:
        if not TOOL_NAME.match(self.name):
            raise ValueError(f"tool name {self.name!r} is not a code")
        if self.effect != READ:
            raise CanonicalWriteRefused(f"agent tool {self.name!r} must be read-only")


class ToolRegistry:
    """The tools of one workflow, fixed when it is built."""

    def __init__(self, tools: Iterable[ToolSpec]) -> None:
        registry: dict[str, ToolSpec] = {}
        for tool in tools:
            if tool.name in registry:
                raise ValueError(f"tool {tool.name!r} registered twice")
            if tool.name not in ALL_TOOLS:
                raise ValueError(f"tool {tool.name!r} is on no role's allow-list")
            registry[tool.name] = tool
        self._tools: Mapping[str, ToolSpec] = MappingProxyType(registry)

    def get(self, name: str) -> ToolSpec | None:
        return self._tools.get(name)

    @property
    def names(self) -> frozenset[str]:
        return frozenset(self._tools)
