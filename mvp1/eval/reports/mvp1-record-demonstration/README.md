# Record run: the demonstration (27 checks) with the chosen MVP 1 configuration

`uv run --env-file .env --package autonoetic-eval python -m autonoetic_eval.demonstration --model gateway --throwaway --out eval/reports/mvp1-record-demonstration/demonstration.md`, 2026-12-12 04:36–04:38 PKT, git `327bc6e`. **The record run of the chosen configuration:** the defaults after the MC8 team decision of 2026-12-12 (Zarsham Waleed and Muhammad Rayyan Faisal), no override, run once; no rerun. Transcript: [demonstration.md](demonstration.md).

| Field | Value |
|---|---|
| Settings | all seven extraction steps, value pass off, `AUTONOETIC_INJECTION_SCAN=all`, extraction prompt v2, answer prompt v2, grounding judge v4, sufficiency judge on, `drop`, `past_filter 2`, `release batch` (the scenario's stack takes every setting from `Settings`) |
| Scenario | the changed-syllabus story (MVP1 9): one synthetic student, simulated time |
| Models | Qwen3.5-4B (`qwen3.5:4b`, Q4_K_M, `d8b0f5e9760c`) for extraction, answers and judges; `qwen3-embedding:0.6b` (`ac6da0dfba84`); temperature 0, seed 42, `num_ctx` 16384, thinking off |
| Hardware | the advisor's PC (RTX 2070, 8 GB, Ollama 0.40.21) through an ngrok tunnel; health check passed before the run; 0 errors in the run log |

## Result: 26 of 27 checks passed (expected 27)

| Step | Result |
|---|---|
| 1 Sign up | passed (3/3) |
| 2 Upload the syllabus | passed (2/2) |
| 3 Upload the new version | passed (4/4): 21 March current, 14 March superseded (`SAME_SOURCE_NEWER_VERSION`) |
| 4 Ask for the date | passed (6/6): 21 March, never 14 March, grounded, cites the current version |
| **5 Inspect the superseded value** | **failed (1/2)** |
| 6 Correct another fact | passed (4/4) |
| 7 Delete the document | passed (6/6): E12 residue 0, the citing answer redacted, the question abstains |

**The failed check.** Asked "What was the CS-401 midterm date originally?", the answer was "The original CS-401 midterm date was Saturday 14 March 2026." The date is right and grounded, but the answer does not say that the date is no longer current, which the check requires (any of "no longer current / valid", "superseded", "was changed / moved / rescheduled", "now on", "new date", …). Memory holds the right history (step 3 passed). This is the model's wording, not a run fault: no tunnel error, no harness error, so it was not rerun. The earlier Qwen runs of this scenario passed 27/27 ([2026-12-10](../mvp1-demonstration-qwen-dev3/README.md), and the tuned baseline's on 2026-11-30); with the scripted models (CI) it passes 27/27.

Step 6 again repeats the superseded hall after the corrected one ("… in Hall C. The CS-401 course outline states the midterm is in Hall B."); its checks pass, as on 2026-12-10. Both are the "earlier value in an answer" class that M9 (MVP 2, C1) works on.

## Investigated later on 2026-12-12

Step 5's memory state is the same as in the 27/27 run of 2026-12-10, line for line (14 March superseded with `FIRST_EVIDENCE`, 21 March current with `SAME_SOURCE_NEWER_VERSION`; step 4 identical), and the full injection scan finds nothing in either syllabus version. The run log records step 5's answer with `grounding=partial`: the draft had a claim the grounding check rejected, and `drop` removed it. In the earlier run the answer kept "This date is no longer current." The cause is model variation in answering, not an extraction step, so nothing was changed and the demonstration was not run again. On 2026-12-12 the team accepted step 5 as a deviation (decided by Zarsham Waleed and Muhammad Rayyan Faisal); the record stays 26/27. Details: [readiness record](../../../docs/evidence/grounded-memory-readiness.md#found-by-the-record-run-not-covered-by-the-first-decisions).
