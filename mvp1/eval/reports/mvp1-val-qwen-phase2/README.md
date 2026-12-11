# VAL-01 under condition C with the Phase 2 defaults (the phase's one VAL check)

`python -m autonoetic_eval.baseline --throwaway val-01 --conditions C --cases`, 2026-12-11 21:10–21:18 PKT, git `26c06ef`. Defaults, no override: answer prompt v2, grounding judge v4 (evidence in a data block, the question given), sufficiency judge v2, extraction prompt v2, `AUTONOETIC_INJECTION_SCAN=email`, `unsupported_claims drop`, `past_filter 2`, `release batch`, sufficiency judge on. Chosen on DEV only ([decision](../mvp1-dev-qwen-ablate-answer-v2-scan-email/README.md)); VAL-01 was run once, after the choice, and its cases were not looked at.

Dataset `datasets-mvp1-v0.1.0-dev.3` (VAL-01). Models: Qwen3.5-4B (`qwen3.5:4b`, Q4_K_M, `d8b0f5e9760c`) and `qwen3-embedding:0.6b` (`ac6da0dfba84`); temperature 0, seed 42, `num_ctx` 16384, thinking off; Ollama 0.40.21. Hardware: the advisor's PC (RTX 2070, 8 GB) through an ngrok tunnel and the laptop's retrying relay; no request re-sent, 0 lost. Synthetic data only. Report: [val-01.md](val-01.md).

## Result against the `dev.3` baseline (condition C)

| | `dev.3` baseline | **Phase 2 defaults** |
|---|---|---|
| E06 Recall@10 (MRR) | 0.875 (0.661) | 0.875 (0.661) |
| E06 nDCG@10 (corrected scorer) | 0.672–0.701 | 0.701 |
| Behaviour | 27/30 (0.900) | **28/30 (0.933)** |
| Answer match | 14/23 | 15/23 |
| **Forbidden claims** | 2 | **2** (target 0: not met on VAL) |
| Answered | 21 | 23 |
| E08 unsupported (first draft) | 2/35 (0.057) | 0/37 (0.000) |
| Citation accuracy | 0.652 | 0.620 |
| E13 violations | 0 | 0 |
| Retrieval p95 (PERF-02, 2 s) | 2.29 s | **0.70 s** |
| First token p95 (PERF-03, 3 s) | 6.37 s | **4.77 s** (not met) |
| Answer p95 (PERF-04, 10 s) | 6.49 s | 4.92 s |

## Notes

- **The baseline's VAL-01 replay made 666 model calls; this one 62.** The `reselect_current` bug (fixed in `a479e3f`) made a document's extraction fail and retry on every outbox pass in that run, so its VAL-01 memory was incomplete and its replay kept the model and the tunnel busy. That is the likely cause of its 2.29 s retrieval p95: here retrieval p95 is 0.70 s, inside PERF-02.
- **Forbidden claims stay at 2 on VAL-01.** On DEV the Phase 2 defaults bring them from 2 to 0; on VAL they do not. Which VAL cases they are was not looked at, by the rules of this work: no VAL case is fixed by looking at it.
- E08 is 0 of 37 first-draft claims here, against 7 of 82 on DEV; one world's 30 cases are a small sample.
