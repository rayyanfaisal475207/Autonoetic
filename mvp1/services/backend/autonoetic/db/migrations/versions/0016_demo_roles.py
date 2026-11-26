"""Demo-data mode and the internal evaluator role (MVP1 11).

Revision ID: 0016_demo_roles
Revises: 0015_suggestions
Create Date: 2026-11-27

* ``user_roles``: internal roles. ``evaluator`` opens the evaluation view. Roles are granted
  by an operator (the owner login, ``autonoetic_eval.demo grant-evaluator``), never through
  the API; the application role can only read the caller's own roles.
* ``demo_accounts``: a synthetic user loaded from a generated world. The web app shows a
  persistent "Demo data" banner for it, and ``reset`` reloads it from the world.

The evaluation tables stay unreadable by the application role (migration 0011): the
evaluation view reads them through the evaluation login after checking the caller's role.
"""

from alembic import op

revision = "0016_demo_roles"
down_revision = "0015_suggestions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE user_roles (
          user_id    uuid NOT NULL REFERENCES users (id) ON DELETE RESTRICT,
          role       text NOT NULL CHECK (role IN ('evaluator')),
          granted_at timestamptz NOT NULL,
          granted_by text NOT NULL CHECK (length(granted_by) BETWEEN 1 AND 200),
          PRIMARY KEY (user_id, role)
        );
        ALTER TABLE user_roles ENABLE ROW LEVEL SECURITY;
        CREATE POLICY user_roles_own ON user_roles FOR SELECT TO app_rw
          USING (user_id = app_user_id());
        GRANT SELECT ON user_roles TO app_rw;

        CREATE TABLE demo_accounts (
          user_id      uuid PRIMARY KEY REFERENCES users (id) ON DELETE RESTRICT,
          world_id     text NOT NULL CHECK (length(world_id) BETWEEN 1 AND 64),
          loaded_at    timestamptz NOT NULL,
          state_digest text NOT NULL,
          resets       integer NOT NULL DEFAULT 0 CHECK (resets >= 0),
          UNIQUE (world_id)
        );
        ALTER TABLE demo_accounts ENABLE ROW LEVEL SECURITY;
        CREATE POLICY demo_accounts_own ON demo_accounts FOR SELECT TO app_rw
          USING (user_id = app_user_id());
        GRANT SELECT ON demo_accounts TO app_rw;
        """
    )


def downgrade() -> None:
    raise NotImplementedError("forward-only migration: restore from backup instead")
