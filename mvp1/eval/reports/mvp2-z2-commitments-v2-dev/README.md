# Failed attempt: commitments v2, first wording, on DEV (superseded, not committed)

2026-12-13 13:58–14:25 PKT (08:58–09:25 UTC). The first wording of commitments v2 (prompt `memory-extraction-commitments` v2) with the email section on, on DEV-01's and DEV-02's documents and email. **Rejected:** it cost 0.11 claim F1 on the documents. The committed wording is measured in [mvp2-z2-commitments-v2-dev-rev2](../mvp2-z2-commitments-v2-dev-rev2/README.md).

    AUTONOETIC_EXTRACTION_EMAIL_SECTION=1 AUTONOETIC_EXTRACTION_COMMITMENTS=2 uv run --env-file .env --package autonoetic-eval python -m autonoetic_eval.mvp2_extraction datasets/worlds/dev-01 datasets/worlds/dev-02 --sources emails,documents --out eval/reports/mvp2-z2-commitments-v2-dev/mvp2-extraction.json

| Field | Value |
|---|---|
| Code | `mvp2/zarsham` at `2681aae` plus the uncommitted commitments v2 with this run's wording ([run.diffstat](run.diffstat)) |
| Dataset | DEV-01 and DEV-02 (email gold 64 and 61 spans, DS2 document gold 218 and 162, relation gold 50 and 48) |
| Model | Qwen3.5-4B (`qwen3.5:4b`, `d8b0f5e9760c`), the `.env` extraction route (temperature 0, seed 42, `num_ctx` 16384, thinking off, `max_tokens` 2048) |
| Settings | prompt v2, all seven steps, value pass off, injection scan `all`, email section on, relations off, **commitments v2** (owner threshold 0.6) |
| Hardware | the advisor's PC (RTX 2070, 8 GB, Ollama 0.40.21) through an ngrok tunnel; health check passed before the run |
| Run | 0 failed sources, 0 provider retries; E03 404/404 (1 repaired); DEV-01 799 s, DEV-02 739 s |

## The wording

It replaced MVP 1's three-line commitment rule with a 17-line rule: what counts as a commitment (adding a to-do item in the user's own list, "we'll …" and "someone should …"), who the owner is (the person the text names, not always the writer; a to-do item with no name is the user's; no owner when no one is named), an owner-confidence scale (1.0 named, 0.9 the user's own to-do list, 0.5 implied, 0 none), the stated status, and what is not a commitment.

## Result (DEV pooled)

| | Claim F1 (P, R) | Date F1 | Commitment F1 (P, R) |
|---|---|---|---|
| Documents, baseline (v1) | 0.771 (0.869, 0.693) | 0.936 | 0.645 (1.000, 0.476) |
| **Documents, this run** | **0.662** (0.788, 0.571) | **0.894** | 0.789 (0.882, 0.714) |
| Email, email section with v1 (replayed) | 0.259 | 0.864 | 0.866 (0.778, 0.977) |
| Email, this run | 0.275 | 0.853 | 0.849 (0.750, 0.977) |

Commitment owners against the relation gold ([relations.json](relations.json); "uncertain" = not established under the 0.6 threshold):

| | Email | Documents |
|---|---|---|
| Baseline (v1 rule) | 11 correct, 6 wrong | 2 correct, 4 wrong, 2 uncertain; 1 owner given where none is named |
| Email section, v1 rule | 37 correct; 4 owners given where none is named | — |
| This run | 33 correct, 2 wrong, 2 uncertain; 4 with no owner kept uncertain | 2 correct, 1 wrong, 8 uncertain; 3 with no owner kept uncertain |

## Why it was rejected

The document claims fell by 20 true positives (claim F1 0.771 → 0.662), in documents with no commitment at all. In `fyp-proposal@2` the draft reversed the `works_on` subjects ("web client works_on Zara Hussain"), made the supervisor supervise himself and lost the member list. Nothing in the new rule is about claims. At the time this was read as the 4B model's sensitivity to the prompt; a later run showed that a different order of model calls alone moves the document claims by about 0.05 ([mvp2-z2-commitments-v2-call-dev-rev2](../mvp2-z2-commitments-v2-call-dev-rev2/README.md)), so part of the drop may be that variation. Commitments and owners did improve (document commitment F1 0.645 → 0.789; no owner given silently), so the next wording keeps MVP 1's rule word for word and adds only four short lines after it.
