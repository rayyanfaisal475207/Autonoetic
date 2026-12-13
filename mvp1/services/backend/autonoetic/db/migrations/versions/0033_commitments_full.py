"""Commitments with owners, precision and evidence, and conflict-card resolutions (MVP2 7;
REQ-4.12-08, REQ-4.19-04, REQ-4.19-05, REQ-4.11-07, REQ-4.19-03).

Revision ID: 0033_commitments_full
Revises: 0034_agent_runs
Create Date: 2026-12-13

NOTE: the revision IDs were reserved per module (REMAINING_WORK_PLAN §7: 0032 R5, 0033 R7,
0034 R8a), and 0034 merged first, so this revision follows it. R5's 0032 re-points onto whichever
revision is highest when it merges.

``commitments`` (0009) already has the owner and counterparty entities, the due precision and
``commitment_evidence``. This adds what MVP2 7 needs to keep an owner from being assigned
silently and to track commitments other people owe:

* ``uncertain``: the owner is not known well enough (no owner, or ``owner_confidence`` below the
  world-state threshold) and the user has not confirmed one. An ownerless commitment is always
  uncertain (a CHECK), as ``MeetingBrief`` v1 requires. Rows MVP 1 wrote with status
  ``uncertain`` (no owner) become ``open`` and ``uncertain``; new code never writes that status.
* ``responsibility``: the user's own view, ``mine``, ``awaiting_others`` (a third party owns it;
  tracked without contacting anyone, REQ-4.19-05) or ``not_mine``; NULL until the user says.
* ``owner_confirmed_at`` / ``due_confirmed_at``: when the user confirmed the owner or the due
  date (the confirmation point). A confirmed owner is never NULL (a CHECK).
* ``status_set_by`` (``extraction`` or ``user``) and ``status_changed_at``: a status the user set
  is never changed back by later evidence.
* ``commitment_evidence.role``: ``supports`` (states the commitment) or ``status_update``
  (reports it done or called off).
* ``conflict_resolutions``: the user's answer on a conflict card (REQ-4.11-07): keep, choose
  other or mark both wrong, the version chosen, and the correction it became (the
  ``user_correction`` version and its ``fact_corrections`` row). Append-only. The fact's
  versions and the conflict group keep the history; this row records which card was answered
  and how.

Risks checked: no column is dropped or re-keyed. The five new ``commitments`` columns are
nullable or have a constant default (metadata-only in PostgreSQL 11+); the one UPDATE touches
only MVP 1's ownerless rows. The new CHECKs hold for every existing row after that UPDATE
(ownerless rows are uncertain; no confirmed owner exists yet). Identity merges keep rewriting
nothing (A20) and person deletion deletes the commitments that name the person, so the owner
CHECK can't be broken by either. ``conflict_resolutions`` has RLS like every tenant table
(``app_rw`` its own rows; ``eval_ro`` synthetic users only) and is in the isolation suite; every
foreign key carries ``user_id`` and cascades from the fact, the group and the versions, so
deleting a fact or a person leaves no residue.

Downgrade: forward-only. To undo, restore the pre-migration backup. Without the new columns MVP 1
code reads commitments as before.
"""

from alembic import op

revision = "0033_commitments_full"
down_revision = "0034_agent_runs"
branch_labels = None
depends_on = None

# table: privileges for the application role (append-only)
TENANT_TABLES = {"conflict_resolutions": "SELECT, INSERT, DELETE"}


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE commitments
          ADD COLUMN uncertain boolean NOT NULL DEFAULT false,
          ADD COLUMN responsibility text
            CHECK (responsibility IN ('mine', 'awaiting_others', 'not_mine')),
          ADD COLUMN owner_confirmed_at timestamptz,
          ADD COLUMN due_confirmed_at timestamptz,
          ADD COLUMN status_set_by text NOT NULL DEFAULT 'extraction'
            CHECK (status_set_by IN ('extraction', 'user')),
          ADD COLUMN status_changed_at timestamptz;

        UPDATE commitments SET uncertain = true, status = 'open'
          WHERE status = 'uncertain' OR owner_entity_id IS NULL;

        ALTER TABLE commitments
          ADD CONSTRAINT commitments_owner_or_uncertain
            CHECK (owner_entity_id IS NOT NULL OR uncertain),
          ADD CONSTRAINT commitments_status_uncertain
            CHECK (status <> 'uncertain' OR uncertain),
          ADD CONSTRAINT commitments_confirmed_owner
            CHECK (owner_confirmed_at IS NULL OR (owner_entity_id IS NOT NULL AND NOT uncertain));

        ALTER TABLE commitment_evidence
          ADD COLUMN role text NOT NULL DEFAULT 'supports'
            CHECK (role IN ('supports', 'status_update'));

        CREATE TABLE conflict_resolutions (
          id                    uuid PRIMARY KEY,
          user_id               uuid NOT NULL,
          group_id              uuid NOT NULL,
          fact_id               uuid NOT NULL,
          choice                text NOT NULL CHECK (choice IN ('keep', 'choose', 'both_wrong')),
          chosen_version_id     uuid,
          correction_version_id uuid NOT NULL,
          correction_id         uuid NOT NULL,
          note                  text CHECK (length(note) <= 300),
          created_at            timestamptz NOT NULL,
          CHECK ((choice = 'both_wrong') = (chosen_version_id IS NULL)),
          UNIQUE (id, user_id),
          FOREIGN KEY (group_id, user_id) REFERENCES conflict_groups (id, user_id)
            ON DELETE CASCADE,
          FOREIGN KEY (fact_id, user_id) REFERENCES facts (id, user_id) ON DELETE CASCADE,
          FOREIGN KEY (chosen_version_id, user_id) REFERENCES fact_versions (id, user_id)
            ON DELETE CASCADE,
          FOREIGN KEY (correction_version_id, user_id) REFERENCES fact_versions (id, user_id)
            ON DELETE CASCADE,
          FOREIGN KEY (correction_id, user_id) REFERENCES fact_corrections (id, user_id)
            ON DELETE CASCADE
        );
        CREATE INDEX conflict_resolutions_group_idx ON conflict_resolutions (group_id, created_at);
        CREATE INDEX conflict_resolutions_fact_idx ON conflict_resolutions (fact_id);
        CREATE INDEX conflict_resolutions_user_idx ON conflict_resolutions (user_id);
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
