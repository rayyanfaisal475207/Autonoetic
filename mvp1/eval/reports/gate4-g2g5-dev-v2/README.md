# G2 (c) and G5 on DEV: v2's extraction with every world-state rule, and E21 briefs

2026-12-22 22:37–22:59 UTC. The [G1](../gate4-g1-dev-a/README.md) extraction (prompt v2, the D-20 default) replayed **from the cache** (223 + 232 + 250 hits, no misses), so the model's extraction output is G1's. "Prepare me" was pressed on each base meeting scenario at its delivery time, as in [Z4 (b)](../mvp2-z4-b-dev/README.md): R8's pipeline with `brief` v2 on the real model through the evaluation tunnel (26 brief calls, none failed, no transport retry).

| Field | Value |
|---|---|
| Code | `mvp2/rayyan-gate4` at `b384dea`: G4 (owners; only a person or organization owns a commitment; the intention filter), G6, G8, G2 (self-relations refused; course-code and name-prefix aliases; event facts re-anchored to the document's project; one fact per event date; course-code anchoring), G5 (a meeting's project by course code or proper name; event dates from the project's documents) |
| Not in this run | the document-wide project count (`8ead589`); project state's other facts (built after this run) |
| Model | Qwen3.5-4B (`qwen3.5:4b`): `extraction` from the cache; `brief` route live (temperature 0, seed 42, `num_ctx` 16384, thinking off, `max_tokens` 2048); embeddings from the cache |
| Settings | D-20; `AUTONOETIC_BRIEF_PROMPT_VERSION=2` |

## E11 and commitments

| World | E11 selection: G1 → now | Commitment F1: G1 → now |
|---|---|---|
| DEV-01 | 0.167 → **0.583** | 0.597 → **0.627** |
| DEV-02 | 0.143 → 0.143 | 0.382 → **0.500** |
| DEV-03 | 0.167 → 0.167 | 0.739 → 0.739 |
| **DEV** | 0.158 → **0.289** (11 of 38; detection P 0.393, R 0.289) | 0.590 → **0.637** (P 0.617, R 0.657; owner accuracy where named 0.831; silent assignments 0) |

Targets: E11 selection ≥ 0.9 and detection ≥ 0.8, **not met**. Commitment F1 ≥ 0.7, **not met**. DEV-01's gain is the midterm and the evaluation dates: re-anchoring plus one fact per event date put both sources' values on one fact, so five more of its 12 conflicts form and are settled (2 → 7). DEV-02 and DEV-03 gain nothing on E11. Their remaining misses are values on another subject that no rule can move safely (a project's acronym, a date on a person or a meeting), and second-source values that extraction never produced.

## E21 (targets: correctness ≥ 0.8, traceability ≥ 0.9, change recall ≥ 0.8, contradiction recall ≥ 0.8, forbidden claims 0; provisional): not met

| World | Correctness: Z4 (b) → now | Traceability | Source P / R | Change recall | Contradiction recall | Forbidden claims | Misattributions |
|---|---|---|---|---|---|---|---|
| DEV-01 | 0.000 → **0.229** | 0.339 | 0.370 / 0.775 | **0.500** | 0.000 | 6 | 0 |
| DEV-02 | 0.000 → **0.148** | 0.277 | 0.382 / 0.606 | 0.000 | 0.000 | 3 | 0 |
| DEV-03 | 0.125 → **0.292** | 0.235 | 0.382 / 0.780 | **1.000** | 0.000 | 3 | 0 |
| **Pooled** | 0.042 → **0.223** | 0.225 → 0.284 | 0.447 / 0.595 → 0.378 / 0.720 | 0.200 → **0.500** | 0.000 | 6 → 12 | 0 |

Where the 70 required facts were stored (Z4 (b) → now): **under the meeting's project 9 → 34**, under another subject 51 → 26, not stored with the gold value 10 → 10. Briefs that resolved no project: 13 → 6.

- **Why correctness is still low with 34 of 70 under the project:** R8's project state stated only status and dated facts. A project's other current facts (DEV-01 m02: CS-401's instructor) were stored under the project and never reached the brief. Project state now lists them, each cited, and leaves out a disputed one. That change is measured next.
- **Forbidden claims (12): every one is R8's change text** ("Midterm time changed: Saturday 7 March 2026, 10:00 → Saturday 14 March 2026, 10:00"). REQ-4.12-07 requires that before → after pair. No model sentence and no project-state value stated a forbidden value. The count doubled because change recall rose: each change the brief now finds also counts as a forbidden claim. This is the team decision in the [close-out plan](../../../../mvp2/GATE4_CLOSEOUT_PLAN.md) §1.3 (the adapter's text for the forbidden check, or the change text). Neither is changed here.
- **Brief latency (PERF-04, p95 < 30 s): not met in this run, p95 55.4 s.** p50 is 8.6 s. Two briefs were slow: DEV-02 m01 took 338.7 s and DEV-03 m02 took 55.4 s. Each world's brief model calls took 48–57 s in total and there were no transport retries, so the time went into the product, not the model. The cause is not found yet; the next run logs slow statements and lock waits on the throwaway database to find it.

Files: [results.json](results.json). The host's address and key are not in it.
