# DEV with the seven extraction steps: do the answers get worse? (default not changed)

`AUTONOETIC_EXTRACTION_STEPS='["roles","spans","exclusions","names","tables","dates","dedupe"]' python -m autonoetic_eval.baseline --throwaway dev-01 dev-02 --conditions C --cases`, 2026-12-12 00:50–01:11 PKT, git `1e1c35b` (the harness fix that passes the steps to the replay's worker; a first attempt at `1b02138` was stopped before it finished because the harness ignored the setting, and left no report). Everything else is the default: extraction prompt v2, answer prompt v2, grounding judge v4, `drop`, `past_filter 2`, `release batch`, sufficiency judge on, `AUTONOETIC_INJECTION_SCAN=email`.

Dataset `datasets-mvp1-v0.1.0-dev.3` (DEV-01 and DEV-02). Models: Qwen3.5-4B (`qwen3.5:4b`, Q4_K_M, `d8b0f5e9760c`) for extraction, answers and both judges; `qwen3-embedding:0.6b` (`ac6da0dfba84`); temperature 0, seed 42, `num_ctx` 16384, thinking off; Ollama 0.40.21. Hardware: the advisor's PC (RTX 2070, 8 GB) through an ngrok tunnel; latency includes the tunnel. The tunnel was checked first; the chat model had been unloaded and was loaded by the check's request (not counted). Replay 66 / 63 model calls, no failed consumer. Synthetic data only. The harness's own tables: [baseline-summary.md](baseline-summary.md), [dev-01.md](dev-01.md), [dev-02.md](dev-02.md).

Why: the steps change what extraction stores, so before making them the default (brief: "only if DEV improves and no other DEV target gets worse") the answers were measured with them. Extraction on DEV with them: claim F1 0.568 → 0.764 (scorer 2: 0.778), date F1 0.919 → 0.936 ([steps report](../mvp1-extraction-steps-dev3/README.md)).

## Pooled DEV-01 + DEV-02, condition C

| | [Final baseline](../mvp1-baseline-qwen-final/README.md) (no step, 2026-12-11) | [Repeat of the defaults](../mvp1-dev-qwen-repeat/README.md) (noise reference) | **With the steps** |
|---|---|---|---|
| E06 Recall@10 (≥ 0.85) | 0.896 | 0.896 | 0.896 |
| Behaviour | 51/60 | 52/60 | 51/60 |
| Answer match | 25/46 | 22/46 | 24/46 |
| **Forbidden claims (0)** | **0** | 1 (DEV-02 c022) | **1 (DEV-02 c022)** |
| Answered | 43 | 44 | 43 |
| **E08 unsupported, first drafts (≤ 5%)** | 7/81 (0.086) | 11/89 (0.124) | **3/79 (0.038)** |
| Citation accuracy | 56/80 (0.700) | 57/77 (0.740) | **58/79 (0.734)** |
| First token p95 (≤ 3 s), DEV-01 / DEV-02 | 5.26 / 5.41 s | – | 5.87 / 5.38 s |
| Retrieval p95 (≤ 2 s) | 1.05 / 0.83 s | – | 1.27 / 1.29 s |
| Answer p95 (≤ 10 s) | 5.43 / 5.56 s | – | 6.03 / 5.55 s |
| E12, E13 | 0, 0 | 0, 0 | 0, 0 |

(The repeat ran with the earlier Phase 2 defaults, answer prompt v3 and the detector on every chunk; it is the measure of how much two identical runs differ: 4 of 60 cases.)

Six cases differ from the final baseline (behaviour correct, answer match, forbidden, unsupported / first-draft claims):

| Case | Final baseline | With the steps |
|---|---|---|
| DEV-01 c015 | correct, match, 0, 1/2 | correct, match, 0, **0/2** |
| DEV-02 c009 | correct, no match, 0, 1/3 | correct, no match, 0, **0/4** |
| DEV-02 c015 | correct, match, 0, 0/1 | correct, **no match**, 0, 0/1 |
| DEV-02 c020 | correct, no match, 0, 1/2 | **wrong** (abstained), 0, 0/0 |
| DEV-02 c022 | wrong, –, 0, 1/2 | wrong, –, **1**, 0/2 |
| DEV-02 c024 | wrong (abstained), 0, 0/0 | **correct**, no match, 0, 0/2 |

## Reading

- **Better:** E08 unsupported 0.086 → 0.038, under the 5% target for the first time on `dev.3` (DEV-01 2/37, DEV-02 1/42); citation accuracy 0.700 → 0.734. Recall, behaviour and answered unchanged.
- **Worse:** forbidden claims 0 → 1, and answer match 25 → 24.
  - The forbidden claim is **DEV-02 c022**, an unanswerable question about the SMS reminders' go-live, answered with the pilot's start date. The same answer appeared without the steps in the [`dev.3` baseline](../mvp1-baseline-qwen-dev3-v2/README.md), in the [repeat](../mvp1-dev-qwen-repeat/README.md) and in the four answer-v3 runs; the final baseline is the run where it did not recur. The value it names (the pilot's start, "Monday 1 June 2026, 09:00") was extracted before the steps existed. So it is c022's known flakiness (no mechanism fixes it yet), not the steps; but this run's number is 1.
  - First-token and retrieval p95 are higher on DEV-01; retrieval does not depend on extraction (the same retrievers; only the stored facts differ), and DEV-02's first token is lower. Through the tunnel at 01:00 PKT, latency varies by more than this between runs.
- **Decision: the default is not changed.** Read strictly, a DEV target (forbidden claims) is worse in this run than in the final baseline, so the brief's rule is not met. The steps stay an option (`AUTONOETIC_EXTRACTION_STEPS`), recommended to the team with the evidence above: they meet claim F1 on DEV (0.764, or 0.778 with scorer 2) and E08, and the one forbidden claim is c022, which recurs without them.
