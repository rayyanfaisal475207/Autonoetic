"""Plan proposals, their sessions and pending planning triggers (MVP3 M3-08).

Revision ID: 0047_plans
Revises: 0046_feedback_timing_stats
Create Date: 2026-12-27

SDS 7.2 and 4.1.11; REQ-4.13-05, -11, -16, -17; BR-02; REQ-4.10-05. The shapes are the
``PlanProposal`` v1 and ``PlanSession`` contracts (contracts 1.7.0). The revision number is
provisional: M3-03 (0045) and M3-15 (0046) run at the same time, and this file is renumbered
onto whichever lands first.

* ``plan_proposals``: one row per plan the Planning Agent proposed. ``proposal`` keeps the
  ``PlanProposal`` v1 exactly as it was proposed, runner-up included, so the Why-not reads the
  recorded differences (REQ-4.10-05); the live decisions are in ``plan_sessions``. At most one
  plan per user is ``proposed`` at a time: a new one supersedes the old. ``expires_at`` is the
  pending-confirmation lifetime (SDS 6.6: 30 minutes interactive, 24 hours background).
  ``busy_basis`` keeps the busy blocks (times only) the plan was made around, so newly free time
  is measured against what the plan knew (REQ-4.13-05). ``evidence_ids`` lists every evidence ID
  the plan cites, so deleting a source deletes the plans that rest on it (REQ-4.21-06).
* ``plan_sessions``: the best plan's sessions. Each is ``proposed`` until the user decides
  (REQ-4.13-11): accepted or edited makes it ``scheduled``, rejected makes it ``rejected``; a
  CHECK ties status, decision and decision time together, so no code path can schedule an
  undecided session. ``calendar_draft_at`` records the separate calendar-add step, which in MVP 3
  writes nothing to a provider (WORK_PLAN D-03); only a scheduled session may have one.
* ``plan_triggers``: event triggers waiting for the planning job (a deadline change, newly free
  time, a goal need of M3-09), one per deduplication key.

Every table has row-level security, cascades from its user, and is covered by the isolation
suite. Forward-only: to undo, restore the pre-migration backup.
"""

from alembic import op

revision = "0047_plans"
down_revision = "0046_feedback_timing_stats"
branch_labels = None
depends_on = None

TENANT_TABLES = {
    "plan_proposals": "SELECT, INSERT, UPDATE, DELETE",
    "plan_sessions": "SELECT, INSERT, UPDATE, DELETE",
    "plan_triggers": "SELECT, INSERT, UPDATE, DELETE",
}
TRIGGERS = (
    "'weekly_window', 'daily_check', 'deadline_changed', 'goal_stalled', 'missing_milestone', "
    "'schedule_conflict', 'free_time', 'user_request'"
)
PLAN_STATUSES = "'proposed', 'accepted', 'partially_accepted', 'rejected', 'superseded', 'expired'"
SESSION_STATUSES = "'proposed', 'scheduled', 'rejected', 'done', 'missed', 'cancelled'"


def upgrade() -> None:
    op.execute(
        f"""
        CREATE TABLE plan_proposals (
          id              uuid PRIMARY KEY,
          user_id         uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
          agent_run_id    uuid NOT NULL,
          trigger         text NOT NULL CHECK (trigger IN ({TRIGGERS})),
          status          text NOT NULL DEFAULT 'proposed' CHECK (status IN ({PLAN_STATUSES})),
          mode            text NOT NULL CHECK (mode IN ('interactive', 'background')),
          horizon_start   timestamptz NOT NULL,
          horizon_end     timestamptz NOT NULL CHECK (horizon_end > horizon_start),
          goal_ids        uuid[] NOT NULL CHECK (cardinality(goal_ids) BETWEEN 1 AND 50),
          proposal        jsonb NOT NULL,
          evidence_ids    uuid[] NOT NULL DEFAULT '{{}}',
          busy_basis      jsonb NOT NULL DEFAULT '[]'::jsonb,
          config_version  text NOT NULL,
          expires_at      timestamptz NOT NULL,
          superseded_by   uuid,
          decided_at      timestamptz,
          created_at      timestamptz NOT NULL,
          updated_at      timestamptz NOT NULL,
          row_version     integer NOT NULL DEFAULT 1 CHECK (row_version >= 1),
          UNIQUE (id, user_id),
          UNIQUE (agent_run_id),
          CHECK (superseded_by IS NULL OR superseded_by <> id),
          CHECK ((status = 'superseded') = (superseded_by IS NOT NULL))
        );
        CREATE UNIQUE INDEX plan_proposals_one_proposed_idx
          ON plan_proposals (user_id) WHERE status = 'proposed';
        CREATE INDEX plan_proposals_user_idx ON plan_proposals (user_id, created_at DESC);
        CREATE INDEX plan_proposals_evidence_idx ON plan_proposals USING gin (evidence_ids);
        CREATE INDEX plan_proposals_goals_idx ON plan_proposals USING gin (goal_ids);

        CREATE TABLE plan_sessions (
          plan_id           uuid NOT NULL,
          id                uuid NOT NULL,
          user_id           uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
          goal_id           uuid NOT NULL,
          milestone_id      uuid,
          proposed_start    timestamptz NOT NULL,
          proposed_end      timestamptz NOT NULL CHECK (proposed_end > proposed_start),
          start_at          timestamptz NOT NULL,
          end_at            timestamptz NOT NULL CHECK (end_at > start_at),
          reason_codes      text[] NOT NULL CHECK (cardinality(reason_codes) >= 1),
          evidence_ids      uuid[] NOT NULL CHECK (cardinality(evidence_ids) >= 1),
          observation_ids   uuid[] NOT NULL DEFAULT '{{}}',
          status            text NOT NULL DEFAULT 'proposed' CHECK (status IN ({SESSION_STATUSES})),
          decision          text CHECK (decision IN ('accept', 'edit', 'reject')),
          decided_at        timestamptz,
          calendar_draft_at timestamptz,
          created_at        timestamptz NOT NULL,
          updated_at        timestamptz NOT NULL,
          row_version       integer NOT NULL DEFAULT 1 CHECK (row_version >= 1),
          PRIMARY KEY (plan_id, id),
          FOREIGN KEY (plan_id, user_id) REFERENCES plan_proposals (id, user_id) ON DELETE CASCADE,
          FOREIGN KEY (goal_id, user_id) REFERENCES goals (id, user_id) ON DELETE CASCADE,
          FOREIGN KEY (milestone_id, user_id) REFERENCES milestones (id, user_id)
            ON DELETE CASCADE,
          CHECK ((decision IS NULL) = (decided_at IS NULL)),
          CHECK (decision IS NOT NULL OR status IN ('proposed', 'cancelled')),
          CHECK (decision IS DISTINCT FROM 'reject' OR status = 'rejected'),
          CHECK (decision IS NULL OR decision = 'reject'
                 OR status IN ('scheduled', 'done', 'missed', 'cancelled')),
          CHECK (calendar_draft_at IS NULL OR status IN ('scheduled', 'done', 'missed'))
        );
        CREATE INDEX plan_sessions_user_idx ON plan_sessions (user_id, status, start_at);
        CREATE INDEX plan_sessions_goal_idx ON plan_sessions (goal_id);
        CREATE INDEX plan_sessions_milestone_idx ON plan_sessions (milestone_id);

        CREATE TABLE plan_triggers (
          id            uuid PRIMARY KEY,
          user_id       uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
          trigger       text NOT NULL CHECK (trigger IN ({TRIGGERS})),
          subject_id    uuid,
          dedup_key     text NOT NULL CHECK (length(dedup_key) BETWEEN 1 AND 300),
          requested_at  timestamptz NOT NULL,
          consumed_at   timestamptz,
          plan_id       uuid,
          UNIQUE (user_id, dedup_key)
        );
        CREATE INDEX plan_triggers_pending_idx
          ON plan_triggers (user_id, requested_at) WHERE consumed_at IS NULL;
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
