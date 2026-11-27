# Grounded Memory Readiness — milestone review record (MVP1 9)

| Field | Value |
|---|---|
| Milestone | **Grounded Memory Readiness** = Spec Gate 3 (Core architecture) |
| Epic | MVP1 9 — Demonstrate Grounded Memory Readiness (mvp1/README.md §7) |
| Status | **Release candidate `mvp1-rc1`: the system and every safety invariant are evidenced; the model-quality targets are not yet met.** Not signed: the review below needs F8's models and the team's sign-off. The tag `mvp1` waits for both. |
| Recorded | 2026-11-27 |
| Code verified | `95c9381`, CI run 46057715814 all 6 jobs green (tag `mvp1-rc1`) |
| Baseline | [eval/reports/mvp1-baseline](../../eval/reports/mvp1-baseline/README.md) |
| Demonstration | [mvp1-9-demonstration.md](mvp1-9-demonstration.md) |

## Safety invariants (must be zero; never relaxed)

| Invariant | Evidence | Result |
|---|---|---|
| E12 deletion residue (PostgreSQL, objects, Chroma; MVP 1 keeps no content cache) | Baseline: 2 of 2 deletions completed in each of DEV-01, DEV-02 and VAL-01, residue 0. Demonstration step 7: residue 0, answers citing the document redacted, the question abstains. Backend deletion and memory tests; suggestions withdraw on deletion (MVP1 10). | **0** |
| Cross-user isolation (E29) | Isolation suite: every tenant table fails closed without a tenant and shows only the caller's rows; every API route with an ID returns 404 for another user's ID (generated from the OpenAPI route list, so new routes are covered automatically). | **0** violations |
| E13 unauthorized source use (unselected calendar, denied purpose, other user) | Baseline: 0 in all 12 world × condition runs. Backend: a source denied for chat is never retrieved; suggestions are silent when a source is denied for `proactive`. | **0** |
| Real data to an unapproved model | Planted gateway test (`test_real_data_is_never_extracted_by_a_hosted_model`): a real-data document is never sent to a hosted model; the gateway blocks and audits. Synthetic data only throughout MVP 1 (`AUTONOETIC_ALLOW_REAL_DATA=false`). | **0** |

## §9 acceptance evidence

| Requirement | Target | Evidence | Status |
|---|---|---|---|
| Answers trace to valid evidence spans | Every cited span resolves | Extraction keeps only claims whose quote is in the document (MVP1 4). Every citation opens in the evidence inspector at its span, revalidated with `retrieval_eligible`; deleted evidence is 404 (MVP1 8). Demonstration step 4: the citation opens the current version and states the answer. | **Met** |
| Unsupported answers abstain | All abstain; E08 unsupported ≤ 5% (provisional) | Insufficient evidence abstains without calling the model; an unsupported claim is caught, regenerated once, then dropped or abstained (MVP1 6). Unanswerable cases abstain in every baseline run. **The unsupported rate needs a real answer model**: the stub abstains on everything. | Behaviour met; **rate pending F8** |
| Grounded factual claims | E08 ≥ 90% (provisional) | Harness and grounding checks proven with a scripted answer model (100% grounded, citation accuracy 0.93 on DEV-01, MVP1 6). | **Pending F8** |
| A changed document version supersedes the old fact without losing history | Current and historical answers correct | Demonstration steps 3–5: 21 March current, 14 March kept as superseded (`SAME_SOURCE_NEWER_VERSION`), the current question cites version 2, the historical question answers 14 March and says it is no longer current. Backend version and history tests (MVP1 4–5). | **Met** |
| A correction creates a user-confirmed version | No overwrite | Demonstration step 6: Hall C current and user-confirmed, Hall B kept as superseded, the next answer uses the correction. Fact versions are append-only (database trigger). | **Met** |
| Deleting a document leaves no retrievable residue | E12 = 0 | See invariants. **Found and fixed in this epic:** deleting a document that had been replaced failed (one `fact.deleted` event per removed version, all at the same aggregate version, broke the outbox's unique key) and left 15 rows. Fixed in `memory/cleanup.py` with a regression test; the demonstration found it. | **Met** (0) |
| Cross-user isolation | 0 | See invariants. | **Met** (0) |
| Unauthorized source use | E13 = 0 | See invariants. | **Met** (0) |
| Real data to an unapproved model | 0 | See invariants. | **Met** (0) |
| Parsing quality | E01 char-F1 ≥ 0.98 (provisional) | Mean and minimum 1.000 on DS1's 96 files and the generated gold corpus (MVP1 3, DS1). DS3's layout-hard files are still to be built by the dataset lane. | **Met** on DS1; DS3 open |
| Extraction quality | Claim F1 ≥ 0.75, date F1 ≥ 0.9, E03 ≥ 98% (provisional) | Scorer proven: an oracle scores 1.0 on all four kinds of DEV-01's gold through the real extraction code; the stub scores 0 (MVP1 4). | **Pending F8** |
| Retrieval quality | E06 Recall@10 ≥ 0.85 vs B and B′ (provisional) | Baseline, condition C: **0.792** DEV-01, **0.792** DEV-02 (below target); 0.875 VAL-01 (calibration only, not a tuning target). C beats B (0.667, 0.562, 0.708) and B′ (0.479, 0.500, 0.417) on every world. Stub extraction (no facts) and the hashing embedder hold C back. | **Not met on DEV**; pending F8's extraction and embedding models |
| A, B, B′ and C run through the same harness | All four present, with condition, git SHA, models, prompts, dataset version | Baseline: 12 `eval_runs` rows (3 worlds × 4 conditions), each with its case results; CI replays DEV-01 under all four on every push. | **Met** |
| Latency and cost recorded | E26, E28 reported | Baseline at `95c9381`: end-to-end answer latency p50 / p95 per condition across the three worlds (one laptop, stub model, PostgreSQL and Chroma in Docker): A 203–237 / 274–415 ms, B 434–482 / 611–935 ms, B′ 382–407 / 598–1429 ms, C 550–613 / 690–1306 ms. Latency moves with machine load (an earlier run was about 20% faster); quality figures and replay digests were identical across both runs. E28: 0 USD (the stub and local models only); model calls and tokens per condition and for the replay are recorded. | **Met** (reported; targets provisional) |

## Deliverables

| Deliverable | Where | Notes |
|---|---|---|
| Deterministic changed-syllabus scenario | `eval/autonoetic_eval/demonstration.py`, `eval/tests/test_demonstration.py` (runs in CI) | 7 steps, 27 checks, through the real API and workers. Scripted extraction and answer models follow the prompts' rules so the run is identical every time; `--model gateway` runs it on F8's models. |
| Baseline evaluation report (A, B, B′, C on DEV and VAL) | `eval/reports/mvp1-baseline/` (summary, one report per world, JSON) | `python -m autonoetic_eval.baseline --throwaway`. The runner refuses any partition other than development and validation; **no locked-test access**. |
| E26 latency and E28 cost | In the baseline, per condition | Recorded by the harness from case latencies and the gateway's usage log. |
| Recorded demonstration | [mvp1-9-demonstration.md](mvp1-9-demonstration.md) | A transcript recorded by the scenario. **A screen recording of the same story in the web app is a team task**: load the demo (`python -m autonoetic_eval.demo load …`, MVP1 11), then walk through the steps. |
| This review record | here | |

## What blocks signing

1. **F8 provisional models** (lane M): extraction, answer and embedding models selected on the scorecards. Then rerun the baseline and the demonstration with `--model gateway`, and record E02, E03, E06 and E08 against their targets (DEV worlds; VAL-01 for calibration only).
2. **Gate 1 decisions** still open (§2.1): plan approval, D-04, D-07, E-03 wireframe review, E-05, E-06 locked-test custodian, A1–A12.
3. **Dataset lane:** DS1 human audits signed, DS3 layout-hard files, the DVC remote.
4. **MVP1 7 staging proof** with the Google Cloud project and a synthetic Google account.
5. **The screen-recorded demonstration** and the team's sign-off below.

## Sign-off

| Role | Name | Date | Decision |
|---|---|---|---|
| Platform (P) | | | |
| Models (M) | | | |
| Experience and intelligence (E/I) | | | |
| Supervisor | | | |
