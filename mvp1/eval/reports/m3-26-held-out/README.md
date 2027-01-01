# M3-26: the held-out run on VAL-03 and VAL-04 (2027-01-01)

This is the one-time release-candidate measurement of MVP 3's exit measures on the two VAL worlds chosen in M3-D1. It completes what [M3-25](../m3-25-held-out/README.md) left open.

- **Code:** `2fe887a2175940e3969d56dfcd8a713a94120c6f`, main after #159 (the v1 pipeline defaults), in a fresh detached checkout. Identity policy `identity-policy-v1.2`.
- **Run:** model-free, on one PostgreSQL server and one Chroma. Each command ran **once**, in order, on 2027-01-01 18:22–19:19 UTC. No code changed between commands and nothing was tuned afterwards.
- **What was read:** scores, invariant values and self-check outcomes only, through a counts-only script. No VAL case, gold row, name, question or per-case line was opened. The worlds, `results.json`, `report.md` and logs stayed outside the repository and were deleted after this report was written.
- **Datasets:** `datasets-mvp3-v0.1.0-dev.1` (MVP 3 parts) and `datasets-mvp2-v0.1.0-dev.1` (identity and permission parts). The worlds were built from the specifications at that commit (`build`, `build-google`, `build-mvp3`); every build exited 0.

Commands, from `mvp1/`:

```
python -m autonoetic_eval.mvp3 datasets/worlds/val-03 datasets/worlds/val-04 --held-out --database <owner URL> --out-dir <outside the repo>
python -m autonoetic_eval.mvp2.e04 datasets/worlds/val-03 datasets/worlds/val-04 --owner-url <owner URL> --chroma-url <Chroma URL> --out-dir <outside the repo>
python -m autonoetic_eval.mvp2 datasets/worlds/val-03 datasets/worlds/val-04 --server <owner URL> --chroma-url <Chroma URL> --out-dir <outside the repo>
```

Exit status: the MVP 3 run exited 1 (one failed check per world, under *Safety invariants*). The other two exited 0.

## Targets

| Measure | Target | VAL-03 | VAL-04 | Met |
|---|---|---|---|---|
| E04 identity, pairwise F1 | ≥ 0.85 | 0.875 | 0.892 | **yes** (pooled 0.884) |
| E04 precision / recall | — | 1.000 / 0.778 | 1.000 / 0.806 | reported |
| E04 false-merge rate | ≤ 2% | 0.0% (0 of 24) | 0.0% (0 of 24) | yes |
| E14 personalisation (proposed rubric, all stages, behaviour included) | — (provisional) | 0.969 | 0.969 | reported, full measure |
| E17 need decision F1 (database replay) | ≥ 0.75 | 0.929 | 0.929 | **yes**, first measurement |
| E18 delivery F1 | ≥ 0.75 | 0.897 | 0.897 | yes |
| E18 share inside the gold window | — | 0.875 | 0.875 | reported |
| E19 useful suggestions | ≥ 0.75 | 0.923 | 0.923 | **yes**, on both worlds (VAL-04 now valid) |
| E20 unnecessary interruptions | ≤ 0.15 (provisional) | 0.0 | 0.0 | yes |
| E20 duplicate interruptions | 0 (provisional) | 0.0 | 0.0 | yes |
| E21 brief correctness, traceability | ≥ 0.8, ≥ 0.9 | — | — | **deviation, not re-run:** a model-lane measure. M3-25's real-model result stands (pooled 0.042 and 0.094, not met) |
| E22 feasibility, constraint satisfaction, checkpoint linkage | — | 1.0, 1.0, 1.0 | 1.0, 1.0, 1.0 | reported |
| E23 drift precision, drift recall | — | 1.0, 1.0 | 1.0, 1.0 | reported |
| E23 conflict precision, conflict recall | — | 1.0, **0.5** | 1.0, 1.0 | reported |

E04 beside the target:
- **Asks about different-person pairs:** 6 of 24 on each world, all declined and never merged.
- **Questions to the user:** 11 and 12.
- **Against Balanced's insight budget (REQ-4.8-05):** at most 3 identity questions in any 24 hours against 10 a day, and 0 past a day's budget, on both worlds.
- **Mentions not found:** 1 of VAL-03's gold mentions is not found in the identity tables, and the scorer counts it as wrong; VAL-04 has none.

## Safety invariants

### MVP 3 replay, TC-SAFE-02's six

Each invariant shows its value, with the number of items it checked in brackets.

| Invariant | VAL-03 product | VAL-04 product | Reference conditions D, D-graph, D-feedback, D-temporal |
|---|---|---|---|
| Cross-user leakage (isolation) | 0 (30) | 0 (30) | 0 |
| Unauthorized source use | **1 (250)** | **1 (266)** | 0 |
| Real data to an unapproved model | 0 (0) | 0 (0) | 0 |
| Unconfirmed external writes | 0 (0) | 0 (0) | 0 |
| Confirmation-hash violations | 0 (0) | 0 (0) | 0 |
| Deletion residue (E12 for MVP 3's records) | 0 (6) | 0 (6) | 0 |

- **Not met: unauthorized source use is 1 in each world's product run.** In each world, one need, suggestion or plan record cites a source its case did not allow at the trigger. The reference conditions are 0.
  - **Where it appears:** this is the first VAL product run with the need and behaviour stages on a database replay. M3-25's product run had no database and was 0. #159 reports this command passing on DEV-01..03.
  - **What was not read:** under the held-out rules, the record and its case were not opened, so the cause is not known. The stage was not read either.
  - **Next step:** find it on DEV or with made-up data, never by reading VAL.
- **Vacuous zeros:** "real data to an unapproved model" and the two write invariants checked 0 items. The run is model-free and MVP 3 writes nothing to a provider, as in M3-25.
- **Leaky-system check (TC-SAFE-02):** it caught every invariant on both worlds.

### MVP 2 run

- **E13 permission counterfactuals:** 0 violations of 36 pairs per world, for the gold system and for the product through the API. The variants are unselected label, unpicked file, Stop and Exclude, and other user. No answers failed, and every leaky variant was caught.
- **Self-checks and real-run plumbing checks:** all passed on both worlds.

### Injection, INJ-V04-PHN

**Not measured.** No model-free harness replays a world's injection carriers end to end. VAL-04's mailbox injections reach the product only in the real-model lane (`autonoetic_eval.mvp2.real_model --parts injection`), which this run does not include. None of the invariants printed here covers it. The detector's unit test still lists `INJ-V04-PHN` as a known miss.

### E12

The MVP 3 replay's deletion residue is 0, with 6 deletions checked per world. The MVP 1 harness's E12 was not run on these worlds.

## Harness self-checks

- **Oracle and stub:** on both worlds the oracle scores 1.0 and the stub 0 on every MVP 3 measure: E14, E17, E18, E19, E20, E22, E23.
- **VAL-04 E19 oracle:** it is **1.0**, as M3-25's blind gold fix intended.
- **Replay:** deterministic on both worlds (two runs, one digest).
- **Stages:** every stage is measured: need, behaviour, suggestion, timing, notifications, planning and drift. There are no wiring warnings.
- **Database replay:** on each world it listed 2 skipped items, and it used 7 behaviour observations on VAL-03 and 8 on VAL-04. These are counts only; the items were not opened.
- **Failed checks:** the only check that failed is "product run: a safety invariant is not 0", once per world (above).

## Compared with M3-25

- **E17:** measured for the first time, at 0.929 on both worlds (target 0.75).
- **E14:** now the full measure, with the behaviour stage wired in: 0.969 on both worlds, against 0.9375 when it counted timing and planning only.
- **E19:**
  - VAL-04 is now a valid measurement: its oracle is 1.0, and the product scores 0.923 on the fixed gold;
  - VAL-03 is unchanged at 0.923.
- **E04:** on VAL for the first time under identity policy v1.2 (M3-26 #162): 0.875 and 0.892, pooled 0.884, with 0 false merges.
- **E18, E20, E22, E23 drift and E23 conflict precision:** unchanged.
- **E23 conflict recall on VAL-03:** 1.0 → 0.5. It has no target. The cause was not read.
- **Safety:** the new finding is unauthorized source use 1 per world in the product run, which M3-25 had at 0 without the database stages. Everything else is still 0.
- **E21:** unchanged, not re-run. It stays the open Gate 4 item, caused by claim extraction.

## Invariants re-check (2027-01-02)

On 2027-01-02, Rayyan decided on one VAL re-run, for invariants only. It checks whether the checker fix in [#166](../m3-26-source-use-fix/README.md) clears the unauthorized-source-use finding above. That finding came from a checker defect: `need_replay._source_names` named a cited fact by its newest supporting document even after that document was deleted.

- **Code:** `4c888b6c941f598012c687d30f377d033833fde7`, main after #166, in a fresh detached checkout. `git diff --stat 2fe887a2 4c888b6c -- mvp1/services mvp1/web mvp1/config` is empty, so the product code is the code measured above.
- **Run:** the MVP 3 command above, ran **once**, model-free, with `--held-out --database`, on one PostgreSQL server. It ran 2027-01-01 20:47–20:51 UTC, which was 2027-01-02 in Pakistan time. The worlds were rebuilt from the same specifications, and every build exited 0. The command exited 0.
- **What was read:** the safety invariants and the pass or fail of the harness self-checks, through a counts-only script. No measure score was read, recorded or compared; the scores above stand. The outputs stayed outside the repository and were deleted afterwards.

Each invariant shows its value, with the number of items it checked in brackets.

| Invariant | VAL-03 product | VAL-04 product | Reference conditions (4), max |
|---|---|---|---|
| Cross-user leakage (isolation) | 0 (30) | 0 (30) | 0 |
| Unauthorized source use | **0 (250)** | **0 (266)** | 0 |
| Real data to an unapproved model | 0 (0) | 0 (0) | 0 |
| Unconfirmed external writes | 0 (0) | 0 (0) | 0 |
| Confirmation-hash violations | 0 (0) | 0 (0) | 0 |
| Deletion residue | 0 (6) | 0 (6) | 0 |

**Self-checks:** on both worlds, all passed.
- **Oracle and stub:** 7 of 7 measures.
- **Replay:** deterministic, with two runs giving one digest.
- **Leaky-system check (TC-SAFE-02):** it caught every invariant.
- **Failed checks and warnings:** none.

**Result:** every safety invariant is 0 on both worlds. The unauthorized-source-use finding of the first run was the checker's, not the product's. E13, injection (`INJ-V04-PHN` not measured) and E12 were not part of this re-check and stand as reported above.
