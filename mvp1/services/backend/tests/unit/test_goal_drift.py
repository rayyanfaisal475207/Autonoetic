"""M3-09's pure rules (``autonoetic.planning.drift``): drift (REQ-4.13-14), missing milestones,
cross-goal competitions and overlaps (REQ-4.13-15), goal slack, the check-in options, the
proposal's conflicts and the versioned configuration."""

import json
from dataclasses import replace
from datetime import date, datetime, time, timedelta
from pathlib import Path
from uuid import UUID
from zoneinfo import ZoneInfo

import pytest
from autonoetic_contracts.goals import GoalPriority, GoalStatus, MilestoneStatus
from autonoetic_contracts.planning import PlanConflictKind, PlanTrigger, ResolutionOption

from autonoetic.planning import drift as rules
from autonoetic.planning.config import default_config as planning_config
from autonoetic.planning.drift import (
    CheckInOption,
    DriftConfigError,
    GoalState,
    MilestoneState,
    ScheduledSession,
)
from autonoetic.planning.model import (
    BusyBlock,
    Deadline,
    GoalInput,
    MilestoneInput,
    PlanningRequest,
    QuietWindow,
)
from autonoetic.planning.proposal import to_proposal
from autonoetic.planning.scheduler import plan

KARACHI = "Asia/Karachi"
ZONE = ZoneInfo(KARACHI)
NOW = datetime(2027, 1, 4, 8, 0, tzinfo=ZONE)  # a Monday, 08:00 local
NIGHT = QuietWindow(time(22), time(7))
CONFIG = rules.default_config()
PLANNING = planning_config()


def uid(n: int) -> UUID:
    return UUID(int=n)


def state(
    *milestones: MilestoneState,
    status: GoalStatus = GoalStatus.ACTIVE,
    idle_days: float = 0,
    target: date | None = None,
    deferrals: int = 0,
    acknowledged: datetime | None = None,
) -> GoalState:
    since = NOW - timedelta(days=40)
    return GoalState(
        goal_id=uid(1),
        status=status,
        since=since,
        target_date=target,
        milestones=milestones,
        last_activity=NOW - timedelta(days=idle_days),
        acknowledged_at=acknowledged,
        deferrals=deferrals,
    )


def open_milestone(n: int = 11, due: date | None = None) -> MilestoneState:
    return MilestoneState(uid(n), MilestoneStatus.PLANNED, due, 4.0)


# --- drift ------------------------------------------------------------------------------------


def test_ten_days_without_linked_activity_on_an_open_milestone_is_drift() -> None:
    found = rules.drift(state(open_milestone(), idle_days=10), now=NOW, timezone=KARACHI)
    assert found is not None
    assert found.reasons == (rules.INACTIVE, rules.OPEN_MILESTONE)
    assert found.signals == (rules.INACTIVE,) and found.idle_days == 10
    assert not found.check_in_only
    assert rules.drift(state(open_milestone(), idle_days=9.9), now=NOW, timezone=KARACHI) is None
    done = MilestoneState(uid(12), MilestoneStatus.DONE, None, 4.0)
    assert rules.drift(state(done, idle_days=30), now=NOW, timezone=KARACHI) is None


def test_a_passed_milestone_date_is_drift_until_a_check_in_answers_it() -> None:
    yesterday = NOW.date() - timedelta(days=1)
    goal = state(open_milestone(due=yesterday), idle_days=1)
    found = rules.drift(goal, now=NOW, timezone=KARACHI)
    assert found is not None and found.reasons == (rules.DATE_PASSED, rules.OPEN_MILESTONE)
    assert found.passed == (uid(11),)
    # The milestone is never completed by the date passing.
    assert goal.milestones[0].status is MilestoneStatus.PLANNED
    answered = replace(goal, acknowledged_at=NOW - timedelta(hours=1))
    assert rules.drift(answered, now=NOW, timezone=KARACHI) is None
    # The answer also restarts the idle clock.
    later = NOW + timedelta(days=10)
    again = rules.drift(replace(answered, last_activity=None), now=later, timezone=KARACHI)
    assert again is not None and again.signals == (rules.INACTIVE,)


def test_three_refused_plan_suggestions_in_the_window_are_drift() -> None:
    found = rules.drift(state(open_milestone(), deferrals=3), now=NOW, timezone=KARACHI)
    assert found is not None and found.signals == (rules.REFUSED,)
    assert rules.drift(state(open_milestone(), deferrals=2), now=NOW, timezone=KARACHI) is None


def test_every_signal_is_reported_together() -> None:
    goal = state(open_milestone(due=NOW.date() - timedelta(days=2)), idle_days=12, deferrals=4)
    found = rules.drift(goal, now=NOW, timezone=KARACHI)
    assert found is not None
    assert found.signals == (rules.DATE_PASSED, rules.INACTIVE, rules.REFUSED)


def test_a_changed_goal_gets_a_check_in_only_after_the_wait() -> None:
    changed = replace(state(open_milestone()), status=GoalStatus.CHANGED)
    assert (
        rules.drift(replace(changed, since=NOW - timedelta(days=9)), now=NOW, timezone=KARACHI)
        is None
    )
    waited = replace(changed, since=NOW - timedelta(days=11), last_activity=None)
    found = rules.drift(waited, now=NOW, timezone=KARACHI)
    assert found is not None and found.check_in_only
    assert found.reasons == (rules.AWAITING_DECISION, rules.INACTIVE)
    assert rules.check_in_options(waited) == (CheckInOption.ADJUST, CheckInOption.RECOMMIT)
    assert rules.check_in_options(state(open_milestone())) == (
        CheckInOption.ARCHIVE,
        CheckInOption.ADJUST,
        CheckInOption.RECOMMIT,
    )


def test_abandoned_and_paused_goals_never_drift_and_a_passed_goal_date_is_check_in_only() -> None:
    for status in (GoalStatus.ABANDONED, GoalStatus.PAUSED, GoalStatus.COMPLETED):
        goal = state(open_milestone(), status=status, idle_days=30, deferrals=5)
        assert rules.drift(goal, now=NOW, timezone=KARACHI) is None
    passed = state(target=NOW.date() - timedelta(days=1))
    found = rules.drift(passed, now=NOW, timezone=KARACHI)
    assert found is not None and found.reasons == (rules.GOAL_DATE_PASSED,)
    assert found.check_in_only


# --- missing milestones -------------------------------------------------------------------------


def test_a_goal_that_cannot_be_planned_is_missing_a_milestone() -> None:
    target = NOW.date() + timedelta(days=20)
    late = state(open_milestone(due=target + timedelta(days=5)), target=target)
    found = rules.missing_milestone(late, now=NOW, timezone=KARACHI)
    assert found is not None and found.reason == rules.NO_MILESTONE_BEFORE
    bare = state(MilestoneState(uid(13), MilestoneStatus.PLANNED, target, None), target=target)
    found = rules.missing_milestone(bare, now=NOW, timezone=KARACHI)
    assert found is not None and found.reason == rules.NO_ESTIMATE
    assert found.milestone_id == uid(13)
    fine = state(open_milestone(due=target), target=target)
    assert rules.missing_milestone(fine, now=NOW, timezone=KARACHI) is None
    changed = replace(late, status=GoalStatus.CHANGED)
    assert rules.missing_milestone(changed, now=NOW, timezone=KARACHI) is None


# --- competitions ---------------------------------------------------------------------------------


def milestone(n: int, hours: float, due: date) -> MilestoneInput:
    return MilestoneInput(
        milestone_id=uid(n),
        title=f"Milestone {n}",
        status=MilestoneStatus.PLANNED,
        estimate_hours=hours,
        deadlines=(Deadline(due, NOW - timedelta(days=1)),),
        evidence_ids=(uid(8000 + n),),
    )


def goal(
    n: int,
    *milestones: MilestoneInput,
    priority: GoalPriority = GoalPriority.NORMAL,
    status: GoalStatus = GoalStatus.ACTIVE,
) -> GoalInput:
    return GoalInput(
        goal_id=uid(n),
        title=f"Goal {n}",
        status=status,
        milestones=milestones,
        priority=priority,
        evidence_ids=(uid(7000 + n),),
    )


def request(*goals: GoalInput, busy: tuple[BusyBlock, ...] = ()) -> PlanningRequest:
    return PlanningRequest(
        now=NOW,
        horizon_end=NOW + timedelta(days=14),
        timezone=KARACHI,
        goals=goals,
        busy=busy,
        quiet=NIGHT,
    )


TOMORROW = NOW.date() + timedelta(days=1)
FREE = rules._hours_until(request(), rules.deadline_instant(TOMORROW, ZONE))  # noqa: SLF001


def test_free_time_is_waking_hours_minus_busy_before_the_deadline() -> None:
    assert FREE == 14 + 15  # 08:00 to 22:00 today, 07:00 to 22:00 tomorrow
    busy = (BusyBlock(NOW + timedelta(hours=1), NOW + timedelta(hours=3), uid(500)),)
    until = rules.deadline_instant(TOMORROW, ZONE)
    assert rules._hours_until(request(busy=busy), until) == FREE - 2  # noqa: SLF001


def test_two_goals_that_fit_alone_but_not_together_compete() -> None:
    a = goal(1, milestone(11, 18, TOMORROW))
    b = goal(2, milestone(21, 15, TOMORROW))
    (found,) = rules.competitions(request(a, b), PLANNING)
    assert found.goal_ids == (uid(1), uid(2)) and found.milestone_ids == (uid(11), uid(21))
    assert found.remaining_hours == 33 and found.available_hours == FREE
    assert found.shortfall_hours == 33 - FREE
    assert found.resolution is ResolutionOption.EXTEND  # a small shortfall: more time
    assert found.reasons == (rules.COMBINED,)
    fits = goal(2, milestone(21, 10, TOMORROW))
    assert rules.competitions(request(a, fits), PLANNING) == []


def test_the_suggested_resolution_defers_the_lower_priority_or_later_goal() -> None:
    a = goal(1, milestone(11, 18, TOMORROW), priority=GoalPriority.HIGH)
    b = goal(2, milestone(21, 15, TOMORROW))
    (found,) = rules.competitions(request(a, b), PLANNING)
    assert found.resolution is ResolutionOption.DEFER_OTHER and found.deferred_goal_id == uid(2)
    later = NOW.date() + timedelta(days=2)
    c = goal(2, milestone(21, 40, later))  # 40 h by the day after: most of it is needed now
    (found,) = rules.competitions(request(goal(1, milestone(11, 18, TOMORROW)), c), PLANNING)
    assert found.resolution is ResolutionOption.DEFER_OTHER and found.deferred_goal_id == uid(2)
    big = goal(2, milestone(21, 60, TOMORROW))
    (found,) = rules.competitions(request(goal(1, milestone(11, 18, TOMORROW)), big), PLANNING)
    assert found.resolution is ResolutionOption.REDUCE_SCOPE


def test_a_later_milestone_that_fits_after_the_earlier_deadline_does_not_compete() -> None:
    a = goal(1, milestone(11, 25, TOMORROW))
    b = goal(2, milestone(21, 12, NOW.date() + timedelta(days=3)))  # 30 free hours after
    assert rules.competitions(request(a, b), PLANNING) == []
    # A milestone short on its own is infeasible (the planner's), not a conflict.
    alone = goal(1, milestone(11, 40, TOMORROW))
    assert rules.competitions(request(alone, b), PLANNING) == []


def test_only_active_goals_compete() -> None:
    a = goal(1, milestone(11, 18, TOMORROW))
    for status in (GoalStatus.CHANGED, GoalStatus.ABANDONED, GoalStatus.PAUSED):
        b = goal(2, milestone(21, 15, TOMORROW), status=status)
        assert rules.competitions(request(a, b), PLANNING) == []


def test_a_proposal_lists_the_competing_goals_with_the_resolution() -> None:
    req = request(goal(1, milestone(11, 18, TOMORROW)), goal(2, milestone(21, 15, TOMORROW)))
    result = plan(req, PLANNING)
    proposal = to_proposal(
        result,
        proposal_id=uid(99),
        trigger=PlanTrigger.GOAL_STALLED,
        generated_at=NOW,
        conflicts=rules.plan_conflicts(req, PLANNING),
    )
    (conflict,) = proposal.conflicts
    assert conflict.kind is PlanConflictKind.GOAL_COMPETITION
    assert conflict.goal_ids == [uid(1), uid(2)]
    assert conflict.suggested_resolution is ResolutionOption.EXTEND
    assert conflict.shortfall_hours == 33 - FREE
    assert set(conflict.evidence_ids) == {uid(7001), uid(7002)}
    assert set(conflict.evidence_ids) <= proposal.evidence_ids()
    # A conflict about a goal the proposal did not consider is left out.
    other = conflict.model_copy(update={"goal_ids": [uid(1), uid(3)]})
    kept = to_proposal(
        result,
        proposal_id=uid(98),
        trigger=PlanTrigger.GOAL_STALLED,
        generated_at=NOW,
        conflicts=[other],
    )
    assert kept.conflicts == []


# --- overlaps and slack --------------------------------------------------------------------------


def test_scheduled_sessions_that_overlap_an_event_or_each_other_are_conflicts() -> None:
    start = NOW + timedelta(hours=2)
    s1 = ScheduledSession(uid(31), uid(1), None, start, start + timedelta(hours=1))
    s2 = ScheduledSession(
        uid(32), uid(2), None, start + timedelta(minutes=30), start + timedelta(hours=2)
    )
    gone = ScheduledSession(
        uid(33), uid(1), None, NOW - timedelta(hours=2), NOW - timedelta(hours=1)
    )
    event = BusyBlock(start + timedelta(minutes=15), start + timedelta(minutes=45), uid(500))
    found = rules.overlaps([s1, s2, gone], [event], now=NOW, until=NOW + timedelta(days=7))
    pairs = {(o.session_id, o.event_id, o.other_session_id) for o in found}
    assert pairs == {(uid(31), uid(500), None), (uid(32), uid(500), None), (uid(31), None, uid(32))}
    assert {o.resolution for o in found} == {ResolutionOption.MOVE_SESSION}
    assert rules.overlaps([s1, s2], [event], now=NOW, until=NOW + timedelta(minutes=30)) == []


def test_negative_slack_is_a_risk_and_only_a_check_in_for_a_changed_goal() -> None:
    short = goal(1, milestone(11, 35, TOMORROW))
    (risk,) = rules.slack_risks(request(short), PLANNING)
    assert risk.slack_hours == FREE - 35 and not risk.check_in_only
    for status in (GoalStatus.CHANGED, GoalStatus.ABANDONED):
        (risk,) = rules.slack_risks(request(replace(short, status=status)), PLANNING)
        assert risk.check_in_only and risk.goal_status is status
    assert rules.slack_risks(request(goal(1, milestone(11, 10, TOMORROW))), PLANNING) == []


# --- configuration --------------------------------------------------------------------------------


def test_the_config_file_holds_the_srs_values_and_is_versioned() -> None:
    assert CONFIG.name == "drift-v1"
    assert CONFIG.inactive == timedelta(days=10)
    assert (CONFIG.deferrals_min, CONFIG.deferrals_window) == (3, timedelta(days=14))
    assert CONFIG.options == tuple(CheckInOption)
    assert CONFIG.version.startswith("drift-") and rules.load_config().version == CONFIG.version


def test_a_bad_config_is_refused(tmp_path: Path) -> None:
    raw = rules.DEFAULT_PATH.read_text(encoding="utf-8")
    body = json.loads("\n".join(x for x in raw.splitlines() if not x.lstrip().startswith("#")))
    bad = {**body, "check_in": {"options": ["archive", "adjust"]}}
    with pytest.raises(DriftConfigError, match="check_in.options"):
        rules.parse_config(json.dumps(bad))
    worse = {**body, "drift": {**body["drift"], "inactive_days": 0}}
    with pytest.raises(DriftConfigError, match="inactive_days"):
        rules.parse_config(json.dumps(worse))
    changed = {**body, "drift": {**body["drift"], "inactive_days": 7}}
    path = tmp_path / "drift.yaml"
    path.write_text(json.dumps(changed), encoding="utf-8")
    loaded = rules.load_config(path)
    assert loaded.inactive == timedelta(days=7) and loaded.version != CONFIG.version
