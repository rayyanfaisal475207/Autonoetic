# The value pass on DEV: one more extraction call for topic_of and the other value predicates (not adopted)

`AUTONOETIC_EXTRACTION_VALUE_PASS=true AUTONOETIC_EXTRACTION_PROMPT_VERSION=2 AUTONOETIC_INJECTION_SCAN=email python -m autonoetic_eval.extraction_eval datasets/worlds/dev-0x`, 2026-12-12 00:22–00:41 PKT. Code: git `0327912` plus the uncommitted extraction-steps work, including the value pass (committed as `feat(extraction): add the value pass as an option`). Brief, Phase 1 step 4.

The value pass is one more call per batch, after the main answer and its gleaning, with a short prompt (`memory-extraction-values` v1, in `extraction/prompt.py`) that asks only for `topic_of`, `assessment_weight`, `event_location`, `project_status`, `milestone_status` and `project_title`, gives the entities the main answer found, and has one made-up example. Its value claims (and the new entities they need) are merged into the main answer; dates, people and commitments from it are ignored. The draft saved in the report is the merged one, so the deterministic steps are replayed on it as on the other runs.

Dataset `datasets-mvp1-v0.1.0-dev.3` (DEV-01 and DEV-02). Model Qwen3.5-4B (`qwen3.5:4b`, Q4_K_M, `d8b0f5e9760c`), Ollama 0.40.21; temperature 0, seed 42, `num_ctx` 16384, thinking off, extraction `max_tokens` 2,048; `AUTONOETIC_INJECTION_SCAN=email`. Hardware: the advisor's PC (RTX 2070, 8 GB) through an ngrok tunnel; times include the tunnel. Synthetic worlds only; DEV only. 0 failed documents, 0 provider retries. E03 195/195 (1 repaired).

## Result, pooled DEV

| | Claim F1 (P, R), scorer 1 | Scorer 2 | Date F1 | Commitment F1 | Extraction time (DEV-01, DEV-02) | Structured calls | Tokens in / out |
|---|---|---|---|---|---|---|---|
| v2, [no value pass](../mvp1-extraction-qwen-v2-drafts-dev3/README.md), no step | 0.568 (0.632, 0.515) | 0.574 | 0.919 | 0.645 | 7 min 7 s, 4 min 41 s | 130 | 513k / 42k |
| **v2 + value pass**, no step | 0.597 (0.543, 0.663) | 0.602 | 0.919 | 0.606 | **10 min 41 s, 8 min 19 s** | 195 | 701k / 74k |
| v2, no value pass, all steps | **0.764 (0.862, 0.687)** | **0.778** | 0.936 | 0.645 | as above | 130 | |
| v2 + value pass, all steps | 0.745 (0.714, 0.779) | 0.751 | 0.936 | 0.606 | as above | 195 | |

"All steps": `roles`, `spans`, `exclusions`, `names`, `tables`, `dates`, `dedupe` ([mvp1-extraction-steps-dev3](../mvp1-extraction-steps-dev3/README.md)).

- The value pass finds what it was meant to find: recall 0.687 → 0.779 with the steps (+15 claims). But it adds about twice as many false positives (18 → 51): partial list items, course content and scope sentences the gold does not span, titles on an entity's span, claims inside commitments. Claim F1 is **0.019 lower** (scorer 1) than without it.
- It costs **50–80% more extraction time** (one more call per batch, 65 more calls on DEV).
- Commitment F1 is 0.606 here against 0.645: the value pass adds no commitment (they are dropped from its answer), so this is the main answer differing between the two nights (DEV-02's commitments), not the value pass.
- **Not adopted.** It stays as `AUTONOETIC_EXTRACTION_VALUE_PASS` (off by default), so this run can be reproduced.
