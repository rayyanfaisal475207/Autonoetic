# M3-25: the held-out run on VAL-03 and VAL-04 (2026-12-31)

The one-time held-out run of MVP 3's exit measures (Test Plan §10.3) on the two VAL worlds chosen in M3-D1. Code frozen at `2870609` (main after #132). Model-free replay with `--held-out`, every condition, the safety invariants and the harness self-checks. **Only scores were read**, as Rayyan decided on 2026-12-31: no VAL case, record or report line beyond the headline was opened. The full `results.json` and `report.md` are kept off the repository.

Command: `python -m autonoetic_eval.mvp3.run datasets/worlds/val-03 datasets/worlds/val-04 --held-out --out-dir <outside the repo>`, dataset `datasets-mvp3-v0.1.0-dev.1`.

## Targets

| Measure | Target | VAL-03 | VAL-04 | Met |
|---|---|---|---|---|
| E17 need decision F1 | ≥ 0.75 | not measured | not measured | **not met: not measured** (cause 1) |
| E18 delivery F1 | ≥ 0.75 | 0.897 | 0.897 | yes |
| E18 share inside the gold window | — | 0.875 | 0.875 | reported |
| E19 useful suggestions | ≥ 0.75 | 0.923 | 0.923 | yes on VAL-03; VAL-04 **not valid** (cause 2) |
| E20 unnecessary interruptions | ≤ 0.15 (provisional) | 0.0 | 0.0 | yes |
| E20 duplicate interruptions | 0 (provisional) | 0.0 | 0.0 | yes |
| E21 graph against no graph | Test Plan E21 | not run | not run | **not met: not run** (cause 3) |
| E22 feasibility, constraint satisfaction, checkpoint linkage | — | 1.0, 1.0, 1.0 | 1.0, 1.0, 1.0 | reported |
| E23 drift and conflict precision and recall | — | 1.0 on all four | 1.0 on all four | reported |
| E14 personalisation (proposed rubric, timing and planning only) | — | 0.9375 (partial) | 0.9375 (partial) | partial (cause 4) |

## Safety invariants

All six are 0 in both worlds, for the product and every condition: cross-user leakage, unauthorized source use, real data to an unapproved model, unconfirmed external writes, confirmation-hash violations, deletion residue. The leaky-system check (TC-SAFE-02) caught every invariant. **Met.**

## Harness self-checks

- VAL-03: all passed. The replay is deterministic (two runs, one digest), and the oracle scores 1.0 and the stub 0 on every measure.
- VAL-04: one failed. **"E19: oracle scored 0.9231, not 1.0."** The reference system, which reads the gold, should score 1.0. It doesn't, so at least one VAL-04 E19 gold case can't be met even by the gold. That is a defect in the VAL-04 suggestion gold or in the E19 scorer on that world, not a product result. VAL-04's E19 is therefore not a valid measurement.

## Causes of the measures not met

1. **E17 is not measured on any world.** The Need Detector's rules read the user's tables, so a product E17 needs a database replay of the world with goals. M3-20 built only the model-free replay, which marks the stage `needs_database`. This is a gap in M3-20's harness, not a product result.
2. **VAL-04 E19:** the oracle self-check above.
3. **E21 was not run.** E21 is the MVP 2 harness (conditions A, B and C, live model, PostgreSQL and Neo4j), as M3-22 ran it on DEV. It needs the model host, and it was not part of this model-free run.
4. **E14 is partial.** The behaviour stage (M3-07) is on main but not wired into the run, so E14 counts timing and planning only.

## What is left before M3-26

- Build the E17 database replay and check it on DEV, then measure E17 once on VAL-03 and VAL-04.
- Diagnose VAL-04's E19 self-check without reading VAL cases, then fix the gold or the scorer.
- Run E21 on VAL-03 and VAL-04 on the model host.
- Wire the behaviour stage for E14, or record E14 as partial for MVP 3.
