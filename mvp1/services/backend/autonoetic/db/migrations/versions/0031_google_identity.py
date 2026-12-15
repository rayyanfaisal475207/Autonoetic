"""Linked Google identities for Google Sign-In (AU1, REQ-4.1-15, ADR 008).

Revision ID: 0031_google_identity
Revises: 0030_relationships_conflicts
Create Date: 2026-12-13

``down_revision`` is ``0029_identity``, the latest merged revision while AU1 was built. When
this module is merged into ``mvp2/rayyan`` after R4, it is re-pointed to
``0030_relationships_conflicts`` (REMAINING_WORK_PLAN §7, reserved migration numbers).

``google_identity`` holds one Google account per user, keyed by the ID token's issuer and
subject (``sub``), with the verified email it had when it was linked or last used to sign in.
It is a sign-in identity only: it never holds an access or refresh token, and signing in with
it grants no connector scope (Calendar, Drive and Gmail keep their own OAuth grants in
``connected_accounts`` and ``secrets.oauth_tokens``).

Security model:

* RLS: ``app_rw`` sees, links (INSERT), refreshes (``email``, ``last_sign_in_at``) and unlinks
  (DELETE) only its own rows. ``eval_ro`` has no access: sign-in identities are not evaluation
  data.
* Sign-in runs before a tenant is known, so the lookup by ``(issuer, subject)`` and the sign-up
  that creates a user with a Google identity are SECURITY DEFINER functions, as for passwords
  (0002). The lookup returns only the requested identity's active user.
* ``auth_password_set()`` tells the signed-in user whether their own account has a password
  (unlinking Google is allowed only then). It reads ``app_user_id()``, never an argument, so it
  says nothing about anyone else.
* ``email_verified`` must be true: an unverified Google email is refused before it gets here.
"""

from alembic import op

revision = "0031_google_identity"
# Re-point to "0030_relationships_conflicts" (R4) when merged into mvp2/rayyan.
down_revision = "0030_relationships_conflicts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE google_identity (
          id              uuid PRIMARY KEY,
          user_id         uuid NOT NULL REFERENCES users (id) ON DELETE RESTRICT,
          issuer          text NOT NULL CHECK (length(issuer) BETWEEN 1 AND 255),
          subject         text NOT NULL CHECK (length(subject) BETWEEN 1 AND 255),
          email           citext NOT NULL CHECK (length(email) BETWEEN 3 AND 320),
          email_verified  boolean NOT NULL CHECK (email_verified),
          linked_at       timestamptz NOT NULL,
          last_sign_in_at timestamptz,
          UNIQUE (issuer, subject),
          UNIQUE (user_id),
          CHECK (last_sign_in_at IS NULL OR last_sign_in_at >= linked_at)
        );

        ALTER TABLE google_identity ENABLE ROW LEVEL SECURITY;
        CREATE POLICY google_identity_tenant ON google_identity FOR ALL TO app_rw
          USING (user_id = app_user_id()) WITH CHECK (user_id = app_user_id());
        GRANT SELECT, INSERT, DELETE, UPDATE (email, last_sign_in_at) ON google_identity TO app_rw;

        -- Sign-in: the active account a Google identity belongs to, if any.
        CREATE FUNCTION auth_google_lookup(p_issuer text, p_subject text)
        RETURNS TABLE (user_id uuid, data_class text)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp
        AS $$
          SELECT g.user_id, u.data_class
          FROM google_identity g JOIN users u ON u.id = g.user_id
          WHERE g.issuer = p_issuer AND g.subject = p_subject AND u.status = 'active'
        $$;

        -- Sign-up with Google: the user, the profile and the Google identity; no password.
        CREATE FUNCTION auth_register_google_user(
          p_user_id uuid, p_identity_id uuid, p_email citext, p_display_name text,
          p_timezone text, p_data_class text, p_issuer text, p_subject text,
          p_created_at timestamptz
        ) RETURNS uuid
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp
        AS $$
        BEGIN
          INSERT INTO users (id, email, display_name, timezone, data_class, created_at)
          VALUES (p_user_id, p_email, p_display_name, p_timezone, p_data_class, p_created_at);
          INSERT INTO user_profiles (user_id) VALUES (p_user_id);
          INSERT INTO google_identity (id, user_id, issuer, subject, email, email_verified,
                                       linked_at, last_sign_in_at)
          VALUES (p_identity_id, p_user_id, p_issuer, p_subject, p_email, true,
                  p_created_at, p_created_at);
          RETURN p_user_id;
        END
        $$;

        -- Whether the signed-in user's own account has a password.
        CREATE FUNCTION auth_password_set()
        RETURNS boolean
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp
        AS $$
          SELECT EXISTS (
            SELECT 1 FROM auth_identities
            WHERE user_id = app_user_id() AND kind = 'password'
          )
        $$;

        REVOKE ALL ON FUNCTION auth_google_lookup(text, text) FROM PUBLIC;
        REVOKE ALL ON FUNCTION auth_register_google_user(uuid, uuid, citext, text, text, text, text, text, timestamptz) FROM PUBLIC;
        REVOKE ALL ON FUNCTION auth_password_set() FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION auth_google_lookup(text, text) TO app_rw;
        GRANT EXECUTE ON FUNCTION auth_register_google_user(uuid, uuid, citext, text, text, text, text, text, timestamptz) TO app_rw;
        GRANT EXECUTE ON FUNCTION auth_password_set() TO app_rw;
        """
    )


def downgrade() -> None:
    raise NotImplementedError("forward-only migration: restore from backup instead")
