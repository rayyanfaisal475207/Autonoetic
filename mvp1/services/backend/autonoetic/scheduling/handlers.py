"""The maintenance worker's job handlers.

This module owns one handler, ``job_runs_prune``. ``goal_checkins`` (M3-05) asks about
milestones whose date has come and raises a check-in for what is overdue
(``autonoetic.goals.checkpoints``). The modules that own the other kinds in
``config/scheduling/schedules-v1.yaml`` register theirs in :func:`default_registry`:

==========================  ======  ==============================================
kind                        owner   what its handler will do
==========================  ======  ==============================================
``weekly_planning``         M3-08   the weekly planning trigger (REQ-4.13-05)
``daily_check``             M3-08   the optional daily check (REQ-4.13-05)
``nightly_features``        M3-07   windowed behaviour features (REQ-4.14-02)
``notification_reconcile``  M3-13   receipts and the 14-day feed archive (REQ-4.16-07)
``daily_briefing``          M3-18   the daily briefing (REQ-4.19-01)
``github_reconcile``        M3-04   REST-cursor reconciliation (REQ-4.6-07)
==========================  ======  ==============================================
"""

from datetime import timedelta

from autonoetic.db.engine import tenant_transaction
from autonoetic.goals.checkpoints import goal_checkins
from autonoetic.scheduling.jobs import prune_runs
from autonoetic.scheduling.registry import JobContext, JobRegistry

DEFAULT_KEEP_DAYS = 30


def prune_job_runs(ctx: JobContext) -> str:
    """Finished runs older than ``keep_days`` are removed; the schedules are kept."""
    keep = int(ctx.params.get("keep_days", DEFAULT_KEEP_DAYS))
    with tenant_transaction(ctx.engine, ctx.user_id) as session:
        removed = prune_runs(
            session, user_id=ctx.user_id, before=ctx.clock.now() - timedelta(days=keep)
        )
    return f"pruned:{removed}"


def default_registry() -> JobRegistry:
    """Every handler the maintenance worker runs. Later modules add theirs here."""
    registry = JobRegistry()
    registry.register("job_runs_prune", prune_job_runs)
    registry.register("goal_checkins", goal_checkins)
    return registry
