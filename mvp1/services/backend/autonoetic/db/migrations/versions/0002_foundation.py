"""Foundation schema with row-level security.

Revision ID: 0002_foundation
Revises: 0001_roles
Create Date: 2026-11-25

Tables (implementation plan, "Incremental schema rollout matrix → Foundation"): users,
user_profiles, auth_identities, sessions, consents, connected_accounts, sources, audit_log,
config_versions and outbox_events.

Security model:
* Every user-scoped table has RLS. ``app_rw`` sees and writes only rows where
  ``user_id = app_user_id()``; with no tenant set it sees nothing and cannot write.
* ``auth_identities`` is reachable only through SECURITY DEFINER functions (registration,
  password lookup, session resolution), because those run before a tenant is known.
* ``audit_log`` is append-only and hash-chained; ``app_rw`` may only INSERT.
* ``eval_ro`` reads synthetic users' rows only. ``outbox_relay`` reads and marks outbox rows only.
* A frozen ``config_versions`` row cannot change.
"""

from alembic import op

revision = "0002_foundation"
down_revision = "0001_roles"
branch_labels = None
depends_on = None

TENANT_TABLES = ("user_profiles", "sessions", "consents", "connected_accounts", "sources")
EVAL_TABLES = ("user_profiles", "consents", "connected_accounts", "sources")


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS citext")

    # --- identity, access and consent ------------------------------------------------------
    op.execute(
        """
        CREATE TABLE users (
          id           uuid PRIMARY KEY,
          email        citext NOT NULL UNIQUE,
          display_name text NOT NULL CHECK (length(display_name) BETWEEN 1 AND 200),
          timezone     text NOT NULL DEFAULT 'UTC',
          locale       text NOT NULL DEFAULT 'en',
          status       text NOT NULL DEFAULT 'active'
                       CHECK (status IN ('active', 'deletion_pending', 'deleted')),
          data_class   text NOT NULL CHECK (data_class IN ('synthetic', 'real')),
          created_at   timestamptz NOT NULL,
          row_version  integer NOT NULL DEFAULT 1
        );

        CREATE TABLE user_profiles (
          user_id           uuid PRIMARY KEY REFERENCES users (id) ON DELETE RESTRICT,
          preferred_format  text,
          notification_mode text NOT NULL DEFAULT 'balanced'
                            CHECK (notification_mode IN ('off', 'minimal', 'balanced', 'high')),
          quiet_hours       jsonb NOT NULL DEFAULT '{}'::jsonb,
          critical_opt_in   boolean NOT NULL DEFAULT false,
          language_prefs    jsonb NOT NULL DEFAULT '["en"]'::jsonb,
          row_version       integer NOT NULL DEFAULT 1
        );

        CREATE TABLE auth_identities (
          id            uuid PRIMARY KEY,
          user_id       uuid NOT NULL REFERENCES users (id) ON DELETE RESTRICT,
          kind          text NOT NULL CHECK (kind IN ('password', 'google_oidc')),
          subject       citext NOT NULL,
          password_hash text,
          created_at    timestamptz NOT NULL,
          UNIQUE (kind, subject),
          CHECK ((kind = 'password') = (password_hash IS NOT NULL))
        );
        CREATE INDEX auth_identities_user_idx ON auth_identities (user_id);

        CREATE TABLE sessions (
          id           uuid PRIMARY KEY,
          user_id      uuid NOT NULL REFERENCES users (id) ON DELETE RESTRICT,
          token_hash   text NOT NULL UNIQUE,
          created_at   timestamptz NOT NULL,
          last_seen_at timestamptz NOT NULL,
          expires_at   timestamptz NOT NULL,
          ip_hash      text,
          ua_hash      text,
          reauth_at    timestamptz,
          revoked_at   timestamptz,
          CHECK (expires_at > created_at)
        );
        CREATE INDEX sessions_user_idx ON sessions (user_id);
        CREATE INDEX sessions_expires_idx ON sessions (expires_at);

        CREATE TABLE consents (
          id           uuid PRIMARY KEY,
          user_id      uuid NOT NULL REFERENCES users (id) ON DELETE RESTRICT,
          consent_type text NOT NULL CHECK (
                         consent_type IN ('product', 'research_participation',
                                          'research_reporting', 'extension_collection')
                         OR consent_type ~ '^source:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'),
          version      text NOT NULL CHECK (length(version) BETWEEN 1 AND 32),
          text_hash    text NOT NULL CHECK (text_hash ~ '^sha256:[0-9a-f]{64}$'),
          granted_at   timestamptz NOT NULL,
          withdrawn_at timestamptz,
          CHECK (withdrawn_at IS NULL OR withdrawn_at >= granted_at)
        );
        CREATE INDEX consents_user_type_idx ON consents (user_id, consent_type);
        """
    )

    # --- sources and connectors ------------------------------------------------------------
    op.execute(
        """
        CREATE TABLE connected_accounts (
          id                    uuid PRIMARY KEY,
          user_id               uuid NOT NULL REFERENCES users (id) ON DELETE RESTRICT,
          provider              text NOT NULL CHECK (provider IN ('google', 'github', 'atlassian')),
          provider_account_hash text NOT NULL,
          display_email         text,
          scopes_granted        text[] NOT NULL DEFAULT '{}',
          status                text NOT NULL DEFAULT 'connected'
                                CHECK (status IN ('connected', 'paused', 'reauth_required', 'disconnected')),
          oauth_mode            text NOT NULL DEFAULT 'testing'
                                CHECK (oauth_mode IN ('testing', 'internal', 'production')),
          last_error_code       text,
          created_at            timestamptz NOT NULL,
          row_version           integer NOT NULL DEFAULT 1,
          UNIQUE (user_id, provider, provider_account_hash),
          UNIQUE (id, user_id)
        );

        CREATE TABLE sources (
          id                       uuid PRIMARY KEY,
          user_id                  uuid NOT NULL REFERENCES users (id) ON DELETE RESTRICT,
          connected_account_id     uuid,
          source_type              text NOT NULL CHECK (source_type IN (
                                     'upload', 'gcal_calendar', 'gdrive_file', 'gmail_label',
                                     'gtasks_list', 'github_repo', 'jira_project', 'contacts',
                                     'extension_device')),
          provider_container_id    text NOT NULL,
          display_name             text NOT NULL,
          connection_status        text NOT NULL DEFAULT 'connected'
                                   CHECK (connection_status IN ('connected', 'paused', 'reauth_required', 'disconnected')),
          retained_data_policy     text NOT NULL DEFAULT 'usable'
                                   CHECK (retained_data_policy IN ('usable', 'excluded', 'delete_requested', 'deleted')),
          retrieval_blocked_reason text NOT NULL DEFAULT 'none'
                                   CHECK (retrieval_blocked_reason IN ('none', 'permission_lost', 'excluded',
                                                                       'deleting', 'consent_withdrawn', 'sensitivity')),
          collection_started_at    timestamptz,
          collection_stopped_at    timestamptz,
          default_authority        text NOT NULL DEFAULT 'unknown' CHECK (default_authority IN (
                                     'user_correction', 'user_explicit', 'authoritative_issuer',
                                     'system_of_record', 'direct_participant', 'informal_third_party',
                                     'derived_inference', 'unknown')),
          default_reliability      real NOT NULL DEFAULT 0.5 CHECK (default_reliability BETWEEN 0 AND 1),
          default_sensitivity      text NOT NULL DEFAULT 'normal'
                                   CHECK (default_sensitivity IN ('normal', 'personal', 'sensitive', 'restricted')),
          created_at               timestamptz NOT NULL,
          row_version              integer NOT NULL DEFAULT 1,
          UNIQUE (user_id, source_type, provider_container_id),
          -- A source can only use a connected account of the same user.
          FOREIGN KEY (connected_account_id, user_id) REFERENCES connected_accounts (id, user_id)
        );
        """
    )

    # --- operations: audit, config, outbox -------------------------------------------------
    op.execute(
        """
        CREATE TABLE audit_log (
          seq         bigserial PRIMARY KEY,
          user_id     uuid,
          actor       text NOT NULL CHECK (actor IN ('user', 'system', 'admin', 'support')),
          action      text NOT NULL CHECK (length(action) BETWEEN 1 AND 100),
          target_type text,
          target_id   text,
          details     jsonb NOT NULL DEFAULT '{}'::jsonb,
          ip_hash     text,
          created_at  timestamptz NOT NULL,
          prev_hash   text,
          row_hash    text NOT NULL
        );
        CREATE INDEX audit_log_user_idx ON audit_log (user_id, seq);

        CREATE FUNCTION audit_log_chain() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp
        AS $$
        BEGIN
          -- Serialize writers so each row links to the previous one.
          PERFORM pg_advisory_xact_lock(hashtext('audit_log_chain'));
          SELECT row_hash INTO NEW.prev_hash FROM audit_log ORDER BY seq DESC LIMIT 1;
          NEW.row_hash := encode(sha256(convert_to(concat_ws('|',
              NEW.seq, coalesce(NEW.prev_hash, ''), coalesce(NEW.user_id::text, ''), NEW.actor,
              NEW.action, coalesce(NEW.target_type, ''), coalesce(NEW.target_id, ''),
              NEW.details::text, coalesce(NEW.ip_hash, ''),
              to_char(NEW.created_at AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.US')), 'UTF8')), 'hex');
          RETURN NEW;
        END
        $$;
        CREATE TRIGGER audit_log_chain BEFORE INSERT ON audit_log
          FOR EACH ROW EXECUTE FUNCTION audit_log_chain();

        CREATE FUNCTION audit_log_append_only() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
          RAISE EXCEPTION 'audit_log is append-only' USING ERRCODE = 'insufficient_privilege';
        END
        $$;
        CREATE TRIGGER audit_log_append_only BEFORE UPDATE OR DELETE ON audit_log
          FOR EACH ROW EXECUTE FUNCTION audit_log_append_only();

        CREATE TABLE config_versions (
          id           text PRIMARY KEY,
          parent_id    text REFERENCES config_versions (id),
          content      jsonb NOT NULL,
          content_hash text NOT NULL,
          created_by   text NOT NULL,
          created_at   timestamptz NOT NULL,
          frozen       boolean NOT NULL DEFAULT false,
          frozen_at    timestamptz,
          CHECK (frozen = (frozen_at IS NOT NULL))
        );

        CREATE FUNCTION config_versions_frozen_guard() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
          IF OLD.frozen THEN
            RAISE EXCEPTION 'config version % is frozen', OLD.id USING ERRCODE = 'insufficient_privilege';
          END IF;
          RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;
        END
        $$;
        CREATE TRIGGER config_versions_frozen_guard BEFORE UPDATE OR DELETE ON config_versions
          FOR EACH ROW EXECUTE FUNCTION config_versions_frozen_guard();

        CREATE TABLE outbox_events (
          seq               bigserial PRIMARY KEY,
          event_id          uuid NOT NULL UNIQUE,
          user_id           uuid NOT NULL,
          aggregate_type    text NOT NULL,
          aggregate_id      uuid NOT NULL,
          aggregate_version integer NOT NULL CHECK (aggregate_version >= 0),
          event_type        text NOT NULL,
          schema_version    text NOT NULL,
          payload           jsonb NOT NULL DEFAULT '{}'::jsonb,
          trace_id          text,
          idempotency_key   text NOT NULL UNIQUE,
          occurred_at       timestamptz NOT NULL,
          created_at        timestamptz NOT NULL,
          published_at      timestamptz,
          publish_attempts  integer NOT NULL DEFAULT 0,
          last_error        text
        );
        CREATE INDEX outbox_events_unpublished_idx ON outbox_events (seq) WHERE published_at IS NULL;
        """
    )

    # --- SECURITY DEFINER functions for pre-authentication steps ---------------------------
    op.execute(
        """
        CREATE FUNCTION auth_register_password_user(
          p_user_id uuid, p_identity_id uuid, p_email citext, p_display_name text,
          p_timezone text, p_data_class text, p_password_hash text, p_created_at timestamptz
        ) RETURNS uuid
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp
        AS $$
        BEGIN
          INSERT INTO users (id, email, display_name, timezone, data_class, created_at)
          VALUES (p_user_id, p_email, p_display_name, p_timezone, p_data_class, p_created_at);
          INSERT INTO user_profiles (user_id) VALUES (p_user_id);
          INSERT INTO auth_identities (id, user_id, kind, subject, password_hash, created_at)
          VALUES (p_identity_id, p_user_id, 'password', p_email, p_password_hash, p_created_at);
          RETURN p_user_id;
        END
        $$;

        CREATE FUNCTION auth_password_lookup(p_email citext)
        RETURNS TABLE (user_id uuid, password_hash text)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp
        AS $$
          SELECT i.user_id, i.password_hash
          FROM auth_identities i JOIN users u ON u.id = i.user_id
          WHERE i.kind = 'password' AND i.subject = p_email AND u.status = 'active'
        $$;

        CREATE FUNCTION auth_resolve_session(p_token_hash text, p_now timestamptz)
        RETURNS TABLE (session_id uuid, user_id uuid, data_class text)
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp
        AS $$
        #variable_conflict use_column
        BEGIN
          RETURN QUERY
            WITH touched AS (
              UPDATE sessions s SET last_seen_at = p_now
              FROM users u
              WHERE s.token_hash = p_token_hash AND u.id = s.user_id
                AND s.revoked_at IS NULL AND s.expires_at > p_now AND u.status = 'active'
              RETURNING s.id AS sid, s.user_id AS uid, u.data_class AS dclass
            )
            SELECT touched.sid, touched.uid, touched.dclass FROM touched;
        END
        $$;

        REVOKE ALL ON FUNCTION auth_register_password_user(uuid, uuid, citext, text, text, text, text, timestamptz) FROM PUBLIC;
        REVOKE ALL ON FUNCTION auth_password_lookup(citext) FROM PUBLIC;
        REVOKE ALL ON FUNCTION auth_resolve_session(text, timestamptz) FROM PUBLIC;
        REVOKE ALL ON FUNCTION audit_log_chain() FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION auth_register_password_user(uuid, uuid, citext, text, text, text, text, timestamptz) TO app_rw;
        GRANT EXECUTE ON FUNCTION auth_password_lookup(citext) TO app_rw;
        GRANT EXECUTE ON FUNCTION auth_resolve_session(text, timestamptz) TO app_rw;
        """
    )

    # --- row-level security ----------------------------------------------------------------
    op.execute(
        """
        ALTER TABLE users ENABLE ROW LEVEL SECURITY;
        CREATE POLICY users_self ON users FOR ALL TO app_rw
          USING (id = app_user_id()) WITH CHECK (id = app_user_id());
        CREATE POLICY users_eval ON users FOR SELECT TO eval_ro USING (data_class = 'synthetic');

        ALTER TABLE auth_identities ENABLE ROW LEVEL SECURITY;  -- no policies: definer functions only

        ALTER TABLE audit_log ENABLE ROW LEVEL SECURITY;
        CREATE POLICY audit_log_insert ON audit_log FOR INSERT TO app_rw
          WITH CHECK (user_id IS NULL OR user_id = app_user_id());

        ALTER TABLE outbox_events ENABLE ROW LEVEL SECURITY;
        CREATE POLICY outbox_insert ON outbox_events FOR INSERT TO app_rw
          WITH CHECK (user_id = app_user_id());
        CREATE POLICY outbox_relay_all ON outbox_events FOR SELECT TO outbox_relay USING (true);
        CREATE POLICY outbox_relay_mark ON outbox_events FOR UPDATE TO outbox_relay
          USING (true) WITH CHECK (true);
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
    for table in EVAL_TABLES:
        op.execute(
            f"""
            CREATE POLICY {table}_eval ON {table} FOR SELECT TO eval_ro
              USING (EXISTS (SELECT 1 FROM users u
                             WHERE u.id = {table}.user_id AND u.data_class = 'synthetic'));
            """
        )

    # --- grants (least privilege) ----------------------------------------------------------
    op.execute(
        """
        GRANT SELECT, UPDATE (display_name, timezone, locale, row_version) ON users TO app_rw;
        GRANT SELECT, INSERT, UPDATE ON user_profiles TO app_rw;
        GRANT SELECT, INSERT, UPDATE (last_seen_at, reauth_at, revoked_at) ON sessions TO app_rw;
        GRANT SELECT, INSERT, UPDATE (withdrawn_at) ON consents TO app_rw;
        GRANT SELECT, INSERT, UPDATE ON connected_accounts TO app_rw;
        GRANT SELECT, INSERT, UPDATE ON sources TO app_rw;
        GRANT INSERT ON audit_log TO app_rw;
        GRANT USAGE ON SEQUENCE audit_log_seq_seq TO app_rw;
        GRANT INSERT ON outbox_events TO app_rw;
        GRANT USAGE ON SEQUENCE outbox_events_seq_seq TO app_rw;
        GRANT SELECT ON config_versions TO app_rw, eval_ro;

        GRANT SELECT ON users, user_profiles, consents, connected_accounts, sources TO eval_ro;

        GRANT SELECT, UPDATE (published_at, publish_attempts, last_error) ON outbox_events TO outbox_relay;
        """
    )


def downgrade() -> None:
    raise NotImplementedError("forward-only migration: restore from backup instead")
