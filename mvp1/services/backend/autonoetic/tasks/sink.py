"""Canonical sink for Google Tasks items (the ``Sink`` the sync runner calls per item).

Inside the run's tenant transaction, one item becomes:

* a ``source_items`` row (kind ``task``), idempotent on the Google task ID and its etag;
* a ``tasks`` row with the date-only due kept as a date (REQ-4.6-02), and a ``task_versions``
  row for every new version, announced with ``task.changed``;
* when the task's text changed, a new ``document_versions`` row with its chunks: the title, the
  notes, the status and the due date, so a task is searchable and its completion citable. Task
  text is not sent to extraction (a task is already a structured record);
* ``source_item.changed`` / ``source_item.deleted`` outbox events;
* for a completion: the linked milestone finished as provider-verified, and the completion
  recorded as behaviour activity (``tasks/hooks.py``).

A task Google reports ``deleted`` (REQ-4.6-03) cancels the canonical task and marks its item
``deleted_at_provider``, so it leaves retrieval and planning at once and pending notifications
about it are cancelled; the rows stay until the user deletes the item or disconnects with
deletion (the deletion cascade). A deleted task never seen before is not stored.
"""

import hashlib
from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

from autonoetic_contracts.connectors import SourceItemEnvelope
from autonoetic_contracts.events import EventEnvelope, EventType, TaskChange
from autonoetic_contracts.goals import TaskStatus
from autonoetic_contracts.ids import uuid7
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from autonoetic.db.models import DocumentVersion, SourceItem, TaskRow
from autonoetic.db.outbox import add_event
from autonoetic.parsing.chunker import chunk_document
from autonoetic.parsing.model import Block, BlockKind, ParsedDocument
from autonoetic.parsing.service import record_parse_result
from autonoetic.tasks.hooks import after_change
from autonoetic.tasks.normalize import (
    Previous,
    TaskFields,
    TaskFormatError,
    change_of,
    normalize_task,
)
from autonoetic.tasks.store import add_version, status_sentence


@dataclass
class TasksSink:
    user_id: UUID
    source_id: UUID
    data_class: str
    sensitivity: str
    now: datetime
    seen: set[str] = field(default_factory=set)
    unreadable: list[str] = field(default_factory=list)
    changes: list[tuple[UUID, TaskChange]] = field(default_factory=list)

    def __call__(self, session: Session, item: SourceItemEnvelope) -> bool:
        self.seen.add(item.provider_item_id)
        row = session.scalar(
            select(SourceItem).where(
                SourceItem.source_id == self.source_id,
                SourceItem.provider_item_id == item.provider_item_id,
            )
        )
        if item.deleted:
            return cancel(session, row, self.now, self.changes) if row is not None else False
        try:
            fields = normalize_task(dict(item.structured or {}))
        except TaskFormatError:
            self.unreadable.append(item.provider_item_id)
            return False
        if (
            row is not None
            and row.status == "active"
            and row.provider_version == item.provider_version
        ):
            return False  # redelivery (the cursor's overlap) or unchanged
        row = self._upsert_item(session, row, item, fields)
        task, change = self._upsert_task(session, row, item, fields)
        self._describe(session, row, task)
        emit_item_event(session, EventType.SOURCE_ITEM_CHANGED, row, self.now)
        if change is not None:
            self.changes.append((task.id, change))
            after_change(session, task, change, self.now)
        return True

    # --- pieces -------------------------------------------------------------------------------

    def _upsert_item(
        self, session: Session, row: SourceItem | None, item: SourceItemEnvelope, fields: TaskFields
    ) -> SourceItem:
        if row is None:
            row = SourceItem(
                id=uuid7(self.now),
                user_id=self.user_id,
                source_id=self.source_id,
                provider_item_id=item.provider_item_id,
                item_kind="task",
                title=fields.title[:255],
                provider_version=item.provider_version,
                provider_modified_at=item.provider_modified_at,
                first_seen_at=self.now,
                last_seen_at=self.now,
                status="active",
                privacy_level=item.privacy_level.value,
                sensitivity=self.sensitivity,
                origin_fingerprint=item.origin_fingerprint,
                data_class=self.data_class,
                row_version=1,
            )
            session.add(row)
            session.flush()
            return row
        row.title = fields.title[:255]
        row.provider_version = item.provider_version
        row.provider_modified_at = item.provider_modified_at
        row.last_seen_at = self.now
        row.status = "active"  # restored at Google, or simply changed
        row.row_version += 1
        return row

    def _upsert_task(
        self, session: Session, item: SourceItem, envelope: SourceItemEnvelope, fields: TaskFields
    ) -> tuple[TaskRow, TaskChange | None]:
        task = session.scalar(select(TaskRow).where(TaskRow.source_item_id == item.id))
        previous = (
            Previous(TaskStatus(task.status), task.due_date, task.due_at)
            if task is not None
            else None
        )
        change = change_of(previous, fields.status, fields.due_date)
        values = {
            "provider_parent_id": fields.parent,
            "title": fields.title,
            "notes": fields.notes,
            "status": fields.status.value,
            "due_at": None,
            "due_date": fields.due_date,
            "due_precision": fields.due_precision.value,
            "completed_at": fields.completed_at,
            "hidden": fields.hidden,
            "position": fields.position,
        }
        stamps: dict[str, object] = {
            "etag": envelope.provider_version,
            "provider_updated_at": fields.updated,
        }
        if task is None:
            task = TaskRow(
                id=uuid7(self.now),
                user_id=self.user_id,
                source_id=self.source_id,
                source_item_id=item.id,
                provider_task_id=fields.provider_task_id,
                created_at=self.now,
                updated_at=self.now,
                row_version=1,
                **values,
                **stamps,
            )
            session.add(task)
            session.flush()
            add_version(session, task, change, self.now, provider_verified=True)
            return task, change
        for key, stamp in stamps.items():
            setattr(task, key, stamp)
        if all(getattr(task, key) == value for key, value in values.items()):
            return task, None  # a new etag for a change nothing here keeps (a link, a field)
        for key, value in values.items():
            setattr(task, key, value)
        task.updated_at = max(self.now, task.created_at)
        task.row_version += 1
        add_version(session, task, change, self.now, provider_verified=True)
        return task, change

    def _describe(self, session: Session, item: SourceItem, task: TaskRow) -> None:
        """Version the task's text (title, notes, status, due); chunk it under its title."""
        lines = [status_sentence(task)]
        if task.due_date is not None:
            lines.append(f"Due: {task.due_date.isoformat()} (date only).")
        paragraphs = [p for p in (task.notes or "").split("\n\n") if p.strip()]
        text = "\n\n".join([task.title, *paragraphs, " ".join(lines)])
        digest = "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()
        current = session.scalar(
            select(DocumentVersion)
            .where(DocumentVersion.source_item_id == item.id)
            .order_by(DocumentVersion.version_no.desc())
            .limit(1)
        )
        if current is not None and current.content_hash == digest:
            return
        number = (
            session.scalar(
                select(func.max(DocumentVersion.version_no)).where(
                    DocumentVersion.source_item_id == item.id
                )
            )
            or 0
        ) + 1
        version = DocumentVersion(
            id=uuid7(self.now),
            user_id=self.user_id,
            source_item_id=item.id,
            version_no=number,
            artifact_id=None,
            provider_revision_id=task.etag,
            content_hash=digest,
            parse_status="parsing",
            ocr_used=False,
            searchable=False,
            created_at=self.now,
            updated_at=self.now,
        )
        session.add(version)
        session.flush()
        blocks = [Block(BlockKind.HEADING, task.title, level=1)]
        blocks += [Block(BlockKind.PARAGRAPH, p) for p in paragraphs]
        blocks.append(Block(BlockKind.PARAGRAPH, " ".join(lines)))
        chunks = chunk_document(ParsedDocument(tuple(blocks)), version.id)
        record_parse_result(
            session,
            version,
            status="parsed",
            chunks=chunks,
            error_code=None,
            page_count=None,
            now=self.now,
            announce_parsed=False,
        )


def cancel(
    session: Session,
    item: SourceItem,
    now: datetime,
    changes: list[tuple[UUID, TaskChange]] | None = None,
) -> bool:
    """Google deleted the task (REQ-4.6-03), or stopped returning it: the item leaves use and
    the canonical task is cancelled, as a new version."""
    if item.status != "active":
        return False
    item.status = "deleted_at_provider"
    item.last_seen_at = now
    item.row_version += 1
    task = session.scalar(select(TaskRow).where(TaskRow.source_item_id == item.id))
    if task is not None and task.status != TaskStatus.CANCELLED.value:
        task.status, task.completed_at = TaskStatus.CANCELLED.value, None
        task.updated_at = max(now, task.created_at)
        task.row_version += 1
        add_version(session, task, TaskChange.CANCELLED, now, provider_verified=True)
        if changes is not None:
            changes.append((task.id, TaskChange.CANCELLED))
    emit_item_event(session, EventType.SOURCE_ITEM_DELETED, item, now)
    return True


def emit_item_event(
    session: Session, event_type: EventType, row: SourceItem, now: datetime
) -> None:
    add_event(
        session,
        EventEnvelope.create(
            event_id=uuid7(now),
            event_type=event_type,
            user_id=row.user_id,
            aggregate_type="source_item",
            aggregate_id=row.id,
            aggregate_version=row.row_version,
            occurred_at=now,
            payload={"source_item_id": str(row.id), "item_kind": "task"},
        ),
        created_at=now,
    )
