# 007 — Tables arrive with the increment that needs them; every vector stores its embedding model version

| Field | Value |
|---|---|
| Status | Accepted (SDS v1.1 §14.1; embedder kept as `qwen3-embedding:0.6b`, confirmed by rayyanfaisal475207 on 2026-12-22) |
| Date | 2026-12-31 |
| Deciders | rayyanfaisal475207, zarshamwaleed |
| Workstream | Data / Platform |
| Related | SRS OTH-05, REQ-4.3-13, REQ-4.8-11; SDS §14.1 (ADR 007) and the data model chapter; `mvp2/README.md` M10; `mvp2/REMAINING_WORK_PLAN.md` (embedder decision); [embedder comparison](../../eval/reports/mvp1-embedder-bge-m3-dev3-v2/README.md); `config/models/registry.yaml` (`roles.embeddings.decision`) |

## Context

- The SDS describes the full data model for every MVP, but most of it is not needed until later increments (goals and plans in MVP 3, for example). Creating every table up front would leave unused schema that has to be migrated, isolated (row-level security, isolation suite) and covered by the deletion suite before anything uses it.
- The vector index (Chroma) is a derived store rebuilt from PostgreSQL (ADR 006). The embedder is a provisional choice: MVP 2's M10 compared `qwen3-embedding:0.6b` with `bge-m3` on DEV E06. If the embedder changes, vectors made by different models must never be mixed in one search.

## Decision

1. **Tables arrive with the increment that first needs them.** Each migration creates only what its module uses, numbered in landing order (`autonoetic/db/migrations/versions/`). Each migration's docstring names the module and the requirements it serves. A new table comes with row-level security, the isolation suite's coverage of its routes and the deletion suite's coverage of its rows, in the same change.
2. **Every vector records its embedding model version.** `embedding_refs.embedding_model_version` stores the model each projected vector was made with, beside `projected_version`, and the same field is in each vector's Chroma metadata. Reconciliation (`projection/reconcile.py`) treats a vector whose version differs from the current embedder's as stale and rebuilds it, so the index converges on one model.
3. **Changing the embedder is a backfill, not a migration.** The registry names the embedder (`roles.embeddings`). A change re-embeds through the projection queue (REQ-4.8-11), and the nightly reconciliation (REQ-4.8-10) finds and rebuilds what is out of date. No data is lost, because PostgreSQL stays canonical.
4. **The embedder stays `qwen3-embedding:0.6b`.** DEV showed no meaningful difference from `bge-m3`. Proposed 2026-12-13, confirmed 2026-12-22.

## Alternatives considered

| Option | Why not chosen |
|---|---|
| Create the full SDS schema in MVP 1 | Unused tables still need RLS, isolation and deletion coverage. Column choices would be made before the module that uses them, and changed later anyway. |
| One fixed embedder, no version on vectors | A later change of model would need a full rebuild with no way to tell old vectors from new ones, and mixed vectors would silently lower retrieval quality. |
| A separate Chroma collection per model without a recorded version | Works for search, but the reconciliation could not tell which rows need re-embedding. |

## Consequences

- The schema grows in small reviewed steps, and each step's isolation and deletion coverage is checked when it lands (E12 = 0, SEC-02, SEC-03).
- Migration numbers can have gaps (0048, 0052, 0054 and 0055 were reserved and not used), so order is defined by each file's `down_revision`, never by the number.
- An embedder change costs one backfill run, with no schema change.
- Tested by: the migration chain test (`alembic upgrade head` in every integration run), the isolation and deletion suites, and the projection reconciliation tests.
