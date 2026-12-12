"""Agent guardrails: agent runs, checkpoints and tool calls (MVP2 8, C19-C21 groundwork).

Revision ID: 0034_agent_runs
Revises: 0029_identity
Create Date: 2026-12-13

SRS REQ-4.22-08 to REQ-4.22-12; Test Plan TC-4.22-04, TC-4.22-05; ADR 005.

NOTE: ``down_revision`` is ``0029_identity`` because 0030 to 0033 are reserved for other
modules (R4, R1, R5, R7) that are not merged yet (REMAINING_WORK_PLAN §7). It is re-pointed at
the latest merged revision when this module is merged into ``mvp2/rayyan``.

``agent_runs`` (0020) already records every pipeline run. An agent run is a row in the same
table, so the brief pipeline and later agents share one run record (``agent_run_id``):

* ``role`` (``orchestrator``, ``memory``, ``planning``: the three-role ceiling, REQ-4.22-08),
  ``mode`` (``interactive`` or ``background``, which picks the limits), ``run_context`` (the
  immutable context injected once: data class, purpose, allowed source IDs; IDs and codes only)
  and ``limits_used`` (steps, model calls, delegations, retrieval rounds, active seconds). All
  four are NULL for pipeline runs and all set for agent runs.
* ``workflow`` accepts the workflows ADR 005 names as each role's justification:
  ``chat_turn`` (Orchestrator), ``conflict_review`` (Memory agent) and ``planning`` (Planning
  agent). No MVP 2 workflow starts one yet.
* ``status`` accepts ``paused``: an agent run waiting on a confirmation interrupt
  (REQ-4.22-12). Like ``running`` it has no ``finished_at``; only agent runs can pause.
* A trigger keeps an agent run's identity frozen: its user, workflow, trigger, configuration
  version, role, mode, context, limits and start time never change, a pipeline run never
  becomes an agent run, and a finished agent run is final.
* ``agent_checkpoints``: one row per step of an agent run (``seq``), with the next node, the
  serialized run state, the counters and the pending interrupt, if any. Resume reads the
  highest ``seq``. Append-only: no UPDATE grant, and a trigger refuses updates for every role.
* ``agent_tool_calls``: every tool call and delegation an agent made, allowed or refused
  (``not_allowed`` is a ``ToolNotAllowed``; ``source_not_allowed`` asked for a source outside
  the context; ``write_refused`` tried to write). Tool names and reason codes only, no
  arguments or results. Append-only like the checkpoints.

Risks checked: no existing column is dropped or re-keyed. The changes to ``agent_runs`` are four
nullable columns with no default rewrite (``ADD COLUMN`` without a volatile default is
metadata-only), widened CHECK constraints on ``workflow`` and ``status`` that accept every
existing row, the ``running``/``finished_at`` check widened to ``paused``, new CHECKs that every
existing row satisfies (all four new columns NULL, no ``paused`` row) and a BEFORE UPDATE
trigger that does nothing for pipeline runs (``role`` NULL before and after), so the answer,
extraction and suggestion code paths that update their own runs are unchanged. Re-validating the
CHECKs takes a short ACCESS EXCLUSIVE lock on ``agent_runs``. Both new tables have RLS like every
tenant table (``app_rw`` its own rows; ``eval_ro`` synthetic users only) and are in the
isolation suite; their foreign keys carry ``user_id``, so a checkpoint or tool call can never
point at another user's run. Deleting a run (chat deletion) cascades to its checkpoints and tool
calls.

Downgrade: forward-only. To undo, restore the pre-migration backup. Without the new columns and
tables, MVP 1 code reads and writes ``agent_runs`` exactly as before.
"""

from alembic import op

revision = "0034_agent_runs"
# Re-pointed when merged into mvp2/rayyan: 0030 to 0033 are reserved for other modules.
down_revision = "0029_identity"
branch_labels = None
depends_on = None

# table: privileges for the application role (both append-only)
TENANT_TABLES = {
    "agent_checkpoints": "SELECT, INSERT, DELETE",
    "agent_tool_calls": "SELECT, INSERT, DELETE",
}
ROLES = "'orchestrator', 'memory', 'planning'"
WORKFLOWS = (
    "'cross_source_qa', 'memory_extraction', 'suggestion', 'chat_turn', 'conflict_review', "
    "'planning'"
)
STATUSES = "'running', 'paused', 'succeeded', 'abstained', 'partial', 'failed'"


def upgrade() -> None:
    op.execute(
        f"""
        ALTER TABLE agent_runs
          ADD COLUMN role text CHECK (role IN ({ROLES})),
          ADD COLUMN mode text CHECK (mode IN ('interactive', 'background')),
          ADD COLUMN run_context jsonb,
          ADD COLUMN limits_used jsonb;

        ALTER TABLE agent_runs DROP CONSTRAINT agent_runs_workflow_check;
        ALTER TABLE agent_runs ADD CONSTRAINT agent_runs_workflow_check
          CHECK (workflow IN ({WORKFLOWS}));
        ALTER TABLE agent_runs DROP CONSTRAINT agent_runs_status_check;
        ALTER TABLE agent_runs ADD CONSTRAINT agent_runs_status_check
          CHECK (status IN ({STATUSES}));
        ALTER TABLE agent_runs DROP CONSTRAINT agent_runs_check;
        ALTER TABLE agent_runs ADD CONSTRAINT agent_runs_open_check
          CHECK ((status IN ('running', 'paused')) = (finished_at IS NULL));
        ALTER TABLE agent_runs ADD CONSTRAINT agent_runs_agent_shape_check
          CHECK ((role IS NULL) = (mode IS NULL)
             AND (role IS NULL) = (run_context IS NULL)
             AND (role IS NULL) = (limits_used IS NULL)
             AND (status <> 'paused' OR role IS NOT NULL));
        CREATE INDEX agent_runs_role_idx ON agent_runs (user_id, role, started_at)
          WHERE role IS NOT NULL;

        CREATE FUNCTION agent_runs_frozen() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
          IF NEW.role IS DISTINCT FROM OLD.role THEN
            RAISE EXCEPTION 'an agent run''s role is fixed when it starts'
              USING ERRCODE = 'insufficient_privilege';
          END IF;
          IF OLD.role IS NOT NULL THEN
            IF OLD.finished_at IS NOT NULL THEN
              RAISE EXCEPTION 'a finished agent run is final'
                USING ERRCODE = 'insufficient_privilege';
            END IF;
            IF ROW(NEW.user_id, NEW.workflow, NEW.trigger, NEW.config_version, NEW.mode,
                   NEW.run_context, NEW.limits, NEW.started_at)
               IS DISTINCT FROM
               ROW(OLD.user_id, OLD.workflow, OLD.trigger, OLD.config_version, OLD.mode,
                   OLD.run_context, OLD.limits, OLD.started_at) THEN
              RAISE EXCEPTION 'an agent run''s context is immutable'
                USING ERRCODE = 'insufficient_privilege';
            END IF;
          END IF;
          RETURN NEW;
        END $$;
        CREATE TRIGGER agent_runs_frozen BEFORE UPDATE ON agent_runs
          FOR EACH ROW EXECUTE FUNCTION agent_runs_frozen();

        CREATE TABLE agent_checkpoints (
          id         uuid PRIMARY KEY,
          user_id    uuid NOT NULL,
          run_id     uuid NOT NULL,
          seq        integer NOT NULL CHECK (seq >= 0),
          node       text NOT NULL CHECK (node ~ '^[a-z][a-z_]{{0,31}}$'),
          state      jsonb NOT NULL,
          counters   jsonb NOT NULL,
          interrupt  text CHECK (interrupt ~ '^[A-Z][A-Z0-9_]{{0,63}}$'),
          created_at timestamptz NOT NULL,
          UNIQUE (run_id, seq),
          FOREIGN KEY (run_id, user_id) REFERENCES agent_runs (id, user_id) ON DELETE CASCADE
        );
        CREATE INDEX agent_checkpoints_user_idx ON agent_checkpoints (user_id);

        CREATE TABLE agent_tool_calls (
          id          uuid PRIMARY KEY,
          user_id     uuid NOT NULL,
          run_id      uuid NOT NULL,
          step        integer NOT NULL CHECK (step >= 1),
          role        text NOT NULL CHECK (role IN ({ROLES})),
          tool        text NOT NULL CHECK (tool ~ '^[a-z][a-z0-9_]{{0,63}}$'),
          outcome     text NOT NULL CHECK (outcome IN (
                        'ok', 'not_allowed', 'source_not_allowed', 'write_refused', 'failed')),
          reason_code text CHECK (reason_code ~ '^[A-Z][A-Z0-9_]{{0,63}}$'),
          created_at  timestamptz NOT NULL,
          FOREIGN KEY (run_id, user_id) REFERENCES agent_runs (id, user_id) ON DELETE CASCADE
        );
        CREATE INDEX agent_tool_calls_run_idx ON agent_tool_calls (run_id, step);
        CREATE INDEX agent_tool_calls_user_idx ON agent_tool_calls (user_id);
        """
    )
    for table in TENANT_TABLES:
        op.execute(
            f"""
            CREATE FUNCTION {table}_append_only() RETURNS trigger
            LANGUAGE plpgsql AS $$
            BEGIN
              RAISE EXCEPTION '{table} are append-only'
                USING ERRCODE = 'insufficient_privilege';
            END $$;
            CREATE TRIGGER {table}_append_only BEFORE UPDATE ON {table}
              FOR EACH ROW EXECUTE FUNCTION {table}_append_only();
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
