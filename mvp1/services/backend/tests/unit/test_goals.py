"""M3-05 without a database: milestone validation, the interview's questions, dates.

TC-4.13-02 (REQ-4.13-03, REQ-4.13-04) and the date rules of REQ-4.13-13.
"""

from datetime import UTC, date, datetime
from uuid import uuid4

import pytest
from autonoetic_contracts.goals import (
    GOAL_TRANSITIONS,
    GoalMilestone,
    GoalStatus,
    MilestoneStatus,
    check_milestones,
)

from autonoetic.goals.milestones import MILESTONE_TRANSITIONS
from autonoetic.goals.onboarding import QUESTIONS, Answers
from autonoetic.goals.rules import (
    CLOSED_GOALS,
    MAX_MILESTONES,
    OPEN,
    REASONS,
    Draft,
    Rejection,
    Validation,
    is_due,
    is_past,
    validate,
)

KARACHI = "Asia/Karachi"  # UTC+5
START, END = date(2026, 1, 5), date(2026, 3, 1)


def check(*drafts: Draft, existing: tuple[Draft, ...] = ()) -> Validation:
    return validate(
        drafts, existing=existing, time_zone=KARACHI, window_start=START, window_end=END
    )


def reasons(result: Validation) -> dict[str, tuple[Rejection, ...]]:
    return {r.draft.key: r.reasons for r in result.rejected}


def test_tc_4_13_02_each_invalid_milestone_is_rejected_with_a_reason() -> None:
    result = check(
        Draft("ok", "Read the papers", date(2026, 1, 20), 6),
        Draft("loop-a", "Outline", depends_on=("loop-b",)),
        Draft("loop-b", "Draft", depends_on=("loop-a",)),
        Draft("late", "Submit", date(2026, 3, 2)),
        Draft("early", "Prepare", date(2026, 1, 4)),
        Draft("zero", "Review", estimate_hours=0),
        Draft("twin", " read the PAPERS "),
    )
    assert [d.key for d in result.accepted] == ["ok"]
    assert reasons(result) == {
        "loop-a": (Rejection.DEPENDENCY_CYCLE,),
        "loop-b": (Rejection.DEPENDENCY_CYCLE,),
        "late": (Rejection.OUTSIDE_GOAL_WINDOW,),
        "early": (Rejection.OUTSIDE_GOAL_WINDOW,),
        "zero": (Rejection.ESTIMATE_NOT_POSITIVE,),
        "twin": (Rejection.DUPLICATE_TITLE,),
    }
    assert set(REASONS) == set(Rejection) and all(REASONS.values())


def test_every_reason_found_is_given() -> None:
    result = check(Draft("a", " ", date(2027, 1, 1), -1, depends_on=("nowhere",)))
    assert reasons(result)["a"] == (
        Rejection.TITLE_MISSING,
        Rejection.ESTIMATE_NOT_POSITIVE,
        Rejection.OUTSIDE_GOAL_WINDOW,
        Rejection.UNKNOWN_DEPENDENCY,
    )


@pytest.mark.parametrize("hours", [0, -0.5, float("nan")])
def test_an_estimate_must_be_positive(hours: float) -> None:
    assert reasons(check(Draft("a", "A", estimate_hours=hours)))["a"] == (
        Rejection.ESTIMATE_NOT_POSITIVE,
    )


def test_a_milestone_that_needs_a_refused_one_is_refused_too() -> None:
    result = check(
        Draft("a", "A", estimate_hours=0),
        Draft("b", "B", depends_on=("a",)),
        Draft("c", "C", depends_on=("b",)),
        Draft("d", "D"),
    )
    assert [d.key for d in result.accepted] == ["d"]
    assert reasons(result)["b"] == reasons(result)["c"] == (Rejection.DEPENDS_ON_REJECTED,)


def test_a_new_milestone_is_checked_against_the_goals_own() -> None:
    own = (Draft("1", "Outline"), Draft("2", "Draft", depends_on=("1",)))
    assert check(Draft("n", "Review", depends_on=("2",)), existing=own).rejected == ()
    assert reasons(check(Draft("n", "outline"), existing=own))["n"] == (Rejection.DUPLICATE_TITLE,)
    full = tuple(Draft(str(i), f"M{i}") for i in range(MAX_MILESTONES))
    assert reasons(check(Draft("n", "One more"), existing=full))["n"] == (
        Rejection.TOO_MANY_MILESTONES,
    )


def test_a_refused_milestone_does_not_take_a_title() -> None:
    result = check(Draft("a", "Review", estimate_hours=0), Draft("b", "Review", estimate_hours=1))
    assert [d.key for d in result.accepted] == ["b"]


def test_the_window_is_counted_in_the_users_days() -> None:
    # 20:00 UTC on 1 March is 01:00 on 2 March in Karachi, after the goal's last day.
    late = Draft("a", "A", datetime(2026, 3, 1, 20, tzinfo=UTC))
    fine = Draft("b", "B", datetime(2026, 3, 1, 18, tzinfo=UTC))
    assert reasons(check(late, fine)) == {"a": (Rejection.OUTSIDE_GOAL_WINDOW,)}


def test_what_validation_accepts_the_contract_accepts() -> None:
    goal, first, second = uuid4(), uuid4(), uuid4()
    drafts = (
        Draft(str(first), "A", date(2026, 2, 1), 2),
        Draft(str(second), "B", depends_on=(str(first),)),
    )
    assert check(*drafts).rejected == ()
    contract = [
        GoalMilestone(
            milestone_id=first,
            goal_id=goal,
            order_index=0,
            title="A",
            due=date(2026, 2, 1),
            due_precision="date",
            estimate_hours=2,
        ),
        GoalMilestone(
            milestone_id=second, goal_id=goal, order_index=1, title="B", depends_on=[first]
        ),
    ]
    assert check_milestones(contract, window_start=START, window_end=END) == []


def test_a_date_is_due_all_day_and_past_after_it_in_the_users_zone() -> None:
    due = date(2026, 1, 10)
    day_begins = datetime(2026, 1, 9, 19, tzinfo=UTC)  # 00:00 on the 10th in Karachi
    day_ends = datetime(2026, 1, 10, 19, tzinfo=UTC)
    assert not is_due(due, day_begins.replace(hour=18), KARACHI)
    assert is_due(due, day_begins, KARACHI) and not is_past(due, day_begins, KARACHI)
    assert not is_past(due, day_ends.replace(hour=18), KARACHI)
    assert is_past(due, day_ends, KARACHI)
    at = datetime(2026, 1, 10, 9, tzinfo=UTC)
    assert is_due(at, at, KARACHI) and not is_past(at, at, KARACHI)
    assert not is_due(None, at, KARACHI) and not is_past(None, at, KARACHI)


def test_closed_states_have_no_way_on() -> None:
    assert all(not GOAL_TRANSITIONS[s] for s in CLOSED_GOALS)
    assert set(MILESTONE_TRANSITIONS) == set(MilestoneStatus)
    assert {MilestoneStatus.PLANNED, MilestoneStatus.IN_PROGRESS} == OPEN
    # A draft can only be started, never completed (REQ-4.13-02).
    assert GOAL_TRANSITIONS[GoalStatus.DRAFT] == {GoalStatus.ACTIVE}


def test_tc_4_13_02_the_interview_asks_5_to_10_typed_questions() -> None:
    assert 5 <= len(QUESTIONS) <= 10
    ids = [q.id for q in QUESTIONS]
    assert len(set(ids)) == len(ids)
    assert all(q.text.endswith("?") and q.type for q in QUESTIONS)
    # Every question can be skipped: its answer defaults to none.
    assert all(getattr(Answers(), i) is None for i in ids)
    for q in QUESTIONS:
        assert q.follows is None or ids.index(q.follows) < ids.index(q.id)
        assert bool(q.options) == (q.type in ("choice", "multi_choice"))
