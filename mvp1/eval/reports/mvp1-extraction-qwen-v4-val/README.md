# Claim F1 on VAL-01 with extraction prompt v4 (Phase 4's one VAL check)

`AUTONOETIC_EXTRACTION_PROMPT_VERSION=4 AUTONOETIC_INJECTION_SCAN=email python -m autonoetic_eval.extraction_eval datasets/worlds/val-01`, 2026-12-11 21:49–21:55 PKT, git `e704159`, extraction `max_tokens` 4,096 (shell override; `.env` unchanged). v4 was chosen on DEV ([v4 on DEV](../mvp1-extraction-qwen-v4-out4096-dev3/README.md)); VAL-01 was run once with v4 and once with v2 as its same-day reference, and only the scores were read. Dataset `datasets-mvp1-v0.1.0-dev.3` (VAL-01). Model Qwen3.5-4B (`qwen3.5:4b`, Q4_K_M, `d8b0f5e9760c`), Ollama 0.40.21; temperature 0, seed 42, `num_ctx` 16384, thinking off; `AUTONOETIC_INJECTION_SCAN=email`. Hardware: the advisor's PC (RTX 2070, 8 GB) through an ngrok tunnel and the laptop's retrying relay; no request re-sent, 0 lost. Synthetic world only. 0 failed documents.

## Result

| VAL-01, once each, same evening | Claim F1 (P, R) | Date F1 | Commitment F1 | Entity F1 | E03 |
|---|---|---|---|---|---|
| [v2](../mvp1-extraction-qwen-v2-val/README.md) | 0.487 (0.617, 0.403) | 0.880 | 0.833 | 0.653 | 62/62 |
| [v4](../mvp1-extraction-qwen-v4-val/README.md) | **0.636 (0.719, 0.569)** | 0.923 | **0.250** | 0.685 | 62/62 |

- **The claim gain holds on VAL-01** (+0.15, more than on DEV's +0.11), so v4's rules are not tied to DEV's documents. Claim F1 0.636 is still below the 0.75 target.
- Date F1 is higher with v4 on VAL-01 (0.923) though lower on DEV (0.842): with this sample size and the run-to-run variation (±0.02 between two v2 runs), the date difference is not settled either way.
- **Commitment F1 falls from 0.833 to 0.250 on VAL-01** (precision 1.0, recall 0.143): v4 finds far fewer commitments in VAL's documents. On DEV it was 0.645 → 0.688. Not looked into case by case (VAL), but a trade-off to weigh: commitments are what the MVP 2 suggestions start from.
- v2 stays the default. Adopting v4 (with extraction `max_tokens` 4,096) is a team decision on these numbers.
