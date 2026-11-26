"""Controllable clock: real time plus an offset that tests can move forward."""

from datetime import UTC, datetime, timedelta


class MockClock:
    def __init__(self, fixed: datetime | None = None) -> None:
        self._fixed = fixed
        self._offset = timedelta(0)

    def now(self) -> datetime:
        base = self._fixed if self._fixed is not None else datetime.now(UTC)
        return base + self._offset

    def advance(self, seconds: float) -> datetime:
        if seconds < 0:
            raise ValueError("the mock clock cannot move backwards")
        self._offset += timedelta(seconds=seconds)
        return self.now()
