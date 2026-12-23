# G9 (i) on DEV: the user's matching corrections first in the package (reverted)

2026-12-23. Same replay, questions and settings as [G9 (h)](../gate4-g9-dev-correction-target/README.md) (C, past filter 3, Qwen3.5-4B), with one change (`6888b01`, reverted): the user's matching corrections come first in the evidence package, the rest in their order.

**Why it was tried:** in G9 (h), dev-02-f012 ("My return flight from Edinburgh is still Thursday 26 March 2026, 18:40, right?") was refused by grounding with a fact version last, at E10, after nine itinerary chunks stating 18:40. A correction has the highest authority (REQ-4.7-09).

| Field | Value |
|---|---|
| Code | `mvp2/rayyan-gate4` at `dfcd065` (answers as `6888b01`; the later commits change only defaults this run sets itself, the E21 adapter and eval scorers) |
| Model | 120 answer and 227 judge calls, none failed; no transport retries. A first attempt stopped when Docker's VM stopped (C: full) and was discarded. Latencies are not a PERF-03 reading. |

## Results (C, DEV)

| Measure | G9 (h) | G9 (i) | Threshold |
|---|---|---|---|
| E10 false-premise correction | 0.667 | 0.667 | ≥ 0.8 |
| E10 obsolete-value use | 0.000 | 0.000 | ≤ 5% |
| E10 overall | 0.694 | 0.694 | |
| E09 | 0.750 | 0.750 | ≥ 0.85 |
| Behaviour accuracy | 0.900 | 0.883 | |
| Shown unsupported | 0.051 | 0.041 | |
| E06 cross-source, E08 cross-source | 0.833, 0.000 | 0.833, 0.000 | |

**The rule changed no answer.** The only question whose outcome changed is dev-02-c106 (an email address), refused by the judge again as in G9 (g): judge variance.

**Why it did not fire on dev-02-f012:** the fact version at E10 was never a *matching* correction. Matching needs two question words in the corrected fact's subject and attribute (`CORRECTION_TERMS`). The question says "return flight from Edinburgh"; the itinerary row the fact comes from is "Flight to London | … | Edinburgh Airport", which shares one ("flight"). A rule that matched on this wording would be the kind of phrase rule G10 avoids, so this question stays open: the question and the document name the flight differently.

The change is reverted: it did nothing measurable. **False-premise misses left on DEV:** dev-02-f011 and dev-03-f011 (refused by the judge; no fact, or no before-and-after pair, at question time), and dev-02-f012 (the correction is not matched to the question's wording).

Files: [results.json](results.json). The host's address and key are not in it.
