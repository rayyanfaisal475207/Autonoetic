# Z2: relation prompt v1, first wording, on the DEV baseline's drafts (superseded)

2026-12-13 13:21–13:26 PKT (08:21–08:26 UTC). The first wording of `relations/v1` (prompt `memory-relations` v1), called once per batch on the **saved model drafts of the [baseline](../mvp2-z2-email-baseline-dev/README.md)** (DEV-01 and DEV-02, documents and email). The main answer is identical to the baseline, so only the relation prompt varies. Superseded by the revised wording in [mvp2-z2-relations-v1-dev-rev2](../mvp2-z2-relations-v1-dev-rev2/README.md); kept as a record.

    uv run --env-file .env --package autonoetic-eval python -m autonoetic_eval.mvp2_relations eval/reports/mvp2-z2-email-baseline-dev/mvp2-extraction.json --call-relations eval/reports/mvp2-z2-relations-v1-dev/mvp2-extraction-relations.json --out eval/reports/mvp2-z2-relations-v1-dev/relations.json

| Field | Value |
|---|---|
| Code | `mvp2/zarsham` at `594b656` plus the uncommitted relation prompt (committed in `feat(extraction): add relation extraction prompt v1`, `2681aae`, with the later wording) |
| Dataset | DEV-01 and DEV-02 (relation gold 50 and 48 rows; 34 relations other than commitments in reach, 1 Drive-only) |
| Model | Qwen3.5-4B (`qwen3.5:4b`, `d8b0f5e9760c`), the `.env` extraction route (temperature 0, seed 42, `num_ctx` 16384, thinking off, `max_tokens` 2048) |
| Hardware | the advisor's PC (RTX 2070, 8 GB, Ollama 0.40.21) through an ngrok tunnel; health check passed before the run |
| Run | one relation call per batch with entities (0.9–3 s each); 0 failed calls |

## Result (relation gold, DEV pooled; subject, predicate and object; [relations.json](relations.json))

| | P | R | F1 | Wrong owner |
|---|---|---|---|---|
| MVP 1 (the main answer's relation claims) | 0.326 | 0.441 | 0.375 | 12 |
| As first scored (verifier: the object's name in the quote; scorer before its fix) | 0.375 | 0.353 | 0.364 | 11 |
| **Re-scored with the final verifier and scorer** (no model call) | 0.486 | 0.500 | **0.493** | 11 |

## What this run found (each fixed before the next run)

- **The verifier asked for the wrong name.** It required the object's name in the quote. A member list ("Group members: Hira Siddiqui, Ali Khan and Zara Hussain.") names the members, not the group, so every `member_of` was rejected. The DS2 rule spans the *person* of a role, so the verifier now requires the person: the supervisor of `supervised_by`, the member or the one working otherwise, by full name or a whole word of it ("Bilal used to run …"). The same rule rejects a relation whose subject the quote does not name ("Dr. Ayesha Malik works_on the backend API" from Hira's sentence).
- **A scorer bug.** For a part given as text ("the web client"), the scorer compared the proposal with the gold's `object_name`, which for that predicate is the person. It now compares with the gold `object`, and accepts one part of a listed pair ("the backend API" of "the backend API and the scheduling service"). This changed the baseline's wrong-owner count from 17 to 12, not its F1.
- **Subject granularity.** The model makes an event or a part the subject ("Code Sprint", "Proposal defence", "project charter", "scheduling algorithm"), where the gold, following the DS2 rule, has the course, project or organisation. The revised wording says so.
