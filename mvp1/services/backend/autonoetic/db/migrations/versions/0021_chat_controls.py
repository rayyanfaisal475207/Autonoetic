"""Rename, delete and regenerate in chat (MVP 1 Phase 4, MC3).

Revision ID: 0021_chat_controls
Revises: 0020_agent_runs
Create Date: 2026-12-07

SRS REQ-4.9-01, REQ-4.9-13.

* ``chat_messages.regenerated_from``: a regenerated answer points at the answer it replaces;
  the earlier answer stays in the conversation.
* ``deletion_requests.scope`` gains ``chat_session``: deleting a conversation is a deletion
  request like any other, verified (no messages, citations, runs, traces or feedback left)
  before it is ``completed``.
* The application role may delete feedback events (only the deletion code does, for the
  messages of a deleted conversation).
"""

from alembic import op

revision = "0021_chat_controls"
down_revision = "0020_agent_runs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE chat_messages ADD COLUMN regenerated_from uuid;
        ALTER TABLE chat_messages ADD FOREIGN KEY (regenerated_from, user_id)
          REFERENCES chat_messages (id, user_id);

        ALTER TABLE deletion_requests DROP CONSTRAINT deletion_requests_scope_check;
        ALTER TABLE deletion_requests ADD CONSTRAINT deletion_requests_scope_check
          CHECK (scope IN ('item', 'source', 'period', 'all_data', 'account', 'chat_session'));

        GRANT DELETE ON feedback_events TO app_rw;
        """
    )


def downgrade() -> None:
    raise NotImplementedError("forward-only migration: restore from backup instead")
