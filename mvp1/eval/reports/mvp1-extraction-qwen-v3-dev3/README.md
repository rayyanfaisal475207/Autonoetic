# Claim F1 with extraction prompt v3 on DEV: first attempt, cut off by the output limit

`AUTONOETIC_EXTRACTION_PROMPT_VERSION=3 AUTONOETIC_INJECTION_SCAN=email python -m autonoetic_eval.extraction_eval datasets/worlds/dev-0x`, 2026-12-11 20:40–20:54 PKT, code `b2f3b5a` (prompt v3), extraction route `max_tokens` 2048 as configured.

Dataset `datasets-mvp1-v0.1.0-dev.3` (DEV-01 and DEV-02; gold 218 and 162 spans). Model Qwen3.5-4B (`qwen3.5:4b`, Q4_K_M, `d8b0f5e9760c`), Ollama 0.40.21, native `ollama` adapter; temperature 0, seed 42, `num_ctx` 16384, thinking off. `AUTONOETIC_INJECTION_SCAN=email`, as the v2 measurement (documents are not checked for injected text, so the comparison changes only the prompt). Hardware: the advisor's PC (RTX 2070, 8 GB) through an ngrok tunnel and the laptop's retrying relay; no request re-sent, 0 lost. Synthetic worlds only. Scored by `extraction_eval` exactly as the [v2 run](../mvp1-extraction-qwen-dev3/README.md); DEV only, VAL-01 not looked at.

## Result: not usable as v3's measurement

| Pooled DEV | tp | fp | fn | P | R | F1 |
|---|---|---|---|---|---|---|
| Claim | 78 | 42 | 85 | 0.650 | 0.479 | 0.551 |
| Date | 44 | 0 | 22 | 1.000 | 0.667 | 0.800 |

**3 failed documents** (DEV-01's CS-401 syllabus, versions 1 to 3, `schema_invalid`) and E03 124/127. A probe of syllabus version 1 showed why: the reply and its repair each stopped at the 2,048-token output limit (4,096 output tokens in all), so the JSON was cut off. v3 asks for more claims (one per value, every role), and a long syllabus no longer fits. On the 62 documents that both prompts extracted, v3's claim F1 was 0.617 against v2's 0.555. Measured again with a 4,096-token output: [mvp1-extraction-qwen-v3-out4096-dev3](../mvp1-extraction-qwen-v3-out4096-dev3/README.md).
