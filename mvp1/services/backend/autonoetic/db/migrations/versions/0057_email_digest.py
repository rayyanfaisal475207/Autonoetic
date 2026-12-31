"""The optional email digest's switch and send state (MVP3 M3-14; REQ-4.16-09, SAFE-06).

Revision ID: 0057_email_digest
Revises: 0056_trigger_cancel_events
Create Date: 2026-12-31

* ``digest_settings``: one row per user who has used the switch. ``enabled`` is off until the
  user turns it on (REQ-4.16-09: optional, user-controlled); ``enabled_at`` bounds the digest to
  items written after it was last turned on. ``last_digest_date`` (the user's local date),
  ``last_status`` (``sending``, ``sent`` or ``failed``), ``last_sent_at`` and ``last_error`` (a
  code, never a message) record the latest send: the date is claimed with a conditional update
  before the mail leaves, so a retried job sends a day's digest at most once.

The table holds no address and no content: the recipient is read from ``users.email`` at send
time, and the items sent are recorded as ``email`` receipts on their notifications
(``delivery_receipts``, which accepts that channel since 0050). Deleting a source item removes
nothing here.

RLS like every tenant table (``app_rw`` its own rows, ``eval_ro`` synthetic users only); the
table is in the isolation suite.

Downgrade: forward-only. Dropping the table turns every digest off.
"""

from alembic import op

revision = "0057_email_digest"
down_revision = "0056_trigger_cancel_events"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE digest_settings (
          user_id           uuid PRIMARY KEY REFERENCES users (id) ON DELETE RESTRICT,
          enabled           boolean NOT NULL DEFAULT false,
          enabled_at        timestamptz,
          last_digest_date  date,
          last_status       text CHECK (last_status IN ('sending', 'sent', 'failed')),
          last_sent_at      timestamptz,
          last_error        text CHECK (char_length(last_error) <= 64),
          updated_at        timestamptz NOT NULL,
          row_version       integer NOT NULL DEFAULT 1,
          CHECK (NOT enabled OR enabled_at IS NOT NULL),
          CHECK ((last_digest_date IS NULL) = (last_status IS NULL))
        );
        ALTER TABLE digest_settings ENABLE ROW LEVEL SECURITY;
        CREATE POLICY digest_settings_tenant ON digest_settings FOR ALL TO app_rw
          USING (user_id = app_user_id()) WITH CHECK (user_id = app_user_id());
        GRANT SELECT, INSERT, UPDATE, DELETE ON digest_settings TO app_rw;
        CREATE POLICY digest_settings_eval ON digest_settings FOR SELECT TO eval_ro
          USING (EXISTS (SELECT 1 FROM users u WHERE u.id = digest_settings.user_id
                         AND u.data_class = 'synthetic'));
        GRANT SELECT ON digest_settings TO eval_ro;
        """
    )


def downgrade() -> None:
    raise NotImplementedError("forward-only; restore the pre-migration backup")
