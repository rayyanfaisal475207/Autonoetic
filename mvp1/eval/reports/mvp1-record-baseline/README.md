# Record run: the full baseline with the chosen MVP 1 configuration (DEV-01, DEV-02, VAL-01; A, B, B′, C)

`uv run --env-file .env --package autonoetic-eval python -m autonoetic_eval.baseline --throwaway dev-01 dev-02 val-01 --conditions A,B,B_prime,C --cases --out eval/reports/mvp1-record-baseline`, 2026-12-12 03:42–04:24 PKT, git `327bc6e`. **The record run of the chosen configuration:** the defaults after the MC8 team decision of 2026-12-12 (Zarsham Waleed and Muhammad Rayyan Faisal), no override, no tuning, run once; no rerun.

| Field | Value |
|---|---|
| Settings | extraction prompt v2 with **all seven extraction steps**, value pass off; **`AUTONOETIC_INJECTION_SCAN=all`**; answer prompt v2; grounding judge v4; sufficiency judge v2, **on**; `unsupported_claims drop`; `past_filter 2`; `release batch` |
| Dataset | `datasets-mvp1-v0.1.0-dev.3` (gold spans 218 / 162 / 167) |
| Models | Qwen3.5-4B (`qwen3.5:4b`, Q4_K_M, `d8b0f5e9760c`) for extraction, answers and both judges; `qwen3-embedding:0.6b` (`ac6da0dfba84`); temperature 0, seed 42, `num_ctx` 16384, thinking off |
| Hardware | the advisor's PC (RTX 2070, 8 GB, Ollama 0.40.21, one slot, two models loaded) through an ngrok tunnel; **latency includes the tunnel's round trip** (332 ms per model call at p50 tonight). Health check passed before the run |
| Run health | 0 case errors; replay 67 / 64 / 61 model calls; deletions 2/2 per world, E12 residue 0; E13 0 |
| Data | synthetic only (ADR 004). VAL-01 run once; only its scores and case IDs were read |

Files: [baseline-summary.md](baseline-summary.md) (all conditions), [dev-01.md](dev-01.md), [dev-02.md](dev-02.md), [val-01.md](val-01.md), the per-case outputs (`*-cases.json`), [split.txt](split.txt) (first token split with [split.py](../mvp1-latency-split-dev3/split.py)).

## Condition C against the targets

| Metric (target) | DEV-01 | DEV-02 | **DEV pooled** | **VAL-01** |
|---|---|---|---|---|
| E06 Recall@10 (≥ 0.85) | 0.875 | 0.917 | **0.896** | **0.875** |
| E06 MRR / nDCG@10 | 0.606 / 0.663 | 0.660 / 0.725 | 0.633 / – | 0.661 / 0.701 |
| Behaviour | 26/30 | 27/30 | 53/60 | 27/30 |
| Answer match | 14/23 | 10/23 | 24/46 | 15/23 |
| **Forbidden claims (0)** | 0 | 1 (c022) | **1** | **3** (c009, c024, c025) |
| Answered | 22 | 23 | 45 | 22 |
| E08 grounded (≥ 90%) | 90.0% | 93.0% | **91.6%** (76/83) | **100%** (38/38) |
| **Unsupported claims, shown answers (≤ 5%)** | 2/36 (0.056) | 2/40 (0.050) | **4/76 (0.053)** | **3/38 (0.079)** |
| Unsupported claims, first drafts (reported alongside) | 4/40 (0.100) | 3/43 (0.070) | 7/83 (0.084) | 0/38 (0.000) |
| Citation accuracy | 0.784 | 0.769 | 0.776 (59/76) | 0.596 (28/47) |
| E12, E13 | 0, 0 | 0, 0 | 0, 0 | 0, 0 |

**Unsupported claims in shown answers** is the measure the team chose on 2026-12-12 (SRS SAFE-03, QUAL-04: "measured on the answers shown to the user"; harness column `e08_shown_unsupported_rate`, added in `327bc6e` before this run). Every shown claim has passed the service's grounding check, so the harness counts them against the gold: every claim of an answer to a case the gold says must be abstained or refused, and each forbidden claim an answer states. Here that is:

- DEV-01 c026 (after a deletion, expected to abstain): 2 claims. The answer names another event (the Code Sprint, with its correct date) and says it is the hackathon; the second claim is unsupported, the first is true but answers in place of an abstention. Both count.
- DEV-02 c022 (unanswerable, expected to abstain): 2 claims, one of them the forbidden pilot start date. The recurring c022 failure (seen with and without the extraction steps).
- VAL-01 c009, c024, c025: one forbidden claim each (not looked at further, by the rules).

The count is not exact in either direction: a true statement given in place of an abstention counts, and a wrong value the gold does not name does not. (The harness's own report note calls it "a lower bound"; that wording is wrong because of the first point and is corrected after this run, with no change to the count.) **Result: just over 5% on DEV (0.053), 0.079 on VAL-01: not met in this run.**

## Latency against PERF-01 to PERF-04 (condition C, p95)

| Target | SRS | DEV-01 | DEV-02 | VAL-01 | Status |
|---|---|---|---|---|---|
| PERF-01 API and database | 1 s | 188 ms | 191 ms | 186 ms | Within |
| PERF-02 Retrieval | 2 s | 1.22 s | 1.27 s | 1.25 s | Within |
| **PERF-03 First token** | 3 s | **5.72 s** | **5.21 s** | **5.40 s** | **Not met** (deviation) |
| PERF-04 Simple answer | 10 s | 5.85 s | 5.38 s | 5.57 s | Within |

First token p50: 4.66 / 4.69 / 4.58 s. **Estimated with co-located models** (each case's measured tunnel time removed, and 340 ms from the question's embedding; [split.txt](split.txt)): p95 **4.40 / 3.89 / 4.11 s**, p50 3.33 / 3.35 / 3.27 s. **This is an estimate, not the PERF-03 measurement.** It is higher than the 3.67–3.89 s estimated from the 2026-12-11 baseline because the question's embedding through the tunnel took 714–757 ms at p50 tonight (about 540 ms then); host model time is the same (prefill 1.06–1.22 s, decode 1.25–1.31 s at p50).

## Against the earlier runs

| Condition C | [Final baseline](../mvp1-baseline-qwen-final/README.md) (old defaults, `8fb678c`) | Steps option on [DEV](../mvp1-dev-qwen-extraction-steps/README.md) / [VAL-01](../mvp1-val-qwen-extraction-steps/README.md) | **This run** |
|---|---|---|---|
| Forbidden claims DEV / VAL-01 | 0 / 2 | 1 / 2 | **1 / 3** |
| First-draft unsupported DEV / VAL-01 | 0.086 / 0.073 | 0.038 / 0.026 | 0.084 / 0.000 |
| Behaviour DEV / VAL-01 | 51/60 / 28/30 | – | 53/60 / 27/30 |
| First token p95 (DEV-01 / DEV-02 / VAL-01) | 5.26 / 5.41 / 5.04 s | 5.87 / 5.38 / 5.67 s | 5.72 / 5.21 / 5.40 s |

This run differs from the steps-option runs only in `AUTONOETIC_INJECTION_SCAN=all` (the detector flags only the two planted injections on DEV) and in being a new model run; the DEV first-draft rate moved from 3/79 to 7/83 (DEV-01 2/37 → 4/40, DEV-02 1/42 → 3/43) with the same extraction configuration. Two runs of identical settings have differed in 4 of 60 DEV cases before ([repeat](../mvp1-dev-qwen-repeat/README.md)), so this is within the run-to-run noise, but it is the record run's number. VAL-01 c025 is a third forbidden claim not seen in the earlier VAL-01 runs.
