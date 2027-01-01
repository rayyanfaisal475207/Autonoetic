# Runbook — Scheduled jobs (the scheduler and the maintenance worker)

| Field | Value |
|---|---|
| Owner | Muhammad Rayyan Faisal (`rayyanfaisal475207`) |
| Backup owner | Zarsham Waleed (`zarshamwaleed`) |
| Applies to | MVP3 M3-01 scheduled jobs: the `scheduler` service (`python -m autonoetic.workers.runtime scheduler`), the `maintenance-worker` service (Celery queue `maintenance`), the tables `scheduled_jobs`, `scheduled_job_runs` and `scheduler_heartbeats` |
| Last walked through | 2026-12-31, on a local PostgreSQL with the records of the MVP 3 demonstration ([mvp3-26-demonstration.md](../evidence/mvp3-26-demonstration.md)); not yet on a running Compose stack |

How it works, in short: every 60 s the scheduler claims the jobs that are due, writes one run row per job in PostgreSQL and sends the run to Celery queue `maintenance`. A maintenance worker runs it and records the outcome. PostgreSQL holds every run, so losing Redis, a worker or the scheduler loses no work. The design is in [scheduled-jobs.md](../operations/scheduled-jobs.md).

## What runs when

The schedules are in `config/scheduling/schedules-v1.yaml` (version `scheduling-v1`). The backend image points `AUTONOETIC_SCHEDULING_CONFIG` at that file, so a new version is a new file in a new image. Daily and weekly times are local times in the user's time zone.

| Job kind | When | Grace | What it does |
|---|---|---|---|
| `weekly_planning` | Sunday 18:00 | 6 h | Plans the coming week |
| `daily_check` | 07:30, **off** by default | 2 h | Plans the day if the last plan is older than 20 h |
| `nightly_features` | 03:00 | 12 h | Recomputes behaviour features |
| `daily_briefing` | 08:00, or the user's own time | 2 h | Writes the daily briefing |
| `email_digest` | 18:00 | 6 h | Sends the optional email digest ([email-digest.md](email-digest.md)) |
| `job_runs_prune` | 04:00 | none | Removes finished runs older than 30 days |
| `need_detection` | hourly | none | Need Detector v1 (does nothing on `v0`) |
| `notification_delivery` | hourly, and at each scheduled notification's time | none | Delivers what is due to the feed |
| `notification_reconcile` | hourly | none | Receipts, the 14-day feed archive |
| `goal_checkins`, `goal_drift` | hourly | none | Milestone check-ins, "Still on track?" |
| `snooze_reentry` | hourly, and at each snooze end | none | Snoozed items come back |
| `behaviour_refresh` | hourly, and 60 s after a relevant change | none | Behaviour features |
| `plan_upkeep` | hourly, and 120 s after a planning trigger | none | Expires plans, ends sessions |
| `github_reconcile` | every 6 h, per GitHub connection | none | Repository reconciliation |

**Grace** is how late a run may start. A run found later than that is recorded `missed` and not run (a briefing at 11:30 is no briefing). Kinds with no grace always run once when the scheduler catches up.

These settings in `mvp1/.env` decide whether some jobs do anything (Compose passes them to the scheduler and the workers; restart with `up -d` after a change):

- `AUTONOETIC_SCHEDULED_JOBS_ENABLED` (default `true`). With `false`, the scheduler claims nothing; due jobs wait.
- `AUTONOETIC_NEED_DETECTOR=v1` for `need_detection`.
- `AUTONOETIC_TIMING_ENGINE=v1` and `AUTONOETIC_SUGGESTION_GENERATOR=v1` for `notification_delivery` and `snooze_reentry` to deliver suggestions to the feed. All three default to `v1` since M3-26 ([pipeline-defaults.md](../operations/pipeline-defaults.md)).

## Symptoms and detection

- `GET /readyz` on the API. Its `scheduler` component is one of:
  - `ok`;
  - `lagging`: a due job has waited longer than 300 s (`lag_degraded_s`);
  - `stale`: a scheduler's last heartbeat is older than 180 s (`heartbeat_stale_s`), so it died without stopping;
  - `not_running`: there is no heartbeat at all (no scheduler, or a clean stop).

  `lagging` and `stale` make the whole answer `degraded` (still HTTP 200). The `detail` gives `due_jobs`, `due_lag_s`, `open_runs`, `oldest_open_s`, `failed_runs_24h` and `last_error`.
- The scheduler container's health check is `python -m autonoetic.scheduling.status`. It prints `ok` or `no recent heartbeat from this host`.
- Metrics:
  - `autonoetic_scheduler_due_lag_seconds` (scheduler, `:9103`);
  - `autonoetic_scheduled_job_runs_total{kind, status}` (scheduler and workers, `:9101`): `status` is `queued` or `missed` when claimed, and `succeeded`, `skipped`, `retried`, `failed` or `duplicate` when run;
  - `autonoetic_scheduled_job_dispatches_total{outcome}` (scheduler): `send_failed` means Redis refused the send.
- Logs: `scheduled job <kind> failed: <ErrorClass>` (worker), `scheduled job round failed: <ErrorClass>` and `scheduled job send failed: <ErrorClass>` (scheduler). Codes only, no user content.

## See a job's last runs and failures

Run these as the owner role. On the local stack, from `mvp1/`:

```
docker compose --env-file .env -f infra/compose/compose.yaml --profile proactivity exec postgres psql -U autonoetic -d autonoetic
```

They return states, times and outcome codes, no content.

Failures and misses in the last day, across users:

```sql
SELECT job_kind, status, outcome, count(*), max(finished_at)
FROM scheduled_job_runs
WHERE created_at > now() - interval '1 day' AND status IN ('failed', 'missed', 'queued', 'running')
GROUP BY 1, 2, 3 ORDER BY 1, 2;
```

One user's jobs and their last runs (replace the user ID):

```sql
SELECT job_kind, job_key, enabled, next_run_at, last_scheduled_for, last_claimed_at
FROM scheduled_jobs WHERE user_id = '<user id>' ORDER BY job_kind;

SELECT job_kind, trigger, scheduled_for, status, attempts, outcome, finished_at
FROM scheduled_job_runs WHERE user_id = '<user id>'
ORDER BY scheduled_for DESC LIMIT 30;
```

What the columns mean:

- `status`: `queued` (waiting to run or to be retried), `running`, `succeeded`, `skipped`, `failed` or `missed`.
- `outcome`: on success, the handler's code, for example `relay_off`, `briefed:full`, `raised:1,withdrawn:0`. On failure, the error's class name, or `attempts_exhausted` when every attempt died with its worker. `late` for a missed run, `no_handler` for a skipped one.
- `attempts`: a failed attempt goes back to `queued` and is sent again after 300 s (`redispatch_after_s`). After 5 attempts (`max_attempts`) the run is `failed` for good.

The scheduler itself, from the heartbeat:

```sql
SELECT instance, started_at, beat_at, config_version, last_error FROM scheduler_heartbeats;
```

## Pause or resume a user's jobs

Pausing a job keeps its row and its history. The scheduler never turns it back on, not even when it provisions the user again.

**Pause** (one kind, or drop the `job_kind` line for all of them):

```sql
UPDATE scheduled_jobs SET enabled = false, next_run_at = NULL, updated_at = now()
WHERE user_id = '<user id>'
  AND job_kind = 'daily_briefing';
```

**Resume** through the code, so the next run is computed in the user's zone. Do not set `enabled = true` in SQL: the job would have no `next_run_at` and would never run. Run this in the maintenance worker, from `mvp1/` in a POSIX shell (Git Bash on Windows):

```
docker compose --env-file .env -f infra/compose/compose.yaml --profile proactivity exec -T maintenance-worker /app/.venv/bin/python - <<'EOF'
from uuid import UUID
from autonoetic.clock import system_clock
from autonoetic.config import get_settings
from autonoetic.db.engine import make_engine, tenant_transaction
from autonoetic.scheduling.jobs import set_schedule

user = UUID("<user id>")
engine = make_engine(get_settings().sync_database_url)
with tenant_transaction(engine, user) as session:
    for kind in ["daily_briefing"]:  # the kinds you paused
        job = set_schedule(session, user_id=user, kind=kind, now=system_clock.now(), enabled=True)
        print(kind, job.next_run_at)
EOF
```

A resumed job starts at its next time from now. The runs it skipped while paused are not made up.

User-facing switches use the same mechanism: the briefing's on/off and time (`PUT /api/v1/briefing/settings`) and the email digest's own switch ([email-digest.md](email-digest.md)). Notification mode Off skips the briefing whatever its job says.

## Re-run a missed or failed job safely

A manual run sits beside the schedule and leaves it as it is. The next scheduler round, within 60 s, sends it. From `mvp1/`:

```
docker compose --env-file .env -f infra/compose/compose.yaml --profile proactivity exec -T maintenance-worker /app/.venv/bin/python - <<'EOF'
from uuid import UUID
from autonoetic.clock import system_clock
from autonoetic.config import get_settings
from autonoetic.db.engine import make_engine, tenant_transaction
from autonoetic.scheduling.config import default_config
from autonoetic.scheduling.jobs import request_run_now

user = UUID("<user id>")
engine = make_engine(get_settings().sync_database_url)
with tenant_transaction(engine, user) as session:
    print(request_run_now(session, default_config(), user_id=user, kind="daily_briefing", now=system_clock.now()))
EOF
```

It prints the run's ID. Check it with the per-user query above (`trigger` is `manual`).

Why it is safe to run again (idempotency):

- A run's ID comes from its job, trigger and time. The same request twice at the same instant makes one run, and a redelivered Celery message finds the run already started and does nothing (`duplicate`).
- The handlers check what is already done:
  - the briefing answers `duplicate` for a day already briefed;
  - weekly planning answers `already_planned` or `recent_plan`;
  - delivery and snooze re-entry write rows with derived IDs, so nothing is delivered twice;
  - drift and check-ins raise one item per goal or milestone;
  - the email digest sends at most one email per local day ([email-digest.md](email-digest.md)).
- Do **not** reset a `failed` run to `queued` in SQL. Make a manual run instead; the failed row stays as the record.

## After downtime

When the scheduler, Redis or the workers were down:

1. Start them again (`docker compose --env-file .env -f infra/compose/compose.yaml --profile proactivity up -d`). Nothing needs to be replayed by hand.
2. On its first round the scheduler claims everything that came due while it was down. Each job runs **once**, not once per missed slot. A daily or weekly job later than its grace is recorded `missed` (`outcome = late`). Everything else runs once.
3. Runs that were sent but never started are sent again after 300 s. Runs that were `running` when a worker died are sent again when their 600 s lease (`lease_s`) ends.
4. Check `/readyz` goes back to `ok` within a few minutes, and run the failures query above.
5. A `missed` briefing or planning run is not made up on its own. If a user should still get it today, make a manual run as above.

If Redis alone is down, the scheduler cannot send runs (`send_failed` rises) and they stay `queued` in PostgreSQL. The exception is `notification_delivery`, which the scheduler then runs itself so the feed keeps working.

## Diagnosis

| What you see | Likely cause | What to do |
|---|---|---|
| `/readyz` scheduler `stale` | The scheduler process died or hangs | `docker compose --env-file .env -f infra/compose/compose.yaml --profile proactivity logs scheduler`, then restart it. Two schedulers at once are safe: claims use `SKIP LOCKED`. |
| `not_running` but jobs are due | No scheduler in this profile, or it is stopped | Start the `scheduler` service; check `AUTONOETIC_SCHEDULED_JOBS_ENABLED` is not `false`. |
| `lagging`, heartbeat fresh | Claims fail, or there is more work than one round takes | Read `last_error` in the heartbeat. A database error there is a database problem; otherwise raise `claim_limit` in a new config version. |
| Many `queued`, none `running` | No worker reads queue `maintenance`, or Redis is down | Start `maintenance-worker` (or `worker`, which also reads it); check Redis. |
| One kind `failed` with an error class | A handler bug or a dependency down | Read the worker log for that kind. Fix, then make a manual run for the affected users. |
| `skipped` with `no_handler` | The kind has no registered handler | Expected only for a kind whose module is not deployed. |
| A user has no jobs | The user is not `active`, or was created in the last 15 min | Jobs are created within `provision_interval_s` (900 s) of the user becoming active. |
| Briefing at the wrong hour | The user's zone changed | Jobs take the new zone on the next provisioning round; check `time_zone` in `scheduled_jobs`. |

## Escalation

- Jobs not running for more than an hour while the API serves users: the in-app feed and briefings stop, so treat it as an incident and record it.
- Any run row, log line or outcome showing another user's data, or a job that acted on another user's records, is high severity: tenant isolation has failed. Stop the maintenance worker and follow the incident process.
