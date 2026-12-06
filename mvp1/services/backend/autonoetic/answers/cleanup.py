"""When a document is deleted, answers that cited it are redacted (called by the deletion
coordinator). Their text came from the deleted document, so it is replaced with a notice, the
citations go, and the trace (on the message or its run) is cleared. The user's own questions
are kept."""

from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from autonoetic.db.models import ChatMessage, DecisionTrace, MessageCitation

REDACTED = "This answer was removed because a document it cited was deleted."


def redact_item_answers(session: Session, *, item_id: UUID) -> int:
    message_ids = set(
        session.scalars(
            select(MessageCitation.message_id).where(MessageCitation.source_item_id == item_id)
        )
    )
    for message_id in message_ids:
        message = session.get(ChatMessage, message_id)
        if message is not None:
            message.content = REDACTED
            message.status = "redacted"
            message.trace = {"redacted": True}
            message.claims = []
            if message.run_id is not None:
                trace = session.get(DecisionTrace, message.run_id)
                if trace is not None:
                    trace.trace = {"redacted": True}
    if message_ids:
        session.execute(delete(MessageCitation).where(MessageCitation.message_id.in_(message_ids)))
    return len(message_ids)


def citation_residue(session: Session, item_id: UUID) -> int:
    return int(
        session.scalar(
            select(func.count())
            .select_from(MessageCitation)
            .where(MessageCitation.source_item_id == item_id)
        )
        or 0
    )
