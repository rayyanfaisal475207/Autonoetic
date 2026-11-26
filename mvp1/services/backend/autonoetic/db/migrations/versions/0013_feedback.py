"""Typed feedback capture and stored answer claims (MVP1 8).

Revision ID: 0013_feedback
Revises: 0012_chat
Create Date: 2026-11-27

* ``feedback_events``: one row per user action on a fact, an answer, a citation or (from
  MVP1 10) a suggestion. Idempotent by ``(user_id, client_event_id)``: a repeated request
  returns the stored response. ``handler_status`` says whether the action took effect at once
  (correct, delete) or waits for its MVP 3 handler (relevance, trust, suggestion outcomes).
* ``chat_messages.claims``: an answer's claims, in order, so citation chips can be shown on
  each claim when the conversation is reopened.
"""

from alembic import op

revision = "0013_feedback"
down_revision = "0012_chat"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE chat_messages ADD COLUMN claims jsonb NOT NULL DEFAULT '[]'::jsonb;

        CREATE TABLE feedback_events (
          id              uuid PRIMARY KEY,
          user_id         uuid NOT NULL REFERENCES users (id) ON DELETE RESTRICT,
          client_event_id text NOT NULL CHECK (length(client_event_id) BETWEEN 1 AND 200),
          target_type     text NOT NULL CHECK (target_type IN ('fact', 'message', 'citation', 'suggestion')),
          target_id       uuid NOT NULL,
          citation_ref    uuid,
          feedback_type   text NOT NULL CHECK (feedback_type IN (
                            'correct', 'delete', 'relevant', 'not_relevant', 'convincing',
                            'partial', 'not_convincing', 'accept', 'snooze', 'dismiss')),
          payload         jsonb NOT NULL DEFAULT '{}'::jsonb,
          handler_status  text NOT NULL CHECK (handler_status IN ('applied', 'pending')),
          response        jsonb NOT NULL,
          created_at      timestamptz NOT NULL,
          UNIQUE (user_id, client_event_id),
          CHECK ((target_type = 'citation') = (citation_ref IS NOT NULL))
        );
        CREATE INDEX feedback_events_target_idx ON feedback_events (user_id, target_type, target_id);

        ALTER TABLE feedback_events ENABLE ROW LEVEL SECURITY;
        CREATE POLICY feedback_events_tenant ON feedback_events FOR ALL TO app_rw
          USING (user_id = app_user_id()) WITH CHECK (user_id = app_user_id());
        GRANT SELECT, INSERT ON feedback_events TO app_rw;
        CREATE POLICY feedback_events_eval ON feedback_events FOR SELECT TO eval_ro
          USING (EXISTS (SELECT 1 FROM users u WHERE u.id = feedback_events.user_id
                         AND u.data_class = 'synthetic'));
        GRANT SELECT ON feedback_events TO eval_ro;
        """
    )


def downgrade() -> None:
    raise NotImplementedError("forward-only migration: restore from backup instead")
