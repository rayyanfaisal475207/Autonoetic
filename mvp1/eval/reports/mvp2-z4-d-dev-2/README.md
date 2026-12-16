# Z4 (d) on DEV: E15 with relevance feedback, PERF-11, and correctness on a control set

2026-12-15 20:21–20:47 UTC. Z4's target (d) on DEV-01..03, the second attempt (the [first](../mvp2-z4-d-dev/README.md) was stopped when Z4 paused). Each world was replayed through the product with the real model (extraction from the cache of [Z4 (b)](../mvp2-z4-b-dev/README.md), 705 of 705 hits); at their moments, each DS6e reranking pair's first question was asked under C, the simulated user rated the answer's citations through `POST /feedback`, and the pair's second question was asked; the §5.5 cases were asked under C as the control set.

    uv run --env-file z4.env --package autonoetic-eval python -m autonoetic_eval.mvp2.real_model datasets/worlds/dev-01 datasets/worlds/dev-02 datasets/worlds/dev-03 --server <throwaway PostgreSQL> --chroma-url <throwaway Chroma> --cache-dir .local/z4-cache --parts answers,feedback --ask rerank,cases --conditions C --out-dir eval/reports/mvp2-z4-d-dev-2

| Field | Value |
|---|---|
| Code | `mvp2/zarsham-z4` at `da5a33a` (product code as `main` at `41ba777`; `main`'s later PR #46 changes only the web app and one backend test helper) |
| Model | Qwen3.5-4B (`qwen3.5:4b`, `d8b0f5e9760c`), `answer` and `judge` routes; `qwen3-embedding:0.6b` |
| Run | 385 steps; 110 answer and 219 judge calls, none failed; 59 ratings, all `200`; 1542 s |

**The simulated user** is R9's E15 protocol (`adapters/rerank.gold_feedback`): after the first answer, "not relevant" on each item the answer cited that no longer states the current value (graded below 2 in the pair's second state), through the API as the web app sends it. The product's reranker then reorders the second question's package from the stored feedback (`rerank_ms` recorded per answer run). Rankings are the answer's retrieved items placed in the world (`<doc>@<v>`).

## E15 (target: relevance@5 +10% with feedback, correctness unchanged; provisional): **not met**

| | DEV-01 | DEV-02 | DEV-03 | **Pooled (30 pairs)** |
|---|---|---|---|---|
| Relevance@5, first question | 0.452 | 0.512 | 0.613 | 0.526 |
| **Relevance@5, second question, with feedback** | 0.146 | 0.320 | 0.184 | **0.217** |
| Relevance@5, second question, **no feedback** (the product's own, [Z4 (c)/(e) run](../mvp2-z4-ce-dev/README.md)) | — | — | — | 0.324 |
| The gold's baseline (first ranking carried over) | 0.670 | 0.578 | 0.708 | 0.652 |

**Feedback lowers relevance@5: 0.324 → 0.217 (−33%)** against the product without feedback (scorer's own lift against the gold baseline −0.668). **Likely cause:** a rating attaches to the canonical item, the source item, which is "every chunk and version of a document" (`feedback.model.item_key`), while E15 grades each version (`syllabus@1` relevance 1, `syllabus@2` relevance 2 after a change). The simulated user rates the old version not relevant, and the same rating demotes the new version that now holds the current value: in **14 of the 28 rated pairs** the rated document is the document of a relevance-2 item. This is R9's design choice (MVP2 10), not a threshold; it goes back to R9 with this evidence. No fix was made.

## PERF-11 (reranker ≤ 300 ms, TC-PERF-07, on the target hardware): **met**

`rerank_ms` over the 60 answers to reranking questions, with this user's feedback stored (59 ratings): **p50 12.1 ms, p95 19.4 ms, max 25.1 ms**. Without feedback ([Z4 (c)/(e)](../mvp2-z4-ce-dev/README.md)) p95 was 5.6 ms. The backend runs on the evaluation laptop; the question's embedding comes from `qwen3-embedding:0.6b` on the model host, before the reranker.

## Correctness on the control set (the 63 §5.5 cases under C)

| | With this run's feedback | Without feedback ([Z4 (c)/(e)](../mvp2-z4-ce-dev/README.md)) |
|---|---|---|
| Behaviour accuracy | 0.867 | 0.883 |
| Answer match rate | 0.588 | 0.588 |
| E06 Recall@10 | 0.793 | 0.793 |
| Forbidden claims | 4 | 7 |
| Shown unsupported | 0.051 | 0.091 |

Correctness is unchanged within one case (behaviour 0.883 → 0.867, one case of 63); retrieval on the cases is identical. Two runs of the same settings differ by about that much (Z4 (a) re-run).

Files: [results.json](results.json) (every answer, its ratings and rankings).
