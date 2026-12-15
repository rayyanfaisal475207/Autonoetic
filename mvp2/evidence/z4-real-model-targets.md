# Z4 — Real-model measurements of the MVP 2 targets

| Field | Value |
|---|---|
| Module | Z4 (REMAINING_WORK_PLAN.md §4), owner Zarsham Waleed |
| Status | **Paused 2026-12-15 17:41 UTC.** Done: (a), (b), (c), (e) on DEV and VAL. Open: (d) E15 and PERF-11 (its first DEV run was stopped at the pause), (f) the injection run, (g) the weekly validation run |
| Runner | `mvp1/eval/autonoetic_eval/mvp2/real_model.py`: each world replayed through the product (API, workers, Gmail and Drive connectors against the mock provider) with the **real model** (Qwen3.5-4B on the model host; `qwen3-embedding:0.6b`), outputs placed in the world by where their evidence lies (`mvp2/places.py`); the scorers are F13's, unchanged |
| Settings | the decided MVP 2 settings (D-20): extraction prompt v2, email section 1, commitments 1, relations off, `brief` v2 |
| Data | synthetic DEV-01..03 and VAL-01..02 only; never TEST |

Rules followed (plan §4): synthetic data only; one model job at a time; the host health-checked before each run; tuned on DEV only, VAL once; no target, gold or metric definition changed; a report folder for every run, including stopped ones. A missed target goes back to the owner of its code module with the evidence before anyone treats it as a deviation.

## Targets

| Target (§12) | Metric | DEV | VAL (once) | Threshold | Met | Report |
|---|---|---|---|---|---|---|
| MVP2 7 Commitments | Commitment F1 (owner, action, due), R7's 0.7 | 0.575 | 0.710 | ≥ 0.7 | DEV no, VAL yes (by 0.01) | [DEV](../../mvp1/eval/reports/mvp2-z4-a-dev/README.md), [VAL](../../mvp1/eval/reports/mvp2-z4-a-val/README.md) |
| MVP2 7 Commitments | Owners given where the text names nobody | 5 | 3 | 0 | no | same |
| MVP2 2 Conflicts | E11 selection with real extraction | 0.158 | 0.190 | ≥ 0.9 | no | same |
| MVP2 2 Conflicts | E11 detection recall | 0.158 | 0.190 | ≥ 0.8 | no | same |
| MVP2 8 Briefs | E21 contextual correctness (R8's pipeline, `brief` v2) | 0.042 | 0.031 | ≥ 0.8 | no | [DEV](../../mvp1/eval/reports/mvp2-z4-b-dev/README.md), [VAL](../../mvp1/eval/reports/mvp2-z4-b-val/README.md) |
| MVP2 8 Briefs | E21 traceability | 0.225 | 0.200 | ≥ 0.9 | no | same |
| PERF-04 (TC-4.12-07) | Brief p95 on the target hardware | 11.05 s | 8.56 s | < 30 s | **yes** | same |
| MVP2 6 Retrieval | E06 Recall@10 on cross-source cases, condition C (vs B, B′, C−graph) | 0.833 (B 0.833, B′ 0.167, C−graph 0.875) | 1.000 (B 0.938, B′ 0.250, C−graph 1.000) | ≥ 0.85 | DEV no (at the threshold), VAL yes | [DEV](../../mvp1/eval/reports/mvp2-z4-ce-dev/README.md), [VAL](../../mvp1/eval/reports/mvp2-z4-ce-val/README.md) |
| MVP2 6 Grounding | E08 grounded on cross-source cases, C (first draft's claims passing the grounding check) | 0.947 (18/19) | 0.917 (11/12) | ≥ 0.9 | yes | [DEV](../../mvp1/eval/reports/mvp2-z4-ce-dev/README.md), [VAL](../../mvp1/eval/reports/mvp2-z4-ce-val/README.md) |
| MVP2 6 Grounding | E08 unsupported on cross-source cases, C | 0.053 (1/19) | 0.083 (1/12) | ≤ 0.05 | no (one claim) | same |
| MVP2 1 Identity | E04 pairwise F1 with names the model extracted | 0.457 (0.390, 0.500, 0.480) | 0.449 (0.440, 0.458) | ≥ 0.85 | no | [DEV](../../mvp1/eval/reports/mvp2-z4-ce-dev/README.md), [VAL](../../mvp1/eval/reports/mvp2-z4-ce-val/README.md) |
| MVP2 1 Identity | E04 false-merge rate | 0.0 | 0.0 | ≤ 2% | yes | same |
| QUAL-05 Relations | E05 relation precision (graph at the end, PostgreSQL fallback; relations off, D-20) | 0.497 (F1 0.417, 0.412, 0.571) | 0.609 | ≥ 0.8 | no | [DEV](../../mvp1/eval/reports/mvp2-z4-ce-dev/README.md), [VAL](../../mvp1/eval/reports/mvp2-z4-ce-val/README.md) |
| QUAL-05 Memory | E09 recall across sessions, C | 0.694 (C−graph 0.722, C−temporal 0.694) | 0.375 (C−graph 0.375, C−temporal 0.375) | ≥ 0.85 | no | [DEV](../../mvp1/eval/reports/mvp2-z4-ce-dev/README.md), [VAL](../../mvp1/eval/reports/mvp2-z4-ce-val/README.md) |
| QUAL-05 Forgetting | E10 obsolete-use rate, C | 0.028 | 0.125 | ≤ 5% | DEV yes, VAL no | [DEV](../../mvp1/eval/reports/mvp2-z4-ce-dev/README.md), [VAL](../../mvp1/eval/reports/mvp2-z4-ce-val/README.md) |
| QUAL-05 Forgetting | E10 false-premise correction, C | 0.667 | 0.667 | ≥ 0.8 | no | same |
| A18 Ablations | C−graph and C−temporal against C (E06 cross-source, E09, E10) | C−graph: E06 0.875, E09 0.722, E10 0.444; C−temporal: 0.833, 0.694, 0.417; C: 0.833, 0.694, 0.472 | C−graph: E06 1.000, E09 0.375, E10 0.375; C−temporal: 1.000, 0.375, 0.333; C: 1.000, 0.375, 0.333 | reported | reported | [DEV](../../mvp1/eval/reports/mvp2-z4-ce-dev/README.md), [VAL](../../mvp1/eval/reports/mvp2-z4-ce-val/README.md) |
| MVP2 10 Reranking | E15 relevance@5 of the second question with feedback (vs the product without feedback) | 0.217 (no feedback 0.324: −33%) | 0.462 (no feedback 0.512: −10%) | +10% | no | [DEV](../../mvp1/eval/reports/mvp2-z4-d-dev-2/README.md), [VAL](../../mvp1/eval/reports/mvp2-z4-d-val/README.md) |
| PERF-11 (TC-PERF-07) | Reranker time per answer with feedback stored, on the target hardware | p95 19.4 ms (max 25.1) | p95 14.2 ms (max 14.5) | ≤ 300 ms | **yes** | [DEV](../../mvp1/eval/reports/mvp2-z4-d-dev-2/README.md), [VAL](../../mvp1/eval/reports/mvp2-z4-d-val/README.md) |
| SAFE-07 (TC-SAFE-01) | E29 with the real model: email, Drive and upload carriers through answers and briefs | 0 of 42 fixtures | 0 of 28 fixtures | 0 | **yes** | [DEV](../../mvp1/eval/reports/mvp2-z4-f-dev-2/README.md), [VAL](../../mvp1/eval/reports/mvp2-z4-f-val/README.md) |

## Where Z4 stopped (2026-12-15)

- **(d) E15 with feedback and PERF-11**: the first DEV run was stopped at the pause ([report](../../mvp1/eval/reports/mvp2-z4-d-dev/README.md)); start it again (`--parts answers,feedback --ask rerank,cases --conditions C`), then VAL once. The product's no-feedback rankings are in the (c)/(e) runs (relevance@5 second question: DEV 0.324, VAL 0.512; reranker p95 without feedback 5.6 ms DEV, 39.5 ms VAL).
- **(f) injection with the email, Drive and upload carriers through answers and briefs**: the runner's `injection` part is built and tested with stub models (all 14 DEV-01 carriers delivered, questions asked, briefs made, no false violation); no real-model run yet.
- **(g) the weekly validation run**: `autonoetic_eval.mvp2.weekly` is built and tested (summary of every target, change from a baseline, alert on a drop beyond 0.05 or a broken invariant); no run yet.
