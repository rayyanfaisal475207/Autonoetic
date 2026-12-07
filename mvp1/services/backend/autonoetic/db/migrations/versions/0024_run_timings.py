"""Per-stage answer timing on runs (MVP 1 Phase 4, MC6).

Revision ID: 0024_run_timings
Revises: 0023_notifications
Create Date: 2026-12-07

SRS PERF-02 (retrieval), PERF-03 (first token), QUAL-10; Test Plan TC-PERF-01 (E26).

``agent_runs.latency_ms`` is the whole answer. Retrieval and the time to the first answer
event are kept apart, so E26 reports each against its own target:

* ``retrieval_ms``: planning the query, retrieving and building the evidence package;
* ``first_token_ms``: from the request to the first answer content sent to the client (an
  answer's first claim, or the abstention). Answers are verified before they are shown, so it
  includes generation and verification.
"""

from alembic import op

revision = "0024_run_timings"
down_revision = "0023_notifications"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE agent_runs
          ADD COLUMN retrieval_ms double precision CHECK (retrieval_ms >= 0),
          ADD COLUMN first_token_ms double precision CHECK (first_token_ms >= 0);
        """
    )


def downgrade() -> None:
    raise NotImplementedError("forward-only migration: restore from backup instead")
