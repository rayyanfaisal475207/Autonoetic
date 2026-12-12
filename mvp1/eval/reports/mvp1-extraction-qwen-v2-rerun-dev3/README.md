# Claim F1 with extraction prompt v2 on DEV, measured again the same day as v3 and v4

`AUTONOETIC_EXTRACTION_PROMPT_VERSION=2 AUTONOETIC_INJECTION_SCAN=email python -m autonoetic_eval.extraction_eval datasets/worlds/dev-0x`, 2026-12-11 21:38–21:49 PKT, git `e704159`. A control: the v2 measurement was made on 2026-12-10, and two DEV baseline replays of the same day differed by a gleaning call, so v2 is measured again under exactly the conditions of v3 and v4.

Dataset `datasets-mvp1-v0.1.0-dev.3` (DEV-01 and DEV-02). Model Qwen3.5-4B (`qwen3.5:4b`, Q4_K_M, `d8b0f5e9760c`), Ollama 0.40.21; temperature 0, seed 42, `num_ctx` 16384, thinking off; extraction `max_tokens` 4,096 (shell override of `AUTONOETIC_LLM_ROUTES`; `.env` unchanged); `AUTONOETIC_INJECTION_SCAN=email`. Hardware: the advisor's PC (RTX 2070, 8 GB) through an ngrok tunnel and the laptop's retrying relay; no request re-sent, 0 lost. Synthetic worlds only; DEV only.

## Result

| Pooled DEV, same day, same conditions | Claim F1 (P, R) | Date F1 | Commitment F1 | E03 |
|---|---|---|---|---|
| v2, [2026-12-10](../mvp1-extraction-qwen-dev3/README.md) (2,048 output) | 0.568 (0.632, 0.515) | 0.919 | 0.645 | 130/130 |
| [v2 rerun](../mvp1-extraction-qwen-v2-rerun-dev3/README.md) | 0.549 (0.614, 0.497) | 0.902 | 0.645 | 130/130 |
| [v3](../mvp1-extraction-qwen-v3-out4096-dev3/README.md) | 0.643 (0.683, 0.607) | 0.852 | 0.545 | 130/130 |
| [**v4**](../mvp1-extraction-qwen-v4-out4096-dev3/README.md) | **0.660 (0.740, 0.595)** | **0.842** | 0.688 | 130/130 |

Targets: claim F1 ≥ 0.75 (not met by any), date F1 ≥ 0.9 (met by v2 only).

**Between two v2 runs, claim F1 differs by 0.02 and date F1 by 0.017**: the model's output for the same prompt is not fully reproducible across days (for example, it writes "Saturday 7 March 2026 at 10:00" for the syllabus's "Saturday 7 March 2026, 10:00" in one run, which the verifier rejects, and the exact text in another). Differences smaller than this between prompts are not read as effects.
