# MVP2 3 — Neo4j projector, reconciliation, fallback and deletion

| Field | Value |
|---|---|
| Epic | MVP2 3 (mvp2/README.md §8; REMAINING_WORK_PLAN.md R5) |
| Status | Built and tested against testcontainers; runbook walked through on the Compose stack on 2026-12-15 (three fixes, one new alert) |
| Code | `ff38742`, `2064d1f`, `4d0a358`, `123b25f`, `94123f9`, `a889562` and the docs commit, on `claude/rayyan-r5-graph-c94f19` (local, not pushed) |
| Migration | `0032_projection_status`, `down_revision = "0034_agent_runs"` (forward-only) |
| Data | Synthetic only: the integration tests' scripted worlds; no model host was called (oracle and scripted extraction, stub embedder) |

Requirements: REQ-4.8-08 to -11, REQ-4.3 (re-embed), E12. Test Plan cases: TC-4.8-04, TC-4.3-06. Earlier progress on the repository and the Compose service: `neo4j-progress.md`.

## What was built

- **Projector with version checks** (`projection/graph/projector.py`, `source.py`): the canonical graph of a user (people, organisations, projects, topics, events, documents, commitments; works-on, member-of, supervises, attends, organises, mentions, about-topic, evidenced-by, owes) is read from PostgreSQL by one reader shared with reconciliation and the fallback. Each node and edge has a `projection_status` row (row version + SHA-256 fingerprint, RLS per user): unchanged items are not written, changed ones are re-written, removed ones are deleted. A per-user advisory lock serialises projections. With Neo4j off or down the items are recorded `pending`: the durable backlog.
- **Reconciliation, rebuild, backfill** (`projection/graph/reconcile.py`, `admin.py`): nightly reconciliation of store `neo4j` (missing, stale, orphaned; drift recorded in `reconciliation_runs`); full rebuild per user; `autonoetic-admin backfill --store neo4j [--user …]` and `--store chroma --reembed` (re-embeds into the new model's collection and retires the old ones).
- **PostgreSQL fallback** (`retrieval/graph.py`): bounded breadth-first traversal (≤ 2 hops) over the same canonical graph, same result shape as Neo4j, flagged `graph_unavailable`; every ID from either path is revalidated in PostgreSQL under RLS.
- **Deletion** (`deletion/graph.py`): document, calendar-event and person deletion remove graph nodes and record their residue. With Neo4j down the residue is **unknown** (counted as 1 in E12) and the request completes only once the drain verifies zero (audit `deletion.graph_verified`).
- **Sync-role listing** (migration 0032): `sync_user_ids()`, `projection_pending_users()`, `projection_backlog()`, SECURITY DEFINER, executable by `connector_rw` only. The nightly job no longer lists users through the evaluation login (which saw synthetic users only); `AUTONOETIC_RECONCILE_DIRECTORY_URL` is gone.
- **Graph worker and queue**: Celery queue `graph`, Compose `graph-worker` (world-model profile, concurrency 1); the relay copies graph-relevant events there when the graph is on; the scheduler requests a drain per user with a backlog (at most once a minute per user). Gauge `autonoetic_graph_projection_backlog`, graph queue depth, Prometheus scrape job and eight Grafana panels (graph backlog, degraded calls, fallbacks, projection items, reconciliation runs, drift, deleted-data orphans). Neo4j pinned by digest in Compose and the tests, and added to the CI image scan: first `5.26.28-community` (`sha256:ff32db30…d357`), since 2026-12-15 `5.26.35-community-ubi10` (`sha256:2f1ba7b2…924c`; see below).
- **Docs**: runbook `mvp1/docs/runbooks/neo4j-rebuild-and-reconciliation.md`; ADR 006 accepted; SETUP.md (graph worker, backfill); metrics catalogue.

## What was run (2026-12-13, this PC, testcontainers: PostgreSQL 16, Chroma 1.5.9, Neo4j 5.26.28)

| Check | Result |
|---|---|
| `ruff check`, `ruff format --check` (backend) | clean |
| `mypy autonoetic` | no issues, 260 files |
| Cypher lint | 365 files, no Cypher outside `GraphRepository`, all scoped |
| Unit tests (`tests/unit`) | 598 passed |
| `test_graph_projection.py` + `test_graph_deletion.py` | 7 passed (120 s) |
| `test_graph_reconciliation.py` + `test_graph_fallback.py` + `test_metrics.py` | 11 passed (124 s), after the last code commit |
| `test_graph.py` (repository: constraints, isolation, degradation, Neo4j stopped mid-run), with the digest-pinned image | 9 passed (120 s) |
| `test_graph_deletion.py` + `test_deletion.py` + `test_identity_api.py` + two `test_memory.py` deletion tests | 15 passed (152 s) |
| `test_reconciliation.py` + `test_isolation.py` | 114 passed, 1 failed (a test-data bug in the new sync-listing test: missing `updated_at`); fixed, the test re-run alone: passed |
| `docker compose … --profile world-model --profile observability config` | valid; 13 services incl. `graph-worker` |

Done-when criteria, and the tests that show them:

| Criterion | Shown by |
|---|---|
| Ingestion works with Neo4j off | `test_ingestion_works_with_neo4j_down_and_the_backlog_drains` (parse, extraction, Chroma ran; backlog recorded; the drain listing finds the user; drain projects it; backlog 0), `test_with_the_capability_off_nothing_is_written_or_recorded` |
| Rebuild equals incremental | `test_a_rebuild_equals_the_incremental_graph` (after merge, unmerge, correction and document deletion: rebuilt graph = incremental graph = canonical snapshot) |
| Every returned ID revalidated | `test_every_returned_id_is_revalidated` (fallback and Neo4j paths drop stale, deleted and foreign IDs), `test_graph.py::test_returned_ids_are_revalidated_in_postgresql` |
| Isolation covers Neo4j | `projection_status` in `test_isolation.py` (RLS per user, eval sees synthetic only); `test_graph.py` (canonical IDs unique per label across users, `$user_id` on every query); Cypher lint |
| E12 = 0 including Neo4j | `test_a_deleted_document_leaves_no_graph_residue`, `test_a_deleted_person_leaves_no_graph_residue`; `neo4j: 0` in every residue report of `test_deletion.py` and `test_memory.py`; unknown residue never reads 0 (`test_with_neo4j_down_a_deletion_waits_for_the_graph`, `test_a_person_deleted_while_neo4j_is_down_is_verified_later`) |
| TC-4.8-04 graph-down fallback | `test_neo4j_down_falls_back_with_the_flag`, `test_the_fallback_returns_what_neo4j_returns`, `test_hops_are_bounded` |
| TC-4.3-06 re-embed | `test_reembed_moves_every_chunk_to_the_new_model_and_retires_the_old` (stub embedder, two dimensions) |

## Runbook walk-through on the Compose stack (2026-12-15)

`mvp2/rayyan` at `455a75b` plus the fixes below, on this PC. A separate Compose project
(`-p autonoetic-walkthrough`) with its own env file copied from `mvp1/.env.example`
(throwaway secrets, host ports 25432, 26379, 28001, 28010, 27474, 27687, 29091, 23001), so
the user's `autonoetic` stack was not touched. Profiles `world-model` and `observability`;
services postgres, redis, migrate, api, chroma, neo4j, worker, graph-worker, relay,
scheduler, prometheus, grafana (the web app was not built). Models and embeddings were the
stubs. Data: one synthetic account (`data_class` synthetic) and four DEV-01 documents
uploaded through the API (`group-minutes`, `meeting-notes-1`, `fyp-proposal`,
`hackathon-flyer`). Torn down with `down -v` afterwards.

The PC had about 2.6 GB of memory commit free, and the Docker Desktop VM stopped three times
during the run (every container exited 255; Docker's log shows `wsl-bootstrap` exiting). The
stack was therefore run with less memory through a walk-through-only override: Neo4j heap
256m to 512m and page cache 64m, worker concurrency 1. The runbook steps do not depend on
those values.

| Step | What was done | What was seen |
|---|---|---|
| Graph off | Upload with `AUTONOETIC_GRAPH_ENABLED=false` | Parsed, projected to Chroma, extraction ran; no `projection_status` rows; graph worker idle |
| Turn the graph on | Set the flag, `docker compose restart api relay scheduler` | **The API still had `false`**: `restart` keeps the old environment. `up -d` recreated the services with `true`. SETUP.md and the runbook now say `up -d` |
| Reconciliation | The scheduler requests every user's reconciliation at start (after 02:00 UTC) | First attempts failed while Neo4j was starting (`reconciliation_runs_total{store="neo4j",outcome="failed"}` 5, retried); then `reconciliation_runs` (store `neo4j`): checked 1, missing 1, repaired 1 (the document uploaded with the graph off) |
| Projection | Upload with the graph on | The relay copied the events to queue `graph`; the graph worker ran `handle_graph_event` → `graph_projector`; `projection_status` 2 projected; Neo4j 2 `Document` nodes |
| Prometheus | Targets page | `api`, `worker`, `graph-worker`, `relay`, `scheduler` all up |
| Rebuild | `run --rm graph-worker … autonoetic-admin backfill --store neo4j --user <id>`, then without `--user` | `written=2` both times (17 s with the container start); without `--user` the user was listed through `sync_user_ids()` |
| Neo4j down | `stop neo4j`, upload a document, delete the first one | Upload parsed as usual. Diagnosis SQL: 2 nodes pending. `autonoetic_graph_projection_backlog` 2 at the next scheduler poll. Deletion: request `partially_failed`, `neo4j` task `failed` with `GraphUnavailableForDeletionError: unavailable` (the runbook said `pending` / `graph_unavailable`). The worker retried `deletion.requested` and dead-lettered it after about a minute: **DeadLetters did not fire** (fixed, below). Degraded calls: `delete_nodes` 6, `residue` 6, `node_versions` 5 |
| Neo4j back | `start neo4j` (down 3 min) | Healthy after 36 s; the next drain wrote the pending item 3 s later; PostgreSQL backlog 0, the deletion `completed` with audit `deletion.graph_verified` 1 s after that; the gauge 0 at the next scrape. Neo4j: 2 `Document` nodes, the deleted one gone |
| Graph worker down | `stop graph-worker`, upload a document | Queue `graph` depth 2, **backlog gauge 0** (nothing was tried, so nothing is pending), target `graph-worker` down, no alert. After `start graph-worker` the queue emptied within 30 s and the document was projected |
| Grafana | Provisioned dashboard, panels 11–21 queried through Grafana's data source API | Dashboard "Autonoetic overview" and the Prometheus data source present; every graph panel returned data (backlog panel peaked at 2 during the outage; degraded calls 5.3 in the last hour) |
| Lost volume | `rm -s -f neo4j`, remove the volume, `up -d neo4j`, backfill every user | Empty Neo4j started; backfill `written=3`. The VM stopped right after, before the node count was read |

### Found and fixed

- **The workers did not survive a container restart.** After the first VM stop, `worker` and
  `graph-worker` exited at start with `PermissionError: /tmp/prometheus/gauge_max_1.db`.
  Reproduced with a plain `docker restart`: Docker remounts a tmpfs that has no mode as root
  0755, and the app user (10001) can no longer write its multiprocess metrics files. Compose
  now states `/tmp/prometheus:mode=1777` for both workers; after the change, `docker restart`
  of both workers left them running.
- **DeadLetters missed the first dead letter.** `autonoetic_dead_letters_total{event_type}`
  was created at 1 by the first dead letter, so `increase()` read 0 and the alert stayed
  quiet. Every event type and worker task now starts at 0 (`metrics.py`, as the
  reconciliation metrics already did), with a unit test.
- **The runbook's commands did not run from `mvp1/`** (no `-f`, no `--env-file`); they now
  match SETUP.md. It also described the deletion task wrongly, said the backlog grows when
  the graph worker is down (it does not: the queue does), and did not mention the
  dead-lettered deletion or a damaged volume after an abrupt stop (on this PC Neo4j's
  `ServerIdMarshal` read hit EOF after the first VM stop, and the volume had to be
  recreated). All corrected.

### Backlog alert: added

The walk-through showed two ways for the graph to fall behind with nothing raised. With the
graph worker down the backlog gauge stays 0 and only queue `graph` grows. With Neo4j down
the backlog grows on the dashboard only, and deletions done meanwhile stay unverified. New
rule **GraphBacklogNotDraining** (`infra/observability/alerts.yml`, ticket):
`max(autonoetic_graph_projection_backlog) > 0 or max(autonoetic_queue_depth{queue="graph"}) > 0`
for 30 minutes (provisional). It is a ticket, not a page, because answers keep working on the
fallback. `alerts.test.yml` has three cases: Neo4j down 48 minutes, graph worker down, and a
healthy short outage and busy queue. `promtool check rules` and `promtool test rules`
(prom/prometheus v3.5.0, as in CI) both pass.

Checks after the fixes: backend ruff check and ruff format --check clean on the changed
files, mypy clean (297 files), unit tests 655 passed, `docker compose … config` valid.

## What is left

- **Neo4j image scan (done 2026-12-15).** Its first CI run (PR #41) failed: `5.26.28-community` had 546 HIGH/CRITICAL findings with a fix (about 520 in `linux-libc-dev`, about 25 in Debian base packages, about 22 in bundled Java libraries). Scanned locally with CI's settings (Trivy 0.77.0, HIGH/CRITICAL, unfixed ignored): `5.26.35-community` (Debian trixie) had 1 (`libzstd1`), `5.26.35-community-ubi10` (Red Hat UBI 10) had 0. The pin moved to `5.26.35-community-ubi10`, which has the same `tini` and `/startup/docker-entrypoint.sh` the Compose service uses; no waiver was needed.
- The full backend integration suite, the eval suite and the world-generator suite were not run here (coordinator runs them after merging).
- Graph retrieval in answers (the graph retriever in the answer pipeline) and the C−graph ablation are later MVP 2 work; this epic provides the traversal and its fallback.
- `deletion/graph.py`'s module docstring still says the `neo4j` task stays `pending` with error `graph_unavailable`; the stack shows `failed` with `GraphUnavailableForDeletionError: unavailable` (behaviour is right, the text is not). The runbook now says what the stack shows.
- Not covered by the walk-through: graph traversals and their fallback (no API path traverses the graph yet), people and relationship edges (the stub extractor proposes no entities, so the graph held Document nodes only), the 02:00 UTC nightly (reconciliation ran from the scheduler's start-up request instead) and the web app.
