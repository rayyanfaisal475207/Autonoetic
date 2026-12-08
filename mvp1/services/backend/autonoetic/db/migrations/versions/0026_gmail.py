"""Gmail by selected labels (MVP2 5): mailboxes, labels, messages, attachments.

Revision ID: 0026_gmail
Revises: 0025_drive
Create Date: 2026-12-08

One source per Gmail mailbox (``source_type = 'gmail_mailbox'``, ``provider_container_id`` = the
connected account's ID, so no address is stored twice), not one per label: a message that
carries two selected labels is still one item, and the mailbox has one history cursor
(``sync_cursors``, ``cursor_type = 'gmail_history_id'``, allowed since migration 0003). The
label selection is a set per Google account:

* ``gmail_labels``: the account's labels as ``labels.list`` gave them (ID, name, system or
  user) and whether the user selected each. Only selected labels are ever asked for
  (docs/connectors/gmail-checklist.md, "Minimization window").
* ``gmail_mailboxes``: beside the mailbox source: the attachment toggle (off by default), the
  last full sync (the budget for a history 404 resync) and whether it hit the message cap.
* ``gmail_messages``: one per message item: Gmail message and thread IDs, the ``Message-ID``
  header (threads across Gmail and ``.eml``), its current labels, ``historyId``, the internal
  date, and ``excluded_at`` / ``delete_after`` when its last selected label was removed
  (excluded at once, deleted after the grace period unless relabelled).
* ``gmail_label_history``: label added or removed per message, as observed (append-only).
* ``gmail_attachments``: an attachment fetched because the user turned attachments on is its
  own item (a file), linked to its message so they are excluded and deleted together.

Also: ``sources.source_type`` accepts ``gmail_mailbox``; ``artifacts.origin`` accepts ``gmail``
(stored messages and attachments, unique per item and hash as for Drive); and
``identity_observations`` gets ``header`` (the exact header: from, sender, reply_to, to, cc)
and ``role_account`` (office@, noreply@: never grounds an automatic merge, REQ-4.8-03), with
``role`` mapped to the existing ``sender`` / ``recipient``.

Risks checked: the two widened CHECK constraints only add values, so every existing row still
passes, and they are replaced in one transaction. The new ``identity_observations`` columns
are nullable or default false, so Calendar and Drive rows are unchanged. Row-level security
on the five new tables follows every tenant table (app_rw sees its own rows only). app_rw may
delete ``gmail_messages``, ``gmail_label_history`` and ``gmail_attachments`` rows: only the
deletion coordinator does, and it counts them as residue. Every foreign key carries
``user_id``, so a row can't point at another user's account, source or item.

Downgrade: forward-only. To undo, restore the pre-migration backup; the data is rebuilt by
selecting the labels again.
"""

from alembic import op

revision = "0026_gmail"
down_revision = "0025_drive"
branch_labels = None
depends_on = None

LABEL_ID = r"'^[A-Za-z0-9_-]{1,128}$'"
GMAIL_ID = r"'^[A-Za-z0-9_-]{1,128}$'"
TABLES = (
    "gmail_labels",
    "gmail_mailboxes",
    "gmail_messages",
    "gmail_label_history",
    "gmail_attachments",
)


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE sources DROP CONSTRAINT sources_source_type_check;
        ALTER TABLE sources ADD CONSTRAINT sources_source_type_check CHECK (source_type IN (
          'upload', 'gcal_calendar', 'gdrive_file', 'gmail_label', 'gmail_mailbox',
          'gtasks_list', 'github_repo', 'jira_project', 'contacts', 'extension_device'));

        ALTER TABLE artifacts DROP CONSTRAINT artifacts_origin_check;
        ALTER TABLE artifacts ADD CONSTRAINT artifacts_origin_check
          CHECK (origin IN ('upload', 'drive', 'gmail'));

        ALTER TABLE identity_observations
          ADD COLUMN header text CHECK (header IN ('from', 'sender', 'reply_to', 'to', 'cc')),
          ADD COLUMN role_account boolean NOT NULL DEFAULT false;
        """
    )
    op.execute(
        f"""
        CREATE TABLE gmail_labels (
          account_id   uuid NOT NULL,
          user_id      uuid NOT NULL,
          label_id     text NOT NULL CHECK (label_id ~ {LABEL_ID}),
          name         text NOT NULL CHECK (length(name) BETWEEN 1 AND 255),
          label_type   text NOT NULL CHECK (label_type IN ('system', 'user')),
          selected     boolean NOT NULL DEFAULT false,
          selected_at  timestamptz,
          listed_at    timestamptz NOT NULL,
          gone         boolean NOT NULL DEFAULT false,
          updated_at   timestamptz NOT NULL,
          row_version  integer NOT NULL DEFAULT 1,
          PRIMARY KEY (account_id, label_id),
          FOREIGN KEY (account_id, user_id) REFERENCES connected_accounts (id, user_id),
          CHECK (NOT selected OR selected_at IS NOT NULL)
        );

        CREATE TABLE gmail_mailboxes (
          source_id           uuid PRIMARY KEY,
          user_id             uuid NOT NULL,
          account_id          uuid NOT NULL UNIQUE,
          attachments_enabled boolean NOT NULL DEFAULT false,
          attachments_set_at  timestamptz,
          last_full_sync_at   timestamptz,
          capped              boolean NOT NULL DEFAULT false,
          created_at          timestamptz NOT NULL,
          updated_at          timestamptz NOT NULL,
          row_version         integer NOT NULL DEFAULT 1,
          FOREIGN KEY (source_id, user_id) REFERENCES sources (id, user_id),
          FOREIGN KEY (account_id, user_id) REFERENCES connected_accounts (id, user_id)
        );

        CREATE TABLE gmail_messages (
          source_item_id    uuid PRIMARY KEY,
          user_id           uuid NOT NULL,
          source_id         uuid NOT NULL,
          message_id        text NOT NULL CHECK (message_id ~ {GMAIL_ID}),
          thread_id         text NOT NULL CHECK (thread_id ~ {GMAIL_ID}),
          header_message_id text CHECK (length(header_message_id) <= 998),
          label_ids         text[] NOT NULL DEFAULT '{{}}',
          history_id        bigint,
          internal_at       timestamptz,
          excluded_at       timestamptz,
          delete_after      timestamptz,
          updated_at        timestamptz NOT NULL,
          row_version       integer NOT NULL DEFAULT 1,
          UNIQUE (source_id, message_id),
          FOREIGN KEY (source_item_id, user_id) REFERENCES source_items (id, user_id),
          FOREIGN KEY (source_id, user_id) REFERENCES sources (id, user_id),
          CHECK ((excluded_at IS NULL) = (delete_after IS NULL))
        );
        CREATE INDEX gmail_messages_thread_idx ON gmail_messages (source_id, thread_id);
        CREATE INDEX gmail_messages_due_idx ON gmail_messages (delete_after)
          WHERE delete_after IS NOT NULL;

        CREATE TABLE gmail_label_history (
          id             uuid PRIMARY KEY,
          user_id        uuid NOT NULL,
          source_item_id uuid NOT NULL,
          label_id       text NOT NULL CHECK (label_id ~ {LABEL_ID}),
          change         text NOT NULL CHECK (change IN ('added', 'removed')),
          observed_at    timestamptz NOT NULL,
          FOREIGN KEY (source_item_id, user_id) REFERENCES source_items (id, user_id)
        );
        CREATE INDEX gmail_label_history_item_idx ON gmail_label_history (source_item_id);

        CREATE TABLE gmail_attachments (
          source_item_id  uuid PRIMARY KEY,
          user_id         uuid NOT NULL,
          message_item_id uuid NOT NULL,
          part_id         text NOT NULL CHECK (length(part_id) BETWEEN 1 AND 64),
          mime_type       text NOT NULL,
          size_bytes      integer,
          status          text NOT NULL CHECK (status IN ('fetched', 'too_large', 'unsupported')),
          reason          text,
          updated_at      timestamptz NOT NULL,
          UNIQUE (message_item_id, part_id),
          FOREIGN KEY (source_item_id, user_id) REFERENCES source_items (id, user_id),
          FOREIGN KEY (message_item_id, user_id) REFERENCES source_items (id, user_id),
          CHECK (status = 'fetched' OR reason IS NOT NULL)
        );
        CREATE INDEX gmail_attachments_message_idx ON gmail_attachments (message_item_id);
        """
    )
    for table in TABLES:
        op.execute(
            f"""
            ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;
            CREATE POLICY {table}_tenant ON {table} FOR ALL TO app_rw
              USING (user_id = app_user_id()) WITH CHECK (user_id = app_user_id());
            GRANT SELECT, INSERT, UPDATE ON {table} TO app_rw;
            """
        )
    op.execute("GRANT DELETE ON gmail_messages, gmail_label_history, gmail_attachments TO app_rw;")


def downgrade() -> None:
    raise NotImplementedError("forward-only migration: restore from backup instead")
