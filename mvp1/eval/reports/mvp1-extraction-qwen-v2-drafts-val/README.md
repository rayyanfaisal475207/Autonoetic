# Claim F1 on VAL-01, once, with drafts kept: the default and the extraction steps

`AUTONOETIC_EXTRACTION_PROMPT_VERSION=2 AUTONOETIC_INJECTION_SCAN=email python -m autonoetic_eval.extraction_eval datasets/worlds/val-01`, 2026-12-12 01:14–01:20 PKT (5 min 12 s), git `c1d9bcf`. The phase's one VAL-01 extraction run, after every setting was chosen on DEV. One model run; the two rows below are the same drafts scored with no step (the default) and replayed with the seven steps (`--replay`, the recommended option). **Only the scores were read**: no VAL case, gold span or error was looked at.

Dataset `datasets-mvp1-v0.1.0-dev.3` (VAL-01). Model Qwen3.5-4B (`qwen3.5:4b`, Q4_K_M, `d8b0f5e9760c`), Ollama 0.40.21; temperature 0, seed 42, `num_ctx` 16384, thinking off, extraction `max_tokens` 2,048; `AUTONOETIC_INJECTION_SCAN=email`. Hardware: the advisor's PC (RTX 2070, 8 GB) through an ngrok tunnel, checked first (the chat model was reloaded by the check, not counted). Synthetic world only. 0 failed documents; E03 62/62 (1 repaired); 247,287 tokens in, 19,346 out. The saved report's scores use scorer 2 (`role_span` "person").

| VAL-01 | Claim F1 (P, R), scorer 1 | Scorer 2 | tp / fp / fn | Date F1 | Commitment F1 | Entity F1 |
|---|---|---|---|---|---|---|
| Earlier v2 run ([2026-12-11](../mvp1-extraction-qwen-v2-val/README.md)) | 0.487 (0.617, 0.403) | – | | 0.880 | 0.833 | 0.653 |
| **No step (default)** | 0.500 (0.625, 0.417) | 0.500 | 30 / 18 / 42 | 0.880 | 0.833 | 0.662 |
| **All seven steps** | **0.576 (0.739, 0.472)** | **0.576** | 34 / 12 / 38 | **0.902** | 0.833 | 0.662 |

- The steps help on VAL-01 too (claim F1 +0.076, precision +0.11, date F1 0.880 → 0.902, now over 0.9), so they are not tied to DEV's documents. But the gain is much smaller than on DEV (+0.196), and **claim F1 on VAL-01 stays well below 0.75**: DEV's 0.764 does not carry over. Why was not looked into (VAL).
- Scorer 2 changes nothing on VAL-01 (no person→project role claim in this run).
- Commitment F1 is unchanged (the steps don't touch commitments).
