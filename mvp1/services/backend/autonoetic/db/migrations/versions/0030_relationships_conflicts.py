"""Relationships, conflict groups, correction undo and the upload authority tag (MVP2 2, C11–C13;
REQ-4.7-09, REQ-4.7-11, REQ-4.7-16, REQ-4.7-17, REQ-4.3-17, REQ-4.8-07).

Revision ID: 0030_relationships_conflicts
Revises: 0029_identity
Create Date: 2026-12-13

* ``relationships``: one row per **version** of a relationship between two of the user's
  entities (``supervised_by``, ``member_of``, ``works_on``). A relationship belongs to its
  subject, the one supervised (REQ-4.8-07: "Ali's supervisor" belongs to Ali), so
  ``owner_entity_id`` must equal ``subject_entity_id``. ``rel_status`` is current, former or
  possible; a change is a new version (``version_no`` n+1) and the old one keeps its row with
  ``superseded_by_version_id`` set. Append-only: the application role may update only
  ``superseded_by_version_id`` and ``is_latest`` (column privileges), and one latest version per
  relationship key (partial unique index). Each version links the fact and fact version it was
  projected from; entity IDs are kept as written (A20) and reads follow redirects.
* ``relationship_evidence``: the evidence a relationship version rests on (supports or
  contradicts), deleted with the evidence or the version.
* ``conflict_groups``: one row per episode in which a fact had competing values. ``status`` open
  (waiting for the user: a stable dispute, a correction challenged by authority, passive
  evidence against a material confirmed value, or a corroborated challenger) or resolved, with
  the selection reason code that decided it and the resolution class. The fact's versions keep
  every value; the group only records the decision. One open group per fact.
* ``fact_corrections``: every user correction with the state it replaced (the previous current
  version, group status and each superseded version's status), so the correction can be undone
  within 10 minutes by a compensating change (REQ-4.7-17). Append-only except ``undone_at``.
* ``source_items.authority_tag`` (authoritative / normal) with who set it and when: the user's
  tag on an upload (REQ-4.3-17, TC-4.3-07). The Drive tag stays on ``drive_files`` (0025).
* ``evidence (user_id, origin_fingerprint)`` index: independence grouping counts distinct
  origins of a version's supporting evidence (forwarded and quoted copies share one).

Risks checked: no existing column is re-keyed, dropped or tightened; ``source_items`` gains three
nullable columns (no rewrite) and one CHECK that every existing row satisfies (all NULL). Row-level
security on all four new tables follows every tenant table (``app_rw`` sees and writes its own
rows; ``eval_ro`` reads synthetic users only) and they are in the isolation suite. Every foreign
key carries ``user_id``, so a relationship, conflict or correction can't name another user's
entity, fact, version or evidence. Deleting a fact, an entity or evidence cascades to what was
derived from it (relationships, their evidence, conflict groups and corrections), so person and
document deletion leave no residue in the new tables.

Downgrade: forward-only. To undo, restore the pre-migration backup. Without these tables MVP 1
code reads facts exactly as before: relationships and conflict groups are derived from fact
versions, which this migration does not change.
"""

from alembic import op

revision = "0030_relationships_conflicts"
down_revision = "0029_identity"
branch_labels = None
depends_on = None

AUTHORITIES = (
    "'user_correction', 'user_explicit', 'authoritative_issuer', 'system_of_record', "
    "'direct_participant', 'informal_third_party', 'derived_inference', 'unknown'"
)
# table: privileges for the application role
TENANT_TABLES = {
    "relationships": "SELECT, INSERT, DELETE, UPDATE (superseded_by_version_id, is_latest)",
    "relationship_evidence": "SELECT, INSERT, DELETE",
    "conflict_groups": "SELECT, INSERT, UPDATE, DELETE",
    "fact_corrections": "SELECT, INSERT, DELETE, UPDATE (undone_at)",
}


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE source_items
          ADD COLUMN authority_tag text CHECK (authority_tag IN ('authoritative', 'normal')),
          ADD COLUMN authority_set_at timestamptz,
          ADD COLUMN authority_set_by text CHECK (authority_set_by IN ('user', 'system')),
          ADD CONSTRAINT source_items_authority_tag_set CHECK (
            (authority_tag IS NULL) = (authority_set_at IS NULL)
            AND (authority_tag IS NULL) = (authority_set_by IS NULL));

        CREATE INDEX evidence_origin_idx ON evidence (user_id, origin_fingerprint);
        """
    )
    op.execute(
        f"""
        CREATE TABLE relationships (
          id                       uuid PRIMARY KEY,
          user_id                  uuid NOT NULL,
          relationship_key         text NOT NULL CHECK (relationship_key ~ '^sha256:[0-9a-f]{{64}}$'),
          owner_entity_id          uuid NOT NULL,
          subject_entity_id        uuid NOT NULL,
          predicate                text NOT NULL CHECK (predicate IN (
                                     'supervised_by', 'member_of', 'works_on')),
          qualifier_key            text,
          object_entity_id         uuid NOT NULL,
          rel_status               text NOT NULL CHECK (rel_status IN ('current', 'former', 'possible')),
          valid_from               timestamptz,
          valid_until              timestamptz,
          version_no               integer NOT NULL CHECK (version_no >= 1),
          supersedes_version_id    uuid,
          superseded_by_version_id uuid,
          is_latest                boolean NOT NULL,
          fact_id                  uuid NOT NULL,
          fact_version_id          uuid,
          source_authority         text NOT NULL CHECK (source_authority IN ({AUTHORITIES})),
          selection_reason_code    text NOT NULL CHECK (length(selection_reason_code) BETWEEN 1 AND 64),
          created_by               text NOT NULL CHECK (created_by IN ('system', 'user')),
          created_at               timestamptz NOT NULL,
          CHECK (owner_entity_id = subject_entity_id),
          CHECK (subject_entity_id <> object_entity_id),
          CHECK (is_latest = (superseded_by_version_id IS NULL)),
          CHECK (valid_from IS NULL OR valid_until IS NULL OR valid_until >= valid_from),
          UNIQUE (id, user_id),
          UNIQUE (user_id, relationship_key, version_no),
          FOREIGN KEY (subject_entity_id, user_id) REFERENCES entities (id, user_id)
            ON DELETE CASCADE,
          FOREIGN KEY (object_entity_id, user_id) REFERENCES entities (id, user_id)
            ON DELETE CASCADE,
          FOREIGN KEY (fact_id, user_id) REFERENCES facts (id, user_id) ON DELETE CASCADE,
          FOREIGN KEY (fact_version_id, user_id) REFERENCES fact_versions (id, user_id)
            ON DELETE SET NULL (fact_version_id)
        );
        CREATE UNIQUE INDEX relationships_latest_idx ON relationships (user_id, relationship_key)
          WHERE is_latest;
        CREATE INDEX relationships_subject_idx ON relationships (user_id, subject_entity_id);
        CREATE INDEX relationships_object_idx ON relationships (user_id, object_entity_id);
        CREATE INDEX relationships_fact_idx ON relationships (fact_id);
        CREATE INDEX relationships_fact_version_idx ON relationships (fact_version_id);

        CREATE TABLE relationship_evidence (
          relationship_id uuid NOT NULL,
          evidence_id     uuid NOT NULL,
          user_id         uuid NOT NULL,
          role            text NOT NULL CHECK (role IN ('supports', 'contradicts')),
          PRIMARY KEY (relationship_id, evidence_id),
          FOREIGN KEY (relationship_id, user_id) REFERENCES relationships (id, user_id)
            ON DELETE CASCADE,
          FOREIGN KEY (evidence_id, user_id) REFERENCES evidence (id, user_id) ON DELETE CASCADE
        );
        CREATE INDEX relationship_evidence_evidence_idx ON relationship_evidence (evidence_id);

        CREATE TABLE conflict_groups (
          id                 uuid PRIMARY KEY,
          user_id            uuid NOT NULL,
          fact_id            uuid NOT NULL,
          kind               text NOT NULL CHECK (kind IN (
                               'value_conflict', 'correction_challenged', 'below_user_confirmed',
                               'corroborated_challenger')),
          status             text NOT NULL CHECK (status IN ('open', 'resolved')),
          needs_review       boolean NOT NULL,
          opened_reason      text NOT NULL CHECK (length(opened_reason) BETWEEN 1 AND 64),
          version_ids        uuid[] NOT NULL,
          selected_version_id uuid,
          resolution         text CHECK (resolution IN (
                               'authority', 'recency', 'corroboration', 'user_correction',
                               'evidence_changed', 'correction_undone')),
          resolved_reason    text CHECK (length(resolved_reason) BETWEEN 1 AND 64),
          opened_at          timestamptz NOT NULL,
          resolved_at        timestamptz,
          row_version        integer NOT NULL DEFAULT 1,
          CHECK ((status = 'resolved') = (resolved_at IS NOT NULL)),
          CHECK ((status = 'resolved') = (resolution IS NOT NULL)),
          CHECK (cardinality(version_ids) BETWEEN 1 AND 64),
          UNIQUE (id, user_id),
          FOREIGN KEY (fact_id, user_id) REFERENCES facts (id, user_id) ON DELETE CASCADE
        );
        CREATE UNIQUE INDEX conflict_groups_open_idx ON conflict_groups (fact_id)
          WHERE status = 'open';
        CREATE INDEX conflict_groups_user_idx ON conflict_groups (user_id, status, opened_at);
        CREATE INDEX conflict_groups_fact_idx ON conflict_groups (fact_id, opened_at);

        CREATE TABLE fact_corrections (
          id                          uuid PRIMARY KEY,
          user_id                     uuid NOT NULL,
          fact_id                     uuid NOT NULL,
          correction_version_id       uuid NOT NULL,
          previous_current_version_id uuid,
          previous_group_status       text NOT NULL CHECK (previous_group_status IN (
                                        'resolved', 'disputed', 'unresolved')),
          previous_states             jsonb NOT NULL,
          created_at                  timestamptz NOT NULL,
          undo_until                  timestamptz NOT NULL,
          undone_at                   timestamptz,
          CHECK (undo_until = created_at + interval '10 minutes'),
          CHECK (undone_at IS NULL OR (undone_at >= created_at AND undone_at <= undo_until)),
          CHECK (jsonb_typeof(previous_states) = 'array'),
          UNIQUE (id, user_id),
          UNIQUE (correction_version_id),
          FOREIGN KEY (fact_id, user_id) REFERENCES facts (id, user_id) ON DELETE CASCADE,
          FOREIGN KEY (correction_version_id, user_id) REFERENCES fact_versions (id, user_id)
            ON DELETE CASCADE
        );
        CREATE INDEX fact_corrections_fact_idx ON fact_corrections (fact_id, created_at);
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
    raise NotImplementedError("forward-only migration: restore the pre-migration backup instead")
