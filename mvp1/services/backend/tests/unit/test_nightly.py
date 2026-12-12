"""Nightly reconciliation without a database (MVP2 3): the schedule, the drift metric and the
scheduler's configuration. Runs against PostgreSQL and Chroma are in
``tests/integration/test_reconciliation.py``."""

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest

from autonoetic.config import Settings
from autonoetic.projection.nightly import DRIFT_ALERT, NightlySchedule
from autonoetic.projection.reconcile import ReconcileResult, drift_ratio
from autonoetic.workers.runtime import nightly_schedule_from


class Directory:
    def __init__(self, users: list[UUID]) -> None:
        self.users = users
        self.calls = 0

    def user_ids(self) -> list[UUID]:
        self.calls += 1
        return list(self.users)


def test_drift_is_the_share_of_ids_that_disagreed() -> None:
    assert drift_ratio(0, 0, 0, 0) == 0.0  # nothing in either store
    assert drift_ratio(200, 0, 0, 0) == 0.0
    assert drift_ratio(200, 1, 0, 0) == pytest.approx(0.005)  # at the alert line, not above
    assert drift_ratio(200, 1, 1, 0) > DRIFT_ALERT
    assert drift_ratio(0, 0, 0, 7) == 1.0  # only orphans: everything disagreed
    assert drift_ratio(10, 10, 0, 10) == 1.0  # bounded by 1
    assert ReconcileResult(100, 1, 1, 2, 4).drift == pytest.approx(4 / 102)
    assert ReconcileResult(100, 0, 0, 0, 0).deleted_orphans == 0


def test_the_schedule_sends_once_per_utc_day_from_its_hour() -> None:
    users = [uuid4(), uuid4()]
    sent: list[UUID] = []
    schedule = NightlySchedule(Directory(users), sent.append, hour_utc=2)
    day = datetime(2026, 12, 10, 1, 59, tzinfo=UTC)
    assert schedule.tick(day) == 0
    assert schedule.tick(day + timedelta(minutes=1)) == 2
    assert schedule.tick(day + timedelta(hours=20)) == 0
    assert schedule.tick(day + timedelta(days=1, minutes=1)) == 2
    assert sent == users + users


def test_a_scheduler_started_after_the_hour_runs_that_night_at_once() -> None:
    sent: list[UUID] = []
    schedule = NightlySchedule(Directory([uuid4()]), sent.append, hour_utc=2)
    assert schedule.tick(datetime(2026, 12, 10, 14, 0, tzinfo=UTC)) == 1


def test_the_hour_is_utc_whatever_the_clock_zone() -> None:
    from zoneinfo import ZoneInfo

    schedule = NightlySchedule(Directory([uuid4()]), lambda _: None, hour_utc=2)
    karachi = ZoneInfo("Asia/Karachi")  # UTC+5: 06:59 there is 01:59 UTC
    assert not schedule.due(datetime(2026, 12, 10, 6, 59, tzinfo=karachi))
    assert schedule.due(datetime(2026, 12, 10, 7, 0, tzinfo=karachi))


def test_a_failed_listing_is_retried_on_the_next_round() -> None:
    class Down:
        def user_ids(self) -> list[UUID]:
            raise ConnectionError("database restarting")

    schedule = NightlySchedule(Down(), lambda _: None, hour_utc=2)
    now = datetime(2026, 12, 10, 3, 0, tzinfo=UTC)
    with pytest.raises(ConnectionError):
        schedule.tick(now)
    assert schedule.due(now)  # not marked as done


def test_without_a_directory_login_nightly_reconciliation_is_off() -> None:
    assert nightly_schedule_from(Settings(reconcile_directory_url=None)) is None
    schedule = nightly_schedule_from(
        Settings(
            reconcile_directory_url="postgresql+psycopg://u:p@localhost:1/x",
            reconcile_nightly_hour_utc=4,
        )
    )
    assert schedule is not None and schedule.hour_utc == 4
