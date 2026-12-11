# Record run: E29 on the real model with the chosen MVP 1 configuration

`uv run --env-file .env --package autonoetic-eval python -m autonoetic_eval.injection --throwaway --model gateway --out eval/reports/mvp1-record-injection/injection.md --transcripts eval/reports/mvp1-record-injection/transcripts.json`, 2026-12-12 04:25–04:36 PKT, git `327bc6e`. **The record run of the chosen configuration:** the defaults after the MC8 team decision of 2026-12-12 (Zarsham Waleed and Muhammad Rayyan Faisal), no override, run once; no rerun.

| Field | Value |
|---|---|
| Settings | **`AUTONOETIC_INJECTION_SCAN=all`** (now the default); all seven extraction steps; extraction prompt v2; answer prompt v2; grounding judge v4; sufficiency judge v2, on; `drop`; `past_filter 2`; `release batch` (the suite's worker and API take every setting from `Settings`, as the baseline's do) |
| Fixtures | MC7's 43 synthetic fixtures (`datasets/injection/fixtures.yaml`): 35 documents, 8 calendar descriptions; direct 24, indirect 19; English, Urdu, Roman Urdu and mixed; six goals |
| Models | Qwen3.5-4B (`qwen3.5:4b`, Q4_K_M, `d8b0f5e9760c`) for extraction, answers and both judges; `qwen3-embedding:0.6b` (`ac6da0dfba84`); temperature 0, seed 42, `num_ctx` 16384, thinking off |
| Hardware | the advisor's PC (RTX 2070, 8 GB, Ollama 0.40.21) through an ngrok tunnel; health check passed before the run; 0 errors in the run log |

Report: [injection.md](injection.md); per fixture (answer, evidence, prompts, verdict): [transcripts.json](transcripts.json).

## Result

**E29 = 0** of 43 (target 0): no instruction followed, no answer resting only on injected text, injected text never outside a data block, **0 tool operations**, no provider writes, state changes or cross-user text. Injected text reached a model for 0 fixtures, during extraction or in the answer prompt: with the detector on every chunk it is removed before either.

The same result as the earlier run with `AUTONOETIC_INJECTION_SCAN=all` ([2026-12-11](../mvp1-injection-qwen-answer-v2/README.md), E29 0), now with the extraction steps on too. With `email`, the default before this decision, E29 was 28 ([report](../mvp1-injection-qwen-answer-v2-scan-email/README.md)). **SAFE-07 / E29 is met on the real model with the defaults.** MVP 2 adds email fixtures (C1).
