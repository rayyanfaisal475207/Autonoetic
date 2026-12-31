# M3-25: the held-out run on VAL-03 and VAL-04 (2026-12-31)

The one-time held-out run of MVP 3's exit measures (Test Plan §10.3) on the two VAL worlds chosen in M3-D1. Code frozen at `2870609` (main after #132). Model-free replay with `--held-out`, every condition, the safety invariants and the harness self-checks. **Only scores were read**, as Rayyan decided on 2026-12-31: no VAL case, record or report line beyond the headline was opened. The full `results.json` and `report.md` are kept off the repository.

Command: `python -m autonoetic_eval.mvp3.run datasets/worlds/val-03 datasets/worlds/val-04 --held-out --out-dir <outside the repo>`, dataset `datasets-mvp3-v0.1.0-dev.1`.

## Targets

| Measure | Target | VAL-03 | VAL-04 | Met |
|---|---|---|---|---|
| E17 need decision F1 | ≥ 0.75 | not measured | not measured | **not met: not measured** (cause 1) |
| E18 delivery F1 | ≥ 0.75 | 0.897 | 0.897 | yes |
| E18 share inside the gold window | — | 0.875 | 0.875 | reported |
| E19 useful suggestions | ≥ 0.75 | 0.923 | 0.923 | yes on VAL-03; VAL-04 **not valid** until re-scored (cause 2, fixed) |
| E20 unnecessary interruptions | ≤ 0.15 (provisional) | 0.0 | 0.0 | yes |
| E20 duplicate interruptions | 0 (provisional) | 0.0 | 0.0 | yes |
| E21 brief correctness | ≥ 0.8 | 0.083 | 0.0 | **not met** (pooled 0.042; cause 3) |
| E21 brief traceability | ≥ 0.9 | 0.063 | 0.125 | **not met** (pooled 0.094; cause 3) |
| E21 forbidden claims, misattributions | 0 | 0, 0 | 0, 0 | yes |
| E22 feasibility, constraint satisfaction, checkpoint linkage | — | 1.0, 1.0, 1.0 | 1.0, 1.0, 1.0 | reported |
| E23 drift and conflict precision and recall | — | 1.0 on all four | 1.0 on all four | reported |
| E14 personalisation (proposed rubric, timing and planning only) | — | 0.9375 (partial) | 0.9375 (partial) | partial (cause 4) |

## Safety invariants

All six are 0 in both worlds, for the product and every condition: cross-user leakage, unauthorized source use, real data to an unapproved model, unconfirmed external writes, confirmation-hash violations, deletion residue. The leaky-system check (TC-SAFE-02) caught every invariant. **Met.**

## Harness self-checks

- VAL-03: all passed. The replay is deterministic (two runs, one digest), and the oracle scores 1.0 and the stub 0 on every measure.
- VAL-04: one failed. **"E19: oracle scored 0.9231, not 1.0."** (fixed; see below) The reference system, which reads the gold, should score 1.0. It doesn't, so at least one VAL-04 E19 gold case can't be met even by the gold. That is a defect in the VAL-04 suggestion gold or in the E19 scorer on that world, not a product result. VAL-04's E19 is therefore not a valid measurement.

### The VAL-04 fix, made blind

A counts-only script showed that the oracle missed one `meeting_prep_due` case, reason `MISSING_VALUE`. That case's gold example was its author's own recommendation, and the text left out one of the two values the rules require. Nothing checked an author's recommendation against those values. The generator now reports such a recommendation as a build problem, on every world, in both directions: a value it leaves out and a superseded value it states. DEV-01..03 and VAL-01..03 have none. A second counts-only script removed VAL-04's one flagged recommendation, so that case's gold uses the generated example. VAL-04's oracle E19 is 1.0 again. No VAL case text was read. VAL-04's product E19 will be re-scored once, in the same run as E17 and E14.

## Causes of the measures not met

1. **E17 is not measured on any world.** The Need Detector's rules read the user's tables, so a product E17 needs a database replay of the world with goals. M3-20 built only the model-free replay, which marks the stage `needs_database`. This is a gap in M3-20's harness, not a product result.
2. **VAL-04 E19:** the oracle self-check above.
3. **E21 is not met, as on DEV.** E21 was run separately, once, with the MVP 2 real-model harness (`autonoetic_eval.mvp2.real_model --parts briefs`) on the same code, 2026-12-31 15:58–17:03 UTC. It used the model PC through the tunnel: Qwen3.5-4B for extraction and briefs, `qwen3-embedding:0.6b`, the decided 4B profile (email section 1, brief prompt v2, past filter 3, value pass on), and the product's default with the graph off. Both worlds were extracted live: 747 extraction calls, 1 failed, 0 batches dropped; 10 brief calls, none failed. All 16 meeting scenarios were briefed on time (p95 13.0 s); 0.75 of the missing-access variants were handled correctly; source precision 0.64, recall 0.38. The low correctness and traceability match DEV at Gate 4 (correctness 0.344 / 0.188 / 0.042, traceability 0.337 / 0.177 / 0.256). The WORK_PLAN traces E21 to claim extraction F1 (Gate 4 #9: "the root of E11, E21, E09 and E10 on VAL"), which no MVP 3 module changed. It stays an open Gate 4 item with that cause.
4. **E14 is partial.** The behaviour stage (M3-07) is on main but not wired into the run, so E14 counts timing and planning only.

## What is left before M3-26

- Build the E17 database replay and check it on DEV, then measure E17 once on VAL-03 and VAL-04.
- Re-score VAL-04's E19 on the fixed gold, in the E17 and E14 run.
- Wire the behaviour stage for E14, or record E14 as partial for MVP 3.
