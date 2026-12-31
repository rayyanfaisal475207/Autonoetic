"""Canonical sink for Gmail messages (the ``Sink`` the sync runner calls per item).

Inside the run's tenant transaction, one Gmail item becomes:

* a ``source_items`` row (kind ``email_message``), titled with the subject, and its
  ``gmail_messages`` row (message and thread IDs, ``Message-ID``, labels, ``historyId``);
* for a message read in full: one ``document_versions`` row whose artifact is the kept message
  (JSON, ``GMAIL_MIME``), and a ``source_item.changed`` event naming it, so the normal pipeline
  parses it with ``email.from_gmail``, chunks, embeds and extracts it, and writes its identity
  observations, exactly as for an ``.eml`` upload. A message never changes, so it has one
  version; reading it again stores nothing new;
* with attachments on: each allowed attachment (PDF, DOCX, TXT up to 10 MB) as its own item (a
  file) tied to its message (``gmail_attachments``), validated like an upload;
* a label change: the message's labels and one ``gmail_label_history`` row per label added or
  removed. With no selected label left, the message and its attachments are excluded at once
  and due for deletion after the grace period; with one again, they are used again
  (``gmail/labels.py``);
* a message deleted in Gmail: a provider deletion (``deleted_at_provider``), no tombstone.

An item the user asked to delete (``deleted``) is never touched again.
"""

import hashlib
import json
from collections.abc import Mapping, Set
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from autonoetic_contracts.connectors import SourceItemEnvelope
from autonoetic_contracts.events import EventEnvelope, EventType
from autonoetic_contracts.ids import uuid7
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from autonoetic.commitments.evidence import reply_sent
from autonoetic.connectors.gmail.connector import AttachmentContent, FetchedMessage
from autonoetic.db.models import (
    Artifact,
    DocumentVersion,
    GmailAttachment,
    GmailLabelChange,
    GmailMessage,
    SourceItem,
)
from autonoetic.db.outbox import add_event
from autonoetic.email import EmailParseError, from_gmail
from autonoetic.gmail.labels import follow_labels, provider_deletion
from autonoetic.ingestion.inspect import GMAIL_MIME, UploadRejectedError, inspect_upload
from autonoetic.ingestion.objects import ObjectStore

GMAIL_ORIGIN = "gmail"
NO_SUBJECT = "(no subject)"


def gmail_object_key(user_id: UUID, item_id: UUID, sha256: str) -> str:
    """Per item, so two items with the same bytes never share (and never delete) an object."""
    return f"users/{user_id}/gmail/{item_id}/{sha256}"


@dataclass
class GmailSink:
    user_id: UUID
    source_id: UUID
    data_class: str
    sensitivity: str
    objects: ObjectStore
    messages: Mapping[str, FetchedMessage]  # what the connector read in full this run
    selected: Set[str]  # the selected label IDs
    now: datetime
    grace: timedelta = timedelta(days=30)
    new_versions: list[UUID] = field(default_factory=list)

    def __call__(self, session: Session, item: SourceItemEnvelope) -> bool:
        row = session.scalar(
            select(SourceItem).where(
                SourceItem.source_id == self.source_id,
                SourceItem.provider_item_id == item.provider_item_id,
            )
        )
        if row is not None and row.status == "deleted":
            return False  # the user deleted it; the deletion coordinator owns it now
        if item.deleted:
            return row is not None and provider_deletion(session, row, self.now)
        meta = item.structured or {}
        fetched = self.messages.get(item.provider_item_id) if meta.get("content") else None
        message = session.get(GmailMessage, row.id) if row is not None else None
        if row is None or message is None:
            if fetched is None:
                return False  # labels of a message this mailbox never stored: nothing to do
            row, message = self._new_message(session, item, meta, fetched)
            return True
        return self._labels(session, row, message, meta)

    # --- a new message ------------------------------------------------------------------------

    def _new_message(
        self,
        session: Session,
        item: SourceItemEnvelope,
        meta: Mapping[str, Any],
        fetched: FetchedMessage,
    ) -> tuple[SourceItem, GmailMessage]:
        try:
            parsed = from_gmail(json.loads(fetched.document))
            subject, header_id = parsed.subject, parsed.message_id
        except (EmailParseError, ValueError):
            subject, header_id = "", None  # the parser records the failure on the version
        row = self._item(
            item.provider_item_id,
            "email_message",
            (subject or NO_SUBJECT)[:255],
            item.provider_version,
            item.provider_modified_at,
            item.origin_fingerprint,
        )
        session.add(row)
        session.flush()
        labels = [lb for lb in meta.get("labelIds", []) if isinstance(lb, str)]
        message = GmailMessage(
            source_item_id=row.id,
            user_id=self.user_id,
            source_id=self.source_id,
            message_id=item.provider_item_id,
            thread_id=str(meta.get("threadId")),
            header_message_id=header_id[:998] if header_id else None,
            label_ids=labels,
            history_id=meta.get("historyId") if isinstance(meta.get("historyId"), int) else None,
            internal_at=item.provider_modified_at,
            excluded_at=None,
            delete_after=None,
            updated_at=self.now,
            row_version=1,
        )
        session.add(message)
        session.flush()
        self._version(
            session, row, fetched.document, GMAIL_MIME, f"gmail-{row.provider_item_id}.json", None
        )
        for attachment in fetched.attachments:
            self._attachment(session, row, attachment)
        # A reply the user sent settles their commitments from that thread (MVP3 M3-18).
        reply_sent(session, message, self.now)
        return row, message

    def _item(
        self,
        provider_item_id: str,
        kind: str,
        title: str,
        version: str | None,
        modified: datetime | None,
        fingerprint: str,
    ) -> SourceItem:
        return SourceItem(
            id=uuid7(self.now),
            user_id=self.user_id,
            source_id=self.source_id,
            provider_item_id=provider_item_id,
            item_kind=kind,
            title=title.strip() or NO_SUBJECT,
            provider_version=version,
            provider_modified_at=modified,
            first_seen_at=self.now,
            last_seen_at=self.now,
            status="active",
            privacy_level="full",
            sensitivity=self.sensitivity,
            origin_fingerprint=fingerprint[:256],
            data_class=self.data_class,
            row_version=1,
        )

    def _attachment(
        self, session: Session, message: SourceItem, content: AttachmentContent
    ) -> None:
        provider_id = f"{message.provider_item_id}/{content.part_id}"
        row = self._item(
            provider_id,
            "file",
            content.filename[:255],
            None,
            message.provider_modified_at,
            f"gmail:{provider_id}",
        )
        session.add(row)
        session.flush()
        status, reason = (
            content.status,
            "attachment_over_10mb" if content.status == "too_large" else None,
        )
        if content.status == "fetched" and content.data is not None:
            try:
                inspection = inspect_upload(content.data, content.filename)
            except UploadRejectedError as exc:
                status = "too_large" if exc.code.value == "payload_too_large" else "unsupported"
                reason = exc.code.value
            else:
                self._version(
                    session,
                    row,
                    content.data,
                    inspection.mime,
                    inspection.filename,
                    inspection.page_count,
                )
        session.add(
            GmailAttachment(
                source_item_id=row.id,
                user_id=self.user_id,
                message_item_id=message.id,
                part_id=content.part_id,
                mime_type=content.mime_type,
                size_bytes=content.size,
                status=status,
                reason=reason,
                updated_at=self.now,
            )
        )

    def _version(
        self,
        session: Session,
        row: SourceItem,
        data: bytes,
        mime: str,
        filename: str,
        page_count: int | None,
    ) -> None:
        sha = hashlib.sha256(data).hexdigest()
        artifact = session.scalar(
            select(Artifact).where(Artifact.source_item_id == row.id, Artifact.sha256 == sha)
        )
        if artifact is not None:
            return  # the same content again: nothing new
        key = gmail_object_key(self.user_id, row.id, sha)
        self.objects.put(key, data)  # before commit: a failed commit leaves an orphan only
        artifact = Artifact(
            id=uuid7(self.now),
            user_id=self.user_id,
            source_item_id=row.id,
            object_key=key,
            mime=mime,
            size_bytes=len(data),
            sha256=sha,
            original_filename=filename[:255],
            created_at=self.now,
            origin=GMAIL_ORIGIN,
        )
        session.add(artifact)
        session.flush()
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
            artifact_id=artifact.id,
            provider_revision_id=row.provider_version,
            content_hash=f"sha256:{sha}",
            parse_status="queued",
            page_count=page_count,
            ocr_used=False,
            searchable=False,
            created_at=self.now,
            updated_at=self.now,
        )
        session.add(version)
        session.flush()
        row.content_hash = f"sha256:{sha}"
        row.row_version += 1
        self.new_versions.append(version.id)
        add_event(
            session,
            EventEnvelope.create(
                event_id=uuid7(self.now),
                event_type=EventType.SOURCE_ITEM_CHANGED,
                user_id=self.user_id,
                aggregate_type="source_item",
                aggregate_id=row.id,
                aggregate_version=row.row_version,
                occurred_at=self.now,
                payload={
                    "document_version_id": str(version.id),
                    "version_no": number,
                    "mime": mime,
                },
            ),
            created_at=self.now,
        )

    # --- labels -------------------------------------------------------------------------------

    def _labels(
        self, session: Session, row: SourceItem, message: GmailMessage, meta: Mapping[str, Any]
    ) -> bool:
        """New labels for a stored message: the full list when Gmail gave it, otherwise the
        selected labels it was listed under (its other labels as they were)."""
        carried = {lb for lb in meta.get("selectedLabelIds", []) if isinstance(lb, str)}
        if isinstance(meta.get("labelIds"), list):
            labels = [lb for lb in meta["labelIds"] if isinstance(lb, str)]
        else:
            labels = sorted((set(message.label_ids) - set(self.selected)) | carried)
        history = meta.get("historyId") if isinstance(meta.get("historyId"), int) else None
        row.last_seen_at = self.now
        if sorted(labels) == sorted(message.label_ids):
            return follow_labels(session, row, message, self.selected, self.now, self.grace)
        before, after = set(message.label_ids), set(labels)
        for label_id, change in [(lb, "added") for lb in sorted(after - before)] + [
            (lb, "removed") for lb in sorted(before - after)
        ]:
            session.add(
                GmailLabelChange(
                    id=uuid7(self.now),
                    user_id=self.user_id,
                    source_item_id=row.id,
                    label_id=label_id,
                    change=change,
                    observed_at=self.now,
                )
            )
        message.label_ids = labels
        if history is not None:
            message.history_id = history
        message.updated_at, message.row_version = self.now, message.row_version + 1
        follow_labels(session, row, message, self.selected, self.now, self.grace)
        return True
