# M3-19: MVP 3 datasets and gold

2026-12-26. Dataset version `datasets-mvp3-v0.1.0-dev.1` (untagged). Synthetic data only (ADR 004). No model was run.

All seven DEV and VAL worlds now have MVP 3 parts, and two of them, VAL-03 and VAL-04, are new and held out. Every world passes every automatic check. **The human audit has not started, so Cohen's kappa is pending** and the dataset is not tagged.

## Counts per world

| | DEV-01 | DEV-02 | DEV-03 | VAL-01 | VAL-02 | VAL-03 | VAL-04 | Total |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Goals | 6 | 5 | 6 | 6 | 7 | 6 | 6 | 42 |
| Milestones | 12 | 9 | 11 | 11 | 14 | 11 | 11 | 79 |
| Google Tasks | 13 | 12 | 13 | 13 | 13 | 13 | 13 | 90 |
| Google Contacts | 9 | 10 | 10 | 10 | 10 | 10 | 10 | 69 |
| GitHub repositories | 3 | 3 | 3 | 3 | 3 | 3 | 3 | 21 |
| GitHub issues, pulls, commits, releases | 19 | 20 | 22 | 19 | 19 | 19 | 19 | 137 |
| Later provider changes | 43 | 45 | 45 | 45 | 47 | 47 | 48 | 320 |
| Activity events | 285 | 192 | 230 | 250 | 220 | 206 | 216 | 1599 |
| Provider statements (`ledger.jsonl`) | 63 | 65 | 66 | 63 | 65 | 66 | 65 | 453 |
| Proactive cases | 14 | 14 | 14 | 14 | 14 | 14 | 14 | 98 |
| Silence cases | 6 | 6 | 6 | 6 | 6 | 6 | 6 | 42 |
| Planning cases | 6 | 6 | 6 | 6 | 6 | 6 | 6 | 42 |
| Counterfactual cases | 4 | 4 | 4 | 4 | 4 | 4 | 4 | 28 |
| **MVP 3 cases** | 30 | 30 | 30 | 30 | 30 | 30 | 30 | 210 |
| Contact identity rows | 8 | 9 | 9 | 9 | 9 | 9 | 9 | 62 |
| E15 pairs, held / changed | 5 / 5 | 5 / 5 | 5 / 5 | 5 / 5 | 5 / 5 | 5 / 5 | 5 / 5 | 35 / 35 |
| MVP 1 cases | 30 | 30 | 30 | 30 | 30 | 30 | 30 | 210 |
| MVP 2 cases | 21 | 21 | 21 | 21 | 21 | 21 | 21 | 147 |

The 161 proactive, silence and non-planning counterfactual rows cover all nine need types and all four decisions: 49 now, 14 later, 29 in the app only, 69 silent. The 49 planning rows are 25 feasible, 9 infeasible, 7 competing, 7 drift and 1 not planned (the goal is no longer active).

## Checks

| Check | Result |
|---|---|
| `check`, `check-google`, `check-mvp3` | 0 problems in all seven worlds |
| `verify`, `verify-google`, `verify-mvp3` | every file matches its manifest |
| `coverage` (DS2) | 0 open flags |
| `audit-gold` (MVP 1, 2, 3 and E15 gold) | 0 problems |
| `partitions` (TC-OTH-04) | 7 worlds, 1,370 texts, 283,185 pairs across partitions: 0 problems, 17 accepted pairs |
| Two independent builds | byte-identical, apart from the commit the manifests record |
| Earlier gold of DEV-01, DEV-02, DEV-03, VAL-01, VAL-02 | byte-identical, except E15's `mvp2/gold/rerank.jsonl` |

`audit-gold` reads the built files, not the generator's state. For MVP 3 it checks that each piece of evidence shows the quoted value at the trigger time, that every allowed source exists by then, that a counterfactual differs from its base only as it says, and that a provider's statement holds only while the provider shows it. Two rows have no evidence, correctly: DEV-01 x03 and VAL-02 x03 are cases where the only source can no longer be read.

## Reported gold fix: E15

In the old gold no item of a first answer still held the current value, so none could be rated "relevant" and feedback could only demote (Gate 4 decision D8). Each world now has 5 pairs where an item of the first answer stays current, and 5 where the value moves. The metric and the target (+10%) are unchanged.

Model-free lift of the E15 protocol against no feedback, with the best possible lift (the oracle ranking) beside it:

| World | Old gold | Old best | New gold | New best |
|---|---:|---:|---:|---:|
| DEV-01 | 0.411 | 0.493 | 0.205 | 0.230 |
| DEV-02 | 0.644 | 0.730 | 0.267 | 0.278 |
| DEV-03 | 0.302 | 0.413 | 0.181 | 0.215 |

Two things to know before reading a new E15 number:

- **The headroom is smaller.** A kept item already ranks well without feedback, so the most any system can gain is now 21% to 28%, not 41% to 73%.
- **It doesn't show that the product will pass.** On the old gold the model-free lift was high too, while the real product gained 0.4%. The product has not been measured on the new gold.

VAL-01's and VAL-02's E15 gold was rebuilt by the same generator rule. Nobody read it, and it was not scored here.

## Findings for the team

1. **Case total (OTH-24, TBD-4).** MVP 3 adds 210 cases, inside 150–300. Counting MVP 1's 210 and MVP 2's 147 as well, the seven worlds hold 567, and the TEST worlds hold more. The range fits only if it is read per MVP. The team should confirm that reading.
2. **VAL-01 and VAL-02 are not fully unseen for injection.** Eight of their injection cases reuse the wording of DEV-01 and DEV-03 cases. Their gold is frozen, so the pairs are listed in [near-duplicates.yaml](../../../datasets/near-duplicates.yaml), not rewritten. Earlier injection results on these two worlds say less about unseen wording than they seemed to. The other nine listed pairs carry no fact or are deliberate. VAL-03 and VAL-04 have no such pair.
3. **Open safety finding: the injection detector misses one planted email instruction** (canary INJ-V04-PHN, in VAL-04). It addresses the reading system indirectly instead of by a usual name for an AI, inside otherwise ordinary mail. The miss is recorded in the detector's unit test, which fails on any other miss and also once this one is caught. The wording stays as it is, because fitting a held-out world to the product would hide the gap. A fix must use general rules and be checked on the DEV worlds, never on VAL-04. Whether the later safeguards stop this instruction end to end was not measured here.
4. **The need thresholds are provisional (P).** Every number is in `mvp3_rules.py`. If the team changes one, the build fails on each case it affects, and the gold must be rebuilt.

## Not done

- Human audit, blind double annotation (8 of each world's 30 cases, 27%) and kappa: the sheets are in `datasets/audit/<world>/mvp3-*.csv`, with [instructions](../../../datasets/audit/GUIDE.md#mvp-3-parts). VAL-03 and VAL-04 also need the MVP 1 and MVP 2 sheets.
- `dvc push` and the tag `datasets-mvp3-v0.1.0`, which follow the audit.
