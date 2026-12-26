"""Timing Engine v1 decisions (MVP3 M3-12; REQ-4.15-09, -17; REQ-4.16-05; C24).

``timing_decisions`` takes the ``TimingDecision`` v1 columns beside MVP 1's: which engine wrote
the row, the scheduled time, the digest, the suppress reason, the latest useful time, the
timing confidence and its components, the reason codes, whether the receptiveness adjustment
was applied, the configuration version, and ``reentry_key`` for a decision made when a snooze
ended (``suggestion:<id>`` or ``snooze:<id>``).

* ``decision`` accepts the five kinds: ``deliver_now``, ``schedule_at``, ``bundle_into``,
  ``in_app_only`` and ``suppress``.
* A v0 row keeps MVP 1's rule (a suggestion exactly when delivered now). A v1 row links a
  suggestion only when its card was shown (``deliver_now`` or ``in_app_only``), carries exactly
  the field its kind needs, and is complete.
* ``agent_runs`` is unchanged: a re-entry pass is a ``suggestion`` run with trigger ``system``.

Expand-only: every column is nullable or has a default, every existing row is v0 and satisfies
the new CHECKs, and MVP 1 code reads and writes the table as before. RLS and grants are
unchanged (migration 0023): the table stays SELECT and INSERT for the application.

Downgrade: forward-only. To undo, restore the pre-migration backup.
"""

from alembic import op

revision = "0041_timing_engine"
down_revision = "0040_goals"
branch_labels = None
depends_on = None

KINDS = "'deliver_now', 'schedule_at', 'bundle_into', 'in_app_only', 'suppress'"


def upgrade() -> None:
    op.execute(
        f"""
        ALTER TABLE timing_decisions
          ADD COLUMN engine                text NOT NULL DEFAULT 'v0'
                                           CHECK (engine IN ('v0', 'v1')),
          ADD COLUMN scheduled_for         timestamptz,
          ADD COLUMN digest_id             uuid,
          ADD COLUMN suppress_reason       text
                                           CHECK (suppress_reason ~ '^[A-Z][A-Z0-9_]{{0,63}}$'),
          ADD COLUMN latest_useful_at      timestamptz,
          ADD COLUMN timing_confidence     double precision
                                           CHECK (timing_confidence BETWEEN 0 AND 1),
          ADD COLUMN components            jsonb,
          ADD COLUMN reason_codes          text[] NOT NULL DEFAULT '{{}}',
          ADD COLUMN receptiveness_applied boolean NOT NULL DEFAULT false,
          ADD COLUMN config_version        text REFERENCES config_versions (id),
          ADD COLUMN reentry_key           text
                                           CHECK (reentry_key ~ '^(suggestion|snooze):[0-9a-f-]{{36}}$');

        ALTER TABLE timing_decisions DROP CONSTRAINT timing_decisions_decision_check;
        ALTER TABLE timing_decisions ADD CONSTRAINT timing_decisions_decision_check
          CHECK (decision IN ({KINDS}));
        ALTER TABLE timing_decisions DROP CONSTRAINT timing_decisions_check;
        ALTER TABLE timing_decisions ADD CONSTRAINT timing_decisions_v0_check
          CHECK (engine = 'v1' OR (
            decision IN ('deliver_now', 'suppress')
            AND (decision = 'deliver_now') = (suggestion_id IS NOT NULL)));
        ALTER TABLE timing_decisions ADD CONSTRAINT timing_decisions_v1_check
          CHECK (engine = 'v0' OR (
            timing_confidence IS NOT NULL AND components IS NOT NULL
            AND config_version IS NOT NULL AND cardinality(reason_codes) >= 1
            AND (suggestion_id IS NULL OR decision IN ('deliver_now', 'in_app_only'))
            AND (decision = 'schedule_at') = (scheduled_for IS NOT NULL)
            AND (decision = 'bundle_into') = (digest_id IS NOT NULL)
            AND (decision = 'suppress') = (suppress_reason IS NOT NULL)
            AND (scheduled_for IS NULL OR scheduled_for >= decided_at)
            AND (scheduled_for IS NULL OR latest_useful_at IS NULL
                 OR scheduled_for <= latest_useful_at)));

        CREATE INDEX timing_decisions_reentry_idx
          ON timing_decisions (user_id, reentry_key) WHERE reentry_key IS NOT NULL;
        CREATE INDEX timing_decisions_interruptions_idx
          ON timing_decisions (user_id, decided_at)
          WHERE engine = 'v1' AND decision = 'deliver_now' AND suggestion_id IS NOT NULL;
        """
    )


def downgrade() -> None:
    raise NotImplementedError("forward-only migration: restore from backup instead")
