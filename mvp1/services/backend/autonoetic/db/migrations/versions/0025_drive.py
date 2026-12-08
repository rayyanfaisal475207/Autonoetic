"""Google Drive picked files (MVP2 4): ``drive_files`` and Drive artifacts.

Revision ID: 0025_drive
Revises: 0024_run_timings
Create Date: 2026-12-08

* ``drive_files``: one row per picked file, beside its ``sources`` row (``source_type =
  'gdrive_file'``, ``provider_container_id`` = the Drive file ID). It holds what the connector
  needs between runs and what the status screen shows: the last known name and MIME type,
  Drive's ``version``, the provider checksum that decides a new document version
  (``md5Checksum`` for binary files, the SHA-256 of the export for Docs and Sheets, which have
  no checksum), the content status (``pending``, ``fetched``, ``too_large``, ``unsupported``)
  with its reason, ``trashed``, and the authority tag chosen at pick time. The tag is stored
  here until the upload authority column arrives with MVP2 2, which also uses it in conflicts.
  The change cursor is the existing ``sync_cursors`` row (``cursor_type = 'drive_page_token'``,
  allowed since migration 0003).
* ``artifacts.origin`` (``upload`` | ``drive``). Upload de-duplication stays per user and per
  content hash, but only among uploads (a partial unique index replaces
  ``UNIQUE (user_id, sha256)``). A Drive file can hold the same bytes as an upload or as
  another picked file, and a file edited back to earlier content repeats a hash, so Drive
  artifacts are unique per item and hash, and their object keys are per item
  (``users/<user>/drive/<item>/<sha256>``): deleting one item never removes another's object.

Risks checked: existing artifacts all get ``origin = 'upload'``, so the partial index holds the
same rows the old constraint did and a concurrent duplicate upload still fails on insert;
``UNIQUE (source_item_id, sha256)`` holds for existing rows because the old constraint was
stricter. Row-level security on ``drive_files`` follows every tenant table (app_rw sees its own
rows only); nothing deletes ``drive_files`` rows, and ``sources`` rows are never deleted.

Downgrade: forward-only. To undo, restore the pre-migration backup; the data is rebuilt by
picking the files again.
"""

from alembic import op

revision = "0025_drive"
down_revision = "0024_run_timings"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE artifacts
          ADD COLUMN origin text NOT NULL DEFAULT 'upload' CHECK (origin IN ('upload', 'drive'));
        ALTER TABLE artifacts DROP CONSTRAINT artifacts_user_id_sha256_key;
        CREATE UNIQUE INDEX artifacts_upload_sha256_uq ON artifacts (user_id, sha256)
          WHERE origin = 'upload';
        ALTER TABLE artifacts
          ADD CONSTRAINT artifacts_item_sha256_key UNIQUE (source_item_id, sha256);

        CREATE TABLE drive_files (
          source_id         uuid PRIMARY KEY,
          user_id           uuid NOT NULL,
          file_id           text NOT NULL CHECK (file_id ~ '^[A-Za-z0-9_-]{1,128}$'),
          name              text,
          mime_type         text,
          provider_version  text,
          provider_checksum text,
          content_status    text NOT NULL DEFAULT 'pending'
                            CHECK (content_status IN ('pending', 'fetched', 'too_large',
                                                      'unsupported')),
          content_error     text,
          trashed           boolean NOT NULL DEFAULT false,
          authority_tag     text NOT NULL DEFAULT 'normal'
                            CHECK (authority_tag IN ('authoritative', 'normal')),
          authority_set_at  timestamptz,
          picked_at         timestamptz NOT NULL,
          last_fetched_at   timestamptz,
          updated_at        timestamptz NOT NULL,
          row_version       integer NOT NULL DEFAULT 1,
          UNIQUE (user_id, file_id),
          FOREIGN KEY (source_id, user_id) REFERENCES sources (id, user_id),
          CHECK (content_status IN ('pending', 'fetched') OR content_error IS NOT NULL)
        );

        ALTER TABLE drive_files ENABLE ROW LEVEL SECURITY;
        CREATE POLICY drive_files_tenant ON drive_files FOR ALL TO app_rw
          USING (user_id = app_user_id()) WITH CHECK (user_id = app_user_id());
        GRANT SELECT, INSERT, UPDATE ON drive_files TO app_rw;
        """
    )


def downgrade() -> None:
    raise NotImplementedError("forward-only migration: restore from backup instead")
