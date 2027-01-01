"""Accounts, documents and audit (MVP 1-3 completion plan, package R4).

Revision ID: 0060_accounts_documents_audit
Revises: 0059_connectors_deletion
Create Date: 2027-01-01

SEC-11, REQ-4.3-13.

* ``user_audit_events(actions, before, limit)``: the signed-in user's own audit rows whose
  action is one of ``actions``, newest first, without ``details`` or ``ip_hash``. The
  application role still has no SELECT on ``audit_log`` (0002); this definer function is its
  only way to read it, and it reads ``app_user_id()``'s rows only. The route passes the
  allow-list in ``policy/audit_events.py``.
* ``embedding_versions``: one row per embedding model the deployment has used. Exactly one is
  ``active`` (a partial unique index): retrieval reads the active model's collections, and a
  new model is ``building`` until ``autonoetic-admin backfill --store chroma --reembed`` has
  embedded every user's chunks with it, then becomes active while the old one is ``retired``.
  It holds no user data (model names, the embedder kind, the dimension and the server URL),
  so its policies let the application role read and write every row.

R2 holds 0058 and is re-pointed to follow 0059: at landing, ``down_revision`` is the newest
single head on main.

Forward-only: to undo, restore the pre-migration backup.
"""

from alembic import op

revision = "0060_accounts_documents_audit"
down_revision = "0059_connectors_deletion"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE FUNCTION user_audit_events(p_actions text[], p_before bigint, p_limit integer)
        RETURNS TABLE (
          seq bigint, actor text, action text, target_type text, target_id text,
          created_at timestamptz
        )
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp
        AS $$
          SELECT a.seq, a.actor, a.action, a.target_type, a.target_id, a.created_at
          FROM audit_log a
          WHERE app_user_id() IS NOT NULL
            AND a.user_id = app_user_id()
            AND a.action = ANY (p_actions)
            AND (p_before IS NULL OR a.seq < p_before)
          ORDER BY a.seq DESC
          LIMIT least(greatest(coalesce(p_limit, 50), 1), 101)
        $$;
        REVOKE ALL ON FUNCTION user_audit_events(text[], bigint, integer) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION user_audit_events(text[], bigint, integer) TO app_rw;
        """
    )
    op.execute(
        """
        CREATE TABLE embedding_versions (
          model_version text PRIMARY KEY CHECK (length(model_version) BETWEEN 1 AND 200),
          embedder      text NOT NULL CHECK (embedder IN ('hash', 'http', 'ollama', 'openai')),
          dimension     integer NOT NULL CHECK (dimension > 0),
          server_url    text,
          status        text NOT NULL CHECK (status IN ('building', 'active', 'retired')),
          created_at    timestamptz NOT NULL,
          activated_at  timestamptz,
          retired_at    timestamptz
        );
        CREATE UNIQUE INDEX embedding_versions_one_active ON embedding_versions ((true))
          WHERE status = 'active';
        ALTER TABLE embedding_versions ENABLE ROW LEVEL SECURITY;
        CREATE POLICY embedding_versions_read ON embedding_versions FOR SELECT
          TO app_rw, eval_ro USING (true);
        CREATE POLICY embedding_versions_add ON embedding_versions FOR INSERT
          TO app_rw WITH CHECK (true);
        CREATE POLICY embedding_versions_switch ON embedding_versions FOR UPDATE
          TO app_rw USING (true) WITH CHECK (true);
        GRANT SELECT, INSERT, UPDATE ON embedding_versions TO app_rw;
        GRANT SELECT ON embedding_versions TO eval_ro;
        """
    )


def downgrade() -> None:
    raise NotImplementedError("forward-only migration: restore the pre-migration backup")
