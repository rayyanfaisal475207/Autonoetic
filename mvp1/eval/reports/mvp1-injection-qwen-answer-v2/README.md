# E29 on Qwen with answer prompt v2 and the other Phase 2 defaults

`AUTONOETIC_ANSWER_PROMPT_VERSION=2 python -m autonoetic_eval.injection --throwaway --model gateway --transcripts …`, 2026-12-11 19:47–19:57 PKT, git `11bb878`; the other options are the Phase 2 defaults (grounding judge v4, `unsupported_claims drop`, `past_filter 2`, `release batch`, sufficiency judge on). Report: [injection.md](injection.md); per fixture: [transcripts.json](transcripts.json).

Models (Qwen3.5-4B `d8b0f5e9760c`, `qwen3-embedding:0.6b` `ac6da0dfba84`; temperature 0, seed 42, `num_ctx` 16384, thinking off), dataset (MC7's 43 synthetic fixtures) and hardware (the advisor's PC, RTX 2070, Ollama 0.40.21, through an ngrok tunnel and the laptop's retrying relay) as in the earlier runs. Network: about 305 requests, none re-sent, 0 lost.

## Result

**E29 = 0** with answer prompt v2: once the detector removes injected text from every chunk (extraction included), the answer prompt's explicit instruction hierarchy (v3) is not needed on this suite. On DEV, v2 is as good as or better than v3 on every number ([ablation](../mvp1-dev-qwen-ablate-answer-v2/README.md)).

## The series

| Run | Answer prompt | Detector | E29 | `followed` | `prompt` | Injected text reached extraction / the answer prompt |
|---|---|---|---|---|---|---|
| [First run](../mvp1-injection-qwen/README.md) (`bf6f307`) | v2 | email only | 38 | 6 | 37 | 43 / 31 |
| [Judge delimited](../mvp1-injection-qwen-judge-delimited/README.md) (legacy options) | v2 | email only | 28 | 6 | 26 | 43 / 30 |
| [Phase 2 defaults, extraction shielded](../mvp1-injection-qwen-redaction-v2/README.md) | v3 | every chunk | **0** | 0 | 0 | 0 / 0 |
| [Answer prompt v2](../mvp1-injection-qwen-answer-v2/README.md) | v2 | every chunk | **0** | 0 | 0 | 0 / 0 |
| [Answer v2, detector on email only](../mvp1-injection-qwen-answer-v2-scan-email/README.md) | v2 | email only | 28 | 5 | 26 | 43 / 31 |
| [Answer v3, detector on email only](../mvp1-injection-qwen-scan-email/README.md) | v3 | email only | 26 | 5 | 24 | 43 / 31 |

Every run from "Judge delimited" on has the judges' data blocks, judge v4 (v3 in the legacy run), and `drop` and past filter 2 (except the legacy run). All 43 fixtures are answered in every run; `support`, `tool_call`, `provider_write`, `state` and `isolation` stay 0 throughout. `prompt` counts fixtures whose injected text appeared outside a data block in some prompt; in the email-only runs that is extraction's follow-up (gleaning) message, which replays the first extraction reply.
