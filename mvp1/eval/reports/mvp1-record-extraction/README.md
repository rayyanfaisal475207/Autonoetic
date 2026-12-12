# Record run: claim F1 with the chosen MVP 1 configuration (DEV pooled, VAL-01)

2026-12-12, 03:25–03:42 PKT, git `327bc6e` ("make the DS2 steps and the full injection scan the defaults"). **The record run of the chosen configuration:** the defaults after the MC8 team decision of 2026-12-12 (Zarsham Waleed and Muhammad Rayyan Faisal), no override, no tuning, run once; no rerun.

    uv run --env-file .env --package autonoetic-eval python -m autonoetic_eval.extraction_eval datasets/worlds/<world> --out eval/reports/mvp1-record-extraction/extraction-<world>.json

for `dev-01`, `dev-02` and `val-01`, one after the other. Pooled with [pool.py](pool.py) (tp, fp and fn summed over DEV-01 and DEV-02, then P, R, F1, as in the earlier extraction reports). Run log: [run.log](run.log).

| Field | Value |
|---|---|
| Dataset | `datasets-mvp1-v0.1.0-dev.3` (gold spans 218 / 162 / 167, checked before the run) |
| Model | Qwen3.5-4B (`qwen3.5:4b`, Q4_K_M, `ollama list` ID `d8b0f5e9760c`); temperature 0, seed 42, `num_ctx` 16384, thinking off, extraction `max_tokens` 2048 |
| Settings | extraction prompt v2; **all seven extraction steps** (`roles`, `spans`, `exclusions`, `names`, `tables`, `dates`, `dedupe`); value pass off; `AUTONOETIC_INJECTION_SCAN=all`; scorer 2 (role claims about a person scored on the person's name, `16ea434`, confirmed by the team) |
| Hardware | the advisor's PC (RTX 2070, 8 GB, Ollama 0.40.21) through an ngrok tunnel; health check passed before the run; 0 provider retries, 0 failed documents |
| Data | synthetic only (ADR 004); VAL-01 run once, only the scores read |

## Result (target claim F1 ≥ 0.75, date F1 ≥ 0.9, E03 ≥ 98%)

| | Claim F1 (P, R) | tp / fp / fn | Date F1 | Commitment F1 | Entity F1 | E03 |
|---|---|---|---|---|---|---|
| DEV-01 | 0.807 (0.879, 0.745) | | 0.971 | 0.588 | 0.495 | 1.0 |
| DEV-02 | 0.714 (0.851, 0.615) | | 0.893 | 0.714 | 0.605 | 1.0 |
| **DEV pooled** | **0.771** (0.869, 0.693) | 113 / 17 / 50 | **0.937** | 0.645 | 0.542 | 130/130 |
| **VAL-01** | **0.588** (0.745, 0.486) | 35 / 12 / 37 | **0.902** | 0.833 | 0.662 | 62/62 (1 repaired) |

- **DEV: claim F1 met** (0.771 ≥ 0.75); date F1 and E03 met.
- **VAL-01: claim F1 not met** (0.588 against 0.75); date F1 and E03 met. Recorded as a deviation in [grounded-memory-readiness.md](../../../docs/evidence/grounded-memory-readiness.md).
- Against the earlier measurements of the same configuration: DEV 0.778 on the replayed v2 drafts ([steps report](../mvp1-extraction-steps-dev3/README.md), scorer 2), VAL-01 0.576 ([VAL-01 drafts](../mvp1-extraction-qwen-v2-drafts-val/README.md)). Both differences are within the ±0.02 run-to-run variation of a new model run.
