# Z2: commitments v2 (the commitment call) on the DEV baseline's saved drafts

2026-12-14 09:49–09:53 PKT (04:49–04:53 UTC). **The measurement of record for commitments v2** (prompt `memory-commitments` v2): the commitment call made on each batch's **saved main draft**, as the engine makes it after the main answer, then the deterministic steps and the scoring. Documents use the [baseline](../mvp2-z2-email-baseline-dev/README.md)'s drafts, email the [email-section run](../mvp2-z2-email-section-dev/README.md)'s drafts. The main answers are the saved ones, so claims, dates and entities are those runs' exactly and only the commitments change. A fresh run does not give that: the extra call between main calls changes the model server's state and the main answers vary ([mvp2-z2-commitments-v2-call-dev-rev2](../mvp2-z2-commitments-v2-call-dev-rev2/README.md)).

    uv run --env-file .env --package autonoetic-eval python -m autonoetic_eval.mvp2_extraction datasets/worlds/dev-01 datasets/worlds/dev-02 --sources documents --call-commitments eval/reports/mvp2-z2-email-baseline-dev/mvp2-extraction.json --out eval/reports/mvp2-z2-commitments-v2-dev-saved/documents.json
    uv run --env-file .env --package autonoetic-eval python -m autonoetic_eval.mvp2_extraction datasets/worlds/dev-01 datasets/worlds/dev-02 --sources emails --call-commitments eval/reports/mvp2-z2-email-section-dev/mvp2-extraction-replayed.json --out eval/reports/mvp2-z2-commitments-v2-dev-saved/emails.json

| Field | Value |
|---|---|
| Code | `mvp2/zarsham` at `2681aae` plus commitments v2 as committed in `feat(commitments): add commitment extraction prompt v2` ([run.diffstat](run.diffstat)), except that the saved drafts here drop each commitment's stated status (fixed before the commit; spans and owners are unaffected, so the numbers below are too) |
| Dataset | DEV-01 and DEV-02 (DS2 document gold, DS5 email gold, DS5b relation gold) |
| Model | Qwen3.5-4B (`qwen3.5:4b`, `d8b0f5e9760c`), the `.env` extraction route (temperature 0, seed 42, `num_ctx` 16384, thinking off, `max_tokens` 2048) |
| Settings | the saved runs' (prompt v2, all seven steps, value pass off, injection scan `all`; email section on for email), commitments v2, owner threshold 0.6 |
| Hardware | the advisor's PC (RTX 2070, 8 GB, Ollama 0.40.21) through an ngrok tunnel; health check passed before the run |
| Run | one commitment call per batch: 65 s for the 64 document versions, 128 s for the 137 messages |

## The design

The main extraction call stays exactly MVP 1's (prompt and schema). One more call per batch, shown the main answer's entities, lists only the commitments: owner as the text names it (not always the writer; the sender for "I will"; the user for an unnamed item of their own to-do list; nobody for "someone should" or "we'll"), owner confidence (1.0 named, 0.9 the user's own list, 0.5 implied, 0 nobody) and the stated status. Its commitments replace the main answer's; it adds no entity (an owner outside the main answer's entities leaves the commitment uncertain). The world-state service stores a commitment `uncertain` when it has no owner or the owner confidence is below 0.6; `uncertain` is never proposed. The two earlier designs, which changed the main call, are [mvp2-z2-commitments-v2-dev](../mvp2-z2-commitments-v2-dev/README.md) and [-rev2](../mvp2-z2-commitments-v2-dev-rev2/README.md).

## Result (DEV pooled)

| | Claim F1 | Date F1 | Commitment F1 (P, R) |
|---|---|---|---|
| Documents, MVP 1's commitments (baseline) | 0.771 | 0.936 | 0.645 (1.000, 0.476) |
| **Documents, commitments v2** | 0.771 (unchanged) | 0.936 (unchanged) | **0.480** (0.414, 0.571) |
| Email, MVP 1's commitments with the email section | 0.259 | 0.864 | 0.866 (0.778, 0.977) |
| **Email, commitments v2** with the email section | 0.259 (unchanged) | 0.855 | **0.875** (0.792, 0.977) |

The email date F1 moves slightly because a commitment's due date also becomes a `due_date` claim (the email section's complement), now from v2's commitments.

Commitment owners against the relation gold ([relations-documents.json](relations-documents.json), [relations-emails.json](relations-emails.json); "uncertain" = not established):

| | Text names the owner: correct / wrong / uncertain | Text names nobody: kept uncertain / owner given silently |
|---|---|---|
| Documents, MVP 1's rule (baseline) | 2 / 4 / 2 | 0 / 1 |
| **Documents, v2** | 2 / 2 / 4 | 2 / 0 |
| Email, MVP 1's rule with the email section | 37 / 0 / 0 | 0 / 4 |
| **Email, v2** | 36 / 1 / 0 | 1 / 3 |

*Note 2026-12-15: the owner threshold here is commitments v2's own 0.6. At the joint merge R7's design was adopted (an `uncertain` flag beside the status, `OWNER_CONFIDENCE_MIN` 0.7), so these owner figures were measured at 0.6, before 0.7 was adopted. Not re-run; commitment F1 at 0.7 is measured in Z4.*

## What it shows

- **Email: about even.** Commitment F1 0.866 → 0.875; one fewer owner given where the text names nobody (4 → 3), one wrong owner more (0 → 1). The email section already did most of the work.
- **Documents: safer owners, worse commitments.** No owner is given silently any more, and wrong owners halve (4 → 2), but the commitment call lists many items the gold does not hold as commitments (precision 1.000 → 0.414), so commitment F1 falls 0.645 → 0.480.
- So commitments v2 is not better overall on DEV. It stays off by default (`AUTONOETIC_EXTRACTION_COMMITMENTS=1`); whether to use it, perhaps for email only, is a team decision for MVP2 7 (R7, and commitment F1 in Z4, target 0.7 on owner, action and due).
