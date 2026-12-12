# Runbook — Reconciliation drift or residue of deleted data

| Field | Value |
|---|---|
| Owner | Zarsham Waleed (`zarshamwaleed`) |
| Backup owner | Muhammad Rayyan Faisal (`rayyanfaisal475207`) |
| Applies to | Nightly reconciliation of the derived stores (REQ-4.8-10, MVP2 3): Chroma now, Neo4j with the graph projector; alert `ReconciliationDrift` |
| Last walked through | 2026-12-10, against testcontainers (`tests/integration/test_reconciliation.py`, `alerts.test.yml`); not yet on a running stack |

PostgreSQL is the only truth; Chroma and Neo4j are rebuilt from it (ADR 006). Each night the scheduler requests one reconciliation per user, and the worker compares each derived store with PostgreSQL, **repairs it** (re-projects missing and stale items, removes orphans) and records the run in `reconciliation_runs`. Retrieval revalidates every ID in PostgreSQL, so drift never shows wrong data to a user; it can make retrieval miss something until it is repaired.

## Symptoms and detection

- Alert `ReconciliationDrift` (page), with label `store` (`chroma` or `neo4j`). It fires for a day after a run in which:
  - **drift** was above 0.5% (provisional): `(missing + stale + orphaned) / (checked + orphaned)`; or
  - any **orphan belonged to deleted data**: a vector (or node) whose source item was deleted by the user or at the provider, or no longer exists. Deletion (E12) should already have removed it.
- Metrics (worker, `:9101`): `autonoetic_reconciliation_drift_ratio` (histogram per store), `autonoetic_reconciliation_deleted_orphans_total`, `autonoetic_reconciliation_runs_total{outcome}` (`succeeded`, `skipped` = already done tonight, `failed`).
- Worker log lines `reconciliation of chroma failed: <error class>`; the task retries with back-off, and after its last retry it counts as a dead letter (`DeadLetters` alert, event type `reconcile_nightly`).

## Immediate actions

1. **Deleted-data orphans are a privacy matter.** Reconciliation has already removed them, but find out why deletion left them (see *Diagnosis*) before anything else. Check that no deletion request is stuck:

```sql
SELECT status, count(*) FROM deletion_requests GROUP BY status;
```

`partially_failed` requests are retried by the worker; one that stays there is the likely cause.

2. For drift alone, check whether a derived store was restored, rebuilt or down during the day (Chroma volume restored, Neo4j stopped, embedding model changed without a re-embed). Those explain large drift on every user at once.

## Diagnosis

Recent runs and their drift, per store (owner role; IDs and counts only, no content):

```sql
SELECT store, started_at, checked, missing, stale, orphaned, repaired,
       round((missing + stale + orphaned)::numeric / nullif(checked + orphaned, 0), 4) AS drift
FROM reconciliation_runs
WHERE started_at > now() - interval '2 days'
ORDER BY drift DESC NULLS LAST
LIMIT 20;
```

- Mostly **missing**: projection events were lost or failed (look for dead letters on `chunks.created`), or the store lost data.
- Mostly **stale**: the embedding model changed (`AUTONOETIC_EMBED_MODEL_VERSION`) without a re-embed, or a projection ran on an old version.
- Mostly **orphaned**: deletions or Stop and Exclude did not reach the store; orphans of excluded items are expected to be cleaned here and are not deleted data.

## Recovery and verification

1. Reconciliation already repaired the store. Confirm the next night's run for the same users shows drift 0.
2. To repair one user now, run the reconciliation from a worker shell (synthetic data only):

```
docker compose ... exec worker /app/.venv/bin/python -c "from uuid import UUID; from autonoetic.workers.runtime import reconcile_nightly_task; print(reconcile_nightly_task.run('<user id>'))"
```

   A store already reconciled for that user in the last 20 hours is skipped.
3. If drift is large for everyone, rebuild instead (`rebuild_user` per user; the Neo4j rebuild and backfill arrive with the projector).

## Escalation

Any deleted-data orphan that came back after a completed deletion request, or any sign that one user's data appeared in another user's collection or graph, is a **high-severity incident**: record it, stop the affected projector, and run the isolation suite (`uv run pytest -m integration tests/integration/test_isolation.py`).
