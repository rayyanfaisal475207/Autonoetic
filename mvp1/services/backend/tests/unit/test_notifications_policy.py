"""Notification service v1's budgets as pure rules and its configuration (MVP3 M3-13;
REQ-4.16-02, -03, -07; SAFE-09; PERF-05). TC-4.16-02's rules, without a database."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from autonoetic_contracts.notifications import NotificationMode

from autonoetic.notifications import policy
from autonoetic.notifications.config import (
    DEFAULT_PATH,
    NotificationConfigError,
    load_config,
    parse_config,
)
from autonoetic.scheduling.config import load_config as scheduling_config
from autonoetic.timing.config import load_config as timing_config

CONFIG = load_config()
KARACHI = "Asia/Karachi"  # UTC+5
AT = datetime(2026, 1, 6, 5, 0, tzinfo=UTC)  # Tuesday 10:00 local
H = timedelta(hours=1)


def interrupted(topic: str, at: datetime, state: str | None = "s1") -> policy.Interruption:
    return policy.Interruption(topic, state, at)


def admit(
    history: list[policy.Interruption], *, topic: str = "t", state: str | None = "s1", **kw: str
) -> policy.Admission:
    return policy.admit(
        topic_key=topic,
        state_hash=state,
        at=AT,
        mode=kw.get("mode", "balanced"),
        timezone=kw.get("timezone", KARACHI),
        history=history,
        config=CONFIG,
    )


# --- the budgets of REQ-4.16-02 (P) -------------------------------------------------------------


@pytest.mark.parametrize(
    ("mode", "interruptions", "insights", "min_score"),
    [("off", 0, 0, 1.0), ("minimal", 0, 5, 0.65), ("balanced", 3, 10, 0.0), ("high", 5, 15, 0.0)],
)
def test_the_mode_budgets(mode: str, interruptions: int, insights: int, min_score: float) -> None:
    budget = CONFIG.budget(mode)
    assert (budget.interruptions_per_day, budget.insights_per_day, budget.min_score) == (
        interruptions,
        insights,
        min_score,
    )


def test_an_unknown_mode_reads_as_balanced() -> None:
    assert CONFIG.budget("bogus") == CONFIG.budget(NotificationMode.BALANCED)


def test_the_interruption_budgets_match_the_timing_engines() -> None:
    """One budget, two readers: the Timing Engine plans by it, delivery enforces it."""
    timing = timing_config().interruptions_per_day
    for mode in NotificationMode:
        assert CONFIG.budget(mode).interruptions_per_day == timing[mode], mode


def test_the_claim_interval_is_the_schedulers() -> None:
    assert CONFIG.claim_interval == scheduling_config().claim_interval == timedelta(seconds=60)
    assert CONFIG.latency_normal == timedelta(minutes=5)
    assert CONFIG.latency_critical == timedelta(minutes=1)
    # A delivery claimed within one interval of its time is within the critical target.
    assert CONFIG.claim_interval <= CONFIG.latency_critical


def test_receipt_and_archive_windows() -> None:
    assert CONFIG.unknown_after == timedelta(hours=24)
    assert CONFIG.archive_after == timedelta(days=14)
    assert CONFIG.same_topic == timedelta(hours=24)


# --- admit: may this delivery interrupt? --------------------------------------------------------


def test_the_fourth_interruption_of_a_balanced_day_is_a_feed_item() -> None:
    three = [interrupted(f"o{i}", AT - (i + 1) * H) for i in range(3)]
    assert admit(three[:2]) == policy.Admission(True)
    assert admit(three) == policy.Admission(False, (policy.INTERRUPTION_BUDGET,))
    # High allows five.
    assert admit(three, mode="high").interrupt
    five = [interrupted(f"o{i}", AT - (i + 1) * H) for i in range(5)]
    assert not admit(five, mode="high").interrupt


def test_the_budget_is_per_local_day() -> None:
    at = datetime(2026, 1, 5, 20, 0, tzinfo=UTC)  # Tuesday 01:00 in Karachi, Monday in UTC
    monday_night = [
        interrupted(f"m{i}", datetime(2026, 1, 5, 18, 10 * i, tzinfo=UTC)) for i in range(3)
    ]

    def at_(zone: str) -> bool:
        return policy.admit(
            topic_key="t",
            state_hash="s1",
            at=at,
            mode="balanced",
            timezone=zone,
            history=monday_night,
            config=CONFIG,
        ).interrupt

    assert at_(KARACHI)  # 23:00 to 23:20 on Monday, local: yesterday's budget
    assert not at_("UTC")  # the same day in UTC


def test_one_interruption_per_topic_in_24_hours_unless_the_state_changed() -> None:
    earlier = [interrupted("t", AT - 23 * H)]
    assert admit(earlier) == policy.Admission(False, (policy.SAME_TOPIC,))
    assert admit(earlier, state="s2") == policy.Admission(True, (policy.STATE_MATERIALLY_CHANGED,))
    # Unknown state on either side is no evidence of a material change.
    assert not admit(earlier, state=None).interrupt
    assert not admit([interrupted("t", AT - 23 * H, state=None)], state="s2").interrupt
    # After 24 hours the topic may interrupt again; another topic always may.
    assert admit([interrupted("t", AT - 24 * H)]).interrupt
    assert admit(earlier, topic="u").interrupt


def test_a_changed_state_still_counts_against_the_day() -> None:
    history = [interrupted("t", AT - H), interrupted("a", AT - 2 * H), interrupted("b", AT - 3 * H)]
    assert admit(history, state="s2") == policy.Admission(False, (policy.INTERRUPTION_BUDGET,))


@pytest.mark.parametrize("mode", ["off", "minimal"])
def test_off_and_minimal_never_interrupt(mode: str) -> None:
    assert admit([], mode=mode) == policy.Admission(False, (policy.MODE_IN_APP_ONLY,))


def test_later_interruptions_do_not_count() -> None:
    later = [interrupted(f"o{i}", AT + (i + 1) * H) for i in range(3)]
    assert admit(later).interrupt


# --- insights and Minimal's threshold ------------------------------------------------------------


@pytest.mark.parametrize(("mode", "cap"), [("balanced", 10), ("minimal", 5), ("high", 15)])
def test_the_insight_cap(mode: str, cap: int) -> None:
    assert policy.insight_allowed(mode, cap - 1, CONFIG)
    assert not policy.insight_allowed(mode, cap, CONFIG)  # the 11th in Balanced
    assert not policy.insight_allowed("off", 0, CONFIG)


def test_minimal_shows_only_p_at_least_0_65() -> None:
    assert not policy.score_allowed("minimal", 0.6499, CONFIG)
    assert policy.score_allowed("minimal", 0.65, CONFIG)
    assert policy.score_allowed("balanced", 0.1, CONFIG)
    assert not policy.score_allowed("off", 0.99, CONFIG)


# --- the configuration ---------------------------------------------------------------------------


def _raw(**changes: object) -> str:
    body = "\n".join(
        line
        for line in Path(DEFAULT_PATH).read_text(encoding="utf-8").splitlines()
        if not line.lstrip().startswith("#")
    )
    data = json.loads(body)
    for path, value in changes.items():
        node = data
        *parents, leaf = path.split("__")
        for p in parents:
            node = node[p]
        node[leaf] = value
    return json.dumps(data)


def test_the_shipped_config_parses_and_is_content_addressed() -> None:
    again = parse_config(_raw())
    assert again.version == CONFIG.version and CONFIG.version.startswith("notifications-")
    changed = parse_config(_raw(modes__high__insights_per_day=16))
    assert changed.version != CONFIG.version


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"modes__minimal__interruptions_per_day": 1}, "never interrupts"),
        ({"modes__off__interruptions_per_day": 2}, "never interrupts"),
        ({"modes__balanced__min_score": 1.5}, "outside"),
        ({"same_topic_h": 0}, "outside"),
        ({"receipts__archive_after_d": "14"}, "expected a number"),
    ],
)
def test_bad_values_are_refused(change: dict[str, object], message: str) -> None:
    with pytest.raises(NotificationConfigError, match=message):
        parse_config(_raw(**change))


def test_every_mode_must_be_configured() -> None:
    body = json.loads(_raw())
    del body["modes"]["high"]
    with pytest.raises(NotificationConfigError, match="modes"):
        parse_config(json.dumps(body))
