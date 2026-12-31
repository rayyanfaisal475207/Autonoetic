"""From a :class:`PlanResult` to ``PlanProposal v1`` (REQ-4.13-17), and plain explanations.

The Planning Agent (M3-08) owns the proposal's identity, trigger and storage; it calls
:func:`to_proposal` with them. The conversion adds nothing the engine did not decide, and the
contract's validators run on the result (sessions inside the horizon, no overlap, reason codes
and evidence on every session, only REQ-4.13-10's options for an infeasible milestone).

:func:`explain` renders a session's reason codes as fixed sentences from the configuration
(REQ-4.13-09): no model writes them.
"""

from datetime import datetime
from uuid import UUID

from autonoetic_contracts.planning import (
    InfeasibleMilestone,
    PlanAssumption,
    PlanConflict,
    PlanProposal,
    PlanRunnerUp,
    PlanSession,
    PlanTrigger,
)

from autonoetic.planning.config import PlanningConfig, default_config
from autonoetic.planning.model import PlannedSession, PlanResult


def explain(session: PlannedSession, config: PlanningConfig | None = None) -> list[str]:
    """The plain explanation of each of the session's reason codes, in a fixed order."""
    reasons = (config or default_config()).reasons
    return [reasons[code] for code in session.reason_codes if code in reasons]


def to_session(session: PlannedSession) -> PlanSession:
    return PlanSession(
        session_id=session.session_id,
        goal_id=session.goal_id,
        milestone_id=session.milestone_id,
        start=session.start,
        end=session.end,
        reason_codes=list(session.reason_codes),
        evidence_ids=list(session.evidence_ids),
        observation_ids=list(session.observation_ids)[:20],
    )


def to_proposal(
    result: PlanResult,
    *,
    proposal_id: UUID,
    trigger: PlanTrigger,
    generated_at: datetime,
    agent_run_id: UUID | None = None,
    assumptions: list[PlanAssumption] | None = None,
    conflicts: list[PlanConflict] | None = None,
) -> PlanProposal:
    """The best plan as a proposal, with the runner-up kept for "Why not X". Every active
    goal the engine considered is listed, whether or not it got a session. ``conflicts``
    (M3-09's goal competitions) are kept when every goal they name was considered."""
    goals = sorted({s.goal_id for s in result.slack}, key=str)
    if not goals:
        raise ValueError("there is no active goal to propose a plan for")
    runner_up = None
    if result.runner_up is not None:
        runner_up = PlanRunnerUp(
            summary=result.runner_up.summary,
            sessions=[to_session(s) for s in result.runner_up.sessions],
            losing_factors=dict(result.losing_factors),
        )
    return PlanProposal(
        proposal_id=proposal_id,
        trigger=trigger,
        horizon=result.horizon,
        goals_considered=goals,
        sessions=[to_session(s) for s in result.best.sessions],
        infeasible=[
            InfeasibleMilestone(
                milestone_id=item.milestone_id,
                goal_id=item.goal_id,
                shortfall_hours=item.shortfall_hours,
                options=list(item.options),
                evidence_ids=list(item.evidence_ids),
            )
            for item in result.best.infeasible
        ],
        runner_up=runner_up,
        assumptions=assumptions or [],
        conflicts=[c for c in conflicts or [] if set(c.goal_ids) <= set(goals)],
        generated_at=generated_at,
        agent_run_id=agent_run_id,
        config_version=result.config_version,
    )
