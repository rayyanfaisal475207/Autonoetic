"""The deletion cascade for contacts (REQ-4.21-03): a deleted item takes its contact with it.

``deletion.service`` calls :func:`remove_item_contacts` while it deletes the item's rows, before
the item's memory and aliases go: the merges the contact made are undone first (system
unmerges, ``identity.contacts.retract_contact``), so nothing the contact said survives it.
:func:`contact_residue` counts what is left for the E12 check.
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from autonoetic.db.models import ContactRow, EntityAlias, IdentityCandidate
from autonoetic.identity.contacts import retract_contact


def remove_item_contacts(session: Session, *, user_id: UUID, item_id: UUID, now: datetime) -> int:
    ids = list(session.scalars(select(ContactRow.id).where(ContactRow.source_item_id == item_id)))
    if not ids:
        return 0
    count = retract_contact(session, user_id, item_id, now)
    removed = session.execute(delete(ContactRow).where(ContactRow.id.in_(ids)))
    return count + int(removed.rowcount or 0)  # type: ignore[attr-defined]


def contact_residue(session: Session, item_id: UUID) -> int:
    """The contact row, its aliases and any merge it still holds up."""
    contacts = session.scalar(
        select(func.count()).select_from(ContactRow).where(ContactRow.source_item_id == item_id)
    )
    aliases = session.scalar(
        select(func.count())
        .select_from(EntityAlias)
        .where(EntityAlias.source_item_id == item_id, EntityAlias.source_type == "contacts")
    )
    merges = session.scalar(
        select(func.count())
        .select_from(IdentityCandidate)
        .where(
            IdentityCandidate.source_item_id == item_id,
            IdentityCandidate.source_type == "contacts",
            IdentityCandidate.status == "merged",
            IdentityCandidate.decided_by == "system",
        )
    )
    return int(contacts or 0) + int(aliases or 0) + int(merges or 0)
