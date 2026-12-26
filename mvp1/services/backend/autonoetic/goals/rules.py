"""The rules of goals and milestones, without a database (REQ-4.13-03, REQ-4.13-13)."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time
from enum import StrEnum
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from autonoetic_contracts.goals import GoalStatus, MilestoneStatus

MAX_MILESTONES = 100
MAX_ESTIMATE_HOURS = 1000.0  # the GoalMilestone contract's bound
MAX_TITLE = 200

OPEN = frozenset({MilestoneStatus.PLANNED, MilestoneStatus.IN_PROGRESS})
"""Milestones still to do. A proposed one is not the user's yet, so it is never overdue."""

CLOSED_GOALS = frozenset({GoalStatus.COMPLETED, GoalStatus.ABANDONED})

# The user's own moves. ``proposed`` → ``planned`` is the confirmation (REQ-4.13-03), and
# ``obsolete`` is a removed milestone.
MILESTONE_TRANSITIONS: dict[MilestoneStatus, frozenset[MilestoneStatus]] = {
    MilestoneStatus.PROPOSED: frozenset({MilestoneStatus.PLANNED}),
    MilestoneStatus.PLANNED: frozenset(
        {MilestoneStatus.IN_PROGRESS, MilestoneStatus.DONE, MilestoneStatus.SKIPPED}
    ),
    MilestoneStatus.IN_PROGRESS: frozenset(
        {MilestoneStatus.PLANNED, MilestoneStatus.DONE, MilestoneStatus.SKIPPED}
    ),
    MilestoneStatus.DONE: frozenset({MilestoneStatus.PLANNED}),  # reopened
    MilestoneStatus.SKIPPED: frozenset({MilestoneStatus.PLANNED}),
    MilestoneStatus.OBSOLETE: frozenset(),
}


class Rejection(StrEnum):
    """Why a milestone is refused. The first five are REQ-4.13-03's checks (the codes of the
    contract's ``check_milestones``, plus the estimate, which the contract cannot hold)."""

    DEPENDENCY_CYCLE = "DEPENDENCY_CYCLE"
    UNKNOWN_DEPENDENCY = "UNKNOWN_DEPENDENCY"
    OUTSIDE_GOAL_WINDOW = "OUTSIDE_GOAL_WINDOW"
    ESTIMATE_NOT_POSITIVE = "ESTIMATE_NOT_POSITIVE"
    DUPLICATE_TITLE = "DUPLICATE_TITLE"
    TITLE_MISSING = "TITLE_MISSING"
    TITLE_TOO_LONG = "TITLE_TOO_LONG"
    ESTIMATE_TOO_LARGE = "ESTIMATE_TOO_LARGE"
    DEPENDS_ON_REJECTED = "DEPENDS_ON_REJECTED"
    TOO_MANY_MILESTONES = "TOO_MANY_MILESTONES"


REASONS: dict[Rejection, str] = {
    Rejection.DEPENDENCY_CYCLE: "Its dependencies form a loop, so it could never start.",
    Rejection.UNKNOWN_DEPENDENCY: "It depends on a milestone that is not in this goal.",
    Rejection.OUTSIDE_GOAL_WINDOW: "Its date is outside the goal's dates.",
    Rejection.ESTIMATE_NOT_POSITIVE: "Its time estimate must be more than zero.",
    Rejection.DUPLICATE_TITLE: "Another milestone of this goal has the same title.",
    Rejection.TITLE_MISSING: "It has no title.",
    Rejection.TITLE_TOO_LONG: f"Its title is longer than {MAX_TITLE} characters.",
    Rejection.ESTIMATE_TOO_LARGE: f"Its estimate is over {MAX_ESTIMATE_HOURS:.0f} hours.",
    Rejection.DEPENDS_ON_REJECTED: "It depends on a milestone that was left out.",
    Rejection.TOO_MANY_MILESTONES: f"A goal has at most {MAX_MILESTONES} milestones.",
}


@dataclass(frozen=True)
class Draft:
    """A milestone to check. ``key`` names it among the others: its ID, or a reference inside
    a batch that ``depends_on`` may use before IDs exist."""

    key: str
    title: str
    due: datetime | date | None = None
    estimate_hours: float | None = None
    completion_condition: str | None = None
    depends_on: tuple[str, ...] = ()


@dataclass(frozen=True)
class Rejected:
    draft: Draft
    reasons: tuple[Rejection, ...]


@dataclass(frozen=True)
class Validation:
    accepted: tuple[Draft, ...]
    rejected: tuple[Rejected, ...]


def title_key(title: str) -> str:
    return title.strip().casefold()


def zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def local_day(value: datetime | date, time_zone: str) -> date:
    """The calendar day of a due value for the user (a date-only due has no time to shift)."""
    if isinstance(value, datetime):
        return value.astimezone(zone(time_zone)).date()
    return value


def day_start(day: date, time_zone: str) -> datetime:
    return datetime.combine(day, time(0, 0), tzinfo=zone(time_zone))


def is_due(due: datetime | date | None, now: datetime, time_zone: str) -> bool:
    """The due day has come (a date), or the due time has (a time)."""
    if due is None:
        return False
    if isinstance(due, datetime):
        return now >= due
    return local_day(now, time_zone) >= due


def is_past(due: datetime | date | None, now: datetime, time_zone: str) -> bool:
    """The due time, or the whole due day in the user's zone, has passed. An open item that is
    past its due is overdue; that is all a passed deadline ever means (REQ-4.13-13)."""
    if due is None:
        return False
    if isinstance(due, datetime):
        return now > due
    return local_day(now, time_zone) > due


def _own_reasons(
    draft: Draft, time_zone: str, window_start: date | None, window_end: date | None
) -> list[Rejection]:
    reasons: list[Rejection] = []
    if not draft.title.strip():
        reasons.append(Rejection.TITLE_MISSING)
    elif len(draft.title.strip()) > MAX_TITLE:
        reasons.append(Rejection.TITLE_TOO_LONG)
    if draft.estimate_hours is not None:
        if not draft.estimate_hours > 0:  # also refuses NaN
            reasons.append(Rejection.ESTIMATE_NOT_POSITIVE)
        elif draft.estimate_hours > MAX_ESTIMATE_HOURS:
            reasons.append(Rejection.ESTIMATE_TOO_LARGE)
    if draft.due is not None:
        day = local_day(draft.due, time_zone)
        if (window_start is not None and day < window_start) or (
            window_end is not None and day > window_end
        ):
            reasons.append(Rejection.OUTSIDE_GOAL_WINDOW)
    return reasons


def _in_cycle(edges: dict[str, tuple[str, ...]]) -> set[str]:
    """The nodes that can reach themselves."""
    found: set[str] = set()
    for start in edges:
        stack, seen = list(edges[start]), set[str]()
        while stack:
            node = stack.pop()
            if node == start:
                found.add(start)
                break
            if node not in seen:
                seen.add(node)
                stack.extend(edges.get(node, ()))
    return found


def validate(
    drafts: Sequence[Draft],
    *,
    existing: Iterable[Draft] = (),
    time_zone: str,
    window_start: date | None = None,
    window_end: date | None = None,
) -> Validation:
    """Check milestones against each other, the goal's live milestones (``existing``, already
    valid) and the goal's dates. Each refused one keeps every reason found; the rest stand on
    their own, so one bad proposal never loses the others."""
    kept = {d.key: d for d in existing}
    reasons: dict[int, list[Rejection]] = {}
    titles = {title_key(d.title) for d in kept.values()}
    edges = {key: d.depends_on for key, d in kept.items()}
    keys = set(kept) | {d.key for d in drafts}
    for index, draft in enumerate(drafts):
        own = _own_reasons(draft, time_zone, window_start, window_end)
        key = title_key(draft.title)
        if key and key in titles:
            own.append(Rejection.DUPLICATE_TITLE)
        if any(d not in keys for d in draft.depends_on):
            own.append(Rejection.UNKNOWN_DEPENDENCY)
        if len(kept) + index >= MAX_MILESTONES:
            own.append(Rejection.TOO_MANY_MILESTONES)
        if not own:  # a refused milestone does not take its title from the next one
            titles.add(key)
        reasons[index] = own
        edges[draft.key] = draft.depends_on
    looping = _in_cycle(edges)
    for index, draft in enumerate(drafts):
        if draft.key in looping:
            reasons[index].append(Rejection.DEPENDENCY_CYCLE)
    # What depends on a refused milestone cannot stand either; repeat until nothing changes.
    refused = {drafts[i].key for i, found in reasons.items() if found}
    changed = True
    while changed:
        changed = False
        for index, draft in enumerate(drafts):
            if not reasons[index] and any(d in refused for d in draft.depends_on):
                reasons[index].append(Rejection.DEPENDS_ON_REJECTED)
                refused.add(draft.key)
                changed = True
    return Validation(
        accepted=tuple(d for i, d in enumerate(drafts) if not reasons[i]),
        rejected=tuple(Rejected(d, tuple(reasons[i])) for i, d in enumerate(drafts) if reasons[i]),
    )
