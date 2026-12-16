# Z4 (a) on VAL, once: commitment F1 and E11 with real extraction

2026-12-15 13:30–14:14 UTC. The single VAL run of Z4's first target, on VAL-01 and VAL-02, with the code and settings of the [DEV run](../mvp2-z4-a-dev/README.md), as committed in `0ee6108` (which also fixes the replay user's address tag after the DEV run; that only makes the extraction cache work). Nothing was tuned on DEV for this target, and nothing was changed after reading these scores.

    uv run --env-file z4.env --package autonoetic-eval python -m autonoetic_eval.mvp2.real_model datasets/worlds/val-01 datasets/worlds/val-02 --server <throwaway PostgreSQL> --chroma-url <throwaway Chroma> --cache-dir .local/z4-cache --parts e11,commitments --out-dir eval/reports/mvp2-z4-a-val

| Field | Value |
|---|---|
| Model | Qwen3.5-4B (`qwen3.5:4b`, `d8b0f5e9760c`), `.env` extraction route; `qwen3-embedding:0.6b` |
| Settings | decided MVP 2 settings (D-20): prompt v2, email section 1, commitments 1, relations off; R7's `OWNER_CONFIDENCE_MIN` 0.7 |
| Hardware | the model host through the evaluation tunnel; health check passed before the run |
| Run | 132 + 144 steps, none rejected; 474 extraction calls, none failed, no transport retry; 1232 + 1352 s |

## Commitment F1 (owner, action, due; target ≥ 0.7, provisional): **0.710 on VAL** (DEV 0.575)

| World | Gold | Stored | **F1** (P, R) | Action F1 | Due accuracy | Named owner: correct / wrong / uncertain | Named-owner accuracy | Nobody named: kept uncertain / **owner given** |
|---|---|---|---|---|---|---|---|---|
| VAL-01 | 28 | 30 | 0.621 (0.600, 0.643) | 0.828 | 1.000 | 18 / 4 / 0 | 0.818 | 0 / 2 |
| VAL-02 | 48 | 49 | 0.763 (0.755, 0.771) | 0.887 | 1.000 | 37 / 2 / 2 | 0.902 | 0 / 1 |
| **Pooled** | 76 | 79 | **0.710** (0.696, 0.724) | 0.865 | 1.000 | 55 / 6 / 2 | 0.873 | 0 / **3** |

VAL meets the provisional target, by 0.01; DEV (0.575) does not. A second DEV run moved F1 by about 0.05 per world ([re-run](../mvp2-z4-a-dev-rerun/README.md)), so the VAL figure is at the threshold, not clearly above it. **3 owners were given where the text names nobody** (REQ-4.12-08: never silently), as on DEV (5): commitments v1 names an owner with owner confidence ≥ 0.7, so R7's policy doesn't flag them. No reminder goes out before the user confirms an owner (R7).

## E11 with real extraction (targets: selection ≥ 0.9, detection recall ≥ 0.8, provisional): **not met, 0.190**

| World | Conflicts | **Selection** | Detection recall | Detection precision | Reason accuracy | Without calendar conflicts | "Newest wins" |
|---|---|---|---|---|---|---|---|
| VAL-01 | 10 | 0.300 | 0.300 | 0.333 | 0.300 | 0.300 | 0.500 |
| VAL-02 | 11 | 0.091 | 0.091 | 0.250 | 0.091 | 0.091 | 0.636 |
| **Pooled** | 21 | **0.190** | 0.190 | 0.308 | 0.190 | 0.190 | 0.571 |

Where each gold conflict's values went (the diagnostic in [results.json](results.json)), as on DEV:

| What extraction left the conflict hierarchy | Conflicts | Detected |
|---|---|---|
| Only one gold value stated anywhere | 13 | 3 (all by the user's correction) |
| Every gold value stated, each in a different stored fact | 7 | 0 |
| Every gold value stated, in one stored fact | 1 | 1 (reason `authority`, right) |

The one conflict extraction put together was detected and settled the way the gold expects; the hierarchy is not what fails. 9 conflict groups opened on facts the gold has none for. Likely cause, as on DEV: fact identity across sources (the same fact stored under different subjects or qualifiers) and extraction recall of the second source's value. They go back to R4 and Z2's prompts with this evidence (plan §4, Z4).

Files: [results.json](results.json).
