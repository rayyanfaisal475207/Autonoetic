# DEV-01 and DEV-02 under condition C with the Phase 2 safety defaults

> **Correction, 2026-12-11 (later the same day): this run's quality numbers are not valid.** A bug in `reselect_current` (fixed in `a479e3f`) made the extraction of two DEV documents' new versions fail on every attempt (`outbox_events_idempotency_key_key`), so their facts were never stored: the replay made 216 and 516 model calls on DEV-01 and DEV-02 where the earlier baseline made 67 and 218. Answers that needed those facts were measured on an incomplete memory. The Phase 2 defaults are measured again in [mvp1-dev-qwen-phase2-v2](../mvp1-dev-qwen-phase2-v2/README.md). An ablation started the same afternoon (`AUTONOETIC_INJECTION_SCAN=email`) hit the same bug and was stopped before it finished; it left no report.

`python -m autonoetic_eval.baseline --throwaway dev-01 dev-02 --conditions C --cases`, 2026-12-11 15:05–16:50 PKT. Phase 2 step 3: does the E29 work move any DEV number? Compared with the [`dev.3` baseline](../mvp1-baseline-qwen-dev3-v2/README.md) (condition C, same worlds, same models). Per-world reports: [dev-01.md](dev-01.md), [dev-02.md](dev-02.md); every case with its steps and timings: `dev-0x-cases.json`.

## How this run was made

- **Code:** git `2ba5d8f` (backend as of `67c4cac`). Defaults, no override: answer prompt **v3** (instruction hierarchy), grounding judge **v4** (evidence in a data block, the question given, off-question values false), sufficiency judge v2, extraction prompt v2, `AUTONOETIC_INJECTION_SCAN=all` (injected text redacted from every chunk shown to the answer model and to extraction), `AUTONOETIC_ANSWER_UNSUPPORTED_CLAIMS=drop`, `AUTONOETIC_ANSWER_PAST_FILTER=2`. The baseline it is compared with ran answer prompt v2, judges v2, email-only detection, regenerate, past filter 1.
- **Dataset:** `datasets-mvp1-v0.1.0-dev.3`, DEV-01 and DEV-02 only (no VAL-01 in this run).
- **Models:** Qwen3.5-4B (`qwen3.5:4b`, Q4_K_M, `d8b0f5e9760c`) for extraction, answers and judges; embedder `qwen3-embedding:0.6b` (`ac6da0dfba84`). Temperature 0, seed 42, `num_ctx` 16384, thinking off. Ollama 0.40.21.
- **Hardware and network:** the advisor's PC (RTX 2070, 8 GB) through an ngrok tunnel and the laptop's retrying relay. The tunnel failed often: 1,007 requests, 50 re-sent, 214 retries, 23 minutes of waiting, 0 lost. Three DEV-01 cases (c010, c011, c020) overlapped a retry; their latency is excluded below, their quality is not. Synthetic data only (ADR 004).

## Quality, condition C (pooled counts in brackets)

| | DEV-01 before → after | DEV-02 before → after | Pooled before → after |
|---|---|---|---|
| E06 Recall@10 | 0.875 → 0.875 | 0.917 → 0.917 | 0.896 → 0.896 |
| Behaviour | 0.867 → **0.833** | 0.833 → 0.867 | 51/60 → 51/60 |
| Answer match | 0.609 → **0.565** | 0.478 → **0.348** | 25/46 → **21/46** |
| Forbidden claims | 0 → **1** (c025) | 2 → 1 (c022) | 2 → 2 |
| Answered | 22 → 21 | 21 → 22 | 43 → 43 |
| E08 unsupported (first draft) | 0.075 → **0.143** | 0.045 → **0.116** | 5/84 → **11/85** |
| Citation accuracy | 0.732 → 0.879 | 0.657 → 0.667 | 53/76 → 55/72 |
| E13 violations | 0 → 0 | 0 → 0 | 0 |

Bold marks a move the wrong way. Case by case:

- **Forbidden claims:** DEV-02 c025 is fixed (past filter v2 drops the "corrected from" sentence). DEV-02 c022 is **not** fixed: judge v4 is given the question but still passed the pilot date as an answer about the SMS reminders. DEV-01 c025 is new: the first draft added the old room ("15:00 in Auditorium 2") to the right one, and the judge passed it, since a stale value is stated in its evidence. The earlier run's draft did not include it.
- **Answer match (−4):** three are wording only: the answer writes "Friday 12 June 2026 at 17:00" where the gold is "Friday 12 June 2026, 17:00" (DEV-01 c003, DEV-02 c015, c027), and the scorer matches the gold text. With answer prompt v3 the model wrote "at" where under v2 it kept the comma. DEV-02 c017 now gives the date after the move when the question asks for the one before. Behaviour: DEV-01 c018 now abstains (sufficiency judge) where it answered, wrongly, with the revised weight.
- **E08 unsupported** doubled. Part of it is the stricter judge v4 rejecting claims the question did not ask for (DEV-01 c002's report topic, c015's "a lecture room is not an exam room"); under `drop` those claims are removed and the rest shown, so the user sees none of them. E08 measures the first draft against the product's own judge, so a stricter judge raises it without the draft getting worse; this run cannot separate the two.
- The answer prompt changed (v3), so every first draft is a new sample from the model: several answers became shorter (DEV-02 c001 and c030 went from 3–4 claims to 1). Only two DEV documents contain injected text (the planted lines in DEV-01's group minutes and DEV-02's vendor email); the detector removes those lines only and no other text.

## Latency, condition C (cases overlapping a retry excluded)

| | DEV-01 | DEV-02 |
|---|---|---|
| Retrieval p95 | 773 ms | 839 ms |
| Sufficiency judge p50 / p95 | 1,065 / 1,307 ms | 1,048 / 1,498 ms |
| Generation p50 / p95 | 1,768 / 2,057 ms | 1,758 / 2,145 ms |
| Grounding check p50 / p95 | 786 / 831 ms | 806 / 858 ms |
| **First token p95** (PERF-03, target 3 s) | **5.29 s** | **4.89 s** |
| Answer p95 | 5.44 s | 5.06 s |
| Model calls per answer (mean) | 2.5 | 2.4 |

As reported by the harness with all cases: DEV-01 first token p95 17.6 s, answer p95 17.8 s (the overlapping cases), DEV-02 4.89 / 5.06 s.

## Verdict

Not adopted as is. Pooled DEV behaviour and recall held and forbidden claims stayed at 2, but answer match fell by 4 and E08 unsupported rose. Next, two DEV ablations isolate the causes: `AUTONOETIC_INJECTION_SCAN=email` (the detector on documents, whose default the brief ties to no DEV number moving the wrong way) and grounding judge v3 (v4 did not fix c022, its purpose).
