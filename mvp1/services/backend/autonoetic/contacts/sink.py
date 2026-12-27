"""Canonical sink for Google Contacts items (the ``Sink`` the sync runner calls per item).

Inside the run's tenant transaction, one contact becomes:

* a ``source_items`` row (kind ``contact``, title ``Contact``: no name is copied there),
  idempotent on the resource name and its etag;
* a ``contacts`` row with the contact's names, addresses and organization names, the only
  fields ever kept (REQ-4.6-04; ``contacts.normalize``);
* when its names or addresses changed: identity evidence, read again from scratch. What the
  contact said before is retracted (its aliases, and the merges it made), then its mentions
  are resolved as authoritative alias evidence (``identity.contacts``, REQ-4.8-03). A change of
  organization alone leaves identity untouched;
* a ``source_item.changed`` / ``source_item.deleted`` outbox event (IDs only).

A contact Google reports deleted, or no longer returns in a full listing, leaves use at once:
its item becomes ``deleted_at_provider`` and its identity evidence is retracted; the row stays
until the user deletes the item or disconnects with deletion (the deletion cascade). A deleted
contact never seen before is not stored.
"""

from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

from autonoetic_contracts.connectors import SourceItemEnvelope
from autonoetic_contracts.events import EventEnvelope, EventType
from autonoetic_contracts.ids import uuid7
from sqlalchemy import select
from sqlalchemy.orm import Session

from autonoetic.contacts.normalize import ContactFields, ContactFormatError, from_structured
from autonoetic.db.models import ContactRow, SourceItem
from autonoetic.db.outbox import add_event
from autonoetic.email.observations import self_addresses
from autonoetic.identity.contacts import intake_contact, retract_contact
from autonoetic.identity.mentions import contact_mentions
from autonoetic.memory.cleanup import remove_orphan_entities

TITLE = "Contact"


@dataclass
class ContactsSink:
    user_id: UUID
    source_id: UUID
    data_class: str
    sensitivity: str
    now: datetime
    seen: set[str] = field(default_factory=set)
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
            return remove(session, row, self.now) if row is not None else False
        try:
            fields = from_structured(dict(item.structured or {}))
        except ContactFormatError:
            self.unreadable.append(item.provider_item_id)
            return False
        if (
            row is not None
            and row.status == "active"
            and row.provider_version == item.provider_version
        ):
            return False  # redelivery or unchanged
        restored = row is not None and row.status != "active"
        row = self._upsert_item(session, row, item)
        contact, identity_changed = self._upsert_contact(session, row, item, fields)
        if identity_changed or restored:
            refresh_identity(session, self.user_id, row.id, contact, self.now)
        emit_item_event(session, EventType.SOURCE_ITEM_CHANGED, row, self.now)
        return True

    def _upsert_item(
        self, session: Session, row: SourceItem | None, item: SourceItemEnvelope
    ) -> SourceItem:
        if row is None:
            row = SourceItem(
                id=uuid7(self.now),
                user_id=self.user_id,
                source_id=self.source_id,
                provider_item_id=item.provider_item_id,
                item_kind="contact",
                title=TITLE,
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
        row.provider_version = item.provider_version
        row.provider_modified_at = item.provider_modified_at
        row.last_seen_at = self.now
        row.status = "active"  # restored at Google, or simply changed
        row.row_version += 1
        return row

    def _upsert_contact(
        self,
        session: Session,
        item: SourceItem,
        envelope: SourceItemEnvelope,
        fields: ContactFields,
    ) -> tuple[ContactRow, bool]:
        """The contact row; and whether its identity evidence (names, addresses) changed."""
        contact = session.scalar(select(ContactRow).where(ContactRow.source_item_id == item.id))
        if contact is None:
            contact = ContactRow(
                id=uuid7(self.now),
                user_id=self.user_id,
                source_id=self.source_id,
                source_item_id=item.id,
                resource_name=envelope.provider_item_id,
                names=list(fields.names),
                emails=list(fields.emails),
                organizations=list(fields.organizations),
                etag=envelope.provider_version,
                provider_updated_at=envelope.provider_modified_at,
                created_at=self.now,
                updated_at=self.now,
                row_version=1,
            )
            session.add(contact)
            session.flush()
            return contact, True
        changed = (list(contact.names), list(contact.emails)) != (
            list(fields.names),
            list(fields.emails),
        )
        contact.names, contact.emails = list(fields.names), list(fields.emails)
        contact.organizations = list(fields.organizations)
        contact.etag = envelope.provider_version
        contact.provider_updated_at = envelope.provider_modified_at
        contact.updated_at = max(self.now, contact.created_at)
        contact.row_version += 1
        return contact, changed


def refresh_identity(
    session: Session, user_id: UUID, item_id: UUID, contact: ContactRow, now: datetime
) -> UUID | None:
    """Retract what the contact said before, then resolve what it says now."""
    retracted = retract_contact(session, user_id, item_id, now)
    mentions = contact_mentions(
        names=contact.names,
        emails=contact.emails,
        item_id=item_id,
        observed_at=contact.provider_updated_at or now,
        self_addresses=self_addresses(session, user_id),
    )
    found = intake_contact(session, user_id, item_id, mentions, now) if mentions else None
    if retracted:
        session.flush()
        remove_orphan_entities(session, user_id, now)  # a person only the old contact named
    return found


def remove(session: Session, item: SourceItem, now: datetime) -> bool:
    """Google deleted the contact, or stopped returning it: it leaves use and its identity
    evidence is retracted."""
    if item.status != "active":
        return False
    item.status = "deleted_at_provider"
    item.last_seen_at = now
    item.row_version += 1
    retract_contact(session, item.user_id, item.id, now)
    session.flush()
    remove_orphan_entities(session, item.user_id, now)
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
            payload={"source_item_id": str(row.id), "item_kind": "contact"},
        ),
        created_at=now,
    )
