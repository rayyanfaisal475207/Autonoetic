# Z2: the email section of the extraction prompt on DEV email (M11)

2026-12-13 12:59–13:17 PKT (07:59–08:17 UTC). The baseline with one change, the email section on (`AUTONOETIC_EXTRACTION_EMAIL_SECTION=1`), on DEV-01's and DEV-02's email only (documents never get the section). Tuned on DEV only.

    AUTONOETIC_EXTRACTION_EMAIL_SECTION=1 uv run --env-file .env --package autonoetic-eval python -m autonoetic_eval.mvp2_extraction datasets/worlds/dev-01 datasets/worlds/dev-02 --sources emails --out eval/reports/mvp2-z2-email-section-dev/mvp2-extraction.json

| Field | Value |
|---|---|
| Code | `mvp2/zarsham` at `594b656` plus the uncommitted email section (committed in `feat(extraction): add email-aware prompt section`); [run.diffstat](run.diffstat) |
| Dataset | DEV-01 and DEV-02 as in the [baseline](../mvp2-z2-email-baseline-dev/README.md) (137 messages, email gold 64 and 61 spans) |
| Model | Qwen3.5-4B (`qwen3.5:4b`, `d8b0f5e9760c`), the `.env` extraction route (temperature 0, seed 42, `num_ctx` 16384, thinking off, `max_tokens` 2048) |
| Settings | the baseline's (prompt v2, all seven steps, value pass off, injection scan `all`) with the email section v1 on |
| Hardware | the advisor's PC (RTX 2070, 8 GB, Ollama 0.40.21) through an ngrok tunnel; health check passed before the run |
| Run | 0 failed messages, 0 provider retries; E03 274/274; DEV-01 481 s, DEV-02 552 s |

## What the section says

For an email only (prompt `memory-extraction-email` v1, appended to the main prompt): the subject and header lines say who wrote the message, to whom and when, and are not facts; "I" is the sender on the From line and "you" the people on the To line; every sentence in which someone says they will do something is a commitment (the sender owns an "I will …"), with its due date also a `due_date` claim; people named only in the header are not entities unless a claim or commitment needs them; a greeting and a sign-off are not claims; a forwarded copy is read once, as stated there, with its own From and Date lines; lines quoted with ">" or after "On … wrote:" are not extracted; a request is not a commitment until someone agrees to it.

## Result (email gold, DEV pooled)

| | Claim F1 (P, R) | Date F1 (P, R) | Commitment F1 (P, R) | Entity F1 |
|---|---|---|---|---|
| Baseline (section off) | 0.132 (0.080, 0.389) | 0.866 (0.873, 0.859) | 0.515 (0.739, 0.395) | 0.042 |
| **This run** (section on) | 0.269 (0.206, 0.389) | **0.667** (0.787, 0.578) | **0.866** (0.778, 0.977) | 0.043 |
| **Final: this run's drafts replayed with the commitment due dates** | **0.259** (0.194, 0.389) | **0.864** (0.838, 0.891) | **0.866** (0.778, 0.977) | 0.043 |

Per world (final): DEV-01 claim 0.333, date 0.938, commitment 0.917; DEV-02 claim 0.167, date 0.794, commitment 0.816. Extraction time per message: p50 7.8 s / 8.0 s, p95 11.7 s / 12.5 s (DEV-01 / DEV-02), the baseline's.

- **Commitments: 0.515 → 0.866** (recall 0.395 → 0.977). Every "I will … by <date>" sentence of the sender's is now a commitment.
- **Claims: 0.132 → 0.259.** False positives from the header lines fall from 39 to 7; what is left is body phrases the gold does not hold. The email gold holds few claims (18), so the claim F1 moves in large steps.
- **Dates: lost, then kept.** With the section the model puts a commitment's due date in the commitment and drops the `due_date` claim the prompt also asks for, so 22 due dates were missed (date F1 0.667). The gold and the prompt both say a due date inside a commitment is also a `due_date` claim, so a deterministic complement adds it from the model's own commitment (`extraction/commitment_dates.py`: the date text must be inside the commitment's quote, the subject is the owner, nothing is added when a claim already gives that date there or when the commitment has no owner). It is part of the email section and applies to email only, so no document's extraction changes. Replayed on this run's drafts (no model call, `--replay`, [mvp2-extraction-replayed.json](mvp2-extraction-replayed.json)), date F1 is 0.864 against the baseline's 0.866.

## Failed or dropped attempts

- No failed run. Before this run, the section's first wording only said that the sender owns an "I will …" commitment. After the baseline showed the model listing none of those sentences as commitments, the wording was changed to say that every "will do" sentence is a commitment. The first wording was never run.
