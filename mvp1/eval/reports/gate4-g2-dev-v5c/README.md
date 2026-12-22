# G2 (v5, c) on DEV: prompt v5's extraction with every world-state rule

2026-12-22 22:25–22:37 UTC. [G3](../gate4-g3-dev-v5/README.md)'s prompt v5 extraction replayed **from the cache** (223 + 235 + 253 hits, no misses: the calls that had failed in G3 had been retried and cached). Nothing was sent to the model host.

| Field | Value |
|---|---|
| Code | `mvp2/rayyan-gate4` at `b384dea`: G3's code plus one fact per event date (`13433b7`), course-code anchoring (`b384dea`), the intention filter (`89a6d4e`) and G8 (`4e283b2`) |
| Not in this run | the document-wide project count (`8ead589`) |
| Settings | as G3 (`AUTONOETIC_EXTRACTION_PROMPT_VERSION=5`) |

## Result

| World | E11 selection | Detection P / R | Commitment F1 (P, R) |
|---|---|---|---|
| DEV-01 | 0.167 | 0.333 / 0.167 | 0.478 (0.485, 0.471) |
| DEV-02 | 0.143 | 0.167 / 0.143 | 0.484 (0.455, 0.517) |
| DEV-03 | 0.250 | 0.400 / 0.333 | 0.761 (0.745, 0.778) |
| **DEV** | **0.184** (7 of 38) | 0.286 / 0.211 | **0.597** (0.584, 0.611; 113 stored) |

The same as G3, except DEV-02's commitments: the intention filter removed one stored item. The two world-state rules found nothing to join in v5's output. The midterm's dates were already one fact (v5 keys them as "CS-401 | event_time | midterm"), and what keeps its conflicts apart is the values v5 did not extract (see G3).

Files: [results.json](results.json). The host's address and key are not in it.
