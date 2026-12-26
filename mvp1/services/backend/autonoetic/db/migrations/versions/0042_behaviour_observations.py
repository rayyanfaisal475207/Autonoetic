"""Activity events, behaviour features and observations (MVP3 M3-07).

Revision ID: 0042_behaviour_observations
Revises: 0041_timing_engine
Create Date: 2026-12-26

SRS 4.14 (REQ-4.14-01 to -11), SAFE-05; SDS 5.1.12 (C37). The shapes are the ``ActivityEvent``,
``BehaviourFeature`` and ``Observation`` contracts (contracts 1.7.0).

* ``activity_events``: one normalized activity, without content text (REQ-4.14-01): an
  allow-listed type that belongs to its source, times, the user's zone, the duration and its
  kind, links to the user's own project, goal or task, the privacy level, the record it came
  from (``evidence_id``) and a per-user deduplication key. No browser source or type can be
  stored (REQ-4.14-10); ``attributes`` is a small object that cannot hold an email address.
* ``behaviour_features``: the current windowed features of a user (REQ-4.14-02), one row per
  feature and subject, each naming the one duration kind it used. ``feature_support`` lists the
  events behind each, with the item they came from, so a deletion can be checked (E12).
* ``behaviour_observations``: one per allow-listed type, variant and subject (REQ-4.14-03),
  with its confidence and each component (REQ-4.14-04, a CHECK that the product holds), its
  state (REQ-4.14-05) and its text's template (REQ-4.14-06).
* ``behaviour_suppressions``: the user suppressed an observation (kept, not used) or deleted it
  (gone, and not derived again) until they lift the rule (REQ-4.14-07).
* ``behaviour_preferences``: what the user said when correcting an observation; it takes
  precedence over passive evidence.

A feature, observation, suppression or preference is about the user, or one of the user's own
goals or projects, never a third party (REQ-4.14-09): the subject is a composite key into the
user's own ``goals`` or ``entities``, and a trigger refuses an entity that is not a project.

Each activity event, feature and observation stores its retention expiry (SRS 6.6), so MVP 4's
retention jobs (REQ-4.21-10) need no backfill. That column is proposed, not in the SRS
(WORK_PLAN G-08).

Every table has row-level security and cascades from its user. Forward-only: to undo, restore
the pre-migration backup.
"""

from alembic import op

revision = "0042_behaviour_observations"
down_revision = "0041_timing_engine"
branch_labels = None
depends_on = None

TENANT_TABLES = {
    "activity_events": "SELECT, INSERT, UPDATE, DELETE",
    "behaviour_features": "SELECT, INSERT, DELETE",
    "feature_support": "SELECT, INSERT, DELETE",
    "behaviour_observations": "SELECT, INSERT, UPDATE, DELETE",
    "behaviour_suppressions": "SELECT, INSERT, DELETE",
    "behaviour_preferences": "SELECT, INSERT, UPDATE, DELETE",
}


def _values(values: list[str]) -> str:
    return ", ".join(f"'{v}'" for v in values)


# The contracts' allow-lists (1.7.0), written out so this migration never changes. Left out on
# purpose: the ``extension`` source, the ``browser.*`` types and ``browser_interest``. The
# browser extension is a later workstream, and REQ-4.14-10 keeps its activity out of MVP 3.
SOURCES = _values(["calendar", "tasks", "drive", "gmail", "github", "jira", "upload", "app"])
EVENT_TYPES = _values(
    [
        "calendar.event_scheduled",
        "calendar.event_rescheduled",
        "calendar.event_cancelled",
        "calendar.event_elapsed",
        "task.created",
        "task.due_changed",
        "task.completed",
        "task.reopened",
        "doc.revised",
        "mail.thread_active",
        "mail.sent_reply",
        "code.commit_pushed",
        "code.pr_opened",
        "code.pr_merged",
        "code.issue_closed",
        "app.session",
        "app.goal_updated",
        "app.checkpoint_reported",
        "app.work_session_reported",
        "app.suggestion_shown",
        "app.suggestion_accepted",
        "app.suggestion_rejected",
        "app.suggestion_dismissed",
        "app.suggestion_snoozed",
        "app.suggestion_ignored",
        "app.notification_delivered",
        "app.notification_opened",
        "app.format_preference_stated",
    ]
)
FEATURE_KEYS = _values(
    [
        "work_window_hist",
        "project_session_count",
        "project_inactivity_days",
        "task_completion_lead",
        "deadline_start_lead",
        "planned_vs_actual_ratio",
        "revisit_projects",
        "suggestion_outcome_rate",
        "notification_receptiveness",
        "format_preference",
        "calendar_load",
        "open_commitments",
        "checkpoint_progress",
    ]
)
OBSERVATION_TYPES = _values(
    [
        "preferred_work_window",
        "recurring_project_sessions",
        "deadline_start_pattern",
        "task_completion_pattern",
        "session_duration_calibration",
        "project_inactivity",
        "project_revisit",
        "suggestion_type_receptiveness",
        "notification_receptive_window",
        "explicit_format_preference",
    ]
)
# The subject is the user (no subject) or the user's own goal or project (REQ-4.14-09).
SUBJECT = """
          subject_kind       text CHECK (subject_kind IN ('goal', 'project')),
          subject_goal_id    uuid,
          subject_project_id uuid,
          subject_key        text NOT NULL,
          CHECK (subject_kind IS NOT NULL OR (subject_goal_id IS NULL AND subject_project_id IS NULL
                 AND subject_key = 'user')),
          CHECK (subject_kind IS DISTINCT FROM 'goal' OR (subject_goal_id IS NOT NULL
                 AND subject_project_id IS NULL AND subject_key = 'goal:' || subject_goal_id)),
          CHECK (subject_kind IS DISTINCT FROM 'project' OR (subject_project_id IS NOT NULL
                 AND subject_goal_id IS NULL AND subject_key = 'project:' || subject_project_id)),
          FOREIGN KEY (subject_goal_id, user_id) REFERENCES goals (id, user_id) ON DELETE CASCADE,
          FOREIGN KEY (subject_project_id, user_id) REFERENCES entities (id, user_id)
            ON DELETE CASCADE,"""
# The prefix of each source's types (``autonoetic_contracts.behaviour._SOURCE_PREFIXES``).
PREFIX = (
    "CASE source_type WHEN 'calendar' THEN 'calendar' WHEN 'tasks' THEN 'task'"
    " WHEN 'drive' THEN 'doc' WHEN 'gmail' THEN 'mail' WHEN 'github' THEN 'code'"
    " WHEN 'app' THEN 'app' ELSE '-' END"
)


def upgrade() -> None:
    op.execute(
        f"""
        -- A project subject is one of the user's projects, never a person or organization.
        CREATE FUNCTION behaviour_project_check() RETURNS trigger
        LANGUAGE plpgsql AS $$
        DECLARE
          project uuid;
        BEGIN
          IF TG_TABLE_NAME = 'activity_events' THEN
            project := NEW.project_entity_id;
          ELSE
            project := NEW.subject_project_id;
          END IF;
          IF project IS NOT NULL AND NOT EXISTS (
            SELECT 1 FROM entities e WHERE e.id = project AND e.user_id = NEW.user_id
              AND e.entity_type = 'project' AND NOT e.is_self
          ) THEN
            RAISE EXCEPTION 'a behaviour subject must be one of the user''s own projects'
              USING ERRCODE = 'check_violation';
          END IF;
          RETURN NEW;
        END $$;

        CREATE TABLE activity_events (
          id                   uuid PRIMARY KEY,
          user_id              uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
          source_type          text NOT NULL CHECK (source_type IN ({SOURCES})),
          source_id            uuid,
          source_item_id       uuid,
          event_type           text NOT NULL CHECK (event_type IN ({EVENT_TYPES})),
          occurred_at          timestamptz NOT NULL,
          occurred_until       timestamptz,
          observed_at          timestamptz NOT NULL,
          user_tz              text NOT NULL CHECK (length(user_tz) BETWEEN 1 AND 64),
          duration_s           integer CHECK (duration_s BETWEEN 0 AND 604800),
          duration_kind        text NOT NULL CHECK (duration_kind IN ('scheduled',
                                 'measured_active', 'user_reported', 'none')),
          project_entity_id    uuid,
          goal_id              uuid,
          task_id              uuid,
          attributes           jsonb NOT NULL DEFAULT '{{}}'::jsonb,
          privacy_level        text NOT NULL CHECK (privacy_level IN ('metadata_only', 'full')),
          evidence_id          uuid NOT NULL,
          dedup_key            text NOT NULL CHECK (length(dedup_key) BETWEEN 1 AND 128),
          config_version       text NOT NULL,
          retention_expires_at timestamptz NOT NULL,
          created_at           timestamptz NOT NULL,
          UNIQUE (id, user_id),
          UNIQUE (user_id, dedup_key),
          FOREIGN KEY (source_id, user_id) REFERENCES sources (id, user_id) ON DELETE CASCADE,
          FOREIGN KEY (source_item_id, user_id) REFERENCES source_items (id, user_id)
            ON DELETE CASCADE,
          FOREIGN KEY (project_entity_id, user_id) REFERENCES entities (id, user_id)
            ON DELETE SET NULL (project_entity_id),
          FOREIGN KEY (goal_id, user_id) REFERENCES goals (id, user_id)
            ON DELETE SET NULL (goal_id),
          CHECK (split_part(event_type, '.', 1) = {PREFIX}),
          CHECK (occurred_until IS NULL OR occurred_until >= occurred_at),
          CHECK ((duration_kind = 'none') = (duration_s IS NULL)),
          CHECK (jsonb_typeof(attributes) = 'object' AND octet_length(attributes::text) <= 2048
                 AND position('@' IN attributes::text) = 0),
          CHECK (retention_expires_at > occurred_at)
        );
        CREATE INDEX activity_events_user_time_idx ON activity_events (user_id, occurred_at);
        CREATE INDEX activity_events_item_idx ON activity_events (source_item_id)
          WHERE source_item_id IS NOT NULL;
        CREATE INDEX activity_events_goal_idx ON activity_events (goal_id) WHERE goal_id IS NOT NULL;
        CREATE TRIGGER activity_events_project_check BEFORE INSERT OR UPDATE OF project_entity_id
          ON activity_events FOR EACH ROW EXECUTE FUNCTION behaviour_project_check();

        CREATE TABLE behaviour_features (
          id                   uuid PRIMARY KEY,
          user_id              uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
          feature_key          text NOT NULL CHECK (feature_key IN ({FEATURE_KEYS})),
          {SUBJECT}
          window_start         timestamptz NOT NULL,
          window_end           timestamptz NOT NULL CHECK (window_end > window_start),
          value                jsonb NOT NULL CHECK (jsonb_typeof(value) = 'object'),
          support_count        integer NOT NULL CHECK (support_count >= 0),
          duration_kind        text CHECK (duration_kind IN ('scheduled', 'measured_active',
                                 'user_reported')),
          source_event_ids     uuid[] NOT NULL DEFAULT '{{}}' CHECK (cardinality(source_event_ids) <= 200),
          computed_at          timestamptz NOT NULL,
          config_version       text NOT NULL,
          retention_expires_at timestamptz NOT NULL CHECK (retention_expires_at > computed_at),
          UNIQUE (id, user_id),
          UNIQUE (user_id, feature_key, subject_key)
        );
        CREATE TRIGGER behaviour_features_project_check BEFORE INSERT ON behaviour_features
          FOR EACH ROW EXECUTE FUNCTION behaviour_project_check();

        CREATE TABLE feature_support (
          feature_id        uuid NOT NULL,
          activity_event_id uuid NOT NULL,
          user_id           uuid NOT NULL,
          source_item_id    uuid,
          PRIMARY KEY (feature_id, activity_event_id),
          FOREIGN KEY (feature_id, user_id) REFERENCES behaviour_features (id, user_id)
            ON DELETE CASCADE,
          FOREIGN KEY (activity_event_id, user_id) REFERENCES activity_events (id, user_id)
            ON DELETE CASCADE
        );
        CREATE INDEX feature_support_event_idx ON feature_support (activity_event_id);
        CREATE INDEX feature_support_item_idx ON feature_support (source_item_id)
          WHERE source_item_id IS NOT NULL;

        CREATE TABLE behaviour_observations (
          id                         uuid PRIMARY KEY,
          user_id                    uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
          observation_type           text NOT NULL CHECK (observation_type IN ({OBSERVATION_TYPES})),
          variant                    text NOT NULL DEFAULT '' CHECK (variant ~ '^[a-z_]{{0,32}}$'),
          {SUBJECT}
          statement_template_id      text NOT NULL
                                       CHECK (statement_template_id ~ '^[a-z][a-z0-9_]{{0,63}}/v[0-9]{{1,3}}$'),
          parameters                 jsonb NOT NULL CHECK (jsonb_typeof(parameters) = 'object'),
          display_text               text NOT NULL CHECK (length(display_text) BETWEEN 1 AND 300),
          support_count              integer NOT NULL CHECK (support_count >= 0),
          distinct_periods           integer NOT NULL CHECK (distinct_periods >= 0),
          periods_in_window          integer NOT NULL CHECK (periods_in_window >= distinct_periods),
          window_start               timestamptz NOT NULL,
          window_end                 timestamptz NOT NULL CHECK (window_end > window_start),
          feature_ids                uuid[] NOT NULL DEFAULT '{{}}' CHECK (cardinality(feature_ids) <= 50),
          confidence                 double precision NOT NULL CHECK (confidence BETWEEN 0 AND 1),
          support_score              double precision NOT NULL CHECK (support_score BETWEEN 0 AND 1),
          consistency_score          double precision NOT NULL
                                       CHECK (consistency_score BETWEEN 0 AND 1),
          recency_score              double precision NOT NULL CHECK (recency_score BETWEEN 0 AND 1),
          first_observed_at          timestamptz NOT NULL,
          last_reinforced_at         timestamptz NOT NULL CHECK (last_reinforced_at >= first_observed_at),
          status                     text NOT NULL CHECK (status IN ('candidate', 'active',
                                       'weakening', 'stale', 'expired', 'user_corrected')),
          reactivation_blocked_until timestamptz,
          retention_tier             text NOT NULL DEFAULT 'durable'
                                       CHECK (retention_tier IN ('temporary', 'possible_interest',
                                       'durable')),
          claim_stability            text NOT NULL DEFAULT 'behavioural'
                                       CHECK (claim_stability = 'behavioural'),
          verification               text NOT NULL DEFAULT 'unverified'
                                       CHECK (verification IN ('unverified', 'user_confirmed')),
          supersedes_observation_id  uuid,
          config_version             text NOT NULL,
          retention_expires_at       timestamptz NOT NULL,
          created_at                 timestamptz NOT NULL,
          updated_at                 timestamptz NOT NULL CHECK (updated_at >= created_at),
          row_version                integer NOT NULL DEFAULT 1 CHECK (row_version >= 1),
          UNIQUE (id, user_id),
          UNIQUE (user_id, observation_type, variant, subject_key),
          -- REQ-4.14-04: confidence = support × consistency × recency, each stored.
          CHECK (abs(confidence - support_score * consistency_score * recency_score) <= 1e-6),
          CHECK ((status = 'user_corrected') = (reactivation_blocked_until IS NOT NULL)),
          CHECK (retention_expires_at > last_reinforced_at)
        );
        CREATE INDEX behaviour_observations_status_idx ON behaviour_observations (user_id, status);
        CREATE TRIGGER behaviour_observations_project_check
          BEFORE INSERT OR UPDATE OF subject_project_id ON behaviour_observations
          FOR EACH ROW EXECUTE FUNCTION behaviour_project_check();

        CREATE TABLE behaviour_suppressions (
          id               uuid PRIMARY KEY,
          user_id          uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
          mode             text NOT NULL CHECK (mode IN ('suppress', 'delete')),
          observation_type text NOT NULL CHECK (observation_type IN ({OBSERVATION_TYPES})),
          variant          text NOT NULL DEFAULT '' CHECK (variant ~ '^[a-z_]{{0,32}}$'),
          {SUBJECT}
          observation_id   uuid,
          created_at       timestamptz NOT NULL,
          UNIQUE (id, user_id),
          UNIQUE (user_id, observation_type, variant, subject_key),
          FOREIGN KEY (observation_id, user_id) REFERENCES behaviour_observations (id, user_id)
            ON DELETE SET NULL (observation_id),
          CHECK (mode = 'delete' OR observation_id IS NOT NULL)
        );
        CREATE TRIGGER behaviour_suppressions_project_check BEFORE INSERT ON behaviour_suppressions
          FOR EACH ROW EXECUTE FUNCTION behaviour_project_check();

        CREATE TABLE behaviour_preferences (
          id               uuid PRIMARY KEY,
          user_id          uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
          observation_type text NOT NULL CHECK (observation_type IN ({OBSERVATION_TYPES})),
          {SUBJECT}
          value            jsonb NOT NULL CHECK (jsonb_typeof(value) = 'object'
                             AND octet_length(value::text) <= 512),
          observation_id   uuid,
          created_at       timestamptz NOT NULL,
          updated_at       timestamptz NOT NULL CHECK (updated_at >= created_at),
          row_version      integer NOT NULL DEFAULT 1 CHECK (row_version >= 1),
          UNIQUE (id, user_id),
          UNIQUE (user_id, observation_type, subject_key),
          FOREIGN KEY (observation_id, user_id) REFERENCES behaviour_observations (id, user_id)
            ON DELETE SET NULL (observation_id)
        );
        CREATE TRIGGER behaviour_preferences_project_check BEFORE INSERT OR UPDATE ON
          behaviour_preferences FOR EACH ROW EXECUTE FUNCTION behaviour_project_check();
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
