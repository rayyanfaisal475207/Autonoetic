# Z4 (b) on DEV, diagnostic re-run: same scores, where the brief items went

2026-12-15 15:14–15:27 UTC. The [DEV briefs run](../mvp2-z4-b-dev/README.md) again, with two changes to the runner, neither to a score: the pooled block is built without the bug that overwrote it, and each brief records where the items the gold requires were stored (`where` in [results.json](results.json): the project entity the brief chose, how many facts have it as subject, and for each required item the stored facts that state its value, with their subject, predicate and qualifier).

    uv run --env-file z4.env --package autonoetic-eval python -m autonoetic_eval.mvp2.real_model datasets/worlds/dev-01 datasets/worlds/dev-02 datasets/worlds/dev-03 --server <throwaway PostgreSQL> --chroma-url <throwaway Chroma> --cache-dir .local/z4-cache --parts briefs --out-dir eval/reports/mvp2-z4-b-dev-rerun

The extraction was replayed from the DEV run's cache (705 of 705 calls hit; 721 s for the three worlds instead of about an hour); the 25 brief calls went to the model again.

## Result

Every per-world E21 score is identical to the DEV run's. Pooled: correctness 0.042, traceability 0.225, change recall 0.200, contradiction recall 0.000, commitment F1 0.131, 6 forbidden claims, 0 misattributions, missing access 0.833, on time 1.0. Brief latency p50 4.91 s, **p95 11.18 s** (DEV run 11.05 s), max 11.8 s.

## Where the required items went

| Where the required value was stored | Items (of 70) |
|---|---|
| Under another subject than the brief's project | 51 |
| Not stored with the gold value | 10 |
| Under the brief's project | 9 |

Project entity each brief resolved to, with the number of facts that have it as subject:

| World | Briefs with a project | Projects (facts) |
|---|---|---|
| DEV-01 | 4 of 8 | CS-401 (4), CS-403 (2) |
| DEV-02 | **0 of 8** | — |
| DEV-03 | 8 of 8 | DS-610 Applied Machine Learning (5), DS-610 (1–2), DS-630 Data Visualisation (3), dissertation (1), Route Delay Dashboard (5) |

DS-610 resolving to two different entities ("DS-610" and "DS-610 Applied Machine Learning") in different briefs is the unmerged course name again. Analysis: [the DEV run](../mvp2-z4-b-dev/README.md).
