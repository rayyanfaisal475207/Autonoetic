# 004 — Hosted model APIs are allowed on synthetic data only (D-04)

| Field | Value |
|---|---|
| Status | **Accepted** 2026-12-03 (Gate 1, D-04), by rayyanfaisal475207. |
| Date | 2026-11-29 |
| Deciders | rayyanfaisal475207 (repository owner), 2026-12-03. Drafted by rayyanfaisal475207. |
| Workstream | Intelligence / Platform |
| Related | mvp1/README.md §2.1 (D-04), §4 A8, §5.6 step 4; Spec §14.1; decision D-08 (real-data dogfooding) |

The outdated blueprint (`Ideation and Initial Progress/*_OUTDATED.md`) used the label D-04 for the Google OAuth publishing path. That meaning no longer applies; this record uses the `mvp1/README.md` meaning.

## Context

- **MVP1 4 depended on F8's local models** (README §4, A8). If the provisional champion is late or the evaluation PC is unavailable, MVP 1 stalls. A8 allows a hosted API on synthetic data instead, and the gateway makes switching a configuration change.
- **Dataset generation drafts text with an LLM** (README §5.6 step 4). Hosted models are faster and stronger than a 4B local model for this, and the data is synthetic.
- **Hosted free tiers (Gemini, Groq, OpenRouter) may use prompts to train their models.** Anything sent to them must be safe to publish. Paid tiers and Claude cost money, so spending must be bounded.
- **Current practice.** The team runs evaluations on synthetic worlds with Qwen3.5-4B in Ollama on a PC reached through a public ngrok tunnel, and has tried Gemini free-tier keys.
- **The tunnel counts as local in the policy.** The `ollama` adapter always has `ProviderKind.LOCAL`, whatever its base URL (`llm_gateway/adapters/ollama.py`: "possibly behind a tunnel, so the data-class policy treats it as local"). The `local` adapter (`OpenAICompatibleAdapter` with its default kind) does the same. So the policy would let a **real-data** call travel over a public tunnel. The only guard against that is the rule in `.env.example` Option A, "Synthetic data only over a public tunnel (ngrok, Cloudflare)". No code enforces it.

## Decision

Hosted model APIs may be used for development, dataset generation and evaluation **on synthetic data only**. Real user data goes only to the stub or to models on our own machines. These are the rules the code enforces today:

### 1. Provider kinds and who may call them

`ProviderKind` (`services/backend/autonoetic/llm_gateway/types.py`) classifies every adapter:

| Kind | Adapters | Synthetic data | Real data |
|---|---|---|---|
| `stub` | `stub` (in-process, deterministic) | yes | yes |
| `local` | `ollama`, `local` (OpenAI-compatible server on our machines) | yes | yes |
| `hosted` | `hosted` (any OpenAI-compatible API, `adapters/openai_compatible.py`), `anthropic` (`adapters/anthropic_hosted.py`) | only with the opt-in | **never** |

`ProviderPolicy.check` (`llm_gateway/policy.py`) runs on every gateway call, before anything is sent:

- If the call's `CallContext.data_class` is `REAL` and the adapter kind is not `stub` or `local` (`REAL_DATA_KINDS`), the call is refused with `real_data_to_unapproved_provider`. No setting changes this.
- The data class comes from the caller's `AuthContext` (`CallContext.for_user`). Calls with no user behind them, such as scorecards and dataset tools, use `CallContext.synthetic`.
- Every refusal is recorded with outcome `blocked` and written to the audit log as `llm.call_blocked` (`llm_gateway/gateway.py`, `DatabaseAuditSink`).

### 2. Opt-in flags

Hosted models are off by default (`config/settings.py`: `llm_hosted_enabled: bool = False`).

- `build_adapters` (`llm_gateway/factory.py`) registers `anthropic` only when `AUTONOETIC_LLM_HOSTED_ENABLED=true`. It registers `hosted` only when that flag is set **and** `AUTONOETIC_LLM_HOSTED_BASE_URL` is set.
- A route that names an adapter that is not registered fails when the gateway is built, with a hint naming the missing setting.
- `ProviderPolicy` checks the flag again on each call (`hosted_disabled`), so a gateway built by hand cannot skip it.

### 3. Spend cap

- `SpendCap` (`llm_gateway/policy.py`) bounds hosted spending per gateway, meaning one process or one evaluation run. The default is `AUTONOETIC_LLM_HOSTED_SPEND_CAP_USD=2`.
- Before a hosted call is sent, the gateway computes its worst-case cost: a deliberately high token estimate for the prompt (`estimate_prompt_tokens`) plus the full output budget. If that cost would push the total past the cap, the call is refused with outcome `over_budget`. Actual cost is charged after the call.
- **A hosted model with no price is refused**, because without a price the cap cannot apply. Prices come from `llm_gateway/pricing.py` (`HOSTED_PRICES`, Claude models) plus `AUTONOETIC_LLM_HOSTED_PRICES` (`factory.hosted_prices`). A free tier is declared with price 0, which keeps it under the cap rules explicitly.
- Free-tier rate limits are handled by `AUTONOETIC_LLM_HOSTED_MIN_INTERVAL_S` and `_MAX_RETRIES`.

### 4. When `AUTONOETIC_ALLOW_REAL_DATA=true`

`allow_real_data` (default `false`) is meant only for an environment that has passed the real-data security gate.

- **Real-data accounts** can be registered only when the flag is true (`auth/service.py: register`). Calls for those accounts carry `DataClass.REAL`, and the policy keeps them off hosted adapters.
- **The hosted `openai` embedder is refused** (`projection/embeddings.py: embedder_from`). Embeddings do not go through the gateway, so the data-class policy cannot protect them. The embedder is therefore unavailable wherever real data is allowed.
- **The hosted chat adapters are not switched off by this flag.** Calls about synthetic data, such as scorecards or dataset tools, can still reach them if the hosted opt-in is on. The protection is per call (data class), not per environment.

### 5. Recording the model and prompt version

- Every gateway result carries a `Provenance`: route, adapter, provider kind, model, the provider-reported `model_revision`, `prompt_id`, `prompt_version` and generation parameters.
- Every call, including refused ones, produces a `CallRecord` with tokens, latency, cost, outcome and data class, and no content (`llm_gateway/types.py`).
- Evaluation runs store `model_keys` and `prompt_versions` (`eval/autonoetic_eval/harness/runs.py: record_run`).
- The world generator's manifest has `generation.model` and `generation.prompt_versions` fields (`tools/world-generator/autonoetic_worldgen/build.py`). They are `null` today because the text comes from ledger-constrained templates. LLM drafting (README §5.6 step 4) must fill them in.

### 6. CI and tests use stubs

- With no model settings, every route uses the stub (`factory.DEFAULT_ROUTES`) and the embedder is `hash`.
- `Settings` reads no `.env` file. CI (`.github/workflows/mvp1-ci.yml`, `mvp1-nightly-eval.yml`) sets no model variables, so CI and the nightly evaluation run on the deterministic stub.
- Adapter tests replace the network with `httpx.MockTransport`, or use fake adapters that fail if they are called.
- This is a convention backed by defaults, not a guard. Nothing stops a developer's shell environment from configuring a real route while running tests locally.

### Tests that prove the rules

| Rule | Test (under `services/backend/tests/`) |
|---|---|
| Real data to a hosted model is blocked, nothing is sent, the refusal is audited | `unit/test_llm_gateway.py::test_real_data_to_a_hosted_model_is_blocked_and_audited`; `integration/test_llm_gateway_audit.py::test_real_data_to_a_hosted_model_is_blocked_and_audited` (database audit row) |
| Real data may use the stub and local models | `unit/test_llm_gateway.py::test_real_data_may_use_the_stub_and_local_models`; `unit/test_model_adapters.py::test_ollama_is_local_so_real_data_may_use_it` |
| Hosted is off unless enabled | `unit/test_llm_gateway.py::test_hosted_models_are_off_unless_enabled`, `::test_a_hosted_route_needs_the_opt_in`; `unit/test_model_adapters.py::test_the_hosted_adapter_needs_the_opt_in_and_a_base_url` |
| Spend cap and pricing | `unit/test_llm_gateway.py::test_the_spend_cap_stops_a_call_before_it_is_sent`, `::test_hosted_calls_are_charged_until_the_cap_is_reached`, `::test_a_hosted_model_without_a_price_is_refused`, `::test_long_prompt_pricing`; `unit/test_model_adapters.py::test_a_hosted_model_needs_a_price_and_real_data_never_reaches_it`, `::test_configured_prices_extend_the_built_in_table` |
| Hosted embedder refused when real data is allowed | `unit/test_model_adapters.py::test_embedder_from_settings` |
| Real data off by default, real accounts need the gate | `unit/test_health.py::test_real_data_is_off_by_default`; `integration/test_foundation.py::test_real_data_accounts_need_the_real_data_gate`, `::test_weak_password_and_real_data_are_rejected_by_the_api` |
| Defaults route everything to the stub; provenance recorded | `unit/test_llm_gateway.py::test_default_settings_route_everything_to_the_stub`, `::test_stub_generation_is_deterministic_and_records_provenance` |
| A blocked call never reaches the model in extraction | `unit/test_extraction.py::test_a_blocked_extraction_fails_without_calling_the_model` |

## Alternatives considered

| Option | Why not chosen |
|---|---|
| **Local models only** | Ties MVP1 4 and dataset generation to F8 and to one evaluation PC, which is the stall A8 exists to avoid. A 4B local model also drafts weaker synthetic text. Local stays the only path for real data. |
| **Hosted models for everything, real data included** | Conflicts with Spec §14.1 and the synthetic-first rule. Free tiers may train on prompts. Moving real data off our machines needs D-08 and the real-data security gate, neither of which is approved. |
| **Hosted with real data under a DPA** (a paid tier with a data-processing agreement and no training on prompts) | Possible later, but it needs a signed agreement, a paid account, a review of each provider's retention terms, a new provider kind or policy exception, and D-08. None of that is needed for MVP 1, which uses synthetic worlds only. Revisit at the review trigger. |

## Consequences

- **Easier:** MVP1 4 and dataset generation can go ahead without F8 or the evaluation PC. Changing provider is a change to `AUTONOETIC_LLM_ROUTES` and the hosted settings (`.env.example`, Options A and B), with no code changes. Hosted spending has a hard ceiling per run, and every hosted call is recorded with its model and prompt version.
- **Harder:** Anything sent to a hosted model must be safe to publish, because free tiers may keep it. Hosted results are not reproducible in the long run, since providers change models behind the same name. That is why `model_revision` is recorded, and it limits how far hosted numbers can be compared with local ones. Every hosted model needs a declared price before it can be used.
- **Known gaps** (not fixed by this record):
  1. The policy treats the ngrok tunnel as local. A real-data environment pointed at a tunnelled Ollama would send real data over a public tunnel. Before real data is allowed, either require a private link (LAN, Tailscale) or add a check.
  2. `AUTONOETIC_ALLOW_REAL_DATA=true` does not switch off the hosted chat adapters for synthetic-class calls. The team may want `allow_real_data` and `llm_hosted_enabled` to be mutually exclusive.
  3. "CI and tests use stubs" relies on defaults, not on a guard.
- **Must stay tested:** the tests listed above. Any new adapter must declare a `ProviderKind`, and any new path that sends text out of the process (as embeddings do) must either go through the gateway or refuse real data itself, as `embedder_from` does.

## Review trigger

Review this record when **D-08 (real-data dogfooding)** is taken up, or before any **pilot with real users**, whichever comes first. Review it sooner if a hosted provider's data terms change, or if a new path sends text off the machine outside the gateway.
