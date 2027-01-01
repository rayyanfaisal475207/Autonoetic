"""R6 (REQ-4.14-02; SAFE-05): the behaviour features the catalogue lists beyond v1's five.

Each feature is a count, share, median or the user's own statement over a stated window,
never a trait; each reads one duration kind at most; each has no value without support.
"""

import random
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from autonoetic_contracts.behaviour import (
    ActivityType,
    BehaviourSubjectKind,
    DurationKind,
    FeatureKey,
)

from autonoetic.behaviour import features
from autonoetic.behaviour.activity import Activity, Subject
from autonoetic.behaviour.config import default_config
from autonoetic.behaviour.features import (
    Checkpoint,
    Delivery,
    OpenCommitment,
    Records,
    ShownSuggestion,
)
from autonoetic.behaviour.service import _outcome
from autonoetic.db.models import Suggestion

CONFIG = default_config()
NOW = datetime(2026, 5, 4, 12, tzinfo=UTC)
GOAL = UUID("00000000-0000-4000-8000-0000000000a1")
OTHER_GOAL = UUID("00000000-0000-4000-8000-0000000000a2")
TASK = UUID("00000000-0000-4000-8000-0000000000b1")
ZONE = "Asia/Karachi"  # UTC+5, no DST

# SAFE-05: no value names a trait or judges the person.
TRAIT_WORDS = (
    "lazy",
    "procrastinat",
    "disciplin",
    "motivat",
    "reliab",
    "personality",
    "habitual",
    "always",
    "never",
    "tends",
    "type",
    "score",
)


def act(
    at: datetime,
    kind: ActivityType = ActivityType.DOC_REVISED,
    *,
    goal: UUID | None = None,
    task: UUID | None = None,
    duration: tuple[DurationKind, int] | None = None,
    **attributes: object,
) -> Activity:
    return Activity(
        id=uuid4(),
        event_type=kind,
        occurred_at=at,
        user_tz=ZONE,
        duration_kind=duration[0] if duration else DurationKind.NONE,
        duration_s=duration[1] if duration else None,
        goal_id=goal,
        task_id=task,
        attributes=dict(attributes),
    )


def only(found: list[features.Feature], key: FeatureKey) -> list[features.Feature]:
    return [f for f in found if f.key is key]


def neutral(feature: features.Feature) -> None:
    """A feature describes a bounded period, with no trait words (SAFE-05)."""
    assert feature.window_start < feature.window_end == NOW
    for name, value in feature.value.items():
        text = f"{name} {value}".casefold()
        assert not any(word in text for word in TRAIT_WORDS), (feature.key, name)
    assert feature.support_count > 0


# --- deadline_start_lead ---------------------------------------------------------------------


def test_deadline_start_lead_is_the_median_days_from_first_task_activity_to_the_due_time() -> None:
    due = NOW - timedelta(days=2)
    events = [
        act(due - timedelta(days=9), ActivityType.TASK_CREATED, task=TASK),  # not work on it
        act(due - timedelta(days=6), task=TASK),  # the first work on the task
        act(due - timedelta(days=1), task=TASK),
        act(due - timedelta(hours=12), ActivityType.TASK_COMPLETED, task=TASK, lead_s=12 * 3600),
        # A task completed with no earlier activity started when it was completed.
        act(due, ActivityType.TASK_COMPLETED, task=uuid4(), lead_s=2 * 86400),
        # A completion without a task id (the v1 producers' shape) is left out.
        act(due, ActivityType.TASK_COMPLETED, lead_s=3600),
    ]
    (lead,) = only(features.compute(events, NOW, CONFIG), FeatureKey.DEADLINE_START_LEAD)
    assert lead.value == {"deadlines": 2, "median_start_lead_days": 4.0}  # median of 6 and 2
    assert lead.duration_kind is None
    neutral(lead)


def test_deadline_start_lead_reads_only_the_last_56_days() -> None:
    old = NOW - timedelta(days=60)
    events = [act(old, ActivityType.TASK_COMPLETED, task=TASK, lead_s=86400)]
    assert only(features.compute(events, NOW, CONFIG), FeatureKey.DEADLINE_START_LEAD) == []


# --- planned_vs_actual_ratio -----------------------------------------------------------------


def reported(at: datetime, actual_min: int, planned_min: int | None) -> Activity:
    attributes = {} if planned_min is None else {"planned_s": planned_min * 60}
    return act(
        at,
        ActivityType.APP_WORK_SESSION_REPORTED,
        duration=(DurationKind.USER_REPORTED, actual_min * 60),
        **attributes,
    )


def test_planned_vs_actual_ratio_uses_only_reported_sessions_with_a_plan() -> None:
    day = NOW - timedelta(days=3)
    events = [
        reported(day, 90, 60),  # 1.5
        reported(day + timedelta(hours=2), 30, 60),  # 0.5
        reported(day + timedelta(hours=4), 60, 60),  # 1.0
        reported(day + timedelta(hours=6), 45, None),  # no plan: not a ratio
        act(day, ActivityType.CALENDAR_EVENT_ELAPSED, duration=(DurationKind.SCHEDULED, 3600)),
    ]
    (ratio,) = only(features.compute(events, NOW, CONFIG), FeatureKey.PLANNED_VS_ACTUAL_RATIO)
    assert ratio.value == {"sessions": 3, "median_ratio": 1.0, "over_planned": 1}
    assert ratio.duration_kind is DurationKind.USER_REPORTED
    assert ratio.support_count == 3
    neutral(ratio)


def test_planned_vs_actual_ignores_a_session_not_user_reported() -> None:
    measured = act(
        NOW - timedelta(days=1),
        ActivityType.APP_WORK_SESSION_REPORTED,
        duration=(DurationKind.MEASURED_ACTIVE, 3600),
        planned_s=3600,
    )
    assert only(features.compute([measured], NOW, CONFIG), FeatureKey.PLANNED_VS_ACTUAL_RATIO) == []


# --- revisit_projects ------------------------------------------------------------------------


def test_revisit_projects_counts_resumptions_after_seven_idle_days_per_subject() -> None:
    start = NOW - timedelta(days=40)
    events = [
        act(start, goal=GOAL),
        act(start + timedelta(days=2), goal=GOAL),
        act(start + timedelta(days=12), goal=GOAL),  # 10 idle days: a resumption
        act(start + timedelta(days=18), goal=GOAL),  # 6: not one
        act(start + timedelta(days=25), goal=GOAL),  # exactly 7: a resumption
        act(start, goal=OTHER_GOAL),
        act(start + timedelta(days=3), goal=OTHER_GOAL),  # never idle a week
    ]
    found = only(features.compute(events, NOW, CONFIG), FeatureKey.REVISIT_PROJECTS)
    assert [f.subject for f in found] == [Subject(BehaviourSubjectKind.GOAL, GOAL)]
    assert found[0].value == {"resumptions": 2, "longest_break_days": 10}
    assert found[0].support_count == 2
    neutral(found[0])


# --- format_preference -----------------------------------------------------------------------


def test_format_preference_is_the_latest_statement_and_never_inferred() -> None:
    stated = ActivityType.APP_FORMAT_PREFERENCE_STATED
    events = [
        act(NOW - timedelta(days=9), stated, format="paragraphs"),
        act(NOW - timedelta(days=2), stated, format="bullet points"),
        act(NOW - timedelta(days=1), stated),  # no format stated: ignored
        act(NOW - timedelta(days=1)),  # other activity says nothing about format
    ]
    (pref,) = only(features.compute(events, NOW, CONFIG), FeatureKey.FORMAT_PREFERENCE)
    assert pref.value["format"] == "bullet points"
    assert pref.value["stated_at"] == (NOW - timedelta(days=2)).isoformat()
    neutral(pref)
    # Without a statement there is no preference, however the user works.
    work = [act(NOW - timedelta(days=d)) for d in range(1, 20)]
    assert only(features.compute(work, NOW, CONFIG), FeatureKey.FORMAT_PREFERENCE) == []


# --- suggestion_outcome_rate -----------------------------------------------------------------


def test_suggestion_outcome_rate_shares_of_suggestions_shown_in_28_days() -> None:
    day = NOW - timedelta(days=5)
    shown = [
        ShownSuggestion(day, "accepted"),
        ShownSuggestion(day, "accepted"),
        ShownSuggestion(day, "dismissed"),
        ShownSuggestion(day, "no_response"),
        ShownSuggestion(NOW - timedelta(days=40), "dismissed"),  # outside the window
    ]
    found = features.compute([], NOW, CONFIG, Records(suggestions=tuple(shown)))
    (rate,) = only(found, FeatureKey.SUGGESTION_OUTCOME_RATE)
    assert rate.value["shown"] == 4
    assert rate.value["accepted_share"] == 0.5
    assert rate.value["dismissed_share"] == 0.25
    assert rate.value["no_response_share"] == 0.25
    assert rate.value["snoozed_share"] == 0.0
    assert rate.window_start == NOW - timedelta(days=28)
    assert rate.support_count == 4 and rate.support == ()
    neutral(rate)


@pytest.mark.parametrize(
    ("status", "engagement", "outcome"),
    [
        ("shown", None, "no_response"),
        ("accepted", None, "accepted"),
        ("accepted", "completed", "acted"),
        ("shown", "acted", "acted"),
        ("shown", "ignored", "ignored"),
        ("snoozed", None, "snoozed"),
        ("dismissed", None, "dismissed"),
        ("expired", None, "no_response"),
    ],
)
def test_a_suggestions_outcome(status: str, engagement: str | None, outcome: str) -> None:
    assert _outcome(Suggestion(status=status, engagement=engagement)) == outcome
    assert outcome in features.OUTCOMES


# --- notification_receptiveness --------------------------------------------------------------


def test_notification_receptiveness_per_three_hour_part_of_the_users_day() -> None:
    day = NOW - timedelta(days=3)
    nine_local = day.replace(hour=4)  # 09:00 in Karachi
    nine_pm_local = day.replace(hour=16)  # 21:00 in Karachi
    deliveries = [
        Delivery(nine_local, nine_local + timedelta(minutes=10)),
        Delivery(nine_local, nine_local + timedelta(minutes=60)),  # within 60 minutes
        Delivery(nine_local, nine_local + timedelta(minutes=61)),  # too late
        Delivery(nine_pm_local, None),
        Delivery(NOW - timedelta(minutes=30), None),  # not settled yet: not counted
        Delivery(NOW - timedelta(days=30), NOW - timedelta(days=30)),  # outside 28 days
    ]
    found = features.compute([], NOW, CONFIG, Records(user_tz=ZONE, deliveries=tuple(deliveries)))
    (rec,) = only(found, FeatureKey.NOTIFICATION_RECEPTIVENESS)
    assert rec.value["delivered"] == 4
    assert rec.value["responded_within_60_min"] == 2
    assert rec.value["response_share"] == 0.5
    assert (rec.value["delivered_h09"], rec.value["responded_h09"]) == (3, 2)
    assert (rec.value["delivered_h21"], rec.value["responded_h21"]) == (1, 0)
    assert sum(int(rec.value[f"delivered_h{h:02d}"] or 0) for h in range(0, 24, 3)) == 4
    neutral(rec)


# --- open_commitments ------------------------------------------------------------------------


def test_open_commitments_count_age_and_past_due() -> None:
    commitments = (
        OpenCommitment(NOW - timedelta(days=10), NOW - timedelta(days=1)),  # past due
        OpenCommitment(NOW - timedelta(days=4), NOW + timedelta(days=3)),
        OpenCommitment(NOW - timedelta(days=2), None),
    )
    found = features.compute([], NOW, CONFIG, Records(commitments=commitments))
    (open_,) = only(found, FeatureKey.OPEN_COMMITMENTS)
    assert open_.value == {"open": 3, "median_age_days": 4.0, "past_due": 1}
    assert open_.window_start == NOW - timedelta(days=10)
    neutral(open_)


def test_a_commitment_made_just_now_still_has_a_window() -> None:
    found = features.compute([], NOW, CONFIG, Records(commitments=(OpenCommitment(NOW, None),)))
    (open_,) = only(found, FeatureKey.OPEN_COMMITMENTS)
    assert open_.window_start < open_.window_end


# --- checkpoint_progress ---------------------------------------------------------------------


def test_checkpoint_progress_per_goal_over_checkpoints_due_so_far() -> None:
    day = NOW - timedelta(days=7)
    checkpoints = (
        Checkpoint(GOAL, day, "met"),
        Checkpoint(GOAL, day + timedelta(days=1), "partially_met"),
        Checkpoint(GOAL, day + timedelta(days=2), "missed"),
        Checkpoint(GOAL, day + timedelta(days=3), "met"),
        Checkpoint(GOAL, day + timedelta(days=4), "not_applicable"),  # not counted
        Checkpoint(GOAL, NOW + timedelta(days=2), "pending"),  # not due yet
        Checkpoint(OTHER_GOAL, day, "pending"),  # due, not answered
    )
    found = only(
        features.compute([], NOW, CONFIG, Records(checkpoints=checkpoints)),
        FeatureKey.CHECKPOINT_PROGRESS,
    )
    by_goal = {f.subject.id: f for f in found if f.subject}
    assert by_goal[GOAL].value == {
        "due": 4,
        "met": 2,
        "partially_met": 1,
        "missed": 1,
        "met_share": 0.5,
    }
    assert by_goal[OTHER_GOAL].value["met_share"] == 0.0
    for f in found:
        neutral(f)


# --- every key ---------------------------------------------------------------------------------


def _everything() -> tuple[list[Activity], Records]:
    day = NOW - timedelta(days=3)
    events = [
        act(day - timedelta(days=20), goal=GOAL),
        act(day - timedelta(days=10), goal=GOAL, task=TASK),
        act(day, ActivityType.TASK_COMPLETED, goal=GOAL, task=TASK, lead_s=86400),
        reported(day, 50, 60),
        act(day, ActivityType.APP_FORMAT_PREFERENCE_STATED, format="short summary"),
        act(day, ActivityType.CALENDAR_EVENT_ELAPSED, duration=(DurationKind.SCHEDULED, 1800)),
    ]
    records = Records(
        user_tz=ZONE,
        suggestions=(ShownSuggestion(day, "accepted"),),
        deliveries=(Delivery(day, day + timedelta(minutes=5)),),
        commitments=(OpenCommitment(day, None),),
        checkpoints=(Checkpoint(GOAL, day, "met"),),
    )
    return events, records


def test_every_feature_key_is_computed() -> None:
    events, records = _everything()
    found = features.compute(events, NOW, CONFIG, records)
    assert {f.key for f in found} == set(FeatureKey)
    assert set(features.DURATION_KIND) == set(FeatureKey)
    for f in found:
        neutral(f)


def test_the_features_do_not_depend_on_the_order_of_their_inputs() -> None:
    events, records = _everything()
    first = features.compute(events, NOW, CONFIG, records)
    shuffled = list(events)
    random.Random(3).shuffle(shuffled)  # noqa: S311 (test order, not security)
    again = features.compute(shuffled, NOW, CONFIG, records)
    assert [(f.key, f.subject, f.value) for f in first] == [
        (f.key, f.subject, f.value) for f in again
    ]


def test_nothing_without_support() -> None:
    assert features.compute([], NOW, CONFIG, Records()) == []
