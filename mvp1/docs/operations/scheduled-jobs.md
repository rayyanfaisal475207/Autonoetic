# Scheduled jobs (MVP3 M3-01)

| Field | Value |
|---|---|
| Requirements | SRS Table 6 (`proactivity`: "scheduler and maintenance workers, notification processing"), REQ-4.16-04 (claimed every 60 s), OTH-08 (no cache or queue holds the only copy), AS-12 (the user's IANA zone) |
| Code | `services/backend/autonoetic/scheduling/`, `autonoetic/workers/runtime.py` (`scheduler`, task `autonoetic.run_scheduled_job`), `autonoetic/api/health.py` |
| Schema | migration `0038_scheduled_jobs`: `scheduled_jobs`, `scheduled_job_runs`, `scheduler_heartbeats`; functions `claim_due_jobs`, `claim_job_dispatches`, `scheduler_status` |
| Configuration | `config/scheduling/schedules-v1.yaml` (`scheduling-v1`; path `AUTONOETIC_SCHEDULING_CONFIG`); `AUTONOETIC_SCHEDULED_JOBS_ENABLED` (default `true`) |
| Tests | `tests/unit/test_scheduling.py` (local times across DST, configuration), `tests/integration/test_scheduled_jobs.py` (restarts, run once, `SKIP LOCKED`, DST, deletion, `/readyz`) |

## The schedules

Each user has one row per job kind (per-user kinds are created by the scheduler within `provision_interval_s` of the user becoming active; per-connection kinds by their connector). Daily and weekly jobs fire at a local wall-clock time in the user's IANA zone, so their UTC time moves with DST; interval jobs keep their slots and run once after downtime.

| Kind | Default | Grace | Handler (owner) |
|---|---|---|---|
| `weekly_planning` | Sunday 18:00 local (P) | 6 h | M3-08: runs the Planning Agent in the background, once per run ([planning-agent.md](planning-agent.md)) |
| `daily_check` | 07:30 local, **off** (optional) | 2 h | M3-08: the same, skipped when the last plan is under 20 hours old |
| `nightly_features` | 03:00 local | 12 h | M3-07: normalizes the user's activity and recomputes features and observations ([behaviour-observations.md](behaviour-observations.md)) |
| `behaviour_refresh` | every hour; pulled forward to 60 s after a relevant change | – | M3-07: the same pass, run within 5 minutes of a change (REQ-4.14-02) |
| `need_detection` | every hour; does nothing while `AUTONOETIC_NEED_DETECTOR` is `v0` | – | M3-10 ([need-detector.md](need-detector.md)) |
| `notification_reconcile` | every hour | – | M3-13: `unknown` receipts for items sent but not delivered within 24 h, the 14-day feed archive, expired pending items ([notifications.md](notifications.md)) |
| `notification_delivery` | every hour; pulled forward to each scheduled notification's time | – | M3-13: the background delivery pass, which gates due items again and writes them to the feed; does nothing unless the timing engine and the suggestion generator are both `v1` ([notifications.md](notifications.md)) |
| `daily_briefing` | 08:00 local (the user's configured time) | 2 h | M3-18 |
| `github_reconcile` | every 6 h, per GitHub connection | – | M3-04 |
| `plan_upkeep` | every hour; pulled forward to 120 s after a planning trigger | – | M3-08: expires undecided plans, asks about ended sessions, ends paused runs whose plan closed, and plans once for pending event triggers |
| `goal_checkins` | every hour | – | M3-05: asks about milestones whose date has come and raises a check-in for goals and milestones past their date; changes no status |
| `goal_drift` | every hour | – | M3-09: raises one "Still on track?" check-in per drifting goal (10 days idle, a milestone date passed, 3 plan suggestions put off in 14 days) and withdraws an unread one whose drift is gone; changes no status ([goal-drift.md](goal-drift.md)) |
| `snooze_reentry` | every hour; pulled forward to each snooze end | – | M3-12: snoozed items re-enter the timing stage, gated again; does nothing while `AUTONOETIC_TIMING_ENGINE` is `v0` ([timing-engine.md](timing-engine.md)) |
| `email_digest` | 18:00 local | 6 h | M3-14: the optional email digest to the account holder's verified address; sends nothing unless the user turned it on and the SMTP relay is configured ([runbook](../runbooks/email-digest.md)) |
| `job_runs_prune` | 04:00 local; finished runs older than 30 days | – | M3-01 |

Values not given by the SRS are proposed, not in SRS, and listed as such in the configuration file. Until a kind's owner registers its handler, its runs are recorded `skipped` with outcome `no_handler`.

A run found later than its kind's grace (the scheduler was down) is recorded `missed` and not run: a briefing at 11:30 is no briefing. A time that does not exist on a spring-forward night fires once, just after the gap (02:30 → 03:30); a time that happens twice on a fall-back night fires the first time.

## A run's life

1. **Claim** (scheduler, every 60 s). `claim_due_jobs` locks the due jobs with `FOR UPDATE SKIP LOCKED`; in the same transaction, under each user's tenant, a run row is inserted (its ID derived from the job, trigger and time) and the job's `next_run_at` moves to the next local time. A second scheduler skips the locked rows, and an advanced job is no longer due.
2. **Send** (scheduler). `claim_job_dispatches` stamps the runs to send: never sent, sent more than `redispatch_after_s` (5 min) ago without starting, or running past their lease. Each is sent to Celery queue `maintenance`.
3. **Run** (maintenance worker, or the main worker). The run starts only if it is queued, or running with an expired lease, and has attempts left; the kind's handler runs; the result is recorded. A redelivered message finds the run started or finished and does nothing (`duplicate`).
4. **Retry.** A failed attempt goes back to `queued` and is sent again after `redispatch_after_s`; after `max_attempts` (5) it is `failed`, a dead letter. Celery itself never retries a run.

| Lost | What happens |
|---|---|
| Redis (restart, flush) | The run is still `queued` in PostgreSQL and is sent again after `redispatch_after_s`. If Redis is down when a `notification_delivery` run is sent, the scheduler runs it itself from PostgreSQL (M3-13). |
| A worker mid-run | The run stays `running` until its lease (`lease_s`, 10 min) ends, then is sent again; the handler runs again (handlers are idempotent by run ID). |
| The scheduler | Due jobs wait in PostgreSQL; the next scheduler claims them. Each missed slot of an interval job is one run, not a burst; a daily job past its grace is `missed`. |

## Health

Procedures (last runs and failures, pause and resume, a manual re-run, after downtime): [runbooks/scheduler.md](../runbooks/scheduler.md).

* `GET /healthz` (API): liveness only.
* `GET /readyz` (API): `database`, `redis` and `scheduler`. The scheduler is `ok`, `lagging` (a due job waited more than `lag_degraded_s`), `stale` (a scheduler's heartbeat is older than `heartbeat_stale_s`: it died without stopping) or `not_running` (no scheduler: a clean stop removes the heartbeat). `lagging` and `stale`, or Redis down, give `degraded` (200); the database down gives `unavailable` (503). Both endpoints are at the root, not proxied by the web app and not in the OpenAPI description.
* The scheduler container's health check is `python -m autonoetic.scheduling.status`: healthy while its own heartbeat is fresh.

## For the modules that add a job's handler

Register it in `autonoetic/scheduling/handlers.py:default_registry`. A handler takes a `JobContext` (user, run ID, kind, key, source, scheduled time, the user's zone, attempt, the kind's extra configuration values) and opens its own tenant transaction. It must be idempotent by `ctx.run_id`. Its return value is the run's outcome code (no content). To change a user's schedule (a briefing time, the planning window, the daily check on or off) call `set_schedule`; for a manual trigger such as "Plan my week", `request_run_now`; for a per-connection job, `ensure_job(..., key=str(source_id), source_id=source_id)` when the connection is made and `remove_source_jobs` with `source_job_residue` in its deletion.
