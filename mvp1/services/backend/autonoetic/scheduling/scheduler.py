"""The scheduler's part: provisioning, claims, dispatch and the heartbeat, one round at a time.

``python -m autonoetic.workers.runtime scheduler`` calls :meth:`JobScheduler.tick` every loop
(30 s); each part keeps its own cadence, so tests drive it with a simulated clock:

* every ``provision_interval``: each active user's per-user jobs are created or re-aligned with
  their zone (``sync_user_ids()``, then one tenant transaction per user);
* every ``claim_interval`` (60 s, REQ-4.16-04): due jobs are claimed and their runs recorded,
  then runs waiting to be sent are sent to the ``maintenance`` queue;
* every round: the heartbeat (``scheduler_heartbeats``) and the due-lag gauge.

Nothing here is the only copy of anything: a scheduler that stops between two steps leaves
rows that the next round, of this or another scheduler, picks up.
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import Engine, delete, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from autonoetic import __version__
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import SchedulerHeartbeat
from autonoetic.metrics import SCHEDULED_JOB_DISPATCHES, SCHEDULER_DUE_LAG
from autonoetic.scheduling.config import SchedulingConfig
from autonoetic.scheduling.jobs import (
    ClaimedRun,
    Dispatch,
    claim_dispatches,
    claim_due,
    provision_user,
)
from autonoetic.scheduling.status import scheduler_status

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class TickResult:
    provisioned: int | None  # None: not this round
    claimed: list[ClaimedRun]
    sent: list[Dispatch]
    send_failed: int


@dataclass
class JobScheduler:
    engine: Engine
    config: SchedulingConfig
    send: Callable[[Dispatch], None]
    instance: str
    user_ids: Callable[[], list[UUID]]
    last_provision: datetime | None = field(default=None)
    last_claim: datetime | None = field(default=None)
    started_at: datetime | None = field(default=None)

    @staticmethod
    def _due(last: datetime | None, now: datetime, every: timedelta) -> bool:
        return last is None or now - last >= every

    def provision(self, now: datetime) -> int:
        changed = 0
        for user_id in self.user_ids():
            try:
                with tenant_transaction(self.engine, user_id) as session:
                    changed += provision_user(session, self.config, user_id=user_id, now=now)
            except Exception as exc:  # noqa: BLE001 - one user never stops the others
                log.warning("job provisioning failed for a user: %s", type(exc).__name__)
        self.last_provision = now
        return changed

    def dispatch(self, now: datetime) -> tuple[list[Dispatch], int]:
        sent: list[Dispatch] = []
        failed = 0
        for item in claim_dispatches(self.engine, self.config, now=now):
            try:
                self.send(item)
            except Exception as exc:  # noqa: BLE001 - the run stays queued; sent again later
                failed += 1
                SCHEDULED_JOB_DISPATCHES.labels("send_failed").inc()
                log.warning("scheduled job send failed: %s", type(exc).__name__)
                continue
            SCHEDULED_JOB_DISPATCHES.labels("sent").inc()
            sent.append(item)
        return sent, failed

    def tick(self, now: datetime) -> TickResult:
        """One round. Each step is retried on the next round if it fails."""
        if self.started_at is None:
            self.started_at = now
        provisioned: int | None = None
        claimed: list[ClaimedRun] = []
        sent: list[Dispatch] = []
        failed = 0
        error: str | None = None
        try:
            if self._due(self.last_provision, now, self.config.provision_interval):
                provisioned = self.provision(now)
            if self._due(self.last_claim, now, self.config.claim_interval):
                claimed = claim_due(self.engine, self.config, now=now)
                self.last_claim = now
                sent, failed = self.dispatch(now)
        except Exception as exc:  # noqa: BLE001 - reported in the heartbeat; next round retries
            error = type(exc).__name__[:100]
            log.warning("scheduled job round failed: %s", error)
        self.beat(now, error=error)
        return TickResult(provisioned, claimed, sent, failed)

    def beat(self, now: datetime, *, error: str | None = None) -> None:
        try:
            with Session(self.engine) as session, session.begin():
                values = {
                    "instance": self.instance,
                    "started_at": self.started_at or now,
                    "beat_at": now,
                    "version": __version__,
                    "config_version": self.config.version,
                    "last_error": error,
                }
                session.execute(
                    insert(SchedulerHeartbeat)
                    .values(**values)
                    .on_conflict_do_update(
                        index_elements=["instance"],
                        set_={k: v for k, v in values.items() if k != "instance"},
                    )
                )
            SCHEDULER_DUE_LAG.set(scheduler_status(self.engine, self.config, now=now).due_lag_s)
        except Exception as exc:  # noqa: BLE001 - a missed beat shows as stale, never a crash
            log.warning("scheduler heartbeat failed: %s", type(exc).__name__)

    def stop(self) -> None:
        """On a clean stop the heartbeat goes: /readyz shows not_running, not stale."""
        try:
            with Session(self.engine) as session, session.begin():
                session.execute(
                    delete(SchedulerHeartbeat).where(SchedulerHeartbeat.instance == self.instance)
                )
        except Exception as exc:  # noqa: BLE001 - the row goes stale instead
            log.warning("scheduler heartbeat removal failed: %s", type(exc).__name__)


def sync_user_ids(engine: Engine) -> list[UUID]:
    """Active users through ``sync_user_ids()`` (migration 0032), sync role only."""
    with Session(engine) as session:
        return [UUID(str(u)) for u in session.scalars(text("SELECT sync_user_ids()"))]
