"""A Google task resource → the canonical task's fields. Pure, no database.

* ``due``: Google keeps only the date and sends midnight UTC (``2026-03-27T00:00:00.000Z``).
  The date is kept as a ``date`` with precision ``date``; its time carries no information and
  is never used (REQ-4.6-02). A ``due`` with any other time of day is still read as that UTC
  date, because Google's API reference says the time portion is discarded on write.
* ``status``: ``completed`` with a ``completed`` time is ``done``; ``completed`` without one is
  refused as malformed (a completion is never invented). Anything else is ``open``.
* A deleted task is handled by the sink (``cancelled``), never here.
"""

from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

from autonoetic_contracts.events import TaskChange
from autonoetic_contracts.extraction import TemporalPrecision
from autonoetic_contracts.goals import TaskStatus

TITLE_MAX = 200
NOTES_MAX = 8192  # Google's own limit on notes
UNTITLED = "(untitled task)"


class TaskFormatError(ValueError):
    """A task resource the connector cannot read as a task."""


@dataclass(frozen=True)
class TaskFields:
    provider_task_id: str
    title: str
    notes: str | None
    status: TaskStatus
    due_date: date | None
    completed_at: datetime | None
    updated: datetime | None
    parent: str | None
    position: str | None
    hidden: bool

    @property
    def due_precision(self) -> TemporalPrecision:
        return TemporalPrecision.DATE if self.due_date is not None else TemporalPrecision.NONE


def _time(value: Any, name: str) -> datetime | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise TaskFormatError(f"{name} is not a time")
    try:
        moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise TaskFormatError(f"{name} is not RFC 3339") from exc
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def due_date_of(value: Any) -> date | None:
    """The date of Google's ``due`` (REQ-4.6-02): the UTC date, no time ever kept."""
    moment = _time(value, "due")
    return moment.astimezone(UTC).date() if moment is not None else None


def _text(value: Any, limit: int) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    return text[:limit] if text else None


def normalize_task(raw: dict[str, Any]) -> TaskFields:
    task_id = raw.get("id")
    if not isinstance(task_id, str) or not task_id:
        raise TaskFormatError("task without an id")
    completed = _time(raw.get("completed"), "completed")
    if raw.get("status") == "completed":
        if completed is None:
            raise TaskFormatError("a completed task without its completion time")
        status = TaskStatus.DONE
    else:
        status, completed = TaskStatus.OPEN, None
    parent, position = raw.get("parent"), raw.get("position")
    return TaskFields(
        provider_task_id=task_id,
        title=_text(raw.get("title"), TITLE_MAX) or UNTITLED,
        notes=_text(raw.get("notes"), NOTES_MAX),
        status=status,
        due_date=due_date_of(raw.get("due")),
        completed_at=completed,
        updated=_time(raw.get("updated"), "updated"),
        parent=parent if isinstance(parent, str) and 0 < len(parent) <= 128 else None,
        position=position if isinstance(position, str) and len(position) <= 64 else None,
        hidden=raw.get("hidden") is True,
    )


@dataclass(frozen=True)
class Previous:
    """What the canonical task was before this version."""

    status: TaskStatus
    due_date: date | None
    due_at: datetime | None


def change_of(previous: Previous | None, status: TaskStatus, due: date | None) -> TaskChange:
    """The kind of the new version (``task.changed``'s ``change``)."""
    if previous is None:
        return TaskChange.CREATED
    if status is not previous.status:
        if status is TaskStatus.DONE:
            return TaskChange.COMPLETED
        if status is TaskStatus.CANCELLED:
            return TaskChange.CANCELLED
        return TaskChange.REOPENED
    if due != previous.due_date or previous.due_at is not None:
        return TaskChange.DUE_CHANGED
    return TaskChange.UPDATED
