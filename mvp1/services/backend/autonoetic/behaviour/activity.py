"""What features and rules read: activity events, subjects and periods. Pure, no database.

A *subject* is ``None`` (the user) or one of the user's own goals or projects, never a person
(REQ-4.14-09). A *period* is an ISO week in the user's time zone.
"""

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from autonoetic_contracts.behaviour import (
    ActivityType,
    BehaviourSubject,
    BehaviourSubjectKind,
    DurationKind,
)

Period = tuple[int, int]  # ISO year, ISO week

# Activity the user did themselves, at the time it was recorded: what a work window is made
# of. A calendar event is a scheduled time, not work, and counts only toward calendar load.
WORK_TYPES = frozenset(
    {
        ActivityType.DOC_REVISED,
        ActivityType.TASK_COMPLETED,
        ActivityType.APP_SESSION,
        ActivityType.CODE_COMMIT_PUSHED,
        ActivityType.CODE_PR_OPENED,
        ActivityType.CODE_PR_MERGED,
        ActivityType.CODE_ISSUE_CLOSED,
    }
)


@dataclass(frozen=True, order=True)
class Subject:
    kind: BehaviourSubjectKind
    id: UUID

    @property
    def key(self) -> str:
        return f"{self.kind.value}:{self.id}"

    def contract(self) -> BehaviourSubject:
        return BehaviourSubject(kind=self.kind, id=self.id)


def subject_key(subject: Subject | None) -> str:
    return "user" if subject is None else subject.key


def subject_columns(subject: Subject | None) -> dict[str, Any]:
    """The subject's columns in every behaviour table."""
    return {
        "subject_kind": subject.kind.value if subject else None,
        "subject_goal_id": subject.id if subject and subject.kind.value == "goal" else None,
        "subject_project_id": subject.id if subject and subject.kind.value == "project" else None,
        "subject_key": subject_key(subject),
    }


def subject_of(kind: str | None, goal_id: UUID | None, project_id: UUID | None) -> Subject | None:
    if kind == BehaviourSubjectKind.GOAL.value and goal_id is not None:
        return Subject(BehaviourSubjectKind.GOAL, goal_id)
    if kind == BehaviourSubjectKind.PROJECT.value and project_id is not None:
        return Subject(BehaviourSubjectKind.PROJECT, project_id)
    return None


@dataclass(frozen=True)
class Activity:
    """One stored activity event, as features and rules see it."""

    id: UUID
    event_type: ActivityType
    occurred_at: datetime
    user_tz: str
    duration_kind: DurationKind = DurationKind.NONE
    duration_s: int | None = None
    goal_id: UUID | None = None
    project_entity_id: UUID | None = None
    source_item_id: UUID | None = None
    attributes: dict[str, Any] = field(default_factory=dict)
    task_id: UUID | None = None

    def local(self) -> datetime:
        return self.occurred_at.astimezone(ZoneInfo(self.user_tz))

    def period(self) -> Period:
        year, week, _ = self.local().isocalendar()
        return (year, week)

    def subjects(self) -> list[Subject]:
        found = []
        if self.goal_id is not None:
            found.append(Subject(BehaviourSubjectKind.GOAL, self.goal_id))
        if self.project_entity_id is not None:
            found.append(Subject(BehaviourSubjectKind.PROJECT, self.project_entity_id))
        return found


def week_start(period: Period, zone: str) -> datetime:
    """Monday 00:00 of the ISO week, in the zone (an aware datetime)."""
    monday = date.fromisocalendar(period[0], period[1], 1)
    return datetime(monday.year, monday.month, monday.day, tzinfo=ZoneInfo(zone))


def period_window(first: Period, last: Period, zone: str) -> tuple[datetime, datetime, int]:
    """From the start of the first week to the end of the last, and how many weeks that is."""
    start = week_start(first, zone)
    end_monday = week_start(last, zone)
    following = end_monday.date() + timedelta(days=7)
    end = datetime(following.year, following.month, following.day, tzinfo=ZoneInfo(zone))
    weeks = round((end_monday.date() - start.date()).days / 7) + 1
    return start, end, weeks


def weeks_until(start: datetime, now: datetime) -> int:
    """Whole weeks from ``start`` to ``now``, counting a part week: the "last N weeks"."""
    days = max(0, (now - start).days)
    return max(1, -(-(days + 1) // 7))
