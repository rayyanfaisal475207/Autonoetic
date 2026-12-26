"""Windowed behaviour features (REQ-4.14-02). Pure: activity in, feature values out.

Each feature reads the activity of the window ``[now − lookback, now]`` and names the one
duration kind it used, or none when it counts events only: a feature never mixes kinds
(:data:`DURATION_KIND`, checked by :func:`_durations`).

=========================  ==============================================  ==========
feature                    value                                           duration
=========================  ==============================================  ==========
``work_window_hist``       events and weeks per part of the day            none
``calendar_load``          scheduled minutes, weekly mean, events          scheduled
``project_session_count``  events and weeks, per goal or project           none
``project_inactivity_days``  days since the last event, per goal or project  none
``task_completion_lead``   median hours from completion to the due time    none
=========================  ==============================================  ==========

The rest of the catalogue (planned-versus-actual, suggestion outcomes, receptiveness and so
on) needs activity types no v1 source produces yet, so v1 computes none of it.
"""

import statistics
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from autonoetic_contracts.behaviour import ActivityType, DurationKind, FeatureKey

from autonoetic.behaviour.activity import WORK_TYPES, Activity, Subject
from autonoetic.behaviour.config import PARTS_OF_DAY, BehaviourConfig

DURATION_KIND: dict[FeatureKey, DurationKind | None] = {
    FeatureKey.WORK_WINDOW_HIST: None,
    FeatureKey.CALENDAR_LOAD: DurationKind.SCHEDULED,
    FeatureKey.PROJECT_SESSION_COUNT: None,
    FeatureKey.PROJECT_INACTIVITY_DAYS: None,
    FeatureKey.TASK_COMPLETION_LEAD: None,
}
LEAD_ATTRIBUTE = "lead_s"  # task.completed: seconds from completion to the due time


class MixedDurationError(ValueError):
    """A feature was given durations of more than one kind (REQ-4.14-02)."""


@dataclass(frozen=True)
class Feature:
    key: FeatureKey
    subject: Subject | None
    window_start: datetime
    window_end: datetime
    value: dict[str, float | int | str | bool | None]
    support: tuple[Activity, ...]
    duration_kind: DurationKind | None

    @property
    def support_count(self) -> int:
        return len(self.support)


def _durations(key: FeatureKey, events: Sequence[Activity]) -> list[int]:
    kind = DURATION_KIND[key]
    if kind is None:
        return []
    used = {e.duration_kind for e in events}
    if used - {kind}:
        raise MixedDurationError(f"{key.value} uses {kind.value} durations only")
    return [e.duration_s or 0 for e in events]


def in_window(events: Sequence[Activity], now: datetime, config: BehaviourConfig) -> list[Activity]:
    start = now - config.lookback
    return sorted(
        (e for e in events if start <= e.occurred_at <= now), key=lambda e: (e.occurred_at, e.id)
    )


def compute(events: Sequence[Activity], now: datetime, config: BehaviourConfig) -> list[Feature]:
    """Every v1 feature with any support, for the activity in the window."""
    window = in_window(events, now, config)
    start = now - config.lookback

    def feature(
        key: FeatureKey,
        support: Sequence[Activity],
        value: dict[str, float | int | str | bool | None],
        subject: Subject | None = None,
    ) -> Feature:
        return Feature(key, subject, start, now, value, tuple(support), DURATION_KIND[key])

    out: list[Feature] = []
    work = [e for e in window if e.event_type in WORK_TYPES]
    if work:
        value: dict[str, float | int | str | bool | None] = {"events": len(work)}
        for part in PARTS_OF_DAY:
            inside = [e for e in work if config.part_of_day(e.local().hour) == part]
            value[f"events_{part}"] = len(inside)
            value[f"weeks_{part}"] = len({e.period() for e in inside})
        out.append(feature(FeatureKey.WORK_WINDOW_HIST, work, value))

    calendar = [
        e
        for e in window
        if e.event_type is ActivityType.CALENDAR_EVENT_ELAPSED
        and e.duration_kind is DurationKind.SCHEDULED
    ]
    if calendar:
        minutes = sum(_durations(FeatureKey.CALENDAR_LOAD, calendar)) / 60
        weeks = max(1, round(config.lookback.days / 7))
        out.append(
            feature(
                FeatureKey.CALENDAR_LOAD,
                calendar,
                {
                    "events": len(calendar),
                    "scheduled_minutes": round(minutes, 1),
                    "weekly_mean_minutes": round(minutes / weeks, 1),
                },
            )
        )

    by_subject: dict[Subject, list[Activity]] = defaultdict(list)
    for event in window:
        for subject in event.subjects():
            by_subject[subject].append(event)
    for subject in sorted(by_subject):
        linked = by_subject[subject]
        out.append(
            feature(
                FeatureKey.PROJECT_SESSION_COUNT,
                linked,
                {"events": len(linked), "weeks": len({e.period() for e in linked})},
                subject,
            )
        )
        last = max(e.occurred_at for e in linked)
        out.append(
            feature(
                FeatureKey.PROJECT_INACTIVITY_DAYS,
                linked,
                {"days": (now - last).days},
                subject,
            )
        )

    leads = [
        e for e in window if e.event_type is ActivityType.TASK_COMPLETED and _lead(e) is not None
    ]
    if leads:
        hours = [(_lead(e) or 0) / 3600 for e in leads]
        out.append(
            feature(
                FeatureKey.TASK_COMPLETION_LEAD,
                leads,
                {"tasks": len(leads), "median_lead_hours": round(statistics.median(hours), 1)},
            )
        )
    return out


def _lead(event: Activity) -> int | None:
    value = event.attributes.get(LEAD_ATTRIBUTE)
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def lead_of(event: Activity) -> int | None:
    """A completed task's lead before its due time, in seconds (negative: after it)."""
    return _lead(event)
