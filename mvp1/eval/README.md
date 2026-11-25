# eval

Evaluation tools for MVP 1 (package `autonoetic-eval`).

| Part | Epic | Status |
|---|---|---|
| `autonoetic_eval/scorecards/`: run fixed synthetic suites through the model gateway and write repeatable reports | F5 | done |
| Case and world loaders, timeline replay, condition runner, scorers, `eval_runs` tables | F10 | to do |

## Scorecards

A suite is a YAML file in [scorecards/suites/](scorecards/suites/). Each task names a gateway **route** (`extraction`, `answer`, `judge`...), its prompt ID and version, its messages, and an expected result with a scorer (`exact`, `contains` or `fields`). Structured tasks also count schema validity after the gateway's one repair (E03).

```powershell
uv run --package autonoetic-eval python -m autonoetic_eval.scorecards run eval/scorecards/suites/gateway-smoke.yaml --repeats 3
```

The report goes to `eval/scorecards/runs/` (ignored by git). Its `results` part is identical for the same suite on the same deterministic configuration, and its `run_id` is a hash of the suite file, the route configuration and the repeat count. Latency and the start time sit apart, in `timing`.

**Choosing the model.** Routes come from the same settings the backend reads. With no settings, every route is the stub, which costs nothing and scores near zero (it isn't a model). To score a local model:

```powershell
$env:AUTONOETIC_LLM_LOCAL_BASE_URL = "http://localhost:11434"
```

```powershell
$env:AUTONOETIC_LLM_ROUTES = '{"extraction": {"adapter": "local", "model": "qwen3:8b"}, "answer": {"adapter": "local", "model": "qwen3:8b"}}'
```

A hosted model also needs `AUTONOETIC_LLM_HOSTED_ENABLED=true` and an `ANTHROPIC_API_KEY`. Hosted spending stops at `AUTONOETIC_LLM_HOSTED_SPEND_CAP_USD` (default $2.00 per run). Scorecards are synthetic only.

The smoke suite checks that a configuration works end to end. The model-selection scorecards (M6) need GED v1.1 (M1) and the DS2 gold as suites.
