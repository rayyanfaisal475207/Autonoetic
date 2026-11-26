"""Chat messages keep the order they were written in.

Revision ID: 0014_message_order
Revises: 0013_feedback
Create Date: 2026-11-27

A question and its answer share one timestamp, and under a simulated clock so does every
turn at one step. Ordering by ``created_at`` alone then fell back to the table's physical
order, which an update (redacting an answer) changes. ``seq`` records insertion order; the
conversation is listed by ``(created_at, seq)``.
"""

from alembic import op

revision = "0014_message_order"
down_revision = "0013_feedback"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE chat_messages ADD COLUMN seq bigint GENERATED ALWAYS AS IDENTITY;
        CREATE INDEX chat_messages_order_idx ON chat_messages (session_id, created_at, seq);
        """
    )


def downgrade() -> None:
    raise NotImplementedError("forward-only migration: restore from backup instead")
