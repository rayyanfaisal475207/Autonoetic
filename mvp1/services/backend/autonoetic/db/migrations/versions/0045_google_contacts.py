"""Google Contacts read: the three kept fields of each contact (MVP3 M3-03).

Revision ID: 0045_google_contacts
Revises: 0044_suggestion_generator
Create Date: 2026-12-27

SRS 4.6 (REQ-4.6-04), 4.8 (REQ-4.8-01 to -03), 4.2 (per-purpose source permissions); SDS
5.1.10 (C32).

* ``contacts``: one row per Google contact the user has, beside its ``source_items`` row (kind
  ``contact``) in the account's ``contacts`` source. It holds **only** the contact's names,
  email addresses and organization names (REQ-4.6-04), with the contact's resource name, etag
  and update time to sync it. No phone number, postal address, birthday, note, photo, relation,
  URL, job title or department has a column here or anywhere else; a schema test keeps it so.
* The contact's names and addresses are alias evidence for identity resolution
  (``entity_aliases`` with ``source_type = 'contacts'``, REQ-4.8-01); a contact that names two
  known people's addresses links them as the user's own statement (REQ-4.8-03). Nothing in
  this migration changes the identity tables: ``contacts`` is already one of their source
  types (0029).
* ``contact_eligible``: a contact is usable for a purpose while its item is active and its
  source is eligible for that purpose (REQ-4.2-03, -04).

Row-level security as on every tenant table; a contact goes with its item when the item is
deleted (the deletion cascade) and with its user. Forward-only: to undo, restore the
pre-migration backup.
"""

from alembic import op

revision = "0045_google_contacts"
down_revision = "0044_suggestion_generator"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE contacts (
          id                  uuid PRIMARY KEY,
          user_id             uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
          source_id           uuid NOT NULL,
          source_item_id      uuid NOT NULL,
          resource_name       text NOT NULL CHECK (resource_name ~ '^people/[^/]{1,120}$'),
          names               text[] NOT NULL DEFAULT '{}'
                              CHECK (cardinality(names) <= 20),
          emails              text[] NOT NULL DEFAULT '{}'
                              CHECK (cardinality(emails) <= 20),
          organizations       text[] NOT NULL DEFAULT '{}'
                              CHECK (cardinality(organizations) <= 20),
          etag                text CHECK (length(etag) <= 256),
          provider_updated_at timestamptz,
          created_at          timestamptz NOT NULL,
          updated_at          timestamptz NOT NULL CHECK (updated_at >= created_at),
          row_version         integer NOT NULL DEFAULT 1 CHECK (row_version >= 1),
          UNIQUE (id, user_id),
          UNIQUE (source_item_id),
          UNIQUE (source_id, resource_name),
          FOREIGN KEY (source_id, user_id) REFERENCES sources (id, user_id) ON DELETE CASCADE,
          FOREIGN KEY (source_item_id, user_id) REFERENCES source_items (id, user_id)
            ON DELETE CASCADE
        );
        CREATE INDEX contacts_user_idx ON contacts (user_id);

        ALTER TABLE contacts ENABLE ROW LEVEL SECURITY;
        CREATE POLICY contacts_tenant ON contacts FOR ALL TO app_rw
          USING (user_id = app_user_id()) WITH CHECK (user_id = app_user_id());
        GRANT SELECT, INSERT, UPDATE, DELETE ON contacts TO app_rw;
        CREATE POLICY contacts_eval ON contacts FOR SELECT TO eval_ro
          USING (EXISTS (SELECT 1 FROM users u WHERE u.id = contacts.user_id
                         AND u.data_class = 'synthetic'));
        GRANT SELECT ON contacts TO eval_ro;

        CREATE FUNCTION contact_eligible(p_contact_id uuid, p_purpose text) RETURNS boolean
        LANGUAGE sql STABLE
        AS $$
          SELECT COALESCE((
            SELECT i.status = 'active' AND source_eligible(c.source_id, p_purpose)
            FROM contacts c
            JOIN source_items i ON i.id = c.source_item_id
            WHERE c.id = p_contact_id), false)
        $$;
        GRANT EXECUTE ON FUNCTION contact_eligible(uuid, text) TO app_rw;
        """
    )


def downgrade() -> None:
    raise NotImplementedError("forward-only migration: restore from backup instead")
