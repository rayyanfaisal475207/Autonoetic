"""GitHub App read: installations, selected repositories, repository records (MVP3 M3-04).

Revision ID: 0051_github
Revises: 0050_notifications_v1
Create Date: 2026-12-30

SRS 4.6 (REQ-4.6-05 to -07, Table 26 rows 2 to 4), 4.2 (REQ-4.2-18 GitHub part, per-purpose
source permissions), 4.8 (REQ-4.8-01, -02: GitHub logins); SDS 5.1.10, 8.3.

* ``github_installations``: the GitHub App installation a user connected, beside its
  ``connected_accounts`` row (provider ``github``). It keeps the installation ID, the account it
  is installed on, the repository selection and the permissions GitHub granted, so the product
  can prove they are read only. No token is stored anywhere: installation tokens are minted
  from the App's private key for each sync and live one hour in memory.
* ``github_repo_candidates``: the repositories the installation covers, as last listed; the
  user starts collecting from these (each becomes a ``github_repo`` source).
* ``github_items``: one row per issue, pull request, commit or release read from a selected
  repository, beside its ``source_items`` row. It holds **only** titles, bodies, states,
  commit messages and times, release names and notes, the logins of authors and assignees, and
  the item's GitHub URL (REQ-4.6-05). No diff, patch, file list, file content, line count or
  any other code has a column here or anywhere else; a schema test keeps it so.
* ``github_deliveries``: the webhook delivery IDs (``X-GitHub-Delivery``) already handled per
  installation, so a duplicate delivery is processed once (Table 26, row 4).
* ``github_installation_lookup``: a webhook arrives before any tenant is known, so this
  SECURITY DEFINER function (``app_rw``) returns only the installation rows' IDs and owners for
  an installation ID, as ``push_channel_lookup`` does for Google channels.
* ``github_item_eligible``: an item is usable for a purpose while its source item is active and
  its source eligible for that purpose (REQ-4.2-03, -04).
* ``source_items.item_kind`` gains ``release``; ``identity_observations`` gains
  ``github_login`` (an author's or assignee's login: alias evidence, REQ-4.8-01, -02), and a
  login alone is now an observation. ``chunks.provenance`` gains ``repository``: repository
  text is written by third parties and handled as untrusted, like email (SAFE-07).

Risks checked: four new tables and two functions; three CHECK constraints widened (never
narrowed), so every existing row stays valid. Row-level security on every new table as on
every tenant table, and every foreign key carries ``user_id``. The lookup pins
``search_path``, is revoked from PUBLIC and returns only IDs. Forward-only: to undo, restore
the pre-migration backup.
"""

from alembic import op

revision = "0051_github"
down_revision = "0050_notifications_v1"
branch_labels = None
depends_on = None

TABLES = ("github_installations", "github_repo_candidates", "github_items", "github_deliveries")
LOGIN = r"'^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$'"


def upgrade() -> None:
    op.execute(
        f"""
        ALTER TABLE source_items DROP CONSTRAINT source_items_item_kind_check;
        ALTER TABLE source_items ADD CONSTRAINT source_items_item_kind_check
          CHECK (item_kind IN ('file', 'email_message', 'calendar_event', 'task', 'issue',
                               'pull_request', 'commit', 'release', 'contact', 'browser_visit',
                               'upload'));

        ALTER TABLE identity_observations
          ADD COLUMN github_login text CHECK (github_login ~ {LOGIN});
        ALTER TABLE identity_observations DROP CONSTRAINT identity_observations_check;
        ALTER TABLE identity_observations ADD CONSTRAINT identity_observations_check
          CHECK (email IS NOT NULL OR display_name IS NOT NULL OR is_self
                 OR github_login IS NOT NULL);

        ALTER TABLE chunks DROP CONSTRAINT chunks_provenance_check;
        ALTER TABLE chunks ADD CONSTRAINT chunks_provenance_check
          CHECK (provenance IN ('document', 'email', 'repository'));

        CREATE TABLE github_installations (
          id                   uuid PRIMARY KEY,
          user_id              uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
          account_id           uuid NOT NULL,
          installation_id      bigint NOT NULL CHECK (installation_id > 0),
          account_login        text NOT NULL CHECK (account_login ~ {LOGIN}),
          account_type         text NOT NULL CHECK (account_type IN ('User', 'Organization')),
          repository_selection text NOT NULL CHECK (repository_selection IN ('all', 'selected')),
          -- What GitHub granted, e.g. {{"issues": "read"}}: only read is ever accepted.
          permissions          jsonb NOT NULL DEFAULT '{{}}'
                               CHECK (jsonb_typeof(permissions) = 'object'),
          suspended            boolean NOT NULL DEFAULT false,
          created_at           timestamptz NOT NULL,
          updated_at           timestamptz NOT NULL CHECK (updated_at >= created_at),
          row_version          integer NOT NULL DEFAULT 1 CHECK (row_version >= 1),
          UNIQUE (id, user_id),
          UNIQUE (account_id),
          UNIQUE (user_id, installation_id),
          FOREIGN KEY (account_id, user_id) REFERENCES connected_accounts (id, user_id)
        );
        CREATE INDEX github_installations_installation_idx
          ON github_installations (installation_id);

        CREATE TABLE github_repo_candidates (
          installation_row_id uuid NOT NULL,
          user_id             uuid NOT NULL,
          repository_id       bigint NOT NULL CHECK (repository_id > 0),
          full_name           text NOT NULL CHECK (full_name ~ '^[A-Za-z0-9-]{{1,39}}/[A-Za-z0-9._-]{{1,100}}$'),
          private             boolean NOT NULL DEFAULT true,
          in_installation     boolean NOT NULL DEFAULT true,
          listed_at           timestamptz NOT NULL,
          PRIMARY KEY (installation_row_id, repository_id),
          FOREIGN KEY (installation_row_id, user_id) REFERENCES github_installations (id, user_id)
            ON DELETE CASCADE
        );

        CREATE TABLE github_items (
          id                  uuid PRIMARY KEY,
          user_id             uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
          source_id           uuid NOT NULL,
          source_item_id      uuid NOT NULL,
          kind                text NOT NULL
                              CHECK (kind IN ('issue', 'pull_request', 'commit', 'release')),
          -- The number of an issue or pull request, a commit's SHA, a release's tag.
          item_key            text NOT NULL CHECK (length(item_key) BETWEEN 1 AND 255),
          title               text CHECK (length(title) <= 1024),
          body                text CHECK (length(body) <= 65536),
          message             text CHECK (length(message) <= 65536),
          state               text NOT NULL CHECK (state IN ('open', 'closed', 'merged',
                                                             'committed', 'published')),
          state_reason        text CHECK (length(state_reason) <= 32),
          draft               boolean NOT NULL DEFAULT false,
          prerelease          boolean NOT NULL DEFAULT false,
          author_login        text CHECK (author_login ~ {LOGIN}),
          assignee_logins     text[] NOT NULL DEFAULT '{{}}'
                              CHECK (cardinality(assignee_logins) <= 10),
          provider_created_at timestamptz,
          provider_updated_at timestamptz,
          closed_at           timestamptz,
          merged_at           timestamptz,
          committed_at        timestamptz,
          published_at        timestamptz,
          html_url            text CHECK (html_url ~ '^https://'),
          content_hash        text NOT NULL CHECK (content_hash ~ '^sha256:[0-9a-f]{{64}}$'),
          created_at          timestamptz NOT NULL,
          updated_at          timestamptz NOT NULL CHECK (updated_at >= created_at),
          row_version         integer NOT NULL DEFAULT 1 CHECK (row_version >= 1),
          UNIQUE (id, user_id),
          UNIQUE (source_item_id),
          UNIQUE (source_id, kind, item_key),
          FOREIGN KEY (source_id, user_id) REFERENCES sources (id, user_id) ON DELETE CASCADE,
          FOREIGN KEY (source_item_id, user_id) REFERENCES source_items (id, user_id)
            ON DELETE CASCADE,
          CHECK (kind <> 'commit' OR (state = 'committed' AND committed_at IS NOT NULL)),
          CHECK (kind = 'commit' OR message IS NULL),
          CHECK (kind <> 'release' OR state = 'published'),
          CHECK (state <> 'merged' OR (kind = 'pull_request' AND merged_at IS NOT NULL))
        );
        CREATE INDEX github_items_user_idx ON github_items (user_id);

        CREATE TABLE github_deliveries (
          installation_row_id uuid NOT NULL,
          delivery_id         text NOT NULL CHECK (delivery_id ~ '^[A-Za-z0-9-]{{1,64}}$'),
          user_id             uuid NOT NULL,
          event               text NOT NULL CHECK (event ~ '^[a-z_]{{1,64}}$'),
          received_at         timestamptz NOT NULL,
          PRIMARY KEY (installation_row_id, delivery_id),
          FOREIGN KEY (installation_row_id, user_id) REFERENCES github_installations (id, user_id)
            ON DELETE CASCADE
        );
        CREATE INDEX github_deliveries_received_idx ON github_deliveries (received_at);
        """
    )
    for table in TABLES:
        op.execute(
            f"""
            ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;
            CREATE POLICY {table}_tenant ON {table} FOR ALL TO app_rw
              USING (user_id = app_user_id()) WITH CHECK (user_id = app_user_id());
            GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO app_rw;
            CREATE POLICY {table}_eval ON {table} FOR SELECT TO eval_ro
              USING (EXISTS (SELECT 1 FROM users u WHERE u.id = {table}.user_id
                             AND u.data_class = 'synthetic'));
            GRANT SELECT ON {table} TO eval_ro;
            """
        )
    op.execute(
        """
        -- A webhook names an installation before any tenant is known: row IDs and owners only.
        CREATE FUNCTION github_installation_lookup(p_installation_id bigint)
        RETURNS TABLE (id uuid, user_id uuid)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp
        AS $$
          SELECT g.id, g.user_id FROM github_installations g
          WHERE g.installation_id = p_installation_id
          ORDER BY g.id
        $$;
        REVOKE ALL ON FUNCTION github_installation_lookup(bigint) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION github_installation_lookup(bigint) TO app_rw;

        CREATE FUNCTION github_item_eligible(p_item_id uuid, p_purpose text) RETURNS boolean
        LANGUAGE sql STABLE
        AS $$
          SELECT COALESCE((
            SELECT i.status = 'active' AND source_eligible(g.source_id, p_purpose)
            FROM github_items g
            JOIN source_items i ON i.id = g.source_item_id
            WHERE g.id = p_item_id), false)
        $$;
        GRANT EXECUTE ON FUNCTION github_item_eligible(uuid, text) TO app_rw;
        """
    )


def downgrade() -> None:
    raise NotImplementedError("forward-only migration: restore from backup instead")
