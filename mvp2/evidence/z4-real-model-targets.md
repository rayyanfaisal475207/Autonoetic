# Z4 — Real-model measurements of the MVP 2 targets

| Field | Value |
|---|---|
| Module | Z4 (REMAINING_WORK_PLAN.md §4), owner Zarsham Waleed |
| Status | **Done 2026-12-15** (paused once, resumed): every target measured on DEV, then on VAL once; the first weekly validation run recorded as the baseline. Missed targets go back to their code modules' owners with the evidence (below) |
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
| Weekly validation (Z4 g) | Real-model weekly run on DEV-01..03 + VAL-01..02, every target, alert on a drop > 0.05 or a broken invariant | first run (baseline): every part ran, no invariant broken | | runs, alerts | **yes** | [weekly 1](../../mvp1/eval/reports/mvp2-z4-g-weekly-1/README.md) |

## Open, and where each goes

- **Fact identity across sources and extraction recall** (E11, E21, E10 history, E09, E05): the model stores one fact under different subjects or qualifiers in different sources, or misses the second source's value; R8's brief gathers by project and 13 of 24 DEV briefs resolved no project. Back to R4, R8 and Z2's prompts; R3 for the unmerged course names.
- **Commitment owners named where the text names nobody** (DEV 5, VAL 3): commitments v1's owner confidence. Commitments v2 is the team's option (D-20).
- **E15**: a rating attaches to every version of a document, so rating an old version demotes the current one. Back to R9.
- **E04 F1**: the open team decision on the target; calibration on VAL in MVP2 9.
- **E08 unsupported** (one claim each on DEV and VAL) and **E06 on DEV** (0.833): at the threshold.
- **Not measured here:** E21's counterfactual variants (Gmail disconnected, deadline changed, namesake) through R8's pipeline (one replay can't change what is connected; Z3 measured them on gold packs); MC7's `prompt` check with the real model (the real-model runner doesn't record prompts; MC7's model-free suite checks it in CI); E16 trust calibration (needs real convincing ratings).
- **Paused and resumed** on 2026-12-15: the stopped (d) run keeps its folder ([first attempt](../../mvp1/eval/reports/mvp2-z4-d-dev/README.md)); `main`'s PR #46, merged meanwhile, changes only the web app and one backend test helper, so the product under test is unchanged.
