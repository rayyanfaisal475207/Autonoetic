# Failed attempt: commitments v2, short addition to the main prompt, on DEV (not committed)

2026-12-13 14:25–14:52 PKT (09:25–09:52 UTC). The second wording of commitments v2: MVP 1's commitment rule kept word for word in the main prompt, with four short lines after it (owner confidence, the user's own to-do list, no owner when no one is named, the stated status), and the main call's schema with the commitment `status` field. **Rejected:** the document claims fell as with the [first wording](../mvp2-z2-commitments-v2-dev/README.md). The committed design moves commitments v2 into a separate call: [mvp2-z2-commitments-v2-call-dev](../mvp2-z2-commitments-v2-call-dev/README.md).

    AUTONOETIC_EXTRACTION_EMAIL_SECTION=1 AUTONOETIC_EXTRACTION_COMMITMENTS=2 uv run --env-file .env --package autonoetic-eval python -m autonoetic_eval.mvp2_extraction datasets/worlds/dev-01 datasets/worlds/dev-02 --sources emails,documents --out eval/reports/mvp2-z2-commitments-v2-dev-rev2/mvp2-extraction.json

| Field | Value |
|---|---|
| Code | `mvp2/zarsham` at `2681aae` plus the uncommitted second wording ([run.diffstat](run.diffstat)) |
| Dataset | DEV-01 and DEV-02, as in the baseline |
| Model | Qwen3.5-4B (`qwen3.5:4b`, `d8b0f5e9760c`), the `.env` extraction route (temperature 0, seed 42, `num_ctx` 16384, thinking off, `max_tokens` 2048) |
| Settings | prompt v2, all seven steps, value pass off, injection scan `all`, email section on, relations off, commitments v2 (this wording) |
| Hardware | the advisor's PC (RTX 2070, 8 GB, Ollama 0.40.21) through an ngrok tunnel; health check passed before the run |
| Run | 1 failed document (`fyp-schedule@3`: schema invalid after the repair; E03 194/195 for DEV-01), 0 provider retries; DEV-01 824 s, DEV-02 715 s |

## Result (DEV pooled)

| | Claim F1 | Date F1 | Commitment F1 |
|---|---|---|---|
| Documents, baseline (v1) | 0.771 | 0.936 | 0.645 |
| Documents, first wording | 0.662 | 0.894 | 0.789 |
| **Documents, this run** | **0.652** | 0.905 | 0.571 |
| Email, email section with v1 (replayed) | 0.259 | 0.864 | 0.866 |
| Email, this run | 0.280 | 0.859 | 0.824 |

Commitment owners ([relations.json](relations.json)): email 34 correct, 2 wrong, 1 uncertain, 3 with no owner kept uncertain and 1 given an owner silently; documents 2 correct, 1 wrong, 6 uncertain, 1 kept uncertain and 1 given silently.

## Why it was rejected

A four-line addition cost as much claim F1 as the 17-line rewrite (−0.12 against −0.11), so the length of the rule is not the cause: any change to the main call's commitment rule and schema moves the 4B model's claims. A [repeat of the defaults on the documents](../mvp2-z2-documents-v1-repeat-dev/README.md) gave the baseline's numbers exactly; a later run showed that a different order of calls alone moves them by about 0.05, so part of the drop may be variation. Ownership was also weaker than the first wording's (two owners given silently). Commitments v2 therefore became a separate call after the main answer, which leaves the main call exactly MVP 1's.
