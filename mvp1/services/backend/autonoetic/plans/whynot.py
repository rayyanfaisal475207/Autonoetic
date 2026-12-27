"""Why not the runner-up plan (REQ-4.10-05; REQ-4.13-08; WORK_PLAN G-11).

The engine keeps one runner-up with its losing factors (runner-up minus best) when it makes a
plan, and the proposal stores both as they were proposed. Why-not reads only that record: the
runner-up's summary, the factor differences, and which sessions the two plans do not share.
Each factor difference becomes a fixed sentence from :data:`FACTOR_SENTENCES`; no model writes
any of it, so the same plan always gets the same Why-not.
"""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from autonoetic_contracts.planning import PlanProposal, PlanSession

# factor: (sentence when the runner-up is worse, the unit the difference is shown in)
FACTOR_SENTENCES: dict[str, tuple[str, str]] = {
    "shortfall_hours": (
        "It leaves more work unscheduled before its deadlines than the chosen plan.",
        "hours",
    ),
    "preferred_share": (
        "Fewer of its sessions fall in your preferred or stated work times.",
        "share of sessions",
    ),
    "deadline_margin": ("It finishes closer to the deadlines.", "share of the margin"),
    "spread": ("It bunches more sessions onto the same days.", "share"),
    "score": ("Its overall score is lower.", "points"),
}
# For shortfall a larger value is worse; for the other factors a smaller value is worse.
HIGHER_IS_WORSE = frozenset({"shortfall_hours"})
EPSILON = 1e-6


@dataclass(frozen=True)
class FactorDifference:
    factor: str
    difference: float  # runner-up minus chosen, as recorded
    unit: str
    worse: bool  # the runner-up is worse on this factor
    sentence: str | None  # set when worse


@dataclass(frozen=True)
class SessionSlot:
    session_id: UUID
    goal_id: UUID
    milestone_id: UUID | None
    start: datetime
    end: datetime


@dataclass(frozen=True)
class WhyNot:
    plan_id: UUID
    runner_up_summary: str
    differences: tuple[FactorDifference, ...]
    only_in_runner_up: tuple[SessionSlot, ...]
    only_in_chosen: tuple[SessionSlot, ...]


def _slot(session: PlanSession) -> SessionSlot:
    return SessionSlot(
        session.session_id, session.goal_id, session.milestone_id, session.start, session.end
    )


def why_not(proposal: PlanProposal, proposed_sessions: list[PlanSession]) -> WhyNot | None:
    """Why the runner-up was not chosen; None when the plan has no runner-up. Sessions are
    compared as they were proposed, so a later edit does not change the answer."""
    runner = proposal.runner_up
    if runner is None:
        return None
    differences = []
    for factor in (
        *FACTOR_SENTENCES.keys(),
        *sorted(set(runner.losing_factors) - FACTOR_SENTENCES.keys()),
    ):
        if factor not in runner.losing_factors:
            continue
        value = float(runner.losing_factors[factor])
        worse = value > EPSILON if factor in HIGHER_IS_WORSE else value < -EPSILON
        sentence, unit = FACTOR_SENTENCES.get(factor, (None, ""))
        differences.append(
            FactorDifference(factor, round(value, 4), unit, worse, sentence if worse else None)
        )
    chosen = {s.session_id: s for s in proposed_sessions}
    other = {s.session_id: s for s in runner.sessions}
    return WhyNot(
        plan_id=proposal.proposal_id,
        runner_up_summary=runner.summary,
        differences=tuple(differences),
        only_in_runner_up=tuple(
            _slot(other[k])
            for k in sorted(other.keys() - chosen.keys(), key=lambda k: other[k].start)
        ),
        only_in_chosen=tuple(
            _slot(chosen[k])
            for k in sorted(chosen.keys() - other.keys(), key=lambda k: chosen[k].start)
        ),
    )
