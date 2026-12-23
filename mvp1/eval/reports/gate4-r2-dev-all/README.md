# Round 2 on DEV: every part at once

2026-12-24. One DEV run of the world parts and the answer parts at `ac9d6b2` (round 2 on main: G11, G13, G14 and the history cues). The model runs through the tunnel; extraction drafts come from the cache, and the steps after the model are the current ones.

    python -m autonoetic_eval.mvp2.real_model <dev-01..03> --server <pg> --chroma-url <chroma> --cache-dir <cache> --parts e11,commitments,briefs,answers,graph --ask cases,forgetting,longitudinal --conditions C --out-dir eval/reports/gate4-r2-dev-all

The comparison runs are:

- the world parts against [G9](../gate4-g9-dev-final/README.md), and E21 also against [G5 (d)](../gate4-g5-dev-d/README.md);
- the answer parts against [G11](../gate4-g11-dev-corrections/README.md) and [G9 (k)](../gate4-g9-dev-judge-labels/README.md).

## World parts (DEV pooled)

| Measure | G9 | **Round 2** | Target |
|---|---|---|---|
| E11 conflict selection (system) | 0.263 (10 of 38) | **0.421** (16 of 38) | ≥ 0.9, not met |
| E11 detection P / R | 0.357 / 0.263 | **0.516 / 0.421** | ≥ 0.8 |
| E05 relation precision | 0.603 | **0.627** (recall 0.589) | ≥ 0.8, not met |
| Commitment F1 | 0.753 | 0.753 | ≥ 0.75, met |
| E21 correctness | 0.317 (G5 (d) 0.327) | **0.344** | ≥ 0.8, not met |
| E21 traceability | 0.212 (G5 (d) 0.231) | 0.210 | ≥ 0.9, not met |
| E21 forbidden claims | 12 (G5 (d) 0) | **0** | 0, met |
| Brief latency p95 | 10.4 s | 10.3 s | |

**E11, case by case.** Six more conflicts are right, and none is newly wrong:

- **dev-02 x006, x007 and x013:** the project-status recency conflicts. The status qualifier rule (`fdc461e`) puts one project's statuses on one key.
- **dev-02 x010 and dev-01 x011:** user corrections. I have not traced which change moved them.

The 22 still wrong are the two kinds G2 found:

- a value stored under another subject, for example a go-live under the meeting whose notes state it, when those notes name no project;
- a second source's value never extracted.

Joining a date to a project the document never names would mean guessing between the user's projects, so it is not done.

## Answer parts (DEV pooled)

| Measure | G9 (k) | G11 | **Round 2** | Target |
|---|---|---|---|---|
| E10 | 0.694 | 0.750 | 0.667 | ≥ 0.8 |
| False premise / historical / trajectory | 0.778 / 0.444 / 0.556 | 0.778 / 0.556 / 0.667 | 0.778 / 0.444 / 0.556 | |
| E09 | 0.75 | 0.778 | 0.75 | ≥ 0.85 |
| Answer match | 0.627 | 0.588 | **0.647** | |
| Answered (of 63) | 50 | 47 | 48 | |
| Behaviour | 0.933 | 0.900 | 0.917 | |
| E08 shown unsupported | 0.048 | 0.039 | **0.023** | |
| Forbidden claims | 4 | 3 | **2** | 0 |
| Cross-source behaviour / E06 recall | 1.0 / 0.833 | 1.0 / 0.833 | 1.0 / 0.833 | E06 ≥ 0.85 |

**E10 against G11, case by case.** The losses are on DEV-02:

- **f004, BLP's status before its last change.** The statuses now form one fact, with two earlier versions (amber, then red), both noted only as "an earlier value". The 4B model could not tell which one "before it last changed" means. A note marking the version the current one replaced was tried in [round 2 (b)](../gate4-r2-dev-answers-b/README.md). It did not fix f004 and was not kept.
- **f005 and f008: generation spread.** The model drafted different claims from evidence of the same kind, and one claim of each was judged not entailed. The rules changed since G11 do not run on history questions.

Files: [results.json](results.json). The host's address and key are not in it.
