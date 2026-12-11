# Claim F1 with extraction prompt v3 on DEV (4,096-token output)

`AUTONOETIC_EXTRACTION_PROMPT_VERSION=3 AUTONOETIC_INJECTION_SCAN=email python -m autonoetic_eval.extraction_eval datasets/worlds/dev-0x`, 2026-12-11 20:56–21:10 PKT, code `b2f3b5a` (prompt v3). The extraction route's `max_tokens` was raised from 2,048 to 4,096 for this run only (`AUTONOETIC_LLM_ROUTES` in the shell; the `.env` files are unchanged), because the [first attempt](../mvp1-extraction-qwen-v3-dev3/README.md) was cut off at 2,048. v2 never reached 2,048 (E03 130/130), so its result stands without a rerun.

Dataset `datasets-mvp1-v0.1.0-dev.3` (DEV-01 and DEV-02; gold 218 and 162 spans). Model Qwen3.5-4B (`qwen3.5:4b`, Q4_K_M, `d8b0f5e9760c`), Ollama 0.40.21, native `ollama` adapter; temperature 0, seed 42, `num_ctx` 16384, thinking off. `AUTONOETIC_INJECTION_SCAN=email`, as the v2 measurement (documents are not checked for injected text, so the comparison changes only the prompt). Hardware: the advisor's PC (RTX 2070, 8 GB) through an ngrok tunnel and the laptop's retrying relay; no request re-sent, 0 lost. Synthetic worlds only. Scored by `extraction_eval` exactly as the [v2 run](../mvp1-extraction-qwen-dev3/README.md); DEV only, VAL-01 not looked at.

## Result, pooled DEV-01 + DEV-02

| Kind | v2 (tp / fp / fn, F1) | **v3, 4,096 output** (tp / fp / fn, F1) | Target |
|---|---|---|---|
| **Claim** | 84 / 49 / 79, **0.568** (P 0.632, R 0.515) | 99 / 46 / 64, **0.643** (P 0.683, R 0.607) | ≥ 0.75: not met |
| **Date** | 57 / 1 / 9, **0.919** | 49 / 0 / 17, **0.852** | ≥ 0.9: met by v2, **not met by v3** |
| Commitment | 10 / 0 / 11, 0.645 | 9 / 3 / 12, 0.545 | |
| Entity | 96 / 123 / 34, 0.550 | 94 / 116 / 36, 0.553 | |

E03 130/130, 0 failed documents. Full breakdown: [breakdown.md](breakdown.md).

## Where v3 gained and lost (recall by predicate)

| Predicate | v2 | v3 |
|---|---|---|
| `supervised_by` | 13/35 | 23/35 |
| `topic_of` | 5/35 | 14/35 |
| `event_location` | 13/18 | 16/18 |
| `assessment_weight` | 10/14 | 14/14 |
| `email_of` | 18/19 | 15/19 |
| `member_of` | 6/6 | **0/6** |
| `works_on` | 10/20 | 8/20 |

- Gains are where the breakdown pointed: roles by cue word, `topic_of` spelled out, whole values.
- **Losses:** 8 more missed dates (exam dates in syllabi, milestones in a project plan, work-order due dates: the date claim is missing next to a weight or a status), and every `member_of` (v3's "not claims: attendance and address lists" took "Group members: …" lines for attendance). Both are v3's own rules; [v4](../mvp1-extraction-qwen-v4-out4096-dev3/README.md) corrects them.
- `works_on` remains the span-convention question (the gold span is the person's name; the scorer compares the value): a team decision, not a prompt fix.
