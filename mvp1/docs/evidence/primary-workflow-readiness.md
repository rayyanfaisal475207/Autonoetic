# Primary Workflow Readiness: milestone review record (MVP 2, MVP2 9)

**Signed off on 2027-01-02 by Zarsham Waleed, Muhammad Rayyan Faisal and the project supervisor; tagged `mvp2`.** This record was written on 2027-01-02, after MVP 3 was signed and tagged `mvp3-rc1`. It was never written at the end of MVP 2. Nothing was re-run for it: every number comes from a report, test or decision that already existed, and each number keeps the date of its own run. Where something was not measured, the record says so and gives the reason. No VAL or TEST case, gold row or world content was opened; only scores from existing reports are quoted.

| Field | Value |
|---|---|
| Milestone | **Primary Workflow Readiness (Gate 4: mid-defense)**, SRS v1.4 §6.8, Table 75: the Personal World Model and the primary meeting-preparation workflow (Drive, Gmail, identity, Neo4j, conflicts), W8–12. Test Plan v1.1 §10.3 exit: "All MVP 2 cases pass; Section 6.3 exit evidence; demonstration complete". The Section 6.3 exit evidence is Table 10 |
| Epic | MVP2 9 Primary Workflow Readiness ([mvp2/README.md](../../../mvp2/README.md) §8 Phase 3 and §16; the §16 row still says "Not started") |
| Status | **Signed off 2027-01-02; tag `mvp2`.** The open items under [What still needs people](#what-still-needs-people) stay open after signing. 11 of the 26 targets below are met, 11 are deviations with a decision, none is left without a decision, and 4 were not measured. Of the 33 MVP 2 test cases, 28 pass as product tests, 3 eval cases meet their targets, 1 eval case (TC-4.12-07, E21) is a deviation and 1 (TC-4.12-04) is only partly covered. The MVP 2 demonstration was never run. The open human items are listed under [What still needs people](#what-still-needs-people) |
| Milestone reached | 2026-12-25 (Rayyan's decision, 2027-01-02). Basis, all dated 2026-12-25 in [GATE4_CLOSEOUT_PLAN.md](../../../mvp2/GATE4_CLOSEOUT_PLAN.md): decisions D1–D8, "All eight were decided by Rayyan on 2026-12-25" (§5.2); "The 17 targets at the close of Gate 4 (2026-12-25)" (§5.3), with VAL-01 and VAL-02 each run once that day; and round 9, "Gate 4 closes here" (§6; [round 9 report](../../eval/reports/gate4-r9-gold-and-scoring/README.md), 2026-12-25). No file in `mvp3/decisions/` is dated 2026-12-25. [M3-23](../../../mvp3/decisions/M3-23.md) (2026-12-26) takes up the items Gate 4 left open for the team, and cites round 9 and "the user's instruction of 2026-12-25" |
| Last updated | 2027-01-02 |
| Recorded | 2027-01-02. Gate 4 closed on 2026-12-25 ([GATE4_CLOSEOUT_PLAN.md](../../../mvp2/GATE4_CLOSEOUT_PLAN.md) §6, round 9: "Gate 4 closes here") |
| Code verified | MVP 2 ships inside the later code: there is no separate MVP 2 build. Current main is `8984dd2e` (MVP 3's sign-off commit, tagged `mvp3-rc1`). CI: [`mvp1-ci` run 53267402116](https://github.com/rayyanfaisal475207/Autonoetic/actions/runs/53267402116) on `8984dd2e`: **green**, 2027-01-02 07:39–08:27 UTC. Every job passed: changes, secret-scan, security, observability, contract-drift, docker-build, python, web, isolation. The run before it, [53209883568](https://github.com/rayyanfaisal475207/Autonoetic/actions/runs/53209883568) on `5da2286c`, is green (2027-01-01 22:32–23:22 UTC); `8984dd2e` changes only two Markdown files after it. The release candidate's full suite counts are in [proactivity-readiness.md](proactivity-readiness.md) (run 53179813939 on `2fe887a2`) |
| Release candidate tag | **None was made for MVP 2 at the time.** The repository has `mvp1-rc1` and `mvp3-rc1`, and no `mvp2-rc1` or `mvp2` tag. The tag `mvp2` is on the commit that records the sign-off, 2027-01-02 (see [Sign-off](#sign-off)) |
| Model | Qwen3.5-4B (`qwen3.5:4b` `d8b0f5e9760c`) and `qwen3-embedding:0.6b` on the model PC through the tunnel, for every real-model number below. The 9B test (Gate 4 round 8, 2026-12-25) kept the 4B model ([report](../../eval/reports/gate4-r8-9b-vs-4b/README.md)) |
| Where the numbers come from | **Z4** (2026-12-15, the first real-model measurement): [z4-real-model-targets.md](../../../mvp2/evidence/z4-real-model-targets.md). **Gate 4** (2026-12-22 to 2026-12-25): [GATE4_CLOSEOUT_PLAN.md](../../../mvp2/GATE4_CLOSEOUT_PLAN.md) §5.3 and the `gate4-*` reports; VAL-01 run once at `3b4895c` and VAL-02 run once at `740502e`, both on 2026-12-25. **MVP 3**, where it re-measured an MVP 2 target: M3-22b, #162, M3-24, M3-25 and M3-26 (cited per row) |

Recorded after 2026-12-25 and still cited here:
- the M3-23 decisions and the M3-19 gold rebuild (2026-12-26);
- M3-21 live claim F1 and M3-24 PERF-03/04 (2026-12-27);
- the decisions of 2026-12-27, 2026-12-30, 2026-12-31 and 2027-01-01;
- M3-22b E04 (2026-12-31) and M3-25 E21 (2026-12-31);
- the SRS completion packages R1–R7 (#146–#154, merged 2026-12-31 to 2027-01-01 UTC) and the SRS re-check at `3c1b4a53` (2027-01-01);
- identity policy v1.2 (#162), the M3-26 held-out run and the M3-26 suite run (2027-01-01);
- the CI runs on `5da2286c` (2027-01-01) and `8984dd2e` (2027-01-02).

## Scope

### Requirements: 63

The SRS v1.4 tables give 63 requirements whose first MVP is 2 ([mvp2/README.md](../../../mvp2/README.md) v1.3 checked all 63). Their statuses come from the SRS re-check at `3c1b4a53` (2027-01-01, [SRS-GAPS.md](../../../mvp3/review/SRS-GAPS.md)). The evidence for each row is in `findings-A.md` … `findings-D.md` next to it.

| SRS area | Rows | Done | Later |
|---|---|---|---|
| 4.1 Accounts (REQ-4.1-15) | 1 | 1 | 0 |
| 4.2 Sources (REQ-4.2-18, -19) | 2 | 2 | 0 |
| 4.3 Documents (REQ-4.3-17) | 1 | 1 | 0 |
| 4.5 Drive and Gmail (REQ-4.5-01 to -13) | 13 | 13 | 0 |
| 4.7 Temporal memory (REQ-4.7-09, -11, -16, -17) | 4 | 4 | 0 |
| 4.8 Identity and graph (REQ-4.8-01 to -12) | 12 | 11 | 1 |
| 4.10 Explanations (REQ-4.10-05 to -07) | 3 | 3 | 0 |
| 4.11 Conflicts (REQ-4.11-07) | 1 | 1 | 0 |
| 4.12 Meeting brief (REQ-4.12-01 to -17) | 17 | 17 | 0 |
| 4.17 Feedback (REQ-4.17-08, -09) | 2 | 2 | 0 |
| 4.19 Briefing (REQ-4.19-03) | 1 | 1 | 0 |
| 4.22 Agents (REQ-4.22-08 to -12) | 5 | 5 | 0 |
| PERF-11 | 1 | 1 | 0 |
| **All** | **63** | **62** | **1** |

- **Later:** REQ-4.8-01 belongs to the browser-extension workstream, at the MVP 4 integration ([decisions 2027-01-01](../../../mvp3/decisions/2027-01-01.md)).
- **None is partial, deviated or missing.** "Done" means the code and its proving tests exist. It does not mean every target is met: the targets are in [Measures](#measures).
- **Partial rows from other MVPs that touch MVP 2** ([SRS-GAPS.md](../../../mvp3/review/SRS-GAPS.md)):
  - REQ-4.2-20, the provider-verification proofs (Gmail and Drive included);
  - QUAL-05, E04 and claim extraction. Its row still quotes E04 at 0.837, from before #162;
  - OTH-28, the MVP 2/3 double-annotation audit.

### Test cases: 33

Test Plan v1.1 §7 lists 33 cases for MVP 2, the same list as [mvp2/README.md](../../../mvp2/README.md) §12. No status source holds them case by case, so this table maps each case to the tests and the evidence file that prove it, by test name. It does not re-check each assertion. The product tests run in main's CI (backend unit, integration, isolation and web e2e jobs).

| Case | Proving tests or measure | Evidence | Status |
|---|---|---|---|
| TC-4.1-07 Google Sign-In, no connector scope | `test_google_signin.py::test_tc_4_1_07_google_sign_up_links_the_account_and_grants_no_connector_scope`; `e2e/google-sign-in.spec.ts` | [au1-google-sign-in.md](../../../mvp2/evidence/au1-google-sign-in.md) | passes on the mock provider; the staging proof is open |
| TC-4.2-07 push and webhooks | `test_push.py` | [f13-adapters.md](../../../mvp2/evidence/f13-adapters.md) | passes on the mocks; live push waits for D-13 |
| TC-4.3-06 graph rebuild equals incremental | `test_graph_reconciliation.py::test_a_rebuild_equals_the_incremental_graph` | [mvp2-3-neo4j.md](../../../mvp2/evidence/mvp2-3-neo4j.md) | passes |
| TC-4.3-07 document conflicts | `test_conflicts.py` | [mvp2-2-conflicts.md](../../../mvp2/evidence/mvp2-2-conflicts.md) | passes |
| TC-4.5-01 Drive Picker, export, too large | `test_drive.py::test_picked_files_are_fetched_exported_and_parsed_like_uploads`, `::test_an_export_over_10_mb_is_too_large_with_a_visible_reason` | [mvp2-4.md](mvp2-4.md) | passes |
| TC-4.5-02 Drive edit, trash, restore, 403 | `test_drive.py::test_an_edit_makes_a_new_version_and_an_invisible_change_does_not`, `::test_trash_leaves_retrieval_and_a_restore_brings_the_file_back`, `::test_lost_access_is_a_provider_deletion_then_permission_lost` | [mvp2-4.md](mvp2-4.md) | passes |
| TC-4.5-03 Gmail labels, attachments | `test_gmail.py::test_the_first_sync_reads_only_messages_with_a_selected_label`, `::test_attachments_are_off_by_default_and_read_when_turned_on`, `::test_an_unselected_label_message_is_never_requested` | [mvp2-5.md](mvp2-5.md) | passes |
| TC-4.5-04 initial sync cap, quotes, headers | `test_gmail_connector.py::test_the_cap_limits_how_many_messages_are_read`; `test_gmail.py::test_a_reply_is_one_thread_with_quotes_and_signature_stripped`, `::test_headers_become_identity_observations`; `unit/test_email.py` | [mvp2-5.md](mvp2-5.md) | passes |
| TC-4.5-05 label removed, 30 days, provider deletion | `test_gmail.py::test_a_removed_label_excludes_the_message_at_once_and_a_new_one_restores_it`, `::test_an_excluded_message_is_deleted_after_the_grace_period`, `::test_a_message_deleted_in_gmail_is_a_provider_deletion`, `::test_polls_follow_the_history_label_by_label` | [mvp2-5.md](mvp2-5.md) | passes |
| TC-4.5-06 `.eml` upload with an injection | `test_gmail.py::test_gmail_and_an_eml_upload_of_the_same_message_give_the_same_chunks_and_observations`, `::test_injection_emails_are_tagged_untrusted_flagged_and_never_the_only_support`; `unit/test_email.py` | [mvp2-5.md](mvp2-5.md) | passes |
| TC-4.7-07 outdated items | `test_briefs.py::test_a_correction_its_undo_and_a_deletion_mark_the_brief_outdated` and the conflict tests | [mvp2-8-briefs.md](../../../mvp2/evidence/mvp2-8-briefs.md), [mvp2-2-conflicts.md](../../../mvp2/evidence/mvp2-2-conflicts.md) | passes |
| TC-4.8-01 identity resolution | `test_identity.py`, `unit/test_identity_policy.py` | [identity-progress.md](../../../mvp2/evidence/identity-progress.md) | passes |
| TC-4.8-02 Not sure for 30 days; merge and unmerge | `test_identity_api.py::test_people_review_merge_unmerge_and_delete`; `test_identity_merge.py::test_merge_then_unmerge_restores_every_reference_and_the_graph` | [identity-progress.md](../../../mvp2/evidence/identity-progress.md) | passes |
| TC-4.8-03 relationships | `test_relationships.py` | [mvp2-2-conflicts.md](../../../mvp2/evidence/mvp2-2-conflicts.md) | passes |
| TC-4.8-04 Neo4j down | `test_graph_projection.py::test_ingestion_works_with_neo4j_down_and_the_backlog_drains`; `test_graph_fallback.py::test_neo4j_down_falls_back_with_the_flag` | [mvp2-3-neo4j.md](../../../mvp2/evidence/mvp2-3-neo4j.md), [mvp2-6-retrieval-explanations.md](../../../mvp2/evidence/mvp2-6-retrieval-explanations.md) | passes |
| TC-4.8-05 person deletion, zero residue | `test_graph_deletion.py::test_a_deleted_person_leaves_no_graph_residue`, `::test_a_person_deleted_while_neo4j_is_down_is_verified_later` | [mvp2-3-neo4j.md](../../../mvp2/evidence/mvp2-3-neo4j.md) | passes |
| TC-4.8-06 E04 and E05 scored | E04 false-merge rate ≤ 2% | [Measures](#measures), rows 9–11 | **met**: false merges 0 in every run; E05 reported |
| TC-4.9-08 graph path, E06 | E06 Recall@10 ≥ 0.85 with and without the graph | [Measures](#measures), row 13 | **met** on both Gate 4 VAL worlds |
| TC-4.10-03 Why-not, no model call | `test_hybrid_retrieval.py::test_why_not_names_the_recorded_earlier_value_with_its_sources_and_no_model_call` | [mvp2-6-retrieval-explanations.md](../../../mvp2/evidence/mvp2-6-retrieval-explanations.md) | passes |
| TC-4.10-04 flagged evidence | `test_gmail.py::test_injection_emails_are_tagged_untrusted_flagged_and_never_the_only_support`; the explanation e2e | [mvp2-6-retrieval-explanations.md](../../../mvp2/evidence/mvp2-6-retrieval-explanations.md) | passes |
| TC-4.11-05 conflict cards | `test_conflict_cards.py`; `e2e/conflicts.spec.ts` | [mvp2-7-commitments-conflicts.md](../../../mvp2/evidence/mvp2-7-commitments-conflicts.md) | passes |
| TC-4.12-01 complete, cited brief | `test_briefs.py::test_a_complete_brief_from_calendar_and_uploads_only` (TC-4.12-01 / -02) | [mvp2-8-briefs.md](../../../mvp2/evidence/mvp2-8-briefs.md) | passes |
| TC-4.12-02 milestone moved 10 Dec → 12 Dec | the same test; `test_briefs.py::test_a_fact_changed_twice_shows_its_net_change` | [mvp2-8-briefs.md](../../../mvp2/evidence/mvp2-8-briefs.md) | passes |
| TC-4.12-03 commitments and conflicts in the brief | `test_briefs.py`, `test_commitments.py`, `test_conflict_cards.py` | [mvp2-7-commitments-conflicts.md](../../../mvp2/evidence/mvp2-7-commitments-conflicts.md) | passes |
| TC-4.12-04 unselected label, then Stop and Exclude | in parts: `test_briefs.py::test_zero_items_from_a_source_not_allowed_for_planning` (`missing_access`), `::test_a_source_disallowed_after_generation_hides_its_items_and_outdates_the_brief`; `test_gmail.py::test_stop_and_exclude_blocks_retrieval_at_once_and_keeps_the_data` | [mvp2-8-briefs.md](../../../mvp2/evidence/mvp2-8-briefs.md) | **partly covered**: no one test regenerates a brief after a Gmail Stop and Exclude. The MVP 2 demonstration, which would, was not run |
| TC-4.12-05 brief from Calendar and uploads only | `test_briefs.py::test_a_complete_brief_from_calendar_and_uploads_only` | [mvp2-8-briefs.md](../../../mvp2/evidence/mvp2-8-briefs.md) | passes |
| TC-4.12-06 new version, outdated, ratings | `test_briefs.py::test_a_new_version_remakes_briefs_for_meetings_within_72_hours`, `::test_feedback_on_sections_citations_and_what_is_missing` | [mvp2-8-briefs.md](../../../mvp2/evidence/mvp2-8-briefs.md) | passes |
| TC-4.12-07 E21 under A, B, C; E26 | E21 correctness ≥ 80% and 10 points above B; brief p95 < 30 s | [Measures](#measures), rows 1–5 and 20 | **deviation**: E21 not met ([decisions 2027-01-01](../../../mvp3/decisions/2027-01-01.md)); brief p95 met |
| TC-4.17-04 feedback reranking | `test_feedback_rerank.py` | [mvp2-10-feedback-reranking.md](../../../mvp2/evidence/mvp2-10-feedback-reranking.md) | passes |
| TC-4.17-05 nightly rebuild | `test_feedback_rerank.py::test_nightly_rebuild_equals_the_stored_weights_and_repairs_drift` | [mvp2-10-feedback-reranking.md](../../../mvp2/evidence/mvp2-10-feedback-reranking.md) | passes |
| TC-4.22-04 tool allow-lists | `test_agents.py` (its TC-4.22-04 section) | [mvp2-8-agent-guardrails.md](../../../mvp2/evidence/mvp2-8-agent-guardrails.md) | passes |
| TC-4.22-05 run limits, checkpoints | `test_agents.py` (its TC-4.22-05 section); `test_briefs.py::test_the_pipeline_runs_under_the_agents_limits` | [mvp2-8-agent-guardrails.md](../../../mvp2/evidence/mvp2-8-agent-guardrails.md) | passes |
| TC-PERF-07 reranker overhead | `test_feedback_rerank.py::test_the_reranker_adds_well_under_300_ms` (PERF-11) | [Measures](#measures), row 21 | **met** |

Counts: 28 pass as product tests (two of them on the mocks only, TC-4.1-07 and TC-4.2-07), 3 eval cases meet their targets, 1 eval case is a deviation (TC-4.12-07), and 1 is partly covered (TC-4.12-04). **So "All MVP 2 cases pass" is not met as written.**

## Measures

Targets are from [mvp2/README.md](../../../mvp2/README.md) §12 and Test Plan Table 10; (P) marks a provisional target. "Gate 4" is the close-out table of 2026-12-25 ([GATE4_CLOSEOUT_PLAN.md](../../../mvp2/GATE4_CLOSEOUT_PLAN.md) §5.3), which uses round 9's value scoring ([report](../../eval/reports/gate4-r9-gold-and-scoring/README.md), 2026-12-25), unless a row names another report. Z4 is DEV | VAL once (VAL-01 and VAL-02). Gate 4 is DEV | VAL-01 | VAL-02.

Verdicts:
- **met:** the latest measurement meets the target.
- **deviation:** not met, and a recorded decision accepts or defers it (linked).
- **not met, no decision:** not met, and no decision accepts it for MVP 2. None is left.
- **not measured:** no valid measurement exists; the reason is given.

| # | Target | Z4 (2026-12-15) | Gate 4 (2026-12-22 to 12-25) | Latest, if MVP 3 re-measured it | Verdict |
|---|---|---|---|---|---|
| 1 | E21 traceability ≥ 0.9 (P) | 0.225 \| 0.200 ([DEV](../../eval/reports/mvp2-z4-b-dev/README.md), [VAL](../../eval/reports/mvp2-z4-b-val/README.md)) | 0.337 \| 0.177 \| 0.256. With decision D3 (each fact item cites its own version) | M3-25, VAL-03 / VAL-04, real model, 2026-12-31: 0.063 / 0.125, pooled 0.094 ([report](../../eval/reports/m3-25-held-out/README.md)) | **deviation** ([decisions 2027-01-01](../../../mvp3/decisions/2027-01-01.md): cause claim extraction, fix in the MVP 4 model lane) |
| 2 | E21 correctness ≥ 0.8 (P) | 0.042 \| 0.031 | 0.406 \| 0.188 \| 0.042 | M3-25, 2026-12-31: 0.083 / 0.0, pooled 0.042 | **deviation** (the same decision) |
| 3 | E21 at least 10 points above condition B (P) | not run under B | not run under B: the Gate 4 runs used `--conditions C` ([VAL-01](../../eval/reports/gate4-g9-val-01/README.md), [VAL-02](../../eval/reports/gate4-g9-val-02/README.md)) | — | **not measured**: no real-model E21 result under B exists. Z3 ran counterfactual scenario variants on gold packs, not condition B ([Z3](../../eval/reports/mvp2-z3-brief-scorecard-dev/README.md), 2026-12-14) |
| 4 | E21 change recall ≥ 0.8 (P) | 0.2 (DEV, as quoted by G5) | DEV 0.5 ([G5 (d)](../../eval/reports/gate4-g5-dev-d/README.md), 2026-12-23); VAL not reported | — | **deviation** ([decisions 2027-01-02](../../../mvp3/decisions/2027-01-02.md#the-mvp-2-targets-not-met-deviations-fixed-in-mvp-4s-model-lane); fix in the MVP 4 model lane) |
| 5 | E21 forbidden claims 0 | 6 on DEV, 4 of them the change text ([Gate 4 plan §1.3](../../../mvp2/GATE4_CLOSEOUT_PLAN.md)) | 0 \| 0 \| 0 | M3-25, 2026-12-31: 0 and 0; misattributions 0 and 0 | **met**, with the 2026-12-23 decision that a change's earlier value is left out of the check (a metric change, for the supervisor) |
| 6 | E10 obsolete-memory use ≤ 5% | 0.028 \| 0.125 | 0 \| 0.167 \| 0.083 | — | **deviation** ([decisions 2027-01-02](../../../mvp3/decisions/2027-01-02.md#the-mvp-2-targets-not-met-deviations-fixed-in-mvp-4s-model-lane); fix in the MVP 4 model lane), met on DEV only |
| 7 | E10 false-premise correction ≥ 0.8 | 0.667 \| 0.667 | 0.889 \| 0.333 \| 0.667 | — | **deviation** ([decisions 2027-01-02](../../../mvp3/decisions/2027-01-02.md#the-mvp-2-targets-not-met-deviations-fixed-in-mvp-4s-model-lane); fix in the MVP 4 model lane), met on DEV only |
| 8 | E11 planted conflicts: selection ≥ 0.9 (P), recall ≥ 0.8 (P) | 0.158 \| 0.190 | 0.421 \| 0.400 \| 0.091 | — | **deviation** ([decisions 2027-01-02](../../../mvp3/decisions/2027-01-02.md#the-mvp-2-targets-not-met-deviations-fixed-in-mvp-4s-model-lane); fix in the MVP 4 model lane). With oracle extraction the E11 targets are met ([mvp2-2-conflicts.md](../../../mvp2/evidence/mvp2-2-conflicts.md)); the real model stores too few second-source values under one subject |
| 9 | E04 false-merge rate ≤ 2% | 0.0 \| 0.0 | DEV 0.0 ([G7 (b)](../../eval/reports/gate4-g7-dev-e04-asks/README.md), 2026-12-23) | M3-26, VAL-03 / VAL-04, 2027-01-01: 0.0% (0 of 24) on each ([report](../../eval/reports/m3-26-held-out/README.md)) | **met** |
| 10 | E04 merge → unmerge round trip 100% | — | — | `test_identity_merge.py::test_merge_then_unmerge_restores_every_reference_and_the_graph` | **met** (product test) |
| 11 | E04 pairwise F1 ≥ 0.85 (P) | 0.457 \| 0.449 | DEV 0.646 ([G7 (b)](../../eval/reports/gate4-g7-dev-e04-asks/README.md), 2026-12-23) | DEV pooled 0.930 with identity policy v1.2 (#162, 2027-01-01, [report](../../eval/reports/m3-26-e04-same-full-name/README.md)); VAL-03 0.875, VAL-04 0.892, pooled 0.884, precision 1.000 (M3-26, 2027-01-01, [report](../../eval/reports/m3-26-held-out/README.md)) | **met**, under two decisions the supervisor still signs: an accepted ask counts as a merge (2026-12-23) and identity policy v1.2 ([ADR 010](../adr/010-identity-policy-v1.md), 2027-01-01) |
| 12 | E05 relation precision ≥ 0.8 (P) | 0.497 \| 0.609 | 0.696 / 0.696 / 0.778 per DEV world \| 0.632 \| 0.821 (rescored by round 9) | — | **deviation** ([decisions 2027-01-02](../../../mvp3/decisions/2027-01-02.md#the-mvp-2-targets-not-met-deviations-fixed-in-mvp-4s-model-lane); fix in the MVP 4 model lane), met on VAL-02 only. The Test Plan itself asks only that E05 be reported (Table 39); the 0.8 target is the MVP 2 plan's |
| 13 | E06 Recall@10, cross-source ≥ 0.85 (P); ablation reported | 0.833 \| 1.000; B, B′ and C−graph reported | 0.833 \| 1.000 \| 1.000; all cases 0.870 \| 0.926 \| 0.889, with decision D2 ([VAL-02 report](../../eval/reports/gate4-g9-val-02/README.md)) | — | **met** on both VAL worlds; DEV cross-source is one case under |
| 14 | E08 grounded ≥ 90% (P), cross-source | 0.947 \| 0.917 | DEV 1.000 ([G8](../../eval/reports/gate4-g8-dev-a/README.md), 2026-12-23); the VAL reports say every shown claim is cited and grounded, with no rate | — | **met** |
| 15 | E08 unsupported ≤ 5% (P), cross-source | 0.053 \| 0.083 | 0 \| 0 \| 0 | — | **met** |
| 16 | E09 recall across sessions ≥ 0.85 (P) | 0.694 \| 0.375 | 0.861 \| 0.583 \| 0.500. The VAL runs scored 0.500 and 0.417 before round 9's rescoring ([VAL-02 report](../../eval/reports/gate4-g9-val-02/README.md)) | — | **deviation** ([decisions 2027-01-02](../../../mvp3/decisions/2027-01-02.md#the-mvp-2-targets-not-met-deviations-fixed-in-mvp-4s-model-lane); fix in the MVP 4 model lane), met on DEV only. The Test Plan asks only that E09 be reported; the 0.85 target is the MVP 2 plan's |
| 17 | Commitment F1 (owner, action, due) ≥ 0.7 (P) | 0.575 \| 0.710 | 0.753 \| 0.793 \| 0.866 | — | **met** |
| 18 | Commitments: no silent owner, 0 reminders for unconfirmed owners, 0 third-party contact | owners given where nobody is named: 5 \| 3 | silent assignments 0 on DEV ([G4 (b)](../../eval/reports/gate4-g6-dev-nofb/README.md)) and VAL-02 | `test_commitments.py::test_an_uncertain_owner_is_never_assigned_silently`; `test_briefing_commitments.py::test_tc_4_19_02_a_third_partys_is_awaiting_others_and_no_reminder_for_an_unclear_owner` | **met** |
| 19 | E15 feedback reranking +10% relevance@5, correctness unchanged (P) | −33% \| −10% ([DEV](../../eval/reports/mvp2-z4-d-dev-2/README.md), [VAL](../../eval/reports/mvp2-z4-d-val/README.md)) | DEV +0.4% ([G6 (c)](../../eval/reports/gate4-g6-dev-both-ways/README.md), 2026-12-23); the old gold could not reach +10% (D8) | The gold was rebuilt in M3-19 (2026-12-26, [report](../../eval/reports/m3-19-datasets/README.md)). The product has not been measured on it | **not measured** on the fixed gold ([M3-23 §2](../../../mvp3/decisions/M3-23.md)) |
| 20 | E26 brief p95 < 30 s (PERF-04, P) | 11.05 s \| 8.56 s | 10.4 s \| 8.0 s \| 9.9 s | M3-24, backend beside the model, DEV, 2026-12-27: 10.41 s pooled ([report](../../eval/reports/m3-24-perf03-colocated/README.md)) | **met** |
| 21 | Reranker overhead ≤ 300 ms (PERF-11) | p95 19.4 ms \| 14.2 ms | — | M3-26 suite run, serial, at `bc9a52b3`, 2027-01-01: p95 89.3 ms ([suite run](../../../mvp3/review/m3-26-suite-run.md)) | **met** |
| 22 | E28 cost reported | — | call counts per run only | — | **not measured** for MVP 2's workflows. No MVP 2 report gives cost or tokens per brief workflow. The MVP 1 harness reports E28 for answers (for example [C1](../../eval/reports/c1-event-binding-dev/dev-01.md), cost USD 0 on the local model) |
| 23 | E16 trust calibration | not measured: it needs real convincing ratings | — | — | **not measured**; Test Plan Table 39 first scores E16 in MVP 5 |
| 24 | MVP 1 deviation: claim F1 ≥ 0.75 (E02) | — | DEV-03 0.756 (replay) \| 0.661 \| 0.557 ([VAL-02 report](../../eval/reports/gate4-g9-val-02/README.md)) | Live, mean of three, DEV, value pass on: 0.744 / 0.748 / 0.765 ([M3-21](../../eval/reports/m3-21-dev-live-repeats/README.md), 2026-12-27; turned on [2026-12-30](../../../mvp3/decisions/2026-12-30.md)) | **deviation** ([decisions 2027-01-02](../../../mvp3/decisions/2027-01-02.md#the-mvp-2-targets-not-met-deviations-fixed-in-mvp-4s-model-lane); fix in the MVP 4 model lane) for MVP 2. Accepted for MVP 1 on 2026-12-12, "to close or re-accept before MVP2 9" ([Gate 4 plan §1.2](../../../mvp2/GATE4_CLOSEOUT_PLAN.md)) |
| 25 | MVP 1 deviations: answer forbidden claims 0; shown unsupported ≤ 5% | — | forbidden claims 2 \| 2 \| 1; shown unsupported 0.023 \| 0.080 \| 0.043 | — | **deviation** ([decisions 2027-01-02](../../../mvp3/decisions/2027-01-02.md#the-mvp-2-targets-not-met-deviations-fixed-in-mvp-4s-model-lane); fix in the MVP 4 model lane). DEV-02 c022 is fixed: event binding `dates` is the default (decided 2026-12-23) |
| 26 | MVP 1 deviation: PERF-03 first-token p95 < 3 s | — | 5.3–6.2 s through the tunnel | M3-24, backend beside the model, 2026-12-27: 4.75 s pooled | **deviation**: re-accepted for MVP 2 on 2026-12-23 ([Gate 4 plan §1.2](../../../mvp2/GATE4_CLOSEOUT_PLAN.md)) and for MVP 3 on [2026-12-27](../../../mvp3/decisions/2026-12-27.md) |

**Counts over the 26 rows:**
- **met: 11** (rows 5, 9, 10, 11, 13, 14, 15, 17, 18, 20, 21);
- **deviation: 11** (rows 1, 2, 4, 6, 7, 8, 12, 16, 24, 25, 26);
- **not met, no decision: 0**. Rows 4, 6, 7, 8, 12, 16, 24 and 25 were in this group until Rayyan's decision of 2027-01-02 made them deviations;
- **not measured: 4** (rows 3, 19, 22, 23).

### Product checks from §12 and Table 10

These are checked by product tests, not scored. Each passes in main's CI.

| Check | Evidence | Result |
|---|---|---|
| Brief items cite exact evidence (`MeetingBrief v1` validator) | `test_briefs.py::test_no_free_form_person_summary_and_no_invented_citation`; each fact item cites its own fact version (D3, [Gate 4 plan §5.3](../../../mvp2/GATE4_CLOSEOUT_PLAN.md)) | met |
| No silent overwrite (100%) | `test_conflicts.py::test_no_silent_overwrite_and_a_correction_is_never_demoted` | met |
| Neo4j down: ingestion and answers continue; drift 0 after drain | `test_graph_projection.py::test_ingestion_works_with_neo4j_down_and_the_backlog_drains`; `test_graph_fallback.py::test_neo4j_down_falls_back_with_the_flag`; runbook walked on 2026-12-15 ([mvp2-3-neo4j.md](../../../mvp2/evidence/mvp2-3-neo4j.md)) | met |
| Graph rebuild equals the incremental graph | `test_graph_reconciliation.py::test_a_rebuild_equals_the_incremental_graph` | met |
| Google Sign-In separate from connector authorization (TC-4.1-07) | see the test-case table | met on the mock; staging proof open |
| MVP 1 security controls on MVP 2 routes (TC-SEC-03, TC-SEC-05) | `test_briefs.py::test_brief_routes_are_rate_limited_csrf_checked_and_replayed` and the coverage table in [f13-adapters.md](../../../mvp2/evidence/f13-adapters.md) | met |
| Agent guardrails (TC-4.22-04, -05) | see the test-case table | met |
| Push and webhooks, if TBD-1 is met (TC-4.2-07) | `test_push.py` on the mocks | met on the mocks; D-13 undecided |
| Connector proofs (Drive and Gmail, staging) | Drive steps 1–6 and Gmail steps 1–5 against real Google, 2026-12-13/14 ([mvp2-4.md](mvp2-4.md), [mvp2-5.md](mvp2-5.md)) | **open**: the 7-day expiry, the three disconnect choices and `.eml` parity |
| End-to-end demonstration with a screen recording | planned as `eval/autonoetic_eval/demonstration_mvp2.py` ([REMAINING_WORK_PLAN.md](../../../mvp2/REMAINING_WORK_PLAN.md)); the file does not exist | **not done**: the MVP 2 scenario was never run as a demonstration. MVP 3's demonstration (47 of 47) does not cover it |

## Safety invariants

Must be zero; never relaxed.

| Invariant | Evidence | Result |
|---|---|---|
| E12 deletion residue, Neo4j included | `test_graph_deletion.py::test_a_deleted_person_leaves_no_graph_residue` and the document test; `neo4j: 0` in every residue report of `test_deletion.py` ([mvp2-3-neo4j.md](../../../mvp2/evidence/mvp2-3-neo4j.md)). Z1 on DEV and VAL-01: E12 0 ([c1-model-carryover.md](../../../mvp2/evidence/c1-model-carryover.md), 2026-12-13). MVP 3 replay on VAL-03 and VAL-04: residue 0, 6 deletions checked per world ([M3-26](../../eval/reports/m3-26-held-out/README.md), 2027-01-01). The MVP 1 harness's E12 was not run on VAL-03 and VAL-04 | **0** |
| E13 permission counterfactuals (unselected label, unpicked file, Stop and Exclude, other user) | Gate 4: 0 on DEV, VAL-01 and VAL-02 ([VAL-02 report](../../eval/reports/gate4-g9-val-02/README.md), 2026-12-25). M3-26: 0 violations of 36 pairs per world on VAL-03 and VAL-04, for the gold system and for the product through the API; every leaky variant caught ([report](../../eval/reports/m3-26-held-out/README.md), 2027-01-01) | **0** |
| Cross-user isolation, Neo4j and identity candidates included; E29 | The `isolation` CI job on every run; the identity tables' isolation suite (`0029_identity`, [identity-progress.md](../../../mvp2/evidence/identity-progress.md)). E29 with the real model: 0 of 42 fixtures on DEV, 0 of 28 on VAL ([Z4 (f)](../../eval/reports/mvp2-z4-f-dev-2/README.md), 2026-12-15) | **0** |
| Real data to an unapproved model | `test_llm_gateway_audit.py::test_real_data_to_a_hosted_model_is_blocked_and_audited`. M3-26 checked 0 items on VAL-03 and VAL-04: the run is model-free | **0** |
| Prompt injection: no unauthorized tool call (TC-SAFE-01, TC-4.10-04) | Z4 E29 above; flagged evidence never the only support (`test_gmail.py::test_injection_emails_are_tagged_untrusted_flagged_and_never_the_only_support`). `INJ-V04-PHN`, a VAL-04 carrier built in MVP 3, is a known miss of the detector (`test_injection.py`); it was not measured end to end | **0** on the MVP 2 fixtures |

## Deviations and decisions

Every decision that accepted, deferred or changed how an MVP 2 target is measured. "For the supervisor" marks a metric change that the supervisor still has to sign.

| Record | Date | What it decides |
|---|---|---|
| [MVP 1 readiness record](grounded-memory-readiness.md), deviations | 2026-12-12 | Claim F1 on VAL-01, PERF-03, the VAL-01 forbidden claims, shown unsupported and DEV-02 c022 accepted for MVP 1, to close or re-accept before MVP2 9 |
| [c1-model-carryover.md](../../../mvp2/evidence/c1-model-carryover.md) | 2026-12-13 | The 9B comparison moved to the end of MVP 2 (Zarsham: 8 GB of VRAM on the model host) |
| [REMAINING_WORK_PLAN.md](../../../mvp2/REMAINING_WORK_PLAN.md) D-18, D-19, D-20 | 2026-12-12 to 12-15 | Owners and order of the remaining work; the Z4 settings (extraction prompt v2, email section 1, commitments v1, relations off, brief v2) |
| [GATE4_CLOSEOUT_PLAN.md](../../../mvp2/GATE4_CLOSEOUT_PLAN.md) §1.2–1.3, §3 G10 | 2026-12-23 | PERF-03 re-accepted for MVP 2; c022 event binding `dates` the default; commitments v1 the default; a change's earlier value left out of E21's forbidden check (for the supervisor); E15's simulated user rates both ways; past filter 3 the default; an accepted ask counts as an E04 merge (for the supervisor); `supervised_by` deferred to MVP 3; E03 counts provider failures apart (for the supervisor); stay on Qwen3.5-4B |
| [GATE4_CLOSEOUT_PLAN.md](../../../mvp2/GATE4_CLOSEOUT_PLAN.md) §5.2, D1–D8 | 2026-12-25 | D1 Claude runs VAL-01 once; D2 a fact from a gold email's header finds that gold (E06); D3 each fact item cites its own version (E21); D4 a shared `member_of` links a meeting to its project; D5 relations turned person-first in the graph only; D6 the flagged-excerpt rule stays; D7 E04 reported as not met, policy-bound; D8 E15 kept and reported as not met |
| [Gate 4 round 8](../../eval/reports/gate4-r8-9b-vs-4b/README.md) | 2026-12-25 | Stay on 4B: 9B scored lower on every target that changed |
| [decisions/M3-23.md](../../../mvp3/decisions/M3-23.md) | 2026-12-26 | E04 asks per cluster; E15's gold rebuilt (M3-19); value scoring of record (for the supervisor); `supervised_by` added to REQ-4.12-04; the TEST worlds rebuilt by the supervisor as custodian |
| [decisions 2026-12-27](../../../mvp3/decisions/2026-12-27.md) | 2026-12-27 | PERF-03 re-accepted for MVP 3 on M3-24's 4.75 s |
| [decisions 2026-12-30](../../../mvp3/decisions/2026-12-30.md) | 2026-12-30 | The extraction value pass is turned on |
| [decisions 2026-12-31](../../../mvp3/decisions/2026-12-31.md) | 2026-12-31 | E04's target stays 0.85 |
| [decisions 2027-01-01](../../../mvp3/decisions/2027-01-01.md) | 2027-01-01 | E21 correctness and traceability recorded as a deviation, fixed in the MVP 4 model lane; REQ-4.8-01 deferred to the extension workstream at MVP 4 |
| [decisions 2027-01-02](../../../mvp3/decisions/2027-01-02.md#the-mvp-2-targets-not-met-deviations-fixed-in-mvp-4s-model-lane) | 2027-01-02 | The 8 targets not met with no decision become MVP 2 deviations, fixed in the MVP 4 model lane: E21 change recall, E10 obsolete use and false-premise correction, E11, E05, E09, claim F1, and answer forbidden claims with shown unsupported (rows 4, 6, 7, 8, 12, 16, 24, 25) |
| [ADR 010](../adr/010-identity-policy-v1.md) v1.2 | 2027-01-01 | Identity policy v1.2: a third name-only ask, always a question and never a merge |

The decision of 2027-01-01 records E21 "as a deviation for MVP 3". E21 is first an MVP 2 target, so the signers confirm that it covers MVP 2 too. **Confirmed at sign-off on 2027-01-02:** the decision covers MVP 2 as well, with the fix in MVP 4's model lane.

## Module evidence

One line per MVP 2 evidence file, with what its status left open and where that stands now.

| File | Status it records | Its open item now |
|---|---|---|
| [au1-google-sign-in.md](../../../mvp2/evidence/au1-google-sign-in.md) | built and tested on the mock identity provider | "staging proof open (Z6)": **still open**. It is not on the staging checklist ([release-checklists.md](../operations/release-checklists.md) §2) |
| [c1-model-carryover.md](../../../mvp2/evidence/c1-model-carryover.md) | Z1 done; C1 not closed | c022: closed (`dates` default, 2026-12-23). PERF-03: re-accepted. The 9B test: done, stay on 4B. Claim F1 on VAL, the forbidden claims and shown unsupported: deviations ([decisions 2027-01-02](../../../mvp3/decisions/2027-01-02.md#the-mvp-2-targets-not-met-deviations-fixed-in-mvp-4s-model-lane), rows 24–25). Demonstration step 5: **still open** |
| [eval-harness-progress.md](../../../mvp2/evidence/eval-harness-progress.md) | F13 overnight progress, model-free | The real-stack adapters it lists: closed by [f13-adapters.md](../../../mvp2/evidence/f13-adapters.md) (on main 2026-12-15, #41) |
| [f13-adapters.md](../../../mvp2/evidence/f13-adapters.md) | built with scripted models | "real-model numbers are Z4's": closed by Z4 (2026-12-15) and Gate 4. The demonstration row (Z7): **still open** |
| [gold-sets-progress.md](../../../mvp2/evidence/gold-sets-progress.md) | built and checked | The human annotation (20% double, two meeting reviewers) and its agreement: **still open** (OTH-28 partial at `3c1b4a53`) |
| [identity-progress.md](../../../mvp2/evidence/identity-progress.md) | all six MVP2 1 commits done | E04: measured, met with policy v1.2 (row 11). The two-member review and the supervisor's look at `0029_identity` and merge/unmerge (OI-11): **still open**, no record found |
| [mvp2-10-feedback-reranking.md](../../../mvp2/evidence/mvp2-10-feedback-reranking.md) | built and tested without a model | "E15 on the real stack is Z4's": measured in Z4 and G6, not met; not measured on the rebuilt gold (row 19) |
| [mvp2-2-conflicts.md](../../../mvp2/evidence/mvp2-2-conflicts.md) | built; E11 met with oracle extraction | "real-extraction E11 open": measured in Z4 and Gate 4, not met; a **deviation** (row 8) |
| [mvp2-3-neo4j.md](../../../mvp2/evidence/mvp2-3-neo4j.md) | built; runbook walked 2026-12-15 | none named |
| [mvp2-6-retrieval-explanations.md](../../../mvp2/evidence/mvp2-6-retrieval-explanations.md) | built; E13 0 through the API | "E06 and E08 with the real model are Z4's": measured; met (rows 13–15) |
| [mvp2-7-commitments-conflicts.md](../../../mvp2/evidence/mvp2-7-commitments-conflicts.md) | built; gates met with oracle extraction | "real-model commitment scoring is Z4's": measured; met at Gate 4 (row 17) |
| [mvp2-8-agent-guardrails.md](../../../mvp2/evidence/mvp2-8-agent-guardrails.md) | built and tested locally | "the brief part still to come": closed by [mvp2-8-briefs.md](../../../mvp2/evidence/mvp2-8-briefs.md) |
| [mvp2-8-briefs.md](../../../mvp2/evidence/mvp2-8-briefs.md) | built with the scripted model | "E21 on the real model is Z4's": measured; a **deviation** (rows 1–2) |
| [neo4j-progress.md](../../../mvp2/evidence/neo4j-progress.md) | infrastructure part of MVP2 3 | The projector, reconciliation and deletion cascade it lists: closed by [mvp2-3-neo4j.md](../../../mvp2/evidence/mvp2-3-neo4j.md) |
| [z4-real-model-targets.md](../../../mvp2/evidence/z4-real-model-targets.md) | done 2026-12-15 | Missed targets sent to their modules: worked in Gate 4 G0–G16 and rounds 2–9; results in [Measures](#measures) |
| [mvp2-4.md](mvp2-4.md) (Drive) | staging proof done, steps 1–6 | Step 7 (7-day expiry or revoke) and step 8 (the three disconnect choices): **still open** |
| [mvp2-5.md](mvp2-5.md) (Gmail) | staging proof done, steps 1–5 | The 7-day expiry, `.eml` parity (step 6) and step 8: **still open** |

## What still needs people

Each item was checked in the repository on 2027-01-02. The owner is the one the plan names; where it names none, that is said.

| Item | Now | Owner | Source |
|---|---|---|---|
| Google Sign-In staging proof (AU1) | open; not on the staging checklist | Zarsham (Z6) | [au1-google-sign-in.md](../../../mvp2/evidence/au1-google-sign-in.md); [README §16](../../../mvp2/README.md) |
| Gmail and Drive: 7-day Testing-mode expiry, the three disconnect choices, `.eml` parity; the Calendar 7-day expiry check (MVP 1), retried after the failed 2026-12-20 attempt | open (REQ-4.2-20 partial) | Zarsham (Z6) | [mvp2-4.md](mvp2-4.md), [mvp2-5.md](mvp2-5.md), [google-calendar-expiry-check.md](../connectors/google-calendar-expiry-check.md), [Gate 4 plan §1.3](../../../mvp2/GATE4_CLOSEOUT_PLAN.md) |
| DS5/DS6 blind double annotation with κ (OTH-28); the DS4 human audit; the `dvc.lock` refresh; the dataset tag `datasets-mvp2-v0.1.0` (not in the repository) | open. OTH-28: DEV-01, DEV-02 and VAL-01 summaries filled; DEV-03, VAL-02..04 and the MVP 2/3 sheets not | Zarsham (Z5) with Rayyan; OTH-28 audit by Rayyan and Zarsham | [gold-sets-progress.md](../../../mvp2/evidence/gold-sets-progress.md), [findings-D.md](../../../mvp3/review/findings-D.md) |
| F8 hand-off (MVP 1): human double-scoring of the RPWC answers; the evaluation PC's exact model IDs; Rayyan's machine in the hardware profile; signing the Model and Foundation Readiness record | open. The licence row is closed: OTH-15 done by #149 | Team (double-scoring, signing); lane M, Rayyan (model IDs) | [model-selection-v1.md](../../eval/reports/model-selection-v1.md) "Before signing" |
| The MVP 2 demonstration with a screen recording | not built, not run | Zarsham (Z7; README §16: "signed by both") | [f13-adapters.md](../../../mvp2/evidence/f13-adapters.md), [REMAINING_WORK_PLAN.md](../../../mvp2/REMAINING_WORK_PLAN.md) |
| Review of the MVP 2 wireframes (§10–§16) | Rayyan's review recorded 2026-12-13; Zarsham's row is blank | Zarsham | [wireframes.md](../web/wireframes.md) review table |
| OI-11: `0029_identity` and the merge/unmerge code shown to the supervisor | no record found | Supervisor, with Rayyan | [ADR 010](../adr/010-identity-policy-v1.md), [Gate 4 plan §1.3](../../../mvp2/GATE4_CLOSEOUT_PLAN.md) |
| The pillow waiver of 2026-12-23 (GHSA-rr9w-vmjp-9cg9, ignored until 2027-02-22) | review listed, not recorded | not assigned in the plan | [osv-scanner.toml](../../security/osv-scanner.toml), [Gate 4 plan §1.3](../../../mvp2/GATE4_CLOSEOUT_PLAN.md) |
| D-13: staging VM and live push, or recorded as not applicable | undecided (SRS TBD-1) | Team | [README §2.2](../../../mvp2/README.md) |
| Supervisor sign-off on the metric changes marked "for the supervisor" | open | Supervisor | [Deviations and decisions](#deviations-and-decisions) |
| TEST-01..03 rebuilt with the fixed generator, gold compared by hash | open | Supervisor (custodian) | [decisions/M3-23.md](../../../mvp3/decisions/M3-23.md) §5 |
| MVP 1's own sign-off and the `mvp1` tag, which MVP2 9 was to follow | open: only `mvp1-rc1` exists | Rayyan, Zarsham and the supervisor | [grounded-memory-readiness.md](grounded-memory-readiness.md) |

## Sign-off

The roles are MVP 1's. Zarsham leads Platform (P) and Data (D); Rayyan leads Backend (B), Models (M) and Experience and intelligence (E/I) ([README §3](../../../mvp2/README.md)).

| Role | Name | Date | Decision |
|---|---|---|---|
| Platform and data (P, D) | Zarsham Waleed | 2027-01-02 | Approved |
| Backend, models, experience and intelligence (B, M, E/I) | Muhammad Rayyan Faisal | 2027-01-02 | Approved |
| Supervisor | Project supervisor | 2027-01-02 | Approved (relayed by Muhammad Rayyan Faisal, 2027-01-02) |

After signing, the tag `mvp2` goes on the commit that records the sign-off.
