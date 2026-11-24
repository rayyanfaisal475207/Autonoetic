"""Chunks with a keyword index, embedding references, consumer offsets and reconciliation runs.

Revision ID: 0006_chunks
Revises: 0005_documents
Create Date: 2026-11-25

* ``chunks``: deterministic UUIDv5 IDs; ``text`` equals the canonical document text between
  ``char_start`` and ``char_end``. ``tsv`` is generated: the English dictionary for English text
  and the ``simple`` configuration for Roman Urdu, with a GIN index for keyword retrieval.
* ``embedding_refs``: what each derived vector store should hold (owner, collection, embedding
  model version, status). Reconciliation compares this with the store.
* ``consumer_offsets``: processed event IDs per consumer, so redelivered events are skipped.
* ``reconciliation_runs``: drift found and repaired per user and store.
"""

from alembic import op

revision = "0006_chunks"
down_revision = "0005_documents"
branch_labels = None
depends_on = None

TENANT_TABLES = ("chunks", "embedding_refs", "consumer_offsets", "reconciliation_runs")


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE chunks (
          id                  uuid PRIMARY KEY,
          user_id             uuid NOT NULL,
          document_version_id uuid NOT NULL,
          ordinal             integer NOT NULL CHECK (ordinal >= 0),
          text                text NOT NULL CHECK (length(text) > 0),
          char_start          integer NOT NULL CHECK (char_start >= 0),
          char_end            integer NOT NULL,
          page                integer,
          heading_path        text[] NOT NULL DEFAULT '{}',
          token_count         integer NOT NULL CHECK (token_count > 0),
          text_hash           text NOT NULL CHECK (text_hash ~ '^sha256:[0-9a-f]{64}$'),
          language            text NOT NULL DEFAULT 'en' CHECK (language IN ('en', 'ur-Latn')),
          ocr_confidence      real,
          tsv                 tsvector GENERATED ALWAYS AS (
                                to_tsvector(CASE WHEN language = 'ur-Latn' THEN 'simple'::regconfig
                                                 ELSE 'english'::regconfig END, text)) STORED,
          CHECK (char_end - char_start = length(text)),
          UNIQUE (document_version_id, ordinal),
          FOREIGN KEY (document_version_id, user_id) REFERENCES document_versions (id, user_id)
        );
        CREATE INDEX chunks_tsv_idx ON chunks USING gin (tsv);
        CREATE INDEX chunks_user_version_idx ON chunks (user_id, document_version_id);

        CREATE TABLE embedding_refs (
          id                      uuid PRIMARY KEY,
          user_id                 uuid NOT NULL,
          owner_type              text NOT NULL CHECK (owner_type IN (
                                    'chunk', 'fact_version', 'entity', 'observation', 'memory_item')),
          owner_id                uuid NOT NULL,
          collection              text NOT NULL,
          embedding_model_version text NOT NULL,
          projected_version       integer NOT NULL DEFAULT 1,
          status                  text NOT NULL CHECK (status IN ('pending', 'projected', 'removed', 'failed')),
          last_error              text,
          updated_at              timestamptz NOT NULL,
          UNIQUE (owner_type, owner_id, embedding_model_version)
        );
        CREATE INDEX embedding_refs_user_status_idx ON embedding_refs (user_id, collection, status);

        CREATE TABLE consumer_offsets (
          consumer     text NOT NULL,
          event_id     uuid NOT NULL,
          user_id      uuid NOT NULL,
          processed_at timestamptz NOT NULL,
          PRIMARY KEY (consumer, event_id)
        );

        CREATE TABLE reconciliation_runs (
          id          uuid PRIMARY KEY,
          user_id     uuid NOT NULL,
          store       text NOT NULL CHECK (store IN ('chroma', 'neo4j')),
          checked     integer NOT NULL DEFAULT 0,
          missing     integer NOT NULL DEFAULT 0,
          stale       integer NOT NULL DEFAULT 0,
          orphaned    integer NOT NULL DEFAULT 0,
          repaired    integer NOT NULL DEFAULT 0,
          started_at  timestamptz NOT NULL,
          finished_at timestamptz
        );
        """
    )
    for table in TENANT_TABLES:
        op.execute(
            f"""
            ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;
            CREATE POLICY {table}_tenant ON {table} FOR ALL TO app_rw
              USING (user_id = app_user_id()) WITH CHECK (user_id = app_user_id());
            """
        )
    op.execute(
        """
        CREATE POLICY chunks_eval ON chunks FOR SELECT TO eval_ro
          USING (EXISTS (SELECT 1 FROM users u WHERE u.id = chunks.user_id AND u.data_class = 'synthetic'));
        GRANT SELECT ON chunks TO eval_ro;
        GRANT SELECT, INSERT ON chunks TO app_rw;
        GRANT SELECT, INSERT, UPDATE ON embedding_refs TO app_rw;
        GRANT SELECT, INSERT ON consumer_offsets TO app_rw;
        GRANT SELECT, INSERT, UPDATE ON reconciliation_runs TO app_rw;
        """
    )


def downgrade() -> None:
    raise NotImplementedError("forward-only migration: restore from backup instead")
