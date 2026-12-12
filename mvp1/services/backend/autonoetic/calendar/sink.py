"""Canonical sink for Google Calendar items (the ``Sink`` the sync runner calls per item).

Inside the run's tenant transaction, one item becomes:

* a ``source_items`` row (kind ``calendar_event``), idempotent on provider item ID and etag;
* a ``calendar_events`` row with the normalized times, status and recurrence;
* ``identity_observations`` for the organizer and attendees, exactly as given, then identity
  resolution's mention intake over them (MVP2 1);
* when the description changed, a new ``document_versions`` row (no artifact) with its chunks,
  so descriptions are searchable evidence and the previous description stops being current;
* ``source_item.changed`` / ``source_item.deleted`` and ``chunks.created`` outbox events.

A provider cancellation of a one-off event marks the item ``deleted_at_provider`` and the
event ``cancelled``: it is no longer eligible for retrieval, but the row stays until the user
deletes or disconnects with deletion. One-off events that ended before the minimization window
are not stored at all.
"""

import hashlib
from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

from autonoetic_contracts.connectors import SourceItemEnvelope
from autonoetic_contracts.events import EventEnvelope, EventType
from autonoetic_contracts.ids import uuid7
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from autonoetic.calendar.normalize import EventFields, EventFormatError, normalize_event
from autonoetic.db.models import CalendarEvent, DocumentVersion, IdentityObservation, SourceItem
from autonoetic.db.outbox import add_event
from autonoetic.identity.resolver import intake_item
from autonoetic.parsing.chunker import chunk_document
from autonoetic.parsing.model import Block, BlockKind, ParsedDocument
from autonoetic.parsing.service import record_parse_result

UNTITLED = "(no title)"
CANCELLED_OCCURRENCE = "(cancelled occurrence)"


@dataclass
class CalendarSink:
    user_id: UUID
    source_id: UUID
    data_class: str
    sensitivity: str
    default_tz: str | None
    window_start: datetime
    now: datetime
    seen: set[str] = field(default_factory=set)
    skipped_outside_window: int = 0
    unreadable: list[str] = field(default_factory=list)

    def __call__(self, session: Session, item: SourceItemEnvelope) -> bool:
        self.seen.add(item.provider_item_id)
        row = session.scalar(
            select(SourceItem).where(
                SourceItem.source_id == self.source_id,
                SourceItem.provider_item_id == item.provider_item_id,
            )
        )
        if item.deleted:
            return self._cancel(session, row)
        try:
            fields = normalize_event(item.structured or {}, self.default_tz)
        except (EventFormatError, KeyError):
            self.unreadable.append(item.provider_item_id)
            return False
        if row is None and fields.ends_before(self.window_start):
            self.skipped_outside_window += 1
            return False
        if (
            row is not None
            and row.status == "active"
            and row.provider_version == item.provider_version
        ):
            return False  # redelivery or unchanged
        row = self._upsert_item(session, row, item, fields)
        self._upsert_event(session, row, item, fields)
        self._replace_observations(session, row, item)
        self._describe(session, row, fields, item.provider_version)
        emit_item_event(session, EventType.SOURCE_ITEM_CHANGED, row, self.now)
        return True

    # --- pieces -------------------------------------------------------------------------------

    def _cancel(self, session: Session, row: SourceItem | None) -> bool:
        if row is None or row.status != "active":
            return False
        row.status = "deleted_at_provider"
        row.last_seen_at = self.now
        row.row_version += 1
        event = session.scalar(select(CalendarEvent).where(CalendarEvent.source_item_id == row.id))
        if event is not None:
            event.status, event.updated_at = "cancelled", self.now
            event.row_version += 1
        emit_item_event(session, EventType.SOURCE_ITEM_DELETED, row, self.now)
        return True

    def _upsert_item(
        self,
        session: Session,
        row: SourceItem | None,
        item: SourceItemEnvelope,
        fields: EventFields,
    ) -> SourceItem:
        title = fields.title or (CANCELLED_OCCURRENCE if fields.status == "cancelled" else UNTITLED)
        if row is None:
            row = SourceItem(
                id=uuid7(self.now),
                user_id=self.user_id,
                source_id=self.source_id,
                provider_item_id=item.provider_item_id,
                item_kind="calendar_event",
                title=title[:255],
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
        row.title = title[:255]
        row.provider_version = item.provider_version
        row.provider_modified_at = item.provider_modified_at
        row.last_seen_at = self.now
        row.status = "active"  # restored at the provider, or simply changed
        row.row_version += 1
        return row

    def _upsert_event(
        self, session: Session, row: SourceItem, item: SourceItemEnvelope, fields: EventFields
    ) -> None:
        event = session.scalar(select(CalendarEvent).where(CalendarEvent.source_item_id == row.id))
        values = {
            "status": fields.status,
            "title": fields.title,
            "location": fields.location,
            "all_day": fields.all_day,
            "start_at": fields.start.instant if fields.start else None,
            "end_at": fields.end.instant if fields.end else None,
            "start_date": fields.start.day if fields.start else None,
            "end_date": fields.end.day if fields.end else None,
            "time_zone": fields.start.time_zone if fields.start else self.default_tz,
            "recurrence": list(fields.recurrence),
            "recurring_event_id": fields.recurring_event_id,
            "original_start_at": fields.original_start.instant if fields.original_start else None,
            "original_start_date": fields.original_start.day if fields.original_start else None,
            "ical_uid": fields.ical_uid,
            "transparency": fields.transparency,
            "visibility": fields.visibility,
            "etag": item.provider_version,
            "provider_updated_at": fields.updated,
            "updated_at": self.now,
        }
        if event is None:
            session.add(
                CalendarEvent(
                    id=uuid7(self.now),
                    user_id=self.user_id,
                    source_id=self.source_id,
                    source_item_id=row.id,
                    provider_event_id=fields.provider_event_id,
                    row_version=1,
                    **values,
                )
            )
            return
        for key, value in values.items():
            setattr(event, key, value)
        event.row_version += 1

    def _replace_observations(
        self, session: Session, row: SourceItem, item: SourceItemEnvelope
    ) -> None:
        session.execute(
            delete(IdentityObservation).where(IdentityObservation.source_item_id == row.id)
        )
        for person in item.participants:
            session.add(
                IdentityObservation(
                    id=uuid7(self.now),
                    user_id=self.user_id,
                    source_item_id=row.id,
                    role=person.role.value,
                    email=person.email,
                    display_name=person.display_name,
                    response_status=person.response_status,
                    is_self=person.is_self,
                    observed_at=self.now,
                )
            )
        session.flush()
        # Identity resolution reads the observations just written (MVP2 1, REQ-4.8-01).
        intake_item(session, self.user_id, row.id, self.now)

    def _describe(
        self, session: Session, row: SourceItem, fields: EventFields, etag: str | None
    ) -> None:
        """Version the description; chunk it with the event title as its heading."""
        text = fields.description
        digest = "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()
        current = session.scalar(
            select(DocumentVersion)
            .where(DocumentVersion.source_item_id == row.id)
            .order_by(DocumentVersion.version_no.desc())
            .limit(1)
        )
        if (current is None and not text) or (
            current is not None and current.content_hash == digest
        ):
            return
        number = (
            session.scalar(
                select(func.max(DocumentVersion.version_no)).where(
                    DocumentVersion.source_item_id == row.id
                )
            )
            or 0
        ) + 1
        version = DocumentVersion(
            id=uuid7(self.now),
            user_id=self.user_id,
            source_item_id=row.id,
            version_no=number,
            artifact_id=None,
            provider_revision_id=etag,
            content_hash=digest,
            parse_status="parsing",
            ocr_used=False,
            searchable=False,
            created_at=self.now,
            updated_at=self.now,
        )
        session.add(version)
        session.flush()
        chunks = []
        if text:
            blocks = [Block(BlockKind.HEADING, fields.title or UNTITLED, level=1)]
            blocks += [Block(BlockKind.PARAGRAPH, p) for p in text.split("\n\n") if p.strip()]
            chunks = chunk_document(ParsedDocument(tuple(blocks)), version.id)
        record_parse_result(
            session,
            version,
            status="parsed",
            chunks=chunks,
            error_code=None if chunks else "no_text",
            page_count=None,
            now=self.now,
        )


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
            payload={"source_item_id": str(row.id), "item_kind": "calendar_event"},
        ),
        created_at=now,
    )
