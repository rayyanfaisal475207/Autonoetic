"""Daily briefing and commitment tracking (MVP3 M3-18).

Revision ID: 0053_briefing_commitments
Revises: 0051_github
Create Date: 2026-12-31

REQ-4.19-01, -04, -05; SAFE-06.

* ``daily_briefings``: one briefing a day at the user's configured time (``scheduled``) and any
  number on demand. ``sections`` holds the items, each with its citations (records of the
  user's: calendar events, goals, milestones, tasks, commitments, conflicts and evidence);
  ``source_item_ids`` the source items they rest on, so deleting one removes the briefing
  (E12). ``scope`` is ``goals_only`` when no calendar is connected, with ``disclosure`` saying
  so.
* ``commitments`` gains its links (a goal, a project entity, a task) and the evidence of its
  status: ``status_set_by`` may now be ``evidence`` (a linked task completed or a reply sent),
  with ``status_evidence`` and ``status_evidence_ref``. A status the user set is never changed
  by evidence (``commitments/evidence.py``).
* ``notifications``: a delivered briefing is a feed item of kind and need type
  ``daily_briefing``.

The list CHECKs are extended from what is in force, so the order of this and other migrations
that extend them does not matter. Number 0053 is provisional (0052 is held for M3-22b): renumber
at landing.

Forward-only: to undo, restore the pre-migration backup.
"""

from alembic import op

revision = "0053_briefing_commitments"
down_revision = "0051_github"
branch_labels = None
depends_on = None


def _extend(table: str, constraint: str, column: str, added: tuple[str, ...]) -> str:
    """Replace a list CHECK with the values in force plus ``added`` (``= ANY`` form).

    The values in force are read in either form a list CHECK takes: quoted literals (``IN``
    lists, ``ARRAY['a', ...]``) and the single array literal ``'{a,b}'::text[]`` that an earlier
    extension wrote. Reading only the first form would drop every value of a CHECK already
    extended once (``notifications_need_type_check`` is, by 0044)."""
    values = ", ".join(f"'{v}'" for v in added)
    return f"""
        DO $$
        DECLARE
          cdef text;
          allowed text[];
        BEGIN
          SELECT pg_get_constraintdef(c.oid) INTO cdef
          FROM pg_constraint c
          WHERE c.conname = '{constraint}' AND c.conrelid = '{table}'::regclass;
          SELECT array_agg(DISTINCT v) INTO allowed FROM (
            SELECT m[1] AS v FROM regexp_matches(cdef, '''([A-Za-z_]+)''', 'g') AS m
            UNION
            SELECT btrim(unnest(string_to_array(m[1], ',')), ' "')
            FROM regexp_matches(cdef, '''[{{]([^}}]*)[}}]''', 'g') AS m
          ) AS found WHERE v <> '';
          IF allowed IS NULL THEN
            RAISE EXCEPTION 'no values read from %', '{constraint}';
          END IF;
          ALTER TABLE {table} DROP CONSTRAINT {constraint};
          EXECUTE format(
            'ALTER TABLE {table} ADD CONSTRAINT {constraint}'
            ' CHECK ({column} = ANY (%L::text[]))',
            ARRAY(SELECT DISTINCT unnest(allowed || ARRAY[{values}]::text[]) ORDER BY 1));
        END $$;
    """


def upgrade() -> None:
    op.execute(_extend("notifications", "notifications_kind_check", "kind", ("daily_briefing",)))
    op.execute(
        _extend("notifications", "notifications_need_type_check", "need_type", ("daily_briefing",))
    )
    op.execute(
        """
        DO $$
        DECLARE
          c record;
        BEGIN
          FOR c IN
            SELECT conname FROM pg_constraint
            WHERE conrelid = 'commitments'::regclass AND contype = 'c'
              AND pg_get_constraintdef(oid) LIKE '%status_set_by%'
          LOOP
            EXECUTE format('ALTER TABLE commitments DROP CONSTRAINT %I', c.conname);
          END LOOP;
        END $$;
        ALTER TABLE commitments
          ADD CONSTRAINT commitments_status_set_by_check
            CHECK (status_set_by IN ('extraction', 'user', 'evidence')),
          ADD COLUMN goal_id             uuid,
          ADD COLUMN project_entity_id   uuid,
          ADD COLUMN task_id             uuid,
          ADD COLUMN status_evidence     text
            CHECK (status_evidence IN ('task_completed', 'reply_sent', 'user_mark')),
          ADD COLUMN status_evidence_ref uuid,
          ADD FOREIGN KEY (goal_id, user_id) REFERENCES goals (id, user_id)
            ON DELETE SET NULL (goal_id),
          ADD FOREIGN KEY (project_entity_id, user_id) REFERENCES entities (id, user_id)
            ON DELETE SET NULL (project_entity_id),
          ADD FOREIGN KEY (task_id, user_id) REFERENCES tasks (id, user_id)
            ON DELETE SET NULL (task_id),
          ADD CONSTRAINT commitments_evidence_ref
            CHECK (status_evidence IS NOT NULL OR status_evidence_ref IS NULL);
        CREATE INDEX commitments_task_idx ON commitments (task_id) WHERE task_id IS NOT NULL;
        CREATE INDEX commitments_goal_idx ON commitments (goal_id) WHERE goal_id IS NOT NULL;

        CREATE TABLE daily_briefings (
          id               uuid PRIMARY KEY,
          user_id          uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
          local_date       date NOT NULL,
          time_zone        text NOT NULL CHECK (length(time_zone) BETWEEN 1 AND 64),
          trigger          text NOT NULL CHECK (trigger IN ('scheduled', 'on_demand')),
          scope            text NOT NULL CHECK (scope IN ('full', 'goals_only')),
          disclosure       text CHECK (length(disclosure) BETWEEN 1 AND 500),
          sections         jsonb NOT NULL CHECK (jsonb_typeof(sections) = 'object'),
          source_item_ids  uuid[] NOT NULL DEFAULT '{}',
          notification_id  uuid,
          config_version   text NOT NULL CHECK (length(config_version) BETWEEN 1 AND 64),
          generated_at     timestamptz NOT NULL,
          UNIQUE (id, user_id),
          CHECK ((scope = 'goals_only') = (disclosure IS NOT NULL))
        );
        CREATE UNIQUE INDEX daily_briefings_one_scheduled
          ON daily_briefings (user_id, local_date) WHERE trigger = 'scheduled';
        CREATE INDEX daily_briefings_latest_idx ON daily_briefings (user_id, generated_at DESC);
        CREATE INDEX daily_briefings_items_idx ON daily_briefings USING gin (source_item_ids);

        ALTER TABLE daily_briefings ENABLE ROW LEVEL SECURITY;
        CREATE POLICY daily_briefings_tenant ON daily_briefings FOR ALL TO app_rw
          USING (user_id = app_user_id()) WITH CHECK (user_id = app_user_id());
        GRANT SELECT, INSERT, UPDATE, DELETE ON daily_briefings TO app_rw;
        CREATE POLICY daily_briefings_eval ON daily_briefings FOR SELECT TO eval_ro
          USING (EXISTS (SELECT 1 FROM users u WHERE u.id = daily_briefings.user_id
                         AND u.data_class = 'synthetic'));
        GRANT SELECT ON daily_briefings TO eval_ro;
        """
    )


def downgrade() -> None:
    raise NotImplementedError("forward-only: restore the pre-migration backup")
