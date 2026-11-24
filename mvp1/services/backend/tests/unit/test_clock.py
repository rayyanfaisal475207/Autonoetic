from datetime import UTC, datetime, timedelta, timezone

import pytest

from autonoetic.clock import SimulatedClock, SystemClock

START = datetime(2026, 1, 5, 9, 0, tzinfo=UTC)


def test_system_clock_returns_aware_utc() -> None:
    now = SystemClock().now()
    assert now.tzinfo is not None
    assert now.utcoffset() == timedelta(0)


def test_simulated_clock_advances_and_sets() -> None:
    clock = SimulatedClock(START)
    assert clock.now() == START
    assert clock.advance(timedelta(hours=2)) == START + timedelta(hours=2)
    later = START + timedelta(days=1)
    assert clock.set(later) == later


def test_simulated_clock_normalizes_to_utc() -> None:
    karachi = timezone(timedelta(hours=5))
    clock = SimulatedClock(datetime(2026, 1, 5, 14, 0, tzinfo=karachi))
    assert clock.now() == START
    assert clock.now().utcoffset() == timedelta(0)


@pytest.mark.parametrize(
    "action",
    [
        lambda c: c.advance(timedelta(seconds=-1)),
        lambda c: c.set(START - timedelta(minutes=1)),
    ],
)
def test_simulated_clock_never_moves_backwards(action) -> None:  # type: ignore[no-untyped-def]
    clock = SimulatedClock(START)
    with pytest.raises(ValueError):
        action(clock)


def test_naive_datetimes_are_rejected() -> None:
    with pytest.raises(ValueError):
        SimulatedClock(datetime(2026, 1, 5, 9, 0))  # noqa: DTZ001 - deliberately naive
