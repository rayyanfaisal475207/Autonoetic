# M3-24: PERF-03 and PERF-04 with the backend next to the model

2026-12-27 11:25–12:32 UTC. DEV-01..03 replayed through the product on the model PC itself: backend, PostgreSQL, Chroma and Ollama on one machine, no tunnel.

**Result: PERF-03 is not met.** First-token p95 is **4.75 s** pooled (4.13–5.02 s per world) against < 3 s. PERF-04 is met. Gate 4 target #4 can't be closed on this measurement: it needs re-acceptance by the team, or one of the changes under [What is left](#what-is-left).

| Field | Value |
|---|---|
| Code | `main` at `bbe4a2c` |
| Host | NVIDIA GeForce RTX 2070 8 GB, driver 560.94; Intel Core i7-8700; 16 GB RAM; Windows 10 |
| Ollama | 0.40.21, both models 100% on the GPU, one request at a time (`OLLAMA_NUM_PARALLEL` 1), flash attention on, KV cache `q8_0` |
| Models | `qwen3.5:4b` (`d8b0f5e9760c`) for every route (temperature 0, seed 42, `num_ctx` 16384, thinking off); `qwen3-embedding:0.6b` (`ac6da0dfba84`) |
| Settings | the eval's 4B profile: email section 1, brief prompt v2, past filter 3 |
| Run | `--parts answers,briefs --conditions C`, empty cache folder; 65 questions and 8 briefs per world |
| Calls | 189 answer, 367 judge, 25 brief, none failed; 702 extraction, 3 failed (2 batches dropped); no transport retry |
| Other load | no other model job; the tunnel was open but served no requests after the restart check |

## Against G9, through the tunnel

G9 is [gate4-g9-dev-final](../gate4-g9-dev-final/README.md), with the same 65 questions and 8 meeting scenarios per world. Percentiles are the harness's (nearest rank). G9's report gives first-token p95 per world only; its other answer figures here are computed from its `results.json` in the same way.

| p95 | Target | | DEV-01 | DEV-02 | DEV-03 | **Pooled** | |
|---|---|---|---|---|---|---|---|
| **PERF-03 first token** | < 3 s | G9, tunnel | 6.24 s | 6.00 s | 5.30 s | 5.98 s | |
| | | **here** | 4.62 s | 5.02 s | 4.13 s | **4.75 s** | **not met** |
| **PERF-04 full answer** | < 10 s | G9, tunnel | 6.44 s | 6.20 s | 5.47 s | 6.16 s | |
| | | **here** | 4.85 s | 5.22 s | 4.35 s | **4.96 s** | **met** |
| **PERF-04 brief** | < 30 s | G9, tunnel | 10.42 s | 8.74 s | 13.40 s | 10.44 s | |
| | | **here** | 10.41 s | 8.39 s | 11.07 s | **10.41 s** | **met** |

| First token | G9, tunnel | Here |
|---|---|---|
| p50, pooled | 4.22 s | **3.10 s** |
| Under 3 s | 28 of 195 | 81 of 195 |
| Slowest | 8.87 s | 8.01 s (dev-01-c121 in both) |

## Reading it

- **Removing the tunnel is not enough.** The median alone is over 3 s. This agrees with the [December split](../mvp1-latency-split-dev3/README.md), which estimated 3.7–3.9 s p95 with co-located models, still over target.
- **Why:** an answer is shown only after it is verified, so the first token waits for the sufficiency judge, the generation and the grounding judge, one after another. Here a judge call takes 0.61 s and an answer call 1.55 s on average. The full answer follows the first token by about 0.2 s.
- **A second draft costs most.** The 11 questions whose first draft failed grounding and was written again have a median first token of 4.66 s, and one of them is the slowest. The other 184 have a median of 3.07 s, so they would miss the target too.
- **Per call, against G9:** the mean judge call went from 0.97 to 0.61 s and the mean answer call from 1.71 to 1.55 s.
- **Brief p95 barely moved** (10.44 to 10.41 s). There are only 24 briefs, so p95 is the second slowest; p50 went from 8.16 to 7.45 s.

## Limits

- **The difference from G9 is not the tunnel alone.** The code, the judge's prompt and the event binding and past-filter settings changed between the two runs, and extraction was live here but cached in G9, so the stored facts can differ. The number that decides PERF-03 is this run's own.
- G9 also ran the injection, identity, graph and feedback parts, so its per-call means include calls this run did not make.
- G9's embeddings came mostly from its cache. This run started with an empty one, so most questions were embedded live. That makes the comparison slightly harder on this run.
- One run on one consumer GPU. A faster GPU, or a host that serves requests in parallel, would give other numbers.
- This run measures latency. Its answer and brief quality scores are in `results.json` but are not reviewed here.

## What is left

The options are those of the December split: re-accept #4; stream before verification (an SRS change); turn off the sufficiency judge; or use a host fast enough, or serving requests in parallel. None is tried here.

Files: [results.json](results.json). Synthetic data only (ADR 004). It holds no local path, address or key.
