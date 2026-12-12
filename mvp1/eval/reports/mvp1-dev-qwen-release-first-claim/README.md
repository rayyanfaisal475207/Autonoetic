# DEV with each answer released claim by claim (`release` "first_claim")

`AUTONOETIC_ANSWER_RELEASE=first_claim python -m autonoetic_eval.baseline --throwaway dev-01 dev-02 --conditions C --cases`, 2026-12-11 22:01–22:21 PKT, git `8fb678c`. Everything else is the Phase 2 defaults: answer prompt v2, grounding judge v4, sufficiency judge on, extraction prompt v2, `AUTONOETIC_INJECTION_SCAN=email`, `unsupported_claims drop`, `past_filter 2`.

Dataset `datasets-mvp1-v0.1.0-dev.3`. Models: Qwen3.5-4B (`qwen3.5:4b`, Q4_K_M, `d8b0f5e9760c`) and `qwen3-embedding:0.6b` (`ac6da0dfba84`); temperature 0, seed 42, `num_ctx` 16384, thinking off; Ollama 0.40.21. Hardware: the advisor's PC (RTX 2070, 8 GB) through an ngrok tunnel and the laptop's retrying relay; 436 requests, none re-sent, 0 lost. Replay 67 and 64 model calls, no failed consumer. Synthetic data only. Reports: [dev-01.md](dev-01.md), [dev-02.md](dev-02.md).

## What the setting does

In `first_claim` mode the answer is generated in full as before, every claim gets the deterministic checks, and then the grounding judge is called **for the first passing claim alone**. That claim is sent as soon as it is grounded; the judge is then called again for the rest, which follow. Nothing is shown before it is grounded (PERF-03's definition is unchanged). `batch`, the default, judges all claims in one call and sends the answer once.

## Latency (p50 / p95 ms, no case overlapped a relay retry)

| | Batch (the [final baseline](../mvp1-baseline-qwen-final/README.md), same code) | **First claim (this run)** |
|---|---|---|
| DEV-01 first token | 4,638 / 5,263 | 4,291 / **5,138** |
| DEV-02 first token | 4,442 / 5,413 | 4,349 / **5,206** |
| DEV-01 answer | 4,783 / 5,429 | 4,726 / 6,067 |
| DEV-02 answer | 4,589 / 5,561 | 5,000 / 6,142 |
| Model calls per answer (mean) | 2.50 / 2.43 | 2.90 / 3.00 |
| Judge call for the first claim | 772–793 (all claims) | 722–744 |

First token is 0.1–0.35 s earlier at p50 and 0.1–0.2 s at p95; the whole answer is 0.6–0.7 s later at p95, because the other claims need a second judge call. The profile predicted this ([phase2-v2](../mvp1-dev-qwen-phase2-v2/README.md#latency-by-step-and-by-model-call-perf-03-profile)): the judge writes about 9 tokens, so judging one claim instead of all of them saves under 0.1 s of decode, and the round trip (about 340 ms through the tunnel) and the prefill stay. **It does not bring PERF-03 near 3 s.**

## Quality against the final baseline (pooled DEV, condition C)

| | Batch | First claim |
|---|---|---|
| Behaviour | 51/60 | 51/60 |
| Answer match | 25/46 | 23/46 |
| Forbidden claims | 0 | 1 (DEV-01 c024, see below) |
| E08 unsupported (first draft) | 7/81 | 6/82 |
| Citation accuracy | 56/80 | 55/83 |
| E06 Recall@10 | 0.896 | 0.875 (DEV-01 c024, see below) |

- **DEV-01 c024 is a replay difference, not the release mode's.** This run's replay did not record the correction to the essay's due date, so the retrieved fact was the earlier value and the retrieval gold (the corrected fact) was not in the top 10. The answer gave that earlier value, grounded in what memory held. The replay digests differ in every run (extraction varies between runs, [repeat](../mvp1-dev-qwen-repeat/README.md)); the release mode does not touch extraction or retrieval.
- The other changes (answer match on DEV-02 c015, claim counts on six cases) come from the judge seeing one claim's evidence at a time, and are within the run-to-run noise.

## Verdict

`batch` stays the default. `first_claim` is kept behind the setting: it is the shape a streamed answer needs, but with this model host its gain is 0.1–0.2 s at p95 and the full answer is slower.
