# Claim F1 with extraction prompt v4 on DEV, keeping the model drafts

`AUTONOETIC_EXTRACTION_PROMPT_VERSION=4 AUTONOETIC_INJECTION_SCAN=email python -m autonoetic_eval.extraction_eval datasets/worlds/dev-0x`, with the extraction route's `max_tokens` set to 4,096 in the shell (`.env` unchanged), 2026-12-12 00:06–00:21 PKT (DEV-01 7 min 57 s, DEV-02 7 min 3 s). Code: git `0327912` plus the uncommitted extraction-steps work (committed in the next commits); no step was on and no value pass, so the extraction is v4's as before. The report records scorer 2 (`role_span` "person"), so its saved scores count role claims on the person's name; scorer 1 numbers come from `--replay --role-span value`.

Why this run: as [the v2 run with drafts](../mvp1-extraction-qwen-v2-drafts-dev3/README.md), to measure the deterministic steps and the prompt combinations (brief, Phase 1 step 5) on the same model output. See [mvp1-extraction-steps-dev3](../mvp1-extraction-steps-dev3/README.md).

Dataset `datasets-mvp1-v0.1.0-dev.3` (DEV-01 and DEV-02). Model Qwen3.5-4B (`qwen3.5:4b`, Q4_K_M, `d8b0f5e9760c`), Ollama 0.40.21; temperature 0, seed 42, `num_ctx` 16384, thinking off; `AUTONOETIC_INJECTION_SCAN=email`. Hardware: the advisor's PC (RTX 2070, 8 GB) through an ngrok tunnel; times include the tunnel. Synthetic worlds only; DEV only. 0 failed documents, 0 provider retries. E03 130/130 (1 repaired). Tokens: DEV-01 326,453 in / 28,751 out; DEV-02 319,500 in / 24,285 out.

## Result (pooled DEV, replayed with no step)

| | Claim F1 (P, R), scorer 1 | Claim F1, scorer 2 | Date F1 | Commitment F1 | Entity F1 |
|---|---|---|---|---|---|
| DEV-01 | 0.703 (0.762, 0.653) | 0.703 | 0.759 | 0.500 | 0.500 |
| DEV-02 | 0.607 (0.723, 0.523) | – | 0.929 | 0.875 | 0.617 |
| **Pooled** | **0.660 (0.741, 0.595)** | 0.667 | **0.842** | 0.688 | 0.551 |

The pooled scores equal the [earlier v4 run](../mvp1-extraction-qwen-v4-out4096-dev3/README.md) (claim 0.660, date 0.842, commitment 0.688): the same prompt gave the same answers on a different night.
