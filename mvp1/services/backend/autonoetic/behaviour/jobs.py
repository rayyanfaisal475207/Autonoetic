"""The behaviour jobs on M3-01's scheduler (REQ-4.14-02: nightly, and within 5 minutes of a
relevant event).

* ``nightly_features`` (03:00 local, ``config/scheduling/schedules-v1.yaml``) and
  ``behaviour_refresh`` (an hourly sweep, so an event whose end passes is seen within the hour)
  both run :func:`autonoetic.behaviour.service.refresh`.
* A relevant event (a source item changed or deleted, a task changed, a connector's activity)
  pulls the user's ``behaviour_refresh`` forward to now + ``refresh.debounce_s``
  (:func:`request_refresh`). The scheduler claims every 60 seconds, so the pass starts within
  about two minutes, and a burst of changes runs one pass.

Both handlers are idempotent: activity is written once per deduplication key and a recompute
at the same time gives the same rows.
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy.orm import Session

from autonoetic.behaviour.config import default_config
from autonoetic.behaviour.service import refresh
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import ScheduledJob, User
from autonoetic.scheduling.config import SchedulingConfig
from autonoetic.scheduling.config import default_config as scheduling_config
from autonoetic.scheduling.jobs import ensure_job
from autonoetic.scheduling.registry import JobContext

NIGHTLY = "nightly_features"
REFRESH = "behaviour_refresh"


def run(ctx: JobContext) -> str:
    """A nightly or event-driven pass for the job's user."""
    with tenant_transaction(ctx.engine, ctx.user_id) as session:
        return refresh(session, user_id=ctx.user_id, now=ctx.clock.now()).code()


def request_refresh(
    session: Session,
    *,
    user_id: UUID,
    now: datetime,
    config: SchedulingConfig | None = None,
) -> datetime | None:
    """Run the user's refresh soon. Under the user's tenant. Returns when, or None when the
    user has turned it off."""
    config = config or scheduling_config()
    user = session.get(User, user_id)
    if user is None or user.status != "active":
        return None
    job: ScheduledJob = ensure_job(
        session, config, user_id=user_id, kind=REFRESH, time_zone=user.timezone, now=now
    )
    if not job.enabled:
        return None
    at = now + default_config().debounce
    if job.next_run_at is None or at < job.next_run_at:
        job.next_run_at = at
        job.updated_at = now
    return job.next_run_at
