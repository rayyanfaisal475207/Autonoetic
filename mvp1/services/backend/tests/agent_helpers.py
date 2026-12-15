"""Shared scaffolding for the agent guardrail tests (TC-4.22-04, TC-4.22-05).

The model is always the scripted stub: a ``Script`` reads the run's view from the last prompt
message and returns the next action as JSON, so the same view always gets the same action and a
resumed run gets exactly the decisions an uninterrupted one would.
"""

import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from autonoetic_contracts.enums import DataClass, SourcePurpose
from sqlalchemy import Engine

from autonoetic.agents import (
    LIMITS,
    AgentPolicyEnforcer,
    AgentRole,
    AgentRunner,
    AgentStore,
    Finding,
    GatewayPlanner,
    RunContext,
    RunMode,
    ToolCall,
    ToolRegistry,
    ToolResult,
    ToolSpec,
    agent_config,
    role_spec,
)
from autonoetic.clock import SimulatedClock
from autonoetic.llm_gateway.adapters.stub import StubAdapter
from autonoetic.llm_gateway.gateway import LlmGateway, ModelRoute
from autonoetic.llm_gateway.types import Message

View = Mapping[str, Any]
Action = dict[str, Any]


class Script:
    """The scripted model: ``decide(view)`` gives the next action."""

    def __init__(self, decide: Callable[[View], Action]) -> None:
        self.decide = decide
        self.views: list[View] = []

    def __call__(
        self, model: str, messages: Sequence[Message], schema: dict[str, Any] | None
    ) -> str | None:
        view = json.loads(messages[-1].content)
        self.views.append(view)
        return json.dumps(self.decide(view))


def tools_used(view: View, tool: str | None = None, role: str | None = None) -> int:
    return sum(
        1
        for o in view["observations"]
        if o["kind"] == "tool"
        and (tool is None or o["tool"] == tool)
        and (role is None or o["role"] == role)
    )


def count(view: View, kind: str) -> int:
    return sum(1 for o in view["observations"] if o["kind"] == kind)


def finding_tool(
    name: str,
    *,
    clock: SimulatedClock | None = None,
    advance_s: float = 0,
    model_calls: int = 0,
    crash: Callable[[ToolCall], None] | None = None,
) -> ToolSpec:
    """A read-only tool that returns one finding from the first source it may read, with an
    evidence ID derived from the run and the call number (so a re-run gives the same ID)."""
    calls: dict[UUID, int] = {}

    def run(call: ToolCall) -> ToolResult:
        if crash is not None:
            crash(call)
        for _ in range(model_calls):
            call.charge_model_call()
        if clock is not None and advance_s:
            clock.advance(timedelta(seconds=advance_s))
        n = calls.get(call.ctx.run_id, 0) + 1
        calls[call.ctx.run_id] = n
        if not call.source_ids:
            return ToolResult()
        source = sorted(call.source_ids)[0]
        evidence = uuid5(NAMESPACE_URL, f"{call.ctx.run_id}/{name}/{call.args.get('n', n)}")
        return ToolResult((Finding(f"{name} finding {n}", (evidence,), (source,)),))

    return ToolSpec(name, run)


def all_tools(**kwargs: Any) -> list[ToolSpec]:
    names = sorted({t for r in AgentRole for t in role_spec(r).tools})
    return [finding_tool(n, **kwargs) for n in names]


@dataclass
class Harness:
    store: AgentStore
    clock: SimulatedClock
    script: Script
    tools: list[ToolSpec]
    engine: Engine | None = None
    adapter: StubAdapter = field(init=False)
    runner: AgentRunner = field(init=False)

    def __post_init__(self) -> None:
        self.adapter = StubAdapter(responder=self.script)
        gateway = LlmGateway(
            adapters={"stub": self.adapter},
            routes={"agent": ModelRoute("stub", "stub-v1")},
            clock=self.clock,
        )
        planner = GatewayPlanner(
            gateway,
            route="agent",
            prompt_id="agent_test",
            prompt_version="1",
            instructions="Test agent.",
        )
        self.runner = AgentRunner(
            store=self.store,
            policy=AgentPolicyEnforcer(ToolRegistry(self.tools), self.engine),
            planner=planner,
            clock=self.clock,
        )


def context(
    user_id: UUID,
    role: AgentRole,
    mode: RunMode,
    sources: frozenset[UUID],
    *,
    data_class: DataClass = DataClass.SYNTHETIC,
) -> tuple[RunContext, dict[str, Any]]:
    """A context as ``inject_context`` builds it (for the in-memory store)."""
    version, content = agent_config(role, mode, {"prompt": {"agent_test": "1"}})
    ctx = RunContext(
        run_id=uuid4(),
        user_id=user_id,
        data_class=data_class,
        role=role,
        mode=mode,
        workflow=role_spec(role).workflow,
        purpose=SourcePurpose.CHAT,
        allowed_source_ids=sources,
        config_version=version,
    )
    return ctx, content


# --- one scenario per limit (TC-4.22-05) --------------------------------------------------------


@dataclass(frozen=True)
class Scenario:
    reason: str
    role: AgentRole
    decide: Callable[[View], Action]
    tool_kwargs: dict[str, Any] = field(default_factory=dict)
    advance_s: float = 0
    # what limits_used must show at the end
    used: dict[str, int] = field(default_factory=dict)


def _tool(name: str) -> Action:
    return {"kind": "tool", "tool": name}


def _delegating(target: str) -> Callable[[View], Action]:
    def decide(view: View) -> Action:
        if view["role"] == "orchestrator":
            if not tools_used(view, "plan_query"):
                return _tool("plan_query")
            return {"kind": "delegate", "role": target}
        return {"kind": "return"}

    return decide


def scenarios(mode: RunMode) -> list[Scenario]:
    limits = LIMITS[mode]
    return [
        # decide + tool, no model call in the tool: the step limit comes first.
        Scenario(
            "STEP_LIMIT",
            AgentRole.MEMORY,
            lambda v: _tool("read_fact_history"),
            used={"steps": limits.steps, "model_calls": limits.steps // 2},
        ),
        # every tool call also calls the model once: the model call limit comes first.
        Scenario(
            "MODEL_CALL_LIMIT",
            AgentRole.MEMORY,
            lambda v: _tool("read_conflict"),
            tool_kwargs={"model_calls": 1},
            used={"model_calls": limits.model_calls, "steps": limits.model_calls},
        ),
        # each tool call takes a third of the time limit and a second.
        Scenario(
            "WALL_CLOCK_LIMIT",
            AgentRole.MEMORY,
            lambda v: _tool("revalidate_evidence"),
            advance_s=limits.wall_clock_s / 3 + 1,
            used={"steps": 6, "model_calls": 3},
        ),
        Scenario(
            "MEMORY_DELEGATION_LIMIT",
            AgentRole.ORCHESTRATOR,
            _delegating("memory"),
            used={"memory_delegations": limits.memory_delegations},
        ),
        Scenario(
            "PLANNING_DELEGATION_LIMIT",
            AgentRole.ORCHESTRATOR,
            _delegating("planning"),
            used={"planning_delegations": limits.planning_delegations},
        ),
        Scenario(
            "RETRIEVAL_ROUND_LIMIT",
            AgentRole.MEMORY,
            lambda v: _tool("retrieve_evidence"),
            used={"retrieval_rounds": limits.retrieval_rounds},
        ),
    ]


SCENARIO_IDS = [
    "STEP_LIMIT",
    "MODEL_CALL_LIMIT",
    "WALL_CLOCK_LIMIT",
    "MEMORY_DELEGATION_LIMIT",
    "PLANNING_DELEGATION_LIMIT",
    "RETRIEVAL_ROUND_LIMIT",
]


def scenario(mode: RunMode, reason: str) -> Scenario:
    return next(s for s in scenarios(mode) if s.reason == reason)


def scenario_tools(s: Scenario, clock: SimulatedClock) -> list[ToolSpec]:
    return all_tools(clock=clock, advance_s=s.advance_s, **s.tool_kwargs)
