"""Per-user serialization of identity writes (MVP2 1, R3).

Two workers resolving mentions for the same user at the same moment (a calendar sync and a
document extraction, say) would each find no entity holding a new person's address or name and
each create one: the same person twice, then a review pair asking the user about it. Every
transaction that changes a user's identity rows therefore first takes a PostgreSQL
transaction-level advisory lock keyed on the user:

* resolution (``resolver.resolve_mention`` and ``resolver.intake_item``), which reads the
  aliases, decides and writes;
* merge, unmerge and the review answers (``merge``, ``review``), which change which entity a
  cluster leads to;
* person deletion (``deletion.person``), which tombstones a person's addresses.

The lock is released when the transaction commits or rolls back, so nothing has to unlock it,
and it is re-entrant within one transaction (a review answer that merges takes it twice).
Taking it first, before any row lock, gives every identity writer the same lock order, so the
identity lock itself adds no deadlock. Different users never wait for each other.

The two-key form ``pg_advisory_xact_lock(int4, int4)`` is used: its key space is separate from
the one-key form the audit chain uses (``hashtext('audit_log_chain')``), so the two can't
collide.
"""

from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

# The first key of the two-key advisory lock: "identity" for every user. Any fixed int4 that no
# other two-key lock in the schema uses (none does).
IDENTITY_LOCK_CLASS = 0x1D3A7171


def lock_identity(session: Session, user_id: UUID) -> None:
    """Wait for, then hold until the transaction ends, the user's identity lock."""
    session.execute(
        text("SELECT pg_advisory_xact_lock(CAST(:k AS integer), hashtext(:u))"),
        {"k": IDENTITY_LOCK_CLASS, "u": str(user_id)},
    )
