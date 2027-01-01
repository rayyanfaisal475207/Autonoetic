# Model gateway: routes, resilience, prompts and secrets

MVP3 R1 (REQ-4.22-02, -04, -05, -06, -07, -14; SEC-16, OTH-15). The gateway
(`services/backend/autonoetic/llm_gateway/`) is the only way code calls a model.

## Routes come from the registry

`config/models/registry.yaml` holds the models, with their licence and data terms, and the
routes. It is read and checked at start, and a gateway never starts from an invalid one.
`AUTONOETIC_LLM_PROFILE` picks the profile:

| Profile | Routes |
|---|---|
| `stub` (default) | every route on the deterministic stub: CI, tests, model-free evaluation |
| `local` | the evaluation PC's Ollama: Qwen3.5-4B champions, the 9B as fallback on R0/R1 routes (needs `AUTONOETIC_LLM_OLLAMA_BASE_URL`) |

`AUTONOETIC_LLM_ROUTES` still overrides a route's champion, and the route keeps its fallback.
That is how the tunnel set-up works. A model the registry doesn't list is logged as
`model_not_in_registry`: add it with its licence and data terms.

## Retry, circuit breaker, fallback chain

- **Retry.** A recoverable failure (timeout, lost connection, HTTP 408, 429 or 5xx) is sent once
  more. An invalid request (other 4xx, a bad reply) is not.
- **Circuit breaker**, per route target (`route`, `adapter:model`):
  - closed: calls go through;
  - 3 provider failures in a row open the circuit;
  - after 30 s it is half-open, and one trial call goes through;
  - a success closes it, a failure opens it again.

  The numbers are in the registry's `gateway` block. Only provider failures count: an output
  that fails its schema, a policy refusal and the spend cap don't. The API process's gateways
  share one set of breakers, and each worker has its own.
- **Chain** (REQ-4.22-06):
  - the champion first;
  - then the fallback, only on routes the registry marks `allowed`, which are R0/R1 only and
    never extraction or embeddings;
  - then a template, only on a route that [`config/models/template-replies-v1.json`](../../config/models/template-replies-v1.json)
    names (today only `brief`): the caller's, or for a text call the configured text. A
    template is a fixed reply that states no fact, and it says that nothing was generated. The
    step names it (`model` is the template ID) and the provenance's `params` carry
    `template` and `template_version`; a brief made this way has `generation_mode` `template`
    and the web says no AI text was written for it;
  - then abstention (`ModelUnavailableError`). An answer then abstains with `model_unavailable`.

  Routes that state facts (answer, extraction, judge, brief_judge, planning) and embeddings are
  listed under `never`: a caller that offers one a template is refused (`TemplateRefusedError`)
  before any model call, and a route named nowhere is treated the same. The gateway does not
  start if the file puts a template on a route listed under `never`, on an unknown route or on
  an R2+ route.

  Refusals (data-class policy, hosted opt-in, spend cap, secret in prompt) never fall back.
  Each step is in the call's provenance (`steps`), its usage records (`step`), the run's
  decision trace, and `autonoetic_model_chain_steps_total`.

**Degraded state.** `/api/v1/health` and `/readyz` report a `model` component. It is `degraded`
while any circuit is open or half-open, and lists those targets. The web shell polls `/health`
every minute and shows a banner while the model is degraded.

## Prompts are versioned files

Prompt wording lives in `mvp1/prompts/<prompt id>/`. See [the prompts README](../../prompts/README.md)
for how to add a version.
- `manifest.json` holds every file's hash and every version's hash.
- A file that doesn't match stops the process at load.
- CI fails when a version on main now sends different wording.
- The bootstrap step writes `prompts.deployed` to the audit log, once per manifest.

## No secret in a prompt (REQ-4.22-07)

A gateway built from settings refuses, and audits with reason `secret_in_prompt`, any call
whose messages or embedding texts contain a guarded secret. The secrets are every `SecretStr`
setting and the password in each `*_url` setting.

The rule is about the value's shape (`guarded_secret` in `config/settings.py`), the same for
every setting. A value is guarded only when it cannot occur in ordinary text:

- 12 characters or more, or 8 or more mixing at least two of letters, digits and symbols;
- never letters only, at any length, and never a value with spaces.

So a weak development password such as `postgres` never blocks a document that names
PostgreSQL, while a key or token is refused wherever it appears. An unguarded value still never
reaches a prompt from code, because prompts are built from the user's evidence and the
versioned files. The guard catches a secret copied into a document by mistake.

## In the container image

The image copies all of `config/` and `prompts/` and sets `AUTONOETIC_CONFIG_DIR=/app/config`
and `AUTONOETIC_PROMPTS_DIR=/app/prompts`. Every loader takes its default file from that root
(`autonoetic/paths.py`), and each loader's own `AUTONOETIC_*` path setting still overrides its
file. CI runs `python -m autonoetic.paths` in the built image: it loads every configuration and
prompt file where the installed package looks for it.
