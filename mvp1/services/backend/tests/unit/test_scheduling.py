"""Scheduled jobs (MVP3 M3-01): local times across DST, the configuration and the registry.

The DST cases follow TC-OTH-03's pattern: two users in two zones, events across a change,
stored in UTC and fired at each user's local wall-clock time.
"""

from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
import yaml

from autonoetic.scheduling.config import (
    DEFAULT_PATH,
    SchedulingConfigError,
    load_config,
    parse_config,
)
from autonoetic.scheduling.handlers import default_registry
from autonoetic.scheduling.recurrence import Recurrence, next_run
from autonoetic.scheduling.registry import JobRegistry

NEW_YORK = "America/New_York"  # DST: 2026-03-08 02:00 → 03:00; 2026-11-01 02:00 → 01:00
LONDON = "Europe/London"  # DST: 2026-03-29 01:00 → 02:00; 2026-10-25 02:00 → 01:00
KARACHI = "Asia/Karachi"  # no DST, UTC+5


def utc(*parts: int) -> datetime:
    return datetime(*parts, tzinfo=UTC)


def runs(rule: Recurrence, zone: str, start: datetime, count: int) -> list[datetime]:
    out, after, previous = [], start, None
    for _ in range(count):
        previous = next_run(rule, after=after, time_zone=zone, previous=previous)
        out.append(previous)
        after = previous
    return out


# --- Daily and weekly local times across DST -----------------------------------------------------


def test_a_daily_job_fires_at_local_time_on_both_sides_of_spring_forward() -> None:
    fired = runs(Recurrence.daily(time(8, 0)), NEW_YORK, utc(2026, 3, 6, 14), 4)
    # 08:00 EST is 13:00 UTC; from 8 March 08:00 EDT is 12:00 UTC.
    assert fired == [
        utc(2026, 3, 7, 13),
        utc(2026, 3, 8, 12),
        utc(2026, 3, 9, 12),
        utc(2026, 3, 10, 12),
    ]


def test_a_daily_job_fires_at_local_time_on_both_sides_of_fall_back() -> None:
    fired = runs(Recurrence.daily(time(8, 0)), LONDON, utc(2026, 10, 23, 12), 3)
    # 08:00 BST is 07:00 UTC; from 25 October 08:00 GMT is 08:00 UTC.
    assert fired == [utc(2026, 10, 24, 7), utc(2026, 10, 25, 8), utc(2026, 10, 26, 8)]


def test_two_users_in_two_zones_keep_their_own_local_times() -> None:
    rule = Recurrence.daily(time(8, 0))
    ny = runs(rule, NEW_YORK, utc(2026, 3, 7, 14), 2)
    khi = runs(rule, KARACHI, utc(2026, 3, 7, 14), 2)
    assert ny == [utc(2026, 3, 8, 12), utc(2026, 3, 9, 12)]
    assert khi == [utc(2026, 3, 8, 3), utc(2026, 3, 9, 3)]  # no DST: the UTC time never moves


def test_the_weekly_window_is_sunday_18_00_local_across_dst() -> None:
    rule = Recurrence.weekly(7, time(18, 0))
    fired = runs(rule, NEW_YORK, utc(2026, 3, 1, 0), 3)
    assert fired == [utc(2026, 3, 1, 23), utc(2026, 3, 8, 22), utc(2026, 3, 15, 22)]
    assert {f.astimezone(ZoneInfo(NEW_YORK)).isoweekday() for f in fired} == {7}


def test_a_time_in_the_spring_forward_gap_fires_once_just_after_the_gap() -> None:
    # 02:30 does not exist on 8 March in New York: it fires at 03:30 EDT (07:30 UTC), once.
    fired = runs(Recurrence.daily(time(2, 30)), NEW_YORK, utc(2026, 3, 7, 12), 3)
    assert fired == [utc(2026, 3, 8, 7, 30), utc(2026, 3, 9, 6, 30), utc(2026, 3, 10, 6, 30)]


def test_a_time_that_happens_twice_at_fall_back_fires_once() -> None:
    # 01:30 happens twice on 1 November in New York (EDT, then EST): it fires the first time.
    fired = runs(Recurrence.daily(time(1, 30)), NEW_YORK, utc(2026, 10, 31, 12), 3)
    assert fired == [utc(2026, 11, 1, 5, 30), utc(2026, 11, 2, 6, 30), utc(2026, 11, 3, 6, 30)]


def test_the_next_run_is_strictly_after_the_time_given() -> None:
    rule = Recurrence.daily(time(8, 0))
    at_eight = utc(2026, 1, 5, 3)  # 08:00 in Karachi
    assert next_run(rule, after=at_eight, time_zone=KARACHI) == utc(2026, 1, 6, 3)
    assert next_run(rule, after=at_eight - timedelta(seconds=1), time_zone=KARACHI) == at_eight


def test_an_unknown_zone_falls_back_to_utc() -> None:
    rule = Recurrence.daily(time(8, 0))
    assert next_run(rule, after=utc(2026, 1, 5, 0), time_zone="Mars/Olympus") == utc(2026, 1, 5, 8)


@pytest.mark.parametrize("zone", [NEW_YORK, LONDON, KARACHI, "Australia/Lord_Howe", "UTC"])
def test_every_daily_run_is_at_the_local_time_for_a_year(zone: str) -> None:
    fired = runs(Recurrence.daily(time(9, 15)), zone, utc(2026, 1, 1), 366)
    local = [f.astimezone(ZoneInfo(zone)) for f in fired]
    assert all((t.hour, t.minute) == (9, 15) for t in local)
    assert len({t.date() for t in local}) == 366  # one a day, none skipped or doubled


# --- Interval jobs -----------------------------------------------------------------------------


def test_an_interval_job_runs_once_on_catch_up_and_keeps_its_slots() -> None:
    rule = Recurrence.every(timedelta(hours=1))
    previous = utc(2026, 1, 5, 9)
    # The scheduler was down from 09:00 to 12:20: one run now, the next at 13:00.
    assert next_run(rule, after=utc(2026, 1, 5, 12, 20), time_zone=KARACHI, previous=previous) == (
        utc(2026, 1, 5, 13)
    )
    assert next_run(rule, after=utc(2026, 1, 5, 9), time_zone=KARACHI) == utc(2026, 1, 5, 10)


def test_recurrence_rules_are_checked() -> None:
    with pytest.raises(ValueError):
        Recurrence.weekly(8, time(9))
    with pytest.raises(ValueError):
        Recurrence.every(timedelta(seconds=30))
    with pytest.raises(ValueError):
        Recurrence("daily")
    with pytest.raises(ValueError):
        next_run(Recurrence.daily(time(9)), after=datetime(2026, 1, 1), time_zone="UTC")  # noqa: DTZ001 - the naive time is the case


# --- Configuration -----------------------------------------------------------------------------


def test_the_configuration_file_is_yaml_and_reads_the_same_without_a_yaml_library() -> None:
    raw = Path(DEFAULT_PATH).read_text(encoding="utf-8")
    data = yaml.safe_load(raw)
    config = parse_config(raw)
    assert config.version == data["config_version"] == "scheduling-v1"
    assert set(config.kinds) == set(data["kinds"])


def test_the_configuration_has_the_schedules_m3_01_lists() -> None:
    config = load_config()
    assert config.claim_interval == timedelta(seconds=60)  # REQ-4.16-04
    assert set(config.kinds) == {
        "weekly_planning",
        "daily_check",
        "nightly_features",
        "notification_reconcile",
        "notification_delivery",
        "daily_briefing",
        "github_reconcile",
        "need_detection",
        "job_runs_prune",
        "goal_checkins",
        "goal_drift",
        "snooze_reentry",
        "behaviour_refresh",
        "plan_upkeep",
        "email_digest",
        "connection_expiry",
    }
    weekly = config.spec("weekly_planning").recurrence
    assert (weekly.kind, weekly.weekday, weekly.local_time) == ("weekly", 7, time(18, 0))
    assert config.spec("daily_briefing").recurrence.local_time == time(8, 0)
    assert config.spec("daily_check").enabled is False  # "optional"
    assert config.spec("notification_reconcile").recurrence.interval == timedelta(hours=1)
    assert config.spec("github_reconcile").per == "source"
    assert config.spec("need_detection").recurrence.interval == timedelta(hours=1)  # M3-10
    assert config.spec("snooze_reentry").recurrence.interval == timedelta(hours=1)  # M3-12
    assert config.spec("behaviour_refresh").recurrence.interval == timedelta(hours=1)  # M3-07
    assert config.spec("plan_upkeep").recurrence.interval == timedelta(hours=1)  # M3-08
    assert config.spec("goal_drift").recurrence.interval == timedelta(hours=1)  # M3-09
    assert config.spec("email_digest").recurrence.local_time == time(18, 0)  # M3-14
    assert config.spec("connection_expiry").recurrence.interval == timedelta(hours=1)  # R3
    assert config.spec("job_runs_prune").params == {"keep_days": 30}
    assert {s.kind for s in config.per_user()} == set(config.kinds) - {"github_reconcile"}


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (('"claim_interval_s": 60', '"claim_interval_s": 120'), "claim_interval_s"),
        (('"weekday": 7', '"weekday": 0'), "weekday"),
        (('"local_time": "18:00"', '"local_time": "6pm"'), "local_time"),
        (('"per": "source"', '"per": "team"'), "per"),
        (('"owner": "M3-08"', '"owner": ""'), "owner"),
    ],
)
def test_a_bad_value_is_refused(change: tuple[str, str], message: str) -> None:
    raw = Path(DEFAULT_PATH).read_text(encoding="utf-8").replace(*change, 1)
    with pytest.raises(SchedulingConfigError, match=message):
        parse_config(raw)


# --- Registry ----------------------------------------------------------------------------------


def test_the_default_registry_has_the_handlers_built_so_far() -> None:
    assert default_registry().kinds() == frozenset(
        {
            "job_runs_prune",
            "need_detection",
            "goal_checkins",
            "goal_drift",
            "snooze_reentry",
            "nightly_features",
            "behaviour_refresh",
            "weekly_planning",
            "daily_check",
            "plan_upkeep",
            "notification_delivery",
            "notification_reconcile",
            "github_reconcile",
            "daily_briefing",
            "email_digest",
            "connection_expiry",
        }
    )


def test_a_kind_has_one_handler() -> None:
    registry = JobRegistry()
    registry.register("daily_briefing", lambda ctx: None)
    with pytest.raises(ValueError, match="already registered"):
        registry.register("daily_briefing", lambda ctx: None)
    assert registry.handler("weekly_planning") is None
