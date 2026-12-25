"""Goals, milestones, checkpoints, tasks and ``PlanProposal v1`` (contracts 1.7.0, M3-00)."""

from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID

import pytest
from pydantic import ValidationError

from autonoetic_contracts.extraction import TemporalPrecision
from autonoetic_contracts.goals import (
    Checkpoint,
    CheckpointReport,
    CheckpointStatus,
    Goal,
    GoalMilestone,
    GoalStatus,
    Task,
    TaskStatus,
    check_milestones,
    goal_transition_allowed,
)
from autonoetic_contracts.planning import (
    PlanProposal,
    PlanSession,
    PlanStatus,
    ResolutionOption,
    SessionDecision,
)


def _id(n: int) -> UUID:
    return UUID(f"0190f5c9-0000-7000-8000-{n:012d}")


AT = datetime(2026, 12, 20, 18, 0, tzinfo=UTC)
GOAL, OTHER_GOAL, M1, M2, M3 = _id(1), _id(2), _id(3), _id(4), _id(5)
EV, EV2 = _id(10), _id(11)


def _goal(**overrides: Any) -> Goal:
    data: dict[str, Any] = {
        "goal_id": GOAL,
        "title": "Submit the thesis draft",
        "origin": "user",
        "created_at": AT,
        "updated_at": AT,
    }
    return Goal.model_validate(data | overrides)


# --- goals -------------------------------------------------------------------------------------


def test_a_goal_starts_as_a_draft() -> None:
    goal = _goal()
    assert goal.status is GoalStatus.DRAFT
    assert not goal.completion_condition_confirmed


def test_a_goal_is_active_only_with_a_confirmed_condition() -> None:
    with pytest.raises(ValidationError, match="confirmed completion condition"):
        _goal(status="active", completion_condition="Draft sent to Dr Noor")
    goal = _goal(
        status="active",
        completion_condition="Draft sent to Dr Noor",
        completion_condition_confirmed=True,
    )
    assert goal.status is GoalStatus.ACTIVE


def test_a_confirmed_condition_needs_its_text() -> None:
    with pytest.raises(ValidationError, match="needs its text"):
        _goal(completion_condition_confirmed=True)


def test_an_extracted_goal_cites_its_evidence() -> None:
    with pytest.raises(ValidationError, match="cites its evidence"):
        _goal(origin="extraction_confirmed")
    assert _goal(origin="extraction_confirmed", evidence_ids=[EV]).evidence_ids == [EV]


def test_the_goal_state_machine() -> None:
    assert goal_transition_allowed(GoalStatus.DRAFT, GoalStatus.ACTIVE)
    assert goal_transition_allowed(GoalStatus.ACTIVE, GoalStatus.CHANGED)
    assert goal_transition_allowed(GoalStatus.CHANGED, GoalStatus.ACTIVE)
    assert not goal_transition_allowed(GoalStatus.DRAFT, GoalStatus.COMPLETED)
    assert not goal_transition_allowed(GoalStatus.COMPLETED, GoalStatus.ACTIVE)
    assert not goal_transition_allowed(GoalStatus.ABANDONED, GoalStatus.ACTIVE)


# --- milestones --------------------------------------------------------------------------------


def _milestone(mid: UUID, order: int, **overrides: Any) -> GoalMilestone:
    data: dict[str, Any] = {
        "milestone_id": mid,
        "goal_id": GOAL,
        "order_index": order,
        "title": f"Chapter {order}",
        "estimate_hours": 6,
    }
    return GoalMilestone.model_validate(data | overrides)


def test_a_milestone_estimate_is_positive() -> None:
    with pytest.raises(ValidationError):
        _milestone(M1, 1, estimate_hours=0)


def test_a_milestone_never_depends_on_itself() -> None:
    with pytest.raises(ValidationError, match="itself"):
        _milestone(M1, 1, depends_on=[M1])


def test_a_milestone_due_matches_its_precision() -> None:
    with pytest.raises(ValidationError, match="precision"):
        _milestone(M1, 1, due=date(2027, 1, 10))
    ms = _milestone(M1, 1, due=date(2027, 1, 10), due_precision="date")
    assert ms.due == date(2027, 1, 10)


def test_done_or_skipped_records_who_set_it() -> None:
    with pytest.raises(ValidationError, match="status_actor"):
        _milestone(M1, 1, status="done")
    assert _milestone(M1, 1, status="done", status_actor="provider_verified")


def test_check_milestones_finds_cycles_duplicates_and_window() -> None:
    ok = [_milestone(M1, 1), _milestone(M2, 2, depends_on=[M1])]
    assert check_milestones(ok) == []
    cycle = [_milestone(M1, 1, depends_on=[M2]), _milestone(M2, 2, depends_on=[M1])]
    assert check_milestones(cycle) == ["DEPENDENCY_CYCLE"]
    unknown = [_milestone(M1, 1, depends_on=[M3])]
    assert check_milestones(unknown) == ["UNKNOWN_DEPENDENCY"]
    dupes = [_milestone(M1, 1, title="Intro"), _milestone(M2, 2, title=" intro ")]
    assert check_milestones(dupes) == ["DUPLICATE_TITLE"]
    late = [_milestone(M1, 1, due=date(2027, 3, 1), due_precision="date")]
    assert check_milestones(late, window_end=date(2027, 2, 1)) == ["OUTSIDE_GOAL_WINDOW"]
    mixed = [_milestone(M1, 1), _milestone(M2, 2, goal_id=OTHER_GOAL)]
    assert check_milestones(mixed) == ["MIXED_GOALS"]


# --- checkpoints -------------------------------------------------------------------------------


def _checkpoint(**overrides: Any) -> Checkpoint:
    data: dict[str, Any] = {
        "checkpoint_id": _id(20),
        "goal_id": GOAL,
        "session_id": _id(21),
        "trigger": "session_end",
        "planned_for": AT,
    }
    return Checkpoint.model_validate(data | overrides)


@pytest.mark.parametrize(
    ("report", "status"),
    [
        ("done", "met"),
        ("partly", "partially_met"),
        ("not_done", "missed"),
        ("skip", "not_applicable"),
    ],
)
def test_a_checkpoint_status_follows_its_report(report: str, status: str) -> None:
    cp = _checkpoint(report=report, status=status, report_source="user", reported_at=AT)
    assert cp.report is CheckpointReport(report)
    with pytest.raises(ValidationError, match="does not give"):
        wrong = "missed" if status != "missed" else "met"
        _checkpoint(report=report, status=wrong, report_source="user", reported_at=AT)


def test_a_pending_checkpoint_has_no_report() -> None:
    assert _checkpoint().status is CheckpointStatus.PENDING
    with pytest.raises(ValidationError, match="no report"):
        _checkpoint(report="done")


def test_a_checkpoint_names_what_triggered_it() -> None:
    with pytest.raises(ValidationError, match="session"):
        _checkpoint(session_id=None)
    with pytest.raises(ValidationError, match="milestone"):
        _checkpoint(trigger="milestone_due")


def test_a_provider_verified_checkpoint_is_done_and_cited() -> None:
    base = {"status": "met", "report": "done", "report_source": "provider_verified"}
    with pytest.raises(ValidationError, match="cites evidence"):
        _checkpoint(**base, reported_at=AT)
    assert _checkpoint(**base, reported_at=AT, evidence_id=EV).evidence_id == EV


# --- tasks -------------------------------------------------------------------------------------


def _task(**overrides: Any) -> Task:
    data: dict[str, Any] = {
        "task_id": _id(30),
        "title": "Send draft",
        "created_at": AT,
        "updated_at": AT,
    }
    return Task.model_validate(data | overrides)


def test_a_date_only_due_never_gains_a_time() -> None:
    task = _task(due="2026-12-24", due_precision="date")
    assert task.due == date(2026, 12, 24)
    with pytest.raises(ValidationError, match="precision"):
        _task(due="2026-12-24T09:00:00Z", due_precision="date")
    with pytest.raises(ValidationError, match="precision"):
        _task(due="2026-12-24")  # precision defaults to none


def test_done_needs_a_completion_time() -> None:
    with pytest.raises(ValidationError, match="completed_at"):
        _task(status="done")
    with pytest.raises(ValidationError, match="completed_at"):
        _task(completed_at=AT)
    assert _task(status="done", completed_at=AT).status is TaskStatus.DONE


def test_a_passed_due_is_overdue_never_done() -> None:
    task = _task(due="2026-12-24", due_precision="date")
    assert not task.is_overdue(datetime(2026, 12, 24, 23, 0, tzinfo=UTC))
    assert task.is_overdue(datetime(2026, 12, 25, 0, 1, tzinfo=UTC))
    assert task.status is TaskStatus.OPEN
    timed = _task(due=AT, due_precision=TemporalPrecision.DATETIME)
    assert timed.is_overdue(AT + timedelta(minutes=1))
    assert not _task(status="cancelled").is_overdue(AT)


def test_a_provider_task_is_linked_both_ways() -> None:
    with pytest.raises(ValidationError, match="provider-linked"):
        _task(provider_task_id="abc")
    assert _task(provider_task_id="abc", source_item_id=_id(31)).provider_task_id == "abc"


# --- PlanProposal v1 ---------------------------------------------------------------------------

HORIZON = (AT, AT + timedelta(days=7))


def _session(sid: int, start_h: int, **overrides: Any) -> dict[str, Any]:
    start = AT + timedelta(days=1, hours=start_h)
    data: dict[str, Any] = {
        "session_id": _id(sid),
        "goal_id": GOAL,
        "milestone_id": M1,
        "start": start.isoformat(),
        "end": (start + timedelta(minutes=90)).isoformat(),
        "reason_codes": ["DEADLINE_RISK", "PREFERRED_WINDOW"],
        "evidence_ids": [str(EV)],
    }
    return data | overrides


def _proposal(**overrides: Any) -> PlanProposal:
    data: dict[str, Any] = {
        "proposal_id": _id(40),
        "trigger": "weekly_window",
        "horizon": [h.isoformat() for h in HORIZON],
        "goals_considered": [str(GOAL), str(OTHER_GOAL)],
        "sessions": [_session(41, 2), _session(42, 5)],
        "conflicts": [
            {
                "kind": "goal_competition",
                "goal_ids": [str(GOAL), str(OTHER_GOAL)],
                "shortfall_hours": 3,
                "suggested_resolution": "defer_other",
                "evidence_ids": [str(EV2)],
            }
        ],
        "infeasible": [
            {
                "milestone_id": str(M2),
                "goal_id": str(GOAL),
                "shortfall_hours": 2.5,
                "options": ["extend", "reduce_scope", "defer_other"],
            }
        ],
        "runner_up": {
            "summary": "Defer chapter 3 to next week",
            "losing_factors": {"impact": 0.4, "slack": -1.0},
        },
        "assumptions": [{"text": "Estimate for chapter 3 is user-provided"}],
        "generated_at": AT.isoformat(),
        "config_version": "cfg-2026-12-26",
    }
    return PlanProposal.model_validate(data | overrides)


def test_a_plan_proposal_round_trips() -> None:
    plan = _proposal()
    assert plan.schema_version == "1.0"
    assert plan.status is PlanStatus.PROPOSED
    assert PlanProposal.model_validate_json(plan.model_dump_json()) == plan
    assert plan.evidence_ids() == {EV, EV2}
    assert plan.sessions[0].minutes == 90


def test_every_session_carries_reasons_and_evidence() -> None:
    with pytest.raises(ValidationError):
        _proposal(sessions=[_session(41, 2, reason_codes=[])])
    with pytest.raises(ValidationError):
        _proposal(sessions=[_session(41, 2, evidence_ids=[])])
    with pytest.raises(ValidationError):
        _proposal(sessions=[_session(41, 2, reason_codes=["not a code"])])


def test_sessions_stay_inside_the_horizon_and_do_not_overlap() -> None:
    with pytest.raises(ValidationError, match="horizon"):
        _proposal(sessions=[_session(41, 24 * 7)])
    with pytest.raises(ValidationError, match="overlap"):
        _proposal(sessions=[_session(41, 2), _session(42, 3)])
    with pytest.raises(ValidationError, match="goal the proposal considered"):
        _proposal(sessions=[_session(41, 2, goal_id=str(_id(99)))])
    with pytest.raises(ValidationError, match="unique"):
        _proposal(sessions=[_session(41, 2), _session(41, 5)])


def test_infeasible_options_are_the_three_of_the_srs() -> None:
    bad = {"milestone_id": str(M2), "goal_id": str(GOAL), "shortfall_hours": 2}
    with pytest.raises(ValidationError, match="extend"):
        _proposal(infeasible=[bad | {"options": ["move_session"]}])
    with pytest.raises(ValidationError):
        _proposal(infeasible=[bad | {"options": ["extend"], "shortfall_hours": 0}])


def test_a_goal_competition_names_two_goals() -> None:
    conflict = {
        "kind": "goal_competition",
        "goal_ids": [str(GOAL)],
        "suggested_resolution": "defer_other",
        "evidence_ids": [str(EV)],
    }
    with pytest.raises(ValidationError, match="two goals"):
        _proposal(conflicts=[conflict])


def test_the_runner_up_keeps_its_losing_factors() -> None:
    with pytest.raises(ValidationError):
        _proposal(runner_up={"summary": "Defer", "losing_factors": {}})


def test_plan_status_follows_the_session_decisions() -> None:
    accepted = _session(41, 2, decision="accept", status="scheduled", decided_at=AT.isoformat())
    rejected = _session(42, 5, decision="reject", status="rejected", decided_at=AT.isoformat())
    plan = _proposal(status="partially_accepted", sessions=[accepted, rejected])
    assert plan.sessions[0].decision is SessionDecision.ACCEPT
    with pytest.raises(ValidationError, match="accepted plan"):
        _proposal(status="accepted", sessions=[accepted, rejected])
    with pytest.raises(ValidationError, match="rejected plan"):
        _proposal(status="rejected", sessions=[accepted, rejected])


def test_a_session_decision_matches_its_status() -> None:
    with pytest.raises(ValidationError, match="undecided"):
        PlanSession.model_validate(_session(41, 2, status="scheduled"))
    with pytest.raises(ValidationError, match="rejected session"):
        PlanSession.model_validate(
            _session(41, 2, decision="reject", status="scheduled", decided_at=AT.isoformat())
        )
    with pytest.raises(ValidationError, match="scheduled or later"):
        PlanSession.model_validate(
            _session(41, 2, decision="edit", status="proposed", decided_at=AT.isoformat())
        )
    with pytest.raises(ValidationError, match="together"):
        PlanSession.model_validate(_session(41, 2, decision="accept", status="scheduled"))


def test_resolution_options() -> None:
    assert {o.value for o in ResolutionOption} >= {"extend", "reduce_scope", "defer_other"}
