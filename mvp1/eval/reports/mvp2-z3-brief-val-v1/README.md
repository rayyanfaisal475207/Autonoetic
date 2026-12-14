# Z3 round 2: brief v1 on the VAL meeting scenarios, once (M13)

2026-12-14 23:01–23:10 PKT (18:01–18:10 UTC). `brief` v1 and `judge_brief` v1, the prompts of [the v1 DEV scorecard](../mvp2-z3-brief-scorecard-dev/README.md), on every VAL meeting scenario instance: VAL-01 and VAL-02, 8 scenarios × 4 variants each, so 64 instances. Run once, as the v1 column beside [brief v2 on VAL](../mvp2-z3-brief-val-v2/README.md), which has the side-by-side comparison. Only the scores were read.

    uv run --env-file brief.env --package autonoetic-eval python -m autonoetic_eval.brief_scorecard datasets/worlds/val-01 datasets/worlds/val-02 --structured --brief-version 1 --judge-version 1 --out eval/reports/mvp2-z3-brief-val-v1/scorecard.json

| Field | Value |
|---|---|
| Code | `mvp2/zarsham` at `98e98e7` plus brief v2 and judge v2, uncommitted then ([run.diffstat](run.diffstat)). v1 is selected by version and unchanged, and the pooling fix (`c5c928d`) is in |
| Dataset | VAL-01 and VAL-02 meeting gold (DS6a), worlds built at `594b656` with `main`'s generator |
| Model | Qwen3.5-4B (`qwen3.5:4b`, `d8b0f5e9760c`) for both calls, as on DEV |
| Hardware | the advisor's PC (Windows, RTX 2070 8 GB, Ollama 0.40.21) through an ngrok tunnel. A 10-call stability check passed before the run |
| Run | 64 of 64 instances, 0 failed, 0 judge errors; VAL-01 266 s, VAL-02 272 s |

## Result (VAL pooled, 64 instances)

| | v1 |
|---|---|
| Contextual correctness | 0.831 (VAL-01 0.875, VAL-02 0.787) |
| Traceability | 0.976 |
| Source precision / recall | 0.983 / 0.746 |
| Commitment F1, change recall | 1.0, 1.0 |
| Contradiction recall | 0.688 |
| Missing access, on time | 1.0, 1.0 |
| **Forbidden claims (target 0)** | **8** (VAL-01 1, VAL-02 7) |
| Namesake misattributions | 0 |
| Judge supported: all items / assertions only | 0.624 (279/447) / 0.711 |
| Brief p95 (generation + judge) | 12.18 s (max 20.18 s) |
| VRAM | `qwen3.5:4b` 3.44 GB + `qwen3-embedding:0.6b` 1.01 GB, 100% on the GPU |

The structured reference (no model) scores 0.484 on VAL-01 and 0.240 on VAL-02, with no forbidden claims.

The forbidden claims are in:
- **VAL-01:** m04/base.
- **VAL-02:** m05 in three variants and m06 in two.

As on DEV, they are out-of-date values that v1's rule lets the brief name "as one side of a conflict".
