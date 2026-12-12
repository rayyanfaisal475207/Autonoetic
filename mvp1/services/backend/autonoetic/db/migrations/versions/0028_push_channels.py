"""Push channels and webhook deliveries (MVP2 11, REQ-4.2-18, REQ-4.2-19, REQ-4.5-09).

Revision ID: 0028_push_channels
Revises: 0027_untrusted_chunks
Create Date: 2026-12-09

* ``push_channels``: one row per watch the app opened at Google. A Calendar channel watches one
  selected calendar (``source_id``); the Drive channel watches the account's change list
  (``source_id`` null: one channel covers every picked file); the Gmail watch covers the
  mailbox's selected labels (``label_ids``). ``channel_id`` is the ID the app chose (Google
  echoes it in ``X-Goog-Channel-ID``) and ``resource_id`` the one Google returned. The channel
  token is never stored, only its SHA-256 (``token_hash``); Gmail has no channel token (its
  Pub/Sub push carries a signed OIDC token instead), so its row holds ``address_hash``, the
  SHA-256 of the mailbox address the push names. States: ``opening`` (asked at Google),
  ``active``, ``stopping`` (replaced or no longer wanted; stopped at Google next),
  ``stopped`` and ``failed``. ``renew_at`` is when the renewal scan next looks at the row.
* ``push_deliveries``: the deliveries already handled per channel (the channel message number
  for Calendar and Drive, the Pub/Sub ``messageId`` for Gmail), so a replay does nothing.
* Cross-user reads, as for ``claim_due_syncs``: a webhook arrives before any tenant is known,
  so ``push_channel_lookup`` and ``push_mailbox_lookup`` (SECURITY DEFINER, ``app_rw``) return
  only the row ID and its owner; the API then reads the row under that user's tenant.
  ``claim_due_push_renewals`` and ``prune_push_deliveries`` are for the sync worker's scheduler
  (``connector_rw``).

Risks checked: two new tables and four functions; no existing table, column or constraint
changes, so MVP 1 and MVP2 4/5 rows and queries are untouched and the migration takes no lock
on a busy table. Row-level security on both tables follows every tenant table (``app_rw``
sees and writes its own rows only; both are in the isolation suite). The definer functions
pin ``search_path``, are revoked from PUBLIC, and leak nothing a caller couldn't already
present: the lookups need the random channel ID (or the address hash) Google sends, and return
only an ID and owner, never the token hash. Channel tokens are stored hashed. Every foreign key
carries ``user_id``, so a channel can't point at another user's account or source, and a
delivery can't point at another user's channel. One ``active`` and one ``opening`` channel per
watched resource are enforced by partial unique indexes, so two workers can't both open a
replacement. ``app_rw`` can't delete either table's rows: channels hold IDs, hashes and
times, never content, so a source's Stop and Delete has nothing to remove here (the source row
stays too), and old delivery IDs are pruned only by ``prune_push_deliveries``.

Downgrade: forward-only. To undo, restore the pre-migration backup. Losing the rows loses
nothing a sync needs: polling and reconciliation never read them, and channels Google still
holds expire within a week; their notifications then get 404 here.
"""

from alembic import op

revision = "0028_push_channels"
down_revision = "0027_untrusted_chunks"
branch_labels = None
depends_on = None

TABLES = ("push_channels", "push_deliveries")


def upgrade() -> None:
    op.execute(
        r"""
        CREATE TABLE push_channels (
          id                  uuid PRIMARY KEY,
          user_id             uuid NOT NULL,
          account_id          uuid NOT NULL,
          source_id           uuid,
          provider            text NOT NULL
                              CHECK (provider IN ('google_calendar', 'google_drive', 'gmail')),
          channel_id          text NOT NULL UNIQUE CHECK (channel_id ~ '^[A-Za-z0-9_-]{1,64}$'),
          resource_id         text CHECK (length(resource_id) BETWEEN 1 AND 256),
          token_hash          text CHECK (token_hash ~ '^[0-9a-f]{64}$'),
          address_hash        text CHECK (address_hash ~ '^[0-9a-f]{64}$'),
          label_ids           text[] NOT NULL DEFAULT '{}',
          state               text NOT NULL
                              CHECK (state IN ('opening', 'active', 'stopping', 'stopped', 'failed')),
          expires_at          timestamptz,
          renew_at            timestamptz,
          renew_failures      integer NOT NULL DEFAULT 0 CHECK (renew_failures >= 0),
          last_error_code     text CHECK (length(last_error_code) <= 100),
          last_message_number bigint,
          last_push_at        timestamptz,
          replaced_by         uuid,
          created_at          timestamptz NOT NULL,
          updated_at          timestamptz NOT NULL,
          row_version         integer NOT NULL DEFAULT 1,
          UNIQUE (id, user_id),
          FOREIGN KEY (account_id, user_id) REFERENCES connected_accounts (id, user_id),
          FOREIGN KEY (source_id, user_id) REFERENCES sources (id, user_id),
          CHECK ((provider = 'google_drive') = (source_id IS NULL)),
          CHECK (provider = 'gmail' OR token_hash IS NOT NULL),
          CHECK (provider <> 'gmail' OR address_hash IS NOT NULL),
          CHECK (state IN ('opening', 'failed') OR expires_at IS NOT NULL)
        );
        CREATE UNIQUE INDEX push_channels_one_active_idx
          ON push_channels (provider, account_id, (COALESCE(source_id, account_id)))
          WHERE state = 'active';
        CREATE UNIQUE INDEX push_channels_one_opening_idx
          ON push_channels (provider, account_id, (COALESCE(source_id, account_id)))
          WHERE state = 'opening';
        CREATE INDEX push_channels_renew_idx ON push_channels (renew_at)
          WHERE state IN ('active', 'stopping');
        CREATE INDEX push_channels_address_idx ON push_channels (address_hash)
          WHERE address_hash IS NOT NULL;
        CREATE INDEX push_channels_source_idx ON push_channels (source_id);

        CREATE TABLE push_deliveries (
          channel_row_id uuid NOT NULL,
          delivery_id    text NOT NULL CHECK (length(delivery_id) BETWEEN 1 AND 128),
          user_id        uuid NOT NULL,
          received_at    timestamptz NOT NULL,
          PRIMARY KEY (channel_row_id, delivery_id),
          FOREIGN KEY (channel_row_id, user_id) REFERENCES push_channels (id, user_id)
        );
        CREATE INDEX push_deliveries_received_idx ON push_deliveries (received_at);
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
    op.execute(
        """
        -- A webhook names a channel before any tenant is known: the row's ID and owner only.
        CREATE FUNCTION push_channel_lookup(p_channel_id text)
        RETURNS TABLE (id uuid, user_id uuid)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp
        AS $$
          SELECT c.id, c.user_id FROM push_channels c
          WHERE c.channel_id = p_channel_id AND c.provider IN ('google_calendar', 'google_drive')
        $$;

        -- A Gmail push names the mailbox address: its newest live watch, ID and owner only.
        CREATE FUNCTION push_mailbox_lookup(p_address_hash text)
        RETURNS TABLE (id uuid, user_id uuid)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp
        AS $$
          SELECT c.id, c.user_id FROM push_channels c
          WHERE c.address_hash = p_address_hash AND c.provider = 'gmail'
            AND c.state IN ('active', 'stopping')
          ORDER BY (c.state = 'active') DESC, c.created_at DESC
          LIMIT 1
        $$;

        -- Channels due for renewal (or a retried stop), across users. Claiming one moves its
        -- renew_at forward by the lease, so two schedulers never claim the same row and a
        -- worker that dies mid-renewal is retried after the lease.
        CREATE FUNCTION claim_due_push_renewals(p_now timestamptz, p_lease interval,
                                                p_limit integer)
        RETURNS TABLE (user_id uuid, channel_row_id uuid)
        LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp
        AS $$
          WITH due AS (
            SELECT c.id FROM push_channels c
            WHERE c.state IN ('active', 'stopping') AND c.renew_at <= p_now
            ORDER BY c.renew_at
            LIMIT p_limit
            FOR UPDATE SKIP LOCKED
          )
          UPDATE push_channels t SET renew_at = p_now + p_lease
            FROM due WHERE t.id = due.id
          RETURNING t.user_id, t.id
        $$;

        -- Delivery IDs older than Pub/Sub's retention can't be replayed any more.
        CREATE FUNCTION prune_push_deliveries(p_before timestamptz) RETURNS integer
        LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp
        AS $$
          WITH gone AS (DELETE FROM push_deliveries WHERE received_at < p_before RETURNING 1)
          SELECT count(*)::integer FROM gone
        $$;

        REVOKE ALL ON FUNCTION push_channel_lookup(text) FROM PUBLIC;
        REVOKE ALL ON FUNCTION push_mailbox_lookup(text) FROM PUBLIC;
        REVOKE ALL ON FUNCTION claim_due_push_renewals(timestamptz, interval, integer) FROM PUBLIC;
        REVOKE ALL ON FUNCTION prune_push_deliveries(timestamptz) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION push_channel_lookup(text) TO app_rw;
        GRANT EXECUTE ON FUNCTION push_mailbox_lookup(text) TO app_rw;
        GRANT EXECUTE ON FUNCTION claim_due_push_renewals(timestamptz, interval, integer)
          TO connector_rw;
        GRANT EXECUTE ON FUNCTION prune_push_deliveries(timestamptz) TO connector_rw;
        """
    )


def downgrade() -> None:
    raise NotImplementedError("forward-only migration: restore from backup instead")
