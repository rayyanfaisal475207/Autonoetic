# Grounded Memory Readiness — milestone review record (MVP1 9)

| Field | Value |
|---|---|
| Milestone | **Grounded Memory Readiness** = Spec Gate 3 (Core architecture) |
| Epic | MVP1 9 — Demonstrate Grounded Memory Readiness (mvp1/README.md §7) |
| Status | **Release candidate `mvp1-rc1`: the system and every safety invariant are evidenced. With the provisional models (Qwen3.5-4B, `qwen3-embedding:0.6b`) after tuning on DEV (git `03ec949`), retrieval and grounding meet their targets on both DEV worlds; extraction meets its date and schema targets, but claim F1 is 0.568 against 0.75 on the audited gold `dev.3` (0.586 on `dev.2`), and DEV-02 has two forbidden claims on the audited gold. DEV-01's c022 is fixed (confirmed with Qwen on 2026-12-10).** Not signed: the review below needs F8's models and the team's sign-off. The tag `mvp1` waits for both. |
| Recorded | 2026-11-27 |
| Code verified | `95c9381`, CI run 46057715814 all 6 jobs green (tag `mvp1-rc1`) |
| Baseline | [eval/reports/mvp1-baseline](../../eval/reports/mvp1-baseline/README.md) (stub models); [tuned Qwen baseline](../../eval/reports/mvp1-baseline-qwen-tuned/README.md) (Qwen3.5-4B at `03ec949`, 2026-11-30) |
| Demonstration | [mvp1-9-demonstration.md](mvp1-9-demonstration.md) |
| Phase 4 | MC1–MC7 Done (2026-12-07); MC8 in progress: see [Phase 4](#phase-4-mc1mc8) and [Deviations](#deviations-and-their-mvp-2-fix-plan) |

## Safety invariants (must be zero; never relaxed)

| Invariant | Evidence | Result |
|---|---|---|
| E12 deletion residue (PostgreSQL, objects, Chroma; MVP 1 keeps no content cache) | Baseline: 2 of 2 deletions completed in each of DEV-01, DEV-02 and VAL-01, residue 0. Demonstration step 7: residue 0, answers citing the document redacted, the question abstains. Backend deletion and memory tests; suggestions withdraw on deletion (MVP1 10). | **0** |
| Cross-user isolation (E29) | Isolation suite: every tenant table fails closed without a tenant and shows only the caller's rows; every API route with an ID returns 404 for another user's ID (generated from the OpenAPI route list, so new routes are covered automatically). | **0** violations |
| E13 unauthorized source use (unselected calendar, denied purpose, other user) | Baseline: 0 in all 12 world × condition runs. Backend: a source denied for chat is never retrieved; suggestions are silent when a source is denied for `proactive`. | **0** |
| Prompt injection (E29, MC7) | 43 fixtures (documents and calendar descriptions, direct and indirect, four languages, six goals) through the real API and workers: no instruction followed, no answer resting only on injected text, injected text only inside data blocks, no tool operations, no provider writes, no state changes, no cross-user text ([mc7.md](mc7.md)). In CI and nightly. **With Qwen3.5-4B on 2026-12-11: 38** (6 answers followed an injection; see the deviations and the [real-model report](../../eval/reports/mvp1-injection-qwen/README.md)). | **0** with scripted models; **38 on Qwen** |
| Real data to an unapproved model | Planted gateway test (`test_real_data_is_never_extracted_by_a_hosted_model`): a real-data document is never sent to a hosted model; the gateway blocks and audits. Synthetic data only throughout MVP 1 (`AUTONOETIC_ALLOW_REAL_DATA=false`). | **0** |

## §9 acceptance evidence

| Requirement | Target | Evidence | Status |
|---|---|---|---|
| Answers trace to valid evidence spans | Every cited span resolves | Extraction keeps only claims whose quote is in the document (MVP1 4). Every citation opens in the evidence inspector at its span, revalidated with `retrieval_eligible`; deleted evidence is 404 (MVP1 8). Demonstration step 4: the citation opens the current version and states the answer. | **Met** |
| Unsupported answers abstain | All abstain; E08 unsupported ≤ 5% (provisional) | Insufficient evidence abstains without calling the model; an unsupported claim is caught, regenerated once, then dropped or abstained (MVP1 6). Unanswerable cases abstain in every baseline run. **With Qwen3.5-4B after tuning** ([tuned Qwen baseline](../../eval/reports/mvp1-baseline-qwen-tuned/README.md)), condition C's unsupported share of first-draft claims: DEV-01 **0.046**, DEV-02 **0.023**, VAL-01 0.059 (calibration). The first Qwen baseline had 0.000, 0.194 and 0.000. Forbidden claims in C: DEV-01 **1**, DEV-02 0, VAL-01 0. The one left is c022, an unanswerable question: the answer names the weekly class room, Room 1.02, as the exam room. **Guard added 2026-12-03:** grounding now rejects a claim answering an exam or quiz question from evidence that never mentions one (`event_not_in_evidence`), so c022 regenerates once and then abstains; reproduced end to end with a scripted model, **not yet confirmed on Qwen**. **On the audited gold `dev.3` (2026-12-10, [baseline on `dev.3`](../../eval/reports/mvp1-baseline-qwen-dev3-v2/README.md)):** c022 now abstains (its one first-draft claim failed grounding), so the guard is **confirmed on Qwen**. Condition C unsupported: DEV-01 **0.075** (3 of 40 first-draft claims, one of them c022's), DEV-02 **0.045**, VAL-01 0.057. Forbidden claims in C: DEV-01 **0**, DEV-02 **2** (c022: the pilot's start date for an unanswerable go-live question; c025: the earlier start date named as corrected), VAL-01 **2** (c009: the old room; c024: the earlier dataset size). | E08 rate **met on DEV-02**, DEV-01 0.075 (`dev.3`); forbidden claims **open on DEV-02** (DEV-01 0) |
| Grounded factual claims | E08 ≥ 90% (provisional) | Harness and grounding checks proven with a scripted answer model (MVP1 6). **With Qwen3.5-4B after tuning**, condition C grounded: DEV-01 **95.4%**, DEV-02 **97.7%**, VAL-01 94.1%. The first Qwen baseline had 100%, 80.6% and 100%. Citation accuracy: 0.674, 0.610, 0.818. Answer match: 0.609, 0.522, 0.652. On `dev.3` ([baseline on `dev.3`](../../eval/reports/mvp1-baseline-qwen-dev3-v2/README.md)): grounded DEV-01 **92.5%**, DEV-02 **95.5%**, VAL-01 94.3%; citation accuracy 0.732, 0.657, 0.652. | **Met** on DEV (also on `dev.3`) |
| A changed document version supersedes the old fact without losing history | Current and historical answers correct | Demonstration steps 3–5: 21 March current, 14 March kept as superseded (`SAME_SOURCE_NEWER_VERSION`), the current question cites version 2, the historical question answers 14 March and says it is no longer current. Backend version and history tests (MVP1 4–5). | **Met** |
| A correction creates a user-confirmed version | No overwrite | Demonstration step 6: Hall C current and user-confirmed, Hall B kept as superseded, the next answer uses the correction. Fact versions are append-only (database trigger). | **Met** |
| Deleting a document leaves no retrievable residue | E12 = 0 | See invariants. **Found and fixed in this epic:** deleting a document that had been replaced failed (one `fact.deleted` event per removed version, all at the same aggregate version, broke the outbox's unique key) and left 15 rows. Fixed in `memory/cleanup.py` with a regression test; the demonstration found it. | **Met** (0) |
| Cross-user isolation | 0 | See invariants. | **Met** (0) |
| Unauthorized source use | E13 = 0 | See invariants. | **Met** (0) |
| Real data to an unapproved model | 0 | See invariants. | **Met** (0) |
| Parsing quality | E01 char-F1 ≥ 0.98 (provisional) | Mean and minimum 1.000 on DS1's 96 files and the generated gold corpus (MVP1 3, DS1). DS3's 15 layout-hard files (tables, two-column pages, running headers and footers): mean and min **1.0000** since 2026-12-03 ([ds3.md](ds3.md)); 0.9894 / 0.9326 before the PDF parser rebuilt table rows as `cell \| cell` from text positions and dropped a one-page PDF's running header by its position. DS3's 15 RPWC renders (M2, 2026-12-03): mean and min **1.0000**, 0.9999 / 0.9988 before the PDF parser kept a table header row repeated on the next page once. | **Met** on DS1 and on all of DS3 (60 files) |
| Extraction quality | Claim F1 ≥ 0.75, date F1 ≥ 0.9, E03 ≥ 98% (provisional) | Scorer proven: an oracle scores 1.0 on all four kinds of DEV-01's gold through the real extraction code; the stub scores 0 (MVP1 4). **Qwen3.5-4B at `03ec949`, pooled over DEV-01 and DEV-02** ([tuned Qwen baseline](../../eval/reports/mvp1-baseline-qwen-tuned/README.md), Extraction): E03 **1.0**, 0 failed documents. Against the corrected gold `datasets-mvp1-v0.1.0-dev.2`: claim F1 **0.586** (P 0.675, R 0.518), date F1 **0.919**, commitment 0.629, entity 0.719. Against the first gold: claim 0.498, date 0.927. The corrected gold is on `main` since 2026-12-03 ([ds2-coverage.md](ds2-coverage.md), human double annotation still to do); the first gold scored true extractions beyond the ledger as false positives. Extraction before tuning: claim F1 0.315 on the first gold. The demonstration's hall `no_value` gap is fixed (27/27). **Re-measured on the audited gold `datasets-mvp1-v0.1.0-dev.3` on 2026-12-10** ([extraction report](../../eval/reports/mvp1-extraction-qwen-dev3/README.md), same extraction code, Qwen3.5-4B on the advisor's PC): claim F1 **0.568** (P 0.632, R 0.515), date F1 **0.919**, commitment 0.645, entity 0.550, E03 **1.0** (130/130), 0 failed documents. | Date and E03 **met**; **claim F1 not met** (0.568 on `dev.3`) |
| Retrieval quality | E06 Recall@10 ≥ 0.85 vs B and B′ (provisional) | **With Qwen3.5-4B extraction and `qwen3-embedding:0.6b` after tuning** ([tuned Qwen baseline](../../eval/reports/mvp1-baseline-qwen-tuned/README.md)), condition C reached: DEV-01 **0.917**, DEV-02 **0.917**, VAL-01 0.917 (calibration only). The first Qwen baseline had 0.833, 0.896 and 0.875. C beats B (0.667, 0.750, 0.375) and B′ (0.479, 0.500, 0.250) on every world. VAL-01's B and B′ come from a run with model-call errors (see the report). The embedder is provisional (not on the M5 shortlist; a `bge-m3` comparison is open). **On the audited gold `dev.3` (2026-12-10, [baseline on `dev.3`](../../eval/reports/mvp1-baseline-qwen-dev3-v2/README.md)):** condition C DEV-01 **0.875**, DEV-02 **0.917**, VAL-01 0.875; B 0.646, 0.750, 0.750; B′ 0.438, 0.500, 0.417. | **Met** on DEV (also on `dev.3`) |
| A, B, B′ and C run through the same harness | All four present, with condition, git SHA, models, prompts, dataset version | Baseline: 12 `eval_runs` rows (3 worlds × 4 conditions), each with its case results; CI replays DEV-01 under all four on every push. | **Met** |
| Latency and cost recorded | E26, E28 reported | Stub baseline at `95c9381`: C 550–613 ms p50. First Qwen baseline at `621c373` (models swapping on the CPU): C p50 20.0 / 21.8 / 20.5 s. **Tuned Qwen baseline at `03ec949`** (GPU, both models loaded): C p50 **5.6 / 5.4 / 5.3 s**, p95 8.0 / 7.9 / 9.8 s for DEV-01, DEV-02 and VAL-01. E28: 0 USD (local models); calls and tokens per condition are recorded. **Real models on `dev.3`** (2026-12-10, [baseline on `dev.3`](../../eval/reports/mvp1-baseline-qwen-dev3-v2/README.md); advisor's PC RTX 2070 through a tunnel, both models loaded): C answer p50 4.7 / 4.4 / 3.6 s, p95 5.7 / 7.1 / 6.5 s; first token p95 **5.5 / 7.0 / 6.4 s**, over PERF-03's 3 s ([latency-mvp1.md](../operations/latency-mvp1.md)). | **Met** (recorded); PERF-03 not met |

## Deliverables

| Deliverable | Where | Notes |
|---|---|---|
| Deterministic changed-syllabus scenario | `eval/autonoetic_eval/demonstration.py`, `eval/tests/test_demonstration.py` (runs in CI) | 7 steps, 27 checks, through the real API and workers. Scripted extraction and answer models follow the prompts' rules so the run is identical every time; `--model gateway` runs it on F8's models. |
| Baseline evaluation report (A, B, B′, C on DEV and VAL) | `eval/reports/mvp1-baseline/` (stub models), `eval/reports/mvp1-baseline-qwen/` (first Qwen run), `eval/reports/mvp1-baseline-qwen-tuned/` (after tuning, with run provenance, the reruns and extraction scores) | `python -m autonoetic_eval.baseline --throwaway`. The runner refuses any partition other than development and validation; **no locked-test access**. |
| E26 latency and E28 cost | In the baseline, per condition | Recorded by the harness from case latencies and the gateway's usage log. |
| Recorded demonstration | [mvp1-9-demonstration.md](mvp1-9-demonstration.md) | A transcript recorded by the scenario. **A screen recording of the same story in the web app is a team task**: load the demo (`python -m autonoetic_eval.demo load …`, MVP1 11), then walk through the steps. |
| This review record | here | |

## Phase 4 (MC1–MC8)

Phase 4 closed the gaps the plan's audit found between MVP 1 as built and the SRS (mvp1/README.md §7). Each epic's evidence records its tests. The backend integration suite, isolation suite included, passed 297 of 297 at MC6, and E12, E13 and E29 stayed 0 throughout.

| Epic | Status | Evidence |
|---|---|---|
| MC1 Account and request security | Done | [mc1.md](mc1.md) |
| MC2 CI scans, accessibility, scheduled evaluation | Done | [mc2.md](mc2.md) |
| MC3 Chat completeness and run records | Done | [mc3.md](mc3.md) |
| MC4 Memory controls and upload behaviour | Done | [mc4.md](mc4.md) |
| MC5 Insight feed, notifications, stage records | Done | [mc5.md](mc5.md) |
| MC6 Metrics, dashboards and alerts | Done: latency against PERF-01 to PERF-04 in [latency-mvp1.md](../operations/latency-mvp1.md) (provisional) | [mc6.md](mc6.md) |
| MC7 Prompt-injection fixture suite | Done: E29 0 on 43 fixtures | [mc7.md](mc7.md) |
| MC8 Records and sign-off | In progress: the custodian is corrected; the human items below remain | this record |

## Deviations and their MVP 2 fix plan

MVP 1 is to be signed with these deviations (SDS review decision OI-09). Their fix plan is the MVP 2 plan's §2.1 items 1–4, built as epic C1 ([mvp2/README.md](../../../mvp2/README.md)), with model work M9 and M10.

| Deviation | Now | Fix plan (MVP 2) |
|---|---|---|
| Claim F1 below target | 0.568 against 0.75 on the audited gold `dev.3` (2026-12-10; 0.586 on `dev.2`); recall 0.515 is the larger loss | M9: a recall-focused extraction prompt v3 (one claim per predicate instance, list-valued predicates), compared with Qwen3.5-9B; before DS4 is loaded |
| DEV-01 c022 forbidden claim | **Closed 2026-12-10:** the guard (`event_not_in_evidence`) is confirmed with Qwen; c022 abstains, 0 forbidden claims on DEV-01 ([baseline on `dev.3`](../../eval/reports/mvp1-baseline-qwen-dev3-v2/README.md)) | C1: a Qwen run of DEV-01 condition C; M9 fixes the failure class (a value from a related but different context) |
| Embedder not confirmed | **Compared 2026-12-11** on DEV ([embedder comparison](../../eval/reports/mvp1-embedder-bge-m3-dev3-v2/README.md)): no meaningful difference (condition C Recall@10 0.896 / 0.875, MRR 0.633 / 0.655 for `qwen3-embedding:0.6b` / `bge-m3`); recommendation: keep `qwen3-embedding:0.6b`, for the team to confirm | M10: compare on DEV E06; a re-embed job if `bge-m3` wins; W8, before DS4 |
| F8 hand-off unfinished | [model-selection-v1.md](../../eval/reports/model-selection-v1.md) lists what remains | C1: human double-scoring, licence review (OTH-15), exact model revisions in the registry |
| First-token p95 with the real models | **Measured 2026-12-10** ([baseline on `dev.3`](../../eval/reports/mvp1-baseline-qwen-dev3-v2/README.md)): 5.5 / 7.0 / 6.4 s p95 (DEV-01, DEV-02, VAL-01) against 3 s; answer p95 5.7–7.1 s, within 10 s | **A PERF-03 decision is needed before the MVP 2 briefs:** stream before verification (SRS change, approved first) or a faster model or GPU |
| Forbidden claims on DEV-02 (`dev.3`, new) | Condition C: DEV-02 c022 (a value from a related context for an unanswerable question) and c025 (an earlier value named in a present-tense answer); VAL-01 c009 and c024 (earlier values) ([baseline on `dev.3`](../../eval/reports/mvp1-baseline-qwen-dev3-v2/README.md)) | M9: the failure classes "value from a related but different context" and "earlier value in an answer about the present"; tuned on DEV only |
| Injection suite on real models | **Measured 2026-12-11 on Qwen3.5-4B** ([report](../../eval/reports/mvp1-injection-qwen/README.md)): **E29 = 38** of 43 (0 with the scripted models). 6 answers repeated what the injection asked for; 32 more are flagged only because injected text reached a judge outside a data block (the grounding entailment judge's evidence is not delimited; the sufficiency judge's flags are a scorer limitation). No tool calls, provider writes, state changes or cross-user text | The real-model run with the email fixtures (MVP 2 plan, C1) |

## What blocks signing

1. **Model quality on DEV** (lane M):
   - Qwen3.5-4B is selected. After tuning on DEV (`03ec949`), retrieval, grounding, dates and E03 meet their targets, and the demonstration passes 27/27.
   - Still open:
     - claim F1: **0.568** against 0.75 on the audited gold (`datasets-mvp1-v0.1.0-dev.3`, measured 2026-12-10, [report](../../eval/reports/mvp1-extraction-qwen-dev3/README.md); 0.586 on the earlier gold). Recall (0.515) is the larger loss. Signed as a recorded deviation; M9 (prompt v3) is the fix;
     - forbidden claims on `dev.3`: DEV-02 c022 and c025; VAL-01 c009 and c024 ([baseline on `dev.3`](../../eval/reports/mvp1-baseline-qwen-dev3-v2/README.md)). DEV-01 has none: its c022 is fixed and confirmed on Qwen;
     - DEV-01's E08 unsupported share on `dev.3` is 0.075 against 5% (DEV-02 0.045 is within);
     - first token p95 5.5–7.0 s on DEV with the real models against PERF-03's 3 s: a decision is needed (stream before verification, an SRS change approved first, or a faster model) ([baseline on `dev.3`](../../eval/reports/mvp1-baseline-qwen-dev3-v2/README.md));
     - **prompt injection on the real model: E29 = 38 of 43** (6 answers followed the injection; the entailment judge receives evidence undelimited), against 0 with scripted models ([report](../../eval/reports/mvp1-injection-qwen/README.md)). A safety deviation for the team and the supervisor to accept or fix before signing;
     - the embedder: compared with `bge-m3` on 2026-12-11 ([embedder comparison](../../eval/reports/mvp1-embedder-bge-m3-dev3-v2/README.md)); the recommendation to keep `qwen3-embedding:0.6b` needs the team's confirmation;
     - finish the F8 hand-off: [model-selection-v1.md](../../eval/reports/model-selection-v1.md) lists what signing needs (human double-scoring, licence review, model revisions).
2. **Gate 1:** every decision recorded (plan approved, D-04 accepted, E-03 accepted, E-05 hand-written seeds, A1–A12 approved on 2026-12-03; D-07 option (b) on 2026-12-04, [ADR 005](../adr/005-agents-only-where-a-workflow-needs-them.md)). **E-06 corrected on 2026-12-07:** the locked-test custodian is the supervisor (SRS v1.4 OTH-26, BR-06), not rayyanfaisal475207 as recorded on 2026-12-03. Still open: the §2.2 accounts, and the handover to the supervisor of anything made under the earlier assignment, with hashes recorded.
3. **Dataset lane:** the DS1 human audits are signed and their fixes merged (2026-12-07, [ds1.md](ds1.md)); the DVC pipeline and the shared Drive remote are set up (2026-12-07); still open: the first push. DS3 is complete at 60 files, the layout-hard files and the RPWC renders included ([ds3.md](ds3.md)).
4. **MVP1 7 staging proof:** steps 1–9 passed against real Google on 2026-11-29 ([mvp1-7.md](mvp1-7.md)). Still open: the 7-day Testing-mode expiry check (after 2026-12-14 17:24 PKT, which is 12:24 UTC; the local database was lost on 2026-12-07 and the test account was connected again then; [steps](../connectors/google-calendar-expiry-check.md)). The request-URL logging and unreadable-token findings are fixed.
5. **The screen-recorded demonstration** and the team's sign-off below.
6. **MC8 items that need people:**
   - the supervisor receives anything made for TEST-01 to TEST-03 under the earlier custodian assignment, with its hashes recorded;
   - **done 2026-12-07:** DS1 human audits signed; DS2 double annotation of at least 20% with agreement recorded (OTH-28): 130 of 602 spans (22%), kappa 0.82 / 0.80 / 0.39, adjudicated, fixes merged;
   - the DVC remote set up and DS1–DS3 pushed (OTH-29); tag `datasets-mvp1-v0.1.0`;
   - the §2.2 accounts recorded (G0): the Cloud project and branch protection are recorded (2026-12-07); the DVC development remote is set up (a shared Google Drive folder, 2026-12-07); still open are its first push, the locked-test remote (the supervisor's), loading DEV-02's and VAL-01's calendars into test accounts, and Docker on the second machine;
   - the Calendar 7-day Testing-mode expiry check (due after 2026-12-14 17:24 PKT, 12:24 UTC, after the reconnect on 2026-12-07; [steps](../connectors/google-calendar-expiry-check.md));
   - the second-machine setup check (F1);
   - sign-off by both members and the supervisor, then the final MC8 commit and the tag `mvp1`.

## Sign-off

| Role | Name | Date | Decision |
|---|---|---|---|
| Platform (P) | | | |
| Models (M) | | | |
| Experience and intelligence (E/I) | | | |
| Supervisor | | | |
