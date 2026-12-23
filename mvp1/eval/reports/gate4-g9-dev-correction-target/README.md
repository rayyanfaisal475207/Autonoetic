# G9 (h) on DEV: a replayed correction goes to the fact showing the value

2026-12-23. Same replay, questions and settings as [G9 (g)](../gate4-g9-dev-changed-rule/README.md) (C, past filter 3, Qwen3.5-4B), with one change to the **eval's replay**, not the product (`5190351`).

**What was wrong:** DEV-02's itinerary line "Flight to London | Thursday 26 March 2026, 18:40 | Edinburgh Airport" gives two stored facts with the same evidence, the flight's time and its place. Both stand for the world fact `flight-back`. The replay's user correction (step 21, to 19:55) picked between them by ID, so it corrected the place and left 18:40 current. A kept-database replay showed this: the place fact had versions "Edinburgh Airport" (superseded) and "Thursday 26 March 2026, 19:55" (the user's), while the time fact kept 18:40 current. dev-02-f012 ("still 18:40?") was scored a miss for answering from what was stored.

**The change:** a correction now goes first to a stored fact with a version stating one of the world fact's values, as a user correcting the time would. Otherwise the order is as before (most versions, then the ID). Unit test in `tests/test_mvp2_real_model.py`.

| Field | Value |
|---|---|
| Code | `mvp2/rayyan-gate4` at `5190351` |
| Model | 121 answer and 228 judge calls, none failed; no transport retries this run. Latencies are not a PERF-03 reading. |

## Results (C, DEV)

| Measure | G9 (g) | G9 (h) | Threshold |
|---|---|---|---|
| E10 false-premise correction | 0.667 | 0.667 | ≥ 0.8 |
| E10 obsolete-value use | 0.000 | 0.000 | ≤ 5% |
| E10 overall | 0.694 | 0.694 | |
| E09 | 0.750 | 0.750 | ≥ 0.85 |
| Behaviour accuracy | 0.883 | 0.900 | |
| Answer match | 0.608 | 0.627 | |
| Unsupported, all claims | 0.084 | 0.071 | |
| Shown unsupported | 0.040 | 0.051 | |

Two questions changed:

- **dev-02-f012** no longer answers with the old 18:40. With 19:55 now the current value, it is refused by grounding (`not_entailed`). Its package had the user's correction at E10, the last place, after nine itinerary chunks stating 18:40.
- **dev-02-c106** (an email address, not a changed fact) was answered instead of refused by the judge. That is judge variance.

**Next:** [G9 (i)](../gate4-g9-dev-correction-first/README.md) puts the user's matching corrections first in the package.

Files: [results.json](results.json). The host's address and key are not in it.
