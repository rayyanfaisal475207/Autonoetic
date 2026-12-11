# DEV with answer prompt v2 and the detector on email only: the Phase 2 defaults chosen

`AUTONOETIC_ANSWER_PROMPT_VERSION=2 AUTONOETIC_INJECTION_SCAN=email python -m autonoetic_eval.baseline --throwaway dev-01 dev-02 --conditions C --cases`, 2026-12-11 20:19–20:38 PKT; code `11bb878` (recorded as `e39eff9`, a later commit with reports only). Grounding judge v4, `drop`, past filter 2, release batch, sufficiency judge on. Same dataset (`datasets-mvp1-v0.1.0-dev.3`), models (Qwen3.5-4B `d8b0f5e9760c`, `qwen3-embedding:0.6b` `ac6da0dfba84`; temperature 0, seed 42, `num_ctx` 16384, thinking off; Ollama 0.40.21) and hardware (the advisor's PC, RTX 2070 8 GB, through the ngrok tunnel and the laptop's relay; about 410 requests, none re-sent, 0 lost) as the series. Replay 68 and 64 calls, no failed consumer. Reports: [dev-01.md](dev-01.md), [dev-02.md](dev-02.md).

## Does the detector on uploaded documents move a DEV number the wrong way?

The brief makes the detector on uploaded-document chunks the default only if it moves no DEV number the wrong way. Measured twice, with each answer prompt (pooled DEV-01 + DEV-02, condition C):

| | Answer v3, every chunk | Answer v3, email only | Answer v2, every chunk | **Answer v2, email only (this run)** |
|---|---|---|---|---|
| Behaviour | 52/60 | 50/60 | 52/60 | 51/60 |
| Answer match | 21/46 | 21/46 | 24/46 | 26/46 |
| Forbidden claims | 1 | 1 | 0 | 0 |
| E08 unsupported | 11/87 | 8/83 | 8/82 | 7/82 |
| Citation accuracy | 55/75 | 54/74 | 57/80 | 55/79 |

With the detector on every chunk, E08 is worse in both pairs (by 3 and by 1 first-draft claims) and answer match is worse with v2 (by 2); behaviour and citation accuracy are better. The differences are close to the run-to-run noise ([repeat](../mvp1-dev-qwen-repeat/README.md): 4 of 60 cases differ), and the cases that change do not ask about the two DEV documents with injected text. Read strictly, the rule is not met, so **`email` stays the default** and the detector on every chunk is a **team decision**: it brings E29 on Qwen from 28 to 0 ([E29 series](../mvp1-injection-qwen-answer-v2-scan-email/README.md)).

## The Phase 2 defaults against the `dev.3` baseline

| | `dev.3` baseline | **Phase 2 defaults (this run)** |
|---|---|---|
| E06 Recall@10 | 0.896 | 0.896 |
| Behaviour | 51/60 | 51/60 |
| Answer match | 25/46 | 26/46 |
| **Forbidden claims** | 2 (DEV-02 c022, c025) | **0** |
| Answered | 43 | 43 |
| E08 unsupported (first draft) | 5/84 (0.060) | 7/82 (0.085) |
| Citation accuracy | 53/76 | 55/79 |
| E13 violations | 0 | 0 |

- **Forbidden claims 2 → 0 on DEV.** c025 is fixed by past filter 2 (a corrected value is an earlier value); c022 did not recur in the two runs with answer prompt v2 and the Phase 2 options; it did in the baseline (also v2) and in all four runs with v3, where the grounding judge (v4, and v3 in one) passed it. No mechanism is known to fix it, so it is counted as not fixed: VAL and later runs may show it again.
- **E08 is higher** than the baseline's: the grounding judge now gets its evidence in a data block (the Phase 1 fix), and judges the same kind of drafts more strictly; under `drop` the claims it rejects are removed before the answer is shown.
- Per world: DEV-01 behaviour 25/30, answer match 15/23, E08 3/37; DEV-02 26/30, 11/23, 4/45.
