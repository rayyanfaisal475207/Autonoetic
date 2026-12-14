# Z2: commitments v2 as a separate call, full DEV run (not the measurement of record)

2026-12-13 15:33 PKT (10:33 UTC) to 2026-12-14 00:25 PKT (19:25 UTC). The committed design of commitments v2 (prompt `memory-commitments` v2, a separate call per batch that uses only the main answer's entities), with the email section on, run fresh on DEV-01's and DEV-02's documents and email. **Two problems make it unusable as the measurement of record**, both recorded here; the measurement is [mvp2-z2-commitments-v2-dev-saved](../mvp2-z2-commitments-v2-dev-saved/README.md).

    AUTONOETIC_EXTRACTION_EMAIL_SECTION=1 AUTONOETIC_EXTRACTION_COMMITMENTS=2 uv run --env-file .env --package autonoetic-eval python -m autonoetic_eval.mvp2_extraction datasets/worlds/dev-01 datasets/worlds/dev-02 --sources emails,documents --out eval/reports/mvp2-z2-commitments-v2-call-dev-rev2/mvp2-extraction.json

| Field | Value |
|---|---|
| Code | `mvp2/zarsham` at `2681aae` plus the uncommitted commitments v2 as committed in `feat(commitments): add commitment extraction prompt v2` ([run.diffstat](run.diffstat)) |
| Dataset | DEV-01 and DEV-02, as in the baseline |
| Model | Qwen3.5-4B (`qwen3.5:4b`, `d8b0f5e9760c`), the `.env` extraction route (temperature 0, seed 42, `num_ctx` 16384, thinking off, `max_tokens` 2048) |
| Settings | prompt v2, all seven steps, value pass off, injection scan `all`, email section on, relations off, commitments v2 |
| Hardware | the advisor's PC (RTX 2070, 8 GB, Ollama 0.40.21) through an ngrok tunnel; health check passed before the run |
| Run | DEV-01 960 s, 1 document failed (`cs401-syllabus@2`, schema invalid after the repair). **DEV-02 30,986 s**: the model host was unreachable for hours during the run; 14 provider retries and 6 emails failed at the provider (`gmail:qa-onboarding/m4`, `client-feedback/m3`, `office-desks/m1..m3`, `james-api/m1`); email time p95 176 s |

## Result (DEV pooled; DEV-02 incomplete)

| | Claim F1 | Date F1 | Commitment F1 (P, R) |
|---|---|---|---|
| Documents, baseline | 0.771 | 0.936 | 0.645 (1.000, 0.476) |
| Documents, this run | 0.722 | 0.894 | 0.486 (0.340, 0.857) |
| Email, email section (replayed) | 0.259 | 0.864 | 0.866 (0.778, 0.977) |
| Email, this run | 0.292 | 0.787 | 0.894 (0.824, 0.977) |

Commitment owners ([relations.json](relations.json)): email 36 correct, 1 wrong, 3 with no owner kept uncertain, 1 given an owner silently; documents 3 correct, 3 wrong, 7 uncertain, 3 kept uncertain.

## What it showed

1. **The main answers were not reproduced.** The commitment call leaves the main call's prompt and schema exactly MVP 1's, yet 26 of the 64 documents' saved main drafts differ from the baseline's. A [repeat of the defaults](../mvp2-z2-documents-v1-repeat-dev/README.md) reproduced the baseline exactly, and the only difference here is an extra model call after each batch: with it, the model server's state between main calls changes, and temperature-0 answers are not repeated. So when the order of calls differs, the run-to-run variation of claim F1 is larger than the ±0.02 MVP 1 measured between identical runs (here −0.049 on the document claims with the main call unchanged). It also means part of the −0.11 seen with the [first](../mvp2-z2-commitments-v2-dev/README.md) and [second](../mvp2-z2-commitments-v2-dev-rev2/README.md) wordings may have been this variation, not the prompt. The separate call stays: by construction it cannot change the main call.
2. **The model host went away during DEV-02.**

Commitments v2 is therefore measured on the baseline's saved main drafts, as the relation prompt was, so that only the commitments change.
