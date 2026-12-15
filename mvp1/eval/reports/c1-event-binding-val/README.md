# C1 step 3: event binding on VAL-01, run once (condition C)

`uv run --env-file binding.env --package autonoetic-eval python -m autonoetic_eval.baseline --throwaway val-01 --conditions C --cases --out eval/reports/c1-event-binding-val`, 2026-12-13 01:31–01:41 PKT (2026-12-12 20:31–20:41 UTC), git `49ee5eb`. Z1 step 3: the single VAL-01 run of `AUTONOETIC_ANSWER_EVENT_BINDING=dates`, after the [DEV run](../c1-event-binding-dev/README.md). Nothing was tuned on it; **only its scores, case IDs and the count of cases where the rule fired were read**, never its cases, documents or answers.

| Field | Value |
|---|---|
| Settings | as the DEV run: **event binding `dates`**, every other setting the default of the chosen MVP 1 configuration (`binding.env` = `.env` plus that line) |
| Dataset | `datasets-mvp1-v0.1.0-dev.3` (VAL-01, 167 gold spans) |
| Models | Qwen3.5-4B (`qwen3.5:4b`, Q4_K_M, `d8b0f5e9760c`); `qwen3-embedding:0.6b` (`ac6da0dfba84`); temperature 0, seed 42, `num_ctx` 16384, thinking off |
| Hardware | the advisor's PC (RTX 2070, 8 GB, Ollama 0.40.21; both models loaded, 100% GPU) through an ngrok tunnel; **latency includes the tunnel's round trip**. Health check passed before the run |
| Run health | 0 case errors; replay 61 model calls; deletions 2/2, E12 residue 0; E13 0 |
| Data | synthetic only (ADR 004); VAL-01 is calibration, run once |

Files: [baseline-summary.md](baseline-summary.md), [val-01.md](val-01.md), `val-01-cases.json`.

## Condition C against the targets, and against the record run

| Metric (target) | **VAL-01, this run** | VAL-01, [record run](../mvp1-record-baseline/README.md) (`327bc6e`) |
|---|---|---|
| E06 Recall@10 (≥ 0.85) | **0.875** | 0.875 |
| E06 MRR / nDCG@10 | 0.661 / 0.701 | 0.661 / 0.701 |
| Behaviour | 27/30 | 27/30 |
| Answer match | 15/23 | 15/23 |
| **Forbidden claims (0)** | **1** (c024) | 3 (c009, c024, c025) |
| Answered | 22 | 22 |
| E08 grounded (≥ 90%) | **94.7%** (36/38) | 100% (38/38) |
| **Unsupported claims, shown answers (≤ 5%)** | **1/36 (0.028)** | 3/38 (0.079) |
| Unsupported claims, first drafts (reported alongside) | 2/38 (0.053) | 0/38 (0.000) |
| Citation accuracy | 0.630 | 0.596 |
| E12, E13 | 0, 0 | 0, 0 |
| PERF-01 API p95 (1 s) | 221 ms | 186 ms |
| PERF-02 retrieval p95 (2 s) | 1.29 s | 1.25 s |
| **PERF-03 first token p95 (3 s)** | **5.30 s** (p50 4.33 s) | 5.40 s |
| PERF-04 answer p95 (10 s) | 5.42 s | 5.57 s |

## Reading it honestly

**The rule fired in no VAL-01 case** (no `date_for_other_event` in any case's grounding reason codes). So the fall from 3 forbidden claims to 1, and from 0.079 to 0.028 unsupported shown claims, **is not the rule's doing**: c009 and c025 did not recur in this run, and the grounding checks rejected two first-draft claims (first drafts 0/38 → 2/38) where the record run rejected none; which claims they were was not read, by the VAL rules. With the rule silent, that is run-to-run variation of the model and its judge, the kind seen on DEV-02 c022 before the rule (the judge rejected it in 5 of 15 runs). c024 recurs, as in every VAL-01 run since `dev.3`.

What VAL-01 does show about the rule: on a world it was not built on, it removed nothing, so it cost no answer; behaviour, answer match and retrieval are identical to the record run. Its failure class (a date stated for a related but different event) did not occur in this run of VAL-01; VAL-01's c009 and c024 are, by their MVP 1 description (the earlier room, the earlier dataset size), the other class ("an earlier value in an answer about the present"), which this rule leaves to the past filter by design; c025 was never described, by the VAL rules.

On this single run the shown-answer rate (0.028) is within 5%, but since the rule did not act on VAL-01, that is not evidence that the deviation is fixed there.
