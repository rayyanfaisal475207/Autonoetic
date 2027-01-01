# M3-26 release candidate: v1 pipeline defaults and the MVP 1–3 suite run

Branch `mvp3/m3-26-v1-defaults`. The run was compared with `main` at `cc499a6d` (R4, #151), plus #156 (`cd2fd458`) after the merge. Synthetic data only. DEV-01..03 only: no VAL or TEST case was run or read. Every suite ran on this branch's own containers (`postgres:16-alpine`, `chromadb/chroma:1.5.9`), one suite at a time on that Postgres. The stub model was used throughout, so no provider API was called.

## The switch

Team decision 2027-01-01, "v1 pipeline default at M3-26 readiness" (REQ-4.15-13):

- The need detector, the Timing Engine and the suggestion generator now default to `v1`.
- Their only default is in `autonoetic/config/settings.py`. Compose passes each variable through empty when it is unset, an empty value takes the default, and `.env.example` no longer pins `v0`.
- `v0` stays selectable (`AUTONOETIC_*=v0`) for replays recorded before the switch.

Nothing else changed:

- The extraction, answer, retrieval and brief selections are numbered prompt versions and switches (D-20 among them). They have no v1, and their team-decided defaults are unchanged.
- The model profile stays `stub` in code; a deployment sets its own.

See [`docs/operations/pipeline-defaults.md`](../../mvp1/docs/operations/pipeline-defaults.md).

## Suites

All runs were made on 2027-01-01. The logs are in `D:/DevCache/tmp/m326/`.

| Suite | Command | Commit | Result |
|---|---|---|---|
| Backend unit | `services/backend: uv run pytest` (warnings are errors) | `d6d087c1` | 1447 passed |
| Backend unit, after the reranker fix | same | `a9f4f4e5` | 1448 passed (the new bit-for-bit test) |
| Backend integration (full, with cross-user isolation and connector contracts) | `services/backend: uv run pytest -m integration` | `d6d087c1` | 1104 passed, 20 skipped |
| Feedback reranking integration, after the fix | `… -m integration tests/integration/test_feedback_rerank.py` | `a9f4f4e5` | 14 passed |
| Eval unit | `eval: uv run pytest` | `d6d087c1` | 215 passed |
| Eval unit, after the fixes | same | `a9f4f4e5` | 215 passed (the new demo test is an integration test) |
| Eval integration (DEV-01 replay A/B/B'/C, E29 injection, demo) | `eval: uv run pytest -m integration` | `f03a6bed` | 27 passed, 1 failed (below) |
| Demo, after the fix | `eval: … -m integration tests/test_demo.py` | `1cbfe054` | 2 passed |
| Contracts | `packages/contracts-py: uv run pytest`; schema export `--check` | `d6d087c1` | 188 passed; schemas up to date |
| Mock providers, world generator | `uv run pytest` | `d6d087c1` | 125 passed; 384 passed |
| Web unit and build | `npx vitest run`; `tsc --noEmit`; `eslint .`; `npm run build`; `npm run contrast` | `d6d087c1` | 291 passed; clean; clean; built; 114 pairs meet WCAG 2.2 AA |
| Web end-to-end and accessibility | `npx playwright test` | `d6d087c1` | 59 passed |
| Static gates | ruff, mypy (5 packages), cypher and template lint, OpenAPI `--check`, api-client check, `requirements.txt`, `autonoetic.paths`, commit policy | `d6d087c1` | all pass |
| MVP 1 stub harness, DEV-01..03, A/B/B'/C | scratch driver over `stub_stack(scripted=True)` and `evaluate_world` (the harness CLI's path, all cases) | `a9f4f4e5` and `cc499a6d` | below |
| MVP 2 run, DEV-01..03 | `python -m autonoetic_eval.mvp2 dev-01 dev-02 dev-03` | `1a724d20` and `cc499a6d` | checks passed on both sides |
| MVP 3 run with `--database`, DEV-01..03 | `python -m autonoetic_eval.mvp3 dev-01 dev-02 dev-03 --database <owner URL>` | `a9f4f4e5` and `cc499a6d` | checks passed on both sides |

`d6d087c1` is the merge of #156. `1a724d20` predates it: #156 changed wording only, and no MVP 2 scorer reads wording.

## Later runs: after #158, #161, #162 and #164

**`bc9a52b3`**: this branch, the `WorkerDeps` defaults and the PERF-11 measurement below, and #158 (terms 1.1, migration `0063`). Everything ran serially, 2027-01-01 18:30–21:40 (`final-chain.log`):

- static gates: all pass;
- unit: backend 1449 passed; contracts 188; mock providers 125; world generator 384; eval 215;
- web: vitest 297 passed; Playwright 60 passed;
- backend integration: 3 failed, 1104 passed, 20 skipped. The three failures are in the table below;
- eval integration: 29 passed;
- MVP 1 harness: DEV-01..03 scores and digests identical to the first branch run.

**`740ca4c1`**: the three test fixes, and the merge of main at `6881580d` (#161, #162). This was a targeted run, as agreed, 2027-01-01 21:50–22:27 (`targeted.log`):

- ruff, mypy and commit policy: pass;
- unit: backend 1525 passed; contracts 188; eval 215;
- integration: `test_need_detector`, `test_briefs`, `test_identity`, `test_identity_api`, `test_memory`, `test_metrics`, `test_scheduled_jobs`, `test_pipeline`: 125 passed, 20 skipped;
- MVP 1 harness on DEV-01..03: this branch (`v1 v1 v1`) against main `6881580d` (`v0 v0 v0`, run from `git archive`). Scores and replay digests are identical on every world and condition, and also identical to the first branch run.

**`d01bf091`**: the merge of #164, which changes only `eval/` (E04 budget counts). Eval unit: 216 passed; ruff and mypy pass. CI's full integration job covers the rest.

The migration head is single: `0063_product_terms_version`. This branch adds no migration.

## Failures found and fixed

The first full backend integration run, on `1a724d20` (`cc499a6d` plus the switch), had 21 failures: 21 failed, 1083 passed, 20 skipped. An earlier mid-run count showed only the first two. The eval integration run had one.

| Test | Cause | Fix | Proving test |
|---|---|---|---|
| 20 tests in `test_suggestions.py`, `test_suggestion_generator.py`, `test_need_detector.py`, `test_timing_engine.py` (e.g. `test_tc_4_15_02_each_v1_gate_fails_in_turn_with_its_reason_recorded[AUTH]`, `test_a_delivered_card_reaches_the_feed_…`, `test_quiet_hours_hold_a_pass_back_until_they_end`) | **The v1 switch, in the tests.** Their shared `sign_in` helper set only the stage under test to v1 and relied on the other stages defaulting to v0. With v1 the default, those stages ran v1 as well. For example, the v1 Timing Engine recorded a gate as `GATE_AUTH` where the generator test expected its own `AUTH`, and v1 cards appeared where v0 cards were expected. The product was correct. | `sign_in` starts from the v0 pipeline, and each test names the stages it puts on v1 (`54cf8d2b`). | The same 118 tests pass, 20 skipped |
| `eval/tests/test_demo.py::test_the_demo_loads_and_resets_offline` | **A real bug that the v1 switch exposed.** On v1 the demo writes suggestion candidates, timing decisions and suggestions, which reference each other in a cycle (`delivery_of` → `suggestion_id` → `candidate_id`). The purge deletes in foreign-key order, so it could never delete them: "could not purge: agent_runs, need_predictions, suggestion_candidates, timing_decisions still referenced". | The purge finds every foreign key that closes a cycle between the purged tables and clears the nullable ones for the user before deleting. A link that a CHECK keeps set is left to the other link of its cycle. The old `facts.current_version_id` update was never needed, because that column has no foreign key (`1cbfe054`). | The demo test passes on v1. The new `test_every_reference_cycle_the_purge_meets_has_a_link_it_can_clear` fails if a future cycle has no link the purge can clear |
| `test_feedback_rerank.py::test_the_reranker_adds_well_under_300_ms` (PERF-11) | **Load on the test machine.** p95 was 344 ms against 300 while other suites ran beside it on the same machine; alone, the median was 87 ms. Most of the reranker's own time was cosine over all 300 signatures, with the question's norm recomputed for each one. Not caused by the v1 switch. | `nearest` computes the norm once and sums with `map`. It uses the same exactly rounded `fsum`, so every similarity is bit-identical. Alone, median 59 ms and p95 81 ms (`a9f4f4e5`). The test also counts the reranker's statements, at most three per package, which doesn't depend on load. | `test_nearest_ranks_exactly_as_before_with_the_norm_computed_once` (unit, bit-for-bit against the old formula); the statement count in the PERF-11 test |
| Connector suites and the upload tests (found by review, not by a failure) | **`WorkerDeps` still defaulted the three stages to `v0`**, which disagreed with `Settings` after the switch. Tests that build `WorkerDeps` directly, the connector suites and the shared `Pipeline` fixture among them, ran `v0`. | `WorkerDeps` takes its field defaults from `Settings` (`ec133c3b`). `test_pipeline` now lists the need detector among an upload's consumers. | `test_pipeline.py`: 10 passed; the connector, pipeline, reranker and need-detector files: 255 passed, 18 skipped, 1 failed (`test_pipeline`, fixed in the same commit) |
| `test_memory.py::test_extraction_keeps_only_claims_supported_by_their_evidence`, `test_metrics.py::test_a_trace_id_follows_an_upload_through_the_outbox_to_the_worker` | **The v1 switch, in the tests** (shown once `WorkerDeps` ran `v1`). The tests listed an upload's consumers as `v0` ran them. On `v1` each change is also a detection pass: one for the new version, and one more for each memory change extraction publishes, four in `test_memory`. | The lists include the need detector (`edea02f4`). | Both files pass in the targeted run |
| `test_scheduled_jobs.py::test_a_run_found_past_its_grace_is_missed_not_run` | **Test order in the shared database.** The tenant's reconciliation run was claimed (`queued`) but not sent in the same round. Sends are oldest first and capped per round, and other modules' users' due runs, more of them with `v1` the default, filled that round. The scheduler behaved as designed; the test read only the first round. | The test runs scheduler rounds until its run is sent (`send_until_mine`), as `claim_until_mine` already does for claims (`edea02f4`). | `test_scheduled_jobs.py` passes in the targeted run |

**PERF-11 measurement (decided 2027-01-01: it stays wall-clock, as TC-PERF-07 defines it).** The 344 ms p95 was measured locally while other heavy suites (world generator, web, MVP 2 runs) ran in parallel on the same machine. Alone it measured 81 ms. The test now times 100 packages after 10 untimed ones, with the 300 ms bound unchanged (`ec133c3b`). CI runs the integration suite serially (no xdist) on its own runner. In the serial full run at `bc9a52b3` it measured p95 89.3 ms and median 74.0 ms.

## DEV-01..03: this branch against `main` `cc499a6d`

The main numbers came from `git archive cc499a6d` on `PYTHONPATH`, with main's config and prompts (`AUTONOETIC_CONFIG_DIR`, `AUTONOETIC_PROMPTS_DIR`). Both sides used the same built worlds. The runs printed their pipelines: main `v0 v0 v0`, this branch `v1 v1 v1`.

**No DEV score changed.** Only wall-clock latency (E26) differs between runs. Why:

- The MVP 1 harness scores answers and retrieval (E01–E13, E26, E28). These don't read the proactive pipeline's output. On v1 that pipeline records needs and suggestions beside the answers. The replay digests are equal.
- The MVP 2 run is model-free on gold, and none of its scorers reads the three settings. Its `results.json` files are byte-for-byte equal in content (0 differences).
- The MVP 3 `--database` stages (E17, E19, E14 and the rest) call the v1 detector and the v1 generator and timing code directly, on both sides. Their `results.json` files are equal (0 differences).

### MVP 1 stub harness (scripted stub model), conditions A, B, B', C

| World | Cond | answer_match_rate | citation_accuracy | e06_recall_at_10 | e06_mrr | e08_grounded_rate | e08_unsupported_rate | e12_residue | e13_violations | errors | same as main |
|---|---|---|---|---|---|---|---|---|---|---|---|
| dev-01 | A | 0.0 | None | 0.0 | 0.0 | None | None | 0 | 0 | 0 | yes |
| dev-01 | B | 0.4348 | 1.0 | 0.5 | 0.3417 | 1.0 | 0.0 | 0 | 0 | 0 | yes |
| dev-01 | B' | 0.3913 | 0.8889 | 0.4375 | 0.301 | 1.0 | 0.0 | 0 | 0 | 0 | yes |
| dev-01 | C | 0.5652 | 0.9231 | 0.6667 | 0.4625 | 1.0 | 0.0 | 0 | 0 | 0 | yes |
| dev-02 | A | 0.0 | None | 0.0 | 0.0 | None | None | 0 | 0 | 0 | yes |
| dev-02 | B | 0.4783 | 1.0 | 0.5833 | 0.3715 | 0.9167 | 0.0833 | 0 | 0 | 0 | yes |
| dev-02 | B' | 0.3913 | 1.0 | 0.5 | 0.4286 | 0.9 | 0.1 | 0 | 0 | 0 | yes |
| dev-02 | C | 0.5217 | 1.0 | 0.8333 | 0.6309 | 0.8571 | 0.1429 | 0 | 0 | 0 | yes |
| dev-03 | A | 0.0 | None | 0.0 | 0.0 | None | None | 0 | 0 | 0 | yes |
| dev-03 | B | 0.6087 | 1.0 | 0.7153 | 0.3988 | 1.0 | 0.0 | 0 | 0 | 0 | yes |
| dev-03 | B' | 0.3043 | 1.0 | 0.4028 | 0.2899 | 1.0 | 0.0 | 0 | 0 | 0 | yes |
| dev-03 | C | 0.5652 | 1.0 | 0.875 | 0.5689 | 1.0 | 0.0 | 0 | 0 | 0 | yes |

Replay digests equal on all three worlds: True.

### MVP 3 model-free run with `--database` (product)

| World | Measure | Product | Target | Same as main |
|---|---|---|---|---|
| dev-01 | Need decision F1 (E17) | 0.8889 | >= 0.75 | yes |
| dev-01 | Delivery F1 (E18) | 1.0 | >= 0.75 | yes |
| dev-01 | Share inside the gold window (E18) | 1.0 | >= None | yes |
| dev-01 | Useful suggestions (E19) | 0.9231 | >= 0.75 | yes |
| dev-01 | Unnecessary interruptions (E20) | 0.0 | <= 0.15 | yes |
| dev-01 | Duplicate interruptions (E20) | 0.0 | <= 0.0 | yes |
| dev-01 | Plan feasibility (E22) | 1.0 | >= None | yes |
| dev-01 | Constraint satisfaction (E22) | 1.0 | >= None | yes |
| dev-01 | Checkpoint linkage (E22) | 1.0 | >= None | yes |
| dev-01 | Drift precision (E23) | 1.0 | >= None | yes |
| dev-01 | Drift recall (E23) | 1.0 | >= None | yes |
| dev-01 | Conflict precision (E23) | 1.0 | >= None | yes |
| dev-01 | Conflict recall (E23) | 1.0 | >= None | yes |
| dev-01 | Personalisation rubric (proposed) (E14) | 1.0 | >= None | yes |
| dev-02 | Need decision F1 (E17) | 0.9286 | >= 0.75 | yes |
| dev-02 | Delivery F1 (E18) | 0.8974 | >= 0.75 | yes |
| dev-02 | Share inside the gold window (E18) | 0.875 | >= None | yes |
| dev-02 | Useful suggestions (E19) | 0.8462 | >= 0.75 | yes |
| dev-02 | Unnecessary interruptions (E20) | 0.0 | <= 0.15 | yes |
| dev-02 | Duplicate interruptions (E20) | 0.0 | <= 0.0 | yes |
| dev-02 | Plan feasibility (E22) | 1.0 | >= None | yes |
| dev-02 | Constraint satisfaction (E22) | 1.0 | >= None | yes |
| dev-02 | Checkpoint linkage (E22) | 1.0 | >= None | yes |
| dev-02 | Drift precision (E23) | 1.0 | >= None | yes |
| dev-02 | Drift recall (E23) | 1.0 | >= None | yes |
| dev-02 | Conflict precision (E23) | 1.0 | >= None | yes |
| dev-02 | Conflict recall (E23) | 0.5 | >= None | yes |
| dev-02 | Personalisation rubric (proposed) (E14) | 0.975 | >= None | yes |
| dev-03 | Need decision F1 (E17) | 0.9286 | >= 0.75 | yes |
| dev-03 | Delivery F1 (E18) | 0.9273 | >= 0.75 | yes |
| dev-03 | Share inside the gold window (E18) | 0.875 | >= None | yes |
| dev-03 | Useful suggestions (E19) | 0.9231 | >= 0.75 | yes |
| dev-03 | Unnecessary interruptions (E20) | 0.0 | <= 0.15 | yes |
| dev-03 | Duplicate interruptions (E20) | 0.0 | <= 0.0 | yes |
| dev-03 | Plan feasibility (E22) | 1.0 | >= None | yes |
| dev-03 | Constraint satisfaction (E22) | 1.0 | >= None | yes |
| dev-03 | Checkpoint linkage (E22) | 1.0 | >= None | yes |
| dev-03 | Drift precision (E23) | 1.0 | >= None | yes |
| dev-03 | Drift recall (E23) | 1.0 | >= None | yes |
| dev-03 | Conflict precision (E23) | 1.0 | >= None | yes |
| dev-03 | Conflict recall (E23) | 0.5 | >= None | yes |
| dev-03 | Personalisation rubric (proposed) (E14) | 0.9688 | >= None | yes |

Checks failed: dev-01 none, dev-02 none, dev-03 none


### MVP 2 model-free run (conditions; every check passed on both sides)

**dev-01 (development)**

| Condition | Graph | Temporal | identity | graph | longitudinal | forgetting | conflicts | rerank | trust | brief | why_not |
|---|---|---|---|---|---|---|---|---|---|---|---|
| C | True | True | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 |
| C-graph | False | True | 1.0 | 0.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 |
| C-temporal | True | False | 1.0 | 1.0 | 1.0 | 0.4167 | 0.5833 | 1.0 | 1.0 | 1.0 | 1.0 |

**dev-02 (development)**

| Condition | Graph | Temporal | identity | graph | longitudinal | forgetting | conflicts | rerank | trust | brief | why_not |
|---|---|---|---|---|---|---|---|---|---|---|---|
| C | True | True | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 |
| C-graph | False | True | 1.0 | 0.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 |
| C-temporal | True | False | 1.0 | 1.0 | 1.0 | 0.4167 | 0.5714 | 1.0 | 1.0 | 1.0 | 1.0 |

**dev-03 (development)**

| Condition | Graph | Temporal | identity | graph | longitudinal | forgetting | conflicts | rerank | trust | brief | why_not |
|---|---|---|---|---|---|---|---|---|---|---|---|
| C | True | True | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 |
| C-graph | False | True | 1.0 | 0.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 |
| C-temporal | True | False | 1.0 | 1.0 | 1.0 | 0.4167 | 0.6667 | 1.0 | 1.0 | 1.0 | 1.0 |

## Not covered

- VAL and TEST, which are held out.
- The real model (`local` profile): this run is model-free or stub only.
- #158 (product terms 1.1) had not landed when this run was made. When it lands it is merged here and the MVP 1 harness is re-run to confirm identical scores.
