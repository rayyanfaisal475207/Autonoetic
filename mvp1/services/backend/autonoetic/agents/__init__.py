"""Agent guardrails (MVP2 8; SRS REQ-4.22-08 to REQ-4.22-12; ADR 005).

Typed pipelines are the default; an agent is added only where a workflow needs stateful
branching, approvals or resumption. Every agent reuses these guardrails:

* :mod:`~autonoetic.agents.roles`: at most three roles, fixed in code, each with a tool
  allow-list and the roles it may delegate to;
* :mod:`~autonoetic.agents.context`: the run context, injected once and immutable;
* :mod:`~autonoetic.agents.limits`: run and delegation limits (interactive / background);
* :mod:`~autonoetic.agents.policy`: the gate every tool call passes (``ToolNotAllowed``, no
  source outside the context, read-only tool sessions, so no canonical write);
* :mod:`~autonoetic.agents.store`: run records, durable PostgreSQL checkpoints and tool calls;
* :mod:`~autonoetic.agents.runner`: the bounded loop, which ends a run at a limit with a
  disclosed partial answer and resumes it from its last checkpoint.

No MVP 2 workflow starts an agent. The brief pipeline uses the same run record
(``agent_runs``, its ``agent_run_id``) and limits, without an agent.
"""

from autonoetic.agents.context import RunContext, agent_config, inject_context
from autonoetic.agents.errors import (
    CanonicalWriteRefused,
    DelegationNotAllowed,
    GuardrailError,
    LimitReachedError,
    RoleCeilingError,
    RunNotResumableError,
    SourceNotAllowed,
    ToolNotAllowed,
    UnknownRoleError,
)
from autonoetic.agents.limits import LIMITS, RunLimits, RunMode
from autonoetic.agents.planner import AgentAction, Claim, Decision, GatewayPlanner, Planner
from autonoetic.agents.policy import AgentPolicyEnforcer
from autonoetic.agents.roles import MAX_ROLES, ROLES, AgentRole, RoleSpec, role_spec
from autonoetic.agents.runner import AgentRunner, RunResult
from autonoetic.agents.store import (
    AgentStore,
    Checkpoint,
    Checkpointer,
    MemoryAgentStore,
    PostgresAgentStore,
)
from autonoetic.agents.tools import Finding, ToolCall, ToolRegistry, ToolResult, ToolSpec

__all__ = [
    "LIMITS",
    "MAX_ROLES",
    "ROLES",
    "AgentAction",
    "AgentPolicyEnforcer",
    "AgentRole",
    "AgentRunner",
    "AgentStore",
    "CanonicalWriteRefused",
    "Checkpoint",
    "Checkpointer",
    "Claim",
    "Decision",
    "DelegationNotAllowed",
    "Finding",
    "GatewayPlanner",
    "GuardrailError",
    "LimitReachedError",
    "MemoryAgentStore",
    "Planner",
    "PostgresAgentStore",
    "RoleCeilingError",
    "RoleSpec",
    "RunContext",
    "RunLimits",
    "RunMode",
    "RunNotResumableError",
    "RunResult",
    "SourceNotAllowed",
    "ToolCall",
    "ToolNotAllowed",
    "ToolRegistry",
    "ToolResult",
    "ToolSpec",
    "UnknownRoleError",
    "agent_config",
    "inject_context",
    "role_spec",
]
