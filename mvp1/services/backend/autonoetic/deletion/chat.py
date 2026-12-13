"""Deleting a conversation (SRS REQ-4.9-01; MC3).

A conversation lives only in PostgreSQL, so it is deleted in one transaction, through the
deletion process: a ``deletion_requests`` row (scope ``chat_session``) with one ``postgres``
task, then the conversation's messages, citations, answer runs, decision traces and the
feedback on its messages are removed, the feedback-derived rows are rebuilt without that
feedback (query signatures, relevance weights and trust, MVP2 10: no example question of the
conversation is left), residue is counted, and the request is ``completed`` only when nothing
is left. Stored replies (``Idempotency-Key``) go too, since they can quote
an answer. No tombstone is needed: no evidence is deleted, only what was said about it.
"""

from datetime import datetime
from uuid import UUID

from autonoetic_contracts.ids import uuid7
from sqlalchemy import ColumnElement, and_, delete, func, select, text
from sqlalchemy.orm import Session

from autonoetic.db.models import (
    AgentRun,
    ChatMessage,
    ChatSession,
    DecisionTrace,
    DeletionRequest,
    DeletionTask,
    FeedbackEvent,
    MessageCitation,
)
from autonoetic.db.stored_responses import forget_stored_responses
from autonoetic.feedback.store import forget_answers
from autonoetic.policy.audit import Actor, write_audit


class ChatSessionNotFoundError(Exception):
    pass


def _message_ids(session: Session, chat_session_id: UUID) -> list[UUID]:
    return list(
        session.scalars(select(ChatMessage.id).where(ChatMessage.session_id == chat_session_id))
    )


def _feedback_on(message_ids: list[UUID]) -> ColumnElement[bool]:
    return and_(
        FeedbackEvent.target_type.in_(("message", "citation")),
        FeedbackEvent.target_id.in_(message_ids),
    )


def residue(
    session: Session, chat_session_id: UUID, message_ids: list[UUID], run_ids: list[UUID]
) -> int:
    """Rows of the conversation still present: zero once the deletion is complete (E12)."""
    count = len(_message_ids(session, chat_session_id))
    count += int(session.get(ChatSession, chat_session_id) is not None)
    if message_ids:
        count += int(
            session.scalar(
                select(func.count()).select_from(FeedbackEvent).where(_feedback_on(message_ids))
            )
            or 0
        )
        count += int(
            session.scalar(
                select(func.count())
                .select_from(MessageCitation)
                .where(MessageCitation.message_id.in_(message_ids))
            )
            or 0
        )
        count += int(
            session.scalar(
                text("SELECT count(*) FROM query_signature_examples WHERE message_id = ANY(:ids)"),
                {"ids": message_ids},
            )
            or 0
        )
    if run_ids:
        count += int(
            session.scalar(
                select(func.count()).select_from(AgentRun).where(AgentRun.id.in_(run_ids))
            )
            or 0
        )
        count += int(
            session.scalar(
                select(func.count())
                .select_from(DecisionTrace)
                .where(DecisionTrace.run_id.in_(run_ids))
            )
            or 0
        )
    return count


def delete_chat_session(
    session: Session, *, user_id: UUID, chat_session_id: UUID, now: datetime
) -> UUID:
    """Delete the conversation and verify it; returns the completed deletion request's ID."""
    chat = session.get(ChatSession, chat_session_id, with_for_update=True)
    if chat is None:  # RLS: another user's conversation is not found either
        raise ChatSessionNotFoundError(str(chat_session_id))
    message_ids = _message_ids(session, chat_session_id)
    run_ids = [
        r
        for r in session.scalars(
            select(ChatMessage.run_id).where(
                ChatMessage.session_id == chat_session_id, ChatMessage.run_id.is_not(None)
            )
        )
        if r is not None
    ]
    request = DeletionRequest(
        id=uuid7(now),
        user_id=user_id,
        scope="chat_session",
        target=str(chat_session_id),
        requested_at=now,
        status="in_progress",
        report={},
    )
    session.add(request)
    session.flush()
    feedback = 0
    if message_ids:
        feedback = session.execute(delete(FeedbackEvent).where(_feedback_on(message_ids))).rowcount  # type: ignore[attr-defined]
        session.execute(delete(MessageCitation).where(MessageCitation.message_id.in_(message_ids)))
        session.execute(delete(ChatMessage).where(ChatMessage.session_id == chat_session_id))
        if feedback:  # the feedback-derived rows are rebuilt without it (MVP2 10)
            forget_answers(session, user_id, message_ids, now)
    if run_ids:
        session.execute(delete(DecisionTrace).where(DecisionTrace.run_id.in_(run_ids)))
        session.execute(delete(AgentRun).where(AgentRun.id.in_(run_ids)))
    session.delete(chat)
    forget_stored_responses(session, user_id)
    session.flush()
    left = residue(session, chat_session_id, message_ids, run_ids)
    removed = len(message_ids) + len(run_ids) + feedback + 1
    session.add(
        DeletionTask(
            id=uuid7(now),
            user_id=user_id,
            request_id=request.id,
            store="postgres",
            status="done" if left == 0 else "failed",
            removed=removed,
            attempts=1,
            verified=left == 0,
            last_error=None if left == 0 else "residue",
            updated_at=now,
        )
    )
    request.status = "completed" if left == 0 else "partially_failed"
    request.verified_at = now if left == 0 else None
    request.report = {
        "messages": len(message_ids),
        "runs": len(run_ids),
        "feedback": feedback,
        "residue": left,
    }
    write_audit(
        session,
        at=now,
        actor=Actor.USER,
        action="chat_session.deleted",
        user_id=user_id,
        target_type="chat_session",
        target_id=str(chat_session_id),
        details={"deletion_request_id": str(request.id), "residue": left},
    )
    return request.id
