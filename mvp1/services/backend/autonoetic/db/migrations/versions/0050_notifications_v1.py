"""Notification service v1: the durable schedule, receipts and STATE_CHANGED (MVP3 M3-13).

Revision ID: 0050_notifications_v1
Revises: 0049_goal_drift
Create Date: 2026-12-30

REQ-4.16-04, -06, -07, -08; OTH-08; REQ-4.15-12. The revision number is provisional: M3-04
(0048) and M3-09 (0049) run at the same time, and this file is renumbered onto whichever lands
last.

* ``scheduled_notifications``: the ``NotificationSchedule`` contract (contracts 1.7.0), one
  row per scheduled delivery. PostgreSQL is its only home (OTH-08): Redis carries at most the
  copy of the delivery job's request. ``notification_id`` is derived from the suggestion, the
  channel and the scheduled time (``notification_id_for``, REQ-4.16-08); ``suggestion_id`` is
  the ID the suggestion is given when it is delivered, chosen when the item is first
  scheduled, so a retried delivery can only ever make that one suggestion and that one feed
  item. At most one item is pending per topic and channel; rescheduling cancels the old one
  (``RESCHEDULED``) and keeps the suggestion ID. ``subject_ids`` are the goals, milestones,
  tasks, calendar events, facts, source items and sources the item rests on, so a change to
  any of them finds it.
* **STATE_CHANGED** (REQ-4.16-06): triggers cancel the pending items whose subjects changed, in
  the same transaction as the change, whichever code path made it: a goal's status changes, a
  task is completed, an event is cancelled, a source is disconnected, a fact gets a new
  version. ``cancel_scheduled_notifications`` is SECURITY DEFINER and touches only the rows of
  the user whose row changed.
* ``notifications`` (the feed): ``interrupt`` (it was delivered as an interruption, not a quiet
  feed item), ``scheduled_for`` (the time its ID was derived from), ``delivered_at`` (its
  client first received it: listed or streamed), ``archived_at`` (14 days old, REQ-4.16-07) and
  ``reason_codes``.
* ``delivery_receipts``: the statuses of REQ-4.16-07 (queued, sent, delivered, opened, acted,
  failed, cancelled, unknown; MVP 1's ``read`` stays for the rows it wrote), at most one per
  notification, channel and status. A receipt may name a scheduled item that never reached
  the feed (queued, cancelled), so its foreign key to ``notifications`` is dropped; the
  notification ID is shared by the schedule row and the feed item.

Deletion: both tables are user-scoped (RLS, ``ON DELETE RESTRICT`` from ``users`` like the
other suggestion tables); deleting a source item cancels the pending items that cite it and
removes it from ``subject_ids`` (``suggestions.service.withdraw_item``).

Downgrade: forward-only.
"""

from alembic import op

revision = "0050_notifications_v1"
down_revision = "0049_goal_drift"
branch_labels = None
depends_on = None

GATES = (
    "'AUTH', 'FRESH', 'CONFLICT', 'UNRESOLVED', 'NOT_DUPLICATE', 'NOT_BLOCKED', 'BUDGET',"
    " 'REVALIDATE_AT_DELIVERY'"
)
RECEIPTS = (
    "'queued', 'sent', 'delivered', 'opened', 'acted', 'failed', 'cancelled', 'unknown', 'read'"
)


def upgrade() -> None:
    op.execute(
        f"""
        CREATE TABLE scheduled_notifications (
          notification_id    uuid PRIMARY KEY,
          user_id            uuid NOT NULL REFERENCES users (id) ON DELETE RESTRICT,
          suggestion_id      uuid NOT NULL,
          timing_decision_id uuid NOT NULL,
          channel            text NOT NULL CHECK (channel IN ('in_app', 'email')),
          scheduled_for      timestamptz NOT NULL,
          status             text NOT NULL
                             CHECK (status IN ('pending', 'sent', 'cancelled', 'failed')),
          cancel_reason      text CHECK (cancel_reason ~ '^[A-Z][A-Z0-9_]{{0,63}}$'),
          failed_gate        text CHECK (failed_gate IN ({GATES})),
          topic_key          text NOT NULL CHECK (length(topic_key) BETWEEN 1 AND 200),
          need_type          text NOT NULL CHECK (length(need_type) BETWEEN 1 AND 64),
          state_hash         text NOT NULL,
          interrupt          boolean NOT NULL,
          critical           boolean NOT NULL DEFAULT false,
          latest_useful_at   timestamptz,
          subject_ids        uuid[] NOT NULL DEFAULT '{{}}',
          attempts           integer NOT NULL DEFAULT 0 CHECK (attempts >= 0),
          row_version        integer NOT NULL DEFAULT 1 CHECK (row_version >= 1),
          config_version     text NOT NULL CHECK (length(config_version) BETWEEN 1 AND 64),
          created_at         timestamptz NOT NULL,
          updated_at         timestamptz NOT NULL,
          sent_at            timestamptz,
          cancelled_at       timestamptz,
          UNIQUE (notification_id, user_id),
          FOREIGN KEY (timing_decision_id, user_id) REFERENCES timing_decisions (id, user_id),
          CHECK ((status = 'cancelled') = (cancel_reason IS NOT NULL)),
          CHECK ((status = 'cancelled') = (cancelled_at IS NOT NULL)),
          CHECK (failed_gate IS NULL OR status = 'cancelled'),
          CHECK ((status = 'sent') = (sent_at IS NOT NULL))
        );
        CREATE UNIQUE INDEX scheduled_notifications_one_pending
          ON scheduled_notifications (user_id, topic_key, channel) WHERE status = 'pending';
        CREATE INDEX scheduled_notifications_due_idx
          ON scheduled_notifications (user_id, scheduled_for) WHERE status = 'pending';
        CREATE INDEX scheduled_notifications_subjects_idx
          ON scheduled_notifications USING gin (subject_ids) WHERE status = 'pending';
        CREATE INDEX scheduled_notifications_suggestion_idx
          ON scheduled_notifications (suggestion_id);

        ALTER TABLE scheduled_notifications ENABLE ROW LEVEL SECURITY;
        CREATE POLICY scheduled_notifications_tenant ON scheduled_notifications FOR ALL TO app_rw
          USING (user_id = app_user_id()) WITH CHECK (user_id = app_user_id());
        GRANT SELECT, INSERT, UPDATE ON scheduled_notifications TO app_rw;
        CREATE POLICY scheduled_notifications_eval ON scheduled_notifications FOR SELECT
          TO eval_ro
          USING (EXISTS (SELECT 1 FROM users u WHERE u.id = scheduled_notifications.user_id
                         AND u.data_class = 'synthetic'));
        GRANT SELECT ON scheduled_notifications TO eval_ro;

        ALTER TABLE notifications
          ADD COLUMN interrupt     boolean NOT NULL DEFAULT false,
          ADD COLUMN scheduled_for timestamptz,
          ADD COLUMN delivered_at  timestamptz,
          ADD COLUMN archived_at   timestamptz,
          ADD COLUMN reason_codes  text[] NOT NULL DEFAULT '{{}}';
        CREATE INDEX notifications_archive_idx ON notifications (user_id, created_at)
          WHERE archived_at IS NULL;

        DO $$
        DECLARE
          fk text;
        BEGIN
          SELECT c.conname INTO fk FROM pg_constraint c
          WHERE c.conrelid = 'delivery_receipts'::regclass AND c.contype = 'f'
            AND c.confrelid = 'notifications'::regclass;
          IF fk IS NOT NULL THEN
            EXECUTE format('ALTER TABLE delivery_receipts DROP CONSTRAINT %I', fk);
          END IF;
        END $$;
        ALTER TABLE delivery_receipts DROP CONSTRAINT delivery_receipts_status_check;
        ALTER TABLE delivery_receipts ADD CONSTRAINT delivery_receipts_status_check
          CHECK (status IN ({RECEIPTS}));
        ALTER TABLE delivery_receipts DROP CONSTRAINT delivery_receipts_channel_check;
        ALTER TABLE delivery_receipts ADD CONSTRAINT delivery_receipts_channel_check
          CHECK (channel IN ('in_app', 'email'));
        CREATE UNIQUE INDEX delivery_receipts_once
          ON delivery_receipts (notification_id, channel, status);
        CREATE INDEX delivery_receipts_user_status_idx ON delivery_receipts (user_id, status, at);
        """
    )
    op.execute(
        """
        -- Pending items of one user whose subjects intersect ``p_subjects``: cancelled with
        -- ``p_reason`` (STATE_CHANGED, REQ-4.16-06) and a ``cancelled`` receipt each.
        CREATE FUNCTION cancel_scheduled_notifications(
          p_user uuid, p_subjects uuid[], p_at timestamptz, p_reason text)
        RETURNS integer
        LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp
        AS $$
        DECLARE
          n integer;
        BEGIN
          WITH done AS (
            UPDATE scheduled_notifications s
            SET status = 'cancelled', cancel_reason = p_reason, cancelled_at = p_at,
                updated_at = p_at, row_version = s.row_version + 1
            WHERE s.user_id = p_user AND s.status = 'pending' AND s.subject_ids && p_subjects
            RETURNING s.notification_id, s.channel
          ), receipts AS (
            INSERT INTO delivery_receipts (id, user_id, notification_id, channel, status, at)
            SELECT gen_random_uuid(), p_user, d.notification_id, d.channel, 'cancelled', p_at
            FROM done d
            ON CONFLICT (notification_id, channel, status) DO NOTHING
          )
          SELECT count(*) INTO n FROM done;
          RETURN n;
        END $$;
        REVOKE ALL ON FUNCTION cancel_scheduled_notifications(uuid, uuid[], timestamptz, text)
          FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION
          cancel_scheduled_notifications(uuid, uuid[], timestamptz, text) TO app_rw;

        CREATE FUNCTION notifications_state_changed() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp
        AS $$
        DECLARE
          subjects uuid[];
          at timestamptz;
        BEGIN
          IF TG_TABLE_NAME = 'goals' THEN
            subjects := ARRAY[NEW.id];
            at := NEW.updated_at;
          ELSIF TG_TABLE_NAME = 'tasks' THEN
            subjects := ARRAY[NEW.id];
            at := NEW.updated_at;
          ELSIF TG_TABLE_NAME = 'calendar_events' THEN
            subjects := ARRAY[NEW.id, NEW.source_item_id];
            at := NEW.updated_at;
          ELSIF TG_TABLE_NAME = 'sources' THEN
            subjects := ARRAY[NEW.id];
            at := coalesce(NEW.collection_stopped_at, now());
          ELSIF TG_TABLE_NAME = 'fact_versions' THEN
            subjects := ARRAY[NEW.fact_id];
            at := NEW.created_at;
          ELSE
            RETURN NEW;
          END IF;
          PERFORM cancel_scheduled_notifications(
            NEW.user_id, subjects, coalesce(at, now()), 'STATE_CHANGED');
          RETURN NEW;
        END $$;
        REVOKE ALL ON FUNCTION notifications_state_changed() FROM PUBLIC;

        -- A goal's status changes (REQ-4.13-02: only the user or verified provider state).
        CREATE TRIGGER goals_cancel_notifications
          AFTER UPDATE OF status ON goals FOR EACH ROW
          WHEN (OLD.status IS DISTINCT FROM NEW.status)
          EXECUTE FUNCTION notifications_state_changed();
        -- A task is completed.
        CREATE TRIGGER tasks_cancel_notifications
          AFTER UPDATE OF status ON tasks FOR EACH ROW
          WHEN (NEW.status = 'done' AND OLD.status IS DISTINCT FROM 'done')
          EXECUTE FUNCTION notifications_state_changed();
        -- A calendar event is cancelled.
        CREATE TRIGGER calendar_events_cancel_notifications
          AFTER UPDATE OF status ON calendar_events FOR EACH ROW
          WHEN (NEW.status = 'cancelled' AND OLD.status IS DISTINCT FROM 'cancelled')
          EXECUTE FUNCTION notifications_state_changed();
        -- A source is disconnected (its data may stay usable: REQ-4.15-12 keeps it eligible,
        -- but what was scheduled from it is cancelled, REQ-4.16-06).
        CREATE TRIGGER sources_cancel_notifications
          AFTER UPDATE OF connection_status ON sources FOR EACH ROW
          WHEN (NEW.connection_status = 'disconnected'
                AND OLD.connection_status IS DISTINCT FROM 'disconnected')
          EXECUTE FUNCTION notifications_state_changed();
        -- A fact gets a new version.
        CREATE TRIGGER fact_versions_cancel_notifications
          AFTER INSERT ON fact_versions FOR EACH ROW
          EXECUTE FUNCTION notifications_state_changed();
        """
    )


def downgrade() -> None:
    raise NotImplementedError("forward-only migration: restore from backup instead")
