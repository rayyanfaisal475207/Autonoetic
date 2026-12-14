"""Undo of a rating and suggestion acceptance statistics (MVP2 10; REQ-4.17-05, REQ-4.17-06).

Revision ID: 0037_feedback_undo_stats
Revises: 0036_feedback_rerank
Create Date: 2026-12-15

* ``feedback_events.undoes``: an undo is a feedback event of its own (``feedback_type =
  'undo'``), never a change to the event it undoes: feedback events stay immutable
  (REQ-4.17-05). It names the rating it undoes and copies its target, so deleting a
  conversation deletes the undo with the ratings it was about. The key carries ``user_id``
  (a user can only undo their own rating, whatever the API checks) and cascades. One undo per
  rating (``feedback_events_undoes_idx``): undoing twice is idempotent.
* ``suggestion_acceptance``: the acceptance statistics the nightly rebuild recomputes and
  compares with the weights and trust (REQ-4.17-06, TC-4.17-05). Per suggestion rule (the
  need type) and ISO week (its Monday): how many suggestions' latest outcome was ``accept``,
  ``snooze`` or ``dismiss``, the latest outcome per suggestion winning in the week it was
  given. The acceptance rate is ``(accepted + 1) / (n + 2)`` (Beta-smoothed, prior 0.5; main
  plan, "Expected usefulness"). Derived like the 0036 tables: rebuilt from
  ``feedback_events`` and never the only record of anything.

  Existing outcomes are counted here, by the same rule the API applies (the latest outcome
  per suggestion, in the week of the first of its latest outcomes in a row with that value:
  a repeat changes nothing), so the first nightly rebuild finds no drift.

RLS like every tenant table (``app_rw`` its own rows, ``eval_ro`` synthetic users only); the
table is in the isolation suite.

Downgrade: forward-only. The table can be dropped and rebuilt from ``feedback_events``.
"""

from alembic import op

revision = "0037_feedback_undo_stats"
down_revision = "0036_feedback_rerank"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE feedback_events DROP CONSTRAINT feedback_events_feedback_type_check;
        ALTER TABLE feedback_events ADD CONSTRAINT feedback_events_feedback_type_check
          CHECK (feedback_type IN (
            'correct', 'delete', 'confirm', 'relevant', 'not_relevant', 'convincing',
            'partial', 'not_convincing', 'accept', 'snooze', 'dismiss', 'undo'));
        ALTER TABLE feedback_events ADD CONSTRAINT feedback_events_id_user_key
          UNIQUE (id, user_id);
        ALTER TABLE feedback_events ADD COLUMN undoes uuid;
        ALTER TABLE feedback_events ADD CONSTRAINT feedback_events_undoes_fkey
          FOREIGN KEY (undoes, user_id) REFERENCES feedback_events (id, user_id)
          ON DELETE CASCADE;
        ALTER TABLE feedback_events ADD CONSTRAINT feedback_events_undo_check
          CHECK ((feedback_type = 'undo') = (undoes IS NOT NULL) AND undoes IS DISTINCT FROM id);
        CREATE UNIQUE INDEX feedback_events_undoes_idx ON feedback_events (user_id, undoes)
          WHERE undoes IS NOT NULL;

        CREATE TABLE suggestion_acceptance (
          user_id    uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
          rule       text NOT NULL CHECK (length(rule) BETWEEN 1 AND 100),
          week       date NOT NULL CHECK (extract(isodow FROM week) = 1),
          accepted   integer NOT NULL CHECK (accepted >= 0),
          snoozed    integer NOT NULL CHECK (snoozed >= 0),
          dismissed  integer NOT NULL CHECK (dismissed >= 0),
          updated_at timestamptz NOT NULL,
          PRIMARY KEY (user_id, rule, week),
          CHECK (accepted + snoozed + dismissed > 0)
        );

        WITH outcomes AS (
          SELECT e.user_id, e.target_id, e.feedback_type, e.created_at, e.seq,
                 lag(e.feedback_type) OVER (PARTITION BY e.user_id, e.target_id ORDER BY e.seq)
                   AS before
          FROM feedback_events e
          WHERE e.target_type = 'suggestion' AND e.feedback_type IN ('accept', 'snooze', 'dismiss')
        ), standing AS (
          SELECT DISTINCT ON (user_id, target_id) user_id, target_id, feedback_type,
                 (created_at AT TIME ZONE 'UTC')::date AS day
          FROM outcomes WHERE before IS DISTINCT FROM feedback_type
          ORDER BY user_id, target_id, seq DESC
        )
        INSERT INTO suggestion_acceptance (user_id, rule, week, accepted, snoozed, dismissed,
                                           updated_at)
        SELECT o.user_id, s.rule, o.day - (extract(isodow FROM o.day)::int - 1) AS week,
               count(*) FILTER (WHERE o.feedback_type = 'accept'),
               count(*) FILTER (WHERE o.feedback_type = 'snooze'),
               count(*) FILTER (WHERE o.feedback_type = 'dismiss'),
               now()
        FROM standing o JOIN suggestions s ON s.id = o.target_id AND s.user_id = o.user_id
        GROUP BY o.user_id, s.rule, week;

        ALTER TABLE suggestion_acceptance ENABLE ROW LEVEL SECURITY;
        CREATE POLICY suggestion_acceptance_tenant ON suggestion_acceptance FOR ALL TO app_rw
          USING (user_id = app_user_id()) WITH CHECK (user_id = app_user_id());
        GRANT SELECT, INSERT, UPDATE, DELETE ON suggestion_acceptance TO app_rw;
        CREATE POLICY suggestion_acceptance_eval ON suggestion_acceptance FOR SELECT TO eval_ro
          USING (EXISTS (SELECT 1 FROM users u WHERE u.id = suggestion_acceptance.user_id
                         AND u.data_class = 'synthetic'));
        GRANT SELECT ON suggestion_acceptance TO eval_ro;
        """
    )


def downgrade() -> None:
    raise NotImplementedError("forward-only migration: restore from backup instead")
