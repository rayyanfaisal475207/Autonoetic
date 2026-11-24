"""Database roles and the tenant-context function.

Revision ID: 0001_roles
Revises:
Create Date: 2026-11-25

Creates the NOLOGIN group roles used by every later migration's grants, and ``app_user_id()``,
which reads the per-transaction tenant (``SET LOCAL app.user_id``). A missing or empty setting
returns NULL, so every RLS policy fails closed.
"""

from alembic import op

revision = "0001_roles"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        DO $$
        BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'app_rw') THEN
            CREATE ROLE app_rw NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
          END IF;
          IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'eval_ro') THEN
            CREATE ROLE eval_ro NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
          END IF;
          IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'outbox_relay') THEN
            CREATE ROLE outbox_relay NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
          END IF;
        END
        $$;
        """
    )
    # Nobody but the owner may create objects in the public schema.
    op.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
    op.execute("GRANT USAGE ON SCHEMA public TO app_rw, eval_ro, outbox_relay")
    op.execute(
        """
        CREATE FUNCTION app_user_id() RETURNS uuid
        LANGUAGE sql STABLE PARALLEL SAFE
        AS $$ SELECT NULLIF(current_setting('app.user_id', true), '')::uuid $$
        """
    )
    op.execute("GRANT EXECUTE ON FUNCTION app_user_id() TO app_rw, eval_ro, outbox_relay")


def downgrade() -> None:
    raise NotImplementedError("forward-only migration: restore from backup instead")
