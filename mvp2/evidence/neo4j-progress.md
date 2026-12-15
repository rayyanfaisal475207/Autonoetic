# MVP2 3 — Neo4j infrastructure (lane P): progress

| Field | Value |
|---|---|
| Epic | MVP2 3 — Neo4j as a rebuildable projection (C15), infrastructure part |
| Branch | `mvp2/neo4j` (worktree `.worktrees/neo4j`), on `main` at `6620fc2` |
| SRS | REQ-4.8-08 to -11 (REQ-4.8-10 for Chroma), OTH-06; ADR 006 |
| Not in this branch | The projector, the Neo4j side of reconciliation, rebuild/backfill, the PostgreSQL fallback traversal and the Neo4j deletion cascade: they need MVP2 1 and 2 (lane B) |

## Done

| Commit | Message | What |
|---|---|---|
| `cc3dd93` | `chore(infra): add Neo4j to the world-model Compose profile` | Compose `world-model` profile with Neo4j 5 Community; `.env.example`, `SETUP.md` |
| `7505646` | `feat(graph): add tenant-scoped graph repository and Cypher lint` | `GraphRepository`, constraints and indexes, revalidation, degraded results, Cypher lint + CI step, settings flag, metrics, Neo4j testcontainer tests, ADR 006 |
| `6698bd3` | `feat(projection): schedule nightly reconciliation with a drift metric and alert` | Nightly per-user Chroma reconciliation, drift per store, deleted-data orphans, `ReconciliationDrift` alert, runbook, Neo4j hook |
| (this commit) | `test(security): extend isolation suite to the graph repository` | Four graph tests in the isolation suite; this file |

## What was built

**Compose (`world-model` profile).** `neo4j:5.26.28-community` (pinned patch tag; the digest is recorded at `mvp2-rc1`), host ports `127.0.0.1:57474` (browser) and `127.0.0.1:57687` (Bolt), volume `neo4jdata`, `cypher-shell` health check, memory budget 512 MB–1 GB heap + 512 MB page cache, usage reports off. Every `foundation`/`memory` service is also in `world-model`, so the profile is additive. Nothing depends on Neo4j: the API and worker start and work with it stopped. `AUTONOETIC_GRAPH_ENABLED` (default `false`) and the Neo4j URL and credential reach the API and worker through the `x-graph-env` anchor. Validated with `docker compose ... config` only; the image was started once with plain `docker run` (not the `autonoetic` project) to check the entrypoint guard and the health check, then removed.

**`GraphRepository`** (`autonoetic/projection/graph/`), official driver `neo4j==6.4.1`:

- the only module with Cypher and the only importer of `neo4j`; every data query matches on `$user_id`, injected from the method's argument; labels and relationship types come from closed enums (§7.4 vocabulary);
- `ensure_schema()`: `canonical_id` uniqueness constraints per label **and per relationship type** (supported by Community 5.26), `user_id` indexes on every label and type; run at worker start (best effort);
- writes for the projector: `upsert_node`/`upsert_edge` (MERGE on `canonical_id` + `user_id`, `row_version` check: an older version is ignored as `stale`; an edge needs both endpoints of the same user), `delete_nodes`, `delete_edges`, `delete_user` (batched);
- reads: `neighbours` (1–2 hops, only current claims unless asked, every node and relationship on the path must be the user's), `node_versions`/`edge_versions` (reconciliation input), `residue` (E12 input), `schema_names`, `health`;
- returned IDs are `GraphRef` (unverified); `revalidate_refs` checks them in PostgreSQL under RLS (entities, calendar events, source items, commitments);
- records carrying another `user_id` are dropped and counted;
- **degraded, never failing**: flag off → `disabled`; Neo4j down, slow, wrong credential or missing database → `unavailable`, after one connection timeout (5 s), then Neo4j is skipped for 15 s; query bugs still raise; a write naming another tenant's canonical ID raises `GraphConflictError` (constraint), never merges.

**Cypher lint** (`python -m autonoetic.projection.graph.cypher_lint`, CI step "Cypher lint" in the `python` job): AST scan of `services/backend/autonoetic`, `eval`, `tools`, `packages` (test folders excluded); fails on Cypher outside the repository, on a repository query without `$user_id` (schema statements excepted) and on a `neo4j` import elsewhere.

**Nightly reconciliation (REQ-4.8-10, Chroma).** The scheduler requests one `autonoetic.reconcile_nightly` task per user once a UTC day from `AUTONOETIC_RECONCILE_NIGHTLY_HOUR_UTC` (default 02); the worker runs every store's reconciler, skipping a store already reconciled for the user in the last 20 h (restart, redelivery). Each run is recorded in `reconciliation_runs` (existing columns; no migration) and in Prometheus: drift per store `(missing + stale + orphaned) / (checked + orphaned)` as a histogram, deleted-data orphans as a counter. `ReconciliationDrift` (sixth MC6 rule, page) fires when a run's drift is above 0.5% or any orphan belonged to deleted data. The **Neo4j hook**: `nightly_reconcilers(..., graph)` takes the repository already; the projector adds its `StoreReconciler` (`store = "neo4j"`) there and recording, drift, metrics and alert apply unchanged.

## Tests and runs

Every commit's exact tree was checked in a separate clone with the full CI set: ruff (check and format), mypy (all five packages), the Cypher lint, `requirements.txt` and contract drift, the OpenAPI check, every package's unit tests, and the backend and eval integration suites (testcontainers: PostgreSQL 16, Chroma 1.5.9, Neo4j 5.26.28).

| Tree | Backend unit | Backend integration | Contracts | Mock providers | World generator | Eval unit / integration | Other |
|---|---|---|---|---|---|---|---|
| `6620fc2` + commit 1 | 432 | 458 | 60 | 62 | 231 | 41 / 8 | `docker compose config` (memory, world-model) |
| + commit 2 | 456 | 467 | 60 | 62 | 231 | 41 / 8 | Cypher lint 289 files |
| + commit 3 | 462 | 470 | 60 | 62 | 231 | 41 / 8 | promtool: 6 rules, all rule tests pass |
| + commit 4 | 462 | 474 | 60 | 62 | 231 | 41 / 8 | |

All passed; no failures or skips. New tests:

- `tests/unit/test_cypher_lint.py` (9): the codebase passes; Cypher outside the repository, unscoped repository queries and `neo4j` imports elsewhere fail; SQL and prose do not.
- `tests/unit/test_graph_repository.py` (15 cases): every query carries the caller's `$user_id`; flag off is `disabled`; six failure kinds degrade and the repository then skips Neo4j; query bugs and constraint conflicts raise; foreign records are dropped; inputs outside the vocabulary are refused before any query.
- `tests/unit/test_nightly.py` (6): drift ratio, once-a-UTC-day schedule, retry after a failed listing, off without a directory login.
- `tests/integration/test_graph.py` (9, Neo4j container): constraints and indexes for every label and type, uniqueness per label, version checks, edges and bounded traversal, deletion residue, PostgreSQL revalidation, flag off, unreachable server (degrades in under 10 s), server stopped mid-run (degrades) and restarted (data back).
- `tests/integration/test_reconciliation.py` (3): drift recorded per store and run once a night, deleted-data orphans counted (excluded not), the directory login lists users and the sync role cannot.
- `tests/integration/test_isolation.py` (+4): tenant isolation of graph reads and writes, every query scoped, planted cross-tenant data never followed and dropped by revalidation.

## Decisions

1. **`NEO4J_PASSWORD` is not `:?`-required in Compose.** Compose checks required variables across every profile, so `:?` would break `--profile memory` for anyone without the variable (checked with a probe file). Instead the service's entrypoint refuses to start with an empty password and prints "set NEO4J_PASSWORD in mvp1/.env"; only that service stops.
2. **Listing users for the nightly job without a migration.** RLS hides other users from the sync role (by design), and only the identity session may add a migration tonight. The scheduler reads `users.id` through a separate read-only login, `AUTONOETIC_RECONCILE_DIRECTORY_URL`, set in Compose to the **evaluation login** (`eval_ro`), which sees synthetic users only; MVP 2 holds synthetic data only (§11). Unset, nightly reconciliation is off and the scheduler logs it. **Follow-up:** the planned `graph_projection` migration (§7.2) should add a SECURITY DEFINER function for the sync role (as `claim_due_syncs` does) and the directory switches to it; until then real users would not be listed. **Done** with migration 0032 (`sync_user_ids()`); see `mvp2-3-neo4j.md`.
3. **Transport for the nightly request**: a Celery task sent by the scheduler, not an outbox event, so no new `EventType` (contracts unchanged). Losing it in Redis costs one night; the dedupe window makes retries and restarts harmless. A run that fails after its last retry counts as a dead letter with event type `reconcile_nightly`.
4. **"Orphan of deleted data"** = an orphan vector whose source item is `deleted` or `deleted_at_provider`, or no longer exists, or has no provenance. Orphans of `excluded` items (Stop and Exclude) are removed but are not deleted data.
5. **Drift denominator** `checked + orphaned` keeps drift in [0, 1] and counts orphans when PostgreSQL holds nothing.
6. **Alert severity `page`** for the one rule, because a deleted-data orphan is a privacy invariant; drift alone would be a ticket, but the plan asks for one sixth rule.
7. **Canonical table per label for revalidation** (the projector must write to it): Person, Organization, Project, Course, Topic → `entities`; Event → `calendar_events`; Document → `source_items`; Commitment → `commitments`.
8. **Graph-worker service and `graph` queue** are not added: they have nothing to run until the projector exists. The projector session adds them with its consumer.
9. **ADR 006** written as *Proposed*; the A25 isolation design is a section of it rather than a new ADR number, to avoid colliding with numbers other sessions may take tonight.

## Open items

- Projector, Neo4j reconciler (the hook above), `autonoetic-admin backfill --store neo4j`, PostgreSQL fallback traversal, deletion cascade and E12 including Neo4j, Neo4j-off ingestion test: lane B, after MVP2 1–2.
- SECURITY DEFINER user listing for the sync role in the `graph_projection` migration (decision 2).
- `graph-worker` Compose service and the Celery queue `graph`.
- Grafana panels for the graph and reconciliation metrics.
- Image digest of `neo4j:5.26.28-community` at `mvp2-rc1`; add the image to the CI image scan (§10.3 `security`).
- The §16 tracker row is not edited here (overnight rule); update it when merging.
