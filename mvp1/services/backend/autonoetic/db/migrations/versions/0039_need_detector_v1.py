"""Need Detector v1 records (MVP3 M3-10; REQ-4.15-01, -03, -17; C23).

``need_predictions`` takes v1's columns beside MVP 1's: which detector wrote the row, what the
need is about (``subject_refs``: kinds and IDs), its confidence, reason codes, validity end and
configuration version, and when the record was closed. ``components`` holds v1's three
confidence factors on v1 rows and the intervention score inputs on v0 rows, as before.

* ``need_type`` accepts the nine allow-listed types and ``status`` the contract's five, with
  ``withdrawn`` for a record whose evidence was deleted.
* A v1 row must be complete; at most one v1 record per topic is open (``closed_at`` null), so a
  need keeps one ID while it holds.
* ``agent_runs.workflow`` accepts ``need_detection``: a background pass that recorded a change.

Expand-only: every column is nullable or has a default, every existing row is v0 and satisfies
the new CHECKs, and MVP 1 code reads and writes the table as before. RLS and grants are
unchanged (migration 0023); evidence stays IDs only.

Downgrade: forward-only. To undo, restore the pre-migration backup.
"""

from alembic import op

revision = "0039_need_detector_v1"
down_revision = "0038_scheduled_jobs"
branch_labels = None
depends_on = None

NEED_TYPES = (
    "'meeting_prep_due', 'deadline_at_risk', 'goal_stalled', 'missing_milestone', "
    "'schedule_conflict', 'commitment_due', 'deadline_changed', 'catchup_due', "
    "'contradiction_detected'"
)
STATUSES = "'detected', 'uncertain', 'no_need', 'resolved', 'expired', 'withdrawn'"


def upgrade() -> None:
    op.execute(
        f"""
        ALTER TABLE need_predictions
          ADD COLUMN detector        text NOT NULL DEFAULT 'v0' CHECK (detector IN ('v0', 'v1')),
          ADD COLUMN subject_refs    jsonb NOT NULL DEFAULT '[]'::jsonb,
          ADD COLUMN need_confidence double precision CHECK (need_confidence BETWEEN 0 AND 1),
          ADD COLUMN reason_codes    text[] NOT NULL DEFAULT '{{}}',
          ADD COLUMN valid_until     timestamptz,
          ADD COLUMN config_version  text REFERENCES config_versions (id),
          ADD COLUMN closed_at       timestamptz;

        ALTER TABLE need_predictions DROP CONSTRAINT need_predictions_need_type_check;
        ALTER TABLE need_predictions ADD CONSTRAINT need_predictions_need_type_check
          CHECK (need_type IN ({NEED_TYPES}));
        ALTER TABLE need_predictions DROP CONSTRAINT need_predictions_status_check;
        ALTER TABLE need_predictions ADD CONSTRAINT need_predictions_status_check
          CHECK (status IN ({STATUSES}));
        ALTER TABLE need_predictions ADD CONSTRAINT need_predictions_v1_check
          CHECK (detector = 'v0' OR (
            need_confidence IS NOT NULL AND valid_until IS NOT NULL
            AND config_version IS NOT NULL AND jsonb_array_length(subject_refs) >= 1
            AND cardinality(reason_codes) >= 1
            AND (status NOT IN ('resolved', 'expired', 'withdrawn') OR closed_at IS NOT NULL)));

        CREATE UNIQUE INDEX need_predictions_open_topic_idx
          ON need_predictions (user_id, topic_key) WHERE detector = 'v1' AND closed_at IS NULL;

        -- The workflow list is read from the constraint in force, so this migration does not
        -- drop a workflow another module's migration added.
        DO $$
        DECLARE
          allowed text[];
        BEGIN
          SELECT array_agg(DISTINCT m[1]) INTO allowed
          FROM pg_constraint c,
               regexp_matches(pg_get_constraintdef(c.oid), '''([a-z_]+)''', 'g') AS m
          WHERE c.conname = 'agent_runs_workflow_check' AND c.conrelid = 'agent_runs'::regclass;
          ALTER TABLE agent_runs DROP CONSTRAINT agent_runs_workflow_check;
          EXECUTE format(
            'ALTER TABLE agent_runs ADD CONSTRAINT agent_runs_workflow_check'
            ' CHECK (workflow = ANY (%L::text[]))', allowed || 'need_detection'::text);
        END $$;
        """
    )


def downgrade() -> None:
    raise NotImplementedError("forward-only migration: restore from backup instead")
