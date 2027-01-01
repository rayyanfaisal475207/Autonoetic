# Runbook — Neo4j down, graph backlog, rebuild and reconciliation

| Field | Value |
|---|---|
| Owner | Muhammad Rayyan Faisal (`rayyanfaisal475207`) |
| Backup owner | Zarsham Waleed (`zarshamwaleed`) |
| Applies to | The derived graph (MVP2 3, ADR 006): `graph-worker` (Celery queue `graph`), `projection_status`, nightly reconciliation of store `neo4j`, `autonoetic-admin backfill --store neo4j` |
| Last walked through | 2026-12-15, on the Compose stack (`world-model` and `observability` profiles; `mvp2/evidence/mvp2-3-neo4j.md`); before that 2026-12-13, against testcontainers (`tests/integration/test_graph_*.py`) |

PostgreSQL is the only truth; Neo4j is a projection of it and can be dropped and rebuilt at any time (ADR 006). With Neo4j off or down, ingestion and answers keep working: graph traversals fall back to PostgreSQL (≤ 2 hops) and are flagged `graph_unavailable`, and every ID either path returns is revalidated in PostgreSQL under RLS. Nothing in this runbook can show one user another user's data; the risks are a **stale or missing graph** and **unverified deletions**.

Run the commands from `mvp1/`. The graph is on when `.env` has `AUTONOETIC_GRAPH_ENABLED=true`; after changing that value, recreate the services with `docker compose --env-file .env -f infra/compose/compose.yaml --profile world-model up -d` (a `docker compose restart` keeps the old environment).

## How the graph is kept in line

- The outbox relay sends graph-relevant events to queue `graph` as well as the main queue. The graph worker projects the event's user: it loads the user's canonical graph from PostgreSQL, compares each node and edge with `projection_status` (row version + fingerprint) and writes only what changed.
- If Neo4j is off or down, the items are recorded as `pending` in `projection_status`. That table is the durable backlog: the scheduler lists users with pending rows every poll (`projection_pending_users`, sync role only) and requests a drain for each; the drain runs on the graph worker once Neo4j answers again.
- Deletion removes the user's graph nodes in the same request. If Neo4j is down, the request is `partially_failed` and its `neo4j` task stays unverified (`failed`, `last_error` `GraphUnavailableForDeletionError: unavailable`): the residue is **unknown, never zero**, and E12 counts it as 1. The worker retries the `deletion.requested` event a few times (about a minute), then dead-letters it, which raises **DeadLetters**; that is expected during an outage. The drain verifies residue 0 and completes the request (audit `deletion.graph_verified`).
- Nightly reconciliation compares Neo4j with PostgreSQL per user, marks missing, stale and orphaned items pending (the drain repairs them) and records drift in `reconciliation_runs` (store `neo4j`).

## Symptoms and detection

- Grafana "Autonoetic overview": **Graph projection backlog** (`autonoetic_graph_projection_backlog`), **Graph degraded calls**, **Graph fallback traversals**, **Reconciliation runs / drift**, **Deleted-data orphans**.
- `autonoetic_graph_degraded_total{reason="unavailable"}` rising: Neo4j is down, slow or refusing the login. `reason="disabled"`: the flag is off (expected in the `memory` profile).
- Alert **GraphBacklogNotDraining** (ticket): the backlog or queue `graph` has not been empty for 30 minutes.
- Backlog (`autonoetic_graph_projection_backlog`) above 0 and not draining: Neo4j is down or refusing writes.
- Backlog at 0 but `autonoetic_queue_depth{queue="graph"}` growing, and Prometheus target `graph-worker` down: the graph worker is down. Nothing is tried, so nothing is recorded as pending; the events wait in the queue.
- **DeadLetters** for `deletion.requested` while Neo4j is down: see above; the drain completes the deletion.
- Alert `ReconciliationDrift{store="neo4j"}`: see also `reconciliation-drift.md`.
- Deletion requests stuck in `partially_failed` with a `neo4j` task `pending`:

```sql
SELECT r.id, r.status, t.status AS neo4j_task, t.last_error, t.updated_at
FROM deletion_requests r JOIN deletion_tasks t ON t.request_id = r.id AND t.store = 'neo4j'
WHERE t.status <> 'done'
ORDER BY t.updated_at;
```

## Immediate actions

1. Is Neo4j up? `docker compose --env-file .env -f infra/compose/compose.yaml --profile world-model ps neo4j` and its health check. A wrong `NEO4J_PASSWORD` stops the container at start with "set NEO4J_PASSWORD in mvp1/.env". If it exits at start with an `EOF` from `ServerIdMarshal` or another store-file error after Docker Desktop or the machine stopped abruptly, the volume is damaged: treat it as a lost volume (Recovery step 3).
2. Is the graph worker up and consuming? `docker compose --env-file .env -f infra/compose/compose.yaml --profile world-model logs --tail 50 graph-worker`; queue depth `autonoetic_queue_depth{queue="graph"}`. Start it with `docker compose --env-file .env -f infra/compose/compose.yaml --profile world-model up -d graph-worker`; the events waiting in the queue are then projected.
3. Nothing else is urgent while Neo4j is down: answers use the fallback, the backlog is durable, and deletions stay *unknown* until verified. Bring Neo4j back, and the drain empties the backlog and completes the deletions on its own.

## Diagnosis

Backlog per user (owner role; IDs and counts only):

```sql
SELECT user_id, item_kind, count(*) AS pending, min(updated_at) AS oldest
FROM projection_status WHERE store = 'neo4j' AND state = 'pending'
GROUP BY user_id, item_kind ORDER BY pending DESC LIMIT 20;
```

Recent graph reconciliation runs:

```sql
SELECT started_at, user_id, checked, missing, stale, orphaned, repaired
FROM reconciliation_runs WHERE store = 'neo4j'
ORDER BY started_at DESC LIMIT 20;
```

- Pending rows that never drain while Neo4j is up: look at the graph worker log for `GraphConflictError` (a canonical ID already owned by another user: **escalate**) or repeated task failures.
- Large drift for every user at once: the Neo4j volume was restored, lost or replaced. Rebuild (below).

## Recovery and verification

1. **Backlog after an outage.** Nothing to do: the scheduler requests a drain per pending user every poll. Verify `autonoetic_graph_projection_backlog` returns to 0 and the stuck deletion requests above become `completed`.
2. **Rebuild one or every user** from PostgreSQL (synthetic data only). It deletes the user's graph and status rows and projects everything again; it refuses to run with Neo4j down:

```
docker compose --env-file .env -f infra/compose/compose.yaml --profile world-model run --rm graph-worker /app/.venv/bin/autonoetic-admin backfill --store neo4j --user <user id>
docker compose --env-file .env -f infra/compose/compose.yaml --profile world-model run --rm graph-worker /app/.venv/bin/autonoetic-admin backfill --store neo4j
```

   Without `--user` every active user is listed with `sync_user_ids()`. A rebuild gives the same graph as incremental projection (tested: `test_graph_reconciliation.py`).
3. **New or lost Neo4j volume.** Remove the damaged volume if there is one (`docker compose --env-file .env -f infra/compose/compose.yaml --profile world-model rm -s -f neo4j`, then `docker volume rm autonoetic_neo4jdata`), start Neo4j (`docker compose --env-file .env -f infra/compose/compose.yaml --profile world-model up -d neo4j`) and rebuild every user as in step 2; the backfill ensures the schema first. Until then the nightly reconciliation finds every item missing and the drain repairs it too.
4. **Embedding model change** is a Chroma matter, not a graph one (REQ-4.3-13). Configure the new model, then run `autonoetic-admin backfill --store chroma --reembed`. The new model is recorded as `building` in `embedding_versions` and every user's chunks are embedded with it, while retrieval keeps reading the `active` model and new uploads are embedded with both. Only when no user has a chunk left without the new model does the run switch: the new model becomes `active`, the old one `retired`, and the old collections and `embedding_refs` are dropped. A run that stops part-way, or one limited with `--user`, prints `not switched` and exits 1; run it again to finish. Check with `SELECT model_version, status FROM embedding_versions`.
5. Verify: the next night's `reconciliation_runs` for store `neo4j` show drift 0, and the E12 residue query reports `neo4j = 0`.

## Escalation

A `GraphConflictError`, a non-zero `autonoetic_graph_tenant_mismatches_total`, or any graph record carrying another user's ID is a **high-severity incident**: stop the graph worker (`docker compose --env-file .env -f infra/compose/compose.yaml --profile world-model stop graph-worker`; answers keep working on the fallback), record it, and run the isolation suite (`uv run pytest -m integration tests/integration/test_isolation.py`). A deletion whose graph residue stays unknown for more than a day goes to the privacy owner (Zarsham Waleed).
