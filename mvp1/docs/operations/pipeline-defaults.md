# Pipeline defaults (M3-26 release candidate)

Every pipeline and prompt selection has one default, in `services/backend/autonoetic/config/settings.py`. The API, the workers, the scheduler and the evaluation harness all read it. Each is also an `AUTONOETIC_*` setting, so an operator or an eval replay can choose another variant. `infra/compose/compose.yaml` passes the variable through, empty when it is unset, and an empty value means the default. So no other file holds a default.

## Switched to v1 at M3-26

Team decision, 2027-01-01: "v1 pipeline default at M3-26 readiness" (REQ-4.15-13). Before this, the three defaulted to `v0` until the whole proactive pipeline was available.

| Setting | Default now | Was | `v1` | `v0` (kept selectable) |
|---|---|---|---|---|
| `AUTONOETIC_NEED_DETECTOR` | `v1` | `v0` | the nine need types, recorded, from ticks, changes and "Suggest now" ([need-detector.md](need-detector.md)) | MVP 1's three rules, read when suggestions are asked for |
| `AUTONOETIC_TIMING_ENGINE` | `v1` | `v0` | the Timing Engine ([timing-engine.md](timing-engine.md)) | fixed lead windows, top need delivered now |
| `AUTONOETIC_SUGGESTION_GENERATOR` | `v1` | `v0` | typed candidates, ranker and gates ([suggestion-generator.md](suggestion-generator.md)) | one card per need |

**The model profile is not part of this switch.** Its code default stays `stub`: no model, nothing leaves the machine. That is what CI, the tests and the model-free evaluation use. A deployment chooses its real profile in its own environment (`AUTONOETIC_LLM_PROFILE=local`, or routes in `AUTONOETIC_LLM_ROUTES`; `config/models/registry.yaml`). Switching the pipelines to `v1` doesn't switch the models.

With all three on `v1`, the hourly `notification_delivery` job and snooze re-entry deliver suggestions to the feed ([notifications.md](notifications.md), [scheduler runbook](../runbooks/scheduler.md)).

The workers (`autonoetic/workers/runtime.py`) and the evaluation harness (`eval/autonoetic_eval/harness/stack.py`) pass these three from `Settings`. `WorkerDeps` (`autonoetic/workers/dispatch.py`) takes its field defaults from `Settings`, so a `WorkerDeps` built without them, as the connector integration suites build it, runs `v1` too.

## Reproducing a run recorded before M3-26

Runs recorded before the switch used `v0`. Set the old values for the replay:

```
AUTONOETIC_NEED_DETECTOR=v0 AUTONOETIC_TIMING_ENGINE=v0 AUTONOETIC_SUGGESTION_GENERATOR=v0
```

The MVP 1 stub harness (`autonoetic_eval.harness`) reads them through `Settings`, like the product. The MVP 3 demonstration sets `v1` itself. The MVP 3 run's `--database` stages (E19, E14) call the v1 need detector and behaviour code directly, so the setting doesn't affect them.

## Not versioned as v0/v1

The other selections are numbered prompt versions or switches. Their defaults are team decisions, recorded beside each setting in `settings.py`, and M3-26 does not change them:

- extraction: prompt, steps, value pass, email section, relations, commitments;
- answer: prompt, grounding judge, injection scan, unsupported claims, past filter, release, sufficiency judge, event binding, abstain retry;
- retrieval: keyword rank;
- briefs: prompt and judge.

The model profile's code default stays `stub`, as above.
