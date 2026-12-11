# VAL-01, once, with the seven extraction steps (condition C)

`AUTONOETIC_EXTRACTION_STEPS='["roles","spans","exclusions","names","tables","dates","dedupe"]' python -m autonoetic_eval.baseline --throwaway val-01 --conditions C --cases`, 2026-12-12 01:20–01:29 PKT, git `c1d9bcf`. The phase's one VAL-01 answer run. The defaults did not change in this work, so their VAL-01 numbers are the [final baseline](../mvp1-baseline-qwen-final/README.md)'s (2026-12-11); this run measures the one option recommended to the team, the extraction steps, with every other setting at its default (extraction prompt v2, answer prompt v2, grounding judge v4, `drop`, `past_filter 2`, `release batch`, sufficiency judge on, `AUTONOETIC_INJECTION_SCAN=email`). **Only the scores were read.**

Dataset `datasets-mvp1-v0.1.0-dev.3` (VAL-01). Models: Qwen3.5-4B (`qwen3.5:4b`, Q4_K_M, `d8b0f5e9760c`) for extraction, answers and both judges; `qwen3-embedding:0.6b` (`ac6da0dfba84`); temperature 0, seed 42, `num_ctx` 16384, thinking off; Ollama 0.40.21. Hardware: the advisor's PC (RTX 2070, 8 GB) through an ngrok tunnel; latency includes it. Replay 62 model calls, no failed consumer, deletions 2/2 with residue 0. Harness tables: [baseline-summary.md](baseline-summary.md), [val-01.md](val-01.md).

| VAL-01, condition C | Final baseline (defaults) | **With the steps** |
|---|---|---|
| E06 Recall@10 (≥ 0.85) | 0.875 | 0.875 |
| Behaviour | 28/30 | 28/30 |
| Answer match | 14/23 | 14/23 |
| Forbidden claims (0) | 2 | 2 |
| Answered | 23 | 23 |
| **E08 unsupported, first drafts (≤ 5%)** | 3/41 (0.073) | **1/39 (0.026)** |
| Citation accuracy | 30/49 (0.612) | 30/49 (0.612) |
| First token p50 / p95 (≤ 3 s) | 4.27 / 5.04 s | 4.66 / 5.67 s |
| Retrieval p95 (≤ 2 s) | 0.92 s | 1.24 s |
| Answer p95 (≤ 10 s) | 5.19 s | 5.83 s |
| E12, E13 | 0, 0 | 0, 0 |

- Quality is unchanged or better: E08 unsupported 0.073 → 0.026 (under 5%), everything else equal. The two forbidden claims are VAL-01's, as before (not looked at).
- Latency is higher, and not because of the steps: the generation prompt is the same size (prefill p50 1,332 tokens against 1,331) so the model has the same work; its time on the host is 2,611 against 2,359 ms at p50 (decode equal at 1,248 ms, prefill 1,124 against 963 ms for the same tokens: the host's speed that night), and the question's embedding through the tunnel took 827 ms at p50 against 544 ms in the final baseline ([split script](../mvp1-latency-split-dev3/split.py)). DEV's run the same night showed the same (716–730 ms).
