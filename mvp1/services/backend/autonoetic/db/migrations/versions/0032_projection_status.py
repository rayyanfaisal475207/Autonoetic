"""Projection status for the Neo4j graph (MVP2 3, C15; REQ-4.8-08 to -11; ADR 006).

Revision ID: 0032_projection_status
Revises: 0034_agent_runs
Create Date: 2026-12-13

``projection_status`` records, per user, what the graph projector last wrote to a derived
store for each canonical node or edge: its ``row_version`` and a ``fingerprint`` (SHA-256 of
everything projected: label or type, version, claim status, endpoints, properties). The
projector compares what PostgreSQL holds now with these rows and writes only what changed
(the "version check"); a row whose fingerprint matches is skipped.

* ``state`` is ``projected`` (the store holds this version) or ``pending`` (the store may not:
  Neo4j was down or the item still has to be removed). Pending rows are the durable graph
  backlog: they survive a lost queue message, and the scheduler drains them when Neo4j is back.
* Keys are ``(user_id, store, item_kind, item_type, canonical_id)``; ``item_type`` is a label
  (``Person`` ...) or relationship type (``WORKS_ON`` ...) from the closed graph vocabulary.
* The table holds IDs, versions and hashes only, never content.

**Cross-user listings for the sync worker.** RLS hides other users from the sync role, by
design, so the jobs that run per user (nightly reconciliation, the graph drain, the backlog
gauge) list users through SECURITY DEFINER functions that return IDs and counts only, like
``claim_due_syncs`` (0008). They are executable by ``connector_rw`` alone, which only the sync
worker login has: the API login cannot call them.

* ``sync_user_ids()``: active users; replaces the evaluation-login listing the nightly
  reconciliation used, which saw synthetic users only.
* ``projection_pending_users(store, limit)``: users with pending projection rows.
* ``projection_backlog(store)``: the number of pending rows (the Grafana backlog gauge).

Row-level security like every tenant table (``app_rw`` sees and writes its own rows;
``eval_ro`` reads synthetic users only); it is in the isolation suite. ``store`` admits
``neo4j`` only: Chroma keeps its own record in ``embedding_refs`` (0006).

Rebuild and reconciliation: the rows are derived bookkeeping. ``autonoetic-admin backfill
--store neo4j`` deletes a user's rows with the user's graph and projects again; reconciliation
compares the graph itself with PostgreSQL and resets the rows it finds wrong.

Downgrade: forward-only. To undo, restore the pre-migration backup; without this table the
graph is simply not projected (the capability flag is off by default).
"""

from alembic import op

revision = "0032_projection_status"
down_revision = "0034_agent_runs"
branch_labels = None
depends_on = None

LABELS = "'Person', 'Organization', 'Project', 'Course', 'Event', 'Document', 'Topic', 'Commitment'"
REL_TYPES = (
    "'WORKS_ON', 'MEMBER_OF', 'SUPERVISES', 'ATTENDS', 'ORGANIZES', 'HAS_DEADLINE', "
    "'MENTIONS', 'ABOUT_TOPIC', 'EVIDENCED_BY', 'OWES', 'SUPERSEDES'"
)


def upgrade() -> None:
    op.execute(
        f"""
        CREATE TABLE projection_status (
          user_id      uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
          store        text NOT NULL CHECK (store IN ('neo4j')),
          item_kind    text NOT NULL CHECK (item_kind IN ('node', 'edge')),
          item_type    text NOT NULL,
          canonical_id uuid NOT NULL,
          row_version  integer NOT NULL CHECK (row_version >= 0),
          fingerprint  text NOT NULL CHECK (fingerprint ~ '^[0-9a-f]{{64}}$'),
          state        text NOT NULL CHECK (state IN ('projected', 'pending')),
          updated_at   timestamptz NOT NULL,
          PRIMARY KEY (user_id, store, item_kind, item_type, canonical_id),
          CHECK ((item_kind = 'node' AND item_type IN ({LABELS}))
                 OR (item_kind = 'edge' AND item_type IN ({REL_TYPES})))
        );
        CREATE INDEX projection_status_pending_idx ON projection_status (store, user_id)
          WHERE state = 'pending';
        CREATE INDEX projection_status_canonical_idx ON projection_status (user_id, canonical_id);

        ALTER TABLE projection_status ENABLE ROW LEVEL SECURITY;
        CREATE POLICY projection_status_tenant ON projection_status FOR ALL TO app_rw
          USING (user_id = app_user_id()) WITH CHECK (user_id = app_user_id());
        GRANT SELECT, INSERT, UPDATE, DELETE ON projection_status TO app_rw;
        CREATE POLICY projection_status_eval ON projection_status FOR SELECT TO eval_ro
          USING (EXISTS (SELECT 1 FROM users u WHERE u.id = projection_status.user_id
                         AND u.data_class = 'synthetic'));
        GRANT SELECT ON projection_status TO eval_ro;

        CREATE FUNCTION sync_user_ids()
        RETURNS SETOF uuid
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp
        AS $$ SELECT id FROM users WHERE status = 'active' ORDER BY id $$;
        REVOKE ALL ON FUNCTION sync_user_ids() FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION sync_user_ids() TO connector_rw;

        CREATE FUNCTION projection_pending_users(p_store text, p_limit integer)
        RETURNS SETOF uuid
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp
        AS $$
          SELECT DISTINCT user_id FROM projection_status
          WHERE store = p_store AND state = 'pending'
          ORDER BY user_id LIMIT greatest(p_limit, 0)
        $$;
        REVOKE ALL ON FUNCTION projection_pending_users(text, integer) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION projection_pending_users(text, integer) TO connector_rw;

        CREATE FUNCTION projection_backlog(p_store text)
        RETURNS bigint
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp
        AS $$
          SELECT count(*) FROM projection_status WHERE store = p_store AND state = 'pending'
        $$;
        REVOKE ALL ON FUNCTION projection_backlog(text) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION projection_backlog(text) TO connector_rw;
        """
    )


def downgrade() -> None:
    raise NotImplementedError("forward-only migration: restore the pre-migration backup instead")
