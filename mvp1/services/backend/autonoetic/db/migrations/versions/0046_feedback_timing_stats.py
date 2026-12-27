"""Typed feedback handlers for MVP 3 (MVP3 M3-15; REQ-4.17-02, -03, -06; REQ-4.13-14).

Revision ID: 0046_feedback_timing_stats
Revises: 0044_suggestion_generator
Create Date: 2026-12-27

Each suggestion outcome updates only its own aggregate (REQ-4.17-03):

* ``feedback_events.feedback_type`` accepts ``reject`` (accept or reject a suggestion: closed as
  not useful, the topic not blocked) and ``not_now`` (timing: put off for now);
  ``suggestions.status`` accepts ``rejected`` (the list in force is read and extended, so no
  status another migration added is dropped).
* ``suggestion_acceptance`` counts accept or reject outcomes only: ``accepted``, ``rejected``
  and ``dismissed`` ("Don't suggest this" is a rejection that also blocks the topic). A snooze is
  timing feedback, so its ``snoozed`` column is dropped and the rows are recounted from
  ``feedback_events`` by the rule the API and the nightly rebuild apply (``feedback.model``).
* ``timing_feedback_stats``: the Timing Engine's receptiveness records. Per need type, ISO week
  (its Monday) and local three-hour bin (``hour_bin`` 0 = 00:00–02:59 in the user's zone), how
  many suggestions' latest timing feedback was ``snooze`` or ``not_now``. Filled from the
  existing snoozes (in the user's current zone).
* ``plan_suggestion_counts``: per goal and UTC day, how many suggestions about the goal (their
  need's subjects name it or one of its milestones) were last accepted, rejected, dismissed or
  deferred (snoozed or put off). Drift reads it (REQ-4.13-14: "at least 3 snoozed or dismissed
  plan suggestions in 14 days"). Deleting a goal deletes its counts. Filled from the existing
  outcomes.

All three are derived like the 0036 and 0037 tables: rebuilt nightly from ``feedback_events`` and
compared (REQ-4.17-06), never the only record of anything. The backfills use the same rules, so
the first nightly rebuild finds no drift.

RLS like every tenant table (``app_rw`` its own rows, ``eval_ro`` synthetic users only); the new
tables are in the isolation suite.

Downgrade: forward-only. The tables can be dropped and rebuilt from ``feedback_events``.
"""

from alembic import op

revision = "0046_feedback_timing_stats"
down_revision = "0044_suggestion_generator"
branch_labels = None
depends_on = None


def _extend(table: str, constraint: str, column: str, added: tuple[str, ...]) -> str:
    """Replace a list CHECK with the values in force plus ``added`` (``= ANY`` form)."""
    values = ", ".join(f"'{v}'" for v in added)
    return f"""
        DO $$
        DECLARE
          allowed text[];
        BEGIN
          SELECT array_agg(DISTINCT m[1]) INTO allowed
          FROM pg_constraint c,
               regexp_matches(pg_get_constraintdef(c.oid), '''([A-Za-z_]+)''', 'g') AS m
          WHERE c.conname = '{constraint}' AND c.conrelid = '{table}'::regclass;
          ALTER TABLE {table} DROP CONSTRAINT {constraint};
          EXECUTE format(
            'ALTER TABLE {table} ADD CONSTRAINT {constraint}'
            ' CHECK ({column} = ANY (%L::text[]))',
            ARRAY(SELECT DISTINCT unnest(allowed || ARRAY[{values}]::text[]) ORDER BY 1));
        END $$;
    """


def _rls(table: str) -> str:
    return f"""
        ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;
        CREATE POLICY {table}_tenant ON {table} FOR ALL TO app_rw
          USING (user_id = app_user_id()) WITH CHECK (user_id = app_user_id());
        GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO app_rw;
        CREATE POLICY {table}_eval ON {table} FOR SELECT TO eval_ro
          USING (EXISTS (SELECT 1 FROM users u WHERE u.id = {table}.user_id
                         AND u.data_class = 'synthetic'));
        GRANT SELECT ON {table} TO eval_ro;
    """


# The latest outcome per suggestion among ``types``, in the day of the first of its latest
# outcomes in a row of the same ``kind`` (a repeat changes nothing): ``feedback.model.standing``.
def _standing(types: str, kind: str = "e.feedback_type") -> str:
    return f"""
        outcomes AS (
          SELECT e.user_id, e.target_id, e.created_at, e.seq, {kind} AS kind,
                 lag({kind}) OVER (PARTITION BY e.user_id, e.target_id ORDER BY e.seq) AS before
          FROM feedback_events e
          WHERE e.target_type = 'suggestion' AND e.feedback_type IN ({types})
        ), standing AS (
          SELECT DISTINCT ON (user_id, target_id) user_id, target_id, kind, created_at
          FROM outcomes WHERE before IS DISTINCT FROM kind
          ORDER BY user_id, target_id, seq DESC
        )
    """


PLAN_KIND = (
    "CASE e.feedback_type WHEN 'accept' THEN 'accepted' WHEN 'reject' THEN 'rejected'"
    " WHEN 'dismiss' THEN 'dismissed' ELSE 'deferred' END"
)


def upgrade() -> None:
    op.execute(
        _extend(
            "feedback_events",
            "feedback_events_feedback_type_check",
            "feedback_type",
            ("reject", "not_now"),
        )
    )
    op.execute(_extend("suggestions", "suggestions_status_check", "status", ("rejected",)))
    op.execute(
        f"""
        ALTER TABLE suggestion_acceptance DROP COLUMN snoozed;
        ALTER TABLE suggestion_acceptance
          ADD COLUMN rejected integer NOT NULL DEFAULT 0 CHECK (rejected >= 0);
        DELETE FROM suggestion_acceptance;
        WITH {_standing("'accept', 'reject', 'dismiss'")}
        INSERT INTO suggestion_acceptance (user_id, rule, week, accepted, rejected, dismissed,
                                           updated_at)
        SELECT o.user_id, s.rule, o.day - (extract(isodow FROM o.day)::int - 1) AS week,
               count(*) FILTER (WHERE o.kind = 'accept'),
               count(*) FILTER (WHERE o.kind = 'reject'),
               count(*) FILTER (WHERE o.kind = 'dismiss'),
               now()
        FROM (SELECT *, (created_at AT TIME ZONE 'UTC')::date AS day FROM standing) o
        JOIN suggestions s ON s.id = o.target_id AND s.user_id = o.user_id
        GROUP BY o.user_id, s.rule, week;
        ALTER TABLE suggestion_acceptance ALTER COLUMN rejected DROP DEFAULT;
        ALTER TABLE suggestion_acceptance ADD CONSTRAINT suggestion_acceptance_counted
          CHECK (accepted + rejected + dismissed > 0);

        CREATE TABLE timing_feedback_stats (
          user_id    uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
          rule       text NOT NULL CHECK (length(rule) BETWEEN 1 AND 100),
          week       date NOT NULL CHECK (extract(isodow FROM week) = 1),
          hour_bin   smallint NOT NULL CHECK (hour_bin BETWEEN 0 AND 7),
          snoozed    integer NOT NULL CHECK (snoozed >= 0),
          not_now    integer NOT NULL CHECK (not_now >= 0),
          updated_at timestamptz NOT NULL,
          PRIMARY KEY (user_id, rule, week, hour_bin),
          CHECK (snoozed + not_now > 0)
        );
        WITH {_standing("'snooze', 'not_now'")}
        INSERT INTO timing_feedback_stats (user_id, rule, week, hour_bin, snoozed, not_now,
                                           updated_at)
        SELECT o.user_id, s.rule, o.day - (extract(isodow FROM o.day)::int - 1) AS week, o.bin,
               count(*) FILTER (WHERE o.kind = 'snooze'),
               count(*) FILTER (WHERE o.kind = 'not_now'),
               now()
        FROM (SELECT st.*, (st.created_at AT TIME ZONE 'UTC')::date AS day,
                     extract(hour FROM st.created_at AT TIME ZONE u.timezone)::int / 3 AS bin
              FROM standing st JOIN users u ON u.id = st.user_id) o
        JOIN suggestions s ON s.id = o.target_id AND s.user_id = o.user_id
        GROUP BY o.user_id, s.rule, week, o.bin;

        CREATE TABLE plan_suggestion_counts (
          user_id    uuid NOT NULL,
          goal_id    uuid NOT NULL,
          day        date NOT NULL,
          accepted   integer NOT NULL CHECK (accepted >= 0),
          rejected   integer NOT NULL CHECK (rejected >= 0),
          dismissed  integer NOT NULL CHECK (dismissed >= 0),
          deferred   integer NOT NULL CHECK (deferred >= 0),
          updated_at timestamptz NOT NULL,
          PRIMARY KEY (user_id, goal_id, day),
          FOREIGN KEY (goal_id, user_id) REFERENCES goals (id, user_id) ON DELETE CASCADE,
          CHECK (accepted + rejected + dismissed + deferred > 0)
        );
        WITH {_standing("'accept', 'reject', 'dismiss', 'snooze', 'not_now'", PLAN_KIND)},
        goals_of AS (
          SELECT DISTINCT s.id AS suggestion_id, g.id AS goal_id
          FROM suggestions s
          JOIN suggestion_candidates c ON c.id = s.candidate_id
          JOIN need_predictions n ON n.id = c.need_id
          CROSS JOIN LATERAL jsonb_array_elements(n.subject_refs) r
          LEFT JOIN milestones m ON r->>'kind' = 'milestone' AND m.id::text = r->>'id'
          JOIN goals g ON g.id::text = CASE WHEN r->>'kind' = 'goal' THEN r->>'id'
                                            ELSE m.goal_id::text END
          WHERE r->>'kind' IN ('goal', 'milestone')
        )
        INSERT INTO plan_suggestion_counts (user_id, goal_id, day, accepted, rejected, dismissed,
                                            deferred, updated_at)
        SELECT o.user_id, g.goal_id, (o.created_at AT TIME ZONE 'UTC')::date AS day,
               count(*) FILTER (WHERE o.kind = 'accepted'),
               count(*) FILTER (WHERE o.kind = 'rejected'),
               count(*) FILTER (WHERE o.kind = 'dismissed'),
               count(*) FILTER (WHERE o.kind = 'deferred'),
               now()
        FROM standing o JOIN goals_of g ON g.suggestion_id = o.target_id
        GROUP BY o.user_id, g.goal_id, day;

        {_rls("timing_feedback_stats")}
        {_rls("plan_suggestion_counts")}
        """
    )


def downgrade() -> None:
    raise NotImplementedError("forward-only migration: restore from backup instead")
