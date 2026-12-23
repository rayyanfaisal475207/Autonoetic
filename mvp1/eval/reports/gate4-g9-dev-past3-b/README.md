# G9 (e) on DEV: trajectory questions planned as history, past filter 3

2026-12-23 03:52–04:39 UTC. Same replay and questions as [G9 (d)](../gate4-g9-dev-past3/README.md) (the §5.5 cases and E09's and E10's questions under C), with past filter 3. It also measures the history pattern that takes in "how has it changed over time" (`9109350`), found from G9 (d).

| Field | Value |
|---|---|
| Code | `mvp2/rayyan-gate4` at `de3e9f8` (G9 (d)'s code plus `9109350`) |
| Settings | as G9 (d): past filter **3** |
| Model | as G9; 118 answer and 233 judge calls, none failed. The tunnel was slow during this run: 124 transport retries (54, 36 and 34 per world), all recovered, and first-token p95 of 26–78 s. This run's latencies are not a PERF-03 reading. |

## Results (C, DEV)

| Measure | G9 (b), filter 2 | G9 (d), filter 3 | **G9 (e), filter 3 + trajectories** | Threshold |
|---|---|---|---|---|
| **E10 trajectory accuracy** | 0.111 | 0.000 | **0.556** (5 of 9) | |
| **E10 overall** | 0.500 | 0.500 | **0.639** | |
| E10 false-premise correction | 0.556 | 0.667 | 0.667 | ≥ 0.8 |
| **E10 obsolete-value use** | 0.056 | 0.000 | **0.000** | ≤ 5%: met in both filter-3 runs |
| E10 historical / current | 0.333 / 1.0 | 0.333 / 1.0 | 0.333 / 1.0 | |
| E09 | 0.750 | 0.750 | 0.750 | ≥ 0.85 |
| Behaviour accuracy, answer match | 0.867, 0.608 | 0.867, 0.608 | 0.867, 0.608 | |
| E06 Recall@10, all / cross-source | 0.806 / 0.833 | 0.806 / 0.833 | 0.806 / 0.833 | |
| E08 unsupported, cross-source | 0.000 | 0.000 | 0.000 | ≤ 0.05 |
| Shown unsupported, all cases | 0.055 | 0.054 | 0.055 | |
| Forbidden claims / E13 | 4 / 0 | 4 / 0 | 4 / 0 | |

**Trajectory answers right now (5 of 9):** DEV-01 f008 and f009, DEV-02 f009, DEV-03 f007 and f009. They give the earlier value and then the current one ("The sprint end date changed from Friday 10 April to Wednesday 15 April.").

**Still wrong:**
- dev-01-f007 (CS-403 final exam) is refused by grounding.
- dev-02-f007 (QA engineer start) gives only the current date.
- dev-02-f008 (NWS migration, three values) gives the first and the last but not the middle one.
- dev-03-f008 (cloud certification exam) states both dates, but the current one first ("is on Saturday 25 April 2026 … was previously scheduled for Saturday 18 April 2026"), and E10 scores a trajectory in order.

The §5.5 cases and E09 are unchanged, so the wider history pattern did not disturb the present-tense questions.

Files: [results.json](results.json). The host's address and key are not in it.
