"""The immutable run context (REQ-4.22-09).

The authenticated context is injected once, when a run starts: the user and their data class,
the role and mode, the purpose, the sources the run may use and the configuration version.
:class:`RunContext` is a frozen dataclass with slots, so nothing can assign to it; tools receive
it but never a way to replace it; the planner's output can't name a user or a source outside
it; and the database keeps the stored copy (``agent_runs.run_context``) frozen with a trigger.

Allowed sources are the sources the Policy Enforcer finds eligible for the purpose, narrowed to
the ones the caller asked for. They can only narrow: on resume they are intersected with what is
eligible then (a source revoked while a run was paused is dropped), and a tool call that asks
for any other source is refused (REQ-4.22-11).
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from autonoetic_contracts.enums import DataClass, SourcePurpose

from autonoetic.agents.limits import LIMITS, RunLimits, RunMode
from autonoetic.agents.roles import AgentRole, role_spec
from autonoetic.policy.enforcer import PolicyEnforcer
from autonoetic.runs.config import config_version


@dataclass(frozen=True, slots=True)
class RunContext:
    run_id: UUID
    user_id: UUID
    data_class: DataClass
    role: AgentRole
    mode: RunMode
    workflow: str
    purpose: SourcePurpose
    allowed_source_ids: frozenset[UUID]
    config_version: str

    @property
    def limits(self) -> RunLimits:
        return LIMITS[self.mode]

    def as_record(self) -> dict[str, Any]:
        """What ``agent_runs.run_context`` stores: IDs and codes only."""
        return {
            "data_class": self.data_class.value,
            "purpose": self.purpose.value,
            "allowed_source_ids": sorted(str(s) for s in self.allowed_source_ids),
        }

    @classmethod
    def from_record(
        cls,
        *,
        run_id: UUID,
        user_id: UUID,
        role: str,
        mode: str,
        workflow: str,
        config_version: str,
        record: Mapping[str, Any],
    ) -> "RunContext":
        return cls(
            run_id=run_id,
            user_id=user_id,
            data_class=DataClass(record["data_class"]),
            role=AgentRole(role),
            mode=RunMode(mode),
            workflow=workflow,
            purpose=SourcePurpose(record["purpose"]),
            allowed_source_ids=frozenset(UUID(s) for s in record["allowed_source_ids"]),
            config_version=config_version,
        )


def agent_config(
    role: AgentRole, mode: RunMode, extra: Mapping[str, Any] | None = None
) -> tuple[str, dict[str, Any]]:
    """The configuration version of an agent run and the content it stands for: the role's
    allow-list and delegations, the limits for the mode, and anything else the workflow adds
    (its prompt version and model route, for example)."""
    spec = role_spec(role)
    return config_version(
        spec.workflow,
        {
            "agent": {
                "role": spec.role.value,
                "mode": mode.value,
                "tools": sorted(spec.tools),
                "delegates_to": sorted(r.value for r in spec.delegates_to),
                "limits": LIMITS[mode].as_dict(),
            },
            **(dict(extra) if extra else {}),
        },
    )


def inject_context(
    enforcer: PolicyEnforcer,
    *,
    run_id: UUID,
    role: AgentRole,
    mode: RunMode,
    purpose: SourcePurpose,
    config_version: str,
    sources: Iterable[UUID] | None = None,
) -> RunContext:
    """Build a run's context once, from the authenticated request, inside its tenant
    transaction. Product-use consent must be active; allowed sources are the eligible ones,
    narrowed to ``sources`` when given."""
    enforcer.require_product_consent()
    eligible = frozenset(enforcer.eligible_source_ids(purpose))
    allowed = eligible if sources is None else eligible & frozenset(sources)
    return RunContext(
        run_id=run_id,
        user_id=enforcer.ctx.user_id,
        data_class=enforcer.ctx.data_class,
        role=role,
        mode=mode,
        workflow=role_spec(role).workflow,
        purpose=purpose,
        allowed_source_ids=allowed,
        config_version=config_version,
    )
