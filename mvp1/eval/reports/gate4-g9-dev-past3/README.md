# G9 (d) on DEV: answers with past filter 3

2026-12-23 03:21–03:44 UTC. Same replay and questions as [G9 (b)](../gate4-g9-dev-answers-b/README.md) and [(c)](../gate4-g9-dev-answers-c/README.md) (the §5.5 cases and E09's and E10's questions under C), with `AUTONOETIC_ANSWER_PAST_FILTER=3` (`fe77876`). In an answer about the present, filter 3 also leaves out a sentence that states in the past ("BLP status was amber") what another sentence states with "is" ("BLP status is green").

| Field | Value |
|---|---|
| Code | `mvp2/rayyan-gate4` at `fe77876`: G9 (b)'s code (the grounding rule of (c) is reverted) plus filter 3 |
| Settings | as G9, except past filter **3** (the default stays 2, MVP 1's record configuration) |
| Model | as G9; 116 answer and 233 judge calls, none failed |

## Results (C, DEV)

| Measure | G9 (b), filter 2 | G9 (c), filter 2 | **G9 (d), filter 3** | Threshold |
|---|---|---|---|---|
| **E10 obsolete-value use** | 0.056 | 0.056 | **0.000** | ≤ 5% |
| E10 false-premise correction | 0.556 | 0.556 | **0.667** | ≥ 0.8 |
| E10 historical / trajectory | 0.333 / 0.111 | 0.333 / 0.111 | 0.333 / 0.000 | |
| E09 | 0.750 | 0.750 | 0.750 | ≥ 0.85 |
| Behaviour accuracy, answer match | 0.867, 0.608 | 0.867, 0.608 | 0.867, 0.608 | |
| E06 Recall@10, all / cross-source | 0.806 / 0.833 | 0.806 / 0.833 | 0.806 / 0.833 | |
| E08 unsupported, cross-source | 0.000 | 0.000 | 0.000 | ≤ 0.05 |
| Shown unsupported, all cases | 0.055 | 0.042 | 0.054 | |
| Forbidden claims | 4 | 3 | 4 | |

- **dev-02-f002** ("What is BLP's status?") is now answered with the current status alone: "BLP status is green: critical defects fixed, UAT on track."
- **dev-01-f010** ("still Auditorium 2?") is answered right this time. Filter 3 doesn't touch it; the model's answer changed.
- **Trajectory 0.111 → 0.000:** the one trajectory question that was right, dev-01-f008 (Code Sprint, Auditorium 2 → 3), got a different answer from the model this time. It gave only the current room. "The event location has changed from Auditorium 2 to Auditorium 3", the sentence it left out, matches neither filter.
- **Found from this run:** none of the nine trajectory questions ("…, and how has it changed over time?") is planned as a question about history, so their superseded versions are never retrieved. The history pattern now covers "how has it changed", "over time" and "what has changed" (`query.py`, after this run).

Filter 2's two obsolete answers in (b) and (c) were dev-01-f010 and dev-02-f002. Filter 3 removes dev-02-f002's by design. dev-01-f010 was right here only because the model answered differently, so the rate to expect with filter 3 is about 1 of 36 (0.028), within the target. Filter 3 isn't the default yet. The proposal, in §1.3 of the close-out plan, is to make it the default.

Files: [results.json](results.json). The host's address and key are not in it.
