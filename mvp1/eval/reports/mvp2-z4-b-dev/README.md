# Z4 (b) on DEV: E21 through R8's pipeline with `brief` v2, and brief p95

2026-12-15 14:15–15:13 UTC. DEV-01..03 replayed through the product with the real extraction model, and "Prepare me" pressed on each base meeting scenario's calendar event at its delivery time (T−2 h), through `POST /briefs` as the web app sends it: R8's pipeline (gather, compose, revalidate) with **`brief` v2** on the real model (the default since 2026-12-15), then `GET /briefs/{id}` scored with E21. The [diagnostic re-run](../mvp2-z4-b-dev-rerun/README.md) replayed the same extraction from the cache, gave identical scores, and recorded where each required item was stored.

    uv run --env-file z4.env --package autonoetic-eval python -m autonoetic_eval.mvp2.real_model datasets/worlds/dev-01 datasets/worlds/dev-02 datasets/worlds/dev-03 --server <throwaway PostgreSQL> --chroma-url <throwaway Chroma> --cache-dir .local/z4-cache --parts briefs --out-dir eval/reports/mvp2-z4-b-dev

| Field | Value |
|---|---|
| Code | `mvp2/zarsham-z4` at `c9343c9` with the uncommitted briefs part of the runner (committed with this report) |
| Model | Qwen3.5-4B (`qwen3.5:4b`, `d8b0f5e9760c`): the `extraction` route and the `brief` route (temperature 0, seed 42, `num_ctx` 16384, thinking off, `max_tokens` 2048); embeddings `qwen3-embedding:0.6b` |
| Settings | decided MVP 2 settings (D-20): extraction prompt v2, email section 1, commitments 1, relations off; `AUTONOETIC_BRIEF_PROMPT_VERSION=2` |
| Hardware | the model host (RTX 2070 8 GB) through the evaluation tunnel; the backend (API, workers, pipeline) on the evaluation laptop |
| Run | 385 steps, none rejected; 705 extraction calls (none cached: the address tag changed), 25 brief calls, none failed; 24 briefs, all `ok`, all `generation_mode: model` |

## How it is measured

The brief adapter (R10's `adapters/brief.py`, unchanged) reads `GET /briefs/{id}` into E21's shape. The runner's lookup places each citation, fact version, entity and commitment in the world by where its evidence lies (`mvp2/places.py`): a fact version's value is the world statement it states, else its own text; a commitment placed as a world commitment is given the world's words for its action. Only the base instance of each scenario is briefed: the counterfactual variants (Gmail disconnected, deadline changed, namesake attendee) change what is connected, which one replay cannot do; Z3's scorecard measured all four variants on gold packs. Latency is the wall time of `POST /briefs` (gather, the model call, grounding, revalidation and storage), on the evaluation laptop with the model on the host.

## Result: E21 (targets: correctness ≥ 0.8, traceability ≥ 0.9, change recall ≥ 0.8, contradiction recall ≥ 0.8, forbidden claims 0; provisional): **not met**

| World | Briefs | **Correctness** | Traceability | Source P / R | Commitment F1 | Change recall | Contradiction recall | Missing access | On time | Forbidden claims | Misattributions | Latency p50 / p95 (s) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| DEV-01 | 8 | 0.000 | 0.211 | 0.423 / 0.569 | 0.245 | 0.250 | 0.000 | 0.875 | 1.0 | 5 | 0 | 5.97 / 13.21 |
| DEV-02 | 8 | 0.000 | 0.171 | 0.390 / 0.567 | 0.130 | 0.000 | 0.000 | 0.875 | 1.0 | 1 | 0 | 4.40 / 6.01 |
| DEV-03 | 8 | 0.125 | 0.293 | 0.528 / 0.651 | 0.040 | 0.333 | 0.000 | 0.750 | 1.0 | 0 | 0 | 5.15 / 7.20 |
| **Pooled** | 24 | **0.042** | 0.225 | 0.447 / 0.595 | 0.131 | 0.200 | 0.000 | 0.833 | 1.0 | **6** | 0 | **4.54 / 11.05** |

(This run's `results.json` holds a wrong `pooled` block, a runner bug since fixed: a loop variable overwrote it. The pooled row above is the [re-run](../mvp2-z4-b-dev-rerun/README.md)'s, whose per-world scores are identical to this run's.)

**Brief p95 (PERF-04, < 30 s): met**, 11.05 s (max 13.2 s), of which the brief model call is 4–6 s on average per world.

## Why E21 is low: the facts never reach R8's slots

R8 gathers a meeting's facts by its project: the facts whose subject is the project entity the meeting resolves to. The re-run recorded, for each of the 70 items the gold requires:

| Where the required value was stored | Items |
|---|---|
| **Under another subject** than the brief's project | 51 |
| Not stored with the gold value at all | 10 |
| Under the brief's project | 9 |

And **13 of the 24 briefs resolved no project at all** (every DEV-02 brief), so they had no project facts to gather. Examples (DEV-01): the FYP's deadlines are stored with the event itself as subject ("Final report submission" `event_time`, "Proposal defence" `event_time`), not the FYP; CS-401's instructor is stored on "CS-401 Machine Learning" while the meeting resolves to the entity "CS-401" (two entities for one course, not merged); CS-401's midterm weight is stored on "Ali Khan". Z3's scorecard, with packs built from the gold, scored correctness 0.808 with the same prompt: the prompt is not what fails here.

This is the cause E11 showed ([Z4 (a)](../mvp2-z4-a-dev/README.md)), seen through R8's gather: the subject the extraction model chooses for a fact (often the event, or a variant of the project's name that identity resolution leaves unmerged), and meetings that resolve to no project. It goes back to R8 (the gather by project), R3 (merging a course's code and its full name) and Z2's prompts (the fact's subject), with this evidence.

**Forbidden claims (6, target 0):** 4 are R8's own change text ("X changed: old → new", deterministic), which names the superseded value; 1 is R8's project-state summary stating the stored current value, which is the wrong one because extraction missed the other source (E11); 1 is a model talking point that repeats a change's before value besides the change itself (brief v2 allows it only in the change). Z3 measured 0 forbidden claims on packs built from the gold (Z3 round 2).

Files: [results.json](results.json) (briefs as served, outputs, scores; `pooled` wrong, see above).
