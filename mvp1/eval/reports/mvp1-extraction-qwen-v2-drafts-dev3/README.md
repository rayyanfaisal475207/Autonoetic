# Claim F1 with extraction prompt v2 on DEV, keeping the model drafts

`AUTONOETIC_EXTRACTION_PROMPT_VERSION=2 AUTONOETIC_INJECTION_SCAN=email python -m autonoetic_eval.extraction_eval datasets/worlds/dev-0x`, 2026-12-11 23:54 – 2026-12-12 00:06 PKT (DEV-01 7 min 7 s, DEV-02 4 min 41 s). Code: git `0327912` plus the change that keeps each batch's model draft in the report (committed with the extraction steps); the extraction itself is unchanged, and the scores equal those of the [first `dev.3` run](../mvp1-extraction-qwen-dev3/README.md) exactly (claim tp 84, fp 49, fn 79 in both).

Why this run: the report now keeps each batch's draft (the model's answer after gleaning, before any deterministic step), so the deterministic steps after extraction can be changed and measured with `--replay` on the **same model output**, with no model call and none of the run-to-run variation of a new run (±0.02 claim F1 between two v2 runs, [v2 rerun](../mvp1-extraction-qwen-v2-rerun-dev3/README.md)). The steps are measured in [mvp1-extraction-steps-dev3](../mvp1-extraction-steps-dev3/README.md).

Dataset `datasets-mvp1-v0.1.0-dev.3` (DEV-01 and DEV-02). Model Qwen3.5-4B (`qwen3.5:4b`, Q4_K_M, `d8b0f5e9760c`), Ollama 0.40.21; temperature 0, seed 42, `num_ctx` 16384, thinking off, extraction `max_tokens` 2,048 (the `.env` route); `AUTONOETIC_INJECTION_SCAN=email`; no extraction steps, no value pass. Hardware: the advisor's PC (RTX 2070, 8 GB) through an ngrok tunnel; latency includes the tunnel's round trip. Synthetic worlds only; DEV only. 0 failed documents, 0 provider retries.

## Result (scorer 1, value spans, as the report saved it)

| | Claim F1 (P, R) | Date F1 | Commitment F1 | Entity F1 | E03 |
|---|---|---|---|---|---|
| DEV-01 | 0.678 (0.729, 0.633) | 0.957 | 0.588 | 0.495 | 66/66 |
| DEV-02 | 0.389 (0.458, 0.339) | 0.873 | 0.714 | 0.626 | 64/64 |
| **Pooled** | **0.568 (0.632, 0.515)** | **0.919** | **0.645** | 0.550 | 130/130 |

Tokens: DEV-01 264,154 in / 25,457 out; DEV-02 248,620 in / 16,956 out (130 structured calls, 0 repaired).
