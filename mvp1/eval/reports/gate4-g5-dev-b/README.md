# G5 (b) on DEV: project state states the project's other facts

2026-12-22 23:26–23:43 UTC. As [G2 (c)](../gate4-g2g5-dev-v2/README.md): the G1 extraction from the cache (no misses), and "Prepare me" on each base meeting scenario with `brief` v2 live through the tunnel (25 brief calls, none failed, no transport retry). The evaluation database logged every statement slower than 3 s, and lock waits.

| Field | Value |
|---|---|
| Code | `mvp2/rayyan-gate4` at `59c15c0`: G2 (c)'s code plus the document-wide project count (`8ead589`) and project state's other current facts (`59c15c0`) |
| Not in this run | the faster event-date query (`0540549`, built from this run's log) |
| Model, settings | as G2 (c) |

## Result

| World | Correctness: G2 (c) → now | Traceability: G2 (c) → now | Change recall | Forbidden claims | Brief p95 (s) |
|---|---|---|---|---|---|
| DEV-01 | 0.229 → **0.313** | 0.339 → 0.284 | 0.500 | 6 | 11.1 |
| DEV-02 | 0.148 → 0.148 | 0.277 → 0.267 | 0.000 | 3 | 9.8 |
| DEV-03 | 0.292 → **0.521** | 0.235 → 0.143 | 1.000 | 3 | 76.4 |
| **Pooled** | 0.223 → **0.327** | 0.284 → 0.231 | 0.500 | 12 | **29.9** (p50 8.6, max 76.4) |

E21 targets (correctness ≥ 0.8, traceability ≥ 0.9, change recall ≥ 0.8, contradiction recall ≥ 0.8, forbidden claims 0): **not met**. Contradiction recall 0, misattributions 0, missing access 0.833, on time 1.0. E11 0.263 and commitment F1 0.637: the same as G2 (c) except DEV-02's `x010`. That conflict's second value comes from the calendar, and whether it is seen depends on when the replay's calendar sync lands. It has flipped between runs on the same cache since G2 (a), so it is run-to-run noise, not a rule.

- **Correctness** rose by the facts project state now states (DEV-03: five required facts newly found, none lost: two instructors, a room, a project theme and a sponsor). DEV-02 gains nothing: its required facts are under other subjects or not stored ([G2 (c)](../gate4-g2g5-dev-v2/README.md)).
- **Traceability fell.** Project state is one brief item with one citation list. It now cites more of the project's facts, and a citation list counts as traced only if every source it cites is one of the scenario's gold sources. This trades 0.05 traceability for 0.10 correctness. Neither target is near.
- **Brief latency.** The database log named the cause of the slow briefs: R8's query for the dates of events in the project's documents (added in G5) took **70.1 s and 19.0 s** for two DEV-03 briefs. There were no lock waits. G2 (c)'s 339 s DEV-02 brief was most likely the same query. `0540549` collects the project's source items once and checks only their facts; the next DEV run measures it.
- **What still holds E21 down:** 26 of the 70 required facts are stored under another subject and 10 not at all (extraction). Four DEV-01 FYP meetings resolve to no project, because the FYP's schedule names no project entity in the model's output. Contradiction recall is 0 because the conflicts these briefs need are the E11 misses.

Files: [results.json](results.json). The host's address and key are not in it.
