# Evidence — MVP1 5 Temporal mutation and deletion (deletion half)

| Field | Value |
|---|---|
| Epic | MVP1 5 — Temporal mutation and deletion (mvp1/README.md §7) |
| Lane | P — Platform / backend |
| Status | **Deletion done.** Correction, supersession and conflict resolution wait for MVP1 4, because they act on facts that extraction creates. |
| Recorded | 2026-11-25 |
| Final commit verified | `5f916a9` |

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
| Correction history preserved | **Not yet:** it needs MVP1 4's facts |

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

## Still open

- **After MVP1 4:**
  - user correction → `user_confirmed` fact version, with history kept;
  - supersession of facts that disappear from a new document version;
  - the MVP 1 conflict subset;
  - the planned `feat(memory)` commits.
- **MVP1 6:** retrieval must call `chunk_eligible` (or the full eligibility rule) on every candidate, and a cache, if one is added, must gain a deletion task.
