# G0 smoke run on DEV-01: the real-model runner on the laptop through the tunnel

2026-12-22 19:36–19:58 UTC (1286 s). Gate 4 close-out module G0 ([plan](../../../../mvp2/GATE4_CLOSEOUT_PLAN.md)): Z4 (a)'s parts `e11` and `commitments` on DEV-01, run on the evaluation laptop for the first time, to check that the runner works here and that its numbers fall within Z4's run-to-run spread before any fix is measured.

    uv run --env-file <run settings> --package autonoetic-eval python -m autonoetic_eval.mvp2.real_model <DEV-01 built from spec> --server <throwaway PostgreSQL> --chroma-url <throwaway Chroma> --cache-dir <cache outside git> --parts e11,commitments --out-dir eval/reports/gate4-g0-dev-01-smoke

| Field | Value |
|---|---|
| Code | `mvp2/rayyan-gate4` at `4e8e239` (`main` at `0c0edd8` plus the plan and G0's retry change); the product code is `main`'s |
| Model | Qwen3.5-4B (`qwen3.5:4b`, `d8b0f5e9760c`) on the model host through the evaluation tunnel; `qwen3-embedding:0.6b` |
| Settings | the decided MVP 2 settings (D-20), as in Z4: `.env`'s routes plus `brief` and `brief_judge`; extraction prompt v2, email section 1, commitments 1, relations off, brief prompt 2 |
| Data | DEV-01 built from `datasets/worlds/dev-01/spec` with `autonoetic-worldgen build` and `build-google` (manifests `321a8c44d3cd`, `28360bae92f4`); synthetic only |
| Run | 128 steps, none rejected; 221 extraction calls, 2 failed at the provider (1 extraction batch); 1 provider retry and 2 embedding retries, all recovered by G0's waits; no extraction cache hit (new cache) |

## Result

| Metric | This run | Z4 (a) DEV-01 | Z4 (a) re-run DEV-01 |
|---|---|---|---|
| E11 selection (12 conflicts) | **0.167** | 0.250 | 0.250 |
| E11 detection recall | 0.167 | 0.250 | — |
| E11 "newest wins" | 0.583 | 0.583 | — |
| Commitment F1 (owner, action, due) | **0.597** | 0.531 | 0.585 |
| Commitment action F1 | 0.806 | 0.813 | — |

E11 is one conflict lower and commitment F1 within the two Z4 runs, the spread Z4 recorded between runs (one or two conflicts per world). **G0 is done:** the runner works on the laptop, and the extraction of DEV-01 is cached for the later modules.

Files: [results.json](results.json) (scores, every output, diagnostics, model calls). The host's address and key are not in it.
