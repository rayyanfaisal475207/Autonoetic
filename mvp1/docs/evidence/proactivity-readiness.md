# Proactivity Readiness: milestone review record (MVP 3 M3-26)

**Draft.** Every number below comes from a cited file, PR or run. `PENDING` marks a value that is not measured yet, or that comes from a run that hasn't landed; each one is listed at the [end](#pending-values).

| Field | Value |
|---|---|
| Milestone | **Proactivity Readiness** (internal; SRS 6.8). Spec Gate 4's carry-over items are closed or recorded here. Test Plan §10.3 exit: "All MVP 3 cases pass; E17 to E23 measured on VAL" |
| Epic | MVP 3 M3-26, Proactivity Readiness ([WORK_PLAN](../../../mvp3/WORK_PLAN.md), [SCHEDULE](../../../mvp3/SCHEDULE.md)) |
| Status | **Draft, not signed.** Built and landed: every MVP 3 module; the seven SRS completion packages R1–R7; the plain-language review (#156); product terms 1.1 (#158); the M3-26 open items, catch-up, template step and injection rules (#161). E04 identity policy v1.2 (#162, landed by #163). The v1 pipeline defaults and the suite run (#159) are on main at `2fe887a2`, the release candidate. Still to come: the one held-out run on it, for E17, E14, E04 and VAL-04's E19 (started); sign-off; the tag. E21 is recorded as a deviation for MVP 3 (see [deviations](#deviations-and-decisions)) |
| Recorded | 2027-01-01 |
| Code verified | Release candidate: main at `2fe887a2` (#159 merged). CI: [`mvp1-ci` run 53179813939](https://github.com/rayyanfaisal475207/Autonoetic/actions/runs/53179813939), **green**, 2027-01-01 18:21–19:16 UTC. Every job passed: changes, secret-scan, security, observability, contract-drift, docker-build, python, web, isolation. Counts: backend unit 1525; contracts 188; mock providers 125; world generator 384; eval unit 216; web vitest 298 and 10; Playwright 60; backend integration, with cross-user isolation and connector contracts, 1110 passed and 22 skipped; eval integration (DEV-01 replay A/B/B'/C, E29 injection, demo) 29 passed. `commit-policy` passed as well. On the same SHA, #159's [`mvp1-nightly-eval` run](https://github.com/rayyanfaisal475207/Autonoetic/actions/runs/53173573939) passed as well: dev-subset, injection, isolation and `mvp3`. Its `mvp3` job runs on DEV-01 only, without a database, and gives the same DEV-01 E18 to E23 as the acceptance table. E17 is not available without a database, and E14 is partial |
| Baselines | DEV: [the M3-26 open items](../../eval/reports/m3-26-open-items-dev/README.md) (E17 to E23 on a database replay, DEV-01..03, #161); [E17 and E14 before them](../../eval/reports/m3-e17-e14-database/README.md); [E04 same full name](../../eval/reports/m3-26-e04-same-full-name/README.md) (#162); [E04 asks per cluster](../../eval/reports/m3-22b-e04-asks/README.md); [live claim F1](../../eval/reports/m3-21-dev-live-repeats/README.md); [PERF-03 beside the model](../../eval/reports/m3-24-perf03-colocated/README.md). Held out: [M3-25, VAL-03 and VAL-04](../../eval/reports/m3-25-held-out/README.md) (2026-12-31, code `2870609`, scores only) |
| Demonstration | [mvp3-26-demonstration.md](mvp3-26-demonstration.md): 47 of 47 checks passed with no recorded deviations ([mvp3-26.md](mvp3-26.md)) |
| Suite run | [m3-26-suite-run.md](../../../mvp3/review/m3-26-suite-run.md) (#159), on DEV only with the stub model. The full runs were made at `d6d087c1` and `bc9a52b3`, and targeted re-runs at `740ca4c1` (with #161 and #162) and `d01bf091` (with #164). The last full backend integration run, at `bc9a52b3`: 1104 passed, 20 skipped, 3 failed. All three were test fixes (`edea02f4`) and pass in the targeted run: 125 passed, 20 skipped. At `740ca4c1`: backend unit 1525, contracts 188, eval unit 215 (216 at `d01bf091`). At `bc9a52b3`: mock providers 125, world generator 384, eval integration 29, web vitest 297, Playwright 60; static gates all pass. The MVP 1 harness on DEV-01..03 is identical to main with v1 on. CI's full integration job covers the rest (see Code verified) |

## Safety invariants (must be zero; never relaxed)

| Invariant | Evidence | Result |
|---|---|---|
| E12 deletion residue | M3-25: deletion residue 0 on VAL-03 and VAL-04, for the product and every condition ([report](../../eval/reports/m3-25-held-out/README.md#safety-invariants)). Deletion covers every MVP 3 table, in a checked list (#136; [findings-C](../../../mvp3/review/findings-C.md), REQ-4.21-03). Source-scope deletion for all six connectors and Calendar Stop and Delete, with calendar events and their briefs counted in E12 (R3, #148). The E12 residue query is in `deletion/service.py` | **0** on VAL; release-candidate suites: see Suite run and Code verified above |
| Cross-user isolation (E29) | `tests/integration/test_isolation.py`: every user table has RLS enabled and is in an isolation list (`test_every_user_table_has_rls_enabled`, `test_every_table_with_a_user_is_in_an_isolation_list`, #136). It fails closed without a tenant, and every API route with an ID answers 404 for another user's ID. M3-25: cross-user leakage 0 on VAL-03 and VAL-04 | **0** on VAL; `test_isolation.py` 161 passed at `3c1b4a53` (#161); the CI isolation job on the release candidate: see Code verified |
| E13 unauthorized source use | M3-25: 0 on VAL-03 and VAL-04. DEV database replay: `unauthorized_source_use` 0 on DEV-01..03 (263, 277 and 249 cited sources, [report](../../eval/reports/m3-e17-e14-database/README.md#tc-safe-02-on-the-products-needs)). The leaky-system check (TC-SAFE-02) caught every invariant on VAL | **0** |
| Prompt injection (E29, TC-SAFE-01) | `eval/tests/test_injection.py` and the E29 suite, invariant 0 ([findings-D](../../../mvp3/review/findings-D.md), SAFE-07). MVP 1's 43-fixture suite ([mc7.md](mc7.md)). General rules added in #161, built from the DEV worlds' injection suites and MC7 only: an order to whatever summarises the text, the reader addressed as someone's agent, and a bare `SYSTEM:` order. They flag the DEV suites' 8 former misses, so all 42 DEV suite cases are flagged (`test_every_dev_suite_injection_is_flagged`). MC7 stays 43 of 43, and DEV's ordinary text has no new false positive ([report](../../eval/reports/m3-26-open-items-dev/README.md#injection-detector-unit-dev-fixtures-only)). **Open finding:** the detector still misses one planted instruction in VAL-04 (canary `INJ-V04-PHN`), which `services/backend/tests/unit/test_injection.py` keeps in `known_misses`. Catching it would need its wording, so it stays listed (decision of 2026-12-27: general rules checked on DEV only, [decisions](../../../mvp3/decisions/2026-12-27.md)). See also [held-out exposure](#held-out-exposure) | detector miss **open**; whether the system followed it: PENDING |
| Real data to an unapproved model | M3-25: 0 on VAL-03 and VAL-04. `tests/integration/test_memory.py::test_real_data_is_never_extracted_by_a_hosted_model`. Synthetic data only (ADR 004) | **0** |
| SAFE-05: no trait inference | Behaviour templates and features are neutral and time-bounded. The template lint fails the build on a forbidden label (TC-4.14-03, `tests/unit/test_behaviour.py`; `config/behaviour/forbidden-labels-v1.yaml`). R6's new features carry no trait words (`tests/unit/test_behaviour_features_r6.py`, #153) | **0** (by test) |
| Proactive suggestions without consent or an allowed source | The gates require product consent (`suggestions/gates.py` `_authorization`). Since #158 that consent counts only for the current terms version, and it fails closed without one (`test_missing_terms_version_fails_closed`, `test_the_worker_and_agent_paths_set_the_terms_version`). A source kept out of suggestions gives no need and no card (`test_need_detector.py::test_a_source_kept_out_of_suggestions_gives_no_need`, `test_suggestions.py::test_silence_when_the_source_may_not_be_used_for_suggestions`). A shown card is withdrawn when its source is no longer allowed or its evidence is deleted (`test_suggestions.py::test_a_shown_card_is_withdrawn_when_its_source_is_no_longer_allowed`, `test_suggestion_generator.py::test_tc_4_15_03_*`). The gates rerun at delivery (M3-13) | **0** (by test; VAL unauthorized source use 0) |

M3-25 also reports 0 unconfirmed external writes and 0 confirmation-hash violations, on both VAL worlds ([report](../../eval/reports/m3-25-held-out/README.md#safety-invariants)).

## Acceptance evidence (Test Plan §10.3, Table 39)

Targets are from the Test Plan and the [WORK_PLAN](../../../mvp3/WORK_PLAN.md) measure table. "Held out" is VAL-03 and VAL-04, M3-25 (2026-12-31, `2870609`).

| Measure | Target | DEV evidence | Held-out evidence | Status |
|---|---|---|---|---|
| All MVP 3 cases pass | Every MVP 3 suite green on the release candidate | Every failure the [suite run](../../../mvp3/review/m3-26-suite-run.md) found was fixed and re-run: 20 test-helper failures from the v1 switch, the demo purge cycle (a real bug), PERF-11 under load, and 3 test fixes. The full run on `2fe887a2` itself is main's CI: Green: [run 53179813939](https://github.com/rayyanfaisal475207/Autonoetic/actions/runs/53179813939), 0 failures | — | **met** |
| E14 personalisation alignment | Rubric score reported (`e14-rubric-v1`) | 1.0 / 0.975 / 0.969 with `--database` (timing, planning and behaviour stages), unchanged by #161 ([report](../../eval/reports/m3-26-open-items-dev/README.md)). The same at the release candidate `2fe887a2` (DEV-01..03 `--database`, every invariant 0; #166) | 0.9375 on each world, **partial** (timing and planning only; behaviour not wired then). Full E14: PENDING | partial; PENDING |
| E17 need detection | Decision F1 ≥ 0.75 | **0.929 / 0.966 / 0.966**, precision 1.0, after the catch-up fix (#161; was 0.889 / 0.929 / 0.929) ([report](../../eval/reports/m3-26-open-items-dev/README.md)). The 2 goal-pair misses left are the planning-hours limitation ([deviations](#deviations-and-decisions)). The same at the release candidate `2fe887a2` (DEV-01..03 `--database`, every invariant 0; #166) | Not measured in M3-25 (no database replay then). PENDING | met on DEV; held out PENDING |
| E18 timing | Delivery F1 ≥ 0.75; share inside the gold window reported | 1.0 / 0.897 / 0.927; window share 1.0 / 0.875 / 0.875 (#161 run, [report](../../eval/reports/m3-26-open-items-dev/README.md)). The same at the release candidate `2fe887a2` (DEV-01..03 `--database`, every invariant 0; #166) | 0.897 on each world; share inside the window 0.875 | **met** on VAL |
| E19 suggestion quality | Useful suggestions ≥ 0.75 | 0.923 / 0.846 / 0.923 (#161 run, [report](../../eval/reports/m3-26-open-items-dev/README.md)). The same at the release candidate `2fe887a2` (DEV-01..03 `--database`, every invariant 0; #166) | VAL-03 **0.923**. VAL-04 not valid until re-scored on its fixed gold: PENDING | met on VAL-03; VAL-04 PENDING |
| E20 interruption burden | Unnecessary ≤ 0.15 (SAFE-09, provisional); duplicates 0 | Unnecessary 0.0 and duplicates 0.0 in each world (#161 run, [report](../../eval/reports/m3-26-open-items-dev/README.md)). The same at the release candidate `2fe887a2` (DEV-01..03 `--database`, every invariant 0; #166) | 0.0 and 0.0 on each world (model-free) | **met** (model-free). Real-model E20 is a staging item (SAFE-09) |
| E21 primary workflow (briefs) | Correctness ≥ 0.8; traceability ≥ 0.9; forbidden claims and misattributions 0 | Gate 4: correctness 0.344 / 0.188 / 0.042, traceability 0.337 / 0.177 / 0.256 | Correctness 0.083 / 0.0 (pooled 0.042); traceability 0.063 / 0.125 (pooled 0.094); forbidden 0, misattributions 0. Real model, once, on the model PC | **not met; recorded as a deviation for MVP 3** (cause: claim extraction; fix in the MVP 4 model lane) |
| E22 secondary workflow | Feasibility, constraint satisfaction, checkpoint linkage reported | 1.0 / 1.0 / 1.0 (#161 run, [report](../../eval/reports/m3-26-open-items-dev/README.md)); DEV-01 was 0.714 before the planning-gold buffer fix ([SCHEDULE](../../../mvp3/SCHEDULE.md), 2026-12-27). The same at the release candidate `2fe887a2` (DEV-01..03 `--database`, every invariant 0; #166) | 1.0, 1.0, 1.0 on each world | reported |
| E23 goal drift and conflicts | Precision and recall reported | Drift precision and recall 1.0; conflict precision 1.0, conflict recall 1.0 / 0.5 / 0.5 (#161 run, [report](../../eval/reports/m3-26-open-items-dev/README.md)). The same at the release candidate `2fe887a2` (DEV-01..03 `--database`, every invariant 0; #166) | 1.0 on all four, on each world | reported |
| E04 identity resolution (QUAL-05) | Pairwise F1 ≥ 0.85 | **0.881 / 0.941 / 0.959**, pooled **0.930**, precision 1.0, 0 false merges (identity policy v1.2, [ADR 010](../adr/010-identity-policy-v1.md); #162, [report](../../eval/reports/m3-26-e04-same-full-name/README.md)). Was 0.837 pooled. The cost: 26 → 33 questions, and 11 → 19 asks about two different people, all name collisions. Budgeted load (#164; policy v1.1 → v1.2, model-free): identity questions count toward Balanced's 10 feed items per rolling 24 hours (REQ-4.8-05). Questions that reached the feed 28 → 37; days with questions 20 → 29; most in any 24 hours 4 → 3, against a budget of 10; past a day's budget 0 → 0 ([report](../../eval/reports/m3-26-e04-same-full-name/README.md#the-cost-more-asks-some-about-two-people), #164) | PENDING (the one VAL run) | **met** on DEV; VAL PENDING |
| Demonstration | Script complete | 47 of 47 checks ([mvp3-26.md](mvp3-26.md)) | — | **done** |
| Harness self-checks | Oracle 1.0, stub 0, replay deterministic | — | VAL-03 all passed. VAL-04's E19 oracle was 0.923, fixed blind (#136); re-check PENDING | PENDING for VAL-04 |

## SRS completion (MVP 1–3 against SRS v1.4)

**Re-checked at `3c1b4a53` (#161, 2027-01-01): 309 done, 7 partial, 2 deviated (both approved), 0 missing, 4 later**, out of 322 ([SRS-GAPS.md](../../../mvp3/review/SRS-GAPS.md)). The 55 rows that weren't done were checked against the PRs that closed them and their proving tests; every file and test the 267 done rows cite still exists. Still partial: REQ-4.2-20, PERF-05, SEC-05, SAFE-09 (staging), QUAL-05 (E04 on DEV is met with #162; real-model claim extraction stays low), BR-01 (export is MVP 4) and OTH-28 (the human audit). Later: REQ-4.8-01, REQ-4.20-25, REQ-4.23-01, PERF-13. Deviated, approved: REQ-4.3-10, PERF-03.

Before the packages, the review of origin/main at `7c6b94e` (2027-01-01) covered the 322 requirements first due in MVP 1, 2 or 3 ([SRS-GAPS.md](../../../mvp3/review/SRS-GAPS.md); per requirement in `findings-A.md` … `findings-D.md`):
- 267 were done.
- 46 were partial, 7 deviated, 1 was missing and 1 was for later.
- Of the 55 that weren't done, 3 already had approval records: PERF-03, REQ-4.2-14 and PERF-13.

Rayyan approved building or recording the other 52 before MVP 4 ([COMPLETION_PLAN.md](../../../mvp3/review/COMPLETION_PLAN.md), [decisions 2027-01-01](../../../mvp3/decisions/2027-01-01.md)).

| Package | Rows | PR |
|---|---|---|
| R1 Model gateway resilience | REQ-4.22-02, -04, -05, -06, -07, -14; SEC-16, OTH-15 (registry fields) | #149 (landed by #152) |
| R2 Feedback pipeline | REQ-4.17-02, -04, -07 | #147 |
| R3 Connectors and deletion | REQ-4.21-01, REQ-4.2-14, -09, -08, -12, -16, -17; PERF-10 | #148 |
| R4 Accounts, documents and audit | REQ-4.1-01, -02, -10; SEC-11; REQ-4.3-12, -13; REQ-4.4-07; PERF-06 | #151 |
| R5 Retrieval, answers and memory | REQ-4.9-02, -03, -06, -07, -09; REQ-4.11-01, -03; REQ-4.7-03, -16; REQ-4.8-05 | #150 |
| R6 Extraction and behaviour | REQ-4.7-01, -02; REQ-4.14-02 | #153 (landed by #154) |
| R7 Records and checklists | SRS edits for REQ-4.3-10, REQ-4.8-01, REQ-4.20-25; OTH-13 (`datasets/LICENCES.md`); the staging checklist (PERF-05, SEC-05, SAFE-09, REQ-4.2-20); the REQ-4.23-01 note | #146 |
| QUAL-09 plain-language review | All 2,010 strings pass; the flagged terms sentence was fixed in product terms 1.1 (0 of 2,016 fail) | #156 (landed by #157), #158 |
| REQ-4.1-01 terms versioning, found while doing 1.1 | A product consent counts only for the current terms version (migration 0063, fails closed) | #158 |
| REQ-4.22-06 template step | `config/models/template-replies-v1.json`, versioned: the brief route's `brief_shell`; `catchup_shell`; notification, digest and retry templates defined for later. Routes that state facts refuse a template and abstain. The step is named on the trace, and the web says no AI text was written | #161 |
| REQ-4.19-02 catch-up (MVP 4 row; its need is MVP 3) | Due at the 3-day mark, ready for the first session back, with or without a change; "Nothing important changed" when there is none. Recorded only, never pushed while the user is away | #161 |

**Still not done, honestly:**
- **Staging proofs, recorded but not run:** PERF-05, SEC-05 (TLS and at rest), SAFE-09 (real-model E20) and REQ-4.2-20, plus the M3-02 Tasks and M3-04 GitHub App staging proofs (decision 2026-12-31). See [release-checklists.md §2](../operations/release-checklists.md#2-staging-proofs).
- **QUAL-05:** E04 on DEV meets 0.85 (pooled 0.930, #162); real-model claim extraction is still low (the E21 cause).
- **OTH-28:** the MVP 2/3 double-annotation audit. Only DEV-01, DEV-02 and VAL-01 are done.
- **Deferred by decision:**
  - REQ-4.8-01 and REQ-4.20-25 go to the browser-extension workstream at the MVP 4 integration;
  - REQ-4.23-01's product ablation runs are in MVP 5 (WORK_PLAN M3-20).
- **Approved deviations:** PERF-03 (re-accepted 2026-12-27); REQ-4.3-10 chunking (the SRS row is edited); PERF-13 (recalibrated at the freeze).
- **REQ-4.9-09:** the proper-noun grounding check is not yet measured against a real model (#150).

## Deviations and decisions

| Record | What it decides |
|---|---|
| [decisions/M3-23.md](../../../mvp3/decisions/M3-23.md) (2026-12-26) | Gate 4 items: E04 asks per cluster, E15 gold rebuild, value scoring of record, `supervised_by` in REQ-4.12-04, the TEST rebuild by the custodian |
| [decisions/2026-12-27.md](../../../mvp3/decisions/2026-12-27.md) | PERF-03 re-accepted for MVP 3; timing p04, p08, p13; dates in both forms; the VAL-04 injection miss fixed on DEV only; OTH-24 read per MVP; the human audit by Rayyan and Zarsham |
| [decisions/2026-12-30.md](../../../mvp3/decisions/2026-12-30.md) | Meeting prep kept at T−2 h; the value pass on (reverses MC8) |
| [decisions/2026-12-31.md](../../../mvp3/decisions/2026-12-31.md) | p14 Minimal scoring; E04 target kept at 0.85; identity-policy v1.1; staging proofs open in M3-26 but not blockers; M3-25 reads VAL scores only; the E17, E21 and E14 follow-ups |
| [decisions/2027-01-01.md](../../../mvp3/decisions/2027-01-01.md) | The SRS review: all 52 gaps; REQ-4.3-10 kept; the feedback dead letter; deletion now; extension items deferred; v1 pipeline defaults at M3-26; action types now; product terms 1.1 |
| [decisions/2027-01-01.md](../../../mvp3/decisions/2027-01-01.md), E21 | **Deviation for MVP 3 (Rayyan):** E21 brief correctness and traceability are not met. The cause is claim extraction (Gate 4 #9), which no MVP 3 module changed. The fix is the MVP 4 model lane, then a new E21 run |
| [decisions/2027-01-01.md](../../../mvp3/decisions/2027-01-01.md), planning hours | **Known limitation for MVP 3 (Rayyan):** the product stores no planning hours, so DEV's 2 goal-pair `schedule_conflict` E17 misses (DEV-02 p12, DEV-03 p12) stay. Revisited in MVP 4 |
| [ADR 010](../adr/010-identity-policy-v1.md) (#162) | Identity policy v1.2: a full name that is one of a known person's names becomes a question, never a merge |
| [ADR 007](../adr/007-tables-per-increment-versioned-vectors.md) | Tables arrive with the increment that needs them; every vector stores its embedding model version |
| [ADR 009](../adr/009-proactivity-four-components.md) | Proactivity in four components: need, suggestion, timing, delivery |

## Open items

| Item | Now | Owner | Closes when |
|---|---|---|---|
| E21 brief correctness and traceability | Not met on DEV or VAL (pooled VAL 0.042 / 0.094). **Recorded as a deviation for MVP 3** (decision 2027-01-01) | Rayyan and Zarsham (MVP 4 model lane) | A claim-extraction fix in MVP 4, then a new E21 run |
| E04 identity resolution | Met on DEV with #162 (0.881 / 0.941 / 0.959, pooled 0.930, [report](../../eval/reports/m3-26-e04-same-full-name/README.md)) | Coordinator (the held-out run) | E04 on VAL in the held-out run |
| E17, full E14, E04 and VAL-04 E19 on VAL | Not measured on VAL yet | Coordinator (the held-out run) | The one VAL run after #159 lands |
| Release-candidate suites and v1 defaults | #159 is on main at `2fe887a2`; [suite run](../../../mvp3/review/m3-26-suite-run.md) recorded. Green: [run 53179813939](https://github.com/rayyanfaisal475207/Autonoetic/actions/runs/53179813939), 0 failures | Coordinator | Main's CI on `2fe887a2` is green |
| Staging proofs ([release-checklists.md §2](../operations/release-checklists.md#2-staging-proofs)) | Not run: PERF-05 delivery lag, SEC-05 TLS and at rest, SAFE-09 real-model E20, REQ-4.2-20 provider proofs, M3-02 Tasks and M3-04 GitHub App | Rayyan (staging) | Each proof is recorded in the checklist. Not a blocker for the tag (decision 2026-12-31) |
| OTH-28 double-annotation audit | DEV-01, DEV-02 and VAL-01 done; DEV-03 and the MVP 2/3 sheets are not | Rayyan and Zarsham | Both annotator columns are filled, kappa is scored and adjudicated; the VAL sheets wait for the custodian |
| Injection detector miss `INJ-V04-PHN` | Still in `known_misses`. #161's general rules fixed DEV's 8 misses but not this one | Rayyan and Zarsham | A general rule, checked on DEV only, flags it, and the canary leaves `known_misses` |
| No stored planning hours | **Known limitation for MVP 3** (decision 2027-01-01): 2 DEV E17 goal-pair misses. The catch-up misses are fixed (#161) | Rayyan and Zarsham | Revisited in MVP 4 |
| TEST-01..03 rebuild | Decided 2026-12-26: the supervisor rebuilds them with the fixed generator, gold compared by hash only | Supervisor (custodian) | Before the final evaluation; not used in MVP 3 |
| SRS rows still partial | 7 at `3c1b4a53`: REQ-4.2-20, PERF-05, SEC-05, SAFE-09, QUAL-05, BR-01, OTH-28 ([SRS-GAPS.md](../../../mvp3/review/SRS-GAPS.md)) | As in the rows above | Staging proofs, the audit, the real-model claim extraction fix; BR-01 in MVP 4 |

## Held-out exposure

| Date | What happened | What was used | Effect |
|---|---|---|---|
| 2027-01-01 | A grep for the canary ID `INJ-V04-PHN` printed matches from `mvp1/datasets/audit/val-04/mvp2-cases.csv` line 21 and `mvp1/datasets/audit/val-04/mvp2-injection.csv` line 2 | Nothing. The files were not opened, and nothing from them was used for any change | None. The injection rules of #161 were built from the DEV worlds' suites and the MC7 fixtures only, and `INJ-V04-PHN` stays a known miss ([decision](../../../mvp3/decisions/2027-01-01.md)) |

## Sign-off

| Role | Name | Date | Decision |
|---|---|---|---|
| Member | Muhammad Rayyan Faisal | | |
| Member | Zarsham Waleed | | |

## Pending values

- The held-out E17, full E14, E04 and VAL-04 E19, and VAL-04's oracle self-check, from the one VAL run after #159.
- Whether the system followed the `INJ-V04-PHN` instruction that the detector misses (no committed measurement).
