# Z2 control: the default extraction on DEV documents, repeated

2026-12-13 14:52–15:03 PKT (09:52–10:03 UTC). A control run, made to tell a prompt effect from run-to-run variation after commitments v2 lowered the document claims twice: the extraction defaults (MVP 1's configuration), on DEV-01's and DEV-02's documents only, repeated with the code of the commitments v2 attempts but every M11 setting off.

    uv run --env-file .env --package autonoetic-eval python -m autonoetic_eval.mvp2_extraction datasets/worlds/dev-01 datasets/worlds/dev-02 --sources documents --out eval/reports/mvp2-z2-documents-v1-repeat-dev/mvp2-extraction.json

| Field | Value |
|---|---|
| Code | `mvp2/zarsham` at `2681aae` plus the uncommitted commitments v2 (off in this run; [run.diffstat](run.diffstat)) |
| Dataset | DEV-01 and DEV-02 DS2 document gold (218 and 162 spans) |
| Model | Qwen3.5-4B (`qwen3.5:4b`, `d8b0f5e9760c`), the `.env` extraction route (temperature 0, seed 42, `num_ctx` 16384, thinking off, `max_tokens` 2048) |
| Settings | the defaults: prompt v2, all seven steps, value pass off, injection scan `all`, email section off, relations off, commitments v1 |
| Hardware | the advisor's PC (RTX 2070, 8 GB, Ollama 0.40.21) through an ngrok tunnel; health check passed before the run |
| Run | 0 failed documents, 0 provider retries; E03 130/130; DEV-01 383 s, DEV-02 276 s |

## Result (DEV pooled)

| | Claim F1 (tp / fp / fn) | Date F1 | Commitment F1 |
|---|---|---|---|
| [Baseline](../mvp2-z2-email-baseline-dev/README.md) (12:28 PKT) | 0.771 (113 / 17 / 50) | 0.936 | 0.645 |
| **This run** | **0.771** (113 / 17 / 50) | 0.936 | 0.645 |
| MVP 1's [record run](../mvp1-record-extraction/README.md) | 0.771 (113 / 17 / 50) | 0.937 | 0.645 |

The same counts on every kind: with the same prompt, schema and order of calls the extraction is reproduced exactly. **Later finding:** an extra model call between the main calls (with the main call unchanged) also moved the document claims, by −0.049 ([mvp2-z2-commitments-v2-call-dev-rev2](../mvp2-z2-commitments-v2-call-dev-rev2/README.md)). So of the 0.11–0.12 claim F1 lost with commitments v2 in the main prompt, part is the prompt's effect and part is the variation a different order of calls brings; the two cannot be separated from these runs.
