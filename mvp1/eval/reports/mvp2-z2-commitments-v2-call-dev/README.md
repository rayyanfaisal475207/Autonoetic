# Failed attempt: commitments v2 as a separate call that could add entities (stopped)

2026-12-13 15:05–15:32 PKT (10:05–10:32 UTC), stopped by hand during DEV-02. The first version of the separate commitment call (prompt `memory-commitments` v2): the main call left exactly MVP 1's, one more call per batch listing the commitments, **allowed to add an owner the main answer had not listed as a new entity**. Stopped because DEV-01's documents moved although the main call had not changed; the fixed version is [mvp2-z2-commitments-v2-call-dev-rev2](../mvp2-z2-commitments-v2-call-dev-rev2/README.md). No report file was written; the numbers below are the run log's.

    AUTONOETIC_EXTRACTION_EMAIL_SECTION=1 AUTONOETIC_EXTRACTION_COMMITMENTS=2 uv run --env-file .env --package autonoetic-eval python -m autonoetic_eval.mvp2_extraction datasets/worlds/dev-01 datasets/worlds/dev-02 --sources emails,documents --out eval/reports/mvp2-z2-commitments-v2-call-dev/mvp2-extraction.json

| Field | Value |
|---|---|
| Code | `mvp2/zarsham` at `2681aae` plus the uncommitted separate commitment call ([run.diffstat](run.diffstat)) |
| Dataset | DEV-01 and DEV-02, as in the baseline |
| Model | Qwen3.5-4B (`qwen3.5:4b`, `d8b0f5e9760c`), the `.env` extraction route (temperature 0, seed 42, `num_ctx` 16384, thinking off, `max_tokens` 2048) |
| Settings | prompt v2, all seven steps, value pass off, injection scan `all`, email section on, relations off, commitments v2 (separate call) |
| Hardware | the advisor's PC (RTX 2070, 8 GB, Ollama 0.40.21) through an ngrok tunnel; health check passed before the run |
| Run | stopped after DEV-01 (98 sources) and 51 of DEV-02's 104; no failed source until then (exit 127 recorded on stopping) |

## DEV-01 (from the log)

| DEV-01 | Claim F1 | Date F1 | Commitment F1 |
|---|---|---|---|
| Documents, baseline | 0.807 | 0.971 | 0.588 |
| **Documents, this run** | **0.733** | **0.895** | 0.488 (P 0.345, R 0.833) |
| Email, email section (replayed) | 0.333 | 0.938 | 0.917 |
| Email, this run | 0.333 | 0.842 | 0.894 |

## Why it was stopped

The main call was MVP 1's, so the main draft was too, but the owners the commitment call added joined the batch's entities, and the verifier reads that list for claims: a subject named by its name, the one other party a quote names (object repair), and the role step's people. More entities changed which claims and dates were kept. The commitment call now uses only the main answer's entities: an owner it cannot find among them is dropped by the verifier, so the commitment is stored uncertain, never assigned silently.
