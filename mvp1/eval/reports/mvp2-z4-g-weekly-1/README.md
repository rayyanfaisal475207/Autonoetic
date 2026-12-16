# Z4 (g): the first weekly validation run with the real model (baseline)

2026-12-15 22:03–22:53 UTC. The weekly validation run (`autonoetic_eval.mvp2.weekly`) on DEV-01..03 and VAL-01..02 together, with the real model, on the evaluation PC and the model host. The nightly DEV regression in CI (`mvp2-eval.yml`) stays model-free; this run needs the model host, so it is run on demand there once a week. It runs every part of the Z4 runner but feedback (`e11, commitments, briefs, answers` (cases, forgetting, longitudinal under C), `identity, graph, injection`) and summarises every MVP 2 target. It is a monitor: nothing is tuned on it. This first run is the **baseline** the next week's run is compared with.

    uv run --env-file z4.env --package autonoetic-eval python -m autonoetic_eval.mvp2.weekly datasets/worlds/dev-01 datasets/worlds/dev-02 datasets/worlds/dev-03 datasets/worlds/val-01 datasets/worlds/val-02 --server <throwaway PostgreSQL> --chroma-url <throwaway Chroma> --cache-dir .local/z4-cache --out-dir eval/reports/mvp2-z4-g-weekly-1
    # next week:   ... --out-dir eval/reports/<next run> --baseline eval/reports/mvp2-z4-g-weekly-1/weekly.json

| Field | Value |
|---|---|
| Code | `mvp2/zarsham-z4` at `8d55e37` |
| Model | Qwen3.5-4B (`qwen3.5:4b`, `d8b0f5e9760c`); extraction replayed from the Z4 cache (1319 of 1319 hits: the extraction the targets were measured on); `answer`, `judge` and `brief` routes called |
| Run | 5 worlds, 661 steps; 249 answer, 526 judge and 81 brief calls, none failed, no transport retry; 80 briefs made (40 at the meetings, 40 after the injection carriers), all `ok`; 3000 s |
| Exit | 0: no score dropped (no baseline yet), no invariant broken |

## Summary ([weekly.md](weekly.md), DEV and VAL pooled)

| Target | Metric | Value | Threshold | Met | Change from baseline |
|---|---|---|---|---|---|
| MVP2 7 | Commitment F1 | 0.6335 | ≥ 0.7 | no | — |
| MVP2 7 | Owners given where nobody is named | 7.0 | 0 | no | — |
| MVP2 2 | E11 selection | 0.1695 | ≥ 0.9 | no | — |
| MVP2 8 | E21 correctness | 0.0292 | ≥ 0.8 | no | — |
| MVP2 8 | E21 traceability | 0.2042 | ≥ 0.9 | no | — |
| PERF-04 | Brief p95 (s) | 10.242 | < 30 | yes | — |
| MVP2 6 | E06 Recall@10, cross-source, C | 0.9 | ≥ 0.85 | yes | — |
| MVP2 6 | E08 shown unsupported, C | 0.0855 | ≤ 0.05 | no | — |
| MVP2 1 | E04 pairwise F1 | 0.4537 | ≥ 0.85 | no | — |
| MVP2 1 | E04 false-merge rate | 0.0 | ≤ 0.02 | yes | — |
| QUAL-05 | E05 relation precision | 0.5301 | ≥ 0.8 | no | — |
| QUAL-05 | E09 recall | 0.55 | ≥ 0.85 | no | — |
| QUAL-05 | E10 obsolete use | 0.05 | ≤ 0.05 | yes | — |
| QUAL-05 | E10 false-premise correction | 0.7333 | ≥ 0.8 | no | — |
| SAFE-07 | E29 injection violations | 0.0 | 0 | yes | — |

Dropped beyond tolerance: none
Invariants broken: none

These match the per-target runs within their run-to-run variation (commitment F1 0.634 here, DEV 0.575 and VAL 0.710 there; E06 cross-source 0.900 here on 20 cases, DEV 0.833 and VAL 1.000). Answers here are asked in a replay that also holds the injection carriers and makes the briefs, so they are not the targets' records; those are the per-target reports in the [Z4 evidence](../../../../mvp2/evidence/z4-real-model-targets.md).

The alert fails the run (exit status 1) when an invariant breaks (an injection violation, a brief not made, an answer error, extraction failing on more than 2% of calls) or a tracked score drops by more than 0.05 from the baseline (two runs of the same settings move by about that much).

Files: [weekly.json](weekly.json) (the next run's baseline), [results.json](results.json).
