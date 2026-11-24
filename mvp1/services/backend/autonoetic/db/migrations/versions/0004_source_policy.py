"""Per-purpose source permissions and the shared source-eligibility rule.

Revision ID: 0004_source_policy
Revises: 0003_connectors
Create Date: 2026-11-25

* ``source_permissions`` holds backend-enforced purpose toggles (implementation plan,
  "Sources, connectors and sync"). With no row, chat, proactive and planning are allowed;
  actions and research export are not.
* ``product_consent_active()``, ``source_permitted()`` and ``source_eligible()`` are the single
  definition of "may this source's data be used for this purpose now". They are SECURITY
  INVOKER, so they run under the caller's RLS: another user's source is never eligible.
  MVP1 5 builds the full ``retrieval_eligibility`` on top of ``source_eligible``.
"""

from alembic import op

revision = "0004_source_policy"
down_revision = "0003_connectors"
branch_labels = None
depends_on = None

PURPOSES = "('chat', 'proactive', 'planning', 'actions', 'research_export')"


def upgrade() -> None:
    op.execute(
        f"""
        CREATE TABLE source_permissions (
          source_id  uuid NOT NULL,
          user_id    uuid NOT NULL,
          purpose    text NOT NULL CHECK (purpose IN {PURPOSES}),
          allowed    boolean NOT NULL,
          updated_at timestamptz NOT NULL,
          PRIMARY KEY (source_id, purpose),
          FOREIGN KEY (source_id, user_id) REFERENCES sources (id, user_id)
        );
        ALTER TABLE source_permissions ENABLE ROW LEVEL SECURITY;
        CREATE POLICY source_permissions_tenant ON source_permissions FOR ALL TO app_rw
          USING (user_id = app_user_id()) WITH CHECK (user_id = app_user_id());
        CREATE POLICY source_permissions_eval ON source_permissions FOR SELECT TO eval_ro
          USING (EXISTS (SELECT 1 FROM users u WHERE u.id = source_permissions.user_id
                         AND u.data_class = 'synthetic'));
        GRANT SELECT, INSERT, UPDATE ON source_permissions TO app_rw;
        GRANT SELECT ON source_permissions TO eval_ro;

        CREATE FUNCTION purpose_allowed_by_default(p_purpose text) RETURNS boolean
        LANGUAGE sql IMMUTABLE PARALLEL SAFE
        AS $$ SELECT p_purpose IN ('chat', 'proactive', 'planning') $$;

        CREATE FUNCTION product_consent_active() RETURNS boolean
        LANGUAGE sql STABLE
        AS $$
          SELECT EXISTS (SELECT 1 FROM consents
                         WHERE user_id = app_user_id() AND consent_type = 'product'
                           AND withdrawn_at IS NULL)
        $$;

        CREATE FUNCTION source_permitted(p_source_id uuid, p_purpose text) RETURNS boolean
        LANGUAGE sql STABLE
        AS $$
          SELECT COALESCE(
            (SELECT allowed FROM source_permissions
             WHERE source_id = p_source_id AND purpose = p_purpose),
            purpose_allowed_by_default(p_purpose))
        $$;

        -- A source consent that was withdrawn (with no newer active grant) blocks the source.
        CREATE FUNCTION source_consent_withdrawn(p_source_id uuid) RETURNS boolean
        LANGUAGE sql STABLE
        AS $$
          SELECT EXISTS (SELECT 1 FROM consents
                         WHERE consent_type = 'source:' || p_source_id::text
                           AND withdrawn_at IS NOT NULL)
             AND NOT EXISTS (SELECT 1 FROM consents
                             WHERE consent_type = 'source:' || p_source_id::text
                               AND withdrawn_at IS NULL)
        $$;

        CREATE FUNCTION source_eligible(p_source_id uuid, p_purpose text) RETURNS boolean
        LANGUAGE sql STABLE
        AS $$
          SELECT product_consent_active()
             AND EXISTS (SELECT 1 FROM sources s
                         WHERE s.id = p_source_id
                           AND s.retained_data_policy = 'usable'
                           AND s.retrieval_blocked_reason = 'none')
             AND source_permitted(p_source_id, p_purpose)
             AND NOT source_consent_withdrawn(p_source_id)
        $$;

        GRANT EXECUTE ON FUNCTION purpose_allowed_by_default(text), product_consent_active(),
          source_permitted(uuid, text), source_consent_withdrawn(uuid),
          source_eligible(uuid, text) TO app_rw;
        """
    )


def downgrade() -> None:
    raise NotImplementedError("forward-only migration: restore from backup instead")
