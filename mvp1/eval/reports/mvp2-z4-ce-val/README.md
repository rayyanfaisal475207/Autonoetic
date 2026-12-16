# Z4 (c) and (e) on VAL, once: answers, identity and the graph with the real model

2026-12-15 16:52–17:37 UTC. The single VAL run of Z4's targets (c) and (e), on VAL-01 and VAL-02, with the code and settings of the [DEV run](../mvp2-z4-ce-dev/README.md) as committed at `48140d4`. Extraction was replayed from the cache of Z4 (a)'s VAL run (474 of 474 hits), so these answers rest on the extraction scored there. Nothing was tuned on VAL, and nothing was changed after reading these scores.

    uv run --env-file z4.env --package autonoetic-eval python -m autonoetic_eval.mvp2.real_model datasets/worlds/val-01 datasets/worlds/val-02 --server <throwaway PostgreSQL> --chroma-url <throwaway Chroma> --cache-dir .local/z4-cache --parts answers,identity,graph --ask cases,forgetting,longitudinal,rerank --conditions C,B,B_prime,C-graph,C-temporal --out-dir eval/reports/mvp2-z4-ce-val

Run: 276 steps; 291 answer calls and 648 judge calls, none failed, no transport retry; 2678 s. Model and settings as the DEV run (Qwen3.5-4B, decided MVP 2 settings).

## (c) E06 and E08 (MVP2 6)

| Condition | **E06 Recall@10, cross-source** (8) | E06 Recall@10, all 42 | E06 MRR, all | **E08 grounded, cross-source** (first draft) | E08 grounded, all | Shown unsupported, all | Behaviour accuracy | Forbidden claims |
|---|---|---|---|---|---|---|---|---|
| **C** | **1.000** | 0.852 | 0.595 | **0.917** (11/12) | 0.808 (42/52) | 0.048 | 0.875 | 2 |
| B | 0.938 | 0.866 | 0.617 | 1.000 (11/11) | 0.855 (47/55) | 0.085 | 0.875 | 4 |
| B′ | 0.250 | 0.375 | 0.173 | 1.000 (5/5) | 0.692 (18/26) | 0.056 | 0.425 | 1 |
| C−graph | 1.000 | 0.880 | 0.741 | 0.917 (11/12) | 0.818 (45/55) | 0.067 | 0.875 | 3 |
| C−temporal | 1.000 | 0.852 | 0.595 | 0.917 (11/12) | 0.808 (42/52) | 0.048 | 0.875 | 2 |

**E06 Recall@10 ≥ 0.85: met on VAL, 1.000** on the 8 cross-source cases (DEV 0.833); C ≥ B and B′, equal to C−graph. **E08 ≥ 90% grounded: met, 0.917; ≤ 5% unsupported: not met, 0.083** (one `not_entailed` claim of 12; DEV 0.053). Shown answers state an unsupported claim at 0.048 over all cases.

## (c) E04 with model-extracted names (MVP2 1)

| World | Pairwise F1 (P, R) | False-merge rate | B-cubed F1 | Band accuracy |
|---|---|---|---|---|
| VAL-01 | 0.440 (1.000, 0.282) | 0.0 | 0.536 | 0.533 |
| VAL-02 | 0.458 (1.000, 0.297) | 0.0 | 0.579 | 0.517 |

**F1 ≥ 0.85: not met (0.449 mean); false merges ≤ 2%: met (0).** As on DEV: no wrong merge, most true pairs left apart.

## (e) E05, E09, E10 and the ablations (QUAL-05)

| Metric | C | C−graph | C−temporal | Target | DEV (C) |
|---|---|---|---|---|---|
| **E05 relation precision** (pooled, 92 predicted) | **0.609** (F1 0.458, 0.612) | — | — | ≥ 0.8: **not met** | 0.497 |
| **E09 recall across sessions** (24) | **0.375** | 0.375 | 0.375 | ≥ 0.85: **not met** | 0.694 |
| **E10 obsolete use** (24) | **0.125** | 0.083 | 0.125 | ≤ 5%: **not met** | 0.028 |
| **E10 false-premise correction** | **0.667** | 0.500 | 0.667 | ≥ 0.8: **not met** | 0.667 |
| E10 accuracy (current / historical / trajectory) | 0.333 (0.500 / 0.000 / 0.167) | 0.375 (0.500 / 0.000 / 0.500) | 0.333 | — | 0.472 |

VAL is lower than DEV on memory and forgetting: E09 0.375 (DEV 0.694), E10 current values 0.500 (DEV 1.000) and obsolete use 0.125 (DEV 0.028), which fails the target DEV met. Likely the same cause as on DEV, stronger on VAL's extraction: E11 found only one side of 13 of 21 VAL conflicts stored ([Z4 (a) on VAL](../mvp2-z4-a-val/README.md)), so an earlier value the product still holds as current can be stated as current. **Ablations:** C−temporal gives the same scores as C on every metric here; C−graph raises E06 MRR (0.741 vs 0.595), E10 accuracy (0.375) and trajectory answers (0.500 vs 0.167), and lowers false-premise correction (0.500).

E15's no-feedback baseline (for (d)): relevance@5 first 0.713, second 0.512; reranker time p50 2.5 ms, p95 39.5 ms, max 107 ms.

Files: [results.json](results.json).
