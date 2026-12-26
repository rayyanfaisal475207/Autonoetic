"""The allow-listed observation rules (REQ-4.14-03). Pure: activity in, patterns out.

A rule returns a :class:`Pattern` for every variant and subject it has any support for, with
``meets_minimum`` true only when it has both the minimum support and the minimum number of
distinct periods (and, for a share rule, at least ``min_share`` of the activity): a single
event or a burst inside one week never establishes a pattern. Patterns below the minimum are
returned too, so an observation that loses its support (a deletion, REQ-4.14-11) can return to
candidate; only patterns that meet it create an observation.

Rules see the activity of the window only, so the subject of a pattern is the user or one of
the user's own goals or projects (REQ-4.14-09), and its parameters are numbers and allow-listed
words, never text from a source.
"""

import statistics
from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from autonoetic_contracts.behaviour import ActivityType, FeatureKey, ObservationType

from autonoetic.behaviour.activity import (
    WORK_TYPES,
    Activity,
    Subject,
    period_window,
    subject_key,
    weeks_until,
)
from autonoetic.behaviour.config import PARTS_OF_DAY, BehaviourConfig, RuleSpec
from autonoetic.behaviour.features import in_window, lead_of

DAY_S = 86400


@dataclass(frozen=True)
class Pattern:
    kind: ObservationType
    variant: str
    subject: Subject | None
    template_id: str
    parameters: dict[str, Any]
    support: tuple[Activity, ...]
    distinct_periods: int
    periods_in_window: int
    window_start: datetime
    window_end: datetime
    meets_minimum: bool
    feature_keys: tuple[FeatureKey, ...]

    @property
    def support_count(self) -> int:
        return len(self.support)

    @property
    def first_at(self) -> datetime:
        return self.support[0].occurred_at

    @property
    def last_at(self) -> datetime:
        return self.support[-1].occurred_at

    @property
    def key(self) -> tuple[str, str, str]:
        return (self.kind.value, self.variant, subject_key(self.subject))


def _pattern(
    kind: ObservationType,
    variant: str,
    subject: Subject | None,
    support: Sequence[Activity],
    template_id: str,
    parameters: dict[str, Any],
    spec: RuleSpec,
    now: datetime,
    features: tuple[FeatureKey, ...],
    share: float = 1.0,
) -> Pattern:
    ordered = tuple(sorted(support, key=lambda e: (e.occurred_at, e.id)))
    periods = sorted({e.period() for e in ordered})
    zone = ordered[-1].user_tz
    start, end, weeks = period_window(periods[0], periods[-1], zone)
    meets = (
        len(ordered) >= spec.min_support
        and len(periods) >= spec.min_periods
        and share >= spec.min_share
    )
    shown = {"weeks": weeks_until(start, now), **parameters}
    return Pattern(
        kind=kind,
        variant=variant,
        subject=subject,
        template_id=template_id,
        parameters=shown,
        support=ordered,
        distinct_periods=len(periods),
        periods_in_window=weeks,
        window_start=start,
        window_end=end,
        meets_minimum=meets,
        feature_keys=features,
    )


def preferred_work_window(
    events: Sequence[Activity], now: datetime, config: BehaviourConfig
) -> list[Pattern]:
    spec = config.rule(ObservationType.PREFERRED_WORK_WINDOW)
    work = [e for e in events if e.event_type in WORK_TYPES]
    out = []
    for part in PARTS_OF_DAY:
        inside = [e for e in work if config.part_of_day(e.local().hour) == part]
        if inside:
            out.append(
                _pattern(
                    ObservationType.PREFERRED_WORK_WINDOW,
                    part,
                    None,
                    inside,
                    "preferred_work_window/v1",
                    {"part_of_day": part},
                    spec,
                    now,
                    (FeatureKey.WORK_WINDOW_HIST,),
                    share=len(inside) / len(work),
                )
            )
    return out


def recurring_project_sessions(
    events: Sequence[Activity], now: datetime, config: BehaviourConfig
) -> list[Pattern]:
    spec = config.rule(ObservationType.RECURRING_PROJECT_SESSIONS)
    by_subject: dict[Subject, list[Activity]] = defaultdict(list)
    for event in events:
        for subject in event.subjects():
            by_subject[subject].append(event)
    out = []
    for subject in sorted(by_subject):
        linked = by_subject[subject]
        periods = len({e.period() for e in linked})
        out.append(
            _pattern(
                ObservationType.RECURRING_PROJECT_SESSIONS,
                "",
                subject,
                linked,
                "recurring_project_sessions/v1",
                {"periods": periods, "subject_kind": subject.kind.value},
                spec,
                now,
                (FeatureKey.PROJECT_SESSION_COUNT,),
            )
        )
    return out


def _bucket(lead_s: int) -> str:
    if lead_s >= DAY_S:
        return "before"
    if lead_s <= -DAY_S:
        return "after"
    return "due_day"


def task_completion_pattern(
    events: Sequence[Activity], now: datetime, config: BehaviourConfig
) -> list[Pattern]:
    spec = config.rule(ObservationType.TASK_COMPLETION_PATTERN)
    done = [
        e for e in events if e.event_type is ActivityType.TASK_COMPLETED and lead_of(e) is not None
    ]
    buckets: dict[str, list[Activity]] = defaultdict(list)
    for event in done:
        buckets[_bucket(lead_of(event) or 0)].append(event)
    out = []
    for variant in ("before", "due_day", "after"):
        inside = buckets.get(variant)
        if not inside:
            continue
        if variant == "due_day":
            template, params = "task_completion_due_day/v1", {}
        else:
            median = statistics.median(abs(lead_of(e) or 0) for e in inside)
            template = "task_completion_pattern/v1"
            params = {"lead_days": min(999, round(median / DAY_S)), "direction": variant}
        out.append(
            _pattern(
                ObservationType.TASK_COMPLETION_PATTERN,
                variant,
                None,
                inside,
                template,
                params,
                spec,
                now,
                (FeatureKey.TASK_COMPLETION_LEAD,),
                share=len(inside) / len(done),
            )
        )
    return out


RULES: dict[
    ObservationType, Callable[[Sequence[Activity], datetime, BehaviourConfig], list[Pattern]]
] = {
    ObservationType.PREFERRED_WORK_WINDOW: preferred_work_window,
    ObservationType.RECURRING_PROJECT_SESSIONS: recurring_project_sessions,
    ObservationType.TASK_COMPLETION_PATTERN: task_completion_pattern,
}


def evaluate(events: Sequence[Activity], now: datetime, config: BehaviourConfig) -> list[Pattern]:
    """Every rule over the window's activity."""
    window = in_window(events, now, config)
    return [p for kind in sorted(RULES) for p in RULES[kind](window, now, config)]
