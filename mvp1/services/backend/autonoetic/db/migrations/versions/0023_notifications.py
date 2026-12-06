"""Suggestion stage records, notifications and snoozes (MVP 1 Phase 4, MC5).

Revision ID: 0023_notifications
Revises: 0022_fact_confirm_pin
Create Date: 2026-12-07

SRS REQ-4.15-17, REQ-4.16-01, REQ-4.16-05, REQ-4.16-11; SDS data model "need_predictions,
suggestion_candidates, timing_decisions" and "notifications, delivery_receipts, snoozes".

* Each stage of a suggestion pass has its own record, linked by IDs and to the pass's run:
  ``need_predictions`` (what was detected, its score inputs and the evidence it rests on),
  ``suggestion_candidates`` (its score and the first gate it failed, if any) and
  ``timing_decisions`` (``deliver_now`` or ``suppress`` with the reason, and the suggestion
  delivered). A need's evidence is IDs only; deleting a source item removes its references.
* ``notifications``: the in-app insight feed. A delivered suggestion becomes one unread item
  with a deterministic ID, so a retry never duplicates it; withdrawing the suggestion redacts
  the item. ``delivery_receipts`` record delivery and reading.
* ``snoozes``: hold back one item (a source item), a topic or a need type until a time; at
  the end the need is gated again like any other.
"""

from alembic import op

revision = "0023_notifications"
down_revision = "0022_fact_confirm_pin"
branch_labels = None
depends_on = None

NEED_TYPES = "'meeting_prep_due', 'deadline_at_risk', 'commitment_due'"
GATES = "'authorization', 'freshness', 'conflict', 'unresolved', 'duplicate', 'budget'"
# table: privileges for the application role
TENANT_TABLES = {
    "need_predictions": "SELECT, INSERT, UPDATE",
    "suggestion_candidates": "SELECT, INSERT",
    "timing_decisions": "SELECT, INSERT",
    "notifications": "SELECT, INSERT, UPDATE",
    "delivery_receipts": "SELECT, INSERT",
    "snoozes": "SELECT, INSERT, UPDATE, DELETE",
}


def upgrade() -> None:
    op.execute(
        f"""
        CREATE TABLE need_predictions (
          id          uuid PRIMARY KEY,
          user_id     uuid NOT NULL REFERENCES users (id) ON DELETE RESTRICT,
          run_id      uuid NOT NULL,
          need_type   text NOT NULL CHECK (need_type IN ({NEED_TYPES})),
          topic_key   text NOT NULL CHECK (length(topic_key) BETWEEN 1 AND 200),
          state_hash  text NOT NULL,
          components  jsonb NOT NULL,
          evidence    jsonb NOT NULL DEFAULT '[]'::jsonb,
          due_at      timestamptz NOT NULL,
          status      text NOT NULL CHECK (status IN ('detected', 'withdrawn')),
          created_at  timestamptz NOT NULL,
          UNIQUE (id, user_id),
          FOREIGN KEY (run_id, user_id) REFERENCES agent_runs (id, user_id)
        );
        CREATE INDEX need_predictions_run_idx ON need_predictions (run_id);
        CREATE INDEX need_predictions_evidence_idx ON need_predictions USING gin (evidence);

        CREATE TABLE suggestion_candidates (
          id          uuid PRIMARY KEY,
          user_id     uuid NOT NULL,
          run_id      uuid NOT NULL,
          need_id     uuid NOT NULL,
          score       real NOT NULL CHECK (score BETWEEN 0 AND 1),
          components  jsonb NOT NULL,
          gate        text CHECK (gate IN ({GATES})),
          status      text NOT NULL CHECK (status IN ('eligible', 'suppressed', 'below_threshold')),
          created_at  timestamptz NOT NULL,
          UNIQUE (id, user_id),
          CHECK ((status = 'suppressed') = (gate IS NOT NULL)),
          FOREIGN KEY (need_id, user_id) REFERENCES need_predictions (id, user_id),
          FOREIGN KEY (run_id, user_id) REFERENCES agent_runs (id, user_id)
        );
        CREATE INDEX suggestion_candidates_run_idx ON suggestion_candidates (run_id);

        CREATE TABLE timing_decisions (
          id            uuid PRIMARY KEY,
          user_id       uuid NOT NULL,
          run_id        uuid NOT NULL,
          candidate_id  uuid NOT NULL,
          decision      text NOT NULL CHECK (decision IN ('deliver_now', 'suppress')),
          reason        text NOT NULL CHECK (length(reason) BETWEEN 1 AND 64),
          suggestion_id uuid,
          decided_at    timestamptz NOT NULL,
          UNIQUE (id, user_id),
          CHECK ((decision = 'deliver_now') = (suggestion_id IS NOT NULL)),
          FOREIGN KEY (candidate_id, user_id) REFERENCES suggestion_candidates (id, user_id),
          FOREIGN KEY (run_id, user_id) REFERENCES agent_runs (id, user_id),
          FOREIGN KEY (suggestion_id, user_id) REFERENCES suggestions (id, user_id)
        );
        CREATE INDEX timing_decisions_run_idx ON timing_decisions (run_id);

        CREATE TABLE notifications (
          id            uuid PRIMARY KEY,
          user_id       uuid NOT NULL REFERENCES users (id) ON DELETE RESTRICT,
          kind          text NOT NULL CHECK (kind IN ('suggestion')),
          suggestion_id uuid,
          need_type     text NOT NULL CHECK (need_type IN ({NEED_TYPES})),
          topic_key     text NOT NULL CHECK (length(topic_key) BETWEEN 1 AND 200),
          title         text NOT NULL CHECK (length(title) BETWEEN 1 AND 300),
          body          text NOT NULL CHECK (length(body) BETWEEN 1 AND 1000),
          channel       text NOT NULL DEFAULT 'in_app' CHECK (channel IN ('in_app')),
          status        text NOT NULL CHECK (status IN ('unread', 'read', 'withdrawn')),
          created_at    timestamptz NOT NULL,
          read_at       timestamptz,
          withdrawn_at  timestamptz,
          UNIQUE (id, user_id),
          UNIQUE (suggestion_id),
          FOREIGN KEY (suggestion_id, user_id) REFERENCES suggestions (id, user_id)
        );
        CREATE INDEX notifications_feed_idx ON notifications (user_id, created_at DESC);

        CREATE TABLE delivery_receipts (
          id              uuid PRIMARY KEY,
          user_id         uuid NOT NULL,
          notification_id uuid NOT NULL,
          channel         text NOT NULL CHECK (channel IN ('in_app')),
          status          text NOT NULL CHECK (status IN ('delivered', 'read')),
          at              timestamptz NOT NULL,
          FOREIGN KEY (notification_id, user_id) REFERENCES notifications (id, user_id)
        );
        CREATE INDEX delivery_receipts_notification_idx ON delivery_receipts (notification_id);

        CREATE TABLE snoozes (
          id           uuid PRIMARY KEY,
          user_id      uuid NOT NULL REFERENCES users (id) ON DELETE RESTRICT,
          scope        text NOT NULL CHECK (scope IN ('item', 'topic', 'need_type')),
          target       text NOT NULL CHECK (length(target) BETWEEN 1 AND 200),
          until        timestamptz NOT NULL,
          created_at   timestamptz NOT NULL,
          cancelled_at timestamptz,
          CHECK (until > created_at)
        );
        CREATE INDEX snoozes_active_idx ON snoozes (user_id, scope, target, until);
        """
    )
    for table, privileges in TENANT_TABLES.items():
        op.execute(
            f"""
            ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;
            CREATE POLICY {table}_tenant ON {table} FOR ALL TO app_rw
              USING (user_id = app_user_id()) WITH CHECK (user_id = app_user_id());
            GRANT {privileges} ON {table} TO app_rw;
            CREATE POLICY {table}_eval ON {table} FOR SELECT TO eval_ro
              USING (EXISTS (SELECT 1 FROM users u WHERE u.id = {table}.user_id
                             AND u.data_class = 'synthetic'));
            GRANT SELECT ON {table} TO eval_ro;
            """
        )


def downgrade() -> None:
    raise NotImplementedError("forward-only migration: restore from backup instead")
