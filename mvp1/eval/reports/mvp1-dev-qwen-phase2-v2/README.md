# DEV-01 and DEV-02 under condition C with the Phase 2 defaults, after the outbox fix

`python -m autonoetic_eval.baseline --throwaway dev-01 dev-02 --conditions C --cases` (through a wrapper that prints the traceback of any failed consumer; there were none), 2026-12-11 18:07–18:27 PKT. It replaces the [first Phase 2 DEV run](../mvp1-dev-qwen-phase2/README.md), whose memory was incomplete because of the `reselect_current` bug fixed in `a479e3f`. Compared with the [`dev.3` baseline](../mvp1-baseline-qwen-dev3-v2/README.md) (condition C). Per-world reports: [dev-01.md](dev-01.md), [dev-02.md](dev-02.md); every case with its steps, model calls and timings: `dev-0x-cases.json`.

## How this run was made

- **Code:** git `a479e3f`. Defaults, no override: answer prompt v3, grounding judge v4, sufficiency judge v2, extraction prompt v2, `AUTONOETIC_INJECTION_SCAN=all`, `AUTONOETIC_ANSWER_UNSUPPORTED_CLAIMS=drop`, `AUTONOETIC_ANSWER_PAST_FILTER=2`, `AUTONOETIC_ANSWER_RELEASE=batch`. The baseline ran answer prompt v2, judges v2, email-only detection, regenerate and past filter 1.
- **Dataset:** `datasets-mvp1-v0.1.0-dev.3`, DEV-01 and DEV-02.
- **Models:** Qwen3.5-4B (`qwen3.5:4b`, Q4_K_M, `d8b0f5e9760c`) for extraction, answers and judges; embedder `qwen3-embedding:0.6b` (`ac6da0dfba84`). Temperature 0, seed 42, `num_ctx` 16384, thinking off. Ollama 0.40.21.
- **Hardware and network:** the advisor's PC (RTX 2070, 8 GB) through an ngrok tunnel and the laptop's retrying relay. 409 requests, none re-sent, 0 lost. Synthetic data only (ADR 004).
- **Replay:** 67 and 64 extraction and embedding calls (DEV-01, DEV-02), no failed consumer. The `dev.3` baseline's DEV-02 replay made 218 calls; it probably hit the same bug on one document (its log was not kept), so its DEV-02 memory may also have been incomplete.

## Quality, condition C

| | DEV-01 before → after | DEV-02 before → after | Pooled before → after |
|---|---|---|---|
| E06 Recall@10 | 0.875 → 0.875 | 0.917 → 0.917 | 0.896 → 0.896 |
| Behaviour | 0.867 → 0.867 | 0.833 → 0.867 | 51/60 → 52/60 |
| Answer match | 0.609 → **0.565** | 0.478 → **0.348** | 25/46 → **21/46** |
| Forbidden claims | 0 → 0 | 2 → 1 (c022) | 2 → 1 |
| Answered | 22 → 22 | 21 → 22 | 43 → 44 |
| E08 unsupported (first draft) | 0.075 → **0.140** | 0.045 → **0.114** | 5/84 → **11/87** |
| Citation accuracy | 0.732 → 0.750 | 0.657 → 0.714 | 53/76 → 55/75 |
| E13 violations | 0 → 0 | 0 → 0 | 0 |

Bold marks a move the wrong way.

- **Forbidden claims:** DEV-02 c025 is fixed (past filter v2 drops the "corrected from" sentence). DEV-02 c022 is not: judge v4 is given the question but still passes the pilot's date as the answer about the SMS reminders.
- **Answer match (−4):** three are wording only. The answer writes "Friday 12 June 2026 at 17:00" where the gold is "Friday 12 June 2026, 17:00" (DEV-01 c003, DEV-02 c015, c027), and the scorer matches the gold text; with answer prompt v2 the model kept the comma. DEV-02 c017 gives the date after the move when the question asks for the one before.
- **E08 unsupported** roughly doubled. E08 measures the first draft against the product's own judge, so the stricter judge v4 raises it without the draft getting worse; under `drop` the rejected claims are removed and the rest shown. Ablations follow to separate the settings' effects.
- Several answers have fewer claims (DEV-02 c001 and c030: 3–4 claims to 1–2): the answer prompt changed, so each first draft is a new sample.

## Latency by step and by model call (PERF-03 profile)

No case overlapped a relay retry. p50 / p95 in ms.

| | DEV-01 | DEV-02 |
|---|---|---|
| Retrieval (of which the question's embedding) | 811 / 962 (521 / 561) | 780 / 849 (516 / 530) |
| Sufficiency judge call | 1,171 / 1,400 | 1,086 / 1,308 |
| Generation call | 1,839 / 1,999 | 1,750 / 2,183 |
| Grounding judge call | 809 / 909 | 788 / 858 |
| **First token** (target p95 3,000) | 4,684 / **5,775** | 4,274 / **5,135** |
| Answer | 4,850 / 5,952 | 4,440 / 5,297 |

Inside each model call (DEV-02 p50; the server's own times from Ollama, the network is the call's time minus the server's):

| Call | Network and queue | Load | Prefill (tokens) | Decode (tokens) |
|---|---|---|---|---|
| Sufficiency judge | 325 | 8 | 383 (1,147) | 299 (24) |
| Generation | 324 | 10 | 363 (1,487) | 975 (83) |
| Grounding judge | 327 | 9 | 307 (596) | 94 (9) |

What this shows:

- **The tunnel costs about 1.3 s per answer**: ~325 ms on each of four round trips (the question's embedding and three model calls). On a model host reached directly, this would be a few milliseconds each.
- **Generation's decode is the largest model cost** (~1 s for ~85 tokens at about 85 tokens/s), and it must finish before the answer can be checked.
- **The grounding judge writes only ~9 tokens.** Judging the first claim alone (`release` "first_claim") can save at most its decode for the other claims (under 0.1 s), and adds a second judge call of ~0.65 s. Its effect is measured on DEV separately.
- Models stay loaded (load ≤ 52 ms at p95); prefill is ~0.3–0.5 s per call.

## Verdict

These are the Phase 2 defaults' DEV numbers. Pooled behaviour, recall and forbidden claims did not get worse (forbidden 2 → 1), but answer match (wording) and E08 unsupported did. Single-setting ablations decide each default.
