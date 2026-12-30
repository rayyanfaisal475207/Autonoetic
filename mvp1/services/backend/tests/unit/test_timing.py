"""Timing Engine v1 (MVP3 M3-12): TC-4.15-06, the quiet-hours rule across DST changes, and the
configuration.

Times: Asia/Karachi (UTC+5, no DST) unless a test says otherwise; quiet hours 22:00 to 07:00.
"""

import random
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
import yaml
from autonoetic_contracts.notifications import NotificationMode
from autonoetic_contracts.proactive import TimingDecision, TimingKind

from autonoetic.timing.config import (
    DEFAULT_PATH,
    TimingConfig,
    TimingConfigError,
    load_config,
    parse_config,
)
from autonoetic.timing.engine import (
    BUDGET_EXHAUSTED,
    BUSY_EVENT,
    CHECK_IN,
    CHECK_IN_ONLY,
    CRITICAL_OVERRIDE,
    EXPIRED,
    LEAD_TIME,
    MODE_OFF,
    NO_ALLOWED_SLOT,
    POOR_TIMING_DELAYED,
    PREVIOUS_EVENING,
    QUIET_HOURS,
    RECEPTIVE_WINDOW,
    SUGGEST_NOW,
    TimingContext,
    TimingItem,
    decide,
    interrupts_at,
    suppressed,
)
from autonoetic.timing.windows import Busy, QuietHours, local_instant

KARACHI = "Asia/Karachi"
CONFIG = load_config()


def at(day: int, hour: int, minute: int = 0, zone: str = KARACHI) -> datetime:
    """A local time on a January 2026 day, as UTC."""
    return local_instant(date(2026, 1, day), time(hour, minute), ZoneInfo(zone))


QUIET = QuietHours(time(22, 0), time(7, 0), ZoneInfo(KARACHI))


def item(due: datetime, **kw: object) -> TimingItem:
    values: dict[str, object] = {
        "candidate_id": uuid4(),
        "need_type": "deadline_at_risk",
        "due_at": due,
        "p_score": 0.7,  # the normal band
        "urgency": 0.5,
        "impact": 0.6,
    }
    values.update(kw)
    return TimingItem(**values)  # type: ignore[arg-type]


def ctx(now: datetime, **kw: object) -> TimingContext:
    values: dict[str, object] = {
        "now": now,
        "timezone": KARACHI,
        "mode": NotificationMode.BALANCED,
        "quiet": QUIET,
    }
    values.update(kw)
    return TimingContext(**values)  # type: ignore[arg-type]


def run(i: TimingItem, c: TimingContext, config: TimingConfig = CONFIG) -> TimingDecision:
    d = decide(i, c, config)
    # Every decision is a valid contract (the kind's field, the confidence product, t_latest).
    assert TimingDecision.model_validate(d.model_dump()) == d
    return d


# --- TC-4.15-06: quiet hours, mode Off, a busy event and a changed goal ----------------------


def test_an_allowed_moment_delivers_now_with_its_timing_confidence() -> None:
    d = run(item(at(8, 17)), ctx(at(5, 14)))
    assert (d.kind, d.reason_codes) == (TimingKind.DELIVER_NOW, ["ALLOWED_NOW"])
    # window_fit (allowed hours) × prior (unknown) × (1 − no conflict)
    assert d.components.window_fit == 0.6 and d.components.receptiveness_prior == 0.5
    assert d.timing_confidence == pytest.approx(0.3)
    assert d.latest_useful_at == at(8, 17) and not d.receptiveness_applied
    assert d.config_version == CONFIG.version


def test_mode_off_never_interrupts() -> None:
    d = run(item(at(8, 17)), ctx(at(5, 14), mode=NotificationMode.OFF))
    assert (d.kind, d.reason_codes) == (TimingKind.IN_APP_ONLY, [MODE_OFF])


def test_quiet_hours_reschedule_to_their_end() -> None:
    d = run(item(at(8, 17)), ctx(at(5, 23)))
    assert d.kind is TimingKind.SCHEDULE_AT and d.scheduled_for == at(6, 7)
    assert QUIET_HOURS in d.reason_codes and interrupts_at(d) == at(6, 7)


def test_quiet_hours_convert_to_a_feed_item_when_their_end_is_too_late() -> None:
    d = run(item(at(6, 6)), ctx(at(5, 23)))  # useful only until 06:00, inside quiet hours
    assert d.kind is TimingKind.IN_APP_ONLY
    assert d.reason_codes == [QUIET_HOURS, NO_ALLOWED_SLOT]


def test_a_critical_item_interrupts_quiet_hours_only_when_the_user_opted_in() -> None:
    critical = item(at(6, 6), p_score=0.9, urgency=0.9, impact=0.8)
    opted_in = run(critical, ctx(at(5, 23), critical_opt_in=True))
    assert opted_in.kind is TimingKind.DELIVER_NOW and CRITICAL_OVERRIDE in opted_in.reason_codes
    assert opted_in.components.window_fit == 0.3  # inside quiet hours
    not_opted = run(critical, ctx(at(5, 23)))  # without the opt-in it is only "high"
    assert not_opted.kind is TimingKind.IN_APP_ONLY and QUIET_HOURS in not_opted.reason_codes


def test_a_busy_event_defers_to_its_end_and_clear_of_it() -> None:
    meeting = Busy.of([(at(5, 13, 30), at(5, 15))])
    d = run(item(at(8, 17)), ctx(at(5, 14), busy=meeting))
    # The end of the event is next to it (penalty 0.5, confidence 0.15 < 0.2): moved clear.
    assert d.kind is TimingKind.SCHEDULE_AT and d.scheduled_for == at(5, 15, 15)
    assert d.reason_codes == [BUSY_EVENT, POOR_TIMING_DELAYED]
    assert d.components.conflict_penalty == 0.0


def test_a_critical_item_interrupts_a_busy_event() -> None:
    meeting = Busy.of([(at(5, 13, 30), at(5, 15))])
    critical = item(at(5, 20), p_score=0.9, urgency=0.9, impact=0.8)
    d = run(critical, ctx(at(5, 14), busy=meeting, critical_opt_in=True))
    assert d.kind is TimingKind.DELIVER_NOW and CRITICAL_OVERRIDE in d.reason_codes
    assert d.components.conflict_penalty == 0.5


def test_a_changed_goal_gives_a_check_in_only() -> None:
    """REQ-4.15-11: changed, abandoned or past-deadline goals produce only check-ins."""
    nudge = run(item(at(8, 17), check_in_only=True), ctx(at(5, 14)))
    assert nudge.kind is TimingKind.SUPPRESS and nudge.suppress_reason == CHECK_IN_ONLY
    check_in = run(item(at(8, 17), need_type="goal_stalled", check_in_only=True), ctx(at(5, 14)))
    assert check_in.kind is TimingKind.IN_APP_ONLY and CHECK_IN in check_in.reason_codes


# --- the rest of the rule order ----------------------------------------------------------------


def test_past_the_latest_useful_time_is_suppressed() -> None:
    brief = item(at(5, 14, 20), need_type="meeting_prep_due")  # t_latest = start − 30 min
    d = run(brief, ctx(at(5, 14)))
    assert d.kind is TimingKind.SUPPRESS and d.suppress_reason == EXPIRED
    assert d.latest_useful_at == at(5, 13, 50)


def test_a_brief_is_scheduled_two_hours_ahead() -> None:
    d = run(item(at(6, 16), need_type="meeting_prep_due"), ctx(at(5, 14)))
    assert d.kind is TimingKind.SCHEDULE_AT and d.scheduled_for == at(6, 14)
    assert d.reason_codes == [LEAD_TIME]


def test_a_brief_whose_lead_falls_in_quiet_hours_comes_the_evening_before() -> None:
    d = run(item(at(6, 8), need_type="meeting_prep_due"), ctx(at(5, 15)))
    # T−2 h is 06:00, in quiet hours: the evening before, an hour before they start.
    assert d.kind is TimingKind.SCHEDULE_AT and d.scheduled_for == at(5, 21)
    assert d.reason_codes == [LEAD_TIME, QUIET_HOURS, PREVIOUS_EVENING]


def test_a_used_budget_bundles_or_stays_in_app() -> None:
    used = [at(5, 9), at(5, 10), at(5, 11)]  # Balanced: 3 a day
    d = run(item(at(8, 17)), ctx(at(5, 14), interruptions=used))
    assert d.kind is TimingKind.IN_APP_ONLY and d.reason_codes == [BUDGET_EXHAUSTED]
    digest = uuid4()
    bundled = run(item(at(8, 17)), ctx(at(5, 14), interruptions=used, digest_id=digest))
    assert bundled.kind is TimingKind.BUNDLE_INTO and bundled.digest_id == digest
    # Yesterday's interruptions do not count today; High allows 5.
    assert run(item(at(8, 17)), ctx(at(6, 14), interruptions=used)).kind is TimingKind.DELIVER_NOW
    high = ctx(at(5, 14), interruptions=used, mode=NotificationMode.HIGH)
    assert run(item(at(8, 17)), high).kind is TimingKind.DELIVER_NOW


@pytest.mark.parametrize(
    ("kw", "kind", "code"),
    [
        ({"p_score": 0.4}, TimingKind.SUPPRESS, "BELOW_INSIGHT_BAND"),
        ({"need_confidence": 0.3}, TimingKind.SUPPRESS, "WEAK_NEED"),
        ({"p_score": 0.55}, TimingKind.IN_APP_ONLY, "INSIGHT_BAND"),
        ({"need_confidence": 0.5}, TimingKind.IN_APP_ONLY, "UNCERTAIN_NEED"),
        ({"evidence_sufficient": False}, TimingKind.IN_APP_ONLY, "INSUFFICIENT_EVIDENCE"),
        ({"need_type": "goal_stalled"}, TimingKind.IN_APP_ONLY, "IN_APP_TYPE"),
        # Recorded only in MVP 3 (decision 2026-12-27): never delivered.
        ({"need_type": "catchup_due"}, TimingKind.SUPPRESS, "RECORDED_ONLY"),
    ],
)
def test_weak_needs_low_bands_and_in_app_channels(
    kw: dict[str, object], kind: TimingKind, code: str
) -> None:
    d = run(item(at(8, 17), **kw), ctx(at(5, 14)))
    assert d.kind is kind and code in d.reason_codes


def test_minimal_mode_is_in_app_only() -> None:
    d = run(item(at(8, 17)), ctx(at(5, 14), mode=NotificationMode.MINIMAL))
    assert d.kind is TimingKind.IN_APP_ONLY and d.reason_codes == ["MODE_MINIMAL"]


def test_suggest_now_bypasses_timing_but_never_interrupts() -> None:
    """REQ-4.15-14: shown in the app at once, in quiet hours and with the budget used; the
    gates (the budget gate included) ran before this stage."""
    used = [at(5, 20), at(5, 21), at(5, 21, 30)]
    d = run(item(at(6, 6), requested=True), ctx(at(5, 23), interruptions=used))
    assert (d.kind, d.reason_codes) == (TimingKind.IN_APP_ONLY, [SUGGEST_NOW])
    assert interrupts_at(d) is None


def test_the_receptiveness_hook_is_off_until_mvp4() -> None:
    class Hook:
        calls = 0

        def adjust(self, earliest: datetime, latest: datetime) -> tuple[datetime, float]:
            Hook.calls += 1
            return earliest + timedelta(hours=1), 0.8

    off = run(item(at(8, 17)), ctx(at(5, 14), receptiveness=Hook()))
    assert off.kind is TimingKind.DELIVER_NOW and Hook.calls == 0
    raw = Path(DEFAULT_PATH).read_text(encoding="utf-8")
    on = parse_config(raw.replace('"enabled": false', '"enabled": true', 1))
    moved = run(item(at(8, 17)), ctx(at(5, 14), receptiveness=Hook()), on)
    assert moved.kind is TimingKind.SCHEDULE_AT and moved.scheduled_for == at(5, 15)
    assert moved.receptiveness_applied and RECEPTIVE_WINDOW in moved.reason_codes
    assert moved.components.receptiveness_prior == 0.8


def test_a_stopped_candidate_still_has_its_timing_record() -> None:
    d = suppressed(item(at(8, 17)), ctx(at(5, 14)), CONFIG, "GATE_DUPLICATE")
    assert d.kind is TimingKind.SUPPRESS and d.suppress_reason == "GATE_DUPLICATE"


# --- quiet hours across DST changes --------------------------------------------------------------


def wall_quiet(moment: datetime, start: time, end: time, zone: str) -> bool:
    """Independent of the engine: is the local wall-clock time in [start, end)?"""
    wall = moment.astimezone(ZoneInfo(zone)).time()
    minutes = wall.hour * 60 + wall.minute
    s, e = start.hour * 60 + start.minute, end.hour * 60 + end.minute
    return s <= minutes < e if s < e else minutes >= s or minutes < e


def test_a_quiet_end_skipped_by_spring_forward_ends_at_the_jump() -> None:
    zone = "America/New_York"  # 2026-03-08 02:00 EST → 03:00 EDT
    quiet = QuietHours(time(22, 0), time(2, 30), ZoneInfo(zone))
    inside = datetime(2026, 3, 8, 6, 30, tzinfo=UTC)  # 01:30 EST
    assert quiet.contains(inside)
    assert quiet.end_after(inside) == datetime(2026, 3, 8, 7, 0, tzinfo=UTC)  # 03:00 EDT


def test_a_repeated_fall_back_hour_is_quiet_both_times() -> None:
    zone = "America/New_York"  # 2026-11-01 02:00 EDT → 01:00 EST
    quiet = QuietHours(time(22, 0), time(1, 30), ZoneInfo(zone))
    first = datetime(2026, 11, 1, 5, 10, tzinfo=UTC)  # 01:10 EDT
    second = datetime(2026, 11, 1, 6, 10, tzinfo=UTC)  # 01:10 EST
    assert quiet.contains(first) and quiet.contains(second)
    assert quiet.end_after(first) == datetime(2026, 11, 1, 5, 30, tzinfo=UTC)
    assert quiet.end_after(second) == datetime(2026, 11, 1, 6, 30, tzinfo=UTC)


ZONES = ["America/New_York", "Europe/London", "Australia/Sydney", "Asia/Karachi", "UTC"]
# Days around each zone's DST changes in 2026, and ordinary days.
DAYS = [
    date(2026, 3, 7), date(2026, 3, 8), date(2026, 3, 28), date(2026, 3, 29),
    date(2026, 4, 4), date(2026, 4, 5), date(2026, 10, 3), date(2026, 10, 4),
    date(2026, 10, 24), date(2026, 10, 25), date(2026, 10, 31), date(2026, 11, 1),
    date(2026, 6, 15),
]  # fmt: skip


def test_no_decision_lands_in_quiet_hours_unless_critical_and_opted_in() -> None:
    """The property, over random zones, DST-change days, quiet windows (some wrapping past
    midnight or ending inside a skipped hour), busy blocks, scores, types and opt-ins: a
    decision interrupts in quiet hours only when the item is critical and the user opted in."""
    rng = random.Random(20261226)  # noqa: S311 - a seeded test generator, not for secrets
    kinds: set[TimingKind] = set()
    for _ in range(3000):
        zone = rng.choice(ZONES)
        tz = ZoneInfo(zone)
        start = time(rng.randrange(24), rng.choice((0, 15, 30, 45)))
        end = time(rng.randrange(24), rng.choice((0, 15, 30, 45)))
        if start == end:
            continue
        day = rng.choice(DAYS)
        now = datetime.combine(day, time(0), tzinfo=tz).astimezone(UTC) + timedelta(
            minutes=rng.randrange(0, 48 * 60)
        )
        busy = []
        for _ in range(rng.randrange(4)):
            s = now + timedelta(minutes=rng.randrange(0, 36 * 60))
            busy.append((s, s + timedelta(minutes=rng.choice((30, 60, 120, 300)))))
        opt_in = rng.random() < 0.5
        critical = rng.random() < 0.3
        candidate = item(
            now + timedelta(minutes=rng.randrange(-60, 5 * 24 * 60)),
            need_type=rng.choice(["meeting_prep_due", "deadline_at_risk", "commitment_due"]),
            p_score=rng.choice((0.9, 0.85, 0.7, 0.66)) if not critical else 0.9,
            urgency=0.9 if critical else rng.random() * 0.8,
            impact=0.8 if critical else rng.random() * 0.7,
        )
        c = TimingContext(
            now=now,
            timezone=zone,
            mode=rng.choice([NotificationMode.BALANCED, NotificationMode.HIGH]),
            quiet=QuietHours(start, end, tz),
            critical_opt_in=opt_in,
            busy=Busy.of(busy),
            interruptions=[now - timedelta(hours=h) for h in range(rng.randrange(4))],
        )
        d = run(candidate, c)
        kinds.add(d.kind)
        moment = interrupts_at(d)
        if moment is not None and wall_quiet(moment, start, end, zone):
            assert critical and opt_in, (zone, start, end, now, d)
        if d.kind is TimingKind.SCHEDULE_AT:
            assert d.scheduled_for is not None
            assert now <= d.scheduled_for <= candidate.due_at
    assert kinds >= {
        TimingKind.DELIVER_NOW,
        TimingKind.SCHEDULE_AT,
        TimingKind.IN_APP_ONLY,
        TimingKind.SUPPRESS,
    }


# --- configuration -----------------------------------------------------------------------------


def test_the_configuration_file_is_yaml_and_reads_the_same_without_a_yaml_library() -> None:
    raw = Path(DEFAULT_PATH).read_text(encoding="utf-8")
    data = yaml.safe_load(raw)
    assert CONFIG.content == {"workflow": "timing", **data}
    assert CONFIG.name == "timing-v1" and CONFIG.version.startswith("timing-")
    assert not CONFIG.receptiveness_enabled  # MVP 4
    assert CONFIG.interruptions_per_day[NotificationMode.BALANCED] == 3  # REQ-4.16-02
    assert CONFIG.need("meeting_prep_due").lead == timedelta(hours=2)
    assert CONFIG.need("not_a_type").lead is None


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (('"suppress_below": 0.4', '"suppress_below": 0.7'), "suppress_below"),
        (('"normal": 0.65', '"normal": 0.4'), "bands"),
        (('"enabled": false', '"enabled": "no"'), "receptiveness.enabled"),
        (('"minimal": 0', '"minimal": 2'), "Off and Minimal"),
        (('"quiet_fallback": "previous_evening"', '"quiet_fallback": "x"'), "quiet_fallback"),
        (('"lead_min": 120', '"lead_min": 10'), "lead_min"),
    ],
)
def test_a_bad_value_is_refused(change: tuple[str, str], message: str) -> None:
    raw = Path(DEFAULT_PATH).read_text(encoding="utf-8").replace(*change, 1)
    with pytest.raises(TimingConfigError, match=message):
        parse_config(raw)


def test_profile_quiet_hours() -> None:
    assert QuietHours.from_profile({}, KARACHI) is None
    assert QuietHours.from_profile({"start": "07:00", "end": "07:00"}, KARACHI) is None
    assert QuietHours.from_profile({"start": "bad", "end": "07:00"}, KARACHI) is None
    q = QuietHours.from_profile({"start": "22:00", "end": "07:00"}, KARACHI)
    assert q == QUIET and q.start_before(at(6, 3)) == at(5, 22)
