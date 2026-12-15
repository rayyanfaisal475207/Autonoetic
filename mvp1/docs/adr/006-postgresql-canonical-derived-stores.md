# 006 — PostgreSQL canonical; Chroma and Neo4j derived; Neo4j optional behind a flag

| Field | Value |
|---|---|
| Status | Accepted (2026-12-13, with MVP2 3) |
| Date | 2026-12-10 (proposed); 2026-12-13 (accepted) |
| Deciders | rayyanfaisal475207, zarshamwaleed |
| Workstream | Data / Platform |
| Related | SRS REQ-4.8-08 to -11, OTH-06; SDS C15; `mvp2/README.md` §7.4, §8 MVP2 3, §10.2, §11, assumption A25; ADR 002 (database roles and RLS) |

## Context

- MVP 1 keeps every fact in PostgreSQL, under row-level security per user (ADR 002), and projects chunks into Chroma for semantic retrieval. Chroma is rebuildable: `reconcile_user` and `rebuild_user` compare it with PostgreSQL and repair it.
- MVP 2 adds a graph of people, projects, events, documents, topics and commitments, traversed for briefs and graph retrieval (§7.4). Neo4j 5 Community is the planned store. It must not become a second source of truth, and a laptop or a demo must keep working without it (R8; the §1 demonstration stops Neo4j mid-run).
- Neo4j Community has **one database and no role-based or row-level access control**. Every user's nodes sit in the same graph, so PostgreSQL's RLS has no equivalent there.

## Decision

1. **PostgreSQL is the only truth.** Chroma and Neo4j are projections of it: written only by projectors and reconciliation, rebuilt from PostgreSQL, never edited by hand or by the application's request path. Every ID read from either is revalidated in PostgreSQL, under RLS, before it is used.
2. **Neo4j is optional, behind a flag** (`AUTONOETIC_GRAPH_ENABLED`, `capability.graph`): off by default and in the `memory` Compose profile, available in the `world-model` profile (`neo4j:5.26.28-community`, host ports 57474/57687 on 127.0.0.1). With the flag off, or Neo4j down, ingestion and answers keep working; the graph retriever falls back to a bounded PostgreSQL traversal and is marked "degraded".
3. **Tenant isolation in the graph rests on one repository** (A25):
   - `GraphRepository` (`autonoetic/projection/graph/repository.py`) is the only place Cypher lives and the only importer of the `neo4j` driver. Every data query matches on a `$user_id` parameter the repository injects; labels and relationship types come from closed enums.
   - `canonical_id` is unique per label and per relationship type, and every label and type has a `user_id` index. A write naming another tenant's canonical ID fails on the constraint; it is never merged.
   - Records read back with another `user_id` are dropped and counted; returned IDs are typed as unverified (`GraphRef`) and revalidated with `revalidate_refs` in a tenant transaction.
   - A CI lint (`python -m autonoetic.projection.graph.cypher_lint`) fails on Cypher outside the repository, on a repository query without `$user_id`, and on a `neo4j` import elsewhere. The isolation suite covers the graph.
   - One Neo4j credential, held only by the API and the workers.
4. **Failures degrade.** The repository returns `disabled` or `unavailable` results instead of raising, skips Neo4j for a short interval after a failure, and its writes are idempotent and version-checked (`row_version`), so queued projections are simply retried.
5. **Projection is incremental and version-checked against PostgreSQL.** A graph worker (Celery queue `graph`, Compose service `graph-worker`) projects each event's user: it loads the user's canonical graph from PostgreSQL (`projection/graph/source.py`, shared with reconciliation and the fallback), compares every node and edge with `projection_status` (row version and SHA-256 fingerprint per item, under RLS) and writes only what changed. With Neo4j off or down the items are recorded `pending`; that table is the durable backlog, drained per user once Neo4j answers. A full rebuild (`autonoetic-admin backfill --store neo4j`) gives the same graph as incremental projection.
6. **The fallback is a bounded PostgreSQL traversal with the same result shape** (`retrieval/graph.py`): breadth-first over the canonical graph, at most 2 hops, flagged `graph_unavailable` and counted (`autonoetic_graph_fallback_traversals_total`). Both paths revalidate every returned ID.
7. **Deletion includes the graph.** Deleting a document, calendar event or person removes its nodes; with Neo4j down the residue is recorded as unknown (counted as 1 in E12) and the request completes only after the drain verifies zero.
8. **Reconciliation is nightly, per user, per store** (REQ-4.8-10). The scheduler lists active users with `sync_user_ids()`, a SECURITY DEFINER function only the sync role may call (no login sees other users' rows). Each run is recorded in `reconciliation_runs` (store `chroma` or `neo4j`); drift is `(missing + stale + orphaned) / (checked + orphaned)`. The `ReconciliationDrift` alert fires above 0.5% (provisional) or on any orphan of deleted data.

## Alternatives considered

| Option | Why not chosen |
|---|---|
| Graph tables in PostgreSQL only (recursive CTE everywhere) | Kept as the fallback (≤ 2 hops). Deeper traversals and path explanations are what the graph store is for; the plan keeps both so the C−graph ablation can measure the difference. |
| Neo4j as the canonical store for relationships | Two sources of truth, no RLS, and deletion verification (E12) across two transactional systems. Rejected by the SDS. |
| One Neo4j database per user | Needs Enterprise (multi-database), or one server per user. Not available on Community. |
| Neo4j Enterprise role-based access control | Licence cost and terms; the project stays on open-source licences (OTH-15). |
| Trust the graph's results without revalidation | A projector bug or a stale node would show another user's or deleted data. Revalidation is cheap (IDs by primary key). |

## Consequences

- Each graph item carries a `projection_status` row in PostgreSQL: a small write cost per projection, in exchange for knowing exactly what Neo4j should hold without reading it.

- Every graph feature carries the cost of revalidation and of the PostgreSQL fallback, and must be tested with Neo4j off.
- Raw Cypher in other modules, including in "just a quick query", fails CI. New query shapes are added to the repository with their `$user_id` scope.
- Deletion verification (E12) and the isolation suite include the graph; a graph outage during deletion verification counts as *unknown*, never as zero residue.
- The graph can be dropped and rebuilt at any time (`delete_user` per user, or a new volume), so Neo4j upgrades and schema changes are rebuilds, not migrations.
