# Claim F1 with extraction prompt v4 on DEV

`AUTONOETIC_EXTRACTION_PROMPT_VERSION=4 AUTONOETIC_INJECTION_SCAN=email python -m autonoetic_eval.extraction_eval datasets/worlds/dev-0x`, 2026-12-11 21:19–21:34 PKT, git `e704159`. Prompt v4 is v3 with two of v3's rules corrected after its DEV run: every stated date of an event, deadline or due item is asked for as its own claim (the recurring-slot rule narrowed), and a member list gives member_of claims (v3 excluded it as an attendance list).

Dataset `datasets-mvp1-v0.1.0-dev.3` (DEV-01 and DEV-02). Model Qwen3.5-4B (`qwen3.5:4b`, Q4_K_M, `d8b0f5e9760c`), Ollama 0.40.21; temperature 0, seed 42, `num_ctx` 16384, thinking off; extraction `max_tokens` 4,096 (shell override of `AUTONOETIC_LLM_ROUTES`; `.env` unchanged); `AUTONOETIC_INJECTION_SCAN=email`. Hardware: the advisor's PC (RTX 2070, 8 GB) through an ngrok tunnel and the laptop's retrying relay; no request re-sent, 0 lost. Synthetic worlds only; DEV only.

## Result

| Pooled DEV, same day, same conditions | Claim F1 (P, R) | Date F1 | Commitment F1 | E03 |
|---|---|---|---|---|
| v2, [2026-12-10](../mvp1-extraction-qwen-dev3/README.md) (2,048 output) | 0.568 (0.632, 0.515) | 0.919 | 0.645 | 130/130 |
| [v2 rerun](../mvp1-extraction-qwen-v2-rerun-dev3/README.md) | 0.549 (0.614, 0.497) | 0.902 | 0.645 | 130/130 |
| [v3](../mvp1-extraction-qwen-v3-out4096-dev3/README.md) | 0.643 (0.683, 0.607) | 0.852 | 0.545 | 130/130 |
| [**v4**](../mvp1-extraction-qwen-v4-out4096-dev3/README.md) | **0.660 (0.740, 0.595)** | **0.842** | 0.688 | 130/130 |

Targets: claim F1 ≥ 0.75 (not met by any), date F1 ≥ 0.9 (met by v2 only).

Full breakdown: [breakdown.md](breakdown.md).

- **Claim F1 0.660 on DEV**, the best of the prompts (+0.09 to +0.11 over v2), precision 0.740. `member_of` is back to 6/6; roles (`supervised_by` 23/35), `topic_of` (14/35) and `assessment_weight` (13/14) keep v3's gains. **Still below the 0.75 target.**
- **Date F1 0.842, below the 0.9 target** that v2 meets (0.902 the same day): the date rule did not bring v2's dates back. The dates lost are mostly exam dates in syllabi written "held on Saturday 7 March 2026, 10:00", project-plan milestones and work-order due dates. A probe of one syllabus showed v2 and v4 writing the same wrong form ("… at 10:00") the same day, so part of the gap is the model's format, which the verifier rightly rejects; a verifier step that re-anchors a date to the quote's own wording (", 10:00" for "at 10:00") would help every prompt and is left as a next step.
- Commitment F1 0.688 (v2 0.645), E03 130/130. v4 needs an extraction `max_tokens` of 4,096 (a syllabus's reply passes 2,048), which also makes extraction slower: DEV-01 and DEV-02 took 8 and 7 minutes against 6 and 5 for v2 the same evening.
- **Not adopted as the default:** it misses the claim target and breaks the date target. The trade-off (claim F1 +0.1, date F1 −0.06) is a team decision; VAL-01 is measured once with v4 and v2.
