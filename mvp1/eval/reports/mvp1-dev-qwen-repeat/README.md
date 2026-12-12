# DEV repeat: the Phase 2 defaults run a second time

`python -m autonoetic_eval.baseline --throwaway dev-01 dev-02 --conditions C --cases`, 2026-12-11 18:49–19:07 PKT, git `94be0d5`. No override: the same configuration as the [Phase 2 defaults run](../mvp1-dev-qwen-phase2-v2/README.md), to measure how much two identical runs differ. The code adds the early question embedding (`94be0d5`), which changes timing, not results. DEV-01's replay made 68 extraction and embedding calls (67 in the first run) and DEV-02's 64 (64).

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

## Noise between identical runs

4 of 60 cases differ from the first run (DEV-01 c026; DEV-02 c002, c017, c030): first drafts with one claim more or fewer, and one answer match (DEV-02 c017) that flips. Generation is deterministic for an identical prompt, but the replayed memory is not exactly the same (DEV-01's extraction made one call more, a gleaning pass), so some evidence packages differ. Differences of one or two cases, or about 0.01 in E08, between runs of this series are within this noise.
