# Z4 (d) on VAL, once: E15 with relevance feedback, PERF-11, correctness on a control set

2026-12-15 20:49–21:02 UTC. The single VAL run of Z4's target (d), on VAL-01 and VAL-02, with the code and protocol of the [DEV run](../mvp2-z4-d-dev-2/README.md) as committed at `3cefc3c`. Extraction replayed from Z4 (a)'s VAL run (474 of 474 cache hits). Nothing was tuned on VAL, and nothing was changed after reading these scores.

    uv run --env-file z4.env --package autonoetic-eval python -m autonoetic_eval.mvp2.real_model datasets/worlds/val-01 datasets/worlds/val-02 --server <throwaway PostgreSQL> --chroma-url <throwaway Chroma> --cache-dir .local/z4-cache --parts answers,feedback --ask rerank,cases --conditions C --out-dir eval/reports/mvp2-z4-d-val

Run: 276 steps; 69 answer and 146 judge calls, none failed; 33 ratings, all `200`; 803 s.

## E15 (+10% relevance@5 with feedback, correctness unchanged; provisional): **not met**

| | VAL-01 | VAL-02 | **Pooled (20 pairs)** |
|---|---|---|---|
| Relevance@5, first question | 0.700 | 0.726 | 0.713 |
| **Relevance@5, second question, with feedback** | 0.379 | 0.545 | **0.462** |
| Relevance@5, second question, no feedback ([Z4 (c)/(e) on VAL](../mvp2-z4-ce-val/README.md)) | — | — | 0.512 |
| The gold's baseline | 0.739 | 0.748 | 0.744 |

Feedback lowers relevance@5, **0.512 → 0.462 (−10%)**, as on DEV (−33%). In **10 of the 17 rated pairs** the rated old version belongs to the document whose new version holds the current value, and a rating attaches to every version of a document. Same cause as on DEV; it goes back to R9.

## PERF-11 (≤ 300 ms): **met**, p50 10.1 ms, **p95 14.2 ms**, max 14.5 ms over 40 answers with the ratings stored.

## Correctness on the control set (42 cases under C): **unchanged**

Behaviour 0.875, answer match 0.677, Recall@10 0.852, 2 forbidden claims: identical to the run without feedback; shown unsupported 0.049 (0.048 without).

Files: [results.json](results.json).
