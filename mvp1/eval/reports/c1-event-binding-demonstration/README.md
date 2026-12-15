# C1 step 3: the demonstration with event binding on (27 checks)

`uv run --env-file binding.env --package autonoetic-eval python -m autonoetic_eval.demonstration --model gateway --throwaway --out eval/reports/c1-event-binding-demonstration/demonstration.md`, 2026-12-13 01:41–01:43 PKT (2026-12-12 20:41–20:43 UTC), git `49ee5eb`. A regression check for `AUTONOETIC_ANSWER_EVENT_BINDING=dates`: does it change the scenario's answers, two of which are date questions? Run once. Transcript: [demonstration.md](demonstration.md).

| Field | Value |
|---|---|
| Settings | event binding `dates`; every other setting the default of the chosen MVP 1 configuration (`binding.env`) |
| Scenario | the changed-syllabus story (MVP1 9): one synthetic student, simulated time |
| Models | Qwen3.5-4B (`qwen3.5:4b`, Q4_K_M, `d8b0f5e9760c`); `qwen3-embedding:0.6b` (`ac6da0dfba84`); temperature 0, seed 42, `num_ctx` 16384, thinking off |
| Hardware | the advisor's PC (RTX 2070, 8 GB, Ollama 0.40.21) through an ngrok tunnel; health check passed before the run |

## Result: 26 of 27, the same as the record run

| Step | This run | [Record run](../mvp1-record-demonstration/README.md) (`327bc6e`) |
|---|---|---|
| 1–3 | passed | passed |
| 4 Ask for the date ("When is the CS-401 midterm exam?") | **passed (6/6)**: 21 March, never 14 March, grounding passed, cites the current version | passed |
| **5 Inspect the superseded value** | **failed (1/2)**: "The original CS-401 midterm date was Saturday 14 March 2026." without "no longer current"; run log `grounding=partial` | failed, the same answer |
| 6–7 | passed | passed |

Step 4 is a "when" question, and the rule left its correct answer alone. **Step 5's failure is not the rule's:** its question ("What was the CS-401 midterm date originally?") is not a "when" question as the rule reads it, and a sentence saying a date is no longer current states no date, so the rule cannot apply to either (checked against the code at `49ee5eb`). The draft's sentence was dropped by another grounding check, as in the record run (most likely the entailment judge; the demonstration does not record reason codes). Demonstration step 5 stays an MVP 1 deviation.
