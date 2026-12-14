# Z2: relation prompt v1 (final wording) on the DEV baseline's drafts

2026-12-13 13:35–13:40 PKT (08:35–08:40 UTC). The final wording of `relations/v1` (prompt `memory-relations` v1, as committed in `2681aae`), called once per batch on the **saved model drafts of the [baseline](../mvp2-z2-email-baseline-dev/README.md)**, so the main answer is the baseline's and only the relation prompt varies. Tuned on DEV only. The first wording is [mvp2-z2-relations-v1-dev](../mvp2-z2-relations-v1-dev/README.md).

    uv run --env-file .env --package autonoetic-eval python -m autonoetic_eval.mvp2_relations eval/reports/mvp2-z2-email-baseline-dev/mvp2-extraction.json --call-relations eval/reports/mvp2-z2-relations-v1-dev-rev2/mvp2-extraction-relations.json --out eval/reports/mvp2-z2-relations-v1-dev-rev2/relations.json

| Field | Value |
|---|---|
| Code | `mvp2/zarsham` at `f83836c` plus the relation prompt as committed in `2681aae` (the final verifier, with a whole word of the person's name, was added after this run and the answers re-scored with it: no model call) |
| Dataset | DEV-01 and DEV-02 (34 relations other than commitments in reach; 1 Drive-only row out of reach) |
| Model | Qwen3.5-4B (`qwen3.5:4b`, `d8b0f5e9760c`), the `.env` extraction route (temperature 0, seed 42, `num_ctx` 16384, thinking off, `max_tokens` 2048) |
| Hardware | the advisor's PC (RTX 2070, 8 GB, Ollama 0.40.21) through an ngrok tunnel; health check passed before the run |
| Run | one relation call per batch with entities; 0 failed calls; 4 min 40 s for both worlds |

## What changed from the first wording

The subject of `supervised_by` is the course, project, society or organisation itself, "not one of its events, meetings, documents, deliverables or parts" (with a made-up example), and `works_on` lists the DS2 cue words (teaching or lab assistant, contact, assigned to, developer, tester, author, maintainer, account manager, "with", the person who builds a part).

## Result (relation gold, DEV pooled; [relations.json](relations.json))

| | P | R | F1 | tp / fp / fn | Wrong owner |
|---|---|---|---|---|---|
| MVP 1 (the main answer's relation claims) | 0.326 | 0.441 | 0.375 | 15 / 31 / 19 | 12 |
| relations/v1, first wording (re-scored) | 0.486 | 0.500 | 0.493 | 17 / 18 / 17 | 11 |
| **relations/v1, final wording** | **0.533** | 0.471 | **0.500** | 16 / 14 / 18 | **9** |

"Wrong owner" counts proposals with the gold's predicate and object but another subject: a relationship belongs to its subject (REQ-4.8-07), so a wrong subject is a wrong owner.

- **+0.125 F1 over MVP 1's claims**, with less than half the false positives (14 against 31) and fewer wrong owners (9 against 12). The reversed `member_of` of the claims ("StudySync member_of Hira Siddiqui") is gone: the members are the subjects.
- **What is left**: the model still makes an event or a part the subject in some documents ("Code Sprint supervised_by Omar Farooq", "Team Offsite supervised_by Chloe Evans") although the prompt says not to; a teaching assistant is read as `supervised_by` instead of `works_on`; and DEV-02's project roles are mostly missed: explicit role lines ("Project manager: Hannah Whitfield", "Sponsor: Grace Liu", "Release approver: Marcus Bell") as well as roles the gold reads from a table cell (a risk owner) or a "Present:" line (a UAT lead). A deterministic rewrite of the subject was not added: whether "Code Sprint organised by Omar" belongs to the event or to the society is the world model's call (MVP2 2, R4), not extraction's.
- The gold's `status` is the world model's at the end (a later version makes a relation `former`, a dispute makes it `possible`), so it is not scored as extraction's. All 30 distinct proposals here say `current`; of the 16 matched gold rows, 13 are `current`, 1 `former` and 2 `possible` at the end of the world.
