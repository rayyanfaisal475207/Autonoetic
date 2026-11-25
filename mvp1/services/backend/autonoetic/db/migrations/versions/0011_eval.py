"""Evaluation run provenance (F10, A1): dataset versions, runs and per-case results.

Revision ID: 0011_eval
Revises: 0010_retrieval_eligibility
Create Date: 2026-11-26

* ``dataset_versions``: which worlds a run used, with their content hash. A locked-test
  partition cannot be recorded here: those worlds stay with the custodian (E-06).
* ``eval_runs``: one row per condition (A, B, B′, C, later D) and world: config, git SHA,
  models, prompt versions, status and metrics. ``is_final`` stays false until a configuration
  is frozen (MVP1 9).
* ``eval_case_results``: one row per case: the output, automatic scores, latency and error.
  A result may refer only to a synthetic user.

Only the evaluation role (``eval_ro``, which already reads synthetic users only) may write
these tables; the application role cannot read or change them.
"""

from alembic import op

revision = "0011_eval"
down_revision = "0010_retrieval_eligibility"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE dataset_versions (
          id            uuid PRIMARY KEY,
          dataset       text NOT NULL CHECK (dataset IN (
                          'rpwc', 'worlds_dev', 'worlds_val', 'extraction_gold')),
          version       text NOT NULL,
          partition     text NOT NULL CHECK (partition IN (
                          'model_selection', 'development', 'validation', 'pilot')),
          world_ids     text[] NOT NULL DEFAULT '{}',
          content_hash  text NOT NULL,
          access_class  text NOT NULL DEFAULT 'open' CHECK (access_class IN ('open', 'restricted')),
          created_at    timestamptz NOT NULL,
          UNIQUE (dataset, version, content_hash)
        );

        CREATE TABLE eval_runs (
          id                 uuid PRIMARY KEY,
          dataset_version_id uuid NOT NULL REFERENCES dataset_versions (id),
          world_id           text NOT NULL,
          condition          text NOT NULL CHECK (condition IN ('A', 'B', 'B_prime', 'C', 'D')),
          config_version     text NOT NULL,
          git_sha            text NOT NULL,
          model_keys         jsonb NOT NULL,
          prompt_versions    jsonb NOT NULL,
          status             text NOT NULL CHECK (status IN ('running', 'succeeded', 'failed')),
          is_final           boolean NOT NULL DEFAULT false CHECK (NOT is_final),
          metrics            jsonb NOT NULL DEFAULT '{}'::jsonb,
          started_at         timestamptz NOT NULL,
          finished_at        timestamptz
        );
        CREATE INDEX eval_runs_world_idx ON eval_runs (world_id, condition, started_at);

        CREATE TABLE eval_case_results (
          eval_run_id uuid NOT NULL REFERENCES eval_runs (id),
          case_id     text NOT NULL,
          user_id     uuid REFERENCES users (id),
          output_ref  jsonb NOT NULL,
          auto_scores jsonb NOT NULL,
          latency_ms  double precision,
          error       text,
          PRIMARY KEY (eval_run_id, case_id)
        );

        ALTER TABLE dataset_versions ENABLE ROW LEVEL SECURITY;
        ALTER TABLE eval_runs ENABLE ROW LEVEL SECURITY;
        ALTER TABLE eval_case_results ENABLE ROW LEVEL SECURITY;
        CREATE POLICY dataset_versions_eval ON dataset_versions FOR ALL TO eval_ro
          USING (true) WITH CHECK (true);
        CREATE POLICY eval_runs_eval ON eval_runs FOR ALL TO eval_ro
          USING (true) WITH CHECK (true);
        CREATE POLICY eval_case_results_eval ON eval_case_results FOR ALL TO eval_ro
          USING (true)
          WITH CHECK (user_id IS NULL OR EXISTS (
            SELECT 1 FROM users u WHERE u.id = eval_case_results.user_id
              AND u.data_class = 'synthetic'));
        GRANT SELECT, INSERT, UPDATE ON dataset_versions, eval_runs, eval_case_results TO eval_ro;
        """
    )


def downgrade() -> None:
    raise NotImplementedError("forward-only migration: restore from backup instead")
