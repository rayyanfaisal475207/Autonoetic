"""Connected-account state changes made by the system (not by the user).

``mark_reauth_required`` is the one place the sync worker moves an account to
``reauth_required``: after ``invalid_grant``, a 401 that survives a refresh, a missing refresh
token, or tokens no configured key can decrypt. The move is audited as
``connection.reauth_required`` (actor ``system``) only when the status actually changes, so a
burst of failing calendars, or repeated failures, writes one row.
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy import update
from sqlalchemy.orm import Session

from autonoetic.db.models import ConnectedAccount
from autonoetic.policy.audit import Actor, write_audit

# A disconnected account stays disconnected; reauth_required is already the target.
_UNCHANGED = ("reauth_required", "disconnected")


def mark_reauth_required(
    session: Session, *, user_id: UUID, account_id: UUID, code: str, now: datetime
) -> bool:
    """Move the account to ``reauth_required`` and audit it; False if nothing changed."""
    changed = session.execute(
        update(ConnectedAccount)
        .where(ConnectedAccount.id == account_id, ConnectedAccount.status.not_in(_UNCHANGED))
        .values(status="reauth_required", last_error_code=code[:64])
    ).rowcount  # type: ignore[attr-defined]
    if not changed:
        return False
    write_audit(
        session,
        at=now,
        actor=Actor.SYSTEM,
        action="connection.reauth_required",
        user_id=user_id,
        target_type="connected_account",
        target_id=str(account_id),
        details={"code": code[:64]},
    )
    return True
