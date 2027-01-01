"""The maintenance worker's job handlers.

This module owns one handler, ``job_runs_prune``. M3-10 registered ``need_detection`` (the
tick of Need Detector v1), and ``goal_checkins`` (M3-05) asks about milestones whose date has
come and raises a check-in for what is overdue (``autonoetic.goals.checkpoints``). The modules
that own the other kinds in ``config/scheduling/schedules-v1.yaml`` register theirs in
:func:`default_registry`:

==========================  ======  ==============================================
kind                        owner   what its handler will do
==========================  ======  ==============================================
``daily_briefing``          M3-18   the daily briefing (REQ-4.19-01)
==========================  ======  ==============================================

M3-04 registered ``github_reconcile``: a repository's REST-cursor reconciliation, asked of
the sync worker (REQ-4.6-07, ``autonoetic.github.jobs``).

M3-08 registered ``weekly_planning``, ``daily_check`` and ``plan_upkeep``: the Planning Agent's
scheduled triggers and upkeep (REQ-4.13-05, ``autonoetic.plans.triggers``).
M3-09 registered ``goal_drift``: the drift check-in (REQ-4.13-14, ``autonoetic.goals.drift``).
M3-12 registered ``snooze_reentry``: a snoozed item back to the timing stage (REQ-4.16-05).
M3-13 registered ``notification_delivery`` (the background delivery pass, pulled forward to each
scheduled notification's time, REQ-4.16-04) and ``notification_reconcile`` (receipts to
``unknown``, the 14-day archive, expired items; REQ-4.16-07; ``autonoetic.notifications``).
M3-07 registered ``nightly_features`` and ``behaviour_refresh``: activity normalized, then
behaviour features and observations recomputed (REQ-4.14-02, ``autonoetic.behaviour.jobs``).
R3 registered ``connection_expiry``: the feed warning 24 hours before a Testing-mode connection
expires (REQ-4.2-16, ``autonoetic.connectors.expiry``).
"""

from datetime import timedelta
from typing import Any

from autonoetic_contracts.planning import PlanTrigger
from sqlalchemy import Engine

from autonoetic.behaviour import jobs as behaviour_jobs
from autonoetic.connectors import expiry
from autonoetic.db.engine import tenant_transaction
from autonoetic.email import digest
from autonoetic.github import jobs as github_jobs
from autonoetic.goals.checkpoints import goal_checkins
from autonoetic.goals.drift import goal_drift
from autonoetic.plans import triggers as plan_triggers
from autonoetic.plans.decompose import MilestoneModel
from autonoetic.plans.requests import UPKEEP
from autonoetic.plans.workflow import PlanningAgent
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


def detect_needs(
    detection: Detection, timing: TimingVersion = "v0", generator: GeneratorVersion = "v0"
) -> JobHandler:
    """The schedule tick of Need Detector v1 (MVP3 M3-10); nothing while v0 is selected. A
    pass that changed a need delivers what is due now (M3-13, PERF-05)."""

    def handler(ctx: JobContext) -> str:
        if not detection.v1:
            return "detector_v0"
        # Imported here: v0 needs none of it.
        from autonoetic.notifications.delivery import after_detection
        from autonoetic.suggestions.needs.triggers import run_pass

        now = ctx.clock.now()
        outcome = run_pass(ctx.engine, user_id=ctx.user_id, now=now, graph=detection.graph)
        after_detection(
            ctx.engine,
            user_id=ctx.user_id,
            now=now,
            outcome=outcome,
            detection=detection,
            timing=timing,
            generator=generator,
        )
        return outcome

    return handler


def deliver_notifications(
    detection: Detection, timing: TimingVersion, generator: GeneratorVersion
) -> JobHandler:
    """The background delivery pass (MVP3 M3-13, REQ-4.16-04): due scheduled notifications,
    gated again, and what may be delivered now. Idempotent: a delivered item is ``sent`` with
    its feed item in one transaction, and its ID is derived, so a second run delivers nothing."""

    def handler(ctx: JobContext) -> str:
        from autonoetic.notifications.delivery import run_delivery

        return run_delivery(
            ctx.engine,
            user_id=ctx.user_id,
            now=ctx.clock.now(),
            detection=detection,
            timing=timing,
            generator=generator,
        )

    return handler


def daily_briefing(ctx: JobContext) -> str:
    """The daily briefing at the user's configured time (MVP3 M3-18, REQ-4.19-01)."""
    from autonoetic.briefing.service import daily_briefing as run

    return run(ctx)


def reconcile_notifications(ctx: JobContext) -> str:
    """The hourly receipt reconciliation and feed archive (MVP3 M3-13, REQ-4.16-07)."""
    from autonoetic.notifications.schedule import reconcile

    with tenant_transaction(ctx.engine, ctx.user_id) as session:
        return reconcile(session, user_id=ctx.user_id, now=ctx.clock.now()).outcome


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


def planning_agent(model: MilestoneModel | None) -> plan_triggers.AgentFactory:
    """The Planning Agent the planning jobs start (M3-08), with the milestone model if one is
    configured (``None``: plans are made, milestones are not proposed)."""

    def make(engine: Engine, clock: Any) -> PlanningAgent:
        return PlanningAgent(engine, clock, model=model)

    return make


def default_registry(
    detection: Detection = V0,
    timing: TimingVersion = "v0",
    generator: GeneratorVersion = "v0",
    planning_model: MilestoneModel | None = None,
) -> JobRegistry:
    """Every handler the maintenance worker runs. Later modules add theirs here."""
    registry = JobRegistry()
    agent = planning_agent(planning_model)
    registry.register(
        plan_triggers.WEEKLY, plan_triggers.scheduled_planning(PlanTrigger.WEEKLY_WINDOW, agent)
    )
    registry.register(
        plan_triggers.DAILY, plan_triggers.scheduled_planning(PlanTrigger.DAILY_CHECK, agent)
    )
    registry.register(UPKEEP, plan_triggers.upkeep(agent))
    registry.register("job_runs_prune", prune_job_runs)
    registry.register("need_detection", detect_needs(detection, timing, generator))
    registry.register("notification_delivery", deliver_notifications(detection, timing, generator))
    registry.register("daily_briefing", daily_briefing)
    registry.register("notification_reconcile", reconcile_notifications)
    registry.register("goal_checkins", goal_checkins)
    registry.register("goal_drift", goal_drift)
    registry.register("snooze_reentry", reenter_snoozed(detection, timing, generator))
    registry.register(behaviour_jobs.NIGHTLY, behaviour_jobs.run)
    registry.register(behaviour_jobs.REFRESH, behaviour_jobs.run)
    registry.register(github_jobs.RECONCILE, github_jobs.run)
    registry.register(digest.JOB_KIND, digest.run)
    registry.register(expiry.JOB_KIND, expiry.run)
    return registry
