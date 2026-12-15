# Failed attempt: Z2 on VAL-01 (stopped: the model host failed during the run, no result)

2026-12-14 10:05–10:25 PKT (05:05–05:25 UTC), stopped by hand. The single VAL-01 run of Z2 (email section, `relations/v1` and commitments v2 on, documents and email, through the engine as the worker runs them). **No result:** the model host failed intermittently during the run, and the run was stopped before it wrote any report. No VAL-01 score was produced or read, so nothing was tuned on it; the run is repeated once when the host is up.

    AUTONOETIC_EXTRACTION_EMAIL_SECTION=1 AUTONOETIC_EXTRACTION_RELATIONS=1 AUTONOETIC_EXTRACTION_COMMITMENTS=2 uv run --env-file .env --package autonoetic-eval python -m autonoetic_eval.mvp2_extraction datasets/worlds/val-01 --sources emails,documents --out eval/reports/mvp2-z2-val-01/mvp2-extraction.json

| Field | Value |
|---|---|
| Code | `mvp2/zarsham` at `2681aae` plus commitments v2 as committed in `53b9e05` ([run.diffstat](run.diffstat)) |
| Dataset | VAL-01 rebuilt with `main`'s generator (`6a43138`) |
| Model | Qwen3.5-4B (`qwen3.5:4b`, `d8b0f5e9760c`), the `.env` extraction route |
| Hardware | the advisor's PC (RTX 2070, 8 GB, Ollama 0.40.21) through an ngrok tunnel; health check passed before the run (10:05 PKT) |

## What happened

19 of the first 46 sources failed at the provider after both retries (26–47 s each: the 5 s and 20 s waits), interleaved with sources that succeeded. The health check after stopping returned HTTP 503, then 404 (the tunnel's endpoint offline). An earlier gap of the same kind hit the [full DEV commitments run](../mvp2-z2-commitments-v2-call-dev-rev2/README.md). The run log ([run.log](run.log)) lists every source's status.
