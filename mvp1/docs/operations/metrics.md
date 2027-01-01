# Metrics catalogue (MVP 1)

| Field | Value |
|---|---|
| Epic | MC6 — Metrics, dashboards and alerts (mvp1/README.md §7, Phase 4) |
| SRS | QUAL-10, PERF-01 to PERF-04, PERF-13 |
| Code | `services/backend/autonoetic/metrics.py`, `autonoetic/observability.py`, `autonoetic/api/observability.py` |
| Stack | `infra/compose/compose.yaml` profile `observability`; `infra/observability/` |

## Where metrics come from

| Process | Endpoint | How |
|---|---|---|
| API | `GET /metrics` on the API port (8000) | The default registry. Not under `/api`, so the web app's proxy never forwards it; not in the OpenAPI description. Off with `AUTONOETIC_METRICS_ENABLED=false`. |
| Worker (Celery) | `:9101` | Prefork children write `PROMETHEUS_MULTIPROC_DIR` (a tmpfs); the parent serves the merged values. The directory's contents are removed when the worker starts (the directory itself is the mount point and stays). |
| Relay | `:9102` | Its own registry. Reads the outbox and the Redis queue after every batch. |
| Scheduler | `:9103` | Its own registry. Since MVP2 3 it also requests the nightly reconciliations; their results are counted by the worker. Since MVP3 M3-01 it claims the scheduled jobs and sets their due lag. |
| Maintenance worker (Celery, `proactivity` profile) | `:9101` | As the worker. Runs queue `maintenance` (MVP3 M3-01); the main worker runs it too. |

**No label carries user data.** Routes are path templates (`/api/v1/documents/{item_id}`), never the requested path. Every other label is a code: method, status, stage, trigger, route of the model gateway, adapter, outcome, event type, consumer or world ID. The integration test `test_the_scrape_counts_requests_by_route_template_and_never_by_id` requests a document by a fresh UUID and checks the scrape contains neither that UUID nor the user's email.

## Metrics

| Metric | Type | Labels | Meaning | Read by |
|---|---|---|---|---|
| `autonoetic_http_requests_total` | counter | method, route, status | API responses, refusals included (the middleware is outermost) | ApiServerErrors; dashboard "API requests by status", "5xx share" |
| `autonoetic_http_request_duration_seconds` | histogram | method, route | Time to the response headers. A stream (chat, badge) counts until its headers, not its body | Dashboard "API p95 by route" (PERF-01) |
| `autonoetic_answer_stage_seconds` | histogram | stage (`retrieval`, `first_token`, `answer`), trigger | Per answer run: retrieval; the first answer content sent (a claim or the abstention); the whole answer stream | FirstTokenSlow; dashboard "Answer stages p95" (PERF-02 to PERF-04) |
| `autonoetic_grounding_failures_total` | counter | outcome (`partial`, `unsupported`) | Answers shown with only some claims grounded, or withheld because none was | Dashboard "Grounding failures" |
| `autonoetic_model_calls_total` | counter | route, adapter, outcome | Gateway calls: `ok`, `repaired`, `invalid`, `blocked`, `over_budget`, `error` (a call blocked for a secret has reason `secret_in_prompt`) | Dashboard |
| `autonoetic_model_call_duration_seconds` | histogram | route, adapter | Gateway call latency, retries included (refused calls are not timed) | Dashboard "Model call p95 by route" |
| `autonoetic_model_tokens_total` | counter | route, direction | Input and output tokens | Dashboard "Model tokens per minute"; E28 cost |
| `autonoetic_model_breaker_state` | gauge | route, target | A route target's circuit: 0 closed, 1 half-open, 2 open (MVP3 R1, REQ-4.22-04). Highest across processes | `/health` `model` component; [model gateway](model-gateway.md) |
| `autonoetic_model_chain_steps_total` | counter | route, step, outcome | Fallback-chain steps: `champion`, `fallback`, `template`, `abstain`, with the outcome (`ok`, `error`, `circuit_open`, `template`, `unavailable`...) (REQ-4.22-06) | [model gateway](model-gateway.md) |
| `autonoetic_worker_events_total` | counter | event_type, consumer, outcome (`done`, `skipped`, `failed`) | Each consumer's handling of an outbox event. `skipped` = already processed (redelivery) | Dashboard "Worker events" |
| `autonoetic_projection_lag_seconds` | histogram | consumer | From the event's commit to its consumer finishing it | Dashboard "Projection lag p95" |
| `autonoetic_dead_letters_total` | counter | event_type | A task failed after its last retry: the work was not done. Every event type and worker task starts at 0, so the first dead letter after a restart is an increase | DeadLetters |
| `autonoetic_feedback_dead_letters_total` | counter | feedback_type | A feedback event was dead-lettered: its typed handler failed on the first attempt and all 5 retries, so nothing changed and the user sees an error with a retry (REQ-4.17-07). Every feedback type starts at 0 | FeedbackDeadLetters |
| `autonoetic_outbox_backlog` | gauge | – | Committed outbox events not yet published | Dashboard |
| `autonoetic_outbox_oldest_unpublished_seconds` | gauge | – | Age of the oldest unpublished event (0 when none) | OutboxBacklog |
| `autonoetic_outbox_publish_failures_total` | counter | – | Publish attempts that failed (each is retried) | Dashboard |
| `autonoetic_queue_depth` | gauge | queue | Tasks waiting in a Celery queue (Redis lists `celery`, `graph` and `maintenance`) | Dashboard "Outbox and queue"; GraphBacklogNotDraining (`graph`) |
| `autonoetic_scheduled_job_runs_total` | counter | kind, status (`queued`, `missed` when claimed; `succeeded`, `skipped`, `retried`, `failed`, `duplicate` when run) | Scheduled job runs (MVP3 M3-01). `skipped` = no handler registered for the kind yet; `duplicate` = a redelivered message for a run already started or finished; `failed` = attempts spent (also a dead letter, `scheduled_job`) | Dashboard; [scheduled jobs](scheduled-jobs.md) |
| `autonoetic_scheduled_job_dispatches_total` | counter | outcome (`sent`, `send_failed`) | Runs the scheduler sent to queue `maintenance`. A failed send leaves the run queued in PostgreSQL; it is sent again after `redispatch_after_s` | Dashboard; [scheduled jobs](scheduled-jobs.md) |
| `autonoetic_scheduler_due_lag_seconds` | gauge | – | Age of the oldest due, unclaimed scheduled job after the scheduler's round (0 when none); `/readyz` reports `lagging` above `lag_degraded_s` | `/readyz`; [scheduled jobs](scheduled-jobs.md) |
| `autonoetic_webhook_deliveries_total` | counter | webhook (`google`, `pubsub`), outcome (`sync_requested`, `accepted`, `duplicate`, `unknown`, `ignored`, `rejected`, `invalid`, `unavailable`, `disabled`) | Push notifications (MVP2 11). `rejected` = 401 (wrong channel token, or an invalid Pub/Sub token), audited; `unknown` = 404; `ignored` = a Gmail push for a mailbox not watched, acknowledged; `unavailable` = 503, Google's keys unreachable | Dashboard; runbook [push channel renewal failure](../runbooks/push-channel-renewal-failure.md) |
| `autonoetic_push_channel_operations_total` | counter | provider, operation (`open`, `renew`, `stop`), outcome (`ok` or the error code) | Watch channels opened, renewed and stopped at Google (worker) | Dashboard; runbook [push channel renewal failure](../runbooks/push-channel-renewal-failure.md) |
| `autonoetic_graph_degraded_total` | counter | operation, reason (`disabled`, `unavailable`) | Graph repository calls answered without Neo4j (MVP2 3): the capability flag is off, or Neo4j is down, slow or refused the login. After a failure the repository skips Neo4j for `AUTONOETIC_NEO4J_RETRY_AFTER_S`, and those calls count too | Dashboard (with the graph on) |
| `autonoetic_graph_tenant_mismatches_total` | counter | – | Graph records dropped because they carried another user's ID. Stays 0 unless the graph is corrupt; any increase is a possible cross-user exposure (ADR 006) | Isolation review |
| `autonoetic_graph_revalidation_drops_total` | counter | – | Graph IDs PostgreSQL did not confirm for the caller (stale projection, deleted, or not the caller's) | Dashboard (with the graph on) |
| `autonoetic_graph_projection_items_total` | counter | outcome (`written`, `removed`, `pending`) | Graph nodes and edges handled by the projector (MVP2 3). `pending` = left in `projection_status` for the drain because Neo4j was off or down | Dashboard "Graph projection items" |
| `autonoetic_graph_projection_backlog` | gauge | — | Graph items pending in `projection_status`, not yet written to Neo4j; set by the scheduler every poll (MVP2 3). Grows while Neo4j is down, drains after | Dashboard "Graph projection backlog"; GraphBacklogNotDraining; runbook `neo4j-rebuild-and-reconciliation.md` |
| `autonoetic_graph_fallback_traversals_total` | counter | reason (`disabled`, `unavailable`) | Graph traversals answered by the bounded PostgreSQL fallback instead of Neo4j (MVP2 3, TC-4.8-04); those results carry the `graph_unavailable` flag | Dashboard "Graph fallback traversals" |
| `autonoetic_reconciliation_runs_total` | counter | store (`chroma`, `neo4j`), outcome (`succeeded`, `skipped`, `failed`) | Reconciliation runs of a derived store for one user (worker; nightly since MVP2 3). `skipped` = already reconciled tonight (scheduler restart or redelivery) | Dashboard; runbook [reconciliation drift](../runbooks/reconciliation-drift.md) |
| `autonoetic_reconciliation_drift_ratio` | histogram | store | Drift found by each run: `(missing + stale + orphaned) / (checked + orphaned)`, from the run's `reconciliation_runs` row (REQ-4.8-10). Buckets 0, 0.001, 0.005, 0.01, 0.05, 0.1, 0.5, 1 | ReconciliationDrift (runs above the 0.005 bucket) |
| `autonoetic_reconciliation_deleted_orphans_total` | counter | store | Orphans whose source item was deleted (by the user or at the provider) or is gone: deletion residue that reconciliation removed | ReconciliationDrift |
| `autonoetic_eval_regressions` | gauge | world | In the latest recorded evaluation run of each condition: tracked metrics that dropped against the run before, plus invariants (errors, E12, E13) that are not zero. Same metrics and tolerance as the nightly comparison | EvaluationRegression |

The client library adds process metrics (`process_*`, `python_gc_*`) on the API, relay and scheduler.

Only the relay updates the outbox and queue gauges. The API and the scheduler define them too and report 0, so the alert and the dashboard take the maximum across processes.

## Alerts

Rules: `infra/observability/alerts.yml`. Tests: `infra/observability/alerts.test.yml`, run by `promtool test rules` in the `observability` CI job. Each rule fires on its synthetic failure, and stays quiet on a healthy series. Thresholds are provisional until TBD-1 hardware.

| Alert | Condition | Severity |
|---|---|---|
| ApiServerErrors | 5xx share above 2% for 5 minutes | page |
| OutboxBacklog | oldest unpublished event older than 2 minutes, for 5 minutes | page |
| DeadLetters | any new dead letter in 15 minutes | page |
| FeedbackDeadLetters | any feedback event dead-lettered in 15 minutes (REQ-4.17-07); the events are `handler_status = 'dead'` in `feedback_events`, with `last_error` naming the exception class | page |
| EvaluationRegression | any regression in the latest recorded evaluation run | ticket |
| FirstTokenSlow | first-token p95 above 3 s for 15 minutes (PERF-03) | ticket |
| ReconciliationDrift | a reconciliation run in the last day found drift above 0.5% (provisional), or any orphan of deleted data, per store (MVP2 3, REQ-4.8-10); runbook [reconciliation drift](../runbooks/reconciliation-drift.md) | page |
| GraphBacklogNotDraining | the graph backlog or queue `graph` has not been empty for 30 minutes (provisional): Neo4j or the graph worker is down (MVP2 3); runbook [Neo4j rebuild and reconciliation](../runbooks/neo4j-rebuild-and-reconciliation.md) | ticket |

MVP 1 has no notification channel for alerts: they show on Prometheus's Alerts page (`http://127.0.0.1:19090/alerts`). The nightly evaluation workflow keeps its own failure as the CI alert (MC2).

## Trace and run IDs in logs

- Every API request has a trace ID. It is the caller's `X-Trace-Id` when that is a plain token of 8–64 characters; otherwise it is a new ID. The response returns it in `X-Trace-Id`.
- Outbox events committed during the request carry the same trace ID (`outbox_events.trace_id`). The worker handles each event under its trace, so the events the worker writes carry it too. One ID therefore follows an upload through parsing, projection and extraction.
- While an answer runs, the run's ID is set as well.
- The API (outside tests), the worker, the relay and the scheduler write JSON lines with these fields: `at`, `level`, `logger`, `message`, `trace_id`, `run_id`, and `error` (the exception's class name only, never its text).
- Three kinds of line carry the IDs, and all of them hold codes only (never a question, a title or an item ID):

| Logger | When | Message |
|---|---|---|
| `autonoetic.access` | each API response | `POST /api/v1/documents 201 380ms` (method, route template, status, time). It replaces uvicorn's access log, which is off (`--no-access-log`) because it shows the raw path |
| `autonoetic.workers.dispatch` | each consumer that handles an event | `parser handled source_item.changed (lag 2115 ms)`, or a warning when it fails |
| `autonoetic.api.routes_chat` | each answer run, with its `run_id` | `answer run abstained reason=not_stated grounding=not_checked trigger=user 247ms` |

To follow one upload: `docker compose logs api worker | grep <trace ID>`.

## Running it

```
docker compose -f infra/compose/compose.yaml --profile memory --profile observability up -d --build
```

- Prometheus: `http://127.0.0.1:19090`. Grafana: `http://127.0.0.1:13000`, with the "Autonoetic overview" dashboard as the home page. Both bind to this machine only.
- Grafana has no login form; anonymous viewers can read only. The dashboard is provisioned from `infra/observability/grafana/dashboards/autonoetic-overview.json` and cannot be edited in the UI. Change the file instead.

## Latency (TC-PERF-01, MVP 1 rows)

See [latency-mvp1.md](latency-mvp1.md) for E26 by stage against PERF-01 to PERF-04.
