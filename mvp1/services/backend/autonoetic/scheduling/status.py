"""The scheduler's health, for ``/readyz`` and the scheduler container's health check.

``scheduler_status(now)`` (migration 0038) returns aggregates only. The state is:

* ``ok``: a heartbeat within ``heartbeat_stale`` and no due job waiting ``lag_degraded``;
* ``lagging``: running, but a due job has waited longer than ``lag_degraded``;
* ``stale``: a scheduler's last heartbeat is older than ``heartbeat_stale`` (it died without
  stopping: a crash or a killed container), so nothing is claimed;
* ``not_running``: no heartbeat at all. A scheduler removes its row when it stops, so this is
  a profile without one (``foundation``) or a stack being restarted. Not degraded by itself,
  but due jobs waiting longer than ``lag_degraded`` make it ``lagging``.

``lagging`` and ``stale`` make ``/readyz`` report ``degraded``; jobs wait in PostgreSQL and run
when a scheduler is back.
"""

import argparse
import socket
import sys
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from autonoetic.clock import system_clock
from autonoetic.scheduling.config import SchedulingConfig, default_config


@dataclass(frozen=True)
class SchedulerStatus:
    state: str  # ok | lagging | stale | not_running
    instances: int
    last_beat_at: datetime | None
    heartbeat_age_s: float | None
    due_jobs: int
    due_lag_s: float
    open_runs: int
    oldest_open_s: float
    failed_runs_24h: int
    last_error: str | None

    @property
    def degraded(self) -> bool:
        return self.state in ("lagging", "stale")


def scheduler_status(engine: Engine, config: SchedulingConfig, *, now: datetime) -> SchedulerStatus:
    with Session(engine) as session, session.begin():
        row = session.execute(text("SELECT * FROM scheduler_status(:now)"), {"now": now}).one()
    age = None if row.last_beat_at is None else max((now - row.last_beat_at).total_seconds(), 0)
    lag = 0.0 if row.oldest_due_at is None else max((now - row.oldest_due_at).total_seconds(), 0)
    oldest_open = (
        0.0 if row.oldest_open_at is None else max((now - row.oldest_open_at).total_seconds(), 0)
    )
    if age is not None and age > config.heartbeat_stale.total_seconds():
        state = "stale"
    elif lag > config.lag_degraded.total_seconds():
        state = "lagging"
    elif age is None:
        state = "not_running"
    else:
        state = "ok"
    return SchedulerStatus(
        state=state,
        instances=int(row.instances),
        last_beat_at=row.last_beat_at,
        heartbeat_age_s=age,
        due_jobs=int(row.due_jobs),
        due_lag_s=lag,
        open_runs=int(row.open_runs),
        oldest_open_s=oldest_open,
        failed_runs_24h=int(row.failed_runs_24h),
        last_error=row.last_error,
    )


def instance_name() -> str:
    """This process's heartbeat key: the host (the container ID in Compose) and the PID."""
    import os

    return f"{socket.gethostname()}:{os.getpid()}"[:200]


def main(argv: list[str] | None = None) -> int:
    """Container health check: 0 when a scheduler on this host beat recently, else 1."""
    from autonoetic.config import get_settings
    from autonoetic.db.engine import make_engine

    parser = argparse.ArgumentParser(description=main.__doc__)
    parser.parse_args(argv)
    config = default_config()
    engine = make_engine(get_settings().sync_database_url)
    now = system_clock.now()
    with Session(engine) as session:
        beat = session.scalar(
            text("SELECT max(beat_at) FROM scheduler_heartbeats WHERE instance LIKE :host"),
            {"host": f"{socket.gethostname()}:%"},
        )
    engine.dispose()
    healthy = beat is not None and (now - beat) <= config.heartbeat_stale
    print("ok" if healthy else "no recent heartbeat from this host")
    return 0 if healthy else 1


if __name__ == "__main__":
    sys.exit(main())
