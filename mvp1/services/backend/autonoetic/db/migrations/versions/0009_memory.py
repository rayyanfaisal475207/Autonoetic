"""Evidence-backed memory: entities, evidence, extraction runs and proposals, facts and versions,
commitments (MVP1 4).

Revision ID: 0009_memory
Revises: 0008_calendar
Create Date: 2026-11-25

* ``entities``: minimal per-user entities (A1). No merging: the user's own entity, then an
  exact email match, then an exact normalized name of the same type.
* ``evidence``: an exact span of a chunk. Stores offsets and a hash, never a copy of the text:
  the quote is always read back from the chunk, so it cannot drift from the source.
* ``extraction_runs`` / ``extraction_proposals``: every model call's provenance and everything
  it proposed, accepted or rejected, with the reason.
* ``facts`` / ``fact_versions`` / ``fact_version_evidence``: claims grouped by
  ``claim_key``, versioned **append-only** (a trigger allows only status columns to change,
  content only to be nulled when a version is deleted, and a link to a removed version only to
  be cleared). Four separate dimensions: retention
  tier, claim status, claim stability, verification. A version always has supporting evidence
  or was created by the user.
* ``commitments`` / ``commitment_evidence``: proposed until the user confirms them.
* ``fact_version_eligible``: the retrieval rule for facts: not deleted, current unless history
  is asked for, and at least one supporting evidence in an active item of an eligible source.
"""

from alembic import op

revision = "0009_memory"
down_revision = "0008_calendar"
branch_labels = None
depends_on = None

TENANT_TABLES = (
    "entities",
    "evidence",
    "extraction_runs",
    "extraction_proposals",
    "facts",
    "fact_versions",
    "fact_version_evidence",
    "commitments",
    "commitment_evidence",
)

AUTHORITIES = (
    "'user_correction', 'user_explicit', 'authoritative_issuer', 'system_of_record', "
    "'direct_participant', 'informal_third_party', 'derived_inference', 'unknown'"
)
PREDICATES = (
    "'has_deadline', 'event_time', 'event_location', 'due_date', 'assessment_weight', "
    "'supervised_by', 'member_of', 'works_on', 'email_of', 'handle_of', 'project_status', "
    "'milestone_status', 'prefers_format', 'prefers_notification_style', 'course_code', "
    "'project_title', 'topic_of'"
)


def upgrade() -> None:
    op.execute(
        f"""
        CREATE TABLE entities (
          id           uuid PRIMARY KEY,
          user_id      uuid NOT NULL REFERENCES users (id) ON DELETE RESTRICT,
          entity_type  text NOT NULL CHECK (entity_type IN (
                         'person', 'organization', 'project', 'goal', 'task', 'event',
                         'document', 'topic', 'resource')),
          display_name text NOT NULL CHECK (length(display_name) BETWEEN 1 AND 300),
          name_key     text NOT NULL,
          email_key    text,
          is_self      boolean NOT NULL DEFAULT false,
          status       text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'deleted')),
          created_at   timestamptz NOT NULL,
          row_version  integer NOT NULL DEFAULT 1,
          UNIQUE (id, user_id)
        );
        CREATE UNIQUE INDEX entities_self_idx ON entities (user_id) WHERE is_self;
        CREATE INDEX entities_name_idx ON entities (user_id, entity_type, name_key);
        CREATE INDEX entities_email_idx ON entities (user_id, email_key) WHERE email_key IS NOT NULL;

        CREATE TABLE evidence (
          id                  uuid PRIMARY KEY,
          user_id             uuid NOT NULL,
          source_item_id      uuid NOT NULL,
          document_version_id uuid NOT NULL,
          chunk_id            uuid NOT NULL REFERENCES chunks (id),
          span_start          integer NOT NULL CHECK (span_start >= 0),
          span_end            integer NOT NULL,
          doc_start           integer NOT NULL CHECK (doc_start >= 0),
          doc_end             integer NOT NULL,
          excerpt_hash        text NOT NULL CHECK (excerpt_hash ~ '^sha256:[0-9a-f]{{64}}$'),
          evidence_time       timestamptz NOT NULL,
          observed_at         timestamptz NOT NULL,
          source_authority    text NOT NULL CHECK (source_authority IN ({AUTHORITIES})),
          source_reliability  real NOT NULL CHECK (source_reliability BETWEEN 0 AND 1),
          origin_fingerprint  text NOT NULL,
          sensitivity         text NOT NULL,
          data_class          text NOT NULL CHECK (data_class IN ('synthetic', 'real')),
          CHECK (span_end > span_start),
          CHECK (doc_end - doc_start = span_end - span_start),
          UNIQUE (chunk_id, span_start, span_end),
          UNIQUE (id, user_id),
          FOREIGN KEY (document_version_id, user_id) REFERENCES document_versions (id, user_id)
        );
        CREATE INDEX evidence_item_idx ON evidence (user_id, source_item_id);

        CREATE TABLE extraction_runs (
          id                  uuid PRIMARY KEY,
          user_id             uuid NOT NULL,
          document_version_id uuid NOT NULL,
          task                text NOT NULL CHECK (task IN (
                                'combined', 'entities', 'claims', 'commitments', 'goals', 'preferences')),
          route               text NOT NULL,
          adapter             text NOT NULL,
          model_key           text NOT NULL,
          model_revision      text,
          prompt_id           text NOT NULL,
          prompt_version      text NOT NULL,
          config_version      text NOT NULL,
          status              text NOT NULL CHECK (status IN ('running', 'succeeded', 'partial', 'failed')),
          batches             integer NOT NULL DEFAULT 0,
          batches_failed      integer NOT NULL DEFAULT 0,
          proposals_total     integer NOT NULL DEFAULT 0,
          proposals_accepted  integer NOT NULL DEFAULT 0,
          proposals_rejected  integer NOT NULL DEFAULT 0,
          proposals_pending   integer NOT NULL DEFAULT 0,
          repaired_calls      integer NOT NULL DEFAULT 0,
          invalid_calls       integer NOT NULL DEFAULT 0,
          tokens_in           integer NOT NULL DEFAULT 0,
          tokens_out          integer NOT NULL DEFAULT 0,
          latency_ms          double precision NOT NULL DEFAULT 0,
          cost_usd            double precision NOT NULL DEFAULT 0,
          error_code          text,
          started_at          timestamptz NOT NULL,
          finished_at         timestamptz,
          UNIQUE (id, user_id),
          FOREIGN KEY (document_version_id, user_id) REFERENCES document_versions (id, user_id)
        );
        CREATE INDEX extraction_runs_version_idx ON extraction_runs (user_id, document_version_id);

        CREATE TABLE extraction_proposals (
          id                 uuid PRIMARY KEY,
          user_id            uuid NOT NULL,
          extraction_run_id  uuid NOT NULL,
          kind               text NOT NULL CHECK (kind IN ('entity_mention', 'claim', 'commitment', 'goal')),
          payload            jsonb NOT NULL,
          evidence_id        uuid REFERENCES evidence (id),
          confidence         real CHECK (confidence BETWEEN 0 AND 1),
          status             text NOT NULL CHECK (status IN ('pending', 'accepted', 'rejected', 'superseded')),
          needs_confirmation boolean NOT NULL DEFAULT false,
          decided_by         text CHECK (decided_by IN ('rule', 'world_state', 'user')),
          reject_reason      text,
          entity_id          uuid,
          fact_version_id    uuid,
          commitment_id      uuid,
          created_at         timestamptz NOT NULL,
          decided_at         timestamptz,
          CHECK (status <> 'rejected' OR reject_reason IS NOT NULL),
          FOREIGN KEY (extraction_run_id, user_id) REFERENCES extraction_runs (id, user_id)
        );
        CREATE INDEX extraction_proposals_status_idx ON extraction_proposals (user_id, status, needs_confirmation);
        CREATE INDEX extraction_proposals_run_idx ON extraction_proposals (extraction_run_id);

        CREATE TABLE facts (
          id                 uuid PRIMARY KEY,
          user_id            uuid NOT NULL,
          subject_entity_id  uuid NOT NULL,
          predicate          text NOT NULL CHECK (predicate IN ({PREDICATES})),
          qualifier_key      text,
          claim_key          text NOT NULL,
          group_status       text NOT NULL CHECK (group_status IN ('resolved', 'disputed', 'unresolved')),
          current_version_id uuid,
          created_at         timestamptz NOT NULL,
          updated_at         timestamptz NOT NULL,
          row_version        integer NOT NULL DEFAULT 1,
          UNIQUE (user_id, claim_key),
          UNIQUE (id, user_id),
          FOREIGN KEY (subject_entity_id, user_id) REFERENCES entities (id, user_id)
        );

        CREATE TABLE fact_versions (
          id                       uuid PRIMARY KEY,
          user_id                  uuid NOT NULL,
          fact_id                  uuid NOT NULL,
          value                    jsonb,
          value_display            text,
          value_hash               text NOT NULL,
          info_type                text NOT NULL CHECK (info_type IN (
                                     'observation', 'asserted_fact', 'inference', 'preference', 'prediction')),
          valid_from               timestamptz,
          valid_until              timestamptz,
          evidence_time            timestamptz NOT NULL,
          claim_status             text NOT NULL CHECK (claim_status IN (
                                     'pending_verification', 'current', 'disputed', 'superseded', 'deleted')),
          claim_stability          text NOT NULL CHECK (claim_stability IN ('time_sensitive', 'stable')),
          verification             text NOT NULL CHECK (verification IN (
                                     'unverified', 'source_verified', 'user_confirmed')),
          retention_tier           text NOT NULL CHECK (retention_tier IN (
                                     'temporary', 'possible_interest', 'durable')),
          source_authority         text NOT NULL CHECK (source_authority IN ({AUTHORITIES})),
          source_reliability       real NOT NULL CHECK (source_reliability BETWEEN 0 AND 1),
          confidence               real NOT NULL CHECK (confidence BETWEEN 0 AND 1),
          confidence_components    jsonb NOT NULL DEFAULT '{{}}'::jsonb,
          independent_support_count integer NOT NULL DEFAULT 1 CHECK (independent_support_count >= 0),
          supersedes_version_id    uuid,
          superseded_by_version_id uuid,
          selection_reason_code    text NOT NULL,
          selection_reason_detail  text,
          stale_after              timestamptz,
          sensitivity              text NOT NULL DEFAULT 'normal',
          extraction_run_id        uuid,
          created_by               text NOT NULL CHECK (created_by IN ('system', 'user')),
          created_at               timestamptz NOT NULL,
          CHECK (claim_status = 'deleted' OR (value IS NOT NULL AND value_display IS NOT NULL)),
          UNIQUE (id, user_id),
          FOREIGN KEY (fact_id, user_id) REFERENCES facts (id, user_id)
        );
        CREATE INDEX fact_versions_fact_idx ON fact_versions (fact_id, created_at);
        CREATE INDEX fact_versions_current_idx ON fact_versions (user_id, fact_id)
          WHERE claim_status = 'current';

        CREATE TABLE fact_version_evidence (
          fact_version_id uuid NOT NULL,
          evidence_id     uuid NOT NULL,
          user_id         uuid NOT NULL,
          role            text NOT NULL CHECK (role IN ('supports', 'contradicts', 'context')),
          PRIMARY KEY (fact_version_id, evidence_id),
          FOREIGN KEY (fact_version_id, user_id) REFERENCES fact_versions (id, user_id),
          FOREIGN KEY (evidence_id, user_id) REFERENCES evidence (id, user_id)
        );
        CREATE INDEX fact_version_evidence_evidence_idx ON fact_version_evidence (evidence_id);

        CREATE TABLE commitments (
          id                     uuid PRIMARY KEY,
          user_id                uuid NOT NULL,
          description            text NOT NULL CHECK (length(description) BETWEEN 1 AND 500),
          description_key        text NOT NULL,
          owner_entity_id        uuid,
          counterparty_entity_id uuid,
          due_at                 timestamptz,
          due_date               date,
          due_precision          text NOT NULL CHECK (due_precision IN ('date', 'datetime', 'none')),
          status                 text NOT NULL CHECK (status IN ('open', 'done', 'cancelled', 'uncertain')),
          confirmation           text NOT NULL CHECK (confirmation IN ('proposed', 'confirmed', 'rejected')),
          confidence             real NOT NULL CHECK (confidence BETWEEN 0 AND 1),
          owner_confidence       real NOT NULL CHECK (owner_confidence BETWEEN 0 AND 1),
          extraction_run_id      uuid,
          created_at             timestamptz NOT NULL,
          updated_at             timestamptz NOT NULL,
          row_version            integer NOT NULL DEFAULT 1,
          UNIQUE (user_id, description_key),
          UNIQUE (id, user_id),
          FOREIGN KEY (owner_entity_id, user_id) REFERENCES entities (id, user_id),
          FOREIGN KEY (counterparty_entity_id, user_id) REFERENCES entities (id, user_id)
        );
        CREATE INDEX commitments_due_idx ON commitments (user_id, status, due_at);

        CREATE TABLE commitment_evidence (
          commitment_id uuid NOT NULL,
          evidence_id   uuid NOT NULL,
          user_id       uuid NOT NULL,
          PRIMARY KEY (commitment_id, evidence_id),
          FOREIGN KEY (commitment_id, user_id) REFERENCES commitments (id, user_id),
          FOREIGN KEY (evidence_id, user_id) REFERENCES evidence (id, user_id)
        );
        CREATE INDEX commitment_evidence_evidence_idx ON commitment_evidence (evidence_id);

        -- Append-only versions: only the status columns may change, and content only to NULL
        -- when the version is deleted.
        CREATE FUNCTION fact_versions_append_only() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
          IF NEW.id <> OLD.id OR NEW.user_id <> OLD.user_id OR NEW.fact_id <> OLD.fact_id
             OR NEW.value_hash <> OLD.value_hash OR NEW.info_type <> OLD.info_type
             OR NEW.valid_from IS DISTINCT FROM OLD.valid_from
             OR NEW.valid_until IS DISTINCT FROM OLD.valid_until
             OR NEW.evidence_time <> OLD.evidence_time
             OR NEW.claim_stability <> OLD.claim_stability
             OR NEW.verification <> OLD.verification
             OR NEW.retention_tier <> OLD.retention_tier
             OR NEW.source_authority <> OLD.source_authority
             OR NEW.source_reliability <> OLD.source_reliability
             OR NEW.confidence <> OLD.confidence
             OR (NEW.supersedes_version_id IS DISTINCT FROM OLD.supersedes_version_id
                 AND NEW.supersedes_version_id IS NOT NULL)
             OR NEW.extraction_run_id IS DISTINCT FROM OLD.extraction_run_id
             OR NEW.created_by <> OLD.created_by OR NEW.created_at <> OLD.created_at THEN
            RAISE EXCEPTION 'fact_versions are append-only' USING ERRCODE = 'insufficient_privilege';
          END IF;
          IF (NEW.value IS DISTINCT FROM OLD.value OR NEW.value_display IS DISTINCT FROM OLD.value_display)
             AND NOT (NEW.claim_status = 'deleted' AND NEW.value IS NULL AND NEW.value_display IS NULL) THEN
            RAISE EXCEPTION 'fact_version content can only be removed by deletion'
              USING ERRCODE = 'insufficient_privilege';
          END IF;
          IF OLD.claim_status = 'deleted' AND NEW.claim_status <> 'deleted' THEN
            RAISE EXCEPTION 'a deleted fact_version cannot be restored'
              USING ERRCODE = 'insufficient_privilege';
          END IF;
          RETURN NEW;
        END $$;
        CREATE TRIGGER fact_versions_append_only BEFORE UPDATE ON fact_versions
          FOR EACH ROW EXECUTE FUNCTION fact_versions_append_only();
        """
    )
    for table in TENANT_TABLES:
        op.execute(
            f"""
            ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;
            CREATE POLICY {table}_tenant ON {table} FOR ALL TO app_rw
              USING (user_id = app_user_id()) WITH CHECK (user_id = app_user_id());
            GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO app_rw;
            CREATE POLICY {table}_eval ON {table} FOR SELECT TO eval_ro
              USING (EXISTS (SELECT 1 FROM users u WHERE u.id = {table}.user_id
                             AND u.data_class = 'synthetic'));
            GRANT SELECT ON {table} TO eval_ro;
            """
        )
    op.execute(
        """
        CREATE FUNCTION fact_version_eligible(p_version_id uuid, p_purpose text,
                                              p_include_history boolean, p_as_of timestamptz)
        RETURNS boolean
        LANGUAGE sql STABLE
        AS $$
          SELECT COALESCE((
            SELECT fv.claim_status <> 'deleted'
               AND (fv.claim_status = 'current'
                    OR (p_include_history AND fv.claim_status IN ('superseded', 'disputed')))
               AND (p_include_history OR fv.valid_until IS NULL OR fv.valid_until > p_as_of)
               AND (fv.created_by = 'user' OR EXISTS (
                     SELECT 1 FROM fact_version_evidence fe
                     JOIN evidence e ON e.id = fe.evidence_id
                     JOIN source_items i ON i.id = e.source_item_id
                     WHERE fe.fact_version_id = fv.id AND fe.role = 'supports'
                       AND i.status = 'active' AND source_eligible(i.source_id, p_purpose)))
            FROM fact_versions fv WHERE fv.id = p_version_id), false)
        $$;
        GRANT EXECUTE ON FUNCTION fact_version_eligible(uuid, text, boolean, timestamptz) TO app_rw;
        """
    )


def downgrade() -> None:
    raise NotImplementedError("forward-only migration: restore from backup instead")
