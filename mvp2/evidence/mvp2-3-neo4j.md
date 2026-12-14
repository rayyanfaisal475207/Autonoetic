# MVP2 3 — Neo4j projector, reconciliation, fallback and deletion

| Field | Value |
|---|---|
| Epic | MVP2 3 (mvp2/README.md §8; REMAINING_WORK_PLAN.md R5) |
| Status | Built and tested against testcontainers; not yet run on the Compose stack; CI not run (branch local) |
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

## What is left

- Not run on the Compose stack: the `graph-worker` service, relay copy to queue `graph`, scheduler drain and Grafana panels are tested in unit and integration tests only. A walk-through of the runbook on the world-model profile is due.
- **Neo4j image scan (done 2026-12-15).** Its first CI run (PR #41) failed: `5.26.28-community` had 546 HIGH/CRITICAL findings with a fix (about 520 in `linux-libc-dev`, about 25 in Debian base packages, about 22 in bundled Java libraries). Scanned locally with CI's settings (Trivy 0.77.0, HIGH/CRITICAL, unfixed ignored): `5.26.35-community` (Debian trixie) had 1 (`libzstd1`), `5.26.35-community-ubi10` (Red Hat UBI 10) had 0. The pin moved to `5.26.35-community-ubi10`, which has the same `tini` and `/startup/docker-entrypoint.sh` the Compose service uses; no waiver was needed.
- The full backend integration suite, the eval suite and the world-generator suite were not run here (coordinator runs them after merging).
- Graph retrieval in answers (the graph retriever in the answer pipeline) and the C−graph ablation are later MVP 2 work; this epic provides the traversal and its fallback.
- No alert on a backlog that does not drain; the dashboard shows it. Add one if the stack walk-through shows it is needed.
