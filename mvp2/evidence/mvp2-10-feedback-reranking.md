# MVP2 10 — Feedback reranking and trust

| Field | Value |
|---|---|
| Epic | MVP2 10 (mvp2/README.md §8; REMAINING_WORK_PLAN.md R9) |
| Status | Built and tested without a model. E15 on the real stack is Z4's. |
| Code | `a29d252`, `363bcbc`, `6b93b9e` on `worktree-agent-ad79a662e60040e2c` (local, not pushed; no CI run yet) |
| Migration | `0036_feedback_rerank`, `down_revision = "0033_commitments_full"`. R8's `0035_meeting_briefs` is built in parallel; whichever merges second re-points its `down_revision`. |
| API | No schema change. `POST /feedback` now answers `handler_status: "applied"` with a result for citation relevance and for convincing ratings. `openapi_export --check` is clean. |
| Data | Synthetic only. DEV-01 built locally from its spec, with its MVP 2 parts. |

Requirements: REQ-4.17-06, REQ-4.17-08, REQ-4.17-09, PERF-11.
Test Plan cases: TC-4.17-04, TC-4.17-05, TC-PERF-07 (the reranker part).

## What was built

- **Query signatures** (`autonoetic/feedback/model.py`). The question of a rated answer is
  embedded. It joins the user's nearest signature at cosine ≥ 0.85 (provisional), under the
  same embedding model; otherwise it founds a new one. A centroid is the running mean of its
  questions' unit embeddings. A signature's ID is derived from the user and its founding
  answer, so a rebuild gives the same IDs. Signatures are stored in PostgreSQL, not Chroma: a
  few hundred short vectors per user, read in the answer's tenant transaction.
- **Beta-smoothed weights.** For a signature and a canonical item, `pos`/`neg` count the
  cited items whose latest rating is relevant/not relevant, and
  `s = (pos − neg) / (pos + neg + 2)`.
  - The canonical item is the source item: every chunk and version of a document, an email,
    an event, and facts read from it. Evidence without a source item is its own item.
  - The same counts are kept for the item's connected source (a calendar, a Gmail label, a
    Drive file). Uploads have no source scope: the upload source holds every file the user
    added, so one file's feedback must not move all the others.
  - Only citation ratings move weights (the main plan's "retrieved evidence item within an
    answer"). A relevance rating of a whole answer is stored only.
- **One-hop generalization.** A question uses the weights of every signature at cosine
  ≥ 0.70 (provisional) to the question itself, never of signatures only similar to those.
  For each item, the most similar such signature with a weight for it decides, scaled by
  that similarity. An item without its own weight takes half its source's.
- **The reranker** (`autonoetic/feedback/rerank.py`) runs in condition C after fusion,
  hydration and fact sources, before independence grouping. It reorders the package by
  `score_rrf × (1 + 0.3 s)`. It uses the question embedding semantic retrieval already
  made, and needs at most three reads (signatures, the items' sources, their weights); with
  no signature near the question, one read.
- **Feedback never affects eligibility.** The reranker only reorders the revalidated
  candidates it is given. Its output must be the same set (`EligibilityChangedError`
  otherwise). An ineligible item is not in its input, whatever its weight. A demoted item
  stays in the package, so the only support for a required slot is never removed.
- **Why and the trace.** A moved item keeps its fused score in `meta.feedback` with the
  weight, signature, similarity and scope. Its reasons gain `promoted_by_your_feedback` or
  `demoted_by_your_feedback`. The run's retrieve step records `rerank_ms`. The trace gains
  `rerank` (signature ID, similarity, counts) when an item moved.
- **Idempotency.** The latest rating per cited item wins. The same request is replayed by
  the Idempotency-Key layer, as before. The same rating under another key changes nothing
  (`weights_changed: false`). Changing a rating moves its count.
- **Explanation trust.** Convincing ratings of an answer or a suggestion count in
  `explanation_trust` per explanation type (`answer`, `suggestion`) and ISO week. The latest
  rating per explanation wins, in the week it was given.
  `trust = (yes + 0.5·partial + 1) / (n + 2)`. `trust_summary` gives the score per type with
  its weekly trend. Trust never touches a signature or a weight.
- **Rebuild and compare (TC-4.17-05).** Two paths share the pure rules:
  - as given: `POST /feedback` reads the user's derived rows under a per-user lock, applies
    the one event and writes what changed, in the request's transaction;
  - from the log: every relevance and convincing rating in `feedback_events`, in insertion
    order, applied to an empty state, with each answer's question re-embedded.

  `FeedbackReconciler` runs the rebuild nightly per user as the `feedback` store of
  `reconciliation_runs`. Mismatches are logged (codes and counts), recorded as drift (the
  `ReconciliationDrift` alert covers them) and repaired. The worker's nightly task adds it
  next to Chroma and Neo4j.
- **Conversation deletion** removes the feedback on its messages and then rebuilds the rest
  at once from the stored question embeddings (no embedding server needed). No example
  question, weight or rating of the deleted conversation is left; residue counts the
  examples too.
- **Migration 0036** adds `query_signatures`, `query_signature_examples`,
  `retrieval_feedback_weights` and `explanation_trust`, with RLS (`app_rw` own rows,
  `eval_ro` synthetic users only), keys that carry `user_id` and cascade from the user and
  the signature, and CHECKs (no all-zero counts; a trust week starts on a Monday). It also
  adds `feedback_events.seq` and lets `reconciliation_runs.store` be `feedback`.
  Forward-only.
- **E15 adapter** (`eval/autonoetic_eval/adapters/rerank.py`) runs the E15 protocol through
  the product's rules. DS6e pairs are taken in time order for one simulated user. The user
  marks "not relevant" each shown item (top 5) of the first answer that no longer states the
  current value. The second question's list is then reordered by the product's `reorder`.
  Model-free by default: the no-feedback baseline's lists scored by reciprocal rank, and the
  stub embedder. On the real stack, Z4 passes the product's fused lists and embedder.

## Numbers

- **PERF-11 (reranker overhead), stub embedder, PostgreSQL in Docker on this PC:**
  - **p95 98.4 ms**, median 81.2 ms;
  - 30 packages of 10 items, against 300 signatures of 256 dimensions and 6,000 weight rows
    (many signatures one hop from each question);
  - a second run gave p95 98.8 ms, median 73.6 ms;
  - in the answer tests the run records `rerank_ms` < 300.
- **E15 on DEV-01 (model-free, adapter):** relevance@5 **0.9454** after feedback against
  **0.67** without, lift **0.411** (target +10 %, provisional). Every second ranking holds
  exactly the baseline's items. This shows the rules on the gold lists, not the product's
  retrieval; the real-stack number is Z4's.
- **QA case 2 through the API.** Two documents: the outline, and a notice with the same
  date. Three "not relevant" ratings of the outline's cited chunk give `s = −0.6` at
  similarity 0.94. Every outline item was demoted by ×0.83:
  - its fact versions fell below the notice's chunk, which moved from third to second;
  - its chunk stayed first, because three retrievers found it (fused 0.048 → 0.040 against
    the notice's 0.033);
  - the answer still stated the same cited value.

  Demotion is bounded by α = 0.3 (at most ×0.7), so in a small package a strongly
  corroborated item can stay on top. The tests assert the exact factor, not a fixed
  position.

## Tests and runs

All local, 2026-12-13, one heavy command at a time.

- **Static checks:** ruff check and ruff format --check are clean. mypy is clean on
  `autonoetic` (282 files) and `autonoetic_eval` (51 files).
- **Backend unit tests:** 636 passed. `test_feedback_model.py` (12 tests) covers:
  - weight bounds and the Beta formula;
  - idempotent repeats and latest-wins toggles;
  - signature joining and founding, and model separation;
  - one hop only (a second-hop signature never lends);
  - the item, then source, fallback;
  - reorder keeping the same set and refusing a change;
  - incremental state against a replayed log on 60 random ratings, and the comparison's
    missing/stale/orphaned counts;
  - trust formula, latest-wins and week moves;
  - convincing ratings never touching signatures or weights.
- **Backend integration tests:**
  - `test_feedback_rerank.py`, 8 tests:
    - citation feedback applied once, with an Idempotency-Key replay and a duplicate under
      another key changing nothing, and a toggle;
    - QA case 2 with the exact demotion factor, the same items, `rerank_ms`, and the answer
      unchanged;
    - a deleted document with strong positive weights never re-admitted;
    - the reranker never adding a weighted non-candidate;
    - nightly rebuild with 0 mismatches over signatures, examples, weights and trust, then
      a tampered weight found (stale 1), recorded as drift, repaired and clean;
    - "not convincing" leaving signatures and weights byte-identical while trust changes,
      with an idempotent repeat (QA case 3);
    - conversation deletion leaving no example or rating;
    - PERF-11.
  - `test_feedback_rerank_migration.py`, 1 test. It upgrades to 0036's parent, read from the
    script, with existing feedback and reconciliation rows, then to 0036 and to head. It
    checks RLS, `seq` numbering, the `feedback` store and the CHECKs.
  - No regressions: `test_feedback.py`, `test_answers.py` and `test_suggestions.py`
    (35 passed; the suggestion trust rating now answers `applied` with trust 2/3) and
    `test_hybrid_retrieval.py` (15 passed).
  - `test_isolation.py -k "not graph and not neo4j"`: 114 passed. This includes the four new
    tables in the fail-closed list and a new cross-user test: no weight on another user's
    signature, no rows written as another user, cascade from the signature.
- **Eval:** unit tests, 93 passed, including `test_mvp2_rerank.py` (4 tests: lift on a
  moved-deadline pair, the baseline without feedback, only shown items rated, E15 on DEV-01).
- **Commit policy:** `commit-policy.sh --range 9a0d0d5..HEAD` passes.
- No testcontainer was left behind: the containers present before the runs (another
  build's) were untouched, and the runs' own were removed by their fixtures.

## Decisions

- **Replay order is insertion order** (`feedback_events.seq`), not `created_at, id`. The
  first nightly test found a real mismatch: under the simulated clock, many ratings share one
  timestamp, and UUIDv7 IDs within a millisecond are random, so toggles replayed in a
  different order. Two concurrent requests can also take their timestamps in one order and
  the per-user lock in the other. `seq` is the order the ratings were applied in.
- **Reranking reorders the fused package of 10 and never widens it.** Positive feedback can't
  pull in an item fusion left out; negative feedback can't push one out.
- **Signatures live in PostgreSQL** (`double precision[]`), with each example's embedding, so
  a deletion can rebuild without the embedding server. The main plan's table listed a
  Chroma ID.
- **No API change and no web change.** The trust aggregate has no read endpoint yet;
  `trust_summary` is there for one, and Z4 can read the table.

## What's left

- **E15 on the real stack** (Z4): the product's fused lists for each DS6e question and the
  real embedder, with correctness on a control set.
- **TC-PERF-07 on the target hardware** (REMAINING_WORK_PLAN: PERF-11 with the real
  embedder). The number here is the stub embedder on this PC.
- **Not built:**
  - undo of a rating within 10 minutes (README build list): a changed rating already
    supersedes the old one;
  - acceptance statistics in the nightly rebuild (TC-4.17-05 names them; there is no
    aggregate table for them yet);
  - a trust read endpoint and web view.
- **Document deletion** removes the cited item's citations and, since `65624b5`, its weight
  rows too (keys `item:<id>` / `chunk:<id>`); the E12 residue check counts any left. They never
  re-admitted the item even before.
- **A whole answer's relevance rating** is stored only. Weights come from cited-item ratings.
