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
``deadline_start_lead``    median days from a task's first activity to     none
                           its due time
``planned_vs_actual_ratio``  median reported / planned session length      user_reported
``revisit_projects``       resumptions after 7 or more days without        none
                           activity, per goal or project
``suggestion_outcome_rate``  share of shown suggestions by outcome         none
``notification_receptiveness``  share of delivered items opened or acted   none
                           on within 60 minutes, per 3-hour part of day
``format_preference``      the latest format the user stated               none
``open_commitments``       open commitments, their median age, overdue     none
``checkpoint_progress``    met / due checkpoints, per goal                 none
=========================  ==============================================  ==========

Every value is a count, a share, a median or the user's own statement, over the window it
names (``window_start`` to ``window_end``): a description of a period, never a trait of the
person (SAFE-05). Nothing here is read from content text.

The first seven read activity events. The outcome, receptiveness, commitment and checkpoint
features read what the product itself recorded (:class:`Records`, loaded by the service): a
shown suggestion's status, a notification's delivery and response times, the open
commitments and the checkpoints. Those tables are where the product keeps them; an activity
event would only copy them.
"""

import statistics
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from autonoetic_contracts.behaviour import (
    ActivityType,
    BehaviourSubjectKind,
    DurationKind,
    FeatureKey,
)

from autonoetic.behaviour.activity import WORK_TYPES, Activity, Subject
from autonoetic.behaviour.config import PARTS_OF_DAY, BehaviourConfig

DURATION_KIND: dict[FeatureKey, DurationKind | None] = {
    FeatureKey.WORK_WINDOW_HIST: None,
    FeatureKey.CALENDAR_LOAD: DurationKind.SCHEDULED,
    FeatureKey.PROJECT_SESSION_COUNT: None,
    FeatureKey.PROJECT_INACTIVITY_DAYS: None,
    FeatureKey.TASK_COMPLETION_LEAD: None,
    FeatureKey.DEADLINE_START_LEAD: None,
    FeatureKey.PLANNED_VS_ACTUAL_RATIO: DurationKind.USER_REPORTED,
    FeatureKey.REVISIT_PROJECTS: None,
    FeatureKey.SUGGESTION_OUTCOME_RATE: None,
    FeatureKey.NOTIFICATION_RECEPTIVENESS: None,
    FeatureKey.FORMAT_PREFERENCE: None,
    FeatureKey.OPEN_COMMITMENTS: None,
    FeatureKey.CHECKPOINT_PROGRESS: None,
}
LEAD_ATTRIBUTE = "lead_s"  # task.completed: seconds from completion to the due time
PLANNED_ATTRIBUTE = "planned_s"  # app.work_session_reported: the planned length, seconds
FORMAT_ATTRIBUTE = "format"  # app.format_preference_stated: the format the user asked for
# The catalogue's window per feature (implementation plan, behaviour feature catalogue); a
# feature not named reads the whole configured window.
FEATURE_DAYS = {
    FeatureKey.DEADLINE_START_LEAD: 56,
    FeatureKey.PLANNED_VS_ACTUAL_RATIO: 56,
    FeatureKey.REVISIT_PROJECTS: 56,
    FeatureKey.SUGGESTION_OUTCOME_RATE: 28,
    FeatureKey.NOTIFICATION_RECEPTIVENESS: 28,
}
REVISIT_GAP = timedelta(days=7)  # a break this long or longer, then activity again
RESPONSE_WINDOW = timedelta(minutes=60)  # opened or acted on within this of delivery
RECEPTIVE_BIN_HOURS = 3
# Events that record a task, not work on it: not where the work started.
_NOT_WORK_ON_TASK = frozenset({ActivityType.TASK_CREATED, ActivityType.TASK_DUE_CHANGED})
OUTCOMES = ("accepted", "acted", "dismissed", "snoozed", "ignored", "no_response")


class MixedDurationError(ValueError):
    """A feature was given durations of more than one kind (REQ-4.14-02)."""


@dataclass(frozen=True)
class ShownSuggestion:
    delivered_at: datetime
    outcome: str  # one of OUTCOMES


@dataclass(frozen=True)
class Delivery:
    delivered_at: datetime
    responded_at: datetime | None  # opened or acted on, whichever came first


@dataclass(frozen=True)
class OpenCommitment:
    created_at: datetime
    due_at: datetime | None


@dataclass(frozen=True)
class Checkpoint:
    goal_id: UUID
    planned_for: datetime
    status: str  # pending | met | partially_met | missed | not_applicable


@dataclass(frozen=True)
class Records:
    """What the product recorded itself, for the features that read it (the service loads it
    under the user's tenant)."""

    user_tz: str = "UTC"
    suggestions: tuple[ShownSuggestion, ...] = ()
    deliveries: tuple[Delivery, ...] = ()
    commitments: tuple[OpenCommitment, ...] = ()
    checkpoints: tuple[Checkpoint, ...] = ()


Value = dict[str, float | int | str | bool | None]


@dataclass(frozen=True)
class Feature:
    key: FeatureKey
    subject: Subject | None
    window_start: datetime
    window_end: datetime
    value: Value
    support: tuple[Activity, ...]
    duration_kind: DurationKind | None
    records: int | None = None  # a feature read from Records: how many records support it

    @property
    def support_count(self) -> int:
        return len(self.support) if self.records is None else self.records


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


def compute(
    events: Sequence[Activity],
    now: datetime,
    config: BehaviourConfig,
    records: Records | None = None,
) -> list[Feature]:
    """Every feature with any support, for the activity in the window and the records."""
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
    out += _deadline_start_lead(window, leads, start, now)
    out += _planned_vs_actual(window, start, now)
    out += _revisits(by_subject, start, now)
    out += _format_preference(window, start, now)
    records = records or Records()
    out += _suggestion_outcomes(records, start, now)
    out += _receptiveness(records, start, now)
    out += _open_commitments(records, now)
    out += _checkpoint_progress(records, now)
    return out


def _since(key: FeatureKey, start: datetime, now: datetime) -> datetime:
    days = FEATURE_DAYS.get(key)
    return start if days is None else max(start, now - timedelta(days=days))


def _before(since: datetime, now: datetime) -> datetime:
    """A window's start, strictly before its end (a record made just now)."""
    return min(since, now - timedelta(seconds=1))


def _median(values: Sequence[float]) -> float:
    return round(statistics.median(values), 2)


def _deadline_start_lead(
    window: Sequence[Activity], leads: Sequence[Activity], start: datetime, now: datetime
) -> list[Feature]:
    """Per completed task with a due time: from the first activity on the task to its due time.
    A task with no earlier activity started when it was completed."""
    start = _since(FeatureKey.DEADLINE_START_LEAD, start, now)
    leads = [e for e in leads if e.occurred_at >= start]
    first: dict[UUID, datetime] = {}
    for event in window:
        if event.task_id is not None and event.event_type not in _NOT_WORK_ON_TASK:
            first.setdefault(event.task_id, event.occurred_at)
    days, support = [], []
    for done in leads:
        if done.task_id is None:
            continue
        due = done.occurred_at + timedelta(seconds=_lead(done) or 0)
        began = min(first.get(done.task_id, done.occurred_at), done.occurred_at)
        days.append((due - began).total_seconds() / 86400)
        support.append(done)
    if not days:
        return []
    value: Value = {"deadlines": len(days), "median_start_lead_days": _median(days)}
    return [_feature(FeatureKey.DEADLINE_START_LEAD, support, value, start, now)]


def _planned_vs_actual(window: Sequence[Activity], start: datetime, now: datetime) -> list[Feature]:
    """Reported work sessions with a planned length: reported ÷ planned. Only the user's own
    reported durations are used (``user_reported``), never scheduled or measured time."""
    start = _since(FeatureKey.PLANNED_VS_ACTUAL_RATIO, start, now)
    sessions = [
        e
        for e in window
        if e.occurred_at >= start
        and e.event_type is ActivityType.APP_WORK_SESSION_REPORTED
        and e.duration_kind is DurationKind.USER_REPORTED
        and _positive(e.attributes.get(PLANNED_ATTRIBUTE))
    ]
    if not sessions:
        return []
    actual = _durations(FeatureKey.PLANNED_VS_ACTUAL_RATIO, sessions)
    ratios = [a / e.attributes[PLANNED_ATTRIBUTE] for a, e in zip(actual, sessions, strict=True)]
    value: Value = {
        "sessions": len(sessions),
        "median_ratio": _median(ratios),
        "over_planned": sum(1 for r in ratios if r > 1),
    }
    return [_feature(FeatureKey.PLANNED_VS_ACTUAL_RATIO, sessions, value, start, now)]


def _revisits(
    by_subject: dict[Subject, list[Activity]], start: datetime, now: datetime
) -> list[Feature]:
    """Per goal or project: how often activity resumed after a break of 7 days or more."""
    start = _since(FeatureKey.REVISIT_PROJECTS, start, now)
    out = []
    for subject in sorted(by_subject):
        linked = sorted(
            (e for e in by_subject[subject] if e.occurred_at >= start),
            key=lambda e: (e.occurred_at, e.id),
        )
        gaps = [
            (b.occurred_at - a.occurred_at, b)
            for a, b in zip(linked, linked[1:], strict=False)
            if b.occurred_at - a.occurred_at >= REVISIT_GAP
        ]
        if not gaps:
            continue
        value: Value = {
            "resumptions": len(gaps),
            "longest_break_days": max(g.days for g, _ in gaps),
        }
        support = [b for _, b in gaps]
        out.append(_feature(FeatureKey.REVISIT_PROJECTS, support, value, start, now, subject))
    return out


def _format_preference(window: Sequence[Activity], start: datetime, now: datetime) -> list[Feature]:
    """The latest format the user stated (never inferred from behaviour)."""
    stated = [
        e
        for e in window
        if e.event_type is ActivityType.APP_FORMAT_PREFERENCE_STATED
        and isinstance(e.attributes.get(FORMAT_ATTRIBUTE), str)
    ]
    if not stated:
        return []
    latest = max(stated, key=lambda e: (e.occurred_at, e.id))
    value: Value = {
        "format": str(latest.attributes[FORMAT_ATTRIBUTE])[:64],
        "stated_at": latest.occurred_at.isoformat(),
    }
    return [_feature(FeatureKey.FORMAT_PREFERENCE, [latest], value, start, now)]


def _suggestion_outcomes(records: Records, start: datetime, now: datetime) -> list[Feature]:
    """Of the suggestions shown in the window, the share with each outcome."""
    start = _since(FeatureKey.SUGGESTION_OUTCOME_RATE, start, now)
    shown = [s for s in records.suggestions if start <= s.delivered_at <= now]
    if not shown:
        return []
    value: Value = {"shown": len(shown)}
    for outcome in OUTCOMES:
        value[f"{outcome}_share"] = round(sum(s.outcome == outcome for s in shown) / len(shown), 3)
    return [_feature(FeatureKey.SUGGESTION_OUTCOME_RATE, [], value, start, now, records=len(shown))]


def _receptiveness(records: Records, start: datetime, now: datetime) -> list[Feature]:
    """Of the items delivered in the window, the share opened or acted on within 60 minutes,
    overall and per 3-hour part of the day (the user's time zone). An item delivered less than
    60 minutes ago is not counted yet."""
    start = _since(FeatureKey.NOTIFICATION_RECEPTIVENESS, start, now)
    zone = ZoneInfo(records.user_tz)
    settled = [d for d in records.deliveries if start <= d.delivered_at <= now - RESPONSE_WINDOW]
    if not settled:
        return []

    def answered(d: Delivery) -> bool:
        return d.responded_at is not None and d.responded_at - d.delivered_at <= RESPONSE_WINDOW

    value: Value = {
        "delivered": len(settled),
        "responded_within_60_min": sum(answered(d) for d in settled),
    }
    value["response_share"] = round(int(value["responded_within_60_min"] or 0) / len(settled), 3)
    for first in range(0, 24, RECEPTIVE_BIN_HOURS):
        inside = [
            d
            for d in settled
            if first <= d.delivered_at.astimezone(zone).hour < first + RECEPTIVE_BIN_HOURS
        ]
        value[f"delivered_h{first:02d}"] = len(inside)
        value[f"responded_h{first:02d}"] = sum(answered(d) for d in inside)
    return [
        _feature(FeatureKey.NOTIFICATION_RECEPTIVENESS, [], value, start, now, records=len(settled))
    ]


def _open_commitments(records: Records, now: datetime) -> list[Feature]:
    """The commitments open now: how many, how old (median days) and how many past due."""
    open_now = [c for c in records.commitments if c.created_at <= now]
    if not open_now:
        return []
    ages = [(now - c.created_at).total_seconds() / 86400 for c in open_now]
    value: Value = {
        "open": len(open_now),
        "median_age_days": _median(ages),
        "past_due": sum(1 for c in open_now if c.due_at is not None and c.due_at < now),
    }
    since = _before(min(c.created_at for c in open_now), now)
    return [_feature(FeatureKey.OPEN_COMMITMENTS, [], value, since, now, records=len(open_now))]


def _checkpoint_progress(records: Records, now: datetime) -> list[Feature]:
    """Per goal, over its checkpoints planned so far: how many were met, partly met or missed.
    A checkpoint not yet due, or marked not applicable, is not counted."""
    by_goal: dict[UUID, list[Checkpoint]] = defaultdict(list)
    for c in records.checkpoints:
        if c.planned_for <= now and c.status != "not_applicable":
            by_goal[c.goal_id].append(c)
    out = []
    for goal_id in sorted(by_goal):
        due = by_goal[goal_id]
        met = sum(c.status == "met" for c in due)
        value: Value = {
            "due": len(due),
            "met": met,
            "partially_met": sum(c.status == "partially_met" for c in due),
            "missed": sum(c.status == "missed" for c in due),
            "met_share": round(met / len(due), 3),
        }
        since = _before(min(c.planned_for for c in due), now)
        subject = Subject(BehaviourSubjectKind.GOAL, goal_id)
        out.append(
            _feature(
                FeatureKey.CHECKPOINT_PROGRESS, [], value, since, now, subject, records=len(due)
            )
        )
    return out


def _feature(
    key: FeatureKey,
    support: Sequence[Activity],
    value: Value,
    start: datetime,
    now: datetime,
    subject: Subject | None = None,
    *,
    records: int | None = None,
) -> Feature:
    return Feature(key, subject, start, now, value, tuple(support), DURATION_KIND[key], records)


def _positive(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool) and value > 0


def _lead(event: Activity) -> int | None:
    value = event.attributes.get(LEAD_ATTRIBUTE)
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def lead_of(event: Activity) -> int | None:
    """A completed task's lead before its due time, in seconds (negative: after it)."""
    return _lead(event)
