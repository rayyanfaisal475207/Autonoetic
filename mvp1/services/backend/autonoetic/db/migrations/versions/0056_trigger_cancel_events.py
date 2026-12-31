"""A cancellation made in SQL emits ``notification.cancelled`` too (MVP3 M3-13 follow-up).

Revision ID: 0056_trigger_cancel_events
Revises: 0053_briefing_commitments
Create Date: 2026-12-31

REQ-4.16-06. ``cancel_scheduled_notifications`` (0050) cancels the pending items whose subjects
changed. The STATE_CHANGED triggers call it when a goal's status changes, a task is completed,
an event is cancelled, a source is disconnected or a fact gets a new version, and
``notifications.schedule.cancel_for_subjects`` calls it when an item is deleted. Until now it
wrote a ``cancelled`` receipt only. Every cancellation made in Python
(``notifications.schedule.cancel``) also writes a ``notification.cancelled`` outbox event, so
consumers missed these. Team decision 2026-12-31: emit the event here too.

The event is written in the same statement that cancels the item, so it:

* sits in the outbox in write order: after the item's ``notification.scheduled`` and in the
  same transaction as the change that cancelled it;
* carries the item's ``row_version`` after the cancel as its ``aggregate_version``
  (``scheduled_notification`` aggregate), with the idempotency key the contracts derive from
  it (``notification.cancelled:{id}:{version}``);
* is written exactly once: the UPDATE returns only items it moved from ``pending`` to
  ``cancelled``, and a cancelled item is never pending again.

The payload is ``NotificationCancelledPayload``: ``notification_id``, ``suggestion_id``,
``channel``, ``reason_code`` (``STATE_CHANGED``, or the caller's reason), ``failed_gate`` null,
and ``subject_ids``: the item's subjects that changed, sorted, at most 50. ``schema_version`` is
``EVENT_SCHEMA_VERSION`` (1.1); a test checks the two agree. ``event_id`` is a UUIDv7 of the
cancellation time, as in Python. ``trace_id`` is null: no trace reaches the database.

The function's signature, owner, SECURITY DEFINER and grants are unchanged.

Number 0056: 0054 is held for M3-14 and 0055 for an identity bump. Revises whatever is main's
head at landing.

Forward-only: to undo, restore the pre-migration backup.
"""

from alembic import op

revision = "0056_trigger_cancel_events"
down_revision = "0053_briefing_commitments"
branch_labels = None
depends_on = None

EVENT_SCHEMA_VERSION = "1.1"


def upgrade() -> None:
    op.execute(
        f"""
        -- Pending items of one user whose subjects intersect ``p_subjects``: cancelled with
        -- ``p_reason`` (STATE_CHANGED, REQ-4.16-06), with a ``cancelled`` receipt and a
        -- ``notification.cancelled`` outbox event each.
        CREATE OR REPLACE FUNCTION cancel_scheduled_notifications(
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
            RETURNING s.notification_id, s.suggestion_id, s.channel, s.row_version,
                      s.cancel_reason, s.subject_ids
          ), receipts AS (
            INSERT INTO delivery_receipts (id, user_id, notification_id, channel, status, at)
            SELECT gen_random_uuid(), p_user, d.notification_id, d.channel, 'cancelled', p_at
            FROM done d
            ON CONFLICT (notification_id, channel, status) DO NOTHING
          ), events AS (
            INSERT INTO outbox_events (
              event_id, user_id, aggregate_type, aggregate_id, aggregate_version, event_type,
              schema_version, payload, trace_id, idempotency_key, occurred_at, created_at)
            SELECT
              -- UUIDv7: the cancellation time in milliseconds, then random bits.
              encode(
                set_bit(set_bit(
                  overlay(uuid_send(gen_random_uuid())
                          placing substring(int8send(floor(extract(epoch FROM p_at) * 1000)::bigint)
                                            FROM 3)
                          FROM 1 FOR 6),
                  52, 1), 53, 1),
                'hex')::uuid,
              p_user, 'scheduled_notification', d.notification_id, d.row_version,
              'notification.cancelled', '{EVENT_SCHEMA_VERSION}',
              jsonb_build_object(
                'notification_id', d.notification_id,
                'suggestion_id', d.suggestion_id,
                'channel', d.channel,
                'reason_code', d.cancel_reason,
                'failed_gate', NULL,
                'subject_ids', to_jsonb(ARRAY(
                  SELECT x FROM (
                    SELECT unnest(d.subject_ids) INTERSECT SELECT unnest(p_subjects)
                  ) AS hit(x)
                  ORDER BY x::text LIMIT 50))),
              NULL,
              'notification.cancelled:' || d.notification_id || ':' || d.row_version,
              p_at, p_at
            FROM done d
          )
          SELECT count(*) INTO n FROM done;
          RETURN n;
        END $$;
        """
    )


def downgrade() -> None:
    raise NotImplementedError("forward-only migration: restore from backup instead")
