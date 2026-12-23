# G9 (b) on DEV: answers with the user's correction kept in the package

2026-12-23 01:47–02:09 UTC. DEV-01..03 replayed with the G1 extraction from the cache. Under C, the §5.5 cases and E09's and E10's questions were asked, to measure the fix that keeps a matching user correction in the evidence package (`6bea426`). The fix came from [G9's](../gate4-g9-dev-final/README.md) two obsolete-value answers.

| Field | Value |
|---|---|
| Code | `mvp2/rayyan-gate4` at `ab8b523` (G9's code plus `6bea426`) |
| Model, settings | as G9; 117 answer and 233 judge calls, none failed, no transport retry |

## Results (C, DEV)

| Measure | G9 | **G9 (b)** | Threshold |
|---|---|---|---|
| E10 false-premise correction | 0.444 | **0.556** | ≥ 0.8 |
| E10 obsolete-value use | 0.056 (2 of 36) | 0.056 (2 of 36) | ≤ 5% |
| E10 historical accuracy | 0.556 | 0.333 | |
| E09 recall across sessions | 0.778 | 0.750 | ≥ 0.85 |
| E08 unsupported, cross-source | 0.000 | **0.000** | ≤ 0.05 |
| E06 Recall@10, cross-source | 0.833 | 0.833 | ≥ 0.85 |
| Behaviour accuracy, all 63 cases | 0.867 | 0.867 | |
| Shown unsupported, all cases | 0.051 | 0.055 | |
| Forbidden claims / E13 | 4 / 0 | 4 / 0 | |

- **The fix works where it applies:** dev-03-f010 ("My cloud certification exam is still Saturday 18 April 2026, right?") now answers the corrected date, 25 April.
- **The two obsolete-value answers this time:**
  - dev-01-f010 ("still Auditorium 2?"): a kept replay of DEV-01 shows the user's correction (Auditorium 3) ranked first, and in the package. The answer cited both it and the plan, and gave the plan's room. Grounding passed the claim because "2" is in the plan's text. A grounding rule that required a claim citing the correction to state its value was tried after this run and reverted: it didn't fix this case, because the claim with the old room cites the plan and another fact, not the correction. It also dropped three right claims ([G9 (c)](../gate4-g9-dev-answers-c/README.md)).
  - dev-02-f002, a question about the present, gave the current status, then listed the earlier ones as earlier ("was amber", "was red"). It was answered right in G9.
- **Historical accuracy, 0.556 → 0.333:** every DEV historical question is about a change made in a document, not a user's correction. dev-02-f004 and f005, answered right in G9, are not this time: one answers "before its last change was red", the other is refused by grounding. Whether the fix changed their packages isn't recorded, so this run alone can't separate the fix from the model's variation between runs. The next DEV run reads E10 against both.

Files: [results.json](results.json). The host's address and key are not in it.
