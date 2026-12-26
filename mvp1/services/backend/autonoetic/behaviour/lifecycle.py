"""Confidence and states of an observation (REQ-4.14-04, -05, -07, -11). Pure.

Confidence is ``support × consistency × recency`` and each component is kept (REQ-4.14-04):

* support     = 1 − exp(−support_count / k), k per rule;
* consistency = distinct periods with the pattern / periods from its first to its last event;
* recency     = exp(−days since last reinforced / τ).

States, in the order they are decided:

1. a correction blocks passive reactivation until ``reactivation_blocked_until``: the
   observation stays ``user_corrected`` while its numbers keep moving (REQ-4.14-07);
2. ``expired`` after 90 days and ``stale`` after 45 days without reinforcement (P);
3. ``candidate`` when it is below its minimum support or distinct periods, for instance after
   the events behind it were deleted (REQ-4.14-11);
4. ``active`` from confidence 0.5 (P); below it, ``weakening`` if it was active or weakening,
   else ``candidate``.

Only ``active`` observations are used for scheduling (REQ-4.14-05).
"""

import math
from dataclasses import dataclass
from datetime import datetime

from autonoetic_contracts.behaviour import ObservationConfidence, ObservationStatus

from autonoetic.behaviour.config import BehaviourConfig
from autonoetic.behaviour.rules import Pattern

DAY_S = 86400.0


@dataclass(frozen=True)
class Assessment:
    status: ObservationStatus
    components: ObservationConfidence
    confidence: float
    last_reinforced_at: datetime
    reactivation_blocked_until: datetime | None


def components(
    support_count: int,
    distinct_periods: int,
    periods_in_window: int,
    last_reinforced_at: datetime,
    now: datetime,
    *,
    support_k: float,
    tau_days: float,
) -> tuple[ObservationConfidence, float]:
    support = round(1 - math.exp(-support_count / support_k), 6)
    consistency = round(distinct_periods / periods_in_window, 6) if periods_in_window else 0.0
    age_days = max(0.0, (now - last_reinforced_at).total_seconds() / DAY_S)
    recency = round(math.exp(-age_days / tau_days), 6)
    parts = ObservationConfidence(support=support, consistency=consistency, recency=recency)
    return parts, support * consistency * recency


def assess(
    pattern: Pattern | None,
    *,
    now: datetime,
    config: BehaviourConfig,
    previous_status: ObservationStatus | None,
    previous_reinforced_at: datetime | None,
    previous_counts: tuple[int, int, int] = (0, 0, 1),
    blocked_until: datetime | None = None,
) -> Assessment:
    """The observation's state now. ``pattern`` is what its rule finds in the window now
    (``None``: nothing at all); the ``previous_*`` values are what is stored."""
    if pattern is not None:
        # The latest event still behind it: after a deletion this can move back in time.
        last = pattern.last_at
        counts = (pattern.support_count, pattern.distinct_periods, pattern.periods_in_window)
        k = config.rule(pattern.kind).support_k
    else:
        if previous_reinforced_at is None:
            raise ValueError("a new observation needs a pattern")
        last = previous_reinforced_at
        counts = (0, 0, max(1, previous_counts[2]))
        k = 1.0
    parts, confidence = components(
        *counts, last, now, support_k=k, tau_days=config.recency_tau_days
    )
    if blocked_until is not None and now < blocked_until:
        return Assessment(ObservationStatus.USER_CORRECTED, parts, confidence, last, blocked_until)
    age = now - last
    if age >= config.expired_after:
        status = ObservationStatus.EXPIRED
    elif age >= config.stale_after:
        status = ObservationStatus.STALE
    elif pattern is None or not pattern.meets_minimum:
        status = ObservationStatus.CANDIDATE
    elif confidence >= config.active_from:
        status = ObservationStatus.ACTIVE
    elif previous_status in (ObservationStatus.ACTIVE, ObservationStatus.WEAKENING):
        status = ObservationStatus.WEAKENING
    else:
        status = ObservationStatus.CANDIDATE
    return Assessment(status, parts, confidence, last, None)
