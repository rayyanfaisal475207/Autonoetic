"""Connector SDK tables: OAuth state, encrypted tokens, sync cursors, jobs and failures.

Revision ID: 0003_connectors
Revises: 0002_foundation
Create Date: 2026-11-25

* ``oauth_pending`` holds one-time PKCE authorization attempts (state hash, encrypted verifier).
* ``secrets.oauth_tokens`` holds AES-256-GCM encrypted tokens in a separate schema. Only
  ``connector_rw`` (the sync worker) can read them. The API stores tokens through
  ``store_oauth_tokens`` without being able to read them back.
* ``sync_cursors``, ``sync_jobs`` and ``sync_failures`` (dead letters) are tenant-scoped.
"""

from alembic import op

revision = "0003_connectors"
down_revision = "0002_foundation"
branch_labels = None
depends_on = None

TENANT_TABLES = ("oauth_pending", "sync_cursors", "sync_jobs", "sync_failures")


def upgrade() -> None:
    op.execute(
        """
        DO $$
        BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'connector_rw') THEN
            CREATE ROLE connector_rw NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
          END IF;
        END
        $$;
        GRANT USAGE ON SCHEMA public TO connector_rw;
        GRANT EXECUTE ON FUNCTION app_user_id() TO connector_rw;

        -- Lets child tables require that a source belongs to the same user.
        ALTER TABLE sources ADD CONSTRAINT sources_id_user_key UNIQUE (id, user_id);
        """
    )

    op.execute(
        """
        CREATE TABLE oauth_pending (
          id           uuid PRIMARY KEY,
          user_id      uuid NOT NULL REFERENCES users (id) ON DELETE RESTRICT,
          provider     text NOT NULL CHECK (provider IN ('google', 'github', 'atlassian')),
          state_hash   text NOT NULL UNIQUE,
          key_id       text NOT NULL,
          enc_verifier bytea NOT NULL,
          redirect_uri text NOT NULL,
          scopes       text[] NOT NULL,
          created_at   timestamptz NOT NULL,
          expires_at   timestamptz NOT NULL,
          consumed_at  timestamptz,
          CHECK (expires_at > created_at)
        );

        CREATE TABLE sync_cursors (
          source_id          uuid PRIMARY KEY,
          user_id            uuid NOT NULL,
          cursor_type        text NOT NULL CHECK (cursor_type IN (
                               'calendar_sync_token', 'gmail_history_id', 'drive_page_token',
                               'tasks_updated_min', 'people_sync_token', 'github_since', 'jira_updated')),
          value              text,
          obtained_at        timestamptz,
          full_sync_required boolean NOT NULL DEFAULT true,
          FOREIGN KEY (source_id, user_id) REFERENCES sources (id, user_id)
        );

        CREATE TABLE sync_jobs (
          id            uuid PRIMARY KEY,
          user_id       uuid NOT NULL,
          source_id     uuid NOT NULL,
          kind          text NOT NULL CHECK (kind IN ('initial', 'incremental', 'reconcile', 'webhook', 'manual')),
          status        text NOT NULL CHECK (status IN ('queued', 'running', 'succeeded', 'partial', 'failed', 'dead')),
          items_seen    integer NOT NULL DEFAULT 0,
          items_changed integer NOT NULL DEFAULT 0,
          items_deleted integer NOT NULL DEFAULT 0,
          cursor_before text,
          cursor_after  text,
          started_at    timestamptz NOT NULL,
          finished_at   timestamptz,
          error_code    text,
          FOREIGN KEY (source_id, user_id) REFERENCES sources (id, user_id)
        );
        CREATE INDEX sync_jobs_source_idx ON sync_jobs (source_id, started_at DESC);
        ALTER TABLE sync_jobs ADD CONSTRAINT sync_jobs_id_user_key UNIQUE (id, user_id);

        CREATE TABLE sync_failures (
          id               uuid PRIMARY KEY,
          user_id          uuid NOT NULL,
          sync_job_id      uuid NOT NULL,
          provider_item_id text,
          error_class      text NOT NULL CHECK (error_class IN (
                             'retryable', 'non_retryable', 'auth', 'rate_limited', 'malformed')),
          error_code       text,
          attempts         integer NOT NULL DEFAULT 1 CHECK (attempts >= 1),
          next_retry_at    timestamptz,
          dead_lettered_at timestamptz,
          resolution       text CHECK (resolution IN ('retried', 'discarded')),
          created_at       timestamptz NOT NULL,
          FOREIGN KEY (sync_job_id, user_id) REFERENCES sync_jobs (id, user_id)
        );
        CREATE INDEX sync_failures_dead_idx ON sync_failures (dead_lettered_at);
        """
    )

    op.execute(
        """
        CREATE SCHEMA secrets;
        REVOKE ALL ON SCHEMA secrets FROM PUBLIC;
        GRANT USAGE ON SCHEMA secrets TO connector_rw;

        CREATE TABLE secrets.oauth_tokens (
          connected_account_id uuid PRIMARY KEY,
          user_id              uuid NOT NULL,
          key_id               text NOT NULL,
          enc_access           bytea NOT NULL,
          enc_refresh          bytea,
          access_expires_at    timestamptz,
          refresh_expiry_hint  timestamptz,
          rotated_at           timestamptz,
          updated_at           timestamptz NOT NULL,
          FOREIGN KEY (connected_account_id, user_id) REFERENCES public.connected_accounts (id, user_id)
        );
        ALTER TABLE secrets.oauth_tokens ENABLE ROW LEVEL SECURITY;
        CREATE POLICY oauth_tokens_tenant ON secrets.oauth_tokens FOR ALL TO connector_rw
          USING (user_id = public.app_user_id()) WITH CHECK (user_id = public.app_user_id());
        GRANT SELECT, UPDATE, DELETE ON secrets.oauth_tokens TO connector_rw;

        -- Write-only path for the API: stores tokens for the current tenant's own account.
        CREATE FUNCTION public.store_oauth_tokens(
          p_account_id uuid, p_key_id text, p_enc_access bytea, p_enc_refresh bytea,
          p_access_expires_at timestamptz, p_refresh_expiry_hint timestamptz, p_now timestamptz
        ) RETURNS void
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp
        AS $$
        DECLARE
          v_user uuid := app_user_id();
        BEGIN
          IF v_user IS NULL OR NOT EXISTS (
               SELECT 1 FROM connected_accounts WHERE id = p_account_id AND user_id = v_user) THEN
            RAISE EXCEPTION 'connected account not found' USING ERRCODE = 'insufficient_privilege';
          END IF;
          INSERT INTO secrets.oauth_tokens AS t (connected_account_id, user_id, key_id, enc_access,
              enc_refresh, access_expires_at, refresh_expiry_hint, updated_at)
          VALUES (p_account_id, v_user, p_key_id, p_enc_access, p_enc_refresh,
              p_access_expires_at, p_refresh_expiry_hint, p_now)
          ON CONFLICT (connected_account_id) DO UPDATE SET
            key_id = EXCLUDED.key_id,
            enc_access = EXCLUDED.enc_access,
            -- A refresh response may omit the refresh token: keep the stored one.
            enc_refresh = COALESCE(EXCLUDED.enc_refresh, t.enc_refresh),
            access_expires_at = EXCLUDED.access_expires_at,
            refresh_expiry_hint = COALESCE(EXCLUDED.refresh_expiry_hint, t.refresh_expiry_hint),
            rotated_at = p_now,
            updated_at = p_now;
        END
        $$;
        REVOKE ALL ON FUNCTION public.store_oauth_tokens(uuid, text, bytea, bytea, timestamptz, timestamptz, timestamptz) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION public.store_oauth_tokens(uuid, text, bytea, bytea, timestamptz, timestamptz, timestamptz) TO app_rw;
        """
    )

    for table in TENANT_TABLES:
        op.execute(
            f"""
            ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;
            CREATE POLICY {table}_tenant ON {table} FOR ALL TO app_rw
              USING (user_id = app_user_id()) WITH CHECK (user_id = app_user_id());
            """
        )
    op.execute(
        """
        GRANT SELECT, INSERT, UPDATE (consumed_at) ON oauth_pending TO app_rw;
        GRANT SELECT, INSERT, UPDATE ON sync_cursors TO app_rw;
        GRANT SELECT, INSERT, UPDATE ON sync_jobs TO app_rw;
        GRANT SELECT, INSERT, UPDATE ON sync_failures TO app_rw;
        GRANT SELECT ON sync_jobs, sync_failures TO eval_ro;
        CREATE POLICY sync_jobs_eval ON sync_jobs FOR SELECT TO eval_ro
          USING (EXISTS (SELECT 1 FROM users u WHERE u.id = sync_jobs.user_id AND u.data_class = 'synthetic'));
        CREATE POLICY sync_failures_eval ON sync_failures FOR SELECT TO eval_ro
          USING (EXISTS (SELECT 1 FROM users u WHERE u.id = sync_failures.user_id AND u.data_class = 'synthetic'));
        """
    )


def downgrade() -> None:
    raise NotImplementedError("forward-only migration: restore from backup instead")
