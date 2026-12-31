"""``github_reconcile``: a repository's scheduled reconciliation (MVP3 M3-04; REQ-4.6-07).

A per-source job (``config/scheduling/schedules-v1.yaml``: every 6 hours, proposed, not in
SRS), created when the user starts collecting from a repository and deleted with its source.
The maintenance worker holds no GitHub credentials, so the handler only asks the sync worker
for the repository's ``reconcile`` sync, through the outbox like every other sync request;
``github.service.sync_github_source`` does the work (access check, then the REST cursor).
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy.orm import Session

from autonoetic.calendar.schedule import request_sync
from autonoetic.connectors.github.connector import SOURCE_TYPE
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import Source, User
from autonoetic.scheduling.config import SchedulingConfig
from autonoetic.scheduling.config import default_config as scheduling_config
from autonoetic.scheduling.jobs import ensure_job
from autonoetic.scheduling.registry import JobContext

RECONCILE = "github_reconcile"


def ensure_reconcile_job(
    session: Session,
    *,
    user_id: UUID,
    source_id: UUID,
    now: datetime,
    config: SchedulingConfig | None = None,
) -> None:
    """The repository's reconciliation job, created once; under the user's tenant."""
    user = session.get(User, user_id)
    zone = user.timezone if user is not None else "UTC"
    ensure_job(
        session,
        config or scheduling_config(),
        user_id=user_id,
        kind=RECONCILE,
        time_zone=zone,
        now=now,
        key=str(source_id),
        source_id=source_id,
    )


def run(ctx: JobContext) -> str:
    """Ask for the repository's reconciliation sync, while the user collects from it."""
    if ctx.source_id is None:
        return "no_source"
    with tenant_transaction(ctx.engine, ctx.user_id) as session:
        source = session.get(Source, ctx.source_id)
        if source is None or source.source_type != SOURCE_TYPE:
            return "no_source"
        if source.connection_status != "connected":
            return "not_collecting"
        if source.retrieval_blocked_reason == "permission_lost":
            return "permission_lost"
        request_sync(session, ctx.user_id, ctx.source_id, "reconcile", ctx.clock.now())
    return "reconcile_requested"
