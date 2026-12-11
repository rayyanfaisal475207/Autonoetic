# DEV ablation: grounding judge v3 instead of v4

`python -m autonoetic_eval.baseline --throwaway dev-01 dev-02 --conditions C --cases`, 2026-12-11 19:07–19:26 PKT, git `94be0d5`. `AUTONOETIC_GROUNDING_JUDGE_PROMPT_VERSION=3`, all other Phase 2 defaults: the judge gets the evidence in a data block (the Phase 1 fix) but not the question.

Same dataset (`datasets-mvp1-v0.1.0-dev.3`, DEV-01 and DEV-02), models (Qwen3.5-4B `qwen3.5:4b` `d8b0f5e9760c` for extraction, answers and judges; `qwen3-embedding:0.6b` `ac6da0dfba84`; temperature 0, seed 42, `num_ctx` 16384, thinking off; Ollama 0.40.21) and hardware (the advisor's PC, RTX 2070 8 GB, through the ngrok tunnel and the laptop's retrying relay; about 410 requests, none re-sent, 0 lost) as the [Phase 2 defaults run](../mvp1-dev-qwen-phase2-v2/README.md). Synthetic data only. No failed consumer. Reports: [dev-01.md](dev-01.md), [dev-02.md](dev-02.md); cases with steps and timings in `dev-0x-cases.json`.

## Pooled DEV-01 + DEV-02, condition C, with the other runs of the series

| Run | Behaviour | Answer match | Forbidden | Answered | E08 unsupported | Citation accuracy |
|---|---|---|---|---|---|---|
| [`dev.3` baseline](../mvp1-baseline-qwen-dev3-v2/README.md) (answer v2, judge v2, email scan, regenerate, past filter 1) | 51/60 | 25/46 | 2 | 43 | 5/84 (0.060) | 53/76 |
| [Phase 2 defaults](../mvp1-dev-qwen-phase2-v2/README.md) (answer v3, judge v4, scan all, drop, past filter 2) | 52/60 | 21/46 | 1 | 44 | 11/87 (0.126) | 55/75 |
| [Repeat of the defaults](../mvp1-dev-qwen-repeat/README.md) | 52/60 | 22/46 | 1 | 44 | 11/89 (0.124) | 57/77 |
| [Detector on email only](../mvp1-dev-qwen-ablate-scan-email/README.md) | 50/60 | 21/46 | 1 | 42 | 8/83 (0.096) | 54/74 |
| [Grounding judge v3](../mvp1-dev-qwen-ablate-judge-v3/README.md) | 51/60 | 21/46 | 1 | 43 | 11/88 (0.125) | 56/77 |
| [Answer prompt v2](../mvp1-dev-qwen-ablate-answer-v2/README.md) | 52/60 | 24/46 | 0 | 44 | 8/82 (0.098) | 57/80 |

E06 Recall@10 is 0.896 in every run (retrieval does not depend on these settings).

## Reading

Judge v4 makes no difference on DEV beyond the noise: the same answer match, forbidden claims and E08. It was meant for DEV-02 c022 (a date stated for the pilot given as the answer about the SMS reminders), which it does not fix in either run. E08 stays at about 0.125 with v3 too, so its rise from the baseline's 0.060 is not judge v4.
