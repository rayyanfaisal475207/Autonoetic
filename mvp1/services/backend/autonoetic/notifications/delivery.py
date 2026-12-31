"""When the background delivery pass runs (MVP3 M3-13; REQ-4.16-04, PERF-05).

* :func:`run_delivery`: the user's ``notification_delivery`` job. The schedule pulls it forward
  to each pending item's time, M3-01's scheduler claims it within 60 seconds, and the pass
  (``suggestions.service.deliver``) delivers what is due, gated again.
* :func:`after_detection`: a detection pass that changed a need (a change event, or the
  hourly tick) delivers at once what may be delivered now, so a qualifying trigger reaches the
  feed in seconds, well inside PERF-05's minute for time-critical items. If that inline pass
  fails, the delivery job is pulled forward to now instead, and the scheduler's next claim
  runs it: the trigger is never lost.

Both do nothing unless the Timing Engine and the suggestion generator are both v1
(``AUTONOETIC_TIMING_ENGINE``, ``AUTONOETIC_SUGGESTION_GENERATOR``): only that pipeline makes
scheduled items.
"""

import logging
from datetime import datetime
from uuid import UUID

from sqlalchemy import Engine

from autonoetic.db.engine import tenant_transaction
from autonoetic.notifications import schedule
from autonoetic.suggestions.detector import Detection
from autonoetic.suggestions.generator import GeneratorVersion
from autonoetic.timing.config import TimingVersion

log = logging.getLogger(__name__)

# Detection outcomes after which nothing changed, so no delivery pass is needed.
QUIET_OUTCOMES = frozenset({"unchanged", "no_user", "detector_v0"})


def enabled(timing: TimingVersion, generator: GeneratorVersion) -> bool:
    return timing == "v1" and generator == "v1"


def run_delivery(
    engine: Engine,
    *,
    user_id: UUID,
    now: datetime,
    detection: Detection,
    timing: TimingVersion,
    generator: GeneratorVersion,
) -> str:
    """One background delivery pass, in one tenant transaction."""
    if not enabled(timing, generator):
        return "pipeline_v0"
    # Imported here: the suggestion service imports this package.
    from autonoetic.suggestions.service import deliver

    with tenant_transaction(engine, user_id) as session:
        return deliver(
            session,
            user_id=user_id,
            now=now,
            detection=detection,
            timing=timing,
            generator=generator,
        )


def after_detection(
    engine: Engine,
    *,
    user_id: UUID,
    now: datetime,
    outcome: str,
    detection: Detection,
    timing: TimingVersion,
    generator: GeneratorVersion,
) -> str | None:
    """Deliver now after a detection pass that changed a need; None when there is nothing to do."""
    if outcome in QUIET_OUTCOMES or not enabled(timing, generator):
        return None
    try:
        return run_delivery(
            engine,
            user_id=user_id,
            now=now,
            detection=detection,
            timing=timing,
            generator=generator,
        )
    except Exception as exc:  # noqa: BLE001 - the durable job delivers it instead
        log.warning("inline delivery failed, deferred to the job: %s", type(exc).__name__)
        with tenant_transaction(engine, user_id) as session:
            schedule.pull_forward(session, user_id=user_id, at=now, now=now)
        return "deferred"
