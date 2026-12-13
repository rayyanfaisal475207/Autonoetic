"""Feedback reranking and explanation trust (MVP2 10; REQ-4.17-06, REQ-4.17-08, REQ-4.17-09).

Revision ID: 0036_feedback_rerank
Revises: 0033_commitments_full
Create Date: 2026-12-13

NOTE: reserved for R9 (REMAINING_WORK_PLAN §7). R8's ``0035_meeting_briefs`` is built in
parallel; whichever merges second re-points its ``down_revision`` so the chain stays linear.

Every table here is **derived**: it is rebuilt from ``feedback_events`` (with the questions of
the answers the feedback was about) by the nightly job, which compares the rebuilt rows with
these and repairs them (TC-4.17-05). Nothing here is ever the only record of anything.

* ``query_signatures``: one per group of similar questions of a user. ``centroid`` is the mean
  of the (unit-length) question embeddings assigned to it, under one embedding
  ``model_version``; a question joins the nearest centroid at cosine >= 0.85 (provisional), or
  founds a new signature. The ID is derived from the founding answer, so a rebuild gives the
  same IDs. Stored in PostgreSQL rather than Chroma: a few hundred short vectors per user, read
  with the weights in one tenant transaction.
* ``query_signature_examples``: the answer whose question was assigned to a signature, with that
  question's embedding (so a conversation deletion can rebuild the rest without the embedding
  server). Deleted with the conversation.
* ``retrieval_feedback_weights``: relevance counts per (signature, scope, key), where scope
  ``item`` is a canonical item (a source item, or an item without one) and ``source`` the
  connected source it came from. ``pos``/``neg`` count cited items whose latest rating is
  relevant/not relevant; the weight is ``(pos - neg) / (pos + neg + 2)``.
* ``explanation_trust``: convincing ratings per explanation type (``answer``, ``suggestion``)
  and ISO week (its Monday), latest rating per target; trust is
  ``(yes + 0.5 * partial + 1) / (n + 2)``.

``feedback_events.seq``: insertion order. The feedback rules take the latest rating per target,
and replaying the log must apply ratings in the order they were applied. ``created_at`` can't
say that: under the simulated clock many events share one timestamp (and UUIDv7 IDs within one
millisecond are random), and two concurrent requests can take their timestamps in one order and
the per-user lock in the other. Existing rows are numbered in their physical order.

``reconciliation_runs.store`` also accepts ``feedback``: the nightly rebuild-and-compare is
recorded like the Chroma and Neo4j reconciliations.

RLS like every tenant table (``app_rw`` its own rows, ``eval_ro`` synthetic users only); all four
tables are in the isolation suite. Foreign keys carry ``user_id`` and cascade from the user and
the signature.

Downgrade: forward-only. The tables can be dropped and rebuilt from ``feedback_events``.
"""

from alembic import op

revision = "0036_feedback_rerank"
down_revision = "0033_commitments_full"
branch_labels = None
depends_on = None

# table: privileges for the application role (derived: the rebuild replaces rows)
TENANT_TABLES = {
    "query_signatures": "SELECT, INSERT, UPDATE, DELETE",
    "query_signature_examples": "SELECT, INSERT, UPDATE, DELETE",
    "retrieval_feedback_weights": "SELECT, INSERT, UPDATE, DELETE",
    "explanation_trust": "SELECT, INSERT, UPDATE, DELETE",
}


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE query_signatures (
          id            uuid NOT NULL,
          user_id       uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
          model_version text NOT NULL CHECK (length(model_version) BETWEEN 1 AND 200),
          centroid      double precision[] NOT NULL CHECK (cardinality(centroid) > 0),
          example_count integer NOT NULL CHECK (example_count > 0),
          created_at    timestamptz NOT NULL,
          updated_at    timestamptz NOT NULL,
          PRIMARY KEY (id),
          UNIQUE (id, user_id)
        );
        CREATE INDEX query_signatures_user_idx ON query_signatures (user_id, model_version);

        CREATE TABLE query_signature_examples (
          user_id      uuid NOT NULL,
          message_id   uuid NOT NULL,
          signature_id uuid NOT NULL,
          embedding    double precision[] NOT NULL CHECK (cardinality(embedding) > 0),
          created_at   timestamptz NOT NULL,
          PRIMARY KEY (user_id, message_id),
          FOREIGN KEY (signature_id, user_id) REFERENCES query_signatures (id, user_id)
            ON DELETE CASCADE
        );
        CREATE INDEX query_signature_examples_sig_idx ON query_signature_examples (signature_id);

        CREATE TABLE retrieval_feedback_weights (
          user_id      uuid NOT NULL,
          signature_id uuid NOT NULL,
          scope        text NOT NULL CHECK (scope IN ('item', 'source')),
          item_key     text NOT NULL CHECK (length(item_key) BETWEEN 1 AND 200),
          pos          integer NOT NULL CHECK (pos >= 0),
          neg          integer NOT NULL CHECK (neg >= 0),
          updated_at   timestamptz NOT NULL,
          PRIMARY KEY (user_id, signature_id, scope, item_key),
          CHECK (pos + neg > 0),
          FOREIGN KEY (signature_id, user_id) REFERENCES query_signatures (id, user_id)
            ON DELETE CASCADE
        );
        CREATE INDEX retrieval_feedback_weights_sig_idx
          ON retrieval_feedback_weights (signature_id, scope, item_key);

        CREATE TABLE explanation_trust (
          user_id          uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
          explanation_type text NOT NULL CHECK (explanation_type IN ('answer', 'suggestion')),
          week             date NOT NULL CHECK (extract(isodow FROM week) = 1),
          yes              integer NOT NULL CHECK (yes >= 0),
          partial          integer NOT NULL CHECK (partial >= 0),
          no               integer NOT NULL CHECK (no >= 0),
          updated_at       timestamptz NOT NULL,
          PRIMARY KEY (user_id, explanation_type, week),
          CHECK (yes + partial + no > 0)
        );

        ALTER TABLE feedback_events ADD COLUMN seq bigint GENERATED ALWAYS AS IDENTITY;
        CREATE INDEX feedback_events_seq_idx ON feedback_events (user_id, seq);

        ALTER TABLE reconciliation_runs DROP CONSTRAINT reconciliation_runs_store_check;
        ALTER TABLE reconciliation_runs ADD CONSTRAINT reconciliation_runs_store_check
          CHECK (store IN ('chroma', 'neo4j', 'feedback'));
        """
    )
    for table, privileges in TENANT_TABLES.items():
        op.execute(
            f"""
            ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;
            CREATE POLICY {table}_tenant ON {table} FOR ALL TO app_rw
              USING (user_id = app_user_id()) WITH CHECK (user_id = app_user_id());
            GRANT {privileges} ON {table} TO app_rw;
            CREATE POLICY {table}_eval ON {table} FOR SELECT TO eval_ro
              USING (EXISTS (SELECT 1 FROM users u WHERE u.id = {table}.user_id
                             AND u.data_class = 'synthetic'));
            GRANT SELECT ON {table} TO eval_ro;
            """
        )


def downgrade() -> None:
    raise NotImplementedError("forward-only migration: restore from backup instead")
