"""Deletion requests and tasks, and the chunk retrieval-eligibility rule (MVP1 5).

Revision ID: 0007_deletion
Revises: 0006_chunks
Create Date: 2026-11-25

* ``deletion_requests`` / ``deletion_tasks``: one request per user action, one task per store
  (PostgreSQL, objects, Chroma). The request is ``completed`` only after verification finds
  zero residue in every store (E12).
* ``document_version_is_current`` and ``chunk_eligible`` (SECURITY INVOKER, under RLS) are the
  MVP 1 retrieval-eligibility rule for chunks: an active item, its newest version (unless
  history is asked for), searchable, and an eligible source for the purpose. A deleted item is
  ineligible at once, before any cleanup runs.
* The application role may delete content rows; deletion code is the only caller.
"""

from alembic import op

revision = "0007_deletion"
down_revision = "0006_chunks"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE deletion_requests (
          id           uuid PRIMARY KEY,
          user_id      uuid NOT NULL REFERENCES users (id) ON DELETE RESTRICT,
          scope        text NOT NULL CHECK (scope IN ('item', 'source', 'period', 'all_data', 'account')),
          target       text NOT NULL,
          requested_at timestamptz NOT NULL,
          status       text NOT NULL DEFAULT 'pending'
                       CHECK (status IN ('pending', 'in_progress', 'completed', 'partially_failed')),
          verified_at  timestamptz,
          report       jsonb NOT NULL DEFAULT '{}'::jsonb,
          UNIQUE (id, user_id),
          CHECK ((status = 'completed') = (verified_at IS NOT NULL))
        );
        CREATE INDEX deletion_requests_target_idx ON deletion_requests (user_id, scope, target);

        CREATE TABLE deletion_tasks (
          id          uuid PRIMARY KEY,
          user_id     uuid NOT NULL,
          request_id  uuid NOT NULL,
          store       text NOT NULL CHECK (store IN (
                        'postgres', 'chroma', 'neo4j', 'object', 'redis', 'langfuse', 'backups_note')),
          status      text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'done', 'failed')),
          removed     integer NOT NULL DEFAULT 0,
          attempts    integer NOT NULL DEFAULT 0,
          verified    boolean NOT NULL DEFAULT false,
          last_error  text,
          updated_at  timestamptz NOT NULL,
          UNIQUE (request_id, store),
          FOREIGN KEY (request_id, user_id) REFERENCES deletion_requests (id, user_id)
        );
        """
    )
    for table in ("deletion_requests", "deletion_tasks"):
        op.execute(
            f"""
            ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;
            CREATE POLICY {table}_tenant ON {table} FOR ALL TO app_rw
              USING (user_id = app_user_id()) WITH CHECK (user_id = app_user_id());
            GRANT SELECT, INSERT, UPDATE ON {table} TO app_rw;
            """
        )
    op.execute(
        """
        GRANT DELETE ON chunks, embedding_refs, document_versions, artifacts, source_items TO app_rw;

        CREATE FUNCTION document_version_is_current(p_version_id uuid) RETURNS boolean
        LANGUAGE sql STABLE
        AS $$
          SELECT v.version_no = (SELECT max(o.version_no) FROM document_versions o
                                 WHERE o.source_item_id = v.source_item_id)
          FROM document_versions v WHERE v.id = p_version_id
        $$;

        CREATE FUNCTION chunk_eligible(p_chunk_id uuid, p_purpose text, p_include_history boolean)
        RETURNS boolean
        LANGUAGE sql STABLE
        AS $$
          SELECT COALESCE((
            SELECT i.status = 'active'
               AND v.searchable
               AND (p_include_history OR document_version_is_current(v.id))
               AND source_eligible(i.source_id, p_purpose)
            FROM chunks c
            JOIN document_versions v ON v.id = c.document_version_id
            JOIN source_items i ON i.id = v.source_item_id
            WHERE c.id = p_chunk_id), false)
        $$;

        GRANT EXECUTE ON FUNCTION document_version_is_current(uuid),
          chunk_eligible(uuid, text, boolean) TO app_rw;
        """
    )


def downgrade() -> None:
    raise NotImplementedError("forward-only migration: restore from backup instead")
