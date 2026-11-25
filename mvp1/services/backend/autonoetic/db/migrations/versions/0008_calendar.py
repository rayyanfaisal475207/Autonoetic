"""Google Calendar read: calendar choices, canonical events, identity observations, schedule.

Revision ID: 0008_calendar
Revises: 0007_deletion
Create Date: 2026-11-25

* ``calendar_candidates``: the user's ``calendarList`` at connect time. Listing a calendar
  never syncs it; only a selected calendar becomes a ``sources`` row (MVP1 7).
* ``calendar_events``: canonical events. Recurring events are a master (with its RRULE) plus
  exceptions (``recurring_event_id`` + original start); occurrences are never invented.
* ``identity_observations``: organizer and attendee identities exactly as the provider gave
  them. No merging (entity resolution is MVP 2).
* ``sync_schedule``: next poll (15 min) and reconciliation (hourly) per source (A5).
  ``claim_due_syncs`` is the only cross-user read: SECURITY DEFINER, executable by the sync
  worker role only, it returns IDs and advances the schedule atomically, so two schedulers
  never claim the same run.
* ``calendar_event_eligible``: an event is usable while its item is active and its source is
  eligible for the purpose.
* ``connected_accounts.reauth_by``: when a Testing-mode refresh token is expected to expire
  (7 days), so the status page can warn before ``reauth_required``.
"""

from alembic import op

revision = "0008_calendar"
down_revision = "0007_deletion"
branch_labels = None
depends_on = None

TENANT_TABLES = ("calendar_candidates", "calendar_events", "identity_observations", "sync_schedule")


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE connected_accounts ADD COLUMN reauth_by timestamptz;

        CREATE TABLE calendar_candidates (
          connected_account_id  uuid NOT NULL,
          provider_container_id text NOT NULL,
          user_id               uuid NOT NULL,
          display_name          text NOT NULL,
          is_primary            boolean NOT NULL DEFAULT false,
          access_role           text,
          time_zone             text,
          listed_at             timestamptz NOT NULL,
          PRIMARY KEY (connected_account_id, provider_container_id),
          FOREIGN KEY (connected_account_id, user_id) REFERENCES connected_accounts (id, user_id)
        );

        CREATE TABLE calendar_events (
          id                  uuid PRIMARY KEY,
          user_id             uuid NOT NULL,
          source_id           uuid NOT NULL,
          source_item_id      uuid NOT NULL UNIQUE,
          provider_event_id   text NOT NULL,
          ical_uid            text,
          status              text NOT NULL CHECK (status IN ('confirmed', 'tentative', 'cancelled')),
          title               text,
          location            text,
          all_day             boolean NOT NULL DEFAULT false,
          start_at            timestamptz,
          end_at              timestamptz,
          start_date          date,
          end_date            date,
          time_zone           text,
          recurrence          text[] NOT NULL DEFAULT '{}',
          recurring_event_id  text,
          original_start_at   timestamptz,
          original_start_date date,
          transparency        text,
          visibility          text,
          etag                text,
          provider_updated_at timestamptz,
          updated_at          timestamptz NOT NULL,
          row_version         integer NOT NULL DEFAULT 1,
          UNIQUE (source_id, provider_event_id),
          UNIQUE (id, user_id),
          FOREIGN KEY (source_id, user_id) REFERENCES sources (id, user_id),
          FOREIGN KEY (source_item_id, user_id) REFERENCES source_items (id, user_id),
          -- A cancelled recurring exception may carry only its original start.
          CHECK (status = 'cancelled' OR (all_day AND start_date IS NOT NULL)
                 OR (NOT all_day AND start_at IS NOT NULL))
        );
        CREATE INDEX calendar_events_user_start_idx ON calendar_events (user_id, start_at);
        CREATE INDEX calendar_events_master_idx ON calendar_events (source_id, recurring_event_id);

        CREATE TABLE identity_observations (
          id              uuid PRIMARY KEY,
          user_id         uuid NOT NULL,
          source_item_id  uuid NOT NULL,
          role            text NOT NULL CHECK (role IN ('organizer', 'attendee', 'sender',
                            'recipient', 'author', 'assignee', 'owner', 'mentioned')),
          email           text,
          display_name    text,
          response_status text,
          is_self         boolean NOT NULL DEFAULT false,
          observed_at     timestamptz NOT NULL,
          FOREIGN KEY (source_item_id, user_id) REFERENCES source_items (id, user_id),
          CHECK (email IS NOT NULL OR display_name IS NOT NULL OR is_self)
        );
        CREATE INDEX identity_observations_item_idx ON identity_observations (source_item_id);

        CREATE TABLE sync_schedule (
          source_id         uuid PRIMARY KEY,
          user_id           uuid NOT NULL,
          next_poll_at      timestamptz NOT NULL,
          next_reconcile_at timestamptz NOT NULL,
          last_claimed_at   timestamptz,
          FOREIGN KEY (source_id, user_id) REFERENCES sources (id, user_id)
        );
        CREATE INDEX sync_schedule_due_idx ON sync_schedule (next_poll_at);
        """
    )
    for table in TENANT_TABLES:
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
        GRANT DELETE ON identity_observations TO app_rw;
        GRANT SELECT ON calendar_events, identity_observations TO eval_ro;
        CREATE POLICY calendar_events_eval ON calendar_events FOR SELECT TO eval_ro
          USING (EXISTS (SELECT 1 FROM users u WHERE u.id = calendar_events.user_id
                         AND u.data_class = 'synthetic'));
        CREATE POLICY identity_observations_eval ON identity_observations FOR SELECT TO eval_ro
          USING (EXISTS (SELECT 1 FROM users u WHERE u.id = identity_observations.user_id
                         AND u.data_class = 'synthetic'));

        CREATE FUNCTION calendar_event_eligible(p_event_id uuid, p_purpose text) RETURNS boolean
        LANGUAGE sql STABLE
        AS $$
          SELECT COALESCE((
            SELECT i.status = 'active' AND source_eligible(e.source_id, p_purpose)
            FROM calendar_events e
            JOIN source_items i ON i.id = e.source_item_id
            WHERE e.id = p_event_id), false)
        $$;
        GRANT EXECUTE ON FUNCTION calendar_event_eligible(uuid, text) TO app_rw;

        -- Claims due polls and reconciliations across users. Only connected, unblocked sources
        -- of connected accounts are returned; the schedule is advanced in the same statement.
        CREATE FUNCTION claim_due_syncs(p_now timestamptz, p_poll interval, p_reconcile interval,
                                        p_limit integer)
        RETURNS TABLE (user_id uuid, source_id uuid, kind text)
        LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp
        AS $$
          WITH due AS (
            SELECT s.source_id, s.user_id, (s.next_reconcile_at <= p_now) AS reconcile
            FROM sync_schedule s
            JOIN sources src ON src.id = s.source_id
            JOIN connected_accounts a ON a.id = src.connected_account_id
            WHERE s.next_poll_at <= p_now
              AND src.connection_status = 'connected'
              AND src.retrieval_blocked_reason <> 'permission_lost'
              AND a.status = 'connected'
            ORDER BY s.next_poll_at
            LIMIT p_limit
            FOR UPDATE OF s SKIP LOCKED
          )
          UPDATE sync_schedule t
             SET next_poll_at = p_now + p_poll,
                 next_reconcile_at = CASE WHEN due.reconcile THEN p_now + p_reconcile
                                          ELSE t.next_reconcile_at END,
                 last_claimed_at = p_now
            FROM due
           WHERE t.source_id = due.source_id
          RETURNING t.user_id, t.source_id,
                    CASE WHEN due.reconcile THEN 'reconcile' ELSE 'poll' END
        $$;
        REVOKE ALL ON FUNCTION claim_due_syncs(timestamptz, interval, interval, integer) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION claim_due_syncs(timestamptz, interval, interval, integer)
          TO connector_rw;
        """
    )


def downgrade() -> None:
    raise NotImplementedError("forward-only migration: restore from backup instead")
