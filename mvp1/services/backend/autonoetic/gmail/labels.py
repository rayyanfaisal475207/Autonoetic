"""Label state of stored messages: exclusion, restore, provider deletion and the grace period.

A message is used only while it carries a selected label. When its last selected label goes
(removed in Gmail, or deselected here), the message and its attachments are ``excluded`` at
once (retrieval checks ``source_items.status``, so they leave answers immediately) and are due
for deletion after the grace period (provisional: 30 days). Labelled or selected again before
then, they are used again. A message in Gmail's trash or spam counts as carrying no selected
label: Gmail's Delete is the trash, purged only after 30 days, so it is excluded the same way and
used again if it leaves the trash in time. A message purged in Gmail is a provider deletion
(``deleted_at_provider``), with no user tombstone, as for Drive.
"""

from collections.abc import Set
from datetime import datetime, timedelta
from uuid import UUID

from autonoetic_contracts.events import EventEnvelope, EventType
from autonoetic_contracts.ids import uuid7
from sqlalchemy import select
from sqlalchemy.orm import Session

from autonoetic.connectors.gmail.connector import HIDDEN_LABELS
from autonoetic.db.models import GmailAttachment, GmailMessage, SourceItem
from autonoetic.db.outbox import add_event
from autonoetic.world_state import reselect_for_item


def attachment_items(session: Session, message_item_id: UUID) -> list[SourceItem]:
    return list(
        session.scalars(
            select(SourceItem)
            .join(GmailAttachment, GmailAttachment.source_item_id == SourceItem.id)
            .where(GmailAttachment.message_item_id == message_item_id)
        )
    )


def _emit(session: Session, event_type: EventType, row: SourceItem, now: datetime) -> None:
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
            payload={"source_item_id": str(row.id), "item_kind": row.item_kind},
        ),
        created_at=now,
    )


def _set_status(
    session: Session, rows: list[SourceItem], *, old: Set[str], new: str, now: datetime
) -> bool:
    changed = False
    for row in rows:
        if row.status in old:
            row.status, row.last_seen_at = new, now
            row.row_version += 1
            event = (
                EventType.SOURCE_ITEM_CHANGED if new == "active" else EventType.SOURCE_ITEM_DELETED
            )
            _emit(session, event, row, now)
            # What the message stated stops (or starts again) counting for the facts it
            # supports: they are chosen again from the sources still usable (MVP2 2).
            reselect_for_item(session, item_id=row.id, now=now, reason=_REASON[new])
            changed = True
    return changed


_REASON = {
    "active": "SOURCE_RESTORED",
    "excluded": "SOURCE_EXCLUDED",
    "deleted_at_provider": "DELETED_AT_PROVIDER",
}


def exclude(
    session: Session, row: SourceItem, message: GmailMessage, now: datetime, grace: timedelta
) -> bool:
    """No selected label left: out of use now, due for deletion after ``grace``."""
    if row.status != "active":
        return False
    rows = [row, *attachment_items(session, row.id)]
    _set_status(session, rows, old={"active"}, new="excluded", now=now)
    message.excluded_at, message.delete_after = now, now + grace
    message.updated_at, message.row_version = now, message.row_version + 1
    return True


def restore(session: Session, row: SourceItem, message: GmailMessage, now: datetime) -> bool:
    """A selected label again, within the grace period: used again."""
    if row.status != "excluded":
        return False
    rows = [row, *attachment_items(session, row.id)]
    _set_status(session, rows, old={"excluded"}, new="active", now=now)
    message.excluded_at = message.delete_after = None
    message.updated_at, message.row_version = now, message.row_version + 1
    return True


def provider_deletion(session: Session, row: SourceItem, now: datetime) -> bool:
    """Deleted in Gmail: out of retrieval, kept until the user deletes it, no tombstone."""
    rows = [row, *attachment_items(session, row.id)]
    return _set_status(
        session, rows, old={"active", "excluded"}, new="deleted_at_provider", now=now
    )


def follow_labels(
    session: Session,
    row: SourceItem,
    message: GmailMessage,
    selected: Set[str],
    now: datetime,
    grace: timedelta,
) -> bool:
    """Exclude or restore one message by whether it still carries a selected label (and is
    not in the trash or spam)."""
    held = set(message.label_ids)
    if held & set(selected) and not held & HIDDEN_LABELS:
        return restore(session, row, message, now)
    return exclude(session, row, message, now, grace)


def apply_selection(
    session: Session, source_id: UUID, selected: Set[str], now: datetime, grace: timedelta
) -> int:
    """After the user changes the selection: every stored message follows it at once."""
    changed = 0
    for row, message in session.execute(
        select(SourceItem, GmailMessage)
        .join(GmailMessage, GmailMessage.source_item_id == SourceItem.id)
        .where(GmailMessage.source_id == source_id, SourceItem.status.in_(("active", "excluded")))
    ):
        changed += follow_labels(session, row, message, selected, now, grace)
    return changed


def due_for_deletion(session: Session, source_id: UUID, now: datetime) -> list[UUID]:
    """Excluded messages whose grace period is over, and their attachments."""
    due = list(
        session.scalars(
            select(SourceItem.id)
            .join(GmailMessage, GmailMessage.source_item_id == SourceItem.id)
            .where(
                GmailMessage.source_id == source_id,
                GmailMessage.delete_after <= now,
                SourceItem.status == "excluded",
            )
        )
    )
    attachments = [a.id for item_id in due for a in attachment_items(session, item_id)]
    return attachments + due
