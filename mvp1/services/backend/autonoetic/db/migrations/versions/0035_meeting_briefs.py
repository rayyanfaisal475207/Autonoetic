"""Meeting briefs, their items and evidence, and brief feedback (MVP2 8, C18).

Revision ID: 0035_meeting_briefs
Revises: 0033_commitments_full
Create Date: 2026-12-13

SRS REQ-4.12-01 to REQ-4.12-17, REQ-4.7-16; Test Plan TC-4.12-01 to TC-4.12-06, TC-4.7-07.

A brief (``MeetingBrief`` v1, contracts 1.5.0) is built by a typed pipeline (ADR 005) and stored
in four tenant tables:

* ``meeting_briefs``: one brief for a calendar event, a project or both. ``status`` is
  ``generated``, ``viewed`` or ``outdated`` (REQ-4.12-17); ``outdated_at`` is set exactly when
  it is outdated, with a reason code (``changed`` for a correction or undo, ``new_version`` for
  the change trigger, ``evidence_unavailable`` for a source that can no longer be used,
  ``evidence_deleted``, ``regenerated``) and ``replaced_by`` naming the brief that replaced it.
  At most one live (not outdated) brief per event, and per project-only brief (partial unique
  indexes), so a regeneration always retires the previous brief first. ``generation_mode`` is
  how its content was produced (``model``, ``structured_only``, ``template``, ``minimal``);
  ``trigger`` why it was made (``user`` "Prepare me", ``background`` the hourly check,
  ``change`` the change trigger, ``regenerate``). ``deliver_at`` is the fixed delivery time of a
  background brief (event start minus two hours, A19). ``agent_run_id`` is the run record
  (``agent_runs``, workflow ``meeting_brief``; the same table and limits as the agents, with no
  role) and ``config_version`` the configuration it ran with. ``slot_status``,
  ``missing_access`` and ``confidence`` hold codes, numbers and the source labels the user
  picked (a Gmail label name), never document text.
* ``brief_items``: one row per item, by section and position. ``payload`` is the item exactly
  as ``MeetingBrief`` v1 serves it (its text came from the user's own sources). A participant
  item names its person (``entity_id``) and a commitment item its commitment, so deleting the
  person or the commitment deletes the item with it.
* ``brief_item_evidence``: every evidence ID an item cites, with its kind (``chunk``,
  ``fact_version`` or ``calendar_event``, the kinds ``retrieval_eligible`` checks), the source
  item it came from and whether it is cited as an earlier value (``history``: the before side
  of a change, a disputed value). The world state looks briefs up here when a fact changes
  (REQ-4.7-16), and deletion when a source item is deleted.
* ``brief_feedback``: section usefulness 1 to 5, citation relevance, convincing, and "Something
  missing?" (REQ-4.12-16). Append-only: the latest answer per section or citation counts.

Every item cites at least one evidence ID except a question whose reason is
``missing_evidence`` (REQ-4.12-11): the schema validator enforces it before a brief is stored,
and a deferred constraint trigger checks it again when the transaction commits.

``agent_runs.workflow`` accepts ``meeting_brief``, keeping every value 0034 allows.

Risks checked: no existing column is dropped or re-keyed; the only change to an existing table
is the widened ``agent_runs_workflow_check``, which every existing row satisfies (a short
ACCESS EXCLUSIVE lock to re-validate it). The new tables have RLS like every tenant table
(``app_rw`` its own rows; ``eval_ro`` synthetic users only) and are in the isolation suite.
Every foreign key carries ``user_id``, so nothing can point at another user's row. Deleting the
calendar event, the project, a participant or a commitment cascades to what was built on it;
deleting a run leaves the brief with no run (``SET NULL`` on that column only).

Downgrade: forward-only. To undo, restore the pre-migration backup. Without the new tables MVP 1
code is unchanged.
"""

from alembic import op

revision = "0035_meeting_briefs"
down_revision = "0033_commitments_full"
branch_labels = None
depends_on = None

# table: privileges for the application role
TENANT_TABLES = {
    "meeting_briefs": "SELECT, INSERT, UPDATE, DELETE",
    "brief_items": "SELECT, INSERT, DELETE",
    "brief_item_evidence": "SELECT, INSERT, DELETE",
    "brief_feedback": "SELECT, INSERT, DELETE",  # append-only
}
WORKFLOWS = (
    "'cross_source_qa', 'memory_extraction', 'suggestion', 'chat_turn', 'conflict_review', "
    "'planning', 'meeting_brief'"
)
SECTIONS = (
    "'meeting_purpose', 'participants', 'project_state', 'changes_since_last', 'commitments', "
    "'deadlines', 'documents_to_review', 'talking_points', 'questions', 'narrative'"
)


def upgrade() -> None:
    op.execute(
        f"""
        ALTER TABLE agent_runs DROP CONSTRAINT agent_runs_workflow_check;
        ALTER TABLE agent_runs ADD CONSTRAINT agent_runs_workflow_check
          CHECK (workflow IN ({WORKFLOWS}));

        CREATE TABLE meeting_briefs (
          id                uuid PRIMARY KEY,
          user_id           uuid NOT NULL,
          calendar_event_id uuid,
          project_entity_id uuid,
          status            text NOT NULL CHECK (status IN ('generated', 'viewed', 'outdated')),
          generation_mode   text NOT NULL
                            CHECK (generation_mode IN ('model', 'structured_only', 'template',
                                                       'minimal')),
          trigger           text NOT NULL
                            CHECK (trigger IN ('user', 'background', 'change', 'regenerate')),
          event_start_at    timestamptz,
          window_start      timestamptz NOT NULL,
          generated_at      timestamptz NOT NULL,
          viewed_at         timestamptz,
          outdated_at       timestamptz,
          outdated_reason   text CHECK (outdated_reason ~ '^[a-z][a-z_]{{0,63}}$'),
          replaced_by       uuid,
          deliver_at        timestamptz,
          agent_run_id      uuid,
          config_version    text NOT NULL CHECK (length(config_version) BETWEEN 1 AND 64),
          slot_status       jsonb NOT NULL DEFAULT '{{}}'::jsonb,
          missing_access    jsonb NOT NULL DEFAULT '[]'::jsonb,
          confidence        jsonb NOT NULL,
          row_version       integer NOT NULL DEFAULT 1,
          CHECK (calendar_event_id IS NOT NULL OR project_entity_id IS NOT NULL),
          CHECK ((status = 'outdated') = (outdated_at IS NOT NULL)),
          CHECK ((outdated_at IS NULL) = (outdated_reason IS NULL)),
          CHECK (outdated_at IS NULL OR outdated_at >= generated_at),
          CHECK (status <> 'viewed' OR viewed_at IS NOT NULL),
          CHECK (replaced_by IS NULL OR status = 'outdated'),
          UNIQUE (id, user_id),
          FOREIGN KEY (calendar_event_id, user_id) REFERENCES calendar_events (id, user_id)
            ON DELETE CASCADE,
          FOREIGN KEY (project_entity_id, user_id) REFERENCES entities (id, user_id)
            ON DELETE CASCADE,
          FOREIGN KEY (agent_run_id, user_id) REFERENCES agent_runs (id, user_id)
            ON DELETE SET NULL (agent_run_id),
          FOREIGN KEY (replaced_by, user_id) REFERENCES meeting_briefs (id, user_id)
            ON DELETE SET NULL (replaced_by)
        );
        CREATE UNIQUE INDEX meeting_briefs_live_event_idx
          ON meeting_briefs (user_id, calendar_event_id)
          WHERE status <> 'outdated' AND calendar_event_id IS NOT NULL;
        CREATE UNIQUE INDEX meeting_briefs_live_project_idx
          ON meeting_briefs (user_id, project_entity_id)
          WHERE status <> 'outdated' AND calendar_event_id IS NULL;
        CREATE INDEX meeting_briefs_user_idx ON meeting_briefs (user_id, generated_at DESC);
        CREATE INDEX meeting_briefs_event_idx ON meeting_briefs (calendar_event_id);
        CREATE INDEX meeting_briefs_project_idx ON meeting_briefs (project_entity_id);
        CREATE INDEX meeting_briefs_run_idx ON meeting_briefs (agent_run_id);
        CREATE INDEX meeting_briefs_replaced_idx ON meeting_briefs (replaced_by);

        CREATE TABLE brief_items (
          id            uuid PRIMARY KEY,
          user_id       uuid NOT NULL,
          brief_id      uuid NOT NULL,
          section       text NOT NULL CHECK (section IN ({SECTIONS})),
          ordinal       integer NOT NULL CHECK (ordinal >= 0),
          payload       jsonb NOT NULL CHECK (jsonb_typeof(payload) = 'object'),
          entity_id     uuid,
          commitment_id uuid,
          UNIQUE (brief_id, section, ordinal),
          UNIQUE (id, user_id),
          CHECK (entity_id IS NULL OR section = 'participants'),
          CHECK (commitment_id IS NULL OR section = 'commitments'),
          FOREIGN KEY (brief_id, user_id) REFERENCES meeting_briefs (id, user_id)
            ON DELETE CASCADE,
          FOREIGN KEY (entity_id, user_id) REFERENCES entities (id, user_id) ON DELETE CASCADE,
          FOREIGN KEY (commitment_id, user_id) REFERENCES commitments (id, user_id)
            ON DELETE CASCADE
        );
        CREATE INDEX brief_items_user_idx ON brief_items (user_id);
        CREATE INDEX brief_items_entity_idx ON brief_items (entity_id);
        CREATE INDEX brief_items_commitment_idx ON brief_items (commitment_id);

        CREATE TABLE brief_item_evidence (
          brief_item_id  uuid NOT NULL,
          user_id        uuid NOT NULL,
          brief_id       uuid NOT NULL,
          evidence_kind  text NOT NULL
                         CHECK (evidence_kind IN ('chunk', 'fact_version', 'calendar_event')),
          evidence_ref   uuid NOT NULL,
          source_item_id uuid,
          history        boolean NOT NULL DEFAULT false,
          PRIMARY KEY (brief_item_id, evidence_kind, evidence_ref),
          FOREIGN KEY (brief_item_id, user_id) REFERENCES brief_items (id, user_id)
            ON DELETE CASCADE,
          FOREIGN KEY (brief_id, user_id) REFERENCES meeting_briefs (id, user_id)
            ON DELETE CASCADE
        );
        CREATE INDEX brief_item_evidence_ref_idx
          ON brief_item_evidence (user_id, evidence_kind, evidence_ref);
        CREATE INDEX brief_item_evidence_item_idx ON brief_item_evidence (user_id, source_item_id);
        CREATE INDEX brief_item_evidence_brief_idx ON brief_item_evidence (brief_id);

        CREATE TABLE brief_feedback (
          id           uuid PRIMARY KEY,
          user_id      uuid NOT NULL,
          brief_id     uuid NOT NULL,
          kind         text NOT NULL
                       CHECK (kind IN ('section_usefulness', 'citation_relevance', 'convincing',
                                       'missing')),
          section      text CHECK (section IN ({SECTIONS})),
          rating       smallint CHECK (rating BETWEEN 1 AND 5),
          evidence_ref uuid,
          relevant     boolean,
          convincing   boolean,
          note         text CHECK (length(note) BETWEEN 1 AND 1000),
          created_at   timestamptz NOT NULL,
          CHECK (kind <> 'section_usefulness' OR (section IS NOT NULL AND rating IS NOT NULL)),
          CHECK (kind <> 'citation_relevance' OR (evidence_ref IS NOT NULL AND relevant IS NOT NULL)),
          CHECK (kind <> 'convincing' OR convincing IS NOT NULL),
          CHECK (kind <> 'missing' OR note IS NOT NULL),
          FOREIGN KEY (brief_id, user_id) REFERENCES meeting_briefs (id, user_id)
            ON DELETE CASCADE
        );
        CREATE INDEX brief_feedback_brief_idx ON brief_feedback (brief_id, created_at);
        CREATE INDEX brief_feedback_user_idx ON brief_feedback (user_id);

        CREATE FUNCTION brief_feedback_append_only() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
          RAISE EXCEPTION 'brief_feedback is append-only'
            USING ERRCODE = 'insufficient_privilege';
        END $$;
        CREATE TRIGGER brief_feedback_append_only BEFORE UPDATE ON brief_feedback
          FOR EACH ROW EXECUTE FUNCTION brief_feedback_append_only();

        -- REQ-4.12-11 again at commit: an item with no evidence is refused unless it is a
        -- question whose reason is missing evidence.
        CREATE FUNCTION brief_item_cited() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
          IF EXISTS (SELECT 1 FROM brief_items i WHERE i.id = NEW.id)
             AND NOT (NEW.section = 'questions'
                      AND NEW.payload ->> 'reason' = 'missing_evidence')
             AND NOT EXISTS (SELECT 1 FROM brief_item_evidence e
                             WHERE e.brief_item_id = NEW.id) THEN
            RAISE EXCEPTION 'a brief item needs at least one evidence ID'
              USING ERRCODE = 'check_violation';
          END IF;
          RETURN NULL;
        END $$;
        CREATE CONSTRAINT TRIGGER brief_item_cited AFTER INSERT ON brief_items
          DEFERRABLE INITIALLY DEFERRED
          FOR EACH ROW EXECUTE FUNCTION brief_item_cited();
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
