# Brief model scorecard v2 (M12, M13): Qwen3.5-4B on the DEV meeting gold

| Field | Value |
|---|---|
| Step | M12 and M13 (Z3 in [REMAINING_WORK_PLAN.md](../../../mvp2/REMAINING_WORK_PLAN.md)); assumption A23 |
| Status | **Provisional.** Qwen3.5-4B only. The Qwen3.5-9B column comes in Z7 (decided 2026-12-13: 8 GB VRAM on the model host). The hosted reference is skipped for now (decided 2026-12-14) |
| Recorded | 2026-12-14; prompt decision 2026-12-15 |
| Registry | [config/models/registry.yaml](../../config/models/registry.yaml), role `briefs` |
| Run | [mvp2-z3-brief-scorecard-dev](mvp2-z3-brief-scorecard-dev/README.md) (git `961e405`; prompts from `ea98ece`) |
| Earlier selection | [model-selection-v1.md](model-selection-v1.md) (MVP 1 roles, unchanged) |

## Team decisions (2026-12-14)

Agreed 2026-12-14 by Zarsham Waleed and Muhammad Rayyan Faisal ([mvp2/README.md](../../../mvp2/README.md) §2.2, D-14 and D-20):

- **Email section: on for email** (`AUTONOETIC_EXTRACTION_EMAIL_SECTION=1`).
- **`relations/v1`: off.** Relations are stored as claims with a relation predicate through R4's apply_relation (status current/possible/former); no new proposal kind or migration. R4 connects the relations prompt to it when it switches from scripted models (Rayyan's step, at or after the joint merge). *(Corrected 2026-12-14: an earlier line here said R4's migration had to add a `relation` proposal kind; R4's design, now on `main`, needs none.)*
- **Commitments v2: off by default** (`AUTONOETIC_EXTRACTION_COMMITMENTS=1`). *2026-12-15, at the joint merge: R7's design was adopted (an `uncertain` flag beside the status, threshold 0.7); commitments v2 feeds R7's fields, and its numbers were measured at its own 0.6.*
- **Briefs are held to PERF-04 (p95 < 30 s) only.** PERF-03 (first token) applies to interactive answers, not to briefs, which are generated in the background before a meeting.
- **Hosted reference model: skipped for now.** Optional in Z7, on synthetic data only (ADR 004).

After the decisions, round 2 built `relations/v2` (`AUTONOETIC_EXTRACTION_RELATIONS=2`; [DEV](mvp2-z2-relations-v2-dev/README.md), [VAL-01](mvp2-z2-relations-v2-val-01/README.md)). Relation F1 on DEV went 0.500 → 0.710, and on VAL-01 0.148 → 0.296 (MVP 1's claims: 0.200). Relations stay off (D-20). If they are turned on, v2 is the better prompt; it gives each relation as a claim (subject, relation predicate, object) with its status, which R4's `apply_relation` takes.

## Team decision (2026-12-15): brief v2, judge v1

Agreed 2026-12-15 by Zarsham Waleed and Muhammad Rayyan Faisal ([mvp2/README.md](../../../mvp2/README.md) §2.2, D-20):

- **`brief` v2 is the default brief prompt** (`AUTONOETIC_BRIEF_PROMPT_VERSION`, default 2; v1 still selectable). It is the only version that meets the forbidden-claims target of 0 (DEV 3 → 0, VAL 8 → 0); correctness falls about 0.01.
- **Wired into R8 (2026-12-15, Zarsham Waleed):** R8's pipeline calls the prompt `AUTONOETIC_BRIEF_PROMPT_VERSION` chooses: `2` by default, `1`, or R8's own `meeting-brief-v1`. R8's slots become the evidence pack, and each change's before value is marked not current. Z4's E21 measures `brief` v2 in R8's pipeline.
- **`judge_brief` v1 stays the default judge.** Judge v2 is not adopted yet: on VAL its support over assertions fell (0.711 → 0.615), and without human labels it can't be told whether the briefs or the judge got worse. Revisit once the DS5 human labels exist.

## Selection

| Role | Champion | Fallback | Prompt | Measured here |
|---|---|---|---|---|
| Brief generation | Qwen3.5-4B (`qwen3.5:4b`, Q4_K_M, `d8b0f5e9760c`) | Qwen3.5-9B (compared in Z7) | **`brief` v2 (default from 2026-12-15)**; v1 selectable | v1: E21 contextual correctness 0.822, 3 forbidden claims, brief p95 11.35 s. v2: 0.808 on DEV and 0.820 on VAL, **0 forbidden claims on both**, p95 10.23 s and 10.96 s |
| Brief judge | Qwen3.5-4B | Qwen3.5-9B (Z7) | `judge_brief` v1 (default, kept 2026-12-15); v2 measured, not adopted | v1: 0.690 supported. v2 (questions and participant roles not judged): 0.778 of assertions on DEV, 0.615 on VAL. Agreement with people not measured |

Decoding: temperature 0, seed 42, `num_ctx` 16384, thinking off; `max_tokens` 2048 for the brief, 1024 for the judge. The gateway routes are `brief` and `brief_judge`. SDS review decision OI-05 keeps Qwen3.5-4B as champion. This scorecard decides only whether briefs need the fallback, and on these numbers they don't: p95 is far inside 30 s, and the 9B is compared in Z7.

## Round 2 (2026-12-14): brief v2 and judge v2, DEV then VAL once

- **`brief` v2** (`AUTONOETIC_BRIEF_PROMPT_VERSION=2`). The prompt says a value the pack marks "not current" is never written, except a listed change's before value in that change, or a listed conflict's competing values in a conflict question. The 4B model didn't follow the rule alone (3 forbidden claims on DEV with it, [rule-only run](mvp2-z3-brief-v2-dev-rule-only/README.md)), so the composer enforces it: a sentence that states such a value is removed. The rule is general and uses only the pack, never the gold.
- **`judge_brief` v2** (`AUTONOETIC_BRIEF_JUDGE_PROMPT_VERSION=2`): questions and participant roles state no fact, so they are not judged. The support rate is reported both ways.

| 64 instances each | DEV v1 | DEV v2 | VAL v1 | VAL v2 |
|---|---|---|---|---|
| Contextual correctness | 0.822 | 0.808 | 0.831 | 0.820 |
| Traceability | 0.918 | 0.940 | 0.976 | 0.976 |
| Source recall | 0.836 | 0.715 | 0.746 | 0.773 |
| Contradiction recall | 0.617 | 0.683 | 0.688 | 0.813 |
| **Forbidden claims (target 0)** | 3 | **0** | 8 | **0** |
| Misattributions | 0 | 0 | 0 | 0 |
| Judge supported: all items / assertions | 0.690 / 0.767 | 0.645 / 0.778 | 0.624 / 0.711 | 0.506 / **0.615** |
| Brief p95 | 11.35 s | 10.23 s | 12.18 s | 10.96 s |
| VRAM | 4.45 GB | 4.45 GB | 4.45 GB | 4.45 GB |

Runs: [DEV v2](mvp2-z3-brief-v2-dev/README.md), [VAL v1](mvp2-z3-brief-val-v1/README.md), [VAL v2](mvp2-z3-brief-val-v2/README.md).

**What it shows:**
- v2 removes every forbidden claim on DEV and on VAL (8 → 0), for about 0.01 of correctness. It also raises contradiction recall and lowers latency.
- The judge's support over assertions fell on VAL (0.711 → 0.615) while it rose on DEV. Without human labels, it can't be said whether the briefs or the verdicts got worse.
- **Decided 2026-12-15:** `brief` v2 became the default; `judge_brief` v1 stays the default (see the team decision above). Briefs are not in the product yet (R8).

## What was measured, and what was not

- **Measured:** every DEV meeting scenario instance (DEV-01 and DEV-02: 8 scenarios × 4 variants each, 64 instances). Each is generated with `brief` v1, read back to E21's shape, scored against the meeting gold, and checked item by item with `judge_brief` v1. Latency is per call, and VRAM comes from `ollama ps` through the API.
- **Evidence packs come from the gold, not from retrieval.** R8's brief pipeline is not built yet, so this measures the prompt and model on the right evidence (with stale values the app could read marked "not current"). It does not measure the whole pipeline. E21 on the real pipeline is Z4.
- **Not measured:**
  - Qwen3.5-9B (Z7);
  - a hosted reference;
  - the judge's agreement with people (no human labels);
  - VAL (the scorecard is a DEV tool; VAL is run once when the briefs are tuned).

## Scorecard, round 1: v1 (DEV pooled, 64 instances)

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
- **The judge's fall on VAL with v2** (assertions supported 0.711 → 0.615): the first thing to check with human labels.
- **Whether `brief` v2 and `judge_brief` v2 become the default** (built and measured in round 2; v1 stays the default until the team decides).
