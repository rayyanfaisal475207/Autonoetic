"""Stored Idempotency-Key responses must not outlive the data they show (MC1, SRS SEC-09).

``autonoetic.api.idempotency`` keeps a finished response for 24 hours so a retry gets the
same answer. That copy can quote documents, facts and calendar events. Whenever data stops
being usable (a document or fact is deleted, a source is excluded or denied a purpose, a
consent is withdrawn), the user's finished responses are dropped in the same transaction, so
a replay can never return what deletion or withdrawal removed. A retry after that runs again
under the new rules. Claims still running (``pending``) are kept: the request that caused the
change is usually one of them.
"""

from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session


def forget_stored_responses(session: Session, user_id: UUID) -> int:
    """Drop the user's finished replayable responses. Returns how many were dropped."""
    result = session.execute(
        text("DELETE FROM idempotency_keys WHERE user_id = :u AND state = 'done'"),
        {"u": user_id},
    )
    return int(getattr(result, "rowcount", 0) or 0)
