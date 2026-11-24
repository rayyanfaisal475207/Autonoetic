"""Source items, artifacts, document versions and tombstones (MVP1 2).

Revision ID: 0005_documents
Revises: 0004_source_policy
Create Date: 2026-11-25

* ``source_items``: one row per document (or, later, per provider item).
* ``artifacts``: the stored bytes, content-addressed per user: ``unique(user_id, sha256)``
  detects duplicates, and the same file uploaded by two users is two separate artifacts.
* ``document_versions``: "Replace" adds version n+1; earlier versions stay for history.
* ``tombstones``: hashes (never content) of deleted material, so re-uploading something the
  user deleted asks for confirmation instead of silently re-ingesting it. MVP1 5 writes them.

Every table is tenant-scoped with RLS. Child rows must belong to the same user as their parent.
"""

from alembic import op

revision = "0005_documents"
down_revision = "0004_source_policy"
branch_labels = None
depends_on = None

TENANT_TABLES = ("source_items", "artifacts", "document_versions", "tombstones")
EVAL_TABLES = ("source_items", "document_versions")


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE source_items (
          id                   uuid PRIMARY KEY,
          user_id              uuid NOT NULL,
          source_id            uuid NOT NULL,
          provider_item_id     text NOT NULL,
          item_kind            text NOT NULL CHECK (item_kind IN (
                                 'file', 'email_message', 'calendar_event', 'task', 'issue',
                                 'pull_request', 'commit', 'contact', 'browser_visit', 'upload')),
          title                text NOT NULL CHECK (length(title) BETWEEN 1 AND 255),
          provider_version     text,
          content_hash         text,
          provider_modified_at timestamptz,
          first_seen_at        timestamptz NOT NULL,
          last_seen_at         timestamptz NOT NULL,
          status               text NOT NULL DEFAULT 'active'
                               CHECK (status IN ('active', 'deleted_at_provider', 'excluded', 'deleted')),
          privacy_level        text NOT NULL DEFAULT 'full' CHECK (privacy_level IN ('metadata_only', 'full')),
          sensitivity          text NOT NULL DEFAULT 'normal'
                               CHECK (sensitivity IN ('normal', 'personal', 'sensitive', 'restricted')),
          origin_fingerprint   text NOT NULL,
          data_class           text NOT NULL CHECK (data_class IN ('synthetic', 'real')),
          row_version          integer NOT NULL DEFAULT 1,
          UNIQUE (source_id, provider_item_id),
          UNIQUE (id, user_id),
          FOREIGN KEY (source_id, user_id) REFERENCES sources (id, user_id)
        );
        CREATE INDEX source_items_user_hash_idx ON source_items (user_id, content_hash);

        CREATE TABLE artifacts (
          id                uuid PRIMARY KEY,
          user_id           uuid NOT NULL,
          source_item_id    uuid NOT NULL,
          object_key        text NOT NULL UNIQUE,
          mime              text NOT NULL,
          size_bytes        bigint NOT NULL CHECK (size_bytes > 0),
          sha256            text NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
          original_filename text NOT NULL,
          created_at        timestamptz NOT NULL,
          UNIQUE (user_id, sha256),
          UNIQUE (id, user_id),
          -- Object keys are always inside the owner's namespace.
          CHECK (object_key LIKE 'users/' || user_id::text || '/%'),
          FOREIGN KEY (source_item_id, user_id) REFERENCES source_items (id, user_id)
        );

        CREATE TABLE document_versions (
          id                   uuid PRIMARY KEY,
          user_id              uuid NOT NULL,
          source_item_id       uuid NOT NULL,
          version_no           integer NOT NULL CHECK (version_no >= 1),
          artifact_id          uuid,
          provider_revision_id text,
          content_hash         text NOT NULL,
          parse_status         text NOT NULL DEFAULT 'queued' CHECK (parse_status IN (
                                 'queued', 'parsing', 'parsed', 'partial', 'failed', 'too_large')),
          error_code           text,
          page_count           integer CHECK (page_count >= 0),
          ocr_used             boolean NOT NULL DEFAULT false,
          ocr_mean_conf        real,
          language             text,
          searchable           boolean NOT NULL DEFAULT false,
          created_at           timestamptz NOT NULL,
          updated_at           timestamptz NOT NULL,
          UNIQUE (source_item_id, version_no),
          UNIQUE (id, user_id),
          FOREIGN KEY (source_item_id, user_id) REFERENCES source_items (id, user_id),
          FOREIGN KEY (artifact_id, user_id) REFERENCES artifacts (id, user_id)
        );

        CREATE TABLE tombstones (
          id         uuid PRIMARY KEY,
          user_id    uuid NOT NULL REFERENCES users (id) ON DELETE RESTRICT,
          kind       text NOT NULL CHECK (kind IN ('content_hash', 'provider_item', 'url_hash',
                                                   'claim_key', 'entity_alias')),
          key_hash   text NOT NULL,
          reason     text NOT NULL CHECK (reason IN ('user_delete', 'source_delete')),
          created_at timestamptz NOT NULL,
          expires_at timestamptz,
          UNIQUE (user_id, kind, key_hash)
        );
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
              USING (EXISTS (SELECT 1 FROM users u WHERE u.id = {table}.user_id
                             AND u.data_class = 'synthetic'));
            GRANT SELECT ON {table} TO eval_ro;
            """
        )
    op.execute(
        """
        GRANT SELECT, INSERT, UPDATE ON source_items, document_versions TO app_rw;
        GRANT SELECT, INSERT ON artifacts TO app_rw;
        GRANT SELECT, INSERT ON tombstones TO app_rw;
        """
    )


def downgrade() -> None:
    raise NotImplementedError("forward-only migration: restore from backup instead")
