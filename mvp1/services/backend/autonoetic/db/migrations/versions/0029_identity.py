"""Backend-owned identity resolution (MVP2 1, C14; REQ-4.8-01 to -06, REQ-4.8-12).

Revision ID: 0029_identity
Revises: 0028_push_channels
Create Date: 2026-12-10

Expand, don't re-key (A20): every MVP 1 ``entities.id`` stays as it is. Facts, commitments,
proposals and Chroma metadata keep pointing at the entity they were written for; a merge only
adds a redirect, and reads follow it.

* ``entities.status`` gains ``merged`` (the entity redirects to another; its rows stay).
  ``row_version`` already exists (0009).
* ``entity_aliases``: what an entity is known by (a name, an email address, later a handle or
  login), one row per occurrence with its provenance: the source item that named it, the
  evidence span for an extracted mention, the observation role, whether it is a shared or
  automated mailbox (``is_role_account``: never grounds an automatic merge, REQ-4.8-03) and
  whether it is ``verified`` (the user's own account address, a user confirmation or an
  authoritative contact). ``value_normalized`` is the blocking key (a lower-cased address, or a
  name folded, without titles or diacritics and token-sorted), ``value_hash`` its SHA-256 and
  ``tokens`` the name's words for token blocking. Aliases never move: unmerge restores alias
  ownership by removing the redirect.
* ``identity_candidates``: one row per scored pair of entities (one open row per pair), with
  the features, the logistic score, the band and ``policy_version`` (REQ-4.8-02). Statuses
  follow the main plan's ``identity_resolution_status``. ``needs_review`` rows are the review
  queue; "Not sure" keeps them ``separate`` with ``suppressed_until`` 30 days on (REQ-4.8-05).
* ``identity_decisions``: append-only (no UPDATE grant, and a trigger refuses updates for every
  role): create, link, merge, unmerge, keep_separate, not_sure, each with its reason code and
  actor (REQ-4.8-06). Rows are deleted only when the person they name is deleted.
* ``entity_redirects``: ``from_entity_id`` → ``to_entity_id`` with the merge decision.
  ``entity_canonical_id()`` follows the chain (at most 32 hops; RLS applies, so it never
  crosses users).
* ``notifications`` accept ``identity_review`` items, so each review item is an insight-feed
  item that MVP 3's budgets count without another migration (REQ-4.8-05).
* ``deletion_requests`` accept scope ``entity`` (person deletion, REQ-4.8-12).

Backfill (A20), in this migration: one ``name`` alias per existing entity, and an ``email``
alias where it has an address, with the source items its accepted entity-mention proposals
came from as provenance (or none, for the user's own entity and user-created ones). Origin
``backfill``. The identity worker re-normalizes them with the Python normalizer and runs mention
intake over existing calendar attendees, email headers and Drive owners (idempotent; it only
adds aliases, candidates and decisions, never re-keys a row).

Risks checked: no existing column is re-keyed or dropped; the only changes to existing tables
are widened CHECK constraints (entities.status, notifications.kind/need_type,
deletion_requests.scope), which take a short ACCESS EXCLUSIVE lock to validate and accept
every existing row. The backfill only inserts. Row-level security on all four new tables
follows every tenant table (``app_rw`` sees and writes its own rows; ``eval_ro`` reads
synthetic users only) and they are in the isolation suite. Every foreign key carries
``user_id``, so an alias, candidate, decision or redirect can't point at another user's entity,
item or evidence. ``identity_decisions`` and ``entity_redirects`` grant no UPDATE (append-only
and replace-by-delete). ``entity_canonical_id`` is SECURITY INVOKER, so RLS applies inside it.

Downgrade: forward-only. To undo, restore the pre-migration backup. Without the new tables,
MVP 1 code reads entities exactly as before (no rows were re-keyed); merged entities would
read as separate again.
"""

from alembic import op

revision = "0029_identity"
down_revision = "0028_push_channels"
branch_labels = None
depends_on = None

# table: privileges for the application role
TENANT_TABLES = {
    "entity_aliases": "SELECT, INSERT, UPDATE, DELETE",
    "identity_candidates": "SELECT, INSERT, UPDATE, DELETE",
    "identity_decisions": "SELECT, INSERT, DELETE",
    "entity_redirects": "SELECT, INSERT, DELETE",
}
SOURCE_TYPES = (
    "'calendar', 'gmail', 'eml', 'drive', 'extraction', 'user', 'contacts', 'browser', "
    "'github', 'jira', 'backfill'"
)
NEED_TYPES = "'meeting_prep_due', 'deadline_at_risk', 'commitment_due', 'identity_review'"
# Shared or automated mailboxes, as autonoetic.email.mime had them on 2026-12-10 (backfill only).
ROLE_LOCAL_PARTS = (
    "accounts", "admin", "admissions", "billing", "careers", "contact", "do-not-reply",
    "donotreply", "enquiries", "finance", "help", "helpdesk", "hello", "hr", "info", "jobs",
    "mailer-daemon", "marketing", "news", "newsletter", "no-reply", "noreply", "notification",
    "notifications", "office", "postmaster", "registrar", "reply", "sales", "support", "team",
)  # fmt: skip


def upgrade() -> None:
    roles = ", ".join(f"'{p}'" for p in ROLE_LOCAL_PARTS)
    op.execute(
        f"""
        ALTER TABLE entities DROP CONSTRAINT entities_status_check;
        ALTER TABLE entities ADD CONSTRAINT entities_status_check
          CHECK (status IN ('active', 'merged', 'deleted'));

        ALTER TABLE notifications DROP CONSTRAINT notifications_kind_check;
        ALTER TABLE notifications ADD CONSTRAINT notifications_kind_check
          CHECK (kind IN ('suggestion', 'identity_review'));
        ALTER TABLE notifications DROP CONSTRAINT notifications_need_type_check;
        ALTER TABLE notifications ADD CONSTRAINT notifications_need_type_check
          CHECK (need_type IN ({NEED_TYPES}));

        ALTER TABLE deletion_requests DROP CONSTRAINT deletion_requests_scope_check;
        ALTER TABLE deletion_requests ADD CONSTRAINT deletion_requests_scope_check
          CHECK (scope IN ('item', 'source', 'period', 'all_data', 'account', 'chat_session',
                           'entity'));

        CREATE TABLE entity_aliases (
          id               uuid PRIMARY KEY,
          user_id          uuid NOT NULL,
          entity_id        uuid NOT NULL,
          alias_type       text NOT NULL
                           CHECK (alias_type IN ('name', 'email', 'handle', 'github_login',
                                                 'jira_account')),
          value_display    text NOT NULL CHECK (length(value_display) BETWEEN 1 AND 320),
          value_normalized text NOT NULL CHECK (length(value_normalized) BETWEEN 1 AND 320),
          value_hash       text NOT NULL CHECK (value_hash ~ '^[0-9a-f]{{64}}$'),
          tokens           text[] NOT NULL DEFAULT '{{}}',
          source_type      text NOT NULL CHECK (source_type IN ({SOURCE_TYPES})),
          origin           text NOT NULL
                           CHECK (origin IN ('observation', 'extraction', 'user', 'backfill')),
          source_item_id   uuid,
          evidence_id      uuid,
          role             text CHECK (role IN ('organizer', 'attendee', 'sender', 'recipient',
                                                'author', 'assignee', 'owner', 'mentioned')),
          verified         boolean NOT NULL DEFAULT false,
          is_role_account  boolean NOT NULL DEFAULT false,
          observed_at      timestamptz NOT NULL,
          created_at       timestamptz NOT NULL,
          UNIQUE (id, user_id),
          FOREIGN KEY (entity_id, user_id) REFERENCES entities (id, user_id),
          FOREIGN KEY (source_item_id, user_id) REFERENCES source_items (id, user_id),
          FOREIGN KEY (evidence_id, user_id) REFERENCES evidence (id, user_id),
          CHECK (origin <> 'observation' OR source_item_id IS NOT NULL),
          CHECK (origin <> 'extraction' OR evidence_id IS NOT NULL)
        );
        CREATE UNIQUE INDEX entity_aliases_occurrence_idx ON entity_aliases (
          entity_id, alias_type, value_hash, origin,
          (COALESCE(source_item_id, '00000000-0000-0000-0000-000000000000'::uuid)));
        CREATE INDEX entity_aliases_block_idx ON entity_aliases (user_id, alias_type, value_hash);
        CREATE INDEX entity_aliases_tokens_idx ON entity_aliases USING gin (tokens);
        CREATE INDEX entity_aliases_entity_idx ON entity_aliases (entity_id);
        CREATE INDEX entity_aliases_item_idx ON entity_aliases (source_item_id);
        CREATE INDEX entity_aliases_evidence_idx ON entity_aliases (evidence_id);

        CREATE TABLE identity_candidates (
          id                  uuid PRIMARY KEY,
          user_id             uuid NOT NULL,
          entity_id           uuid NOT NULL,
          candidate_entity_id uuid NOT NULL,
          source_type         text NOT NULL CHECK (source_type IN ({SOURCE_TYPES})),
          source_item_id      uuid,
          features            jsonb NOT NULL,
          score               real NOT NULL CHECK (score BETWEEN 0 AND 1),
          band                text NOT NULL
                              CHECK (band IN ('auto_merge', 'ask_user', 'keep_separate')),
          policy_version      text NOT NULL CHECK (length(policy_version) BETWEEN 1 AND 64),
          status              text NOT NULL CHECK (status IN (
                                'candidate', 'needs_review', 'merged', 'separate', 'rejected')),
          answer              text CHECK (answer IN ('same', 'different', 'not_sure')),
          suppressed_until    timestamptz,
          decided_at          timestamptz,
          decided_by          text CHECK (decided_by IN ('system', 'user')),
          created_at          timestamptz NOT NULL,
          updated_at          timestamptz NOT NULL,
          row_version         integer NOT NULL DEFAULT 1,
          UNIQUE (id, user_id),
          FOREIGN KEY (entity_id, user_id) REFERENCES entities (id, user_id),
          FOREIGN KEY (candidate_entity_id, user_id) REFERENCES entities (id, user_id),
          FOREIGN KEY (source_item_id, user_id) REFERENCES source_items (id, user_id),
          CHECK (entity_id <> candidate_entity_id),
          CHECK ((status IN ('candidate', 'needs_review')) = (decided_at IS NULL)),
          CHECK (answer IS NULL OR decided_by = 'user'),
          CHECK (suppressed_until IS NULL OR answer = 'not_sure')
        );
        CREATE UNIQUE INDEX identity_candidates_pair_idx ON identity_candidates (
          user_id, (LEAST(entity_id, candidate_entity_id)),
          (GREATEST(entity_id, candidate_entity_id)));
        CREATE INDEX identity_candidates_review_idx
          ON identity_candidates (user_id, status, created_at);
        CREATE INDEX identity_candidates_entity_idx ON identity_candidates (entity_id);
        CREATE INDEX identity_candidates_candidate_idx ON identity_candidates (candidate_entity_id);
        CREATE INDEX identity_candidates_item_idx ON identity_candidates (source_item_id);

        CREATE TABLE identity_decisions (
          id                   uuid PRIMARY KEY,
          user_id              uuid NOT NULL REFERENCES users (id) ON DELETE RESTRICT,
          decision             text NOT NULL CHECK (decision IN (
                                 'create', 'link', 'merge', 'unmerge', 'keep_separate',
                                 'not_sure')),
          entity_ids           uuid[] NOT NULL CHECK (cardinality(entity_ids) BETWEEN 1 AND 2),
          candidate_id         uuid,
          reverses_decision_id uuid,
          reason_code          text NOT NULL CHECK (reason_code ~ '^[A-Z][A-Z0-9_]{{1,63}}$'),
          actor                text NOT NULL CHECK (actor IN ('system', 'user')),
          policy_version       text CHECK (length(policy_version) BETWEEN 1 AND 64),
          created_at           timestamptz NOT NULL,
          UNIQUE (id, user_id),
          FOREIGN KEY (reverses_decision_id, user_id) REFERENCES identity_decisions (id, user_id),
          CHECK ((decision = 'unmerge') = (reverses_decision_id IS NOT NULL)),
          CHECK (decision NOT IN ('merge', 'unmerge', 'keep_separate', 'not_sure')
                 OR cardinality(entity_ids) = 2)
        );
        CREATE INDEX identity_decisions_entities_idx ON identity_decisions USING gin (entity_ids);
        CREATE INDEX identity_decisions_created_idx ON identity_decisions (user_id, created_at);

        -- Append-only: no role may change a decision (deleting a person removes its rows).
        CREATE FUNCTION identity_decisions_append_only() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
          RAISE EXCEPTION 'identity_decisions are append-only'
            USING ERRCODE = 'insufficient_privilege';
        END $$;
        CREATE TRIGGER identity_decisions_append_only BEFORE UPDATE ON identity_decisions
          FOR EACH ROW EXECUTE FUNCTION identity_decisions_append_only();

        CREATE TABLE entity_redirects (
          from_entity_id uuid PRIMARY KEY,
          user_id        uuid NOT NULL,
          to_entity_id   uuid NOT NULL,
          decision_id    uuid NOT NULL,
          created_at     timestamptz NOT NULL,
          CHECK (from_entity_id <> to_entity_id),
          FOREIGN KEY (from_entity_id, user_id) REFERENCES entities (id, user_id),
          FOREIGN KEY (to_entity_id, user_id) REFERENCES entities (id, user_id),
          FOREIGN KEY (decision_id, user_id) REFERENCES identity_decisions (id, user_id)
        );
        CREATE INDEX entity_redirects_to_idx ON entity_redirects (to_entity_id);
        CREATE INDEX entity_redirects_decision_idx ON entity_redirects (decision_id);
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
    op.execute(
        """
        -- Reads follow redirects: the entity an ID stands for now. SECURITY INVOKER, so a
        -- redirect of another user's is invisible and the ID is returned unchanged.
        CREATE FUNCTION entity_canonical_id(p_entity_id uuid) RETURNS uuid
        LANGUAGE sql STABLE SET search_path = public, pg_temp
        AS $$
          WITH RECURSIVE chain(id, depth) AS (
            SELECT p_entity_id, 0
            UNION ALL
            SELECT r.to_entity_id, c.depth + 1
            FROM chain c JOIN entity_redirects r ON r.from_entity_id = c.id
            WHERE c.depth < 32
          )
          SELECT id FROM chain ORDER BY depth DESC LIMIT 1
        $$;
        REVOKE ALL ON FUNCTION entity_canonical_id(uuid) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION entity_canonical_id(uuid) TO app_rw, eval_ro;
        """
    )
    # A20 backfill: the names and addresses MVP 1 already resolved, with their provenance.
    op.execute(
        f"""
        WITH provenance AS (
          SELECT DISTINCT p.entity_id, e.source_item_id
          FROM extraction_proposals p JOIN evidence e ON e.id = p.evidence_id
          WHERE p.kind = 'entity_mention' AND p.status = 'accepted' AND p.entity_id IS NOT NULL
        ),
        targets AS (
          SELECT en.id AS entity_id, en.user_id, en.display_name, en.name_key, en.email_key,
                 en.is_self, en.created_at, pv.source_item_id
          FROM entities en LEFT JOIN provenance pv ON pv.entity_id = en.id
        ),
        names AS (
          SELECT t.*, array_to_string(ARRAY(
                   SELECT w FROM unnest(string_to_array(t.name_key, ' ')) AS w
                   WHERE w <> '' ORDER BY w COLLATE "C"), ' ') AS sorted_key
          FROM targets t
        )
        INSERT INTO entity_aliases (id, user_id, entity_id, alias_type, value_display,
          value_normalized, value_hash, tokens, source_type, origin, source_item_id,
          verified, is_role_account, observed_at, created_at)
        SELECT gen_random_uuid(), n.user_id, n.entity_id, 'name', left(n.display_name, 320),
               left(n.sorted_key, 320),
               encode(sha256(convert_to('name:' || left(n.sorted_key, 320), 'UTF8')), 'hex'),
               string_to_array(n.sorted_key, ' '), 'backfill', 'backfill', n.source_item_id,
               false, false, n.created_at, n.created_at
        FROM names n WHERE n.sorted_key <> ''
        UNION ALL
        SELECT gen_random_uuid(), t.user_id, t.entity_id, 'email', left(t.email_key, 320),
               left(lower(t.email_key), 320),
               encode(sha256(convert_to('email:' || left(lower(t.email_key), 320), 'UTF8')),
                      'hex'),
               '{{}}', 'backfill', 'backfill', t.source_item_id,
               t.is_self,
               split_part(split_part(lower(t.email_key), '@', 1), '+', 1) IN ({roles}),
               t.created_at, t.created_at
        FROM targets t WHERE t.email_key IS NOT NULL AND t.email_key <> '';
        """
    )


def downgrade() -> None:
    raise NotImplementedError("forward-only migration: restore from backup instead")
