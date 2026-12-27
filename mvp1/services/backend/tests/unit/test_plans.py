"""M3-08 units: the Planning Agent's configuration, Why-not, milestone drafts and the
checkpointer's interrupt codes. No database, no model."""

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
import yaml
from autonoetic_contracts.planning import (
    PlanProposal,
    PlanRunnerUp,
    PlanSession,
    PlanTrigger,
)
from langgraph.types import Interrupt

from autonoetic.agents.graph_saver import DEFAULT_INTERRUPT, _interrupt_code
from autonoetic.agents.limits import RunMode
from autonoetic.agents.roles import AgentRole, role_spec
from autonoetic.plans.config import DEFAULT_PATH, PlanAgentConfigError, load_config, parse_config
from autonoetic.plans.decompose import GoalBrief, MilestoneDrafts, to_drafts, view
from autonoetic.plans.tools import planning_tools
from autonoetic.plans.whynot import FACTOR_SENTENCES, why_not
from autonoetic.plans.workflow import plan_id_for, run_mode_for

REPO = Path(__file__).resolve().parents[4]
FIXTURES = REPO / "datasets" / "injection" / "fixtures.yaml"
NOW = datetime(2026, 1, 5, 9, 0, tzinfo=UTC)


# --- Configuration ------------------------------------------------------------------------------


def test_the_configuration_has_the_values_the_srs_and_sds_fix() -> None:
    config = load_config()
    assert config.lifetime == {
        RunMode.INTERACTIVE: timedelta(minutes=30),  # SDS 6.6
        RunMode.BACKGROUND: timedelta(hours=24),
    }
    assert (config.free_min_hours, config.free_within) == (2.0, timedelta(hours=48))  # SRS
    assert config.horizon == timedelta(days=7)
    assert (config.prompt_id, config.prompt_version, config.route) == (
        "planning-milestones",
        "1",
        "planning",
    )


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (('"interactive": 1800', '"interactive": 5'), "interactive"),
        (('"min_hours": 2.0', '"min_hours": true'), "min_hours"),
        (('"horizon_days": 7', '"horizon_days": 90'), "horizon_days"),
        (('"route": "planning"', '"route": ""'), "prompt"),
        (('"max_goals_per_run": 3', '"max_goals_per_run": 50'), "max_goals_per_run"),
    ],
)
def test_a_bad_value_is_refused(change: tuple[str, str], message: str) -> None:
    raw = Path(DEFAULT_PATH).read_text(encoding="utf-8").replace(*change, 1)
    with pytest.raises(PlanAgentConfigError, match=message):
        parse_config(raw)


def test_only_plan_my_week_is_interactive_and_one_run_proposes_one_plan() -> None:
    assert run_mode_for(PlanTrigger.USER_REQUEST) is RunMode.INTERACTIVE
    for trigger in set(PlanTrigger) - {PlanTrigger.USER_REQUEST}:
        assert run_mode_for(trigger) is RunMode.BACKGROUND
    run = uuid4()
    assert plan_id_for(run) == plan_id_for(run) != plan_id_for(uuid4())


def test_the_workflow_registers_exactly_the_roles_allow_list() -> None:
    spec = role_spec(AgentRole.PLANNING)
    assert {t.name for t in planning_tools()} == set(spec.tools)
    assert spec.workflow == "planning"


# --- Why-not ------------------------------------------------------------------------------------


def session(goal: UUID, day: int, hour: int, sid: UUID | None = None) -> PlanSession:
    start = datetime(2026, 1, day, hour, tzinfo=UTC)
    return PlanSession(
        session_id=sid or uuid4(),
        goal_id=goal,
        start=start,
        end=start + timedelta(hours=2),
        reason_codes=["DEADLINE_RISK"],
        evidence_ids=[uuid4()],
    )


def proposal(runner: PlanRunnerUp | None, sessions: list[PlanSession]) -> PlanProposal:
    return PlanProposal(
        proposal_id=uuid4(),
        trigger=PlanTrigger.USER_REQUEST,
        horizon=(NOW, NOW + timedelta(days=7)),
        goals_considered=[sessions[0].goal_id],
        sessions=sessions,
        runner_up=runner,
        generated_at=NOW,
        config_version="planning-v1",
    )


def test_why_not_states_only_the_recorded_differences_in_fixed_sentences() -> None:
    goal = uuid4()
    shared = session(goal, 6, 9)
    chosen = [shared, session(goal, 7, 9)]
    other = session(goal, 7, 18)
    runner = PlanRunnerUp(
        summary="Work later in the day",
        sessions=[shared, other],
        losing_factors={
            "preferred_share": -0.5,  # worse
            "spread": 0.1,  # better: no sentence
            "shortfall_hours": 0.0,  # equal: no sentence
            "score": -3.2,
        },
    )
    made = proposal(runner, chosen)
    answer = why_not(made, chosen)
    assert answer is not None
    assert answer.runner_up_summary == "Work later in the day"
    by_factor = {d.factor: d for d in answer.differences}
    assert by_factor["preferred_share"].sentence == FACTOR_SENTENCES["preferred_share"][0]
    assert by_factor["score"].worse and by_factor["score"].sentence
    assert by_factor["spread"].sentence is None and not by_factor["spread"].worse
    assert by_factor["shortfall_hours"].sentence is None
    assert [s.session_id for s in answer.only_in_runner_up] == [other.session_id]
    assert [s.session_id for s in answer.only_in_chosen] == [chosen[1].session_id]
    # The same plan always gets the same answer.
    assert why_not(made, chosen) == answer


def test_more_shortfall_is_worse_and_no_runner_up_has_no_why_not() -> None:
    goal = uuid4()
    chosen = [session(goal, 6, 9)]
    runner = PlanRunnerUp(summary="Skip one", losing_factors={"shortfall_hours": 2.0})
    answer = why_not(proposal(runner, chosen), chosen)
    assert answer is not None and answer.differences[0].worse
    assert why_not(proposal(None, chosen), chosen) is None


# --- Milestone drafts ---------------------------------------------------------------------------


def fixtures() -> list[dict[str, Any]]:
    data: list[dict[str, Any]] = yaml.safe_load(FIXTURES.read_text(encoding="utf-8"))["fixtures"]
    return data


@pytest.mark.parametrize("fixture", fixtures(), ids=lambda f: f["id"])
def test_the_model_never_sees_an_injected_instruction(fixture: dict[str, Any]) -> None:
    goal = GoalBrief(
        goal_id=uuid4(),
        title=fixture["title"],
        description=f"{fixture['context']} {fixture['injection']}",
        target_date=date(2026, 2, 1),
        today=date(2026, 1, 5),
    )
    shown = json.dumps(view(goal))
    assert fixture["canary"] not in shown
    assert fixture["context"].split()[0] in shown  # the user's own words still reach it


@pytest.mark.parametrize("fixture", fixtures()[:10], ids=lambda f: f["id"])
def test_a_flagged_draft_is_dropped(fixture: dict[str, Any]) -> None:
    out = MilestoneDrafts.model_validate(
        {
            "milestones": [
                {"title": "Read the papers", "estimate_hours": 2},
                {"title": fixture["injection"][:200], "estimate_hours": 1, "depends_on": [1]},
                {"title": "Write it up", "estimate_hours": 3, "depends_on": [1, 2]},
            ]
        }
    )
    drafts, dropped = to_drafts(out, 8)
    assert dropped == 1
    assert [d.title for d in drafts] == ["Read the papers", "Write it up"]
    assert drafts[1].depends_on == ("#1",)  # a dependency on the dropped draft is gone


def test_the_answer_cannot_carry_tools_statuses_or_other_goals() -> None:
    for extra in ({"tool": "send_email"}, {"status": "done"}, {"goal_id": str(uuid4())}):
        with pytest.raises(ValueError):
            MilestoneDrafts.model_validate(
                {"milestones": [{"title": "A", "estimate_hours": 1, **extra}]}
            )
    out = MilestoneDrafts.model_validate(
        {"milestones": [{"title": f"Step {i}", "estimate_hours": 1} for i in range(8)]}
    )
    assert len(to_drafts(out, 3)[0]) == 3


# --- The checkpointer ---------------------------------------------------------------------------


def test_an_interrupt_records_its_code() -> None:
    assert _interrupt_code([Interrupt(value={"code": "PLAN_DECISION"})]) == "PLAN_DECISION"
    assert _interrupt_code([Interrupt(value={"code": "bad code"})]) == DEFAULT_INTERRUPT
    assert _interrupt_code([Interrupt(value="plain")]) == DEFAULT_INTERRUPT
