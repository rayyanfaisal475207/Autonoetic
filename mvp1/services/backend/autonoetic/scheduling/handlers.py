"""The maintenance worker's job handlers.

This module owns one handler, ``job_runs_prune``. M3-10 registered ``need_detection`` (the
tick of Need Detector v1), and ``goal_checkins`` (M3-05) asks about milestones whose date has
come and raises a check-in for what is overdue (``autonoetic.goals.checkpoints``). The modules
that own the other kinds in ``config/scheduling/schedules-v1.yaml`` register theirs in
:func:`default_registry`:

==========================  ======  ==============================================
kind                        owner   what its handler will do
==========================  ======  ==============================================
``weekly_planning``         M3-08   the weekly planning trigger (REQ-4.13-05)
``daily_check``             M3-08   the optional daily check (REQ-4.13-05)
``notification_reconcile``  M3-13   receipts and the 14-day feed archive (REQ-4.16-07)
``daily_briefing``          M3-18   the daily briefing (REQ-4.19-01)
``github_reconcile``        M3-04   REST-cursor reconciliation (REQ-4.6-07)
==========================  ======  ==============================================

M3-12 registered ``snooze_reentry``: a snoozed item back to the timing stage (REQ-4.16-05).
M3-07 registered ``nightly_features`` and ``behaviour_refresh``: activity normalized, then
behaviour features and observations recomputed (REQ-4.14-02, ``autonoetic.behaviour.jobs``).
"""

from datetime import timedelta

from autonoetic.behaviour import jobs as behaviour_jobs
from autonoetic.db.engine import tenant_transaction
from autonoetic.goals.checkpoints import goal_checkins
from autonoetic.scheduling.jobs import prune_runs
from autonoetic.scheduling.registry import JobContext, JobHandler, JobRegistry
from autonoetic.suggestions.detector import V0, Detection
from autonoetic.suggestions.generator import GeneratorVersion
from autonoetic.timing.config import TimingVersion

DEFAULT_KEEP_DAYS = 30


def prune_job_runs(ctx: JobContext) -> str:
    """Finished runs older than ``keep_days`` are removed; the schedules are kept."""
    keep = int(ctx.params.get("keep_days", DEFAULT_KEEP_DAYS))
    with tenant_transaction(ctx.engine, ctx.user_id) as session:
        removed = prune_runs(
            session, user_id=ctx.user_id, before=ctx.clock.now() - timedelta(days=keep)
        )
    return f"pruned:{removed}"


def detect_needs(detection: Detection) -> JobHandler:
    """The schedule tick of Need Detector v1 (MVP3 M3-10); nothing while v0 is selected."""

    def handler(ctx: JobContext) -> str:
        if not detection.v1:
            return "detector_v0"
        # Imported here: v0 needs none of it.
        from autonoetic.suggestions.needs.triggers import run_pass

        return run_pass(ctx.engine, user_id=ctx.user_id, now=ctx.clock.now(), graph=detection.graph)

    return handler


def reenter_snoozed(
    detection: Detection, timing: TimingVersion, generator: GeneratorVersion = "v0"
) -> JobHandler:
    """Snoozes that ended: their items re-enter the timing stage, gated again (MVP3 M3-12).
    Nothing while the timing stage is v0 (the next pass gates them again, as in MVP 1).
    Idempotent: each snooze re-enters once (``timing_decisions.reentry_key``)."""

    def handler(ctx: JobContext) -> str:
        if timing != "v1":
            return "timing_v0"
        # Imported here: the suggestion service is not needed while v0 is selected.
        from autonoetic.suggestions.service import reenter
        from autonoetic.timing.reentry import follow_up

        now = ctx.clock.now()
        with tenant_transaction(ctx.engine, ctx.user_id) as session:
            outcome = reenter(
                session, user_id=ctx.user_id, now=now, detection=detection, generator=generator
            )
            follow_up(session, user_id=ctx.user_id, now=now)  # the next snooze end, exactly
        return outcome

    return handler


def default_registry(
    detection: Detection = V0,
    timing: TimingVersion = "v0",
    generator: GeneratorVersion = "v0",
) -> JobRegistry:
    """Every handler the maintenance worker runs. Later modules add theirs here."""
    registry = JobRegistry()
    registry.register("job_runs_prune", prune_job_runs)
    registry.register("need_detection", detect_needs(detection))
    registry.register("goal_checkins", goal_checkins)
    registry.register("snooze_reentry", reenter_snoozed(detection, timing, generator))
    registry.register(behaviour_jobs.NIGHTLY, behaviour_jobs.run)
    registry.register(behaviour_jobs.REFRESH, behaviour_jobs.run)
    return registry
