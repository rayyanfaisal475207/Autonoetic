"""Injected clock.

Domain code must ask a ``Clock`` for the current time instead of calling ``datetime.now()``
(enforced by ruff rule TID251). Production uses ``SystemClock``; tests and the evaluation
harness use ``SimulatedClock`` so world timelines replay deterministically.
"""

from datetime import UTC, datetime, timedelta
from typing import Protocol


class Clock(Protocol):
    def now(self) -> datetime:
        """Return the current time as a timezone-aware UTC datetime."""
        ...


class SystemClock:
    """Wall-clock time in UTC."""

    def now(self) -> datetime:
        return datetime.now(UTC)


class SimulatedClock:
    """Manually controlled time for tests and timeline replay. Time never moves backwards."""

    def __init__(self, start: datetime) -> None:
        self._now = _require_aware(start)

    def now(self) -> datetime:
        return self._now

    def advance(self, delta: timedelta) -> datetime:
        if delta < timedelta(0):
            raise ValueError("SimulatedClock cannot move backwards")
        self._now += delta
        return self._now

    def set(self, moment: datetime) -> datetime:
        moment = _require_aware(moment)
        if moment < self._now:
            raise ValueError("SimulatedClock cannot move backwards")
        self._now = moment
        return self._now


def _require_aware(moment: datetime) -> datetime:
    if moment.tzinfo is None or moment.utcoffset() is None:
        raise ValueError("Clock times must be timezone-aware")
    return moment.astimezone(UTC)


system_clock: Clock = SystemClock()
