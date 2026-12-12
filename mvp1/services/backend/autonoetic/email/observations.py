"""Email headers → raw identity observations, for Gmail messages and ``.eml`` uploads alike.

Written when the message is parsed, from the normalized email, so both inputs give the same
rows (A17). The exact header is kept (``header``) and ``role`` maps it onto the shared roles:
From, Sender and Reply-To are ``sender``; To and Cc are ``recipient``. A shared or automated
mailbox is marked ``role_account`` and never grounds an automatic merge (REQ-4.8-03).
Identity resolution decides what an observation means: its mention intake runs right after
the rows are written, in the same transaction (MVP2 1).
"""

from datetime import datetime
from uuid import UUID

from autonoetic_contracts.ids import uuid7
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from autonoetic.db.models import ConnectedAccount, IdentityObservation, User
from autonoetic.email.model import AddressRole, NormalizedEmail

ROLE = {
    AddressRole.FROM: "sender",
    AddressRole.SENDER: "sender",
    AddressRole.REPLY_TO: "sender",
    AddressRole.TO: "recipient",
    AddressRole.CC: "recipient",
}


def self_addresses(session: Session, user_id: UUID) -> set[str]:
    """The user's own addresses: their sign-in email and their connected Google accounts."""
    found = {
        address.lower()
        for address in session.scalars(
            select(ConnectedAccount.display_email).where(ConnectedAccount.user_id == user_id)
        )
        if address
    }
    user = session.get(User, user_id)
    if user is not None and user.email:
        found.add(str(user.email).lower())
    return found


def replace_observations(
    session: Session, *, user_id: UUID, item_id: UUID, message: NormalizedEmail, now: datetime
) -> int:
    """The item's observations become exactly the message's headers. Returns how many."""
    session.execute(
        delete(IdentityObservation).where(IdentityObservation.source_item_id == item_id)
    )
    mine = self_addresses(session, user_id)
    for observation in message.observations:
        session.add(
            IdentityObservation(
                id=uuid7(now),
                user_id=user_id,
                source_item_id=item_id,
                role=ROLE[observation.role],
                email=observation.address[:320],
                display_name=observation.display_name[:200] if observation.display_name else None,
                response_status=None,
                is_self=observation.address in mine,
                observed_at=now,
                header=observation.role.value,
                role_account=observation.role_account,
            )
        )
    session.flush()
    # Identity resolution reads the observations just written (MVP2 1, REQ-4.8-01). Imported
    # here: the identity package uses this package's role-mailbox rule.
    from autonoetic.identity.resolver import intake_item

    intake_item(session, user_id, item_id, now)
    return len(message.observations)
