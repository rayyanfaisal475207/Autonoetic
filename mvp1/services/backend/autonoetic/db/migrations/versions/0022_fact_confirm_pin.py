"""Confirm and pin a memory (MVP 1 Phase 4, MC4).

Revision ID: 0022_fact_confirm_pin
Revises: 0021_chat_controls
Create Date: 2026-12-07

SRS REQ-4.11-04, REQ-4.11-08.

* ``facts.pinned_at``: the user pinned this memory (NULL when not pinned). A pin is a
  retention choice: it never changes what is current or eligible.
* A pinned fact's versions stay ``durable``: a version inserted for a pinned fact with any other
  retention tier is refused. Fact versions are append-only, so their tier cannot be lowered
  later either (0009).
* ``feedback_events.feedback_type`` accepts ``confirm``: confirming a memory is recorded as
  typed feedback.

Confirmation itself needs no schema: it appends a ``user_confirmed`` version through the world
state service, which already ranks user-confirmed versions above passive evidence.
"""

from alembic import op

revision = "0022_fact_confirm_pin"
down_revision = "0021_chat_controls"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE facts ADD COLUMN pinned_at timestamptz;

        CREATE FUNCTION fact_versions_pinned_durable() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
          IF NEW.retention_tier <> 'durable' AND EXISTS (
               SELECT 1 FROM facts f WHERE f.id = NEW.fact_id AND f.pinned_at IS NOT NULL) THEN
            RAISE EXCEPTION 'a pinned fact keeps durable versions'
              USING ERRCODE = 'check_violation';
          END IF;
          RETURN NEW;
        END $$;
        CREATE TRIGGER fact_versions_pinned_durable BEFORE INSERT ON fact_versions
          FOR EACH ROW EXECUTE FUNCTION fact_versions_pinned_durable();

        ALTER TABLE feedback_events DROP CONSTRAINT feedback_events_feedback_type_check;
        ALTER TABLE feedback_events ADD CONSTRAINT feedback_events_feedback_type_check
          CHECK (feedback_type IN (
            'correct', 'delete', 'confirm', 'relevant', 'not_relevant', 'convincing',
            'partial', 'not_convincing', 'accept', 'snooze', 'dismiss'));
        """
    )


def downgrade() -> None:
    raise NotImplementedError("forward-only migration: restore from backup instead")
