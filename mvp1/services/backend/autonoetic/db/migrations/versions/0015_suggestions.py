"""Suggestion v0 (MVP1 10): delivered in-app cards and the evidence each one cites.

Revision ID: 0015_suggestions
Revises: 0014_message_order
Create Date: 2026-11-27

* ``suggestions``: one row per card shown to the user, with its rule, topic, the state it was
  derived from (``state_hash``), the transparent score and its components, and its outcome.
  ``auth_session_id`` enforces at most one card per signed-in session. Only delivered cards
  are stored; a need that fails a gate or scores below 0.50 leaves no row (spec §8.3).
* ``suggestion_evidence``: what the card cites. Deleting a source item withdraws every card
  that cites it and removes these rows (E12 counts them).
"""

from alembic import op

revision = "0015_suggestions"
down_revision = "0014_message_order"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE suggestions (
          id              uuid PRIMARY KEY,
          user_id         uuid NOT NULL REFERENCES users (id) ON DELETE RESTRICT,
          auth_session_id uuid NOT NULL,
          rule            text NOT NULL CHECK (rule IN (
                            'meeting_prep_due', 'deadline_at_risk', 'commitment_due')),
          topic_key       text NOT NULL CHECK (length(topic_key) BETWEEN 1 AND 200),
          state_hash      text NOT NULL,
          title           text NOT NULL CHECK (length(title) BETWEEN 1 AND 300),
          body            text NOT NULL CHECK (length(body) BETWEEN 1 AND 1000),
          why_now         text NOT NULL CHECK (length(why_now) BETWEEN 1 AND 300),
          action_label    text,
          action_href     text,
          score           real NOT NULL CHECK (score BETWEEN 0 AND 1),
          components      jsonb NOT NULL,
          requested       boolean NOT NULL DEFAULT false,
          status          text NOT NULL CHECK (status IN (
                            'shown', 'accepted', 'snoozed', 'dismissed', 'withdrawn', 'expired')),
          status_reason   text,
          due_at          timestamptz NOT NULL,
          snoozed_until   timestamptz,
          delivered_at    timestamptz NOT NULL,
          updated_at      timestamptz NOT NULL,
          row_version     integer NOT NULL DEFAULT 1,
          UNIQUE (id, user_id)
        );
        CREATE INDEX suggestions_topic_idx ON suggestions (user_id, topic_key, delivered_at);
        CREATE INDEX suggestions_session_idx ON suggestions (user_id, auth_session_id);

        CREATE TABLE suggestion_evidence (
          suggestion_id  uuid NOT NULL,
          ordinal        integer NOT NULL CHECK (ordinal >= 0),
          evidence_kind  text NOT NULL CHECK (evidence_kind IN ('chunk', 'fact_version', 'calendar_event')),
          evidence_ref   uuid NOT NULL,
          source_item_id uuid,
          label          text NOT NULL CHECK (length(label) BETWEEN 1 AND 300),
          user_id        uuid NOT NULL,
          PRIMARY KEY (suggestion_id, ordinal),
          FOREIGN KEY (suggestion_id, user_id) REFERENCES suggestions (id, user_id)
        );
        CREATE INDEX suggestion_evidence_item_idx ON suggestion_evidence (source_item_id);

        ALTER TABLE suggestions ENABLE ROW LEVEL SECURITY;
        CREATE POLICY suggestions_tenant ON suggestions FOR ALL TO app_rw
          USING (user_id = app_user_id()) WITH CHECK (user_id = app_user_id());
        GRANT SELECT, INSERT, UPDATE ON suggestions TO app_rw;
        CREATE POLICY suggestions_eval ON suggestions FOR SELECT TO eval_ro
          USING (EXISTS (SELECT 1 FROM users u WHERE u.id = suggestions.user_id
                         AND u.data_class = 'synthetic'));
        GRANT SELECT ON suggestions TO eval_ro;

        ALTER TABLE suggestion_evidence ENABLE ROW LEVEL SECURITY;
        CREATE POLICY suggestion_evidence_tenant ON suggestion_evidence FOR ALL TO app_rw
          USING (user_id = app_user_id()) WITH CHECK (user_id = app_user_id());
        GRANT SELECT, INSERT, DELETE ON suggestion_evidence TO app_rw;
        CREATE POLICY suggestion_evidence_eval ON suggestion_evidence FOR SELECT TO eval_ro
          USING (EXISTS (SELECT 1 FROM users u WHERE u.id = suggestion_evidence.user_id
                         AND u.data_class = 'synthetic'));
        GRANT SELECT ON suggestion_evidence TO eval_ro;
        """
    )


def downgrade() -> None:
    raise NotImplementedError("forward-only migration: restore from backup instead")
