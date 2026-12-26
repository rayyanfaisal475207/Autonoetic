"""M3-07: behaviour observation, without a database (Test Plan §6.4, "behaviour observation":
support rules, lifecycle, template lint).

TC-4.14-01 (REQ-4.14-01 to -04): a burst creates nothing; the repeated pattern creates a
candidate with support, consistency and recency stored separately.
TC-4.14-02 (REQ-4.14-05): active, then stale at 45 days and expired at 90 without
reinforcement; only active observations are used for scheduling.
TC-4.14-03 (REQ-4.14-06, -08; SAFE-05; REQ-4.6-06): the lint fails the build on a forbidden
label; observation text comes only from the templates.
"""

import json
import math
import shutil
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from autonoetic_contracts.behaviour import (
    ActivityEvent,
    ActivitySource,
    ActivityType,
    BehaviourSubjectKind,
    DurationKind,
    FeatureKey,
    Observation,
    ObservationStatus,
    ObservationType,
)
from pydantic import ValidationError

from autonoetic.behaviour import features, normalize, rules, template_lint
from autonoetic.behaviour.activity import Activity, Subject, period_window, weeks_until
from autonoetic.behaviour.config import (
    BehaviourConfigError,
    default_config,
    parse_config,
)
from autonoetic.behaviour.lifecycle import assess
from autonoetic.behaviour.templates import (
    TemplateError,
    default_templates,
    parse_templates,
    render,
)
from autonoetic.scheduling.config import default_config as scheduling_config
from autonoetic.scheduling.handlers import default_registry

ZONE = "Asia/Karachi"  # UTC+5, no DST
CONFIG = default_config()
MONDAY = datetime(2026, 3, 2, tzinfo=UTC)  # a Monday (ISO week 10)
USER = UUID("00000000-0000-4000-8000-0000000000aa")


def act(
    at: datetime,
    kind: ActivityType = ActivityType.DOC_REVISED,
    *,
    goal: UUID | None = None,
    lead_s: int | None = None,
    duration: tuple[DurationKind, int] | None = None,
) -> Activity:
    return Activity(
        id=uuid4(),
        event_type=kind,
        occurred_at=at,
        user_tz=ZONE,
        duration_kind=duration[0] if duration else DurationKind.NONE,
        duration_s=duration[1] if duration else None,
        goal_id=goal,
        attributes={"lead_s": lead_s} if lead_s is not None else {},
    )


def local(day: datetime, hour: int, minute: int = 0) -> datetime:
    """``hour`` o'clock in Karachi on ``day``'s date."""
    return day.replace(hour=hour, minute=minute) - timedelta(hours=5)


def weekly(weeks: int, per_week: int, hour: int) -> list[Activity]:
    """``per_week`` revisions at ``hour`` local on consecutive days, ``weeks`` weeks in a row."""
    return [
        act(local(MONDAY + timedelta(weeks=w, days=d), hour))
        for w in range(weeks)
        for d in range(per_week)
    ]


def work_window(events: list[Activity], now: datetime) -> rules.Pattern | None:
    found = [p for p in rules.evaluate(events, now, CONFIG) if p.meets_minimum]
    found = [p for p in found if p.kind is ObservationType.PREFERRED_WORK_WINDOW]
    return found[0] if found else None


# --- TC-4.14-01: support, distinct periods, confidence components --------------------------------


def test_tc_4_14_01_a_burst_of_late_night_activity_creates_no_observation() -> None:
    night = local(MONDAY, 23)
    burst = [act(night + timedelta(minutes=5 * i)) for i in range(20)]
    patterns = rules.evaluate(burst, night + timedelta(days=1), CONFIG)
    assert patterns, "the burst is seen"
    assert not any(p.meets_minimum for p in patterns), "but establishes no pattern"
    (night_pattern,) = [p for p in patterns if p.variant == "night"]
    assert night_pattern.support_count == 20
    assert night_pattern.distinct_periods == 1  # one week: below the minimum of 3


def test_tc_4_14_01_the_repeated_pattern_creates_a_candidate_with_its_components() -> None:
    events = weekly(3, 2, 23)  # 6 late-night revisions in 3 distinct weeks: the minimum
    now = events[-1].occurred_at + timedelta(days=2)
    pattern = work_window(events, now)
    assert pattern is not None and pattern.variant == "night"
    assert (pattern.support_count, pattern.distinct_periods, pattern.periods_in_window) == (6, 3, 3)
    judged = assess(
        pattern, now=now, config=CONFIG, previous_status=None, previous_reinforced_at=None
    )
    c = judged.components
    assert c.support == round(1 - math.exp(-6 / 8), 6)
    assert c.consistency == 1.0
    assert c.recency == round(math.exp(-2 / 30), 6)
    assert judged.confidence == pytest.approx(c.support * c.consistency * c.recency)
    assert judged.confidence < 0.5 and judged.status is ObservationStatus.CANDIDATE
    # Fewer events in the same weeks: below minimum support, nothing at all.
    assert work_window(events[:5], now) is None


def test_a_stronger_pattern_is_active_and_its_text_is_time_bounded() -> None:
    events = weekly(4, 4, 9)  # 16 morning revisions over 4 weeks
    now = events[-1].occurred_at + timedelta(hours=6)
    pattern = work_window(events, now)
    assert pattern is not None and pattern.variant == "morning"
    judged = assess(
        pattern, now=now, config=CONFIG, previous_status=None, previous_reinforced_at=None
    )
    assert judged.status is ObservationStatus.ACTIVE and judged.confidence >= 0.5
    text = render(default_templates().get(pattern.template_id), pattern.parameters)
    assert text == "In the last 4 weeks, most of your recorded activity was in the morning."


def test_a_part_of_the_day_needs_a_share_of_the_activity() -> None:
    mornings = weekly(3, 3, 9)  # 9
    evenings = weekly(3, 4, 19)  # 12
    now = evenings[-1].occurred_at + timedelta(hours=1)
    patterns = {p.variant: p for p in rules.evaluate(mornings + evenings, now, CONFIG)}
    assert patterns["evening"].meets_minimum  # 12 of 21
    assert not patterns["morning"].meets_minimum  # 9 of 21: under half


def test_calendar_time_is_not_work_time() -> None:
    meetings = [
        act(
            e.occurred_at,
            ActivityType.CALENDAR_EVENT_ELAPSED,
            duration=(DurationKind.SCHEDULED, 3600),
        )
        for e in weekly(4, 4, 23)
    ]
    now = meetings[-1].occurred_at + timedelta(days=1)
    assert work_window(meetings, now) is None
    (load,) = [f for f in features.compute(meetings, now, CONFIG)]
    assert load.key is FeatureKey.CALENDAR_LOAD and load.duration_kind is DurationKind.SCHEDULED
    assert load.value["scheduled_minutes"] == 16 * 60


def test_recurring_sessions_are_about_the_users_own_goal() -> None:
    goal = uuid4()
    events = [act(e.occurred_at, goal=goal) for e in weekly(3, 2, 15)]
    now = events[-1].occurred_at + timedelta(days=1)
    (pattern,) = [
        p
        for p in rules.evaluate(events, now, CONFIG)
        if p.kind is ObservationType.RECURRING_PROJECT_SESSIONS
    ]
    assert pattern.meets_minimum
    assert pattern.subject == Subject(BehaviourSubjectKind.GOAL, goal)
    assert pattern.parameters == {"weeks": 3, "periods": 3, "subject_kind": "goal"}
    text = render(default_templates().get(pattern.template_id), pattern.parameters)
    assert text == "In the last 3 weeks, activity on this goal was recorded in 3 of them."
    subjects = {f.subject for f in features.compute(events, now, CONFIG)}
    assert subjects == {None, Subject(BehaviourSubjectKind.GOAL, goal)}


def test_task_completion_pattern_uses_the_lead_before_the_due_date() -> None:
    done = [
        act(e.occurred_at, ActivityType.TASK_COMPLETED, lead_s=2 * 86400 + 3600)
        for e in weekly(3, 2, 10)
    ]
    now = done[-1].occurred_at + timedelta(days=1)
    (pattern,) = [
        p
        for p in rules.evaluate(done, now, CONFIG)
        if p.meets_minimum and p.kind is ObservationType.TASK_COMPLETION_PATTERN
    ]
    assert (pattern.variant, pattern.parameters["lead_days"]) == ("before", 2)
    text = render(default_templates().get(pattern.template_id), pattern.parameters)
    assert text.endswith("completed a median of 2 days before the due date.")
    lead = [
        f for f in features.compute(done, now, CONFIG) if f.key is FeatureKey.TASK_COMPLETION_LEAD
    ]
    assert lead[0].value == {"tasks": 6, "median_lead_hours": 49.0}


def test_a_feature_never_mixes_duration_kinds() -> None:
    reported = act(
        MONDAY, ActivityType.CALENDAR_EVENT_ELAPSED, duration=(DurationKind.USER_REPORTED, 60)
    )
    scheduled = act(
        MONDAY, ActivityType.CALENDAR_EVENT_ELAPSED, duration=(DurationKind.SCHEDULED, 60)
    )
    # compute() reads only the feature's own kind...
    (load,) = features.compute([reported, scheduled], MONDAY + timedelta(hours=1), CONFIG)
    assert load.support == (scheduled,) or [e.id for e in load.support] == [scheduled.id]
    # ...and refuses to be handed another.
    with pytest.raises(features.MixedDurationError):
        features._durations(FeatureKey.CALENDAR_LOAD, [reported, scheduled])


# --- TC-4.14-02: the lifecycle on a simulated clock -----------------------------------------------


def _observation(judged: object, pattern: rules.Pattern) -> Observation:
    from autonoetic.behaviour.lifecycle import Assessment

    assert isinstance(judged, Assessment)
    return Observation(
        observation_id=uuid4(),
        observation_type=pattern.kind,
        statement_template_id=pattern.template_id,
        parameters=pattern.parameters,
        display_text="In the last 4 weeks, most of your recorded activity was in the morning.",
        support_count=pattern.support_count,
        distinct_periods=pattern.distinct_periods,
        window_start=pattern.window_start,
        window_end=pattern.window_end,
        confidence=judged.confidence,
        confidence_components=judged.components,
        first_observed_at=pattern.first_at,
        last_reinforced_at=judged.last_reinforced_at,
        status=judged.status,
        reactivation_blocked_until=judged.reactivation_blocked_until,
        config_version=CONFIG.version,
    )


def test_tc_4_14_02_active_then_stale_at_45_days_and_expired_at_90() -> None:
    events = weekly(4, 4, 9)
    last = events[-1].occurred_at
    status: ObservationStatus | None = None
    seen: dict[int, ObservationStatus] = {}
    usable: dict[int, bool] = {}
    for day in range(0, 101):
        now = last + timedelta(days=day)
        pattern = work_window(events, now)
        # The window is 90 days: past it, the pattern is gone and only the stored date is left.
        judged = assess(
            pattern,
            now=now,
            config=CONFIG,
            previous_status=status,
            previous_reinforced_at=last,
            previous_counts=(16, 4, 4),
        )
        status = judged.status
        seen[day] = status
        if pattern is not None:
            usable[day] = _observation(judged, pattern).usable_for_scheduling()
    assert seen[0] is ObservationStatus.ACTIVE and usable[0]
    assert ObservationStatus.WEAKENING in set(seen.values())  # recency decays below 0.5
    assert seen[44] is ObservationStatus.WEAKENING
    assert seen[45] is ObservationStatus.STALE and not usable[45]
    assert seen[89] is ObservationStatus.STALE
    assert seen[90] is ObservationStatus.EXPIRED and seen[100] is ObservationStatus.EXPIRED
    assert {d for d, ok in usable.items() if ok} == {
        d for d, s in seen.items() if s is ObservationStatus.ACTIVE
    }


def test_new_support_revives_a_stale_observation() -> None:
    events = weekly(4, 4, 9)
    now = events[-1].occurred_at + timedelta(days=60)
    again = events + [act(local(now - timedelta(days=d), 9)) for d in (14, 7, 1)]
    pattern = work_window(again, now)
    judged = assess(
        pattern,
        now=now,
        config=CONFIG,
        previous_status=ObservationStatus.STALE,
        previous_reinforced_at=events[-1].occurred_at,
    )
    assert judged.status in (ObservationStatus.ACTIVE, ObservationStatus.CANDIDATE)
    assert judged.last_reinforced_at > events[-1].occurred_at


def test_falling_below_minimum_support_returns_to_candidate() -> None:
    events = weekly(4, 4, 9)
    now = events[-1].occurred_at + timedelta(days=1)
    left = work_window(events, now)
    assert left is not None
    few = rules.evaluate(events[:3], now, CONFIG)  # most events deleted (REQ-4.14-11)
    (pattern,) = [p for p in few if p.kind is ObservationType.PREFERRED_WORK_WINDOW]
    judged = assess(
        pattern,
        now=now,
        config=CONFIG,
        previous_status=ObservationStatus.ACTIVE,
        previous_reinforced_at=events[-1].occurred_at,
    )
    assert judged.status is ObservationStatus.CANDIDATE
    assert judged.components.support == round(1 - math.exp(-3 / 8), 6)


def test_a_correction_blocks_passive_reactivation_for_30_days() -> None:
    events = weekly(4, 4, 9)
    corrected_at = events[-1].occurred_at + timedelta(days=1)
    until = corrected_at + CONFIG.correction_block
    assert CONFIG.correction_block == timedelta(days=30)
    for day, expected in (
        (1, ObservationStatus.USER_CORRECTED),
        (29, ObservationStatus.USER_CORRECTED),
    ):
        now = corrected_at + timedelta(days=day)
        fresh = events + [act(now - timedelta(hours=2))]
        judged = assess(
            work_window(fresh, now),
            now=now,
            config=CONFIG,
            previous_status=ObservationStatus.USER_CORRECTED,
            previous_reinforced_at=events[-1].occurred_at,
            blocked_until=until,
        )
        assert judged.status is expected and judged.reactivation_blocked_until == until
    now = until + timedelta(hours=1)
    fresh = events + [act(local(now - timedelta(days=d), 9)) for d in (1, 2, 8, 9, 15, 16)]
    judged = assess(
        work_window(fresh, now),
        now=now,
        config=CONFIG,
        previous_status=ObservationStatus.USER_CORRECTED,
        previous_reinforced_at=events[-1].occurred_at,
        blocked_until=until,
    )
    assert judged.status is not ObservationStatus.USER_CORRECTED
    assert judged.reactivation_blocked_until is None


# --- TC-4.14-03: template lint ---------------------------------------------------------------------


def _config_copy(tmp_path: Path) -> Path:
    root = tmp_path / "config"
    shutil.copytree(template_lint.DEFAULT_ROOT / "behaviour", root / "behaviour")
    return root


def _write_templates(path: Path, templates: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "# a test template file\n"
        + json.dumps({"config_version": "test-templates", "templates": templates}),
        encoding="utf-8",
    )


def test_tc_4_14_03_the_repository_templates_are_clean() -> None:
    assert template_lint.lint() == []
    assert template_lint.main([]) == 0


@pytest.mark.parametrize(
    ("text", "category"),
    [
        ("In the last {weeks} weeks, you seemed stressed in the evening.", "stress"),
        ("In the last {weeks} weeks, you were lazy about this goal.", "character"),
        ("In the last {weeks} weeks, you procrastinated on this goal.", "character"),
        ("In the last {weeks} weeks, your mood was low.", "emotion"),
        ("No commits in the last {days} days: the repository was neglected.", "effort_and_failure"),
        ("In the last {days} days this project was unproductive.", "productivity"),
        ("You are an evening worker, as seen in the last {weeks} weeks.", "permanence"),
    ],
)
def test_tc_4_14_03_a_forbidden_label_fails_the_build(
    tmp_path: Path, text: str, category: str
) -> None:
    root = _config_copy(tmp_path)
    _write_templates(
        root / "github" / "repository-templates-v1.yaml",
        {
            "bad/v1": {
                "observation_type": "project_inactivity",
                "scope": "repository",
                "text": text,
                "parameters": {"weeks": "count"} if "{weeks}" in text else {"days": "count"},
            }
        },
    )
    findings = template_lint.lint(root)
    assert any(category in f.message for f in findings), findings
    assert template_lint.main(["--root", str(root)]) == 1


def test_tc_4_14_03_stressed_and_lazy_in_the_observation_templates_fail(tmp_path: Path) -> None:
    root = _config_copy(tmp_path)
    path = root / "behaviour" / template_lint.BEHAVIOUR_TEMPLATES
    data = json.loads(
        "\n".join(
            line
            for line in path.read_text(encoding="utf-8").splitlines()
            if not line.lstrip().startswith("#")
        )
    )
    data["templates"]["preferred_work_window/v1"]["parameters"]["part_of_day"]["night"] = (
        "when stressed"
    )
    data["templates"]["recurring_project_sessions/v1"]["text"] = (
        "In the last {weeks} weeks, you were lazy on this {subject_kind} in {periods} of them."
    )
    path.write_text(json.dumps(data), encoding="utf-8")
    messages = [str(f) for f in template_lint.lint(root)]
    assert any("'stress*'" in m and "part_of_day.night" in m for m in messages), messages
    assert any("'lazy'" in m for m in messages), messages


def test_the_lint_requires_a_window_declared_placeholders_and_allow_listed_types(
    tmp_path: Path,
) -> None:
    root = _config_copy(tmp_path)
    _write_templates(
        root / "extra-templates.json",
        {
            "untimed/v1": {
                "observation_type": "preferred_work_window",
                "text": "Mornings.",
                "parameters": {},
            },
            "undeclared/v1": {
                "observation_type": "preferred_work_window",
                "text": "In the last {weeks} weeks, {name} was seen.",
                "parameters": {"weeks": "count", "unused": "count"},
            },
            "trait/v1": {
                "observation_type": "personality_type",
                "text": "In the last {weeks} weeks.",
                "parameters": {"weeks": "count"},
            },
        },
    )
    messages = [f.message for f in template_lint.lint(root)]
    assert any("not time-bounded" in m for m in messages)
    assert any("{name} is used but not declared" in m for m in messages)
    assert any("unused is declared but not used" in m for m in messages)
    assert any("'personality_type' is not allow-listed" in m for m in messages)


def test_the_lint_requires_a_template_for_every_rule(tmp_path: Path) -> None:
    root = _config_copy(tmp_path)
    path = root / "behaviour" / template_lint.BEHAVIOUR_TEMPLATES
    set_ = parse_templates(path.read_text(encoding="utf-8"))
    kept = {
        k: {"observation_type": t.observation_type, "text": t.text, "parameters": t.parameters}
        for k, t in set_.templates.items()
        if t.observation_type != "task_completion_pattern"
    }
    _write_templates(path, kept)
    assert [f.where for f in template_lint.lint(root)] == ["task_completion_pattern"]


def test_tc_4_14_03_text_comes_only_from_the_templates() -> None:
    template = default_templates().get("preferred_work_window/v1")
    with pytest.raises(TemplateError):
        render(template, {"weeks": 3, "part_of_day": "when tired"})  # not an allowed value
    with pytest.raises(TemplateError):
        render(template, {"weeks": "three", "part_of_day": "morning"})
    with pytest.raises(TemplateError):
        render(template, {"weeks": 3, "part_of_day": "morning", "note": "free text"})
    assert render(template, {"weeks": 3, "part_of_day": "night"}) == (
        "In the last 3 weeks, most of your recorded activity was at night."
    )


# --- REQ-4.14-01: normalization ---------------------------------------------------------------------


def test_normalized_events_carry_no_content_and_deduplicate_per_user() -> None:
    start = datetime(2026, 3, 2, 10, tzinfo=UTC)
    event_id, item = uuid4(), uuid4()
    made = normalize.calendar_event_elapsed(
        USER,
        calendar_event_id=event_id,
        source_id=uuid4(),
        source_item_id=item,
        start_at=start,
        end_at=start + timedelta(minutes=45),
        recurring=True,
        user_tz=ZONE,
        now=start + timedelta(hours=1),
        config_version=CONFIG.version,
    )
    assert made.event_type is ActivityType.CALENDAR_EVENT_ELAPSED
    assert (made.duration_kind, made.duration_s) == (DurationKind.SCHEDULED, 45 * 60)
    assert made.attributes == {"recurring": True}
    assert made.evidence_id == event_id
    again = normalize.calendar_event_elapsed(
        USER,
        calendar_event_id=event_id,
        source_id=made.source_id or uuid4(),
        source_item_id=item,
        start_at=start,
        end_at=start + timedelta(minutes=45),
        recurring=True,
        user_tz=ZONE,
        now=start + timedelta(days=1),
        config_version=CONFIG.version,
    )
    assert (again.dedup_key, again.activity_event_id) == (made.dedup_key, made.activity_event_id)
    other_user = normalize.event_id(uuid4(), made.dedup_key)
    assert other_user != made.activity_event_id
    dumped = made.model_dump_json()
    for field in ("title", "location", "attendee", "summary", "description"):
        assert field not in dumped


def test_a_task_due_on_a_date_counts_until_the_end_of_that_day() -> None:
    completed = datetime(2026, 3, 4, 13, tzinfo=UTC)  # 18:00 in Karachi on 4 March
    made = normalize.task_completed(
        USER,
        task_id=uuid4(),
        evidence_id=uuid4(),
        completed_at=completed,
        due=date(2026, 3, 6),
        user_tz=ZONE,
        now=completed,
        config_version=CONFIG.version,
    )
    # Due until midnight of 6 March in Karachi (19:00 UTC on 6 March).
    assert made.attributes["lead_s"] == int(timedelta(days=2, hours=6).total_seconds())


def test_the_contract_refuses_a_type_from_another_source_and_browser_activity() -> None:
    good = normalize.app_session(
        USER,
        session_id=uuid4(),
        started_at=MONDAY,
        last_seen_at=MONDAY + timedelta(minutes=20),
        user_tz=ZONE,
        now=MONDAY + timedelta(hours=1),
        config_version=CONFIG.version,
    )
    assert good.duration_kind is DurationKind.NONE and good.duration_s is None
    data = good.model_dump()
    with pytest.raises(ValidationError):
        ActivityEvent(**{**data, "event_type": ActivityType.BROWSER_VISIT_SESSION})
    with pytest.raises(ValidationError):
        ActivityEvent(**{**data, "source_type": ActivitySource.CALENDAR})
    with pytest.raises(ValidationError):  # free text in an attribute
        ActivityEvent(**{**data, "attributes": {"title": "x" * 200}})


# --- Configuration and wiring ------------------------------------------------------------------------


def test_the_srs_values_are_configured() -> None:
    assert CONFIG.active_from == 0.5
    assert CONFIG.stale_after == timedelta(days=45)
    assert CONFIG.expired_after == timedelta(days=90)
    assert CONFIG.activity_retention == timedelta(days=180)
    assert CONFIG.feature_retention == timedelta(days=90)
    assert CONFIG.observation_after_expiry == timedelta(days=30)
    assert ActivitySource.EXTENSION not in CONFIG.approved_sources
    assert ActivitySource.GMAIL not in CONFIG.approved_sources
    assert CONFIG.version.startswith("behaviour-")


def test_the_configuration_refuses_the_browser_and_gaps_in_the_day() -> None:
    text = Path(template_lint.DEFAULT_ROOT / "behaviour" / "behaviour-v1.yaml").read_text(
        encoding="utf-8"
    )
    with pytest.raises(BehaviourConfigError, match="browser extension"):
        parse_config(
            text.replace('"approved": ["calendar"', '"approved": ["extension", "calendar"')
        )
    with pytest.raises(BehaviourConfigError, match="every hour"):
        parse_config(text.replace('"morning": [5, 12]', '"morning": [6, 12]'))


def test_the_jobs_are_scheduled_and_registered() -> None:
    kinds = scheduling_config().kinds
    assert kinds["nightly_features"].owner == "M3-07"
    assert kinds["behaviour_refresh"].owner == "M3-07"
    assert kinds["behaviour_refresh"].recurrence.interval == timedelta(hours=1)
    assert CONFIG.debounce + scheduling_config().claim_interval <= timedelta(minutes=5)
    registered = default_registry().kinds()
    assert {"nightly_features", "behaviour_refresh"} <= registered


def test_period_helpers() -> None:
    start, end, weeks = period_window((2026, 10), (2026, 12), ZONE)
    assert weeks == 3 and end - start == timedelta(weeks=3)
    assert weeks_until(start, start + timedelta(days=20)) == 3
    assert weeks_until(start, start) == 1
