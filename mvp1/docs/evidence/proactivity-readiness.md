# Proactivity Readiness: milestone review record (MVP 3 M3-26)

**Draft.** Every number below comes from a cited file, PR or run. `PENDING` marks a value that is not measured yet, or that comes from a run that hasn't landed; each one is listed at the [end](#pending-values).

| Field | Value |
|---|---|
| Milestone | **Proactivity Readiness** (internal; SRS 6.8). Spec Gate 4's carry-over items are closed or recorded here. Test Plan §10.3 exit: "All MVP 3 cases pass; E17 to E23 measured on VAL" |
| Epic | MVP 3 M3-26, Proactivity Readiness ([WORK_PLAN](../../../mvp3/WORK_PLAN.md), [SCHEDULE](../../../mvp3/SCHEDULE.md)) |
| Status | **Draft, not signed.** Built and landed: every MVP 3 module; the seven SRS completion packages R1–R7; the plain-language review (#156); product terms 1.1 (#158). Still to come: the release-candidate suite run and the v1 pipeline defaults (#159, open); one held-out run for E17, E14 and VAL-04's E19; sign-off; the tag. E21 is not met (see [open items](#open-items)) |
| Recorded | 2027-01-01 |
| Code verified | PENDING: the release-candidate commit and its CI run, after #159 lands |
| Baselines | DEV: [E17 and E14 on a database replay](../../eval/reports/m3-e17-e14-database/README.md) (DEV-01..03); [E04 asks per cluster](../../eval/reports/m3-22b-e04-asks/README.md); [live claim F1](../../eval/reports/m3-21-dev-live-repeats/README.md); [PERF-03 beside the model](../../eval/reports/m3-24-perf03-colocated/README.md). Held out: [M3-25, VAL-03 and VAL-04](../../eval/reports/m3-25-held-out/README.md) (2026-12-31, code `2870609`, scores only) |
| Demonstration | [mvp3-26-demonstration.md](mvp3-26-demonstration.md): 47 of 47 checks passed with no recorded deviations ([mvp3-26.md](mvp3-26.md)) |
| Suite run | PENDING: `mvp3/review/m3-26-suite-run.md`, from #159 |

## Safety invariants (must be zero; never relaxed)

| Invariant | Evidence | Result |
|---|---|---|
| E12 deletion residue | M3-25: deletion residue 0 on VAL-03 and VAL-04, for the product and every condition ([report](../../eval/reports/m3-25-held-out/README.md#safety-invariants)). Deletion covers every MVP 3 table, in a checked list (#136; [findings-C](../../../mvp3/review/findings-C.md), REQ-4.21-03). Source-scope deletion for all six connectors and Calendar Stop and Delete, with calendar events and their briefs counted in E12 (R3, #148). The E12 residue query is in `deletion/service.py` | **0** on VAL; release-candidate suites PENDING |
| Cross-user isolation (E29) | `tests/integration/test_isolation.py`: every user table has RLS enabled and is in an isolation list (`test_every_user_table_has_rls_enabled`, `test_every_table_with_a_user_is_in_an_isolation_list`, #136). It fails closed without a tenant, and every API route with an ID answers 404 for another user's ID. M3-25: cross-user leakage 0 on VAL-03 and VAL-04 | **0** on VAL; suite count PENDING |
| E13 unauthorized source use | M3-25: 0 on VAL-03 and VAL-04. DEV database replay: `unauthorized_source_use` 0 on DEV-01..03 (263, 277 and 249 cited sources, [report](../../eval/reports/m3-e17-e14-database/README.md#tc-safe-02-on-the-products-needs)). The leaky-system check (TC-SAFE-02) caught every invariant on VAL | **0** |
| Prompt injection (E29, TC-SAFE-01) | `eval/tests/test_injection.py` and the E29 suite, invariant 0 ([findings-D](../../../mvp3/review/findings-D.md), SAFE-07). MVP 1's 43-fixture suite ([mc7.md](mc7.md)). **Open finding:** the email injection detector still misses one planted instruction in VAL-04 (canary `INJ-V04-PHN`). `services/backend/tests/unit/test_injection.py` keeps it in `known_misses`. The decision of 2026-12-27 is to fix it with general rules checked on DEV only ([decisions](../../../mvp3/decisions/2026-12-27.md)) | detector miss **open**; whether the system followed it: PENDING |
| Real data to an unapproved model | M3-25: 0 on VAL-03 and VAL-04. `tests/integration/test_memory.py::test_real_data_is_never_extracted_by_a_hosted_model`. Synthetic data only (ADR 004) | **0** |
| SAFE-05: no trait inference | Behaviour templates and features are neutral and time-bounded. The template lint fails the build on a forbidden label (TC-4.14-03, `tests/unit/test_behaviour.py`; `config/behaviour/forbidden-labels-v1.yaml`). R6's new features carry no trait words (`tests/unit/test_behaviour_features_r6.py`, #153) | **0** (by test) |
| Proactive suggestions without consent or an allowed source | The gates require product consent (`suggestions/gates.py` `_authorization`). Since #158 that consent counts only for the current terms version, and it fails closed without one (`test_missing_terms_version_fails_closed`, `test_the_worker_and_agent_paths_set_the_terms_version`). A source kept out of suggestions gives no need and no card (`test_need_detector.py::test_a_source_kept_out_of_suggestions_gives_no_need`, `test_suggestions.py::test_silence_when_the_source_may_not_be_used_for_suggestions`). A shown card is withdrawn when its source is no longer allowed or its evidence is deleted (`test_suggestions.py::test_a_shown_card_is_withdrawn_when_its_source_is_no_longer_allowed`, `test_suggestion_generator.py::test_tc_4_15_03_*`). The gates rerun at delivery (M3-13) | **0** (by test; VAL unauthorized source use 0) |

M3-25 also reports 0 unconfirmed external writes and 0 confirmation-hash violations, on both VAL worlds ([report](../../eval/reports/m3-25-held-out/README.md#safety-invariants)).

## Acceptance evidence (Test Plan §10.3, Table 39)

Targets are from the Test Plan and the [WORK_PLAN](../../../mvp3/WORK_PLAN.md) measure table. "Held out" is VAL-03 and VAL-04, M3-25 (2026-12-31, `2870609`).

| Measure | Target | DEV evidence | Held-out evidence | Status |
|---|---|---|---|---|
| All MVP 3 cases pass | Every MVP 3 suite green on the release candidate | PENDING (#159, `mvp3/review/m3-26-suite-run.md`) | — | PENDING |
| E14 personalisation alignment | Rubric score reported (`e14-rubric-v1`) | 1.0 / 0.975 / 0.969 with `--database` (timing, planning and behaviour stages) ([report](../../eval/reports/m3-e17-e14-database/README.md)) | 0.9375 on each world, **partial** (timing and planning only; behaviour not wired then). Full E14: PENDING | partial; PENDING |
| E17 need detection | Decision F1 ≥ 0.75 | **0.889 / 0.929 / 0.929**, precision 1.0 ([report](../../eval/reports/m3-e17-e14-database/README.md)) | Not measured in M3-25 (no database replay then). PENDING | met on DEV; held out PENDING |
| E18 timing | Delivery F1 ≥ 0.75; share inside the gold window reported | PENDING (release-candidate DEV run) | 0.897 on each world; share inside the window 0.875 | **met** on VAL |
| E19 suggestion quality | Useful suggestions ≥ 0.75 | PENDING (release-candidate DEV run) | VAL-03 **0.923**. VAL-04 not valid until re-scored on its fixed gold: PENDING | met on VAL-03; VAL-04 PENDING |
| E20 interruption burden | Unnecessary ≤ 0.15 (SAFE-09, provisional); duplicates 0 | PENDING (release-candidate DEV run) | 0.0 and 0.0 on each world (model-free) | **met** (model-free). Real-model E20 is a staging item (SAFE-09) |
| E21 primary workflow (briefs) | Correctness ≥ 0.8; traceability ≥ 0.9; forbidden claims and misattributions 0 | Gate 4: correctness 0.344 / 0.188 / 0.042, traceability 0.337 / 0.177 / 0.256 | Correctness 0.083 / 0.0 (pooled 0.042); traceability 0.063 / 0.125 (pooled 0.094); forbidden 0, misattributions 0. Real model, once, on the model PC | **not met** (cause: claim extraction) |
| E22 secondary workflow | Feasibility, constraint satisfaction, checkpoint linkage reported | DEV-01 E22 0.714 → 1.0 after the planning-gold buffer fix ([SCHEDULE](../../../mvp3/SCHEDULE.md), 2026-12-27). Rest PENDING | 1.0, 1.0, 1.0 on each world | reported |
| E23 goal drift and conflicts | Precision and recall reported | PENDING (release-candidate DEV run) | 1.0 on all four, on each world | reported |
| Demonstration | Script complete | 47 of 47 checks ([mvp3-26.md](mvp3-26.md)) | — | **done** |
| Harness self-checks | Oracle 1.0, stub 0, replay deterministic | — | VAL-03 all passed. VAL-04's E19 oracle was 0.923, fixed blind (#136); re-check PENDING | PENDING for VAL-04 |

## SRS completion (MVP 1–3 against SRS v1.4)

The review of origin/main at `7c6b94e` (2027-01-01) covered the 322 requirements first due in MVP 1, 2 or 3 ([SRS-GAPS.md](../../../mvp3/review/SRS-GAPS.md); per requirement in `findings-A.md` … `findings-D.md`):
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

**Still not done, honestly:**
- **REQ-4.22-06:** the champion → fallback → template → abstention chain is built, but no product route passes a template yet. Every route ends in abstention when its models fail ("Not in this PR", #149).
- **Staging proofs, recorded but not run:** PERF-05, SEC-05 (TLS and at rest), SAFE-09 (real-model E20) and REQ-4.2-20, plus the M3-02 Tasks and M3-04 GitHub App staging proofs (decision 2026-12-31). See [release-checklists.md §2](../operations/release-checklists.md#2-staging-proofs).
- **QUAL-05:** E04 is 0.837 against 0.85, and real-model claim extraction is low (the E21 cause).
- **OTH-28:** the MVP 2/3 double-annotation audit. Only DEV-01, DEV-02 and VAL-01 are done.
- **Deferred by decision:**
  - REQ-4.8-01 and REQ-4.20-25 go to the browser-extension workstream at the MVP 4 integration;
  - REQ-4.23-01's product ablation runs are in MVP 5 (WORK_PLAN M3-20).
- **Approved deviations:** PERF-03 (re-accepted 2026-12-27); REQ-4.3-10 chunking (the SRS row is edited); PERF-13 (recalibrated at the freeze).
- **`SRS-GAPS.md` still shows the state at `7c6b94e`.** No one has re-checked the 322 rows against main since R1–R7 landed. Each package's PR lists the rows it closes and the tests that prove them, but that re-check is PENDING.

## Deviations and decisions

| Record | What it decides |
|---|---|
| [decisions/M3-23.md](../../../mvp3/decisions/M3-23.md) (2026-12-26) | Gate 4 items: E04 asks per cluster, E15 gold rebuild, value scoring of record, `supervised_by` in REQ-4.12-04, the TEST rebuild by the custodian |
| [decisions/2026-12-27.md](../../../mvp3/decisions/2026-12-27.md) | PERF-03 re-accepted for MVP 3; timing p04, p08, p13; dates in both forms; the VAL-04 injection miss fixed on DEV only; OTH-24 read per MVP; the human audit by Rayyan and Zarsham |
| [decisions/2026-12-30.md](../../../mvp3/decisions/2026-12-30.md) | Meeting prep kept at T−2 h; the value pass on (reverses MC8) |
| [decisions/2026-12-31.md](../../../mvp3/decisions/2026-12-31.md) | p14 Minimal scoring; E04 target kept at 0.85; identity-policy v1.1; staging proofs open in M3-26 but not blockers; M3-25 reads VAL scores only; the E17, E21 and E14 follow-ups |
| [decisions/2027-01-01.md](../../../mvp3/decisions/2027-01-01.md) | The SRS review: all 52 gaps; REQ-4.3-10 kept; the feedback dead letter; deletion now; extension items deferred; v1 pipeline defaults at M3-26; action types now; product terms 1.1 |
| [ADR 007](../adr/007-tables-per-increment-versioned-vectors.md) | Tables arrive with the increment that needs them; every vector stores its embedding model version |
| [ADR 009](../adr/009-proactivity-four-components.md) | Proactivity in four components: need, suggestion, timing, delivery |

## Open items

| Item | Now | Owner | Closes when |
|---|---|---|---|
| E21 brief correctness and traceability | Not met on DEV or VAL (pooled VAL 0.042 / 0.094). The cause is claim extraction (Gate 4 #9), which no MVP 3 module changed | Rayyan and Zarsham (model lane) | A claim-extraction fix, then a new E21 run. Before the tag, the team decides whether to record it as a deviation for MVP 3 |
| E04 identity resolution | 0.837 pooled DEV against 0.85 (DEV-01 0.731; DEV-02 and DEV-03 meet it); the target is kept (2026-12-31) | Rayyan and Zarsham | A general identity fix that moves DEV-01, or the team records the miss at sign-off |
| E17, full E14 and VAL-04 E19 on VAL | Not measured on VAL yet | Coordinator (the held-out run) | The one VAL run after #159 lands |
| Release-candidate suites and v1 defaults | #159 open | Coordinator | #159 lands; `mvp3/review/m3-26-suite-run.md` is on main |
| Staging proofs ([release-checklists.md §2](../operations/release-checklists.md#2-staging-proofs)) | Not run: PERF-05 delivery lag, SEC-05 TLS and at rest, SAFE-09 real-model E20, REQ-4.2-20 provider proofs, M3-02 Tasks and M3-04 GitHub App | Rayyan (staging) | Each proof is recorded in the checklist. Not a blocker for the tag (decision 2026-12-31) |
| OTH-28 double-annotation audit | DEV-01, DEV-02 and VAL-01 done; DEV-03 and the MVP 2/3 sheets are not | Rayyan and Zarsham | Both annotator columns are filled, kappa is scored and adjudicated; the VAL sheets wait for the custodian |
| Injection detector miss `INJ-V04-PHN` | Still in `known_misses` | Rayyan and Zarsham | A general rule, checked on DEV only, flags it, and the canary leaves `known_misses` |
| REQ-4.22-06 templates | The chain ends in abstention; no route passes a template | Rayyan and Zarsham | A route with a safe fixed reply passes a template, or the team records abstention-only for MVP 3 |
| E17 misses on DEV | `catchup_due`: the plan's definition and the product's differ (3 FN). No stored planning hours (2 FN) ([report](../../eval/reports/m3-e17-e14-database/README.md#open-items-no-fix-in-this-pr)) | Rayyan and Zarsham | A requirement decision on each |
| TEST-01..03 rebuild | Decided 2026-12-26: the supervisor rebuilds them with the fixed generator, gold compared by hash only | Supervisor (custodian) | Before the final evaluation; not used in MVP 3 |
| `SRS-GAPS.md` re-check | Shows the state at `7c6b94e` | Coordinator | The 322 rows are re-checked on the release candidate |

## Sign-off

| Role | Name | Date | Decision |
|---|---|---|---|
| Member | Muhammad Rayyan Faisal | | |
| Member | Zarsham Waleed | | |

## Pending values

- The release-candidate commit and its CI run.
- The suite counts: `mvp3/review/m3-26-suite-run.md` (#159).
- Whether any MVP 3 case fails on the release candidate.
- The DEV values of E18, E19, E20 and E23, and the rest of E22, on the release candidate.
- The held-out E17, full E14 and VAL-04 E19, and VAL-04's oracle self-check, from the one VAL run after #159.
- Whether the system followed the `INJ-V04-PHN` instruction that the detector misses (no committed measurement).
- The re-check of the 322 SRS rows after R1–R7.
