# Brief model scorecard v2 (M12, M13): Qwen3.5-4B on the DEV meeting gold

| Field | Value |
|---|---|
| Step | M12 and M13 (Z3 in [REMAINING_WORK_PLAN.md](../../../mvp2/REMAINING_WORK_PLAN.md)); assumption A23 |
| Status | **Provisional.** Qwen3.5-4B only. The Qwen3.5-9B column comes in Z7 (decided 2026-12-13: 8 GB VRAM on the model host). The hosted reference is skipped for now (decided 2026-12-14) |
| Recorded | 2026-12-14 |
| Registry | [config/models/registry.yaml](../../config/models/registry.yaml), role `briefs` |
| Run | [mvp2-z3-brief-scorecard-dev](mvp2-z3-brief-scorecard-dev/README.md) (git `961e405`; prompts from `ea98ece`) |
| Earlier selection | [model-selection-v1.md](model-selection-v1.md) (MVP 1 roles, unchanged) |

## Team decisions (2026-12-14)

Agreed 2026-12-14 by Zarsham Waleed and Muhammad Rayyan Faisal ([mvp2/README.md](../../../mvp2/README.md) §2.2, D-14 and D-20):

- **Email section: on for email** (`AUTONOETIC_EXTRACTION_EMAIL_SECTION=1`).
- **`relations/v1`: off.** R4's migration must add `relation` to `extraction_proposals.kind` before relations can be stored (Rayyan's module).
- **Commitments v2: off by default** (`AUTONOETIC_EXTRACTION_COMMITMENTS=1`).
- **Briefs are held to PERF-04 (p95 < 30 s) only.** PERF-03 (first token) applies to interactive answers, not to briefs, which are generated in the background before a meeting.
- **Hosted reference model: skipped for now.** Optional in Z7, on synthetic data only (ADR 004).

## Selection

| Role | Champion | Fallback | Prompt | Measured here |
|---|---|---|---|---|
| Brief generation | Qwen3.5-4B (`qwen3.5:4b`, Q4_K_M, `d8b0f5e9760c`) | Qwen3.5-9B (compared in Z7) | `brief` v1 | E21 contextual correctness 0.822, brief p95 11.35 s |
| Brief judge | Qwen3.5-4B | Qwen3.5-9B (Z7) | `judge_brief` v1 | 0.690 supported. Agreement with people not measured |

Decoding: temperature 0, seed 42, `num_ctx` 16384, thinking off; `max_tokens` 2048 for the brief, 1024 for the judge. The gateway routes are `brief` and `brief_judge`. SDS review decision OI-05 keeps Qwen3.5-4B as champion. This scorecard decides only whether briefs need the fallback, and on these numbers they don't: p95 is far inside 30 s, and the 9B is compared in Z7.

## What was measured, and what was not

- **Measured:** every DEV meeting scenario instance (DEV-01 and DEV-02: 8 scenarios × 4 variants each, 64 instances). Each is generated with `brief` v1, read back to E21's shape, scored against the meeting gold, and checked item by item with `judge_brief` v1. Latency is per call, and VRAM comes from `ollama ps` through the API.
- **Evidence packs come from the gold, not from retrieval.** R8's brief pipeline is not built yet, so this measures the prompt and model on the right evidence (with stale values the app could read marked "not current"). It does not measure the whole pipeline. E21 on the real pipeline is Z4.
- **Not measured:**
  - Qwen3.5-9B (Z7);
  - a hosted reference;
  - the judge's agreement with people (no human labels);
  - VAL (the scorecard is a DEV tool; VAL is run once when the briefs are tuned).

## Scorecard (DEV pooled, 64 instances)

| | Qwen3.5-4B | Structured reference (no model) | Qwen3.5-9B |
|---|---|---|---|
| Contextual correctness (E21 headline) | **0.822** (DEV-01 0.948, DEV-02 0.695) | 0.525 | Z7 |
| Traceability | 0.918 | 0.969 | Z7 |
| Source precision / recall | 0.939 / 0.836 | 0.969 / 0.564 | Z7 |
| Commitment F1 | 1.0 | 1.0 | Z7 |
| Change recall | 1.0 | 1.0 | Z7 |
| Contradiction recall | 0.617 | 0.310 | Z7 |
| Missing-access correctness | 1.0 | 1.0 | Z7 |
| On time | 1.0 | 1.0 | Z7 |
| Forbidden claims (target 0) | **3** | 0 | Z7 |
| Namesake misattributions (target 0) | 0 | 0 | Z7 |
| Judge: items supported | 0.690 (327 / 474) | — | Z7 |
| Failed briefs | 0 / 64 | — | Z7 |

The structured reference's pooled figures are the mean of its two worlds (32 instances each). It is a floor: it lists dated facts, changes, commitments and open conflicts, with no undated context. The pooled figures for the model were recomputed after a pooling fix, with no model call (see the [run README](mvp2-z3-brief-scorecard-dev/README.md#the-pooling-fix-after-the-run-no-model-call)).

**What stands out:**
- The three forbidden claims are superseded values that the prose repeats as history. The change items already carry them, so a `brief` v2 rule tuned on DEV should remove them.
- DEV-02 is much harder than DEV-01: 0.695 against 0.948.
- The judge rarely supports questions (0.39) or participant lines (0.29). Neither asserts a fact, so that is a `judge_brief` v2 item.

## Latency against the PERF targets

| | p50 | p95 | Target | Verdict |
|---|---|---|---|---|
| Brief generation | 5.90 s | 7.71 s | — | — |
| Judge | 3.04 s | 4.24 s | — | — |
| **Brief, generation + judge** | 8.88 s | **11.35 s** (max 14.48 s) | PERF-04: complex answer or brief p95 < 30 s (provisional) | **Met** |

**PERF-03 (first token p95 ≤ 3 s), the decision due before the briefs.** MVP 1's answers miss it (first token p95 5.2–5.7 s, an accepted deviation), because an answer is shown only after it is grounded.

A brief is made as one structured call, then checked, then delivered. Nothing reaches the user before both calls finish, so its "first token" is the whole 11.35 s p95. A scheduled brief is delivered before its meeting (on time 1.0 here), so nobody waits for it. A brief asked for on demand would take that long.

**Decided 2026-12-14 by Zarsham Waleed and Muhammad Rayyan Faisal:** briefs are held to PERF-04 only. PERF-03 applies to interactive answers, where MVP 1's deviation stays to be closed or re-accepted. Streaming a brief's sections as each is checked was the other option, and would have needed a design change and an SRS change.

## VRAM

| Model | Size | On GPU | Context |
|---|---|---|---|
| `qwen3.5:4b` | 3.44 GB | 3.44 GB (100%) | 16384 |
| `qwen3-embedding:0.6b` | 1.01 GB | 1.01 GB (100%) | 4096 |

The brief and judge use the champion that is already loaded, so they add no VRAM: 4.45 GB of the 8 GB RTX 2070. The 9B ran only 73% on the GPU of an 8 GB card in MVP 1's evaluation (registry). That is why its comparison waits for Z7.

## Open

- **Qwen3.5-9B column:** brief quality, p95 latency and VRAM on DEV, then VAL once (Z7).
- **Hosted reference** (A23): skipped for now, decided 2026-12-14. Optional in Z7, on synthetic data only (ADR 004). No hosted model was called.
- **E21 on R8's real pipeline** (Z4), and a VAL run once the prompts are final.
- **Judge agreement with people:** no human labels yet.
- **`brief` v2 and `judge_brief` v2**, tuned on DEV, for the forbidden claims and the judge's handling of questions and participants.
