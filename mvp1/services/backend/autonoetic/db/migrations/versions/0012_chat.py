"""Grounded chat: sessions, messages and citations (MVP1 6).

Revision ID: 0012_chat
Revises: 0011_eval
Create Date: 2026-11-26

* ``chat_sessions`` / ``chat_messages``: the user's questions and the assistant's answers. An
  answer records its condition (A, B, B′, C), status (answered, abstained, error), grounding
  (pass, partial) and a trace of IDs and reason codes only (no extra copies of source text).
* ``message_citations``: each answer claim's evidence: a chunk, fact version or calendar event,
  with the source item it came from, so a deleted document can be traced to the answers that
  cited it (they are redacted by the deletion coordinator).
"""

from alembic import op

revision = "0012_chat"
down_revision = "0011_eval"
branch_labels = None
depends_on = None

TENANT_TABLES = ("chat_sessions", "chat_messages", "message_citations")


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE chat_sessions (
          id          uuid PRIMARY KEY,
          user_id     uuid NOT NULL REFERENCES users (id) ON DELETE RESTRICT,
          title       text NOT NULL CHECK (length(title) BETWEEN 1 AND 200),
          created_at  timestamptz NOT NULL,
          archived_at timestamptz,
          UNIQUE (id, user_id)
        );
        CREATE INDEX chat_sessions_user_idx ON chat_sessions (user_id, created_at);

        CREATE TABLE chat_messages (
          id          uuid PRIMARY KEY,
          user_id     uuid NOT NULL,
          session_id  uuid NOT NULL,
          role        text NOT NULL CHECK (role IN ('user', 'assistant', 'system_notice')),
          content     text NOT NULL,
          condition   text CHECK (condition IN ('A', 'B', 'B_prime', 'C', 'D')),
          status      text CHECK (status IN ('answered', 'abstained', 'error', 'redacted')),
          grounding   text CHECK (grounding IN ('pass', 'partial', 'not_checked')),
          reason_code text,
          trace       jsonb NOT NULL DEFAULT '{}'::jsonb,
          created_at  timestamptz NOT NULL,
          UNIQUE (id, user_id),
          FOREIGN KEY (session_id, user_id) REFERENCES chat_sessions (id, user_id)
        );
        CREATE INDEX chat_messages_session_idx ON chat_messages (session_id, created_at);

        CREATE TABLE message_citations (
          message_id     uuid NOT NULL,
          claim_index    integer NOT NULL CHECK (claim_index >= 0),
          evidence_kind  text NOT NULL CHECK (evidence_kind IN ('chunk', 'fact_version', 'calendar_event')),
          evidence_ref   uuid NOT NULL,
          source_item_id uuid,
          user_id        uuid NOT NULL,
          PRIMARY KEY (message_id, claim_index, evidence_kind, evidence_ref),
          FOREIGN KEY (message_id, user_id) REFERENCES chat_messages (id, user_id)
        );
        CREATE INDEX message_citations_item_idx ON message_citations (user_id, source_item_id);
        """
    )
    for table in TENANT_TABLES:
        op.execute(
            f"""
            ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;
            CREATE POLICY {table}_tenant ON {table} FOR ALL TO app_rw
              USING (user_id = app_user_id()) WITH CHECK (user_id = app_user_id());
            GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO app_rw;
            CREATE POLICY {table}_eval ON {table} FOR SELECT TO eval_ro
              USING (EXISTS (SELECT 1 FROM users u WHERE u.id = {table}.user_id
                             AND u.data_class = 'synthetic'));
            GRANT SELECT ON {table} TO eval_ro;
            """
        )


def downgrade() -> None:
    raise NotImplementedError("forward-only migration: restore from backup instead")
