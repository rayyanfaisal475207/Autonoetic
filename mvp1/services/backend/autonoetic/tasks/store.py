"""Canonical tasks: the contract view, versions, events, evidence and links to goals.

* :func:`to_contract` gives a ``tasks`` row as the ``Task`` contract (notes shortened to the
  contract's 300 characters; the row keeps Google's up to 8,192).
* :func:`add_version` appends a version and announces it with ``task.changed`` (REQ-4.16-06:
  a completion cancels pending notifications about the task).
* :func:`completion_evidence` is the evidence of a completion read from Google: a span of the
  task's current text that states it, so a provider-verified checkpoint cites what Google said
  (REQ-4.13-12).
* :func:`link` ties a task to one of the user's goals or milestones.
"""

import hashlib
from datetime import datetime
from uuid import UUID

from autonoetic_contracts.events import EventEnvelope, EventType, TaskChange, TaskChangedPayload
from autonoetic_contracts.extraction import TemporalPrecision
from autonoetic_contracts.goals import Task, TaskStatus
from autonoetic_contracts.ids import uuid7
from sqlalchemy import select
from sqlalchemy.orm import Session

from autonoetic.db.models import (
    ChunkRow,
    DocumentVersion,
    Evidence,
    GoalRow,
    MilestoneRow,
    Source,
    SourceItem,
    TaskRow,
    TaskVersionRow,
    User,
)
from autonoetic.db.outbox import add_event

CONTRACT_NOTES_MAX = 300


class TaskLinkError(ValueError):
    """The goal or milestone can't be linked to this task."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def to_contract(row: TaskRow) -> Task:
    notes = row.notes
    if notes is not None and len(notes) > CONTRACT_NOTES_MAX:
        notes = notes[: CONTRACT_NOTES_MAX - 1].rstrip() + "…"
    return Task(
        task_id=row.id,
        title=row.title,
        status=TaskStatus(row.status),
        due=row.due_date if row.due_precision == "date" else row.due_at,
        due_precision=TemporalPrecision(row.due_precision),
        completed_at=row.completed_at,
        goal_id=row.goal_id,
        milestone_id=row.milestone_id,
        source_item_id=row.source_item_id,
        provider_task_id=row.provider_task_id,
        notes=notes,
        created_at=row.created_at,
        updated_at=row.updated_at,
        row_version=row.row_version,
    )


def add_version(
    session: Session,
    row: TaskRow,
    change: TaskChange,
    now: datetime,
    *,
    provider_verified: bool,
) -> None:
    """Record ``row`` as it now is as its version ``row.row_version``, and announce it."""
    session.add(
        TaskVersionRow(
            task_id=row.id,
            version_no=row.row_version,
            user_id=row.user_id,
            change=change.value,
            status=row.status,
            due_at=row.due_at,
            due_date=row.due_date,
            due_precision=row.due_precision,
            completed_at=row.completed_at,
            etag=row.etag,
            observed_at=now,
        )
    )
    payload = TaskChangedPayload(
        task_id=row.id,
        change=change,
        status=TaskStatus(row.status),
        goal_id=row.goal_id,
        milestone_id=row.milestone_id,
        provider_verified=provider_verified,
    )
    add_event(
        session,
        EventEnvelope.create(
            event_id=uuid7(now),
            event_type=EventType.TASK_CHANGED,
            user_id=row.user_id,
            aggregate_type="task",
            aggregate_id=row.id,
            aggregate_version=row.row_version,
            occurred_at=now,
            payload=payload.to_payload(),
        ),
        created_at=now,
    )


def status_sentence(row: TaskRow) -> str:
    """The sentence of the task's text that states its status (the completion evidence)."""
    if row.status == TaskStatus.DONE.value and row.completed_at is not None:
        stamp = row.completed_at.strftime("%Y-%m-%d %H:%M UTC")
        return f"Status: completed in Google Tasks on {stamp}."
    if row.status == TaskStatus.CANCELLED.value:
        return "Status: deleted in Google Tasks."
    return "Status: not completed."


def completion_evidence(session: Session, row: TaskRow, now: datetime) -> UUID | None:
    """The evidence of the task's completion as last read from Google: the status sentence in
    its current text. ``None`` when the task is not done or its item is not in use."""
    if row.status != TaskStatus.DONE.value or row.source_item_id is None:
        return None
    item = session.get(SourceItem, row.source_item_id)
    if item is None or item.status != "active":
        return None
    version = session.scalar(
        select(DocumentVersion)
        .where(DocumentVersion.source_item_id == item.id)
        .order_by(DocumentVersion.version_no.desc())
        .limit(1)
    )
    if version is None:
        return None
    sentence = status_sentence(row)
    for chunk in session.scalars(
        select(ChunkRow)
        .where(ChunkRow.document_version_id == version.id)
        .order_by(ChunkRow.ordinal)
    ):
        start = chunk.text.find(sentence)
        if start < 0:
            continue
        end = start + len(sentence)
        found = session.scalar(
            select(Evidence.id).where(
                Evidence.chunk_id == chunk.id,
                Evidence.span_start == start,
                Evidence.span_end == end,
            )
        )
        if found is not None:
            return found
        source = session.get(Source, item.source_id)
        user = session.get(User, row.user_id)
        evidence = Evidence(
            id=uuid7(now),
            user_id=row.user_id,
            source_item_id=item.id,
            document_version_id=version.id,
            chunk_id=chunk.id,
            span_start=start,
            span_end=end,
            doc_start=chunk.char_start + start,
            doc_end=chunk.char_start + end,
            excerpt_hash="sha256:" + hashlib.sha256(sentence.encode("utf-8")).hexdigest(),
            evidence_time=row.completed_at or now,
            observed_at=now,
            source_authority="system_of_record",
            source_reliability=source.default_reliability if source is not None else 0.9,
            origin_fingerprint=item.origin_fingerprint,
            sensitivity=item.sensitivity,
            data_class=user.data_class if user is not None else "synthetic",
        )
        session.add(evidence)
        session.flush()
        return evidence.id
    return None


def link(
    session: Session,
    row: TaskRow,
    *,
    goal_id: UUID | None,
    milestone_id: UUID | None,
    now: datetime,
) -> bool:
    """Tie the task to a goal, or to a milestone (and so its goal); both None unlinks it. True
    when the link changed. A milestone's goal is the task's goal."""
    if milestone_id is not None:
        milestone = session.get(MilestoneRow, milestone_id)  # RLS: another user's is None
        if milestone is None:
            raise TaskLinkError(
                "not_found", "This milestone doesn't exist or was deleted. Reload the page."
            )
        if goal_id is not None and goal_id != milestone.goal_id:
            raise TaskLinkError("validation_failed", "the milestone belongs to another goal")
        goal_id = milestone.goal_id
    elif goal_id is not None and session.get(GoalRow, goal_id) is None:
        raise TaskLinkError("not_found", "This goal doesn't exist or was deleted. Reload the page.")
    if (row.goal_id, row.milestone_id) == (goal_id, milestone_id):
        return False
    row.goal_id, row.milestone_id = goal_id, milestone_id
    row.updated_at = max(now, row.created_at)
    row.row_version += 1
    add_version(session, row, TaskChange.UPDATED, now, provider_verified=False)
    return True
