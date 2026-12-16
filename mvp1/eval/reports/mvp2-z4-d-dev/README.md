# Z4 (d) on DEV, first attempt: stopped (Z4 paused)

2026-12-15 17:39–17:41 UTC. The first run of Z4's target (d), E15 with relevance feedback through the product (MVP2 10): DEV-01..03 replayed with the real model (extraction from the cache), each reranking pair's first question asked under C, "not relevant" posted through `POST /feedback` on every cited item that no longer states the current value, then the second question asked; the §5.5 cases under C as the control set for "correctness unchanged". **Stopped by hand at step 29 of 128 of DEV-01** (the first of three worlds), when Z4 was paused on 2026-12-15. No score was produced.

    uv run --env-file z4.env --package autonoetic-eval python -m autonoetic_eval.mvp2.real_model datasets/worlds/dev-01 datasets/worlds/dev-02 datasets/worlds/dev-03 --server <throwaway PostgreSQL> --chroma-url <throwaway Chroma> --cache-dir .local/z4-cache --parts answers,feedback --ask rerank,cases --conditions C --out-dir eval/reports/mvp2-z4-d-dev

| Field | Value |
|---|---|
| Code | `mvp2/zarsham-z4` at `b42034d` |
| Model | Qwen3.5-4B (`qwen3.5:4b`), `answer` and `judge` routes; extraction replayed from the cache |
| Progress | 10 questions asked (the first questions of DEV-01's reranking pairs), 12 feedback ratings posted, all `200`; no second question asked, so no ranking after feedback |

The plumbing worked as far as it went: answers, ratings through the API, and the reranker reading them. The run is to be started again from the beginning when Z4 resumes (the extraction cache makes the replay itself quick). The product's no-feedback rankings it will be compared with are in [Z4 (c) and (e) on DEV](../mvp2-z4-ce-dev/README.md) (relevance@5 of the second question 0.324 with C).
