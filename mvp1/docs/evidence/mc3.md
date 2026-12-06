# Evidence — MC3 Chat completeness and run records

| Field | Value |
|---|---|
| Epic | MC3 — Chat completeness and run records (mvp1/README.md §7, Phase 4) |
| Lane | E/I |
| SRS | REQ-4.9-01, REQ-4.9-13, REQ-4.22-13, REQ-4.9-14, QUAL-06 |
| Status | **Done.** Conversations can be renamed, deleted (verified, nothing left) and their latest answer regenerated; every answer, extraction and suggestion run writes a run record with its configuration version, steps, model calls and limits, and a decision trace of IDs and reason codes only. |
| Recorded | 2026-12-07 |
| Final commit verified | `d0c9312` |

## What was delivered

| Commit | Module |
|---|---|
| `f262aa4` | **Run records** (REQ-4.22-13, QUAL-06). Migration 0020 adds `agent_runs` (workflow `cross_source_qa`, `memory_extraction` or `suggestion`; trigger `user`, `regenerate`, `system` or `evaluation`; condition; configuration version; status; termination reason; timed steps; model calls; tokens; limits; latency) and `decision_traces` (one per run), both under RLS with the synthetic-only evaluator policy. `chat_messages.run_id`, `suggestions.run_id` and `eval_case_results.run_id` link an output to its run. A configuration version is `<workflow>-<sha256[:16]>` of the prompts, models, parameters and limits, registered once in `config_versions` (the application role gains INSERT only). The LLM gateway reports every call to the run it belongs to, so model calls and tokens are counted per run. `check_trace` refuses any trace value that is not an ID, number or code. Extraction records one run per extraction (same ID as its `extraction_runs` row, steps `extract` and `persist`); suggestion detection records one run per pass (steps `detect`, `gate`, `deliver`; termination reason = the decision). |
| `77a3928` | **Answer runs** (REQ-4.22-13, REQ-4.9-14, TC-QUAL-05). Each answer records its run: trigger (`user`, or `evaluation` when a condition is given), condition, configuration version (answer prompt and both judge prompts, models and parameters of the `answer` and `judge` routes, package limit 10 and 1 grounding retry), steps `retrieve`, `check_evidence`, `generate`, `verify` (and `regenerate`, `verify_again` on a retry), model calls across the answer and both judges, and the termination reason (abstention reason, or `partial_grounding`). The decision trace moves from `chat_messages.trace` to `decision_traces`; the query plan keeps its term count, not the terms. A redacted answer's trace is redacted too. `GET /chat/messages/{id}` returns the run with the message. Evaluation case results link to the answer run they scored. |
| `de0bf35` | **Rename, delete and regenerate** (REQ-4.9-01, REQ-4.9-13). `PATCH /chat/sessions/{id}` renames. `DELETE /chat/sessions/{id}` creates a deletion request (scope `chat_session`, migration 0021) and in one transaction removes the conversation's messages, citations, answer runs, decision traces, the feedback on its answers and the stored replies; residue is counted and the request is `completed` with `verified_at` only when it is 0; audited as `chat_session.deleted`. `POST /chat/messages/{id}/regenerate` answers the preceding question again under the same condition and streams it like a new question; the new answer has `regenerated_from` and a `regenerate` run, the question is not repeated and the earlier answer stays. All three take `Idempotency-Key` and return 404 for another user's IDs. |
| `d0c9312` | **Chat screen.** The open conversation shows its name with Rename (inline field) and Delete (confirmation dialog saying what is removed and that it can't be undone). The latest answer has Regenerate; the new answer streams in below the earlier one and is labelled "Regenerated answer". |

## Done-when (§7) and verification

| Criterion | Result |
|---|---|
| TC-4.9-01: create, rename and delete a conversation; streamed events in order | `test_a_conversation_is_created_renamed_and_deleted_with_nothing_left`: `run.started` first, every `run.status` before the first `answer.delta`, `answer.completed` last; rename returns the new title, an empty or missing title is 422; after delete the conversation, its messages and its answer are 404 and a second delete is 404 |
| TC-4.9-07: a regenerated answer is produced; its trace has IDs and reason codes only, no canary | `test_an_answer_is_regenerated_as_a_new_answer_without_repeating_the_question`: a canary (`CANARY-7f3a9c`) is planted in the evidence; the new answer has `regenerated_from`, a `regenerate` run under the same configuration version and the same condition; the thread is question, answer, regenerated answer; the canary is in neither trace. Regenerating a question (not an answer) is 404 |
| TC-QUAL-05: every stored answer records its configuration version | `test_each_answer_records_its_run_and_configuration_version`: the run's configuration version resolves in `config_versions` to the three prompt versions and both models; two identical runs share it; steps, 1 model call and the limits recorded; the message keeps no copy of the trace; the canary is not in `decision_traces` |
| Deleting a session leaves no messages or traces | Owner-level count after delete: 0 sessions, messages, citations, runs, decision traces and feedback events; the deletion request is `completed`, verified, residue 0, 2 messages reported; one audit row |
| The isolation suite covers the new routes | The route sweep is generated from OpenAPI, so PATCH and DELETE `/chat/sessions/{id}` and POST `/chat/messages/{id}/regenerate` are each 404 for another user's IDs; the other user's conversation keeps its title and message afterwards. `agent_runs` and `decision_traces` are in the empty-for-another-tenant table list |
| Extraction and suggestion runs | `test_memory`: an extraction writes a `memory_extraction` run (`system`, `succeeded`, steps `extract` and `persist`) linked to its `extraction_runs` row and configuration version. `test_suggestions`: a scheduled pass and Suggest now write `suggestion` runs (`system`/`nothing_due` and `user`/`shown`), the delivered suggestion links to its run, and the trace counts needs by rule |
| Tests | Backend: **203** unit (8 new for configuration versions, trace checking and usage counting), **275** integration; web: lint, type check, **66** unit (3 new); Playwright chat, memory and keyboard specs **7 passed** with axe; eval: **22** unit, **4** integration (the `run_id` link: 120 case results linked to 1 answer run each) |

## Decisions and differences from the plan

- **The SDS table names are kept: `agent_runs` and `decision_traces`** (the plan said "a `runs` table"); `runs` would also collide with the evaluation `eval_runs` vocabulary.
- **Regenerate is offered on the latest answer only.** The API accepts any answer of the user's, but regenerating an older one would put a new answer out of order in the thread.
- **A deleted conversation goes through the deletion process synchronously.** Everything is in PostgreSQL, so one transaction removes it and verifies residue; no worker task or tombstone is needed. The application role may now delete feedback events, used only for the answers of a deleted conversation.
- **The trace keeps the query plan's term count, not its terms**, since the terms are words of the question.
- **`eval_case_results.run_id` is `ON DELETE SET NULL`**, so deleting a synthetic user's conversation never fails on an evaluation link.

## Still open

- ~~A flaky evaluation determinism check~~ **fixed after MC3** by `fix(retrieval): complete a tie group at the cutoff before cutting semantic hits`. `test_dev01_replays_deterministically_and_runs_are_recorded` had failed once (E06 MRR 0.4708 on one replay, 0.4167 on the other). The cause: identical chunks tied at the 20th place, and the vector index kept a part of the group chosen by the generated IDs. MC3 itself changed no retrieval code.

- MC5 adds per-stage suggestion records on top of these runs; MC6 reads run latency and model calls for its dashboards.
