"""Replay creating requests by Idempotency-Key for 24 hours (MVP 1 Phase 4, MC1).

Revision ID: 0019_idempotency_keys
Revises: 0018_sign_in_lockout
Create Date: 2026-12-06

SRS SEC-09. One row per (user, key): the route, a hash of the request, and once the first
request succeeded, its stored response. A retry with the same key and the same request gets
the stored response; the same key with a different request is refused. ``pending`` rows mark
a first request still running; rows expire after 24 hours.
"""

from alembic import op

revision = "0019_idempotency_keys"
down_revision = "0018_sign_in_lockout"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE idempotency_keys (
          user_id          uuid NOT NULL REFERENCES users (id) ON DELETE RESTRICT,
          key              text NOT NULL CHECK (length(key) BETWEEN 1 AND 200),
          route            text NOT NULL,
          request_hash     text NOT NULL,
          state            text NOT NULL CHECK (state IN ('pending', 'done')),
          response_status  integer,
          response_headers jsonb,
          response_body    bytea,
          created_at       timestamptz NOT NULL,
          expires_at       timestamptz NOT NULL,
          PRIMARY KEY (user_id, key),
          CHECK ((state = 'done') = (response_status IS NOT NULL))
        );
        CREATE INDEX idempotency_keys_expiry_idx ON idempotency_keys (user_id, expires_at);

        ALTER TABLE idempotency_keys ENABLE ROW LEVEL SECURITY;
        CREATE POLICY idempotency_keys_tenant ON idempotency_keys FOR ALL TO app_rw
          USING (user_id = app_user_id()) WITH CHECK (user_id = app_user_id());
        GRANT SELECT, INSERT, UPDATE, DELETE ON idempotency_keys TO app_rw;
        """
    )


def downgrade() -> None:
    raise NotImplementedError("forward-only migration: restore from backup instead")
