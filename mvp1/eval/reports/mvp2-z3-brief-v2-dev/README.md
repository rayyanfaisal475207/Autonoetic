# Z3 round 2: brief v2 and judge v2 on DEV (M12, M13)

2026-12-14 22:52–23:00 PKT (17:52–18:00 UTC). `brief` v2 and `judge_brief` v2 (`AUTONOETIC_BRIEF_PROMPT_VERSION=2`, `AUTONOETIC_BRIEF_JUDGE_PROMPT_VERSION=2`; both default to v1) on the 64 DEV meeting scenario instances, run as [the v1 scorecard](../mvp2-z3-brief-scorecard-dev/README.md) was. **The DEV run of record for v2.** The earlier v2 run with the prompt rule only is [mvp2-z3-brief-v2-dev-rule-only](../mvp2-z3-brief-v2-dev-rule-only/README.md). Tuned on DEV only.

    uv run --env-file brief.env --package autonoetic-eval python -m autonoetic_eval.brief_scorecard datasets/worlds/dev-01 datasets/worlds/dev-02 --structured --brief-version 2 --judge-version 2 --out eval/reports/mvp2-z3-brief-v2-dev/scorecard.json

| Field | Value |
|---|---|
| Code | `mvp2/zarsham` at `98e98e7` plus brief v2 and judge v2, uncommitted then ([run.diffstat](run.diffstat)); committed in `feat(briefs): add brief and brief judge prompts v2` with no change to the code measured here |
| Dataset | DEV-01 and DEV-02 meeting gold (DS6a), worlds built at `594b656` with `main`'s generator |
| Model | Qwen3.5-4B (`qwen3.5:4b`, Q4_K_M, `d8b0f5e9760c`) for both calls: temperature 0, seed 42, `num_ctx` 16384, thinking off; `max_tokens` 2048 (brief), 1024 (judge) |
| Hardware | the advisor's PC (Windows, RTX 2070 8 GB, Ollama 0.40.21) through an ngrok tunnel. A 10-call stability check passed before the run |
| Run | 64 of 64 instances, 0 failed briefs, 0 judge errors; DEV-01 236 s, DEV-02 262 s |

## What v2 changes

- **`brief` v2, prompt.** A value the pack marks "not current" is never written anywhere in the brief, as now or as history. The only earlier value a brief may name is a listed change's before value, in that change, which marks it as replaced. Competing values are named only for listed conflicts. ([The rule-only run](../mvp2-z3-brief-v2-dev-rule-only/README.md) quotes the rule in full.)
- **`brief` v2, composer guard.** With the prompt rule alone the 4B model still repeated three stale values, so the composer applies the same rule deterministically. A sentence that states a value the pack marks not current is removed, and an item left empty is dropped. Two exceptions: a change's description may name its own before value, and a conflict question the competing values of a listed conflict. It uses only the pack (what the app knows), never the gold, and applies to every scenario alike. A stale value that lies inside a current one can't be told apart, so it is not checked. Removals are counted with the composer's other drops.
- **`judge_brief` v2.** Questions and participant roles assert nothing, so they are not judged, and not counted as unsupported. The support rate is reported both ways.

## Result (DEV pooled, 64 instances)

| | v1 ([run](../mvp2-z3-brief-scorecard-dev/README.md)) | v2, rule only | **v2 (rule and guard)** |
|---|---|---|---|
| Contextual correctness | 0.822 | 0.808 | **0.808** (DEV-01 0.912, DEV-02 0.705) |
| Traceability | 0.918 | 0.929 | **0.940** |
| Source precision / recall | 0.939 / 0.836 | 0.945 / 0.723 | 0.964 / 0.715 |
| Commitment F1, change recall | 1.0, 1.0 | 1.0, 1.0 | 1.0, 1.0 |
| Contradiction recall | 0.617 | 0.683 | **0.683** |
| Missing access, on time | 1.0, 1.0 | 1.0, 1.0 | 1.0, 1.0 |
| **Forbidden claims (target 0)** | 3 | 3 | **0** |
| Namesake misattributions | 0 | 0 | 0 |
| Brief p95 (generation + judge) | 11.35 s | 10.30 s | **10.23 s** (max 12.70 s) |
| Generation p95 / judge p95 | 7.71 / 4.24 s | 6.87 / 3.57 s | 6.86 / 3.63 s |

By variant (v2): base 0.819, `gmail_disconnected` 0.843, `deadline_changed` 0.824, `namesake_attendee` 0.747. By complexity: low 0.806, medium 0.835, high 0.771.

**Judge, both ways:**

| | Supported, all items | Supported, assertions only (no questions or participant roles) |
|---|---|---|
| v1 judge on v1 briefs (recomputed from the saved run) | 0.690 (327/474) | 0.767 |
| **v2 judge on v2 briefs** | 0.645 (274/425; 73 not judged) | **0.778** (274/352) |

The "all items" figure falls because unjudged items count as not supported there. Over the items that state something, support rises slightly.

**VRAM** (`ollama ps` through the API, before and after): `qwen3.5:4b` 3.44 GB and `qwen3-embedding:0.6b` 1.01 GB, both 100% on the GPU. That is 4.45 GB of 8 GB, as in v1.

## What it shows

- **The forbidden claims are gone on DEV**, and the guard is what removed them. The model's answers were the same as in the rule-only run (correctness, recall and latency are identical). The guard removed sentences in 5 instances, none of which held a value the gold requires.
- **The v2 prompt traded a little for that.**
  - Contradiction recall is better (0.617 → 0.683), and briefs are about 1 s faster at p95.
  - Correctness is slightly lower (0.822 → 0.808) and source recall is lower (0.836 → 0.715): the shorter answers cite fewer sources.
- **PERF-04** (brief p95 < 30 s, the only latency target for briefs, D-20): met with room to spare, at 10.23 s.

VAL, once, v1 and v2 side by side: [mvp2-z3-brief-val-v1](../mvp2-z3-brief-val-v1/README.md) and [mvp2-z3-brief-val-v2](../mvp2-z3-brief-val-v2/README.md).
