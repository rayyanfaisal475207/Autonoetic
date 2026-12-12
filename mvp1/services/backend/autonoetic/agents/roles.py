"""The agent role registry: at most three roles, fixed in code (REQ-4.22-08; ADR 005).

Each role is named with the workflow that justifies it (ADR 005's table) and has a fixed tool
allow-list and the roles it may delegate to. The registry is built once, at import, from the
specs below and is read-only afterwards (a ``MappingProxyType`` of frozen specs with frozensets):
nothing at runtime can add a role, a tool or a permission. A role is introduced only when its
workflow needs stateful branching, approvals or resumption; no MVP 2 workflow starts one yet.

Allow-lists name deterministic, read-only tools. No tool on any list writes canonical data,
queries a store directly, calls a connector or sends a notification (REQ-4.22-09): the tools
wrap the services that already enforce policy, and :mod:`autonoetic.agents.policy` runs them in
a read-only transaction.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType

from autonoetic.agents.errors import RoleCeilingError, UnknownRoleError

MAX_ROLES = 3


class AgentRole(StrEnum):
    ORCHESTRATOR = "orchestrator"
    MEMORY = "memory"
    PLANNING = "planning"


@dataclass(frozen=True, slots=True)
class RoleSpec:
    role: AgentRole
    workflow: str  # the workflow that justifies the role (agent_runs.workflow)
    introduced_in: str  # the MVP whose workflow needs it (ADR 005)
    tools: frozenset[str]
    delegates_to: frozenset[AgentRole] = frozenset()


def build_registry(specs: Iterable[RoleSpec]) -> Mapping[AgentRole, RoleSpec]:
    """A read-only registry of at most :data:`MAX_ROLES` roles, each defined once."""
    specs = tuple(specs)
    if len(specs) > MAX_ROLES:
        raise RoleCeilingError(f"at most {MAX_ROLES} agent roles, got {len(specs)}")
    registry: dict[AgentRole, RoleSpec] = {}
    for spec in specs:
        if spec.role in registry:
            raise RoleCeilingError(f"role {spec.role.value!r} defined twice")
        registry[spec.role] = spec
    for spec in specs:
        unknown = spec.delegates_to - registry.keys()
        if unknown or spec.role in spec.delegates_to:
            raise RoleCeilingError(f"role {spec.role.value!r} delegates to an unknown role")
    return MappingProxyType(registry)


# Tools whose every call is a retrieval round (REQ-4.22-10: 2 per delegation). Fixed here, so a
# workflow can't register a retrieval tool that escapes the limit.
RETRIEVAL_TOOLS: frozenset[str] = frozenset({"retrieve_evidence"})

ROLES: Mapping[AgentRole, RoleSpec] = build_registry(
    (
        # A chat turn that may need to clarify, look further or ask for approval.
        RoleSpec(
            role=AgentRole.ORCHESTRATOR,
            workflow="chat_turn",
            introduced_in="MVP2-3",
            tools=frozenset({"plan_query", "check_sufficiency"}),
            delegates_to=frozenset({AgentRole.MEMORY, AgentRole.PLANNING}),
        ),
        # Sources disagree and the deterministic rules can't settle it.
        RoleSpec(
            role=AgentRole.MEMORY,
            workflow="conflict_review",
            introduced_in="MVP2",
            tools=frozenset(
                {"retrieve_evidence", "revalidate_evidence", "read_fact_history", "read_conflict"}
            ),
        ),
        # Goals, plans, tasks, and actions that need confirmation.
        RoleSpec(
            role=AgentRole.PLANNING,
            workflow="planning",
            introduced_in="MVP3-4",
            tools=frozenset({"read_commitments", "read_calendar_window", "draft_plan"}),
        ),
    )
)

ALL_TOOLS: frozenset[str] = frozenset().union(*(spec.tools for spec in ROLES.values()))


def role_spec(role: AgentRole | str) -> RoleSpec:
    try:
        return ROLES[AgentRole(role)]
    except (ValueError, KeyError):
        raise UnknownRoleError(f"{role!r} is not an agent role") from None
