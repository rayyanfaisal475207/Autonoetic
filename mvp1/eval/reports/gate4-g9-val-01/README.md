# G9: VAL-01, run once

2026-12-25, git `3b4895c` (main, with decisions D2 to D5 landed). This is decision D1: Claude runs VAL-01 once, after D2 to D8 land.

    python -m autonoetic_eval.mvp2.real_model <val-01> --server <pg> --chroma-url <chroma> --cache-dir <own cache> --parts e11,commitments,briefs,answers,graph --ask cases,forgetting,longitudinal --conditions C --out-dir eval/reports/gate4-g9-val-01
    python -m autonoetic_eval.extraction_eval <val-01> --replay eval/reports/mvp1-record-extraction/extraction-val-01.json --out eval/reports/gate4-g9-val-01/extraction-val-01.json

The model is Qwen3.5-4B through the tunnel, with a fresh cache (VAL-01 was never extracted under MVP 2). Claim F1 replays VAL-01's saved MVP 1 drafts through today's steps, as DEV-03's 0.756 was measured. Data is synthetic only (ADR 004).

**Only the scores below were read.** VAL-01's cases, documents and answers were not opened, and nothing was tuned on it. `ngrok` and `DevCache` occur in neither results file.

## Scores

VAL-01 is one world, so its answer sets are small: 21 cases, 12 forgetting questions and 12 longitudinal ones. One case moves E10 or E09 by 0.083.

| Target | DEV (round 5) | **VAL-01** | Target | State on VAL-01 |
|---|---|---|---|---|
| Claim F1 (new persona) | 0.756 (DEV-03) | **0.661** (P 0.789, R 0.569; MVP 1 0.588) | ≥ 0.75 | not met |
| Commitment F1 | 0.753 | **0.793** | ≥ 0.7 | met |
| E06 recall@10, all cases | 0.870 | **0.926** | ≥ 0.85 | met |
| E06 cross-source recall | 0.833 | **1.000** | ≥ 0.85 | met |
| E08 unsupported, cross-source | 0.000 | **0.000** | ≤ 0.05 | met |
| E08 shown unsupported, all cases | 0.024 | 0.080 | ≤ 0.05 | not met |
| Answer forbidden claims | 2 | 2 | 0 | not met |
| Behaviour accuracy | 0.917 | 1.000 | | |
| E10 | 0.694 | 0.333 | ≥ 0.8 | not met |
| E10 false premise | 0.889 | 0.333 | ≥ 0.8 | not met |
| E10 obsolete use | 0 | 0.167 | 0 | not met |
| E09 | 0.806 | 0.500 | ≥ 0.85 | not met |
| E21 correctness / traceability | 0.344 / 0.337 | 0.188 / 0.177 | ≥ 0.8 / 0.9 | not met |
| E21 forbidden claims | 0 | 0 | 0 | met |
| E11 | 0.421 | 0.400 | ≥ 0.9 | not met |
| E05 precision | 0.574–0.737 | 0.605 | ≥ 0.8 | not met |

The parts not run here are E04 (identity, decision D7), E15 (feedback, decision D8) and PERF-03 (re-accepted). Brief latency is p95 8.0 s over 8 briefs.

## Reading

- **Held on a persona never seen:**
  - retrieval: E06 0.926, and 1.000 cross-source;
  - grounding on cross-source answers (E08);
  - commitments (0.793);
  - brief forbidden claims (0).
- **Short, as on DEV:** E11, E05, E21 and claim F1. Claim F1 rose from 0.588 to 0.661 but stays under 0.75.
- **Much lower than DEV:** the answers about earlier values, E10 (0.333, against 0.694 on DEV) and E09 (0.500). VAL-01 also has an obsolete-value answer, which DEV never had. On 12 questions each, that is 4 of 12 and 6 of 12 right. It may be partly run-to-run spread, but the gap to DEV is far larger than the one or two cases G9 (j) saw between runs.

The cause can only be found by reading VAL-01's answers, and that spends it as a held-out world. Whether to do so, and to keep VAL-02 for the final check, is for the team.
