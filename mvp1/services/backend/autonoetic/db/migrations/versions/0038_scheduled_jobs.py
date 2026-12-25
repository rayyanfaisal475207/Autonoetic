"""Durable per-user scheduled jobs, their runs and the scheduler heartbeat (MVP3 M3-01).

Revision ID: 0038_scheduled_jobs
Revises: 0037_feedback_undo_stats
Create Date: 2026-12-26

The ``proactivity`` profile's scheduler (SRS Table 6; REQ-4.16-04, OTH-08). PostgreSQL holds
every scheduled run; Redis only carries a copy of the request to the worker's ``maintenance``
queue, so losing Redis or a worker loses no run and never runs one twice.

* ``scheduled_jobs``: one row per user, job kind and key (``''`` for a per-user job, a source
  ID for a per-connection job such as GitHub reconciliation). A daily or weekly job fires at a
  local wall-clock time in the user's IANA zone (``time_zone``, kept in step with
  ``users.timezone``); an interval job every ``interval_s`` seconds. ``next_run_at`` is in UTC
  and is ``NULL`` exactly when the job is disabled. ``config_version`` names the
  ``config/scheduling`` version the schedule came from (QUAL-06).
* ``scheduled_job_runs``: one row per run. Its ID is derived from the job, the trigger and the
  scheduled time, so a run is recorded once however often it is claimed or delivered. Status
  ``queued`` → ``running`` → ``succeeded`` | ``skipped`` | ``failed``, or ``missed`` when the
  scheduler found it later than the kind's grace. ``lease_until`` bounds a running attempt: a
  worker that dies leaves the run to be dispatched again once the lease ends. ``outcome`` is a
  reason code (``no_handler``, ``late``, an exception class name), never content.
* ``claim_due_jobs(now, limit)``: the due, enabled jobs of active users across users (sources
  must be connected and not ``permission_lost``), locked ``FOR UPDATE SKIP LOCKED`` for the
  caller's transaction, which records the run and advances the job under the user's tenant.
  Two schedulers never claim the same job.
* ``claim_job_dispatches(now, redispatch, limit)``: runs to send to the worker: queued and never
  sent, or sent longer ago than ``redispatch`` without starting, or running past their lease.
  It stamps ``dispatched_at`` in the same statement (``SKIP LOCKED``).
* ``scheduler_heartbeats``: one row per running scheduler process, no user data. Only the sync
  role writes it (RLS on, a ``connector_rw`` policy). ``scheduler_status(now)`` returns
  aggregates only (heartbeat, due jobs, queued and failed runs) for ``/readyz``.

The functions are SECURITY DEFINER, like ``claim_due_syncs`` (0008): the claims are executable
by the sync role only; the status by the API and the sync role. RLS on both job tables like
every tenant table (``app_rw`` its own rows, ``eval_ro`` synthetic users only); both are in the
isolation suite.

Deletion: both job tables cascade from ``users`` (account deletion, MVP 4) and a per-source job
from its source; runs cascade from their job. Residue queries are in
``autonoetic/scheduling/jobs.py`` (``user_job_residue``, ``source_job_residue``).

Downgrade: forward-only. The tables hold schedules and run records only; restoring the backup
from before the migration loses no user content.
"""

from alembic import op

revision = "0038_scheduled_jobs"
down_revision = "0037_feedback_undo_stats"
branch_labels = None
depends_on = None

TENANT_TABLES = ("scheduled_jobs", "scheduled_job_runs")


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE scheduled_jobs (
          id                 uuid PRIMARY KEY,
          user_id            uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
          job_kind           text NOT NULL CHECK (job_kind ~ '^[a-z][a-z0-9_]{0,62}$'),
          job_key            text NOT NULL DEFAULT '' CHECK (length(job_key) <= 200),
          source_id          uuid,
          recurrence         text NOT NULL CHECK (recurrence IN ('daily', 'weekly', 'interval')),
          local_time         time,
          weekday            smallint CHECK (weekday BETWEEN 1 AND 7),
          interval_s         integer CHECK (interval_s >= 60),
          time_zone          text NOT NULL CHECK (length(time_zone) BETWEEN 1 AND 64),
          enabled            boolean NOT NULL,
          next_run_at        timestamptz,
          last_scheduled_for timestamptz,
          last_claimed_at    timestamptz,
          config_version     text NOT NULL CHECK (length(config_version) BETWEEN 1 AND 64),
          created_at         timestamptz NOT NULL,
          updated_at         timestamptz NOT NULL,
          UNIQUE (user_id, job_kind, job_key),
          UNIQUE (id, user_id),
          FOREIGN KEY (source_id, user_id) REFERENCES sources (id, user_id) ON DELETE CASCADE,
          CHECK ((recurrence = 'interval') = (interval_s IS NOT NULL)),
          CHECK ((recurrence = 'interval') = (local_time IS NULL)),
          CHECK ((recurrence = 'weekly') = (weekday IS NOT NULL)),
          CHECK (enabled = (next_run_at IS NOT NULL))
        );
        CREATE INDEX scheduled_jobs_due_idx ON scheduled_jobs (next_run_at) WHERE enabled;
        CREATE INDEX scheduled_jobs_source_idx ON scheduled_jobs (source_id)
          WHERE source_id IS NOT NULL;

        CREATE TABLE scheduled_job_runs (
          id             uuid PRIMARY KEY,
          user_id        uuid NOT NULL,
          job_id         uuid NOT NULL,
          job_kind       text NOT NULL,
          trigger        text NOT NULL CHECK (trigger IN ('schedule', 'manual')),
          scheduled_for  timestamptz NOT NULL,
          status         text NOT NULL CHECK (status IN ('queued', 'running', 'succeeded',
                           'skipped', 'missed', 'failed')),
          attempts       integer NOT NULL DEFAULT 0 CHECK (attempts >= 0),
          dispatched_at  timestamptz,
          started_at     timestamptz,
          lease_until    timestamptz,
          finished_at    timestamptz,
          outcome        text CHECK (length(outcome) <= 100),
          config_version text NOT NULL CHECK (length(config_version) BETWEEN 1 AND 64),
          created_at     timestamptz NOT NULL,
          FOREIGN KEY (job_id, user_id) REFERENCES scheduled_jobs (id, user_id) ON DELETE CASCADE,
          CHECK ((status = 'running') = (lease_until IS NOT NULL)),
          CHECK ((status IN ('succeeded', 'skipped', 'missed', 'failed'))
                 = (finished_at IS NOT NULL))
        );
        CREATE INDEX scheduled_job_runs_open_idx ON scheduled_job_runs (created_at)
          WHERE status IN ('queued', 'running');
        CREATE INDEX scheduled_job_runs_job_idx ON scheduled_job_runs (job_id, scheduled_for);
        CREATE INDEX scheduled_job_runs_user_finished_idx ON scheduled_job_runs (user_id, finished_at)
          WHERE finished_at IS NOT NULL;

        CREATE TABLE scheduler_heartbeats (
          instance       text PRIMARY KEY CHECK (length(instance) BETWEEN 1 AND 200),
          started_at     timestamptz NOT NULL,
          beat_at        timestamptz NOT NULL,
          version        text NOT NULL CHECK (length(version) <= 64),
          config_version text NOT NULL CHECK (length(config_version) <= 64),
          last_error     text CHECK (length(last_error) <= 100)
        );
        ALTER TABLE scheduler_heartbeats ENABLE ROW LEVEL SECURITY;
        CREATE POLICY scheduler_heartbeats_sync ON scheduler_heartbeats FOR ALL TO connector_rw
          USING (true) WITH CHECK (true);
        GRANT SELECT, INSERT, UPDATE, DELETE ON scheduler_heartbeats TO connector_rw;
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
        -- The due jobs across users, locked for the caller's transaction (which records each
        -- run and advances its job under the user's tenant). Nothing is changed here: the next
        -- local time is computed in Python with the IANA database (autonoetic.scheduling).
        CREATE FUNCTION claim_due_jobs(p_now timestamptz, p_limit integer)
        RETURNS TABLE (job_id uuid, user_id uuid, job_kind text, next_run_at timestamptz,
                       user_time_zone text)
        LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp
        AS $$
          SELECT j.id, j.user_id, j.job_kind, j.next_run_at, u.timezone
          FROM scheduled_jobs j
          JOIN users u ON u.id = j.user_id
          LEFT JOIN sources src ON src.id = j.source_id
          WHERE j.enabled AND j.next_run_at <= p_now AND u.status = 'active'
            AND (j.source_id IS NULL
                 OR (src.connection_status = 'connected'
                     AND src.retrieval_blocked_reason <> 'permission_lost'))
          ORDER BY j.next_run_at
          LIMIT greatest(p_limit, 0)
          FOR UPDATE OF j SKIP LOCKED
        $$;
        REVOKE ALL ON FUNCTION claim_due_jobs(timestamptz, integer) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION claim_due_jobs(timestamptz, integer) TO connector_rw;

        -- Runs to (re)send to the maintenance queue, stamped as sent in the same statement.
        CREATE FUNCTION claim_job_dispatches(p_now timestamptz, p_redispatch interval,
                                             p_limit integer)
        RETURNS TABLE (run_id uuid, user_id uuid, job_kind text)
        LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp
        AS $$
          WITH due AS (
            SELECT r.id
            FROM scheduled_job_runs r
            WHERE r.status IN ('queued', 'running')
              AND (r.dispatched_at IS NULL OR r.dispatched_at <= p_now - p_redispatch)
              AND (r.status = 'queued' OR r.lease_until <= p_now)
            ORDER BY r.created_at
            LIMIT greatest(p_limit, 0)
            FOR UPDATE SKIP LOCKED
          )
          UPDATE scheduled_job_runs t
             SET dispatched_at = p_now
            FROM due
           WHERE t.id = due.id
          RETURNING t.id, t.user_id, t.job_kind
        $$;
        REVOKE ALL ON FUNCTION claim_job_dispatches(timestamptz, interval, integer) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION claim_job_dispatches(timestamptz, interval, integer)
          TO connector_rw;

        -- Aggregates for /readyz: no IDs, no user data.
        CREATE FUNCTION scheduler_status(p_now timestamptz)
        RETURNS TABLE (instances integer, last_beat_at timestamptz, last_error text,
                       due_jobs bigint, oldest_due_at timestamptz, open_runs bigint,
                       oldest_open_at timestamptz, failed_runs_24h bigint)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp
        AS $$
          SELECT
            (SELECT count(*)::integer FROM scheduler_heartbeats),
            (SELECT max(beat_at) FROM scheduler_heartbeats),
            (SELECT h.last_error FROM scheduler_heartbeats h ORDER BY h.beat_at DESC LIMIT 1),
            d.n, d.oldest, r.n, r.oldest,
            (SELECT count(*) FROM scheduled_job_runs f
              WHERE f.status = 'failed' AND f.finished_at > p_now - interval '24 hours')
          FROM (
            SELECT count(*) AS n, min(j.next_run_at) AS oldest
            FROM scheduled_jobs j
            JOIN users u ON u.id = j.user_id
            LEFT JOIN sources src ON src.id = j.source_id
            WHERE j.enabled AND j.next_run_at <= p_now AND u.status = 'active'
              AND (j.source_id IS NULL
                   OR (src.connection_status = 'connected'
                       AND src.retrieval_blocked_reason <> 'permission_lost'))
          ) d, (
            SELECT count(*) AS n, min(created_at) AS oldest
            FROM scheduled_job_runs WHERE status IN ('queued', 'running')
          ) r
        $$;
        REVOKE ALL ON FUNCTION scheduler_status(timestamptz) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION scheduler_status(timestamptz) TO app_rw, connector_rw;
        """
    )


def downgrade() -> None:
    raise NotImplementedError("forward-only migration: restore from backup instead")
