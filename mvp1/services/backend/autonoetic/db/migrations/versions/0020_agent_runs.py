"""Run records: one row per answer, extraction and suggestion run (MVP 1 Phase 4, MC3).

Revision ID: 0020_agent_runs
Revises: 0019_idempotency_keys
Create Date: 2026-12-07

SRS REQ-4.22-13, REQ-4.9-14, QUAL-06; SDS data model "agent_runs, decision_traces".

* ``agent_runs``: the workflow (``cross_source_qa``, ``memory_extraction``, ``suggestion``),
  trigger, condition, configuration version, status, termination reason, steps with their
  timing, model calls and tokens, the limits that applied, and latency.
* ``decision_traces``: one per run, IDs and reason codes only, never source or question text.
* ``chat_messages.run_id``, ``suggestions.run_id`` and ``eval_case_results.run_id`` link an
  output to the run that produced it.
* ``config_versions``: the application may register a configuration version (insert only;
  versions are content-addressed, so a row is never changed).
"""

from alembic import op

revision = "0020_agent_runs"
down_revision = "0019_idempotency_keys"
branch_labels = None
depends_on = None

TENANT_TABLES = ("agent_runs", "decision_traces")


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE agent_runs (
          id                 uuid PRIMARY KEY,
          user_id            uuid NOT NULL REFERENCES users (id) ON DELETE RESTRICT,
          workflow           text NOT NULL CHECK (workflow IN (
                               'cross_source_qa', 'memory_extraction', 'suggestion')),
          trigger            text NOT NULL CHECK (trigger IN (
                               'user', 'regenerate', 'system', 'evaluation')),
          condition          text CHECK (condition IN ('A', 'B', 'B_prime', 'C', 'D')),
          config_version     text NOT NULL REFERENCES config_versions (id),
          status             text NOT NULL CHECK (status IN (
                               'running', 'succeeded', 'abstained', 'partial', 'failed')),
          termination_reason text,
          steps              jsonb NOT NULL DEFAULT '[]'::jsonb,
          model_calls        integer NOT NULL DEFAULT 0 CHECK (model_calls >= 0),
          tokens_in          integer NOT NULL DEFAULT 0 CHECK (tokens_in >= 0),
          tokens_out         integer NOT NULL DEFAULT 0 CHECK (tokens_out >= 0),
          limits             jsonb NOT NULL DEFAULT '{}'::jsonb,
          latency_ms         double precision,
          started_at         timestamptz NOT NULL,
          finished_at        timestamptz,
          UNIQUE (id, user_id),
          CHECK ((status = 'running') = (finished_at IS NULL))
        );
        CREATE INDEX agent_runs_user_idx ON agent_runs (user_id, workflow, started_at);

        CREATE TABLE decision_traces (
          run_id     uuid PRIMARY KEY,
          user_id    uuid NOT NULL,
          trace      jsonb NOT NULL,
          created_at timestamptz NOT NULL,
          FOREIGN KEY (run_id, user_id) REFERENCES agent_runs (id, user_id)
        );

        ALTER TABLE chat_messages ADD COLUMN run_id uuid;
        ALTER TABLE chat_messages ADD FOREIGN KEY (run_id, user_id) REFERENCES agent_runs (id, user_id);
        ALTER TABLE suggestions ADD COLUMN run_id uuid;
        ALTER TABLE suggestions ADD FOREIGN KEY (run_id, user_id) REFERENCES agent_runs (id, user_id);
        ALTER TABLE eval_case_results ADD COLUMN run_id uuid REFERENCES agent_runs (id) ON DELETE SET NULL;

        GRANT INSERT ON config_versions TO app_rw;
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
