# G10 (b): DEV-03 claim F1 with the G10 fixes, from the model

2026-12-23. One model run of DEV-03, a persona MVP 1 never tuned on, with the code on `mvp2/rayyan-gate4` at `cd410dc`. That is the G10 extraction fixes (`d47ad4f` roles under any label, `bd68735` the type and place checks) and the longer retry window (`88d228a`). Model and settings as the [MVP 1 record run](../mvp1-record-extraction/README.md): Qwen3.5-4B, temperature 0, seed 42, `num_ctx` 16384, prompt v2, all seven steps, injection scan `all`, scorer 2.

    uv run --env-file <env> --package autonoetic-eval python -m autonoetic_eval.extraction_eval <dev-03 world> --out eval/reports/gate4-g10-dev03-model/extraction-dev-03.json

## Result

| DEV-03 | Claim F1 (P, R) | Date F1 | Commitment F1 | Failed documents | Provider retries |
|---|---|---|---|---|---|
| `main` at `120f260` ([G10 (a)](../gate4-g10-claims-three-personas/README.md)) | 0.584 (0.786, 0.465) | 0.884 | 0.727 | 3 | 23 |
| **G10 fixes, this run** | **0.667** (0.816, 0.563) | 0.864 | 0.769 | **1** (`dissertation-plan@3`) | 55 |

- **The replay held with a new model run:** 0.667, the number replaying G10 (a)'s drafts gave. The target is 0.75.
- **The retry window works:** with 5 to 120 s waits (230 s in all), the tunnel's drops cost 1 document instead of 3, though it needed more than twice the retries.
- **E03 is not read here:** it reports 52 of 63 structured calls valid (0.825). E03 counts a call that failed at the provider (`Outcome.ERROR`) as not valid, as well as an answer whose JSON was invalid after its repair. Through a tunnel that drops, it therefore measures the tunnel as well. The MVP 1 record, with no drops, had 130 of 130. Counting provider failures apart would change how E03 is computed, which is the team's decision, not a fix here.

## What is left on DEV-03 (claims)

As in G10 (a), section 4: `topic_of` (amounts, sizes and scope: "USD 450 a month", "every 15 minutes") and `project_status` are the largest misses. The prompt already defines `topic_of` that way; the model does not find them. Next: a recall pass with the verifier's checks, on the same 4B model (the team stays on Qwen3.5-4B, 2026-12-23).

## Tried and not adopted: the subject from the heading (replays, no model call)

This run's drafts lose roles the first run's found: on the charter's version 2 the model listed no "Route Delay Dashboard" entity, so the roles step had no document subject, and "Sponsor: Maya Fernandes" and "Analyst: Rania Saleh" gave nothing. The same model, settings and seed, a different draft: run-to-run variance in which entities the model lists.

| Change, replayed | DEV-03, this run | DEV-03, G10 (a) | DEV-01 record | DEV-02 record |
|---|---|---|---|---|
| Today's steps | 0.667 | 0.667 | 0.831 | 0.743 |
| Subject from the heading ("X: Project Charter"), first chunk only, when the model lists none | 0.689 | 0.667 | 0.831 | 0.730 |
| and a role claim with no value counts as covering its person | 0.621 | 0.597 | 0.824 | 0.743 |

- **The heading alone:** +0.022 on one DEV-03 run, nothing on the other or on DEV-01, and −0.013 on DEV-02. There, the model wrote a role claim backwards and with no value on `work-order-14` version 3; the scorer matched it to the gold, so the correct claims the heading gave counted as duplicates.
- **Stopping those duplicates** costs more on DEV-03 (−0.07), where such malformed claims are common and the roles step's correct claims are what score.
- Neither is adopted: too small and mixed a gain for one more rule. The variance itself is the model's: whether it lists the document's subject changes between runs. The team stays on Qwen3.5-4B (2026-12-23), so a bigger model is not the fix here.

Files: [extraction-dev-03.json](extraction-dev-03.json). The host's address and key are not in it.
