# Failed attempt: Z2 email extraction baseline on DEV (stopped, no result)

**Failed run, kept as a record.** Started 2026-12-13 06:22 PKT (01:22 UTC) and stopped by hand at 12:28 PKT (07:28 UTC) with no result. Its successor is [mvp2-z2-email-baseline-dev](../mvp2-z2-email-baseline-dev/README.md).

    uv run --env-file .env --package autonoetic-eval python -m autonoetic_eval.mvp2_extraction datasets/worlds/dev-01 datasets/worlds/dev-02 --sources emails,documents --out eval/reports/mvp2-z2-email-baseline-dev/mvp2-extraction.json

| Field | Value |
|---|---|
| Code | `mvp2/zarsham` at `594b656` plus the uncommitted Z2 evaluation runner (`autonoetic_eval/mvp2_extraction.py`) and the email section behind its setting (off in this run) |
| Dataset | DEV-01 and DEV-02, rebuilt with `main`'s generator (`6a43138`) before the run |
| Model | Qwen3.5-4B (`qwen3.5:4b`, `d8b0f5e9760c`), the `.env` extraction route (temperature 0, seed 42, `num_ctx` 16384, thinking off, `max_tokens` 2048) |
| Settings | the defaults: extraction prompt v2, all seven extraction steps, value pass off, injection scan `all`, email section off |
| Hardware | the advisor's PC (RTX 2070, 8 GB, Ollama 0.40.21) through an ngrok tunnel; health check passed before the run |

## What happened

The runner printed results only per world, at the world's end, so a running world showed nothing. Six hours after the start the log was still empty, against about 25 minutes expected (MVP 1's document extraction on DEV took 12 minutes). The process was alive with an open connection to the tunnel and had used 4.5 s of CPU. The tunnel's health check passed at 12:19 PKT. The most likely cause is that this PC slept during the run and the open request never completed. That can't be confirmed, because nothing was logged per source.

The process was stopped (exit 127 recorded on stopping) and no report was written. The runner now prints one line per source as it finishes, and the run was started again in a new folder.

No numbers come from this attempt.
