# G10 (c): DEV-03 from the model, E03 with provider failures counted apart

2026-12-23. One live model run of DEV-03 (no cache), the first since the team decision of 2026-12-23 (`361c52d`). That decision changes how E03 is counted: it is the valid outputs over the calls the model answered, and calls the provider dropped are reported apart as `provider_failed`. This is a metric change, for the supervisor's sign-off. The command is as in [G10 (b)](../gate4-g10-dev03-model/README.md):

    uv run --env-file <env> --package autonoetic-eval python -m autonoetic_eval.extraction_eval <dev-03 world> --out eval/reports/gate4-g10-dev03-e03/extraction-dev-03.json

| Field | Value |
|---|---|
| Code | `mvp2/rayyan-gate4` at `34b1fea` (the extraction code is G10 (b)'s; the working tree's uncommitted identity changes are not used by extraction) |
| Model | Qwen3.5-4B through the tunnel; 64 structured calls; **0 provider failures, 0 transport retries** (G10 (b): 55 retries) |

## Results

| DEV-03 | G10 (b) | **This run** | Target |
|---|---|---|---|
| E03 schema validity | 0.825 (52 of 63, drops counted as invalid) | **1.0** (64 of 64, 0 repaired; `provider_failed` 0) | met |
| Claim F1 (P, R) | 0.667 (0.816, 0.563) | **0.705** (0.843, 0.606) | ≥ 0.75, not met |
| Entity F1 | | 0.629 | |
| Date F1 | 0.864 | 0.936 | |
| Commitment F1 | 0.769 | 0.769 | |
| Failed documents | 1 | **0** | |

**E03 is met on DEV-03.** The tunnel dropped nothing this time, so the new counting made no difference here. It matters on a run where the host drops calls.

**Claim F1 is up because no document failed.** G10 (b) lost `dissertation-plan@3` to the tunnel, and this run kept it. The code is the same, so the rise is the lost document plus run-to-run variation, not a fix. As in G10 (b), what is left is recall on `topic_of` (amounts, sizes, scope) and `project_status`.

Files: [extraction-dev-03.json](extraction-dev-03.json). The host's address and key are not in it.
