"""Undo of a rating (MVP2 10; REQ-4.17-05).

Revision ID: 0037_feedback_undo_stats
Revises: 0036_feedback_rerank
Create Date: 2026-12-15

* ``feedback_events.undoes``: an undo is a feedback event of its own (``feedback_type =
  'undo'``), never a change to the event it undoes: feedback events stay immutable
  (REQ-4.17-05). It names the rating it undoes and copies its target, so deleting a
  conversation deletes the undo with the ratings it was about. The key carries ``user_id``
  (a user can only undo their own rating, whatever the API checks) and cascades. One undo per
  rating (``feedback_events_undoes_idx``): undoing twice is idempotent.

``feedback_events`` keeps its RLS (0013): an undo is written and read as its user's own row.

Downgrade: forward-only.
"""

from alembic import op

revision = "0037_feedback_undo_stats"
down_revision = "0036_feedback_rerank"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE feedback_events DROP CONSTRAINT feedback_events_feedback_type_check;
        ALTER TABLE feedback_events ADD CONSTRAINT feedback_events_feedback_type_check
          CHECK (feedback_type IN (
            'correct', 'delete', 'confirm', 'relevant', 'not_relevant', 'convincing',
            'partial', 'not_convincing', 'accept', 'snooze', 'dismiss', 'undo'));
        ALTER TABLE feedback_events ADD CONSTRAINT feedback_events_id_user_key
          UNIQUE (id, user_id);
        ALTER TABLE feedback_events ADD COLUMN undoes uuid;
        ALTER TABLE feedback_events ADD CONSTRAINT feedback_events_undoes_fkey
          FOREIGN KEY (undoes, user_id) REFERENCES feedback_events (id, user_id)
          ON DELETE CASCADE;
        ALTER TABLE feedback_events ADD CONSTRAINT feedback_events_undo_check
          CHECK ((feedback_type = 'undo') = (undoes IS NOT NULL) AND undoes IS DISTINCT FROM id);
        CREATE UNIQUE INDEX feedback_events_undoes_idx ON feedback_events (user_id, undoes)
          WHERE undoes IS NOT NULL;
        """
    )


def downgrade() -> None:
    raise NotImplementedError("forward-only migration: restore from backup instead")
