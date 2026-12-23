# G5 (d) on DEV: E21 with a fact's net change in the brief

2026-12-23. The same run as [G5 (c)](../gate4-g5-dev-c/README.md) (DEV-01..03, the extraction from the cache, "Prepare me" on each base meeting scenario, `brief` v2 live through the tunnel). One product change is added: `36fe7f3`. A fact changed more than once since the last meeting is now one change, from the value before the first change to the value after the last. Before, the brief listed each step, so it stated a value the fact had since left.

| Field | Value |
|---|---|
| Code | `mvp2/rayyan-gate4` at `36fe7f3` |
| Model | Qwen3.5-4B; 25 brief calls, none failed, no transport retries |

## Results

| E21 (24 scenarios) | G9 DEV | G5 (c) | **This run** | Target |
|---|---|---|---|---|
| Forbidden claims | 12 | 1 | **0** (0, 0, 0 by world) | 0 (**met** on DEV) |
| Misattributions | 0 | 0 | 0 | 0 (met) |
| Contextual correctness | 0.317 | 0.327 | 0.327 | ≥ 0.8 |
| Traceability | 0.212 | 0.231 | 0.231 | ≥ 0.9 |
| Change recall | 0.5 | 0.5 | 0.5 | |
| Source precision | 0.352 | 0.363 | 0.364 | |

DEV-01 m08 now shows the midterm time once, as its net change, and no longer states 20 April. Nothing else moved: no scenario lost a change it had found, so change recall stays 0.5.

**What is left on E21:** correctness and traceability, as in G9. These are the commitments (F1 0.141) and the project's other current facts.

Files: [results.json](results.json). The host's address and key are not in it.
