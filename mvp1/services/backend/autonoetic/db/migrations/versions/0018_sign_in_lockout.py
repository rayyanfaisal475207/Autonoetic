"""Lock sign-in after repeated failures and make session expiry sliding (MVP 1 Phase 4, MC1).

Revision ID: 0018_sign_in_lockout
Revises: 0017_candidate_refresh
Create Date: 2026-12-06

SRS REQ-4.1-05: sign-in is locked after 10 failed attempts within 15 minutes (provisional;
the numbers are passed in from configuration). The failure counter lives on
``auth_identities``, which the application role cannot read, and is changed only by the
SECURITY DEFINER functions below, so the API never sees password hashes or counters.

SRS REQ-4.1-04: sessions have a sliding expiry. ``auth_resolve_session`` gains a third
argument, the session lifetime, and moves ``expires_at`` forward on every use. The
two-argument version is dropped.
"""

from alembic import op

revision = "0018_sign_in_lockout"
down_revision = "0017_candidate_refresh"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE auth_identities
          ADD COLUMN failed_attempts           integer NOT NULL DEFAULT 0
                                               CHECK (failed_attempts >= 0),
          ADD COLUMN failure_window_started_at timestamptz,
          ADD COLUMN locked_until              timestamptz;

        -- The password lookup for sign-in, with the lock state.
        CREATE FUNCTION auth_login_state(p_email citext, p_now timestamptz)
        RETURNS TABLE (user_id uuid, password_hash text, locked boolean)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp
        AS $$
          SELECT i.user_id, i.password_hash,
                 coalesce(i.locked_until > p_now, false)
          FROM auth_identities i JOIN users u ON u.id = i.user_id
          WHERE i.kind = 'password' AND i.subject = p_email AND u.status = 'active'
        $$;

        -- Count one failed sign-in. Returns the account and whether this failure locked it.
        -- An unknown email returns no row and changes nothing.
        CREATE FUNCTION auth_record_login_failure(
          p_email citext, p_now timestamptz, p_max integer, p_window interval,
          p_lock interval
        )
        RETURNS TABLE (user_id uuid, newly_locked boolean)
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp
        AS $$
        #variable_conflict use_column
        DECLARE
          v_id       uuid;
          v_user     uuid;
          v_count    integer;
          v_started  timestamptz;
          v_locked   timestamptz;
        BEGIN
          SELECT i.id, i.user_id, i.failed_attempts, i.failure_window_started_at,
                 i.locked_until
            INTO v_id, v_user, v_count, v_started, v_locked
          FROM auth_identities i
          WHERE i.kind = 'password' AND i.subject = p_email
          FOR UPDATE;
          IF v_id IS NULL THEN
            RETURN;
          END IF;
          IF v_locked IS NOT NULL AND v_locked > p_now THEN
            RETURN QUERY SELECT v_user, false;  -- already locked: the lock is not extended
            RETURN;
          END IF;
          IF v_started IS NULL OR p_now - v_started >= p_window THEN
            v_count := 1;
            v_started := p_now;
          ELSE
            v_count := v_count + 1;
          END IF;
          IF v_count >= p_max THEN
            UPDATE auth_identities
               SET failed_attempts = 0, failure_window_started_at = NULL,
                   locked_until = p_now + p_lock
             WHERE id = v_id;
            RETURN QUERY SELECT v_user, true;
          ELSE
            UPDATE auth_identities
               SET failed_attempts = v_count, failure_window_started_at = v_started
             WHERE id = v_id;
            RETURN QUERY SELECT v_user, false;
          END IF;
        END
        $$;

        -- A successful sign-in clears the counter.
        CREATE FUNCTION auth_record_login_success(p_user_id uuid)
        RETURNS void
        LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp
        AS $$
          UPDATE auth_identities
             SET failed_attempts = 0, failure_window_started_at = NULL, locked_until = NULL
           WHERE user_id = p_user_id AND kind = 'password'
        $$;

        DROP FUNCTION auth_resolve_session(text, timestamptz);

        CREATE FUNCTION auth_resolve_session(p_token_hash text, p_now timestamptz,
                                             p_ttl interval)
        RETURNS TABLE (session_id uuid, user_id uuid, data_class text,
                       expires_at timestamptz)
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp
        AS $$
        #variable_conflict use_column
        BEGIN
          RETURN QUERY
            WITH touched AS (
              UPDATE sessions s
                 SET last_seen_at = p_now,
                     expires_at = greatest(s.expires_at, p_now + p_ttl)
              FROM users u
              WHERE s.token_hash = p_token_hash AND u.id = s.user_id
                AND s.revoked_at IS NULL AND s.expires_at > p_now AND u.status = 'active'
              RETURNING s.id AS sid, s.user_id AS uid, u.data_class AS dclass,
                        s.expires_at AS exp
            )
            SELECT touched.sid, touched.uid, touched.dclass, touched.exp FROM touched;
        END
        $$;

        REVOKE ALL ON FUNCTION auth_login_state(citext, timestamptz) FROM PUBLIC;
        REVOKE ALL ON FUNCTION auth_record_login_failure(citext, timestamptz, integer, interval, interval) FROM PUBLIC;
        REVOKE ALL ON FUNCTION auth_record_login_success(uuid) FROM PUBLIC;
        REVOKE ALL ON FUNCTION auth_resolve_session(text, timestamptz, interval) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION auth_login_state(citext, timestamptz) TO app_rw;
        GRANT EXECUTE ON FUNCTION auth_record_login_failure(citext, timestamptz, integer, interval, interval) TO app_rw;
        GRANT EXECUTE ON FUNCTION auth_record_login_success(uuid) TO app_rw;
        GRANT EXECUTE ON FUNCTION auth_resolve_session(text, timestamptz, interval) TO app_rw;
        """
    )


def downgrade() -> None:
    raise NotImplementedError("forward-only migration: restore from backup instead")
