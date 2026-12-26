"""Goals, their history, milestones, checkpoints and the onboarding interview (MVP3 M3-05).

Revision ID: 0040_goals
Revises: 0039_need_detector_v1
Create Date: 2026-12-26

SDS 7.2; REQ-4.13-01 to -04, -12 and -13; BR-02. The shapes are the ``Goal``,
``GoalMilestone`` and ``Checkpoint`` contracts (contracts 1.7.0).

* ``goals``: one row per goal. A goal that is active, paused or completed has a confirmed
  completion condition (a CHECK, so no code path can skip it, REQ-4.13-02). ``user_stated`` is
  true when the goal's wording is the user's own; a goal still in a source's wording rests on
  that source only (REQ-4.21-06, ``autonoetic.goals.cleanup``). ``proposal_id`` names the
  extraction proposal it was accepted from.
* ``goal_evidence``: the evidence of a goal found in the user's sources.
* ``goal_events``: append-only history of every change to a goal, its milestones and its
  checkpoints, in insertion order (``seq``). A trigger refuses any update except removing
  content or an evidence link, which only a deletion does; no role may delete a row by itself
  (the goal's own deletion cascades).
* ``milestones``: ``depends_on`` lists milestones of the same goal. A deferred constraint
  trigger checks at commit that every dependency exists in the goal and that they form a DAG
  (REQ-4.13-03); titles are unique among a goal's live milestones. Nothing here derives a
  status from a date: overdue is computed when read, never stored (REQ-4.13-13).
* ``checkpoints``: one per ended session, and one per milestone and due date (``due_key``, so
  a run of the check-in job never asks twice). ``session_id`` names a plan session (M3-08).
  A provider-verified report keeps the evidence and source item it rests on.
* ``onboarding_interviews``: whether the user answered or skipped the interview (REQ-4.13-04);
  the answers themselves become goals and profile settings, so they are not copied here.
* ``user_profiles.preferred_work_times``: the stated work times the interview seeds.
* ``notifications``: the ``goal_checkin`` kind and need type (REQ-4.13-13).

Every table has row-level security and cascades from its user. Forward-only: to undo, restore
the pre-migration backup.
"""

from alembic import op

revision = "0040_goals"
down_revision = "0039_need_detector_v1"
branch_labels = None
depends_on = None

# table: privileges for the application role
TENANT_TABLES = {
    "goals": "SELECT, INSERT, UPDATE, DELETE",
    "goal_evidence": "SELECT, INSERT, DELETE",
    "goal_events": "SELECT, INSERT, UPDATE",  # see goal_events_append_only
    "milestones": "SELECT, INSERT, UPDATE, DELETE",
    "checkpoints": "SELECT, INSERT, UPDATE, DELETE",
    "onboarding_interviews": "SELECT, INSERT, UPDATE, DELETE",
}
NEED_TYPES = (
    "'meeting_prep_due', 'deadline_at_risk', 'commitment_due', 'identity_review', 'goal_checkin'"
)


def upgrade() -> None:
    op.execute(
        f"""
        ALTER TABLE extraction_proposals ADD CONSTRAINT extraction_proposals_id_user_key
          UNIQUE (id, user_id);

        ALTER TABLE notifications DROP CONSTRAINT notifications_kind_check;
        ALTER TABLE notifications ADD CONSTRAINT notifications_kind_check
          CHECK (kind IN ('suggestion', 'identity_review', 'goal_checkin'));
        ALTER TABLE notifications DROP CONSTRAINT notifications_need_type_check;
        ALTER TABLE notifications ADD CONSTRAINT notifications_need_type_check
          CHECK (need_type IN ({NEED_TYPES}));

        ALTER TABLE user_profiles ADD COLUMN preferred_work_times jsonb NOT NULL
          DEFAULT '[]'::jsonb CHECK (jsonb_typeof(preferred_work_times) = 'array');

        CREATE TABLE goals (
          id                             uuid PRIMARY KEY,
          user_id                        uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
          title                          text NOT NULL CHECK (length(title) BETWEEN 1 AND 200),
          description                    text CHECK (length(description) BETWEEN 1 AND 1000),
          goal_type                      text NOT NULL CHECK (goal_type IN ('one_off', 'recurring')),
          status                         text NOT NULL CHECK (status IN ('draft', 'active', 'paused',
                                           'completed', 'changed', 'abandoned')),
          target_date                    date,
          completion_condition           text CHECK (length(completion_condition) BETWEEN 1 AND 1000),
          completion_condition_confirmed boolean NOT NULL DEFAULT false,
          project_entity_id              uuid,
          priority                       text NOT NULL CHECK (priority IN ('low', 'normal', 'high')),
          origin                         text NOT NULL CHECK (origin IN ('user', 'onboarding',
                                           'extraction_confirmed')),
          user_stated                    boolean NOT NULL,
          proposal_id                    uuid,
          created_at                     timestamptz NOT NULL,
          updated_at                     timestamptz NOT NULL CHECK (updated_at >= created_at),
          row_version                    integer NOT NULL DEFAULT 1 CHECK (row_version >= 1),
          UNIQUE (id, user_id),
          UNIQUE (proposal_id),
          FOREIGN KEY (project_entity_id, user_id) REFERENCES entities (id, user_id)
            ON DELETE SET NULL (project_entity_id),
          FOREIGN KEY (proposal_id, user_id) REFERENCES extraction_proposals (id, user_id)
            ON DELETE SET NULL (proposal_id),
          CHECK (NOT completion_condition_confirmed OR completion_condition IS NOT NULL),
          CHECK (status NOT IN ('active', 'paused', 'completed') OR completion_condition_confirmed),
          CHECK (user_stated OR origin = 'extraction_confirmed')
        );
        CREATE INDEX goals_user_status_idx ON goals (user_id, status);
        CREATE INDEX goals_project_idx ON goals (project_entity_id)
          WHERE project_entity_id IS NOT NULL;

        CREATE TABLE goal_evidence (
          goal_id     uuid NOT NULL,
          evidence_id uuid NOT NULL,
          user_id     uuid NOT NULL,
          PRIMARY KEY (goal_id, evidence_id),
          FOREIGN KEY (goal_id, user_id) REFERENCES goals (id, user_id) ON DELETE CASCADE,
          FOREIGN KEY (evidence_id, user_id) REFERENCES evidence (id, user_id)
        );
        CREATE INDEX goal_evidence_evidence_idx ON goal_evidence (evidence_id);

        CREATE TABLE goal_events (
          id           uuid PRIMARY KEY,
          seq          bigint GENERATED ALWAYS AS IDENTITY,
          user_id      uuid NOT NULL,
          goal_id      uuid NOT NULL,
          milestone_id uuid,
          event        text NOT NULL CHECK (event IN ('created', 'status_changed', 'target_changed',
                         'condition_changed', 'condition_confirmed', 'details_changed',
                         'evidence_added', 'evidence_removed', 'milestone_added',
                         'milestone_changed', 'milestone_removed', 'checkpoint_reported')),
          before       jsonb,
          after        jsonb,
          actor        text NOT NULL CHECK (actor IN ('user', 'agent', 'provider_verified', 'system')),
          evidence_id  uuid,
          created_at   timestamptz NOT NULL,
          FOREIGN KEY (goal_id, user_id) REFERENCES goals (id, user_id) ON DELETE CASCADE,
          -- BR-02: only the user or verified provider state changes a status.
          CHECK (event NOT IN ('status_changed', 'condition_confirmed', 'checkpoint_reported')
                 OR actor IN ('user', 'provider_verified'))
        );
        CREATE INDEX goal_events_goal_idx ON goal_events (goal_id, seq);
        CREATE INDEX goal_events_evidence_idx ON goal_events (evidence_id)
          WHERE evidence_id IS NOT NULL;

        CREATE FUNCTION goal_events_append_only() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
          IF NEW.id <> OLD.id OR NEW.seq <> OLD.seq OR NEW.user_id <> OLD.user_id
             OR NEW.goal_id <> OLD.goal_id
             OR NEW.milestone_id IS DISTINCT FROM OLD.milestone_id
             OR NEW.event <> OLD.event OR NEW.actor <> OLD.actor
             OR NEW.created_at <> OLD.created_at
             OR (NEW.before IS DISTINCT FROM OLD.before AND NEW.before IS NOT NULL)
             OR (NEW.after IS DISTINCT FROM OLD.after AND NEW.after IS NOT NULL)
             OR (NEW.evidence_id IS DISTINCT FROM OLD.evidence_id
                 AND NEW.evidence_id IS NOT NULL) THEN
            RAISE EXCEPTION 'goal_events are append-only' USING ERRCODE = 'insufficient_privilege';
          END IF;
          RETURN NEW;
        END $$;
        CREATE TRIGGER goal_events_append_only BEFORE UPDATE ON goal_events
          FOR EACH ROW EXECUTE FUNCTION goal_events_append_only();

        CREATE TABLE milestones (
          id                   uuid PRIMARY KEY,
          user_id              uuid NOT NULL,
          goal_id              uuid NOT NULL,
          order_index          integer NOT NULL CHECK (order_index >= 0),
          title                text NOT NULL CHECK (length(title) BETWEEN 1 AND 200),
          due_at               timestamptz,
          due_date             date,
          due_precision        text NOT NULL CHECK (due_precision IN ('none', 'date', 'datetime')),
          estimate_hours       double precision CHECK (estimate_hours > 0 AND estimate_hours <= 1000),
          completion_condition text CHECK (length(completion_condition) BETWEEN 1 AND 1000),
          depends_on           uuid[] NOT NULL DEFAULT '{{}}',
          status               text NOT NULL CHECK (status IN ('proposed', 'planned', 'in_progress',
                                 'done', 'skipped', 'obsolete')),
          status_actor         text CHECK (status_actor IN ('user', 'provider_verified')),
          status_changed_at    timestamptz NOT NULL,
          created_at           timestamptz NOT NULL,
          updated_at           timestamptz NOT NULL,
          row_version          integer NOT NULL DEFAULT 1 CHECK (row_version >= 1),
          UNIQUE (id, user_id),
          FOREIGN KEY (goal_id, user_id) REFERENCES goals (id, user_id) ON DELETE CASCADE,
          CHECK ((due_precision = 'date') = (due_date IS NOT NULL)),
          CHECK ((due_precision = 'datetime') = (due_at IS NOT NULL)),
          CHECK ((status IN ('done', 'skipped')) = (status_actor IS NOT NULL)),
          CHECK (NOT (id = ANY (depends_on))),
          CHECK (cardinality(depends_on) <= 50)
        );
        CREATE INDEX milestones_goal_idx ON milestones (goal_id, order_index);
        CREATE INDEX milestones_open_due_idx ON milestones (user_id)
          WHERE status IN ('planned', 'in_progress') AND due_precision <> 'none';
        CREATE UNIQUE INDEX milestones_title_idx ON milestones (goal_id, lower(btrim(title)))
          WHERE status <> 'obsolete';

        -- REQ-4.13-03: dependencies name milestones of the same goal and form a DAG. Deferred,
        -- so a batch may be written in any order and is checked once it is whole.
        CREATE FUNCTION milestones_dag_check() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
        DECLARE
          checked uuid := COALESCE(NEW.goal_id, OLD.goal_id);
        BEGIN
          IF EXISTS (
            SELECT 1 FROM milestones m CROSS JOIN LATERAL unnest(m.depends_on) AS d (id)
            WHERE m.goal_id = checked
              AND NOT EXISTS (SELECT 1 FROM milestones o
                              WHERE o.id = d.id AND o.goal_id = checked)
          ) THEN
            RAISE EXCEPTION 'a milestone depends on one that is not in its goal'
              USING ERRCODE = 'check_violation';
          END IF;
          IF EXISTS (
            WITH RECURSIVE reach (start, node) AS (
              SELECT m.id, d.id
              FROM milestones m CROSS JOIN LATERAL unnest(m.depends_on) AS d (id)
              WHERE m.goal_id = checked
              UNION
              SELECT r.start, d.id
              FROM reach r JOIN milestones m ON m.id = r.node AND m.goal_id = checked
              CROSS JOIN LATERAL unnest(m.depends_on) AS d (id)
            )
            SELECT 1 FROM reach WHERE start = node
          ) THEN
            RAISE EXCEPTION 'milestone dependencies form a cycle'
              USING ERRCODE = 'check_violation';
          END IF;
          RETURN NULL;
        END $$;
        REVOKE ALL ON FUNCTION milestones_dag_check() FROM PUBLIC;
        CREATE CONSTRAINT TRIGGER milestones_dag_check
          AFTER INSERT OR UPDATE OF depends_on, goal_id OR DELETE ON milestones
          DEFERRABLE INITIALLY DEFERRED
          FOR EACH ROW EXECUTE FUNCTION milestones_dag_check();

        CREATE TABLE checkpoints (
          id             uuid PRIMARY KEY,
          user_id        uuid NOT NULL,
          goal_id        uuid NOT NULL,
          milestone_id   uuid,
          session_id     uuid,
          trigger        text NOT NULL CHECK (trigger IN ('session_end', 'milestone_due')),
          due_key        text CHECK (length(due_key) BETWEEN 1 AND 64),
          planned_for    timestamptz NOT NULL,
          status         text NOT NULL CHECK (status IN ('pending', 'met', 'partially_met',
                           'missed', 'not_applicable')),
          report         text CHECK (report IN ('done', 'partly', 'not_done', 'skip')),
          report_source  text CHECK (report_source IN ('user', 'provider_verified')),
          reported_at    timestamptz,
          evidence_id    uuid,
          source_item_id uuid,
          created_at     timestamptz NOT NULL,
          row_version    integer NOT NULL DEFAULT 1 CHECK (row_version >= 1),
          UNIQUE (id, user_id),
          FOREIGN KEY (goal_id, user_id) REFERENCES goals (id, user_id) ON DELETE CASCADE,
          FOREIGN KEY (milestone_id, user_id) REFERENCES milestones (id, user_id) ON DELETE CASCADE,
          CHECK (trigger <> 'session_end' OR session_id IS NOT NULL),
          CHECK (trigger <> 'milestone_due' OR (milestone_id IS NOT NULL AND due_key IS NOT NULL)),
          CHECK ((status = 'pending') = (report IS NULL)),
          CHECK ((report IS NULL) = (report_source IS NULL)),
          CHECK ((report IS NULL) = (reported_at IS NULL)),
          CHECK (report IS NULL OR status = CASE report WHEN 'done' THEN 'met'
                   WHEN 'partly' THEN 'partially_met' WHEN 'not_done' THEN 'missed'
                   ELSE 'not_applicable' END),
          CHECK (report_source IS DISTINCT FROM 'provider_verified'
                 OR (report = 'done' AND evidence_id IS NOT NULL AND source_item_id IS NOT NULL))
        );
        CREATE UNIQUE INDEX checkpoints_session_idx ON checkpoints (user_id, session_id)
          WHERE trigger = 'session_end';
        CREATE UNIQUE INDEX checkpoints_due_idx ON checkpoints (milestone_id, due_key)
          WHERE trigger = 'milestone_due';
        CREATE INDEX checkpoints_goal_idx ON checkpoints (goal_id, planned_for);
        CREATE INDEX checkpoints_pending_idx ON checkpoints (user_id, planned_for)
          WHERE status = 'pending';
        CREATE INDEX checkpoints_item_idx ON checkpoints (source_item_id)
          WHERE source_item_id IS NOT NULL;

        CREATE TABLE onboarding_interviews (
          user_id        uuid PRIMARY KEY REFERENCES users (id) ON DELETE CASCADE,
          status         text NOT NULL CHECK (status IN ('completed', 'skipped')),
          questions      text NOT NULL CHECK (length(questions) BETWEEN 1 AND 64),
          answered       text[] NOT NULL,
          skipped        text[] NOT NULL,
          first_taken_at timestamptz NOT NULL,
          updated_at     timestamptz NOT NULL,
          row_version    integer NOT NULL DEFAULT 1 CHECK (row_version >= 1)
        );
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
