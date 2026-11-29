# Grounded Memory Readiness — milestone review record (MVP1 9)

| Field | Value |
|---|---|
| Milestone | **Grounded Memory Readiness** = Spec Gate 3 (Core architecture) |
| Epic | MVP1 9 — Demonstrate Grounded Memory Readiness (mvp1/README.md §7) |
| Status | **Release candidate `mvp1-rc1`: the system and every safety invariant are evidenced. With the provisional models (Qwen3.5-4B, `qwen3-embedding:0.6b`), retrieval meets its target on DEV-02 but is 0.017 short on DEV-01, and grounding meets its target on DEV-01 but not on DEV-02; extraction is not yet scored.** Not signed: the review below needs F8's models and the team's sign-off. The tag `mvp1` waits for both. |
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
| Unsupported answers abstain | All abstain; E08 unsupported ≤ 5% (provisional) | Insufficient evidence abstains without calling the model; an unsupported claim is caught, regenerated once, then dropped or abstained (MVP1 6). Unanswerable cases abstain in every baseline run. **With Qwen3.5-4B** ([Qwen baseline](../../eval/reports/mvp1-baseline-qwen/README.md)), condition C's unsupported share of first-draft claims was: DEV-01 **0.000**, DEV-02 **0.194**, VAL-01 0.000 (calibration). C still produced forbidden claims: 2 on DEV-01, 0 on DEV-02, 1 on VAL-01. | Behaviour met; **rate not met on DEV-02** |
| Grounded factual claims | E08 ≥ 90% (provisional) | Harness and grounding checks proven with a scripted answer model (MVP1 6). **With Qwen3.5-4B**, condition C grounded: DEV-01 **100%**, DEV-02 **80.6%**, VAL-01 100%. Citation accuracy: 0.562, 0.750, 0.794. Answer match: 0.435, 0.348, 0.565. | **Met on DEV-01, not on DEV-02** |
| A changed document version supersedes the old fact without losing history | Current and historical answers correct | Demonstration steps 3–5: 21 March current, 14 March kept as superseded (`SAME_SOURCE_NEWER_VERSION`), the current question cites version 2, the historical question answers 14 March and says it is no longer current. Backend version and history tests (MVP1 4–5). | **Met** |
| A correction creates a user-confirmed version | No overwrite | Demonstration step 6: Hall C current and user-confirmed, Hall B kept as superseded, the next answer uses the correction. Fact versions are append-only (database trigger). | **Met** |
| Deleting a document leaves no retrievable residue | E12 = 0 | See invariants. **Found and fixed in this epic:** deleting a document that had been replaced failed (one `fact.deleted` event per removed version, all at the same aggregate version, broke the outbox's unique key) and left 15 rows. Fixed in `memory/cleanup.py` with a regression test; the demonstration found it. | **Met** (0) |
| Cross-user isolation | 0 | See invariants. | **Met** (0) |
| Unauthorized source use | E13 = 0 | See invariants. | **Met** (0) |
| Real data to an unapproved model | 0 | See invariants. | **Met** (0) |
| Parsing quality | E01 char-F1 ≥ 0.98 (provisional) | Mean and minimum 1.000 on DS1's 96 files and the generated gold corpus (MVP1 3, DS1). DS3's 15 layout-hard files (tables, two-column pages, running headers and footers): mean 0.9894, min 0.9326 ([ds3.md](ds3.md)). The loss is PDF table rows without `" \| "` cell separators and one-page PDFs that keep their running header. DS3's 15 RPWC renders (M2) are still to do. | **Met** on DS1 and DS3 layout-hard; RPWC renders open |
| Extraction quality | Claim F1 ≥ 0.75, date F1 ≥ 0.9, E03 ≥ 98% (provisional) | Scorer proven: an oracle scores 1.0 on all four kinds of DEV-01's gold through the real extraction code; the stub scores 0 (MVP1 4). Not yet scored with Qwen3.5-4B. The demonstration on the gateway shows one gap: the correction step's hall is extracted without a value (`no_value`). | **Pending** (Qwen scoring run) |
| Retrieval quality | E06 Recall@10 ≥ 0.85 vs B and B′ (provisional) | **With Qwen3.5-4B extraction and `qwen3-embedding:0.6b`** ([Qwen baseline](../../eval/reports/mvp1-baseline-qwen/README.md)), condition C reached: DEV-01 **0.833**, DEV-02 **0.896**, VAL-01 0.875 (calibration only). With the stub and the hashing embedder these were 0.792, 0.792 and 0.875. C beats B (0.667, 0.708, 0.750) and B′ (0.479, 0.500, 0.417) on every world. The embedder is provisional (not on the M5 shortlist; a `bge-m3` comparison is open). | **Met on DEV-02; DEV-01 0.017 short** |
| A, B, B′ and C run through the same harness | All four present, with condition, git SHA, models, prompts, dataset version | Baseline: 12 `eval_runs` rows (3 worlds × 4 conditions), each with its case results; CI replays DEV-01 under all four on every push. | **Met** |
| Latency and cost recorded | E26, E28 reported | Stub baseline at `95c9381`: C 550–613 ms p50. **Qwen baseline at `621c373`** (one PC, the model swapping with the embedder): C p50 **20.0 / 21.8 / 20.5 s**, p95 26.1 / 28.1 / 28.2 s. B′ answers with one model call: p50 1.5–1.9 s. E28: 0 USD (local models); calls and tokens per condition are recorded. | **Met** (reported; latency well above a usable target) |

## Deliverables

| Deliverable | Where | Notes |
|---|---|---|
| Deterministic changed-syllabus scenario | `eval/autonoetic_eval/demonstration.py`, `eval/tests/test_demonstration.py` (runs in CI) | 7 steps, 27 checks, through the real API and workers. Scripted extraction and answer models follow the prompts' rules so the run is identical every time; `--model gateway` runs it on F8's models. |
| Baseline evaluation report (A, B, B′, C on DEV and VAL) | `eval/reports/mvp1-baseline/` (stub models), `eval/reports/mvp1-baseline-qwen/` (Qwen3.5-4B and `qwen3-embedding:0.6b`, with run provenance) | `python -m autonoetic_eval.baseline --throwaway`. The runner refuses any partition other than development and validation; **no locked-test access**. |
| E26 latency and E28 cost | In the baseline, per condition | Recorded by the harness from case latencies and the gateway's usage log. |
| Recorded demonstration | [mvp1-9-demonstration.md](mvp1-9-demonstration.md) | A transcript recorded by the scenario. **A screen recording of the same story in the web app is a team task**: load the demo (`python -m autonoetic_eval.demo load …`, MVP1 11), then walk through the steps. |
| This review record | here | |

## What blocks signing

1. **Model quality on DEV** (lane M):
   - Qwen3.5-4B is selected. The baseline and the demonstration (23/27 checks) have run on it.
   - Still open:
     - score extraction (E02, E03);
     - bring DEV-02's unsupported rate down to 5% and DEV-01's Recall@10 up to 0.85, tuning on DEV only;
     - fix the hall `no_value` in the demonstration;
     - confirm the embedder (a `bge-m3` comparison);
     - cut answer latency (about 20 s at p50).
2. **Gate 1 decisions** still open (§2.1): plan approval, D-04, D-07, E-03 wireframe review, E-05, E-06 locked-test custodian, A1–A12.
3. **Dataset lane:** DS1 human audits signed, DS3's RPWC renders (M2), the DVC remote. The DS3 layout-hard files are built ([ds3.md](ds3.md)).
4. **MVP1 7 staging proof:** steps 1–9 passed against real Google on 2026-11-29 ([mvp1-7.md](mvp1-7.md)). Still open: the 7-day Testing-mode expiry check (2026-12-06). The request-URL logging and unreadable-token findings are fixed.
5. **The screen-recorded demonstration** and the team's sign-off below.

## Sign-off

| Role | Name | Date | Decision |
|---|---|---|---|
| Platform (P) | | | |
| Models (M) | | | |
| Experience and intelligence (E/I) | | | |
| Supervisor | | | |
