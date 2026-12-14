# Z3 round 2: brief v2 on the VAL meeting scenarios, once, beside v1 (M12, M13)

2026-12-14 23:11–23:20 PKT (18:11–18:20 UTC). `brief` v2 and `judge_brief` v2, chosen on DEV ([mvp2-z3-brief-v2-dev](../mvp2-z3-brief-v2-dev/README.md)), on the 64 VAL meeting scenario instances (VAL-01 and VAL-02). Run once, right after [v1 on the same instances](../mvp2-z3-brief-val-v1/README.md). Only the scores were read, and nothing was changed afterwards.

    uv run --env-file brief.env --package autonoetic-eval python -m autonoetic_eval.brief_scorecard datasets/worlds/val-01 datasets/worlds/val-02 --structured --brief-version 2 --judge-version 2 --out eval/reports/mvp2-z3-brief-val-v2/scorecard.json

| Field | Value |
|---|---|
| Code | `mvp2/zarsham` at `98e98e7` plus brief v2 and judge v2, uncommitted then ([run.diffstat](run.diffstat)); committed in `feat(briefs): add brief and brief judge prompts v2` with no change to this code |
| Dataset | VAL-01 and VAL-02 meeting gold (DS6a), worlds built at `594b656` with `main`'s generator |
| Model | Qwen3.5-4B (`qwen3.5:4b`, Q4_K_M, `d8b0f5e9760c`) for both calls: temperature 0, seed 42, `num_ctx` 16384, thinking off; `max_tokens` 2048 (brief), 1024 (judge) |
| Hardware | the advisor's PC (Windows, RTX 2070 8 GB, Ollama 0.40.21) through an ngrok tunnel. A 10-call stability check passed before the run |
| Run | 64 of 64 instances, 0 failed, 0 judge errors; VAL-01 265 s, VAL-02 249 s |

## v1 and v2 side by side (VAL pooled, 64 instances; DEV for reference)

| | VAL v1 | **VAL v2** | DEV v1 | DEV v2 |
|---|---|---|---|---|
| Contextual correctness | 0.831 | **0.820** (VAL-01 0.885, VAL-02 0.755) | 0.822 | 0.808 |
| Traceability | 0.976 | 0.976 | 0.918 | 0.940 |
| Source precision / recall | 0.983 / 0.746 | 0.982 / 0.773 | 0.939 / 0.836 | 0.964 / 0.715 |
| Commitment F1, change recall | 1.0, 1.0 | 1.0, 1.0 | 1.0, 1.0 | 1.0, 1.0 |
| Contradiction recall | 0.688 | **0.813** | 0.617 | 0.683 |
| Missing access, on time | 1.0, 1.0 | 1.0, 1.0 | 1.0, 1.0 | 1.0, 1.0 |
| **Forbidden claims (target 0)** | 8 | **0** | 3 | 0 |
| Namesake misattributions | 0 | 0 | 0 | 0 |
| Judge supported, all items | 0.624 | 0.506 (77 not judged) | 0.690 | 0.645 |
| Judge supported, assertions only | **0.711** | **0.615** | 0.767 | 0.778 |
| Brief p50 / p95 (generation + judge) | 8.08 / 12.18 s | 7.62 / **10.96 s** | 8.88 / 11.35 s | 7.91 / 10.23 s |
| Brief max | 20.18 s | 12.10 s | 14.48 s | 12.70 s |
| VRAM | 4.45 GB | 4.45 GB | 4.45 GB | 4.45 GB |

VRAM is from `ollama ps` through the API: `qwen3.5:4b` 3.44 GB and `qwen3-embedding:0.6b` 1.01 GB, both 100% on the GPU, before and after every run.

By variant (VAL v1 → v2):
- base: 0.781 → 0.729;
- `gmail_disconnected`: 0.927 → 0.896;
- `deadline_changed`: 0.771 → 0.813;
- `namesake_attendee`: 0.844 → 0.844.

## What it shows

- **The forbidden claims are gone on VAL too: 8 → 0.** The composer guard removed sentences in 15 of the 64 instances. Correctness moved only from 0.831 to 0.820, so the removed sentences carried little the gold requires. That is the result v2 was built for, and it holds on data it was not tuned on.
- **Contradiction recall rises on VAL** (0.688 → 0.813), more than on DEV.
- **Correctness is about level:** −0.011 on VAL, −0.014 on DEV. On VAL, source recall rises (0.746 → 0.773) where it fell on DEV, so the DEV loss there did not generalise either way.
- **Latency improves:** p95 12.18 → 10.96 s, and the worst brief 20.18 → 12.10 s. PERF-04 (brief p95 < 30 s, the only latency target for briefs, D-20) is met by both.
- **The judge's support over assertions falls on VAL** (0.711 → 0.615), where it rose slightly on DEV (0.767 → 0.778). Most of the fall is VAL-01 (0.580 → 0.484); VAL-02 is 0.850 → 0.759. The judge's agreement with people is not measured, so this can't say whether the v2 briefs or the judge's verdicts are worse. It is the one VAL figure that moved the wrong way, and it is the first thing to look at with human labels.

Nothing was tuned on VAL.
