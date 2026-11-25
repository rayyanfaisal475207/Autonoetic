# Evidence — MVP1 5 Temporal mutation and deletion

| Field | Value |
|---|---|
| Epic | MVP1 5 — Temporal mutation and deletion (mvp1/README.md §7) |
| Lane | P — Platform / backend |
| Status | **Done.** Deletion (2026-11-25), then corrections, supersession on document replacement, the MVP 1 conflict subset and the retrieval-eligibility entry point (2026-11-26, after MVP1 4). |
| Recorded | 2026-11-25; second half 2026-11-26 |
| Final commit verified | `4a49546` (deletion half: `5f916a9`) |

## What was delivered

| Commit | Module |
|---|---|
| `1c89aa3` | Migration `0007_deletion`: `deletion_requests` (one per user action; `completed` only with `verified_at`, enforced by a CHECK) and `deletion_tasks` (one per store), both under RLS. `chunk_eligible(chunk, purpose, include_history)` and `document_version_is_current`, the MVP 1 retrieval-eligibility rule for chunks: an active item, its newest version unless history is asked for, searchable, and `source_eligible` for the purpose. The application role may now delete content rows. |
| `510cb17` | Deletion service. **Request:** in one transaction it marks the item `deleted`, writes content-hash and provider-item tombstones, creates the request and its tasks, and writes an audit row and the `deletion.requested` outbox event. Repeating it returns the same request. **Coordinator** (an outbox consumer): it deletes Chroma vectors, then object files, then PostgreSQL rows (embedding refs, chunks, versions, artifacts, item). It then verifies residue in every store and marks the request `completed`, or `partially_failed` and raises so the event is retried. Deletion targets are saved in the request report, so a retry still finds them after the PostgreSQL rows are gone. The parser, projector, reconciliation and duplicate check skip deleted items. |
| `5260505` | `DELETE /api/v1/documents/{id}` → 202 with the deletion request ID. `GET /api/v1/deletions` and `GET /api/v1/deletions/{id}` return the status, `verified_at`, residue per store and per-store tasks. Document reads return active items only. |
| `5f916a9` | E12 integration tests (8) and isolation-suite coverage of the deletion tables. |

## Done-when (plan) → evidence

| Criterion | Evidence |
|---|---|
| Old versions excluded from current retrieval | `chunk_eligible` is false for v1 chunks after v2 is added, true for them with `include_history`, and true for v2 chunks |
| Deleted content blocked at once | Right after `DELETE`, before any worker runs: `chunk_eligible` is false (even with history), the document and its status return 404, and the document list is empty |
| **E12 = 0 residue in every store** | After the coordinator runs, the request is `completed` with `verified_at` and residue `{postgres: 0, chroma: 0, object: 0}`. The test checks each store again on its own: no chunk IDs in the user's Chroma collection, no object files, and no item, artifact, version, chunk or embedding-ref rows. This holds for multi-version items and for an item deleted before it was parsed. |
| Correction history preserved | Done in the second half (below) |

## Verification

| Check | Result |
|---|---|
| Backend unit tests | 84 passed |
| Integration tests (`postgres:16-alpine` + `chromadb/chroma:1.5.9`) | **138 passed**, including 8 new deletion tests |
| Failure path | Chroma failing on delete → `partially_failed`, the Chroma task `failed`, residue reported. Once Chroma recovers, a retry reaches `completed` with zero residue. |
| Tombstones | Re-uploading the same bytes → 409 `previously_deleted`. With `confirm_reupload` → 201. |
| Isolation | Another user's document → 404 on `DELETE` and stays active. The deletion list and status are tenant-scoped (RLS). The isolation suite covers both new tables and a foreign `request_id`. |
| ruff, format check, mypy `--strict` (`autonoetic`) | Clean |
| Docker `memory` profile | Register, upload a TXT → parsed, 1 chunk, 1 vector. `DELETE` → 202, then `GET` → 404 at once. The coordinator finished in about 0.2 s: request `completed`, tasks chroma 1 / object 1 / postgres 5 removed, all verified. The Chroma collection count (queried directly) is 0, the object file is gone, the PostgreSQL rows are 0, and 2 tombstones exist. Re-upload → 409. |

## Decisions and differences from the plan

- **What remains after a deletion, on purpose:**
  - tombstones, which hold only SHA-256 hashes of the bytes and the provider ID, never content;
  - the audit rows for the request and its completion;
  - the deletion request with its report (IDs and counts only).

  These are needed so the system can show that a deletion happened and can ask before a re-upload.
- **Stores covered now:** PostgreSQL, objects and Chroma. There is no answer or retrieval cache yet, so Redis has nothing to clear until MVP1 6 adds one, and the task list gains a `redis` task then (the store value is already allowed). Neo4j and Langfuse arrive in later MVPs, as does a note on backup retention.
- **Scope `item` only.** The table already allows `source`, `period`, `all_data` and `account`. Those scopes, and source deletion through a connector, come with MVP1 7 and the account screens.
- **Eligibility for chunks only.** The plan's `retrieval_eligibility` also covers facts and events. Their clauses get added to the same rule when MVP1 4 (facts) and MVP1 7 (Calendar) create those tables.
- **Hard delete of content rows.** Versions and chunks are removed, not just hidden, because E12 measures residue. History questions only reach versions of items that still exist.

## Second half: corrections, supersession and conflicts (2026-11-26)

| Commit | Module |
|---|---|
| `af00e8f` | Migration `0010_retrieval_eligibility`. `retrieval_eligible(kind, id, purpose, include_history, as_of)` is the single entry point for retrievers, proactive gates and action preconditions. It dispatches to the chunk, fact-version and calendar-event rules, and any other kind is ineligible (fails closed). `fact_version_eligible` now requires, for current questions, a supporting span in the **newest version** of its document. A version the user created needs product-use consent. |
| `4a49546` | **Transitions** in the world-state service. |
| | **Correction:** the user's value becomes a new `user_confirmed` version with `user_correction` authority. Every other live version is superseded (`USER_CORRECTION`), the note is kept, and the change is audited (`fact.corrected`). Schedule values are parsed as dates; people and organizations resolve to entities. |
| | **Challenge to a correction:** newer evidence of system-of-record rank or higher is stored as `pending_verification` (`CORRECTION_CHALLENGED_BY_AUTHORITY`). The fact becomes `disputed`, the correction stays current, and a clarification joins the confirmation queue. Confirming the clarification makes the new value current and user-confirmed; rejecting it keeps the correction. Weaker evidence is only recorded (`BELOW_USER_CONFIRMED`). |
| | **Missing from a new version:** after a *complete* extraction of version n, facts stated only in versions before n stop being current (`MISSING_FROM_NEW_VERSION`). The fact is re-decided from what is still stated, and a partial or failed extraction retires nothing. |
| | **Forgetting a fact:** every version's content is set to SQL `NULL`, the evidence links go, and a claim-key tombstone makes later documents' copies of the claim `previously_deleted`. |
| | **API:** `GET /memory/facts/{id}` (all versions, `ETag`), `POST /memory/facts/{id}/corrections` (`If-Match` → 412 on a stale write; 409 for a deleted fact), `DELETE /memory/facts/{id}` (204). |

### Done-when (plan) → evidence, second half

| Criterion | Evidence |
|---|---|
| **Correction history preserved** | After a correction the fact's history shows v1 `superseded` (`USER_CORRECTION`, unverified) and v2 `current` (`USER_CORRECTION`, user-confirmed, the note kept). The current list shows only v2. One `fact.corrected` audit row. The correction survives deleting the document it corrected. |
| **Old versions excluded from current retrieval** | Right after a replacement upload, before any worker runs, a fact stated only in v1 is ineligible for current questions and eligible for history (`retrieval_eligible` → `(false, true)`). After v2 is extracted without it, the version is `superseded` (`MISSING_FROM_NEW_VERSION`) and the fact has no current version. Restated facts carry v2 evidence and stay current. |
| Conflict subset | User correction (above); later authoritative evidence reopens rather than overrides, tested both ways (confirm → new user-confirmed current; reject → the correction stays and the challenger is `disputed`); hearsay after a correction is only recorded; authoritative vs informal, newer equal-authority time-sensitive, and stable disputes (MVP1 4 tests) |
| E12 = 0 residue | Unchanged and still green (8 deletion tests plus the memory deletion test) |

### Verification, second half

| Check | Result |
|---|---|
| New integration tests | 8 in `test_temporal.py`; isolation now covers the three fact routes with another user's fact, and B's fact is unchanged afterwards |
| Integration suite | **190 passed** (`postgres:16-alpine` + `chromadb/chroma:1.5.9`) |
| Unit tests | Backend 128, eval 8 |
| ruff, format, mypy `--strict` | Clean; OpenAPI and the web client regenerated, web type check clean |
| GitHub CI | `mvp1-ci` all 6 jobs green on `4a49546` (run 45688844457); `commit-policy` green |

### Decisions, second half

- **Retirement waits for a complete extraction.** A failed or partial run of version n never retires facts. Until a complete run decides, the eligibility rule already hides facts stated only in older versions from current answers.
- **JSONB `None` is SQL `NULL`** everywhere (`none_as_null`), so deleted content leaves no JSON `null` value behind and the append-only trigger can check it.
- **Not built:** undoing a correction within 10 minutes (a new correction does the same), re-evaluating dependents (suggestions and briefs arrive in MVP1 10), and corroboration escalation from repeated weaker evidence.
- **The subject entity of a deleted fact is kept** while anything else refers to it. Only orphaned entities are removed, when their document is deleted.

## Still open

- **MVP1 6:** retrievers must call `retrieval_eligible` on every candidate (chunks and fact versions), and a cache, if one is added, must gain a deletion task.
- **MVP1 8:** the memory screens for history, correction, forgetting and the clarification queue.
- **With a real model (F8):** replay the worlds' corrections and replacements (F10) to measure E10-style current, historical and obsolete-use accuracy.
