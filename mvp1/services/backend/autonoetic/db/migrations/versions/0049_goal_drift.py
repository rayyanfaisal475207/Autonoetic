"""Goal drift check-ins: the ``checkin_answered`` history event (MVP3 M3-09).

Revision ID: 0049_goal_drift
Revises: 0047_plans
Create Date: 2026-12-30

REQ-4.13-14; BR-02. A drift check-in offers archive, adjust and re-commit; the user's answer is
written to the goal's append-only history as ``checkin_answered`` (``goals/drift.py``). It is the
user's own decision, so like a status change it may only be recorded with actor ``user``. The
event list and the actor rule are extended from what is in force, so the order of this and any
other migration that extends them does not matter.

The revision number is provisional: M3-04 (0048) and M3-13 (0050) run at the same time, and this
file is renumbered onto whichever lands first. Forward-only: to undo, restore the pre-migration
backup.
"""

from alembic import op

revision = "0049_goal_drift"
down_revision = "0047_plans"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        DO $$
        DECLARE
          allowed text[];
          c record;
        BEGIN
          -- The event list in force, plus the new event.
          SELECT array_agg(DISTINCT m[1]) INTO allowed
          FROM pg_constraint k,
               regexp_matches(pg_get_constraintdef(k.oid), '''([a-z_]+)''', 'g') AS m
          WHERE k.conname = 'goal_events_event_check' AND k.conrelid = 'goal_events'::regclass;
          ALTER TABLE goal_events DROP CONSTRAINT goal_events_event_check;
          EXECUTE format(
            'ALTER TABLE goal_events ADD CONSTRAINT goal_events_event_check'
            ' CHECK (event = ANY (%L::text[]))',
            ARRAY(SELECT DISTINCT unnest(allowed || ARRAY['checkin_answered']::text[]) ORDER BY 1));
          -- BR-02's actor rule (an unnamed table CHECK): the same rule under a name.
          FOR c IN
            SELECT conname FROM pg_constraint
            WHERE conrelid = 'goal_events'::regclass AND contype = 'c'
              AND pg_get_constraintdef(oid) LIKE '%actor%'
              AND pg_get_constraintdef(oid) LIKE '%status_changed%'
          LOOP
            EXECUTE format('ALTER TABLE goal_events DROP CONSTRAINT %I', c.conname);
          END LOOP;
        END $$;
        ALTER TABLE goal_events ADD CONSTRAINT goal_events_user_decisions CHECK (
          (event NOT IN ('status_changed', 'condition_confirmed', 'checkpoint_reported')
           OR actor IN ('user', 'provider_verified'))
          AND (event <> 'checkin_answered' OR actor = 'user'));
        """
    )


def downgrade() -> None:
    raise NotImplementedError("forward-only migration: restore from backup instead")
