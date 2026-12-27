"""Google Tasks read: task-list choices, canonical tasks and their versions (MVP3 M3-02).

Revision ID: 0043_google_tasks
Revises: 0042_behaviour_observations
Create Date: 2026-12-27

SRS 4.6 (REQ-4.6-01 to -03), 4.2 (per-purpose source permissions); SDS 5.1.10 (C32). The task
shape is the ``Task`` contract (contracts 1.7.0).

* ``task_list_candidates``: the account's task lists as Google listed them. Listing a list
  never syncs it; only a selected list becomes a ``sources`` row (``gtasks_list``), with its own
  updated-time cursor (REQ-4.6-01). A list Google no longer lists is ``gone``.
* ``tasks``: canonical tasks. A provider-linked task has its source, item and Google task ID
  together. A date-only due is a ``date`` with ``due_precision = 'date'``; no time is ever
  inferred (REQ-4.6-02). ``done`` exactly when there is a completion time. A task Google reports
  ``deleted`` becomes ``cancelled`` (REQ-4.6-03). A task may be linked to one of the user's goals
  or milestones (provider-verified completion, REQ-4.13-02 and -12).
* ``task_versions``: each completion, reopening, cancellation, due change or other change is a
  new version (the main plan's *Temporal tasks*); ``tasks.row_version`` counts them. The app
  role can only add versions.
* ``task_eligible``: a task is usable for a purpose while its item is active and its source is
  eligible for that purpose (REQ-4.2-03, -04).

Every table has row-level security; tasks and their versions go with their item when it is
deleted (the deletion cascade) and with their user. Forward-only: to undo, restore the
pre-migration backup.
"""

from alembic import op

revision = "0043_google_tasks"
down_revision = "0042_behaviour_observations"
branch_labels = None
depends_on = None

TENANT_TABLES = {
    "task_list_candidates": "SELECT, INSERT, UPDATE, DELETE",
    "tasks": "SELECT, INSERT, UPDATE, DELETE",
    "task_versions": "SELECT, INSERT",
}


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE task_list_candidates (
          connected_account_id  uuid NOT NULL,
          provider_container_id text NOT NULL CHECK (length(provider_container_id)
                                  BETWEEN 1 AND 256),
          user_id               uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
          title                 text NOT NULL CHECK (length(title) BETWEEN 1 AND 200),
          provider_updated_at   timestamptz,
          listed_at             timestamptz NOT NULL,
          gone                  boolean NOT NULL DEFAULT false,
          PRIMARY KEY (connected_account_id, provider_container_id),
          FOREIGN KEY (connected_account_id, user_id) REFERENCES connected_accounts (id, user_id)
            ON DELETE CASCADE
        );

        CREATE TABLE tasks (
          id                  uuid PRIMARY KEY,
          user_id             uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
          source_id           uuid,
          source_item_id      uuid,
          provider_task_id    text CHECK (length(provider_task_id) BETWEEN 1 AND 128),
          provider_parent_id  text CHECK (length(provider_parent_id) BETWEEN 1 AND 128),
          title               text NOT NULL CHECK (length(title) BETWEEN 1 AND 200),
          notes               text CHECK (length(notes) BETWEEN 1 AND 8192),
          status              text NOT NULL CHECK (status IN ('open', 'done', 'cancelled')),
          due_at              timestamptz,
          due_date            date,
          due_precision       text NOT NULL CHECK (due_precision IN ('none', 'date', 'datetime')),
          completed_at        timestamptz,
          hidden              boolean NOT NULL DEFAULT false,
          position            text CHECK (length(position) <= 64),
          goal_id             uuid,
          milestone_id        uuid,
          etag                text CHECK (length(etag) <= 256),
          provider_updated_at timestamptz,
          created_at          timestamptz NOT NULL,
          updated_at          timestamptz NOT NULL CHECK (updated_at >= created_at),
          row_version         integer NOT NULL DEFAULT 1 CHECK (row_version >= 1),
          UNIQUE (id, user_id),
          UNIQUE (source_item_id),
          UNIQUE (source_id, provider_task_id),
          FOREIGN KEY (source_id, user_id) REFERENCES sources (id, user_id) ON DELETE CASCADE,
          FOREIGN KEY (source_item_id, user_id) REFERENCES source_items (id, user_id)
            ON DELETE CASCADE,
          FOREIGN KEY (goal_id, user_id) REFERENCES goals (id, user_id)
            ON DELETE SET NULL (goal_id),
          FOREIGN KEY (milestone_id, user_id) REFERENCES milestones (id, user_id)
            ON DELETE SET NULL (milestone_id),
          CHECK ((due_precision = 'date') = (due_date IS NOT NULL)),
          CHECK ((due_precision = 'datetime') = (due_at IS NOT NULL)),
          CHECK ((status = 'done') = (completed_at IS NOT NULL)),
          CHECK ((source_item_id IS NULL) = (provider_task_id IS NULL)),
          CHECK ((source_item_id IS NULL) = (source_id IS NULL)),
          CHECK (milestone_id IS NULL OR goal_id IS NOT NULL)
        );
        CREATE INDEX tasks_user_status_idx ON tasks (user_id, status);
        CREATE INDEX tasks_source_idx ON tasks (source_id);
        CREATE INDEX tasks_milestone_idx ON tasks (milestone_id) WHERE milestone_id IS NOT NULL;

        CREATE TABLE task_versions (
          task_id       uuid NOT NULL,
          version_no    integer NOT NULL CHECK (version_no >= 1),
          user_id       uuid NOT NULL,
          change        text NOT NULL CHECK (change IN ('created', 'completed', 'reopened',
                          'cancelled', 'due_changed', 'updated')),
          status        text NOT NULL CHECK (status IN ('open', 'done', 'cancelled')),
          due_at        timestamptz,
          due_date      date,
          due_precision text NOT NULL CHECK (due_precision IN ('none', 'date', 'datetime')),
          completed_at  timestamptz,
          etag          text CHECK (length(etag) <= 256),
          observed_at   timestamptz NOT NULL,
          PRIMARY KEY (task_id, version_no),
          FOREIGN KEY (task_id, user_id) REFERENCES tasks (id, user_id) ON DELETE CASCADE,
          CHECK ((due_precision = 'date') = (due_date IS NOT NULL)),
          CHECK ((due_precision = 'datetime') = (due_at IS NOT NULL)),
          CHECK ((status = 'done') = (completed_at IS NOT NULL))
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
    op.execute(
        """
        CREATE FUNCTION task_eligible(p_task_id uuid, p_purpose text) RETURNS boolean
        LANGUAGE sql STABLE
        AS $$
          SELECT COALESCE((
            SELECT CASE WHEN t.source_item_id IS NULL THEN true
                        ELSE i.status = 'active' AND source_eligible(t.source_id, p_purpose) END
            FROM tasks t
            LEFT JOIN source_items i ON i.id = t.source_item_id
            WHERE t.id = p_task_id), false)
        $$;
        GRANT EXECUTE ON FUNCTION task_eligible(uuid, text) TO app_rw;
        """
    )


def downgrade() -> None:
    raise NotImplementedError("forward-only migration: restore from backup instead")
