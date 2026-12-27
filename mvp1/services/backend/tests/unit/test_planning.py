"""Planning engine (MVP3 M3-06): TC-4.13-03 (property-based), TC-4.13-04 and the rules of
REQ-4.13-06 to -10 and REQ-4.14-05.

The property cases come from a seeded generator (no ``hypothesis``, as in M3-05 and M3-12):
random zones (DST and half-hour offsets among them), days around DST changes, quiet hours
(some wrapping past midnight, some on a DST gap), busy events, optional planning hours, two
active goals with milestone DAGs and superseded deadlines, a goal that must be left out, and
observations in every state. Each case is checked by ``planning.check.violations``, which reads
quiet hours with the Timing Engine's rule minute by minute.
"""

import random
from dataclasses import replace
from datetime import UTC, date, datetime, time, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

import pytest
from autonoetic_contracts.behaviour import (
    BehaviourSubject,
    BehaviourSubjectKind,
    Observation,
    ObservationConfidence,
    ObservationStatus,
    ObservationType,
)
from autonoetic_contracts.goals import GoalStatus, MilestoneStatus
from autonoetic_contracts.planning import (
    INFEASIBLE_OPTIONS,
    InfeasibleMilestone,
    PlanTrigger,
    ResolutionOption,
)

from autonoetic.behaviour.config import default_config as behaviour_config
from autonoetic.planning import availability as av
from autonoetic.planning.check import violations
from autonoetic.planning.config import (
    REASON_CODES,
    STRATEGIES,
    PlanningConfigError,
    default_config,
    load_config,
    parse_config,
)
from autonoetic.planning.model import (
    BusyBlock,
    Deadline,
    GoalInput,
    MilestoneInput,
    PlannedSession,
    PlanningRequest,
    PlanResult,
    QuietWindow,
    WorkWindow,
)
from autonoetic.planning.proposal import explain, to_proposal
from autonoetic.planning.scheduler import PlanningRequestError, plan
from autonoetic.planning.state import placement_order

CONFIG = default_config()
PARTS = behaviour_config().parts_of_day
KARACHI = "Asia/Karachi"
ZONE = ZoneInfo(KARACHI)
NOW = datetime(2027, 1, 4, 8, 0, tzinfo=ZONE)  # a Monday, 08:00 local
EVIDENCE = UUID("00000000-0000-4000-8000-0000000000e1")
NIGHT = QuietWindow(time(22), time(7))


def uid(n: int) -> UUID:
    return UUID(int=n)


def local(day: int, hour: int, minute: int = 0) -> datetime:
    """``day`` days after NOW's date, at a local wall-clock time."""
    return datetime.combine(NOW.date() + timedelta(days=day), time(hour, minute), tzinfo=ZONE)


def milestone(
    n: int,
    hours: float,
    due: datetime | date | None,
    *,
    status: MilestoneStatus = MilestoneStatus.PLANNED,
    depends_on: tuple[UUID, ...] = (),
    order: int = 0,
    extra: tuple[Deadline, ...] = (),
    done: float = 0.0,
) -> MilestoneInput:
    deadlines = (
        (Deadline(due, NOW - timedelta(days=1), evidence_ids=(uid(9000 + n),)),) if due else ()
    )
    return MilestoneInput(
        milestone_id=uid(n),
        title=f"Milestone {n}",
        status=status,
        order_index=order,
        estimate_hours=hours,
        done_hours=done,
        depends_on=depends_on,
        deadlines=deadlines + extra,
        evidence_ids=(uid(8000 + n),),
    )


def goal(
    n: int,
    *milestones: MilestoneInput,
    status: GoalStatus = GoalStatus.ACTIVE,
    project: UUID | None = None,
) -> GoalInput:
    return GoalInput(
        goal_id=uid(n),
        title=f"Goal {n}",
        status=status,
        milestones=milestones,
        project_entity_id=project,
        evidence_ids=(EVIDENCE,),
    )


def request(
    *goals: GoalInput,
    busy: tuple[BusyBlock, ...] = (),
    quiet: QuietWindow | None = NIGHT,
    days: int = 7,
    **kwargs: object,
) -> PlanningRequest:
    return PlanningRequest(
        now=NOW,
        horizon_end=NOW + timedelta(days=days),
        timezone=KARACHI,
        goals=goals,
        busy=busy,
        quiet=quiet,
        parts_of_day=PARTS,
        **kwargs,  # type: ignore[arg-type]
    )


def observation(
    kind: ObservationType,
    parameters: dict[str, str | int | float],
    *,
    status: ObservationStatus = ObservationStatus.ACTIVE,
    subject: BehaviourSubject | None = None,
    n: int = 1,
) -> Observation:
    return Observation(
        observation_id=uid(7000 + n),
        observation_type=kind,
        subject=subject,
        statement_template_id=f"{kind.value}/v1",
        parameters=parameters,
        display_text="In the last 4 weeks, most recorded activity was in the morning.",
        support_count=8,
        distinct_periods=4,
        window_start=NOW - timedelta(days=60),
        window_end=NOW,
        confidence=0.8,
        confidence_components=ObservationConfidence(support=1.0, consistency=0.8, recency=1.0),
        first_observed_at=NOW - timedelta(days=50),
        last_reinforced_at=NOW - timedelta(days=2),
        status=status,
        config_version="behaviour-test",
    )


def window(part: str, **kw: object) -> Observation:
    return observation(ObservationType.PREFERRED_WORK_WINDOW, {"part_of_day": part}, **kw)  # type: ignore[arg-type]


def calibration(ratio: float, **kw: object) -> Observation:
    return observation(ObservationType.SESSION_DURATION_CALIBRATION, {"ratio": ratio}, **kw)  # type: ignore[arg-type]


def hours_of(sessions: tuple[PlannedSession, ...], milestone_id: UUID) -> float:
    return sum(s.minutes for s in sessions if s.milestone_id == milestone_id) / 60


# --- configuration -------------------------------------------------------------------------


def test_config_keeps_the_srs_values_and_marks_the_rest_proposed() -> None:
    assert CONFIG.min_session == timedelta(minutes=45)
    assert CONFIG.max_session == timedelta(minutes=120)
    assert CONFIG.max_per_goal_per_day == 2
    assert CONFIG.buffer == timedelta(minutes=15)
    assert CONFIG.strategies == STRATEGIES
    assert set(CONFIG.reasons) == set(REASON_CODES)
    assert CONFIG.version.startswith("planning-")
    raw = (load_config.__globals__["DEFAULT_PATH"]).read_text(encoding="utf-8")
    assert raw.count("PROPOSED") >= 6 and "SRS (P)" in raw


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ('"min_minutes": 45', '"min_minutes": 130', "min_minutes cannot be above"),
        ('"buffer_minutes": 15', '"buffer_minutes": 5', "buffer_minutes"),
        ('"min_minutes": 45', '"min_minutes": 50', "multiples of slot_minutes"),
        ('"spread": 0.2', '"spreading": 0.2', "scoring.weights"),
        ('"AFTER_DEPENDENCY"', '"AFTER_SOMETHING"', "reasons"),
    ],
)
def test_config_refuses_bad_values(old: str, new: str, message: str) -> None:
    raw = (load_config.__globals__["DEFAULT_PATH"]).read_text(encoding="utf-8")
    assert old in raw
    with pytest.raises(PlanningConfigError, match=message):
        parse_config(raw.replace(old, new, 1))


# --- availability --------------------------------------------------------------------------


def test_interval_arithmetic() -> None:
    a = [(local(0, 9), local(0, 12)), (local(0, 14), local(0, 18))]
    cut = [(local(0, 10), local(0, 11)), (local(0, 17), local(0, 20))]
    assert av.subtract(a, cut) == [
        (local(0, 9), local(0, 10)),
        (local(0, 11), local(0, 12)),
        (local(0, 14), local(0, 17)),
    ]
    assert av.intersect(a, cut) == [(local(0, 10), local(0, 11)), (local(0, 17), local(0, 18))]
    assert av.hours(a) == 7.0
    # Touching intervals stay apart (a list split at midnight keeps its split).
    assert len(av.normalize([(local(0, 9), local(0, 10)), (local(0, 10), local(0, 11))])) == 2


def test_allowed_time_is_the_day_minus_wrapping_quiet_hours_split_at_midnight() -> None:
    got = av.allowed(
        zone=ZONE, start=local(0, 0), end=local(2, 0), quiet=QuietWindow(time(22), time(7))
    )
    assert got == [(local(0, 7), local(0, 22)), (local(1, 7), local(1, 22))]
    no_quiet = av.allowed(zone=ZONE, start=local(0, 12), end=local(1, 12), quiet=None)
    assert no_quiet == [(local(0, 12), local(1, 0)), (local(1, 0), local(1, 12))]


@pytest.mark.parametrize(
    ("zone", "day", "quiet"),
    [
        ("Europe/London", date(2027, 3, 28), QuietWindow(time(1, 30), time(2, 30))),  # gap
        ("Europe/London", date(2027, 10, 31), QuietWindow(time(1, 15), time(1, 45))),  # twice
        ("America/New_York", date(2027, 3, 14), QuietWindow(time(22), time(2, 30))),
        ("Australia/Lord_Howe", date(2027, 4, 4), QuietWindow(time(1, 0), time(2, 0))),
    ],
)
def test_quiet_hours_cover_every_quiet_wall_clock_minute_at_dst_changes(
    zone: str, day: date, quiet: QuietWindow
) -> None:
    from autonoetic.timing.windows import QuietHours

    tz = ZoneInfo(zone)
    start = datetime.combine(day - timedelta(days=1), time(12), tzinfo=tz).astimezone(UTC)
    end = start + timedelta(days=2)
    blocked = av.quiet_intervals(quiet, tz, start, end)
    oracle = QuietHours.from_profile(
        {"start": f"{quiet.start:%H:%M}", "end": f"{quiet.end:%H:%M}"}, zone
    )
    assert oracle is not None
    moment = start
    while moment < end:
        if oracle.contains(moment):
            assert any(s <= moment < e for s, e in blocked), moment
        moment += timedelta(minutes=1)


# --- current state, REQ-4.13-06 ------------------------------------------------------------


def test_only_active_goals_and_confirmed_open_milestones_are_planned() -> None:
    goals = [
        goal(1, milestone(11, 2, local(3, 23))),
        goal(2, milestone(21, 2, local(3, 23)), status=GoalStatus.COMPLETED),
        goal(3, milestone(31, 2, local(3, 23)), status=GoalStatus.CHANGED),
        goal(4, milestone(41, 2, local(3, 23)), status=GoalStatus.ABANDONED),
        goal(5, milestone(51, 2, local(3, 23)), status=GoalStatus.PAUSED),
        goal(6, milestone(61, 2, local(3, 23)), status=GoalStatus.DRAFT),
        goal(
            7,
            milestone(71, 2, local(3, 23), status=MilestoneStatus.PROPOSED),
            milestone(72, 2, local(3, 23), status=MilestoneStatus.DONE),
            milestone(73, 2, local(3, 23), status=MilestoneStatus.IN_PROGRESS),
        ),
    ]
    result = plan(request(*goals))
    planned = {s.milestone_id for s in result.best.sessions}
    assert planned == {uid(11), uid(73)}
    reasons = {(e.goal_id, e.milestone_id): e.reason for e in result.excluded}
    assert reasons[(uid(2), None)] == "GOAL_COMPLETED"
    assert reasons[(uid(3), None)] == "GOAL_CHANGED"
    assert reasons[(uid(4), None)] == "GOAL_ABANDONED"
    assert reasons[(uid(5), None)] == "GOAL_PAUSED"
    assert reasons[(uid(6), None)] == "GOAL_DRAFT"
    assert reasons[(uid(7), uid(71))] == "NOT_CONFIRMED"
    assert {s.goal_id for s in result.slack} == {uid(1), uid(7)}


def test_a_superseded_deadline_is_never_planned_against() -> None:
    old = Deadline(local(1, 12), NOW - timedelta(days=5), superseded=True)
    current = local(5, 23)
    m = milestone(11, 6, current, extra=(old,))
    result = plan(request(goal(1, m)))
    assert not result.best.infeasible  # 6 h fit before day 5, not before the old day-1 noon
    assert any(s.end > local(1, 12) for s in result.best.sessions)
    # Moving the superseded deadline changes nothing.
    moved = replace(m, deadlines=(m.deadlines[0], replace(old, due=local(0, 9))))
    assert plan(request(goal(1, moved))) == result
    # Of two current deadlines, the latest recorded wins.
    newer = Deadline(local(2, 12), NOW - timedelta(hours=1))
    tighter = plan(request(goal(1, replace(m, deadlines=(*m.deadlines, newer)))))
    assert all(s.end <= local(2, 12) for s in tighter.best.sessions)


def test_milestones_that_cannot_be_planned_are_left_out_with_a_reason() -> None:
    g = goal(
        1,
        replace(milestone(11, 2, local(3, 23)), estimate_hours=None),
        milestone(12, 2, local(3, 23), depends_on=(uid(11),)),
        milestone(13, 2, local(3, 23), depends_on=(uid(99),)),
        milestone(14, 2, local(3, 23), done=2),
        milestone(15, 2, local(3, 23), depends_on=(uid(14),)),
        milestone(16, 2, local(3, 23), depends_on=(uid(17),)),
        milestone(17, 2, local(3, 23), depends_on=(uid(16),)),
    )
    no_evidence = GoalInput(
        goal_id=uid(2),
        title="Goal 2",
        status=GoalStatus.ACTIVE,
        milestones=(replace(milestone(21, 2, None), evidence_ids=()),),
    )
    result = plan(request(g, no_evidence))
    reasons = {e.milestone_id: e.reason for e in result.excluded}
    assert reasons[uid(11)] == "NO_ESTIMATE"
    assert reasons[uid(12)] == "DEPENDENCY_NOT_PLANNABLE"
    assert reasons[uid(13)] == "DEPENDENCY_NOT_PLANNABLE"
    assert reasons[uid(14)] == "NO_REMAINING_EFFORT"
    assert reasons[uid(16)] == reasons[uid(17)] == "DEPENDENCY_CYCLE"
    assert reasons[uid(21)] == "NO_EVIDENCE"
    # A dependency with no effort left is met.
    assert {s.milestone_id for s in result.best.sessions} == {uid(15)}


# --- remaining effort, available time and slack, REQ-4.13-07 -------------------------------


def test_remaining_effort_uses_an_active_session_duration_observation() -> None:
    m = milestone(11, 4, local(6, 23), done=1)
    base = plan(request(goal(1, m)))
    assert base.slack[0].remaining_hours == 3.0
    calibrated = plan(request(goal(1, m), observations=(calibration(1.5),)))
    assert calibrated.slack[0].remaining_hours == 5.0  # 4 × 1.5 − 1
    assert calibrated.slack[0].observation_ids == (uid(7001),)
    assert hours_of(calibrated.best.sessions, uid(11)) >= 5.0
    assert all("EFFORT_CALIBRATED" in s.reason_codes for s in calibrated.best.sessions)
    assert all(uid(7001) in s.observation_ids for s in calibrated.best.sessions)
    # REQ-4.14-05: an observation that is not active is not used.
    for status in (
        ObservationStatus.CANDIDATE,
        ObservationStatus.WEAKENING,
        ObservationStatus.STALE,
        ObservationStatus.EXPIRED,
    ):
        assert plan(request(goal(1, m), observations=(calibration(1.5, status=status),))) == base
    # Clamped to the configured range, and the goal's own observation beats the user's.
    wild = plan(request(goal(1, m), observations=(calibration(9.0),)))
    assert wild.slack[0].remaining_hours == 4 * CONFIG.ratio_max - 1
    own = calibration(0.5, n=2, subject=BehaviourSubject(kind=BehaviourSubjectKind.GOAL, id=uid(1)))
    both = plan(request(goal(1, m), observations=(calibration(1.5), own)))
    assert both.slack[0].remaining_hours == 1.0
    other = calibration(
        0.5, n=3, subject=BehaviourSubject(kind=BehaviourSubjectKind.GOAL, id=uid(5))
    )
    assert plan(request(goal(1, m), observations=(other,))) == base


def test_available_time_is_free_busy_up_to_the_deadline_minus_quiet_hours() -> None:
    # From Monday 08:00 to Tuesday 23:00 (end of day 1), quiet 22:00–07:00: 14 + 15 = 29 h,
    # minus a 3-hour event: 26 h. Slack = 26 − 5.
    busy = (BusyBlock(local(1, 9), local(1, 12)),)
    result = plan(request(goal(1, milestone(11, 5, local(1, 23))), busy=busy))
    slack = result.slack[0]
    assert slack.available_hours == 26.0
    assert slack.remaining_hours == 5.0
    assert slack.slack_hours == 21.0
    assert slack.deadline == local(1, 23)


def test_a_date_only_deadline_ends_at_the_end_of_the_local_day() -> None:
    result = plan(request(goal(1, milestone(11, 1, NOW.date() + timedelta(days=1)))))
    assert result.slack[0].deadline == local(2, 0)
    assert result.slack[0].available_hours == 14 + 15


def test_little_slack_marks_the_sessions_as_deadline_risk() -> None:
    tight = plan(
        request(goal(1, milestone(11, 3.5, local(0, 23))), quiet=QuietWindow(time(12), time(7)))
    )
    assert tight.slack[0].slack_hours < 0.25 * tight.slack[0].remaining_hours
    assert all("DEADLINE_RISK" in s.reason_codes for s in tight.best.sessions)
    loose = plan(request(goal(1, milestone(11, 2, local(6, 23)))))
    assert all("DEADLINE_RISK" not in s.reason_codes for s in loose.best.sessions)


# --- placement, REQ-4.13-08 ----------------------------------------------------------------


def test_earliest_deadline_first_across_two_goals() -> None:
    later = goal(1, milestone(11, 4, local(4, 23)))
    sooner = goal(2, milestone(21, 4, local(1, 23)))
    result = plan(request(later, sooner))
    assert result.placement_order == (uid(21), uid(11))
    first = min(result.best.sessions, key=lambda s: s.start)
    assert first.milestone_id == uid(21)
    assert first.start == NOW  # 08:00, the first free slot
    assert all("EARLIEST_DEADLINE" in s.reason_codes for s in result.best.sessions)


def test_scarce_time_goes_to_the_earlier_deadline() -> None:
    # Only Monday 09:00–12:00 is free before either deadline: the earlier one gets it.
    windows = (WorkWindow(frozenset({0}), time(9), time(12)),)
    sooner = goal(1, milestone(11, 2, local(0, 23)))
    later = goal(2, milestone(21, 2, local(1, 0)))
    result = plan(request(later, sooner, work_windows=windows))
    assert hours_of(result.best.sessions, uid(11)) == 2.0
    assert [i.milestone_id for i in result.best.infeasible] == [uid(21)]


def test_dependencies_come_first_even_with_a_later_deadline() -> None:
    first = milestone(11, 3, local(5, 23), order=0)
    second = milestone(12, 3, local(2, 23), order=1, depends_on=(uid(11),))
    result = plan(request(goal(1, first, second)))
    assert result.placement_order == (uid(11), uid(12))
    end_first = max(s.end for s in result.best.sessions if s.milestone_id == uid(11))
    assert all(s.start >= end_first for s in result.best.sessions if s.milestone_id == uid(12))
    assert all(
        "AFTER_DEPENDENCY" in s.reason_codes
        for s in result.best.sessions
        if s.milestone_id == uid(12)
    )
    assert not violations(request(goal(1, first, second)), result.best.sessions)


def test_session_length_daily_limit_and_buffers() -> None:
    busy = (BusyBlock(local(0, 10), local(0, 11)), BusyBlock(local(1, 13), local(1, 14)))
    req = request(goal(1, milestone(11, 9, local(6, 23))), busy=busy)
    result = plan(req)
    sessions = result.best.sessions
    assert sessions and not violations(req, sessions)
    assert all(45 <= s.minutes <= 120 for s in sessions)
    per_day: dict[date, int] = {}
    for s in sessions:
        per_day[s.start.astimezone(ZONE).date()] = (
            per_day.get(s.start.astimezone(ZONE).date(), 0) + 1
        )
    assert max(per_day.values()) <= 2
    assert hours_of(sessions, uid(11)) >= 9


def test_a_short_remainder_still_gets_a_minimum_session_and_none_is_left_under_it() -> None:
    result = plan(request(goal(1, milestone(11, 0.5, local(3, 23)))))
    assert [s.minutes for s in result.best.sessions] == [45]
    # 2 h 10 min = 120 + 10 would leave 10 minutes: it is split 90 + 45 instead.
    split = plan(request(goal(1, milestone(11, 2 + 10 / 60, local(3, 23)))))
    assert sorted(s.minutes for s in split.best.sessions) == [45, 90]


def test_sessions_start_on_the_slot_grid() -> None:
    odd = replace(
        request(goal(1, milestone(11, 2, local(3, 23)))), now=NOW + timedelta(minutes=7, seconds=3)
    )
    result = plan(odd)
    assert all(s.start.astimezone(ZONE).minute % 15 == 0 for s in result.best.sessions)
    assert min(s.start for s in result.best.sessions) == local(0, 8, 15)


def test_preferred_work_window_observations_are_preferred() -> None:
    req = request(goal(1, milestone(11, 4, local(6, 23))), observations=(window("evening"),))
    result = plan(req)
    assert result.best.strategy == "preferred_first"
    evening = PARTS["evening"]
    for s in result.best.sessions:
        assert evening[0] <= s.start.astimezone(ZONE).hour < evening[1]
        assert "PREFERRED_WINDOW" in s.reason_codes and uid(7001) in s.observation_ids
    assert result.best.factors["preferred_share"] == 1.0
    # Only an active observation counts (REQ-4.14-05).
    stale = plan(
        request(
            goal(1, milestone(11, 4, local(6, 23))),
            observations=(window("evening", status=ObservationStatus.STALE),),
        )
    )
    assert all("PREFERRED_WINDOW" not in s.reason_codes for s in stale.best.sessions)
    # The user's stated work time wins over the observation.
    stated = plan(replace(req, stated_work_times=("afternoon",)))
    afternoon = PARTS["afternoon"]
    for s in stated.best.sessions:
        assert afternoon[0] <= s.start.astimezone(ZONE).hour < afternoon[1]
        assert "STATED_WORK_TIME" in s.reason_codes and not s.observation_ids


def test_best_plan_and_a_distinct_runner_up_with_losing_factors() -> None:
    req = request(
        goal(1, milestone(11, 4, local(6, 23))),
        goal(2, milestone(21, 3, local(5, 23))),
        observations=(window("afternoon"),),
    )
    result = plan(req)
    assert result.runner_up is not None
    assert result.runner_up.sessions != result.best.sessions
    assert set(result.losing_factors) == {
        "preferred_share",
        "deadline_margin",
        "spread",
        "shortfall_hours",
        "score",
    }
    assert result.losing_factors["score"] <= 0
    assert not violations(req, result.runner_up.sessions)
    proposal = to_proposal(
        result, proposal_id=uid(1), trigger=PlanTrigger.USER_REQUEST, generated_at=NOW
    )
    assert proposal.runner_up is not None and proposal.runner_up.losing_factors
    assert proposal.config_version == CONFIG.version
    assert set(proposal.goals_considered) == {uid(1), uid(2)}


def test_reason_codes_render_as_plain_text() -> None:
    result = plan(request(goal(1, milestone(11, 2, local(3, 23)))))
    session = result.best.sessions[0]
    text = explain(session)
    assert text and all(isinstance(t, str) and t.endswith(".") for t in text)
    assert len(text) == len(session.reason_codes)


def test_a_request_without_zone_information_is_refused() -> None:
    with pytest.raises(PlanningRequestError):
        plan(replace(request(), now=datetime(2027, 1, 4, 8)))  # noqa: DTZ001
    with pytest.raises(PlanningRequestError):
        plan(replace(request(), horizon_end=NOW))
    with pytest.raises(PlanningRequestError):
        plan(replace(request(), timezone="Mars/Olympus"))


# --- TC-4.13-04: infeasible milestones, REQ-4.13-10 ----------------------------------------


def test_tc_4_13_04_more_effort_than_available_time_is_reported_with_the_shortfall() -> None:
    # Planning hours 09:00–12:00 on Tuesday only, deadline the end of Tuesday: one 120-minute
    # session, the 15-minute buffer, then 45 minutes (11:15–12:00): 2.75 of 10 hours.
    windows = (WorkWindow(frozenset({1}), time(9), time(12)),)
    req = request(goal(1, milestone(11, 10, local(1, 23, 59))), work_windows=windows)
    result = plan(req)
    assert [s.minutes for s in result.best.sessions] == [120, 45]
    (item,) = result.best.infeasible
    assert item.milestone_id == uid(11)
    assert item.reason == "NOT_ENOUGH_TIME"
    assert item.remaining_hours == 10.0
    assert item.placed_hours == 2.75
    assert item.shortfall_hours == 7.25
    assert item.available_hours == 3.0
    assert set(item.options) == INFEASIBLE_OPTIONS
    assert item.options == (
        ResolutionOption.EXTEND,
        ResolutionOption.REDUCE_SCOPE,
        ResolutionOption.DEFER_OTHER,
    )
    assert item.evidence_ids
    proposal = to_proposal(
        result, proposal_id=uid(1), trigger=PlanTrigger.DAILY_CHECK, generated_at=NOW
    )
    assert proposal.infeasible == [
        InfeasibleMilestone(
            milestone_id=uid(11),
            goal_id=uid(1),
            shortfall_hours=7.25,
            options=list(item.options),
            evidence_ids=list(item.evidence_ids),
        )
    ]
    assert not violations(req, result.best.sessions)


def test_tc_4_13_04_overdue_and_dependency_shortfalls() -> None:
    overdue = milestone(11, 2, local(0, 7))
    blocked_by = milestone(12, 30, local(1, 23))
    after = milestone(13, 2, local(6, 23), depends_on=(uid(12),))
    result = plan(request(goal(1, overdue, blocked_by, after)))
    items = {i.milestone_id: i for i in result.best.infeasible}
    assert items[uid(11)].reason == "OVERDUE"
    assert items[uid(11)].shortfall_hours == 2.0 and items[uid(11)].available_hours == 0.0
    assert items[uid(12)].reason == "NOT_ENOUGH_TIME"
    assert items[uid(13)].reason == "DEPENDENCY_SHORTFALL"
    assert items[uid(13)].shortfall_hours == 2.0
    assert all(s.milestone_id != uid(13) for s in result.best.sessions)


def test_no_deadline_and_beyond_the_lookahead_are_unscheduled_not_infeasible() -> None:
    short = replace(CONFIG, max_lookahead=timedelta(days=3))
    far = milestone(11, 40, local(30, 23))
    open_ended = milestone(21, 40, None)
    result = plan(request(goal(1, far), goal(2, open_ended), days=2), short)
    assert not result.best.infeasible
    reasons = {u.milestone_id: u.reason for u in result.best.unscheduled}
    assert reasons == {uid(11): "BEYOND_LOOKAHEAD", uid(21): "NO_DEADLINE"}


# --- TC-4.13-03: generated calendars, property-based ---------------------------------------

ZONES = (
    "UTC",
    "Asia/Karachi",
    "Europe/London",
    "America/New_York",
    "Australia/Lord_Howe",
    "Asia/Kathmandu",
    "America/Sao_Paulo",
    "Pacific/Chatham",
)
AROUND = (
    date(2027, 3, 14),  # US spring forward
    date(2027, 3, 28),  # EU spring forward
    date(2027, 4, 4),  # Lord Howe / Chatham fall back
    date(2027, 9, 26),  # Chatham spring forward
    date(2027, 10, 31),  # EU fall back
    date(2027, 11, 7),  # US fall back
    date(2027, 6, 15),
)
NOT_ACTIVE = (
    ObservationStatus.CANDIDATE,
    ObservationStatus.WEAKENING,
    ObservationStatus.STALE,
    ObservationStatus.EXPIRED,
)


def _uuid(rng: random.Random) -> UUID:
    return UUID(int=rng.getrandbits(128))


def _time(rng: random.Random, hours: range) -> time:
    return time(rng.choice(hours), rng.choice((0, 15, 30, 45)))


def generated(seed: int) -> PlanningRequest:
    rng = random.Random(seed)  # noqa: S311 - a seeded test generator, not for secrets
    zone_name = rng.choice(ZONES)
    zone = ZoneInfo(zone_name)
    day = rng.choice(AROUND) + timedelta(days=rng.randint(-3, 1))
    now = datetime.combine(
        day, time(rng.randint(0, 23), rng.randint(0, 59), rng.randint(0, 59)), tzinfo=zone
    ).astimezone(UTC)
    horizon = now + timedelta(days=rng.choice((3, 5, 7, 7, 10, 14)))
    shape = rng.random()
    if shape < 0.5:
        quiet: QuietWindow | None = QuietWindow(_time(rng, range(20, 24)), _time(rng, range(5, 9)))
    elif shape < 0.65:
        quiet = QuietWindow(_time(rng, range(0, 3)), _time(rng, range(2, 5)))  # on DST gaps
    elif shape < 0.85:
        quiet = QuietWindow(_time(rng, range(11, 14)), _time(rng, range(14, 17)))
    else:
        quiet = None
    busy = []
    for _ in range(rng.randint(0, 30)):
        start = now + timedelta(
            minutes=rng.randint(-120, int((horizon - now).total_seconds() // 60))
        )
        length = timedelta(minutes=rng.choice((10, 25, 30, 45, 60, 90, 120, 180, 300, 1440)))
        busy.append(BusyBlock(start, start + length, _uuid(rng)))
    windows: tuple[WorkWindow, ...] = ()
    if rng.random() < 0.3:
        windows = (
            WorkWindow(frozenset(range(5)), time(9), time(12, 30)),
            WorkWindow(frozenset(range(5)), time(13, 30), time(18)),
            WorkWindow(frozenset({5}), time(10), time(14)),
        )
    goals = []
    statuses = [GoalStatus.ACTIVE, GoalStatus.ACTIVE, rng.choice(list(GoalStatus))]
    for index, status in enumerate(statuses):
        goal_id = _uuid(rng)
        milestones: list[MilestoneInput] = []
        for order in range(rng.randint(1, 4)):
            deps = tuple(
                m.milestone_id
                for m in milestones
                if rng.random() < 0.4  # earlier ones: a DAG
            )
            due_at = now + timedelta(hours=rng.randint(-12, 24 * 16))
            due: datetime | date = due_at.astimezone(zone).date() if rng.random() < 0.4 else due_at
            deadlines = [Deadline(due, now - timedelta(days=1), evidence_ids=(_uuid(rng),))]
            if rng.random() < 0.3:
                deadlines.append(
                    Deadline(
                        now + timedelta(hours=rng.randint(1, 48)),
                        now - timedelta(days=3),
                        superseded=True,
                    )
                )
            if rng.random() < 0.1:
                deadlines = []
            milestones.append(
                MilestoneInput(
                    milestone_id=_uuid(rng),
                    title=f"M{order}",
                    status=rng.choices(
                        [
                            MilestoneStatus.PLANNED,
                            MilestoneStatus.IN_PROGRESS,
                            MilestoneStatus.DONE,
                            MilestoneStatus.PROPOSED,
                        ],
                        weights=[6, 2, 1, 1],
                    )[0],
                    order_index=order,
                    estimate_hours=round(rng.uniform(0.3, 12), 2),
                    done_hours=rng.choice((0.0, 0.0, 0.5, 1.0)),
                    depends_on=deps,
                    deadlines=tuple(deadlines),
                    evidence_ids=(_uuid(rng),),
                )
            )
        goals.append(
            GoalInput(
                goal_id=goal_id,
                title=f"Goal {index}",
                status=status,
                milestones=tuple(milestones),
                evidence_ids=(_uuid(rng),),
                deadlines=(
                    (Deadline(now + timedelta(days=rng.randint(2, 20)), now - timedelta(days=2)),)
                    if rng.random() < 0.3
                    else ()
                ),
            )
        )
    observations = []
    for n in range(rng.randint(0, 3)):
        kind = rng.choice(
            (ObservationType.PREFERRED_WORK_WINDOW, ObservationType.SESSION_DURATION_CALIBRATION)
        )
        params: dict[str, str | int | float] = (
            {"part_of_day": rng.choice(sorted(PARTS))}
            if kind is ObservationType.PREFERRED_WORK_WINDOW
            else {"ratio": round(rng.uniform(0.6, 1.8), 2)}
        )
        subject = None
        if rng.random() < 0.3:
            subject = BehaviourSubject(kind=BehaviourSubjectKind.GOAL, id=goals[0].goal_id)
        observations.append(
            replace_status(
                observation(kind, params, subject=subject, n=seed * 10 + n),
                rng.choice((ObservationStatus.ACTIVE, *NOT_ACTIVE)),
            )
        )
    return PlanningRequest(
        now=now,
        horizon_end=horizon,
        timezone=zone_name,
        goals=tuple(goals),
        busy=tuple(busy),
        quiet=quiet,
        work_windows=windows,
        observations=tuple(observations),
        stated_work_times=("morning",) if rng.random() < 0.1 else (),
        parts_of_day=PARTS,
    )


def replace_status(obs: Observation, status: ObservationStatus) -> Observation:
    return obs.model_copy(update={"status": status})


def shuffled(req: PlanningRequest, seed: int) -> PlanningRequest:
    rng = random.Random(seed)  # noqa: S311
    goals = [
        replace(g, milestones=tuple(rng.sample(g.milestones, len(g.milestones)))) for g in req.goals
    ]
    return replace(
        req,
        goals=tuple(rng.sample(goals, len(goals))),
        busy=tuple(rng.sample(req.busy, len(req.busy))),
        observations=tuple(rng.sample(req.observations, len(req.observations))),
    )


def _check_plan(req: PlanningRequest, result: PlanResult) -> list[str]:
    problems = []
    for p in [result.best] + ([result.runner_up] if result.runner_up else []):
        problems += [f"{p.strategy}: {v.code} {v.detail}" for v in violations(req, p.sessions)]
        for s in p.sessions:
            if "EARLIEST_DEADLINE" not in s.reason_codes or not s.evidence_ids:
                problems.append(f"{p.strategy}: a session without reasons or evidence")
        for item in p.infeasible:
            if item.shortfall_hours <= 0 or set(item.options) != INFEASIBLE_OPTIONS:
                problems.append(f"{p.strategy}: a bad infeasible item")
            if item.placed_hours > item.available_hours + 1e-6:
                problems.append(f"{p.strategy}: more placed than available")
            if abs(item.placed_hours + item.shortfall_hours - item.remaining_hours) > 0.011:
                problems.append(f"{p.strategy}: placed + shortfall != remaining")
    # DAG order: every milestone comes after what it depends on.
    position = {mid: i for i, mid in enumerate(result.placement_order)}
    for g in req.goals:
        for m in g.milestones:
            for d in m.depends_on:
                if (
                    m.milestone_id in position
                    and d in position
                    and position[d] > position[m.milestone_id]
                ):
                    problems.append("placement order breaks the DAG")
    return problems


CASES = 160


@pytest.mark.parametrize("block", range(4))
def test_tc_4_13_03_generated_calendars_have_zero_hard_constraint_violations(block: int) -> None:
    """Over the generated cases: 0 violations, the same plan for the same inputs in any order
    (QUAL-06), and neither inactive observations nor superseded deadlines change the plan."""
    problems: list[str] = []
    sessions = infeasible = with_runner_up = 0
    for seed in range(block * CASES // 4, (block + 1) * CASES // 4):
        req = generated(seed)
        result = plan(req)
        problems += [f"seed {seed}: {p}" for p in _check_plan(req, result)]
        sessions += len(result.best.sessions)
        infeasible += len(result.best.infeasible)
        with_runner_up += result.runner_up is not None
        if plan(req) != result or plan(shuffled(req, seed)) != result:
            problems.append(f"seed {seed}: not deterministic")
        quiet_obs = tuple(o for o in req.observations if o.usable_for_scheduling())
        if plan(replace(req, observations=quiet_obs)) != result:
            problems.append(f"seed {seed}: an inactive observation changed the plan")
        moved = tuple(
            replace(
                g,
                milestones=tuple(
                    replace(
                        m,
                        deadlines=tuple(
                            replace(d, due=req.now + timedelta(minutes=5)) if d.superseded else d
                            for d in m.deadlines
                        ),
                    )
                    for m in g.milestones
                ),
            )
            for g in req.goals
        )
        if plan(replace(req, goals=moved)) != result:
            problems.append(f"seed {seed}: a superseded deadline changed the plan")
        if result.slack:
            to_proposal(
                result,
                proposal_id=uid(seed + 1),
                trigger=PlanTrigger.WEEKLY_WINDOW,
                generated_at=req.now,
            )
    assert problems == []
    # The generator is not trivial: plans have sessions, some are infeasible, most have a
    # runner-up.
    assert sessions > CASES // 4
    assert infeasible > 0
    assert with_runner_up > CASES // 8


def test_tc_4_13_03_placement_order_is_edf_among_ready_milestones() -> None:
    for seed in range(40):
        req = generated(seed)
        from autonoetic.planning.state import current_state

        state = current_state(req.goals, req.observations, ZoneInfo(req.timezone), CONFIG)
        order = placement_order(state.milestones)
        done: set[UUID] = set()
        for index, m in enumerate(order):
            assert all(d in done for d in m.depends_on)
            # No independent milestone that was also ready has an earlier deadline.
            ready = [
                o
                for o in order[index + 1 :]
                if all(d in done for d in o.depends_on) and not _has_dependents(o, order)
            ]
            if m.limit is not None and not m.depends_on and not _has_dependents(m, order):
                assert all(o.limit is None or o.limit >= m.limit for o in ready if not o.depends_on)
            done.add(m.milestone_id)


def _has_dependents(m: object, order: list) -> bool:  # type: ignore[type-arg]
    return any(getattr(m, "milestone_id") in o.depends_on for o in order)  # noqa: B009


def test_the_engine_reads_no_clock_and_no_storage() -> None:
    """Pure functions: nothing in the package imports the database, a model or the clock."""
    from pathlib import Path

    package = Path(__file__).resolve().parents[2] / "autonoetic" / "planning"
    for path in package.glob("*.py"):
        text = path.read_text(encoding="utf-8")
        for banned in (
            "sqlalchemy",
            "autonoetic.db",
            "llm_gateway",
            "anthropic",
            "autonoetic.clock",
        ):
            assert banned not in text, f"{path.name} mentions {banned}"


def test_the_checker_finds_each_kind_of_violation() -> None:
    """The property test is only as strong as its checker: each broken rule is reported."""
    busy = (BusyBlock(local(0, 14), local(0, 15)),)
    done = milestone(12, 2, local(3, 23), status=MilestoneStatus.DONE)
    first = milestone(13, 2, local(3, 23))
    second = milestone(14, 2, local(3, 23), depends_on=(uid(13),))
    req = request(goal(1, milestone(11, 9, local(2, 12)), done, first, second), busy=busy)

    def session(n: int, start: datetime, minutes: int, m: int = 11, **kw: object) -> PlannedSession:
        values: dict[str, object] = {
            "session_id": uid(500 + n),
            "goal_id": uid(1),
            "milestone_id": uid(m),
            "start": start,
            "end": start + timedelta(minutes=minutes),
            "reason_codes": ("EARLIEST_DEADLINE",),
            "evidence_ids": (EVIDENCE,),
        }
        values.update(kw)
        return PlannedSession(**values)  # type: ignore[arg-type]

    cases = {
        "SESSION_LENGTH": [session(1, local(0, 9), 30)],
        "QUIET_HOURS": [session(1, local(0, 21, 30), 60)],
        "BUSY_OR_NO_BUFFER": [session(1, local(0, 15, 5), 60)],
        "NO_BUFFER": [session(1, local(0, 9), 60), session(2, local(0, 10, 5), 60)],
        "SESSIONS_PER_DAY": [
            session(1, local(0, 8), 60),
            session(2, local(0, 9, 30), 60),
            session(3, local(0, 11), 60),
        ],
        "AFTER_DEADLINE": [session(1, local(2, 11, 30), 60)],
        "OUTSIDE_HORIZON": [session(1, local(0, 7, 0) - timedelta(days=1), 60)],
        "MILESTONE_NOT_OPEN": [session(1, local(0, 9), 60, m=12)],
        "DEPENDENCY_ORDER": [session(1, local(0, 9), 60, m=14), session(2, local(0, 11), 60, m=13)],
        "NO_EVIDENCE": [session(1, local(0, 9), 60, evidence_ids=())],
        "NO_REASON": [session(1, local(0, 9), 60, reason_codes=())],
        "UNKNOWN_GOAL_OR_MILESTONE": [session(1, local(0, 9), 60, goal_id=uid(9))],
    }
    for code, sessions in cases.items():
        found = {v.code for v in violations(req, sessions)}
        assert code in found, (code, found)
    assert violations(req, [session(1, local(0, 9), 60)]) == []
    windows = (WorkWindow(frozenset({0}), time(9), time(12)),)
    assert {
        v.code
        for v in violations(replace(req, work_windows=windows), [session(1, local(0, 12), 60)])
    } == {"OUTSIDE_PLANNING_HOURS"}
    paused = request(goal(1, milestone(11, 9, local(2, 12)), status=GoalStatus.PAUSED))
    assert {v.code for v in violations(paused, [session(1, local(0, 9), 60)])} == {
        "GOAL_NOT_ACTIVE"
    }


def test_two_sessions_fill_a_window_better_than_one_long_one() -> None:
    # 20:00–22:30 is 150 minutes: one 120-minute session leaves 15 unusable minutes after the
    # buffer; 90 + 15 + 45 uses 135.
    windows = (WorkWindow(frozenset({0}), time(20), time(22, 30)),)
    req = request(goal(1, milestone(11, 10, local(0, 23))), work_windows=windows, quiet=None)
    result = plan(req)
    assert [s.minutes for s in result.best.sessions] == [90, 45]
    assert result.best.infeasible[0].shortfall_hours == 7.75
    assert not violations(req, result.best.sessions)
