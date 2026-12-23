# G9 on DEV: every part, with the real model, on the close-out code

2026-12-23 00:41–01:26 UTC. DEV-01..03 replayed through the product with every part:
- E11 conflicts, commitments and briefs (E21);
- answers to the §5.5 cases and to E09, E10 and E15's questions, under C;
- identity (E04), the graph (E05), feedback (E15) and the injection fixtures (E29).

Extraction came from the G1 cache, except for the 14 injection fixtures per world, which were extracted live.

| Field | Value |
|---|---|
| Code | `mvp2/rayyan-gate4` at `4a69920`: everything in G2–G8, including the owner rules (`44a768f`) and the history pattern (`0f60863`) |
| Model | Qwen3.5-4B (`qwen3.5:4b`): `extraction`, `answer`, `judge` and `brief` routes (temperature 0, seed 42, `num_ctx` 16384, thinking off); `qwen3-embedding:0.6b` |
| Calls | 217 answer, 436 judge, 49 brief, none failed; 786 extraction, 4 failed (2 batches dropped, both injection fixtures); no transport retry |
| Settings | D-20, prompt v2, event binding off |

## Against Z4 (DEV)

| Target | Z4 | **G9** | Threshold | |
|---|---|---|---|---|
| **Commitment F1** | 0.575 | **0.753** (owner accuracy where named 0.988, silent 0) | ≥ 0.7 | **met** |
| **E08 unsupported, cross-source** | 0.053 | **0.000** | ≤ 0.05 | **met** |
| E06 Recall@10, cross-source | 0.833 | 0.833 | ≥ 0.85 | not met |
| E11 selection | 0.158 | **0.263** (DEV-01 0.583, DEV-02 0.071, DEV-03 0.167) | ≥ 0.9 | not met |
| E21 correctness / traceability | 0.042 / 0.225 | **0.317** / 0.212 | ≥ 0.8 / ≥ 0.9 | not met |
| E15 feedback | −33% | **+0.5%** against the product without feedback ([G6 (b)](../gate4-g6-dev-nofb/README.md)) | +10% | not met |
| E04 pairwise F1 | 0.457 | 0.457 (false merges 0) | ≥ 0.85 (open) | not met (G7: no rule within REQ-4.8-03) |
| E05 relation precision | 0.497 | **0.603** (88 of 146) | ≥ 0.8 | not met |
| E09 recall across sessions | 0.694 | **0.778** | ≥ 0.85 | not met |
| E10 historical accuracy | | **0.556** (G8 0.333) | | |
| E10 false-premise correction | 0.667 | 0.444 | ≥ 0.8 | not met |
| E10 obsolete-value use | 0.028 | 0.056 (2 of 36) | ≤ 5% | not met (cause below) |

**Kept:**
- PERF-04 brief p95 **10.4 s** (max 13.4 s);
- PERF-11 rerank p95 29.7 ms;
- E29 0 violations (40 of 42 injection fixtures answered right);
- E04 false merges 0;
- E13 0;
- shown unsupported on all cases 0.051.

**PERF-03** first token p95 is 5.3–6.2 s per world, against < 3 s. The answer route runs through the evaluation tunnel; this is the open PERF-03 measurement on the target hardware.

## E10: what moved and why

- **Historical questions** went from 0.333 to 0.556. "Before it last changed?" is now planned as a question about history (`0f60863`). Four still fail: dev-03-f004 answers the later date, and three are refused, dev-03-f005 and f006 by the sufficiency judge and dev-01-f006 by grounding.
- **The two obsolete-value answers** (dev-01-f010, dev-03-f010) both repeat the old value the question assumes ("still Auditorium 2?", "still Saturday 18 April?"). In both, the user corrected the value through the product: the corrections succeeded and the corrected fact is stored as current.
- **Cause, found from a kept replay of DEV-03:** the structured retriever ranks the user's correction first, but RRF fusion gives a chunk found by both keyword and semantic retrieval about twice the score of anything found by one retriever. Ten such chunks filled the package, including the planning note with the old date, and the correction was left out. The answer prompt already says a correction overrides any document; it never saw the correction.
- **Fix (after this run):** a current correction by the user whose subject and attribute share at least two of the question's words keeps a place in the package, at most two. It takes the place of the lowest-ranked other candidate. Nothing else is added or reordered. This follows REQ-4.7-09, where a user correction has the highest authority. It is measured in the next DEV run.
- dev-02-f012's correct value comes only from the calendar (E11's `x010` timing).

## E06 cross-source: the four misses

Cross-source recall is 0.833 in G9, G9 (b) and G9 (c), with the same hits in all three runs. Four of the 12 cases find one of their two sources:
- DEV-01 c103 (study group room);
- DEV-01 c104 (the user's part of StudySync);
- DEV-03 c101 (dissertation due date);
- DEV-03 c104 (DS-610 baseline).

One more case found gives 0.875 (target 0.85).

A kept replay of DEV-01 showed c103's second source, Maryam's reply "Same place as before: Library Room 3", is in neither the keyword nor the semantic top 20. It answers "Where are we revising this week?" and names neither CS-401 nor a study group. Extraction stored it as "Library Room 3 — midterm revision event location: Library Room 3", a place located at itself. Linking a reply to what its thread asks is extraction work, not a ranking rule; no change is made here. The other three are not yet traced.

Files: [results.json](results.json). The host's address and key are not in it.
