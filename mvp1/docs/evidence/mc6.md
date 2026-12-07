# Evidence — MC6 Metrics, dashboards and alerts

| Field | Value |
|---|---|
| Epic | MC6 — Metrics, dashboards and alerts (mvp1/README.md §7, Phase 4) |
| Lane | P |
| SRS | QUAL-10, PERF-01 to PERF-04, PERF-13 |
| Test case | TC-PERF-01 (MVP 1 rows) |
| Status | **Done.** The API and the three background processes serve Prometheus metrics with code-only labels. Each answer run records its retrieval and first-token times. JSON log lines carry a trace ID from the API request through the outbox to the worker, and the run ID during an answer. An `observability` Compose profile runs Prometheus and Grafana with a provisioned dashboard and five alert rules. A live local run fed every panel, and the rules fire in `promtool` tests. The latency report lists API, retrieval, first token and answer p95 against PERF-01 to PERF-04 (provisional). |
| Recorded | 2026-12-07 |
| Final commit verified | `a49e448` |

## What was delivered

| Commit | Module |
|---|---|
| `46566e5` | **Metrics and trace IDs** (QUAL-10, PERF-13).<br>• `autonoetic/metrics.py`: request counts and latency by route template; answer stages; grounding failures; model calls, latency and tokens by route; worker events and projection lag by consumer; dead letters; outbox backlog and oldest-event age; Celery queue depth; and the evaluation-regression gauge, read from the recorded `eval_runs` with the nightly comparison's rules.<br>• The API serves `GET /metrics` (not in the OpenAPI description; off with `AUTONOETIC_METRICS_ENABLED=false`). The worker (prefork, multiprocess mode on a tmpfs), the relay and the scheduler serve their own on ports 9101–9103.<br>• Trace IDs: the API accepts a caller's `X-Trace-Id` only if it is a plain token (otherwise it makes a new one) and returns it. Outbox events committed during the request carry it. The worker handles each event under its trace, so the events it writes carry it too.<br>• JSON log lines (`at`, `level`, `logger`, `message`, `trace_id`, `run_id`, `error` as the exception class only) from the API (outside tests), the worker, the relay and the scheduler. Each API response writes one access line by route template; uvicorn's own access log is off because it shows the raw path. The worker writes one line per consumer per event. |
| `137f63c` | **Stage timing** (PERF-02, PERF-03).<br>• Migration 0024 adds `agent_runs.retrieval_ms` and `first_token_ms` (non-negative).<br>• The chat stream records retrieval, the first answer content sent (a claim or the abstention), and the whole answer. It observes the three histograms and counts partial and unsupported grounding. One log line per run carries its `run_id`.<br>• The evaluation harness reports `e26_retrieval_ms_p50/p95`, `e26_first_token_ms_p50/p95` and `e26_api_ms_p95` (every replay request except answers), and the report shows them in the cost table.<br>• The API client is regenerated (`AgentRunOut` has both fields). |
| `a822288` | **Observability profile.**<br>• `prom/prometheus:v3.5.0` and `grafana/grafana:12.1.0` (pinned), on `127.0.0.1:19090` and `127.0.0.1:13000`.<br>• Grafana: anonymous viewers, read-only, no login form, no analytics. The "Autonoetic overview" dashboard (13 panels) is provisioned as the home page.<br>• Alert rules: ApiServerErrors, OutboxBacklog, DeadLetters, EvaluationRegression and FirstTokenSlow, with `alerts.test.yml`.<br>• A new `observability` CI job runs `promtool check rules` and `promtool test rules` and validates the dashboard JSON. |
| `a49e448` | **Docs.** [metrics.md](../operations/metrics.md): the catalogue, alerts, log lines and how to run it. [latency-mvp1.md](../operations/latency-mvp1.md): the MVP 1 latency report. |

## Done-when (§7) and verification

| Criterion | Result |
|---|---|
| The dashboard shows live data from a local run | 2026-12-07, a separate Compose project (`autonoetic-mc6`, its own volumes, removed afterwards), stub models. A script signed up, uploaded a syllabus with a chosen trace ID, asked three questions and requested an unknown document:<br>• Prometheus: all four targets `up`. Series by route template, including `/api/v1/documents/{item_id}` 404 and `/api/v1/chat/sessions/{chat_session_id}/messages`. Answer stages 3/3/3. Worker events `done` for parser, chroma_projector and extractor. Projection lag. Model calls and tokens for `extraction` and `answer`. Outbox backlog and queue depth.<br>• Every one of the dashboard's 17 queries ran without error against that Prometheus. The stat tiles read 0 on the healthy stack.<br>• Grafana 12.1.0: healthy, the Prometheus data source provisioned, "Autonoetic overview" served with 13 panels.<br>• The scrape held neither the item ID nor the user's email. `/metrics` answered 404 through the web app's proxy. |
| Trace IDs in logs, linked to run IDs | Same run: the chosen trace appeared in the API's access line for the upload and in the worker's three consumer lines (`parser handled source_item.changed (lag 2115 ms)` …). All four outbox events from the upload carried it. Each answer run wrote `answer run abstained reason=… grounding=… trigger=user …ms` with its `run_id`. Integration tests check the same: `test_a_trace_id_follows_an_upload_through_the_outbox_to_the_worker` (access lines by template, without the item ID; worker lines under the trace) and `test_an_answer_reports_retrieval_first_token_and_whole_answer_times` (one line per run, with the run ID and the request's trace, never the question). |
| The alert rules fire in a test | `promtool check rules`: 5 rules. `promtool test rules alerts.test.yml`: SUCCESS. Each rule fires on its synthetic failure and stays silent on a healthy series (12 expectations). On the live stack every rule was `inactive`, health `ok`. |
| The latency report lists API, retrieval, first token and answer p95 against PERF-01 to PERF-04 | [latency-mvp1.md](../operations/latency-mvp1.md). DEV-01, stub models, development laptop, condition C: API 206 ms, retrieval 315 ms, first token 386 ms, answer 568 ms (p95). These are the system's own share. With the tuned Qwen models the answer p95 was 7.9–9.8 s at `03ec949`. Targets stay provisional (TBD-1). |
| Tests | Backend: **209** unit (5 new), **297** integration (4 new MC6 tests, plus timing assertions in the answers test). Eval: **22** unit, **4** integration (eval code unchanged since that run), and the full DEV-01 baseline for the latency report (E12 residue 0). World generator: **58**. Ruff, format, mypy (backend and eval), contract drift, `requirements.txt` and API client drift all clean. Web code is unchanged in MC6 (lint, types and 75 unit tests re-run and passing). |

## Decisions and differences from the plan

- **Trace IDs were not in the logs before MC6.** The plan said they were "already present". The outbox had a `trace_id` column, but nothing filled it from a request, and the processes wrote plain-text logs. MC6 adds both, plus the three kinds of log line that carry the IDs.
- **The live check found two faults the tests had not.** Both are fixed in `46566e5`:
  - the worker's metrics server never started. It cleared the multiprocess directory by removing it, but in Compose that directory is a tmpfs mount point, which cannot be removed. It now empties the directory instead, and a unit test checks this;
  - no log line was written inside a trace, so trace IDs reached the outbox but not the logs. The access, worker and run lines above fix this.
- **Host ports 19090 and 13000, not 5xxxx.** Windows reserves changing blocks of ports above 49152 for Hyper-V. On this machine 59090 fell inside one (58993–59092), and the bind was refused. The other Compose ports keep their values; `.env.example` lists the two new ones.
- **The nightly-regression alert reads recorded runs.** MVP 1 has no Pushgateway. The API's gauge compares the latest two succeeded `eval_runs` per world and condition, using the same metrics and tolerance as the nightly workflow, and caches the result for 60 s. The workflow's own failure stays the CI alert (MC2).
- **First token includes verification.** A claim is shown only after it passes grounding, so the first answer content arrives after generation and checking. This is the time a user waits, and it is the one PERF-03 applies to.
- **No notification channel for alerts in MVP 1.** They show on Prometheus's Alerts page; email or chat delivery comes with the pilot.

## Still open

- First-token p95 with the real models. Rerun the baseline on the evaluation PC with the tuned Qwen routes; the Ollama tunnel was offline on 2026-12-07. If it is over 3 s, PERF-03 needs streaming before verification (an SRS change, to be approved first) or a faster model.
- TC-PERF-01's full profile (1,000 requests per operation) on TBD-1 hardware.
