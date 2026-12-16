# MVP2 10 — Feedback reranking and trust

| Field | Value |
|---|---|
| Epic | MVP2 10 (mvp2/README.md §8; REMAINING_WORK_PLAN.md R9) |
| Status | Built and tested without a model, including undo, acceptance statistics and the trust view (2026-12-15). E15 on the real stack is Z4's. |
| Code | `a29d252`, `363bcbc`, `6b93b9e` (R9, on `main` since PR #41); `7b8ecaa`, `6fb14cc`, `8f14fc5` (2026-12-15, on `worktree-agent-a5862fbc6df34b09a`, cut from `mvp2/rayyan` `455a75b`; local, not pushed; no CI run yet) |
| Migration | `0036_feedback_rerank` (chain 0035 → 0036). `0037_feedback_undo_stats`, `down_revision = "0036_feedback_rerank"`: `feedback_events.undoes` and `suggestion_acceptance`. Forward-only. |
| API | R9: no schema change. 2026-12-15: `POST /feedback/{feedback_id}/undo` and `GET /feedback/trust` added; `FeedbackOut` gains `undo_until` (CHANGELOG-API). Contracts unchanged (`CONTRACTS_VERSION` not bumped). `openapi_export --check` and the api-client check are clean. |
| Data | Synthetic only. DEV-01 built locally from its spec, with its MVP 2 parts. |

Requirements: REQ-4.17-05 (undo as a new event), REQ-4.17-06, REQ-4.17-08, REQ-4.17-09, PERF-11.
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
- **No API change and no web change** (R9; superseded on 2026-12-15, below). The trust
  aggregate had no read endpoint; `trust_summary` was there for one.

## Built on 2026-12-15 (R9's open items)

- **Undo of a rating within 10 minutes** (README build list).
  - `POST /feedback/{feedback_id}/undo` undoes a relevance (`relevant`, `not_relevant`) or
    convincing (`convincing`, `partial`, `not_convincing`) rating of the caller's. `POST
    /feedback` gives `undo_until` (10 minutes after the rating).
  - The undo is a feedback event of its own (`feedback_type = "undo"`, `undoes` = the rating),
    so events stay immutable (REQ-4.17-05). Its key is `undo:<rating id>` and an index allows
    one undo per rating: a repeat returns the first undo with `replayed: true`.
  - Only the target's current rating can be undone. The target's rating is then the one it
    superseded, or none (`result.restored`), and the weights (`weights_changed`,
    `item_weight`) or trust (`trust_changed`, `trust`) are recomputed from it. An undone
    citation rating keeps its question's signature: only counts move.
  - Refused with 409 `conflict` after 10 minutes ("can no longer be undone") or when a later
    rating replaced it ("undo that rating instead"); 422 for any other feedback (an undo, an
    outcome, a fact correction); 404 for an unknown or another user's rating. The `feedback`
    rate-limit class; CSRF and `Idempotency-Key` as every POST.
  - Isolation: RLS on `feedback_events` as before; the undo's foreign key is
    `(undoes, user_id)`, so even a direct insert can't name another user's rating; deleting a
    conversation deletes its undos too.
  - The replay skips undone ratings, so the nightly rebuild agrees with the live rows.
  - **Fix found on the way:** a repeat of the same convincing rating in a later week left the
    live path pointing at the later week, so a following change of mind decremented the wrong
    week (the nightly rebuild would have repaired it as drift). The live path now computes a
    target's standing from its ratings with the same rule as the replay (`model.standing`).
  - Web: "Undo" next to "Was this useful?" (an answer), "Is this citation relevant?" (the
    evidence drawer) and "Was this convincing?" (the suggestion card), while `undo_until`
    allows. The status line says the rating in words ("Thanks, noted: not relevant.") and what
    the undo restored ("Undone. Your earlier rating of this citation counts again:
    relevant."). Brief feedback has its own route (MVP2 8) and no undo.
- **Acceptance statistics in the nightly rebuild** (TC-4.17-05, REQ-4.17-06: "retrieval
  weights, trust and acceptance statistics shall be rebuildable from feedback events,
  recomputed nightly and compared, with mismatches logged").
  - `suggestion_acceptance`: per suggestion rule (the need type) and ISO week, how many
    suggestions' latest outcome was `accept`, `snooze` or `dismiss` (latest per suggestion
    wins, in the week it was given, as for trust). Rate `(accepted + 1) / (n + 2)`: the
    Beta-smoothed acceptance rate with prior 0.5 of the main plan's "Expected usefulness".
  - `POST /feedback` counts each outcome in the request's transaction (the response is
    unchanged). `FeedbackReconciler` replays outcomes with the other ratings, compares, logs
    and repairs, like weights and trust. Outcomes never move a weight or trust.
  - Migration 0037 counts existing outcomes by the same rule, so the first rebuild finds no
    drift; its test checks the SQL against `model.apply_outcome`.
  - "Ignore" (an expired card) is not a feedback event, so it is not in these statistics.
- **Trust read endpoint and web view** (REQ-4.17-09).
  - `GET /feedback/trust` (`TrustOut`, `TrustTypeOut`, `TrustWeekOut`): the signed-in user's
    own trust per explanation type (`answer`, `suggestion`), with the counts behind it and the
    weekly trend. Read-only; a data endpoint (403 `consent_required` while the terms are
    withdrawn).
  - Settings → **Explanation trust** (`/settings#trust`, wireframes §17b): each score in words
    ("Trust 58% from 4 ratings: 2 convincing, 1 partly convincing, 1 not convincing."), how it
    is computed and that it changes nothing, the latest week against the one before, and a
    captioned week-by-week table. No colour carries meaning; axe-clean.

### Tests (2026-12-15)

All local, one heavy command at a time (Docker Desktop restarted once mid-run, killing a run's
test containers; the suites were rerun).

- **Static:** ruff check and ruff format --check clean; mypy clean on `autonoetic` (298
  files); `openapi_export --check` and `npm run check --workspace @autonoetic/api-client`
  clean; `commit-policy.sh --range 455a75b..HEAD` passes.
- **Backend unit tests:** 660 passed. `test_feedback_model.py` has 18 (12 + 6):
  - `test_setting_a_rating_back_restores_the_counts`;
  - `test_standing_keeps_a_repeated_rating_in_its_first_week` (the fix above);
  - `test_undoing_a_trust_rating_restores_the_rating_it_replaced`;
  - `test_a_log_with_undos_rebuilds_to_the_state_built_event_by_event` (80 random ratings
    and undos, 0 mismatches);
  - `test_acceptance_counts_the_latest_outcome_per_suggestion_by_rule_and_week`;
  - `test_acceptance_is_compared_and_never_touches_weights_or_trust`.
- **Backend integration tests:**
  - `test_feedback_rerank.py`, 13 (8 + 5):
    - `test_undo_restores_the_superseded_rating_and_its_weights`: a toggle undone restores
      weight −1/3 exactly; a replay by key and a repeat under another key change nothing;
      undoing the first rating leaves no weight row; rebuild 0 mismatches after each step;
    - `test_undo_is_refused_after_ten_minutes_and_for_a_replaced_rating`: 409 for a
      replaced rating and at 20 minutes, allowed at exactly 10; 422 for an undo of an undo;
      404 for an unknown ID; a whole answer's relevance undone (stored only);
    - `test_undo_of_a_convincing_rating_restores_trust_and_the_rebuild_agrees`: trust 2/3
      after undoing "not convincing", 0.5 and no row after undoing the first; the repeat in
      a later week then a change of mind gives one row in the third week, rebuild clean;
    - `test_acceptance_statistics_are_counted_and_rebuilt_nightly`: 6 outcomes on 4 cards
      give `deadline_at_risk (0, 1, 0)` and `meeting_prep_due (2, 0, 1)`, rate 0.6; no weight
      or trust row; rebuild 0 mismatches over 2 rows; a tampered row and an extra row are
      found by the nightly job (stale 1, orphaned 1, repaired 2) and restored;
    - `test_the_trust_endpoint_reads_the_users_own_aggregates_in_words_and_numbers`: both
      types at 0.5 with no ratings; then answers 0.5 from (1, 1, 1) and suggestions 2/3;
      reading changes no row.
  - `test_feedback_undo_stats_migration.py`, 1 (new): 0036 → 0037 with six outcomes over three
    weeks gives exactly the rows `apply_outcome` gives; RLS on; the week and non-zero checks;
    an undo must name a rating, nothing else may, one undo per rating.
  - `test_isolation.py`: `suggestion_acceptance` in the fail-closed list and in
    `test_feedback_rerank_rows_never_cross_users`; new `test_an_undo_names_only_its_own_users_rating`;
    the generated "every route with an ID is 404 for another user's ID" test covers
    `POST /feedback/{feedback_id}/undo` (and checks B's rating was not undone);
    `test_lists_return_only_own_rows` checks `GET /feedback/trust` ignores B's trust rows.
  - Final run of the touched suites, together: `test_feedback_rerank.py`,
    `test_feedback_undo_stats_migration.py`, `test_feedback_rerank_migration.py`,
    `test_isolation.py` (all of it, Neo4j included), `test_feedback.py`, `test_suggestions.py`
    and `test_answers.py`: **174 passed** (6 min 19 s).
- **Web:** lint, typecheck and build clean; `npm test` 167 passed (26 files), including the
  undo in `chat.test.tsx` and `suggestions.test.tsx` (3 new) and `TrustPanel` in
  `settings.test.tsx` (2 new, one with axe). Playwright: `suggestions.spec.ts` (undo, then
  rate again, axe with the Undo button shown), `account.spec.ts` (the trust section, axe),
  `chat-memory.spec.ts` and `keyboard.spec.ts` (new rating text): 12 passed.
- Feedback still never affects eligibility: `test_feedback_never_makes_an_ineligible_item_eligible`
  and `test_the_reranker_only_reorders_what_it_is_given` pass unchanged.

### Decisions (2026-12-15)

- **Undo is a new event, and only of the current rating.** REQ-4.17-05 makes events
  immutable, so an undo can't delete or mark the rating. Undoing only the current rating keeps
  "skip undone ratings" in the replay equal to the live path; to go back two ratings, undo
  twice.
- **No new error code.** A late or superseded undo is 409 `conflict` with a detail that says
  which, as the fact-correction undo already does. A dedicated code (for example
  `undo_expired`) needs a contracts change, which another worker owns.
- **Acceptance statistics are per suggestion rule and week**, from the outcomes that are
  feedback events (`accept`, `snooze`, `dismiss`).
- **The trust view lives in Settings** and follows the product consent like other data
  endpoints; while the terms are withdrawn it says it is not shown.

## Real-model measurement: E15 and PERF-11 (Z4, 2026-12-15)

Z4 replayed DEV-01..03 through the product with the real model; each DS6e pair's first question was asked under C, the simulated user (this module's `gold_feedback` policy) rated the answer's citations "not relevant" through `POST /feedback`, then the second question was asked and its ranking read from the answer's retrieved items ([report](../../mvp1/eval/reports/mvp2-z4-d-dev-2/README.md)).

- **E15, not met on DEV:** relevance@5 of the second question **0.217 with feedback, 0.324 without** (the product's own no-feedback run), −33%; the target is +10%. In 14 of the 28 rated pairs the rated old version belongs to the same document as the version that now holds the current value, and a rating attaches to the canonical item, every version of a document (`item_key`), so the new version is demoted too. Goes back to this module (the item a rating attaches to) with the evidence.
- Correctness on the control set (63 cases under C): behaviour 0.867 with feedback, 0.883 without; Recall@10 0.793 both.
- **PERF-11 (TC-PERF-07), met on DEV:** `rerank_ms` over 60 answers with 59 ratings stored: p50 12.1 ms, **p95 19.4 ms**, max 25.1 ms (300 ms allowed), backend on the evaluation laptop, embeddings from the model host.
- **VAL, run once (2026-12-15):** relevance@5 with feedback **0.462**, without 0.512 (−10%, not met; 10 of 17 rated pairs hit the document of the current version); PERF-11 p95 **14.2 ms** (met); control cases identical to the run without feedback. Report: [VAL](../../mvp1/eval/reports/mvp2-z4-d-val/README.md).

## What's left

- **E15 on the real stack** (Z4): the product's fused lists for each DS6e question and the
  real embedder, with correctness on a control set.
- **TC-PERF-07 on the target hardware** (REMAINING_WORK_PLAN: PERF-11 with the real
  embedder). The number here is the stub embedder on this PC.
- **Built since** (2026-12-15, above): undo within 10 minutes, acceptance statistics in the
  nightly rebuild, and the trust read endpoint and web view.
- **Brief feedback** (`POST /briefs/{id}/feedback`, MVP2 8) is stored in `brief_feedback`, not in
  `feedback_events`, so it has no undo and does not count in trust or the weights.
- **Document deletion** removes the cited item's citations and, since `65624b5`, its weight
  rows too (keys `item:<id>` / `chunk:<id>`); the E12 residue check counts any left. They never
  re-admitted the item even before.
- **A whole answer's relevance rating** is stored only. Weights come from cited-item ratings.
