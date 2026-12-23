# G9 (g) on DEV: a changed fact with both versions found needs no judge (reverted)

2026-12-23. Same replay, questions and settings as [G9 (f)](../gate4-g9-dev-history-rule/README.md) (C, past filter 3, Qwen3.5-4B), with one change (`abf5b5d`, reverted by `ca9b988`): a question about the present whose package holds both the current and a superseded version of one fact (same `fact_id`) sharing at least two of its words is sufficient by rule, and the judge is not asked.

**Why it was tried:** three E10 false-premise questions miss in every G9 run. Two were refused as `judge_insufficient` (dev-02-f011, dev-03-f011), and a replay of DEV-03's end-of-world database showed the coursework's current deadline stored as a fact.

| Field | Value |
|---|---|
| Code | `mvp2/rayyan-gate4` at `abf5b5d` |
| Model | 119 answer and 227 judge calls, none failed; 126 transport retries, all recovered. Latencies are not a PERF-03 reading. |

## Results (C, DEV)

| Measure | G9 (f) | G9 (g) | Threshold |
|---|---|---|---|
| E10 false-premise correction | 0.556 | 0.667 | ≥ 0.8 |
| E10 obsolete-value use | 0.028 | 0.000 | ≤ 5% |
| E10 overall | 0.667 | 0.694 | |
| E09 | 0.750 | 0.750 | ≥ 0.85 |
| Behaviour accuracy | 0.867 | 0.883 | |
| Shown unsupported, all cases | 0.055 | 0.040 | |
| E06 cross-source, E08 cross-source | 0.833, 0.000 | 0.833, 0.000 | |

**None of the differences comes from the rule:**

- **The two questions it was for are still refused by the judge.** When dev-03-f011 was asked, its package held 10 chunks and no fact version. The fact in the end-of-world replay was stored later, so the rule had nothing to read. dev-02-f011's package has two fact versions, but not a current and a superseded version of one fact.
- **False-premise 0.556 → 0.667 and obsolete use 0.028 → 0:** both are dev-01-f010 ("still Auditorium 2?"). It is right again here, as in G9 (d) and (e), and wrong in (b), (c) and (f), with the user's correction in its package each time.
- **Behaviour and shown unsupported:** two questions moved from a grounding refusal to an answer (dev-02-f012, dev-03-c120). The rule only skips the judge, and both had passed it before. dev-02-f012 now answers with the premise's time (18:40, gold 19:55).

The rule is reverted (`ca9b988`): it changed no answer. **What is left on false-premise** is not the sufficiency rules:

| Question | What happens |
|---|---|
| dev-03-f011 | No fact at question time; the chunks hold the answer and the judge refuses them |
| dev-02-f011 | Facts that are not two versions of one fact |
| dev-02-f012 | Answered from the premise, or refused by grounding |
| dev-01-f010 | Flips from run to run with the correction in the package |

Files: [results.json](results.json). The host's address and key are not in it.
