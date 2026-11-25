# Evidence — MVP1 2 Text document ingestion

| Field | Value |
|---|---|
| Epic | MVP1 2 — Text document ingestion (mvp1/README.md §7) |
| Lane | P — Platform / backend |
| Status | **Done** |
| Recorded | 2026-11-25 |
| Final commit verified | `8c7d4cc` |
| Design | [ADR 003 — object storage](../adr/003-object-storage.md) (adjustment A12) |

## What was delivered

| Commit | Module |
|---|---|
| `aba4dcb` | Migration `0005_documents`: `source_items`, `artifacts` (`unique(user_id, sha256)`; keys must sit under `users/<id>/`), `document_versions` (version n+1 on Replace; history kept), `tombstones` (hashes only). All RLS tenant-scoped, with same-user foreign keys. |
| `f70ba57` | Type from content (magic bytes and structure), never Content-Type, and it must match the extension. PDF/DOCX/TXT only. Scans and images → `ocr_not_enabled`. Spoofed, executable, binary or macro-enabled → 415. Over 50 MB or 500 pages → 413. Corrupt, encrypted, empty or zip bomb → 422. Safe filenames. |
| `95b4202` | `ObjectStore` interface + atomic filesystem backend. SHA-256 duplicates → 409 with the existing document. Tombstone → 409 `previously_deleted` unless confirmed. Item + artifact + version + `source_item.changed` outbox event + audit in one transaction. Replace adds version n+1. Uploads refused while the uploads source is blocked. Compose `objects` volume. |
| `8c7d4cc` | `POST /documents`, `POST /documents/{id}/versions`, `GET /documents`, `GET /documents/{id}`, `GET /documents/{id}/status`, SSE `GET /documents/{id}/events` (`job.progress`). |

## Done-when (plan) → evidence

The plan's done-when is: type-spoofing, oversize, corrupt, duplicate, replacement and scan tests pass against the robustness files.

| Robustness file | Expected | Result |
|---|---|---|
| Byte-identical re-upload | Duplicate detected; no second ingestion | 409 `duplicate_upload`; still 1 item, 1 artifact, 1 version ✓ |
| Same bytes, two users | Separate artifacts | Two artifacts with two different namespaced keys ✓ |
| Replacement | Version n+1, history kept | Versions [2, 1]; re-uploading v1's bytes → 409; outbox `aggregate_version` 1 → 2 ✓ |
| Previously deleted file | Ask before re-ingesting | 409 `previously_deleted`; with `confirm_reupload` → 201, audited ✓ |
| Image-only scanned PDF | `ocr_not_enabled`, never indexed as empty | 422; nothing stored in the database or object store ✓ |
| PNG / JPEG (even if named `.pdf`) | `ocr_not_enabled` | 422 ✓ |
| Type-spoofed (ZIP named `.pdf`; PDF named `.docx`; EXE named `.txt`; binary `.txt`) | Rejected | 415; nothing stored ✓ |
| Macro-enabled Word document | Rejected | 415 ✓ |
| Corrupt PDF, encrypted PDF, zip bomb, empty file | Visible failure | 422 with a clear `detail`; nothing stored ✓ |
| Over 50 MB; PDF or DOCX over 500 pages | Rejected | 413; nothing stored ✓ |
| Blank (no-text) PDF | Accepted; parsing marks it not searchable | 201, `searchable = false` until MVP1 3 parses it ✓ |

**Other checks:**

- A withdrawn product consent → 403.
- The uploads source being deleted → 409.
- Another user's document → 404 on detail, status, events and replace, and their list is empty.
- The isolation suite now covers `source_items`, `artifacts`, `document_versions`, `tombstones` and `source_permissions`.
- The SSE stream emits `queued`, then ends at its time limit. After the parser marks the version `parsed`, it emits one `parsed` event (pct 100) and closes.

## Verification

| Check | Result |
|---|---|
| Unit tests (inspection against every robustness file, safe filenames, object store) | 68 passed (backend) |
| Integration tests (isolation, foundation, contract, accounts, documents) on `postgres:16-alpine` | **115 passed** |
| Upload acknowledgement latency (Spec §16.2: under 1 s p95) | **p95 = 260 ms** over 20 uploads of a 20-page PDF (local, Windows) |
| ruff, format check, mypy `--strict` | Clean |
| GitHub CI on `8c7d4cc` | `mvp1-ci` pass (run 45483403860), `commit-policy` pass (run 45483403917) |
| Compose stack in Docker | Migrate applied `0005_documents`. Upload → 201 and the object is in the `objects` volume. Duplicate → 409. Scan → 422 `ocr_not_enabled`. Spoof → 415 `unsupported_media_type`. |

## Screens (after MVP1 0)

| Commit | Module |
|---|---|
| `cebd2d9` | **Documents screen.** It covers: upload by drop or picker; live processing over SSE (`/documents/{id}/events`), with list polling as a fallback; plain-language states (ready, no text and OCR in MVP 4, partly readable, unreadable); version history; replace with a new version; duplicate ("Already uploaded as …") and previously-deleted ("Upload again" only on request); delete after a confirmation that says it can't be undone, followed until the server verifies zero residue (MVP1 5). `partially_failed` is never shown as done. |
| `38695a1` | Component and Playwright tests |

| Check | Result |
|---|---|
| Playwright with axe (mocked API) | 11 flows pass across the app. Documents: upload, follow processing over SSE to Ready, delete with confirmation, then "Deleted and verified" with every store ticked. Calendar: return from Google, status, events, save a choice, disconnect dialog. **0 WCAG 2.2 AA violations** on both screens and their dialogs. |
| Real stack in Docker (`memory` profile, mock Google on the host, no API mocks) | **Documents:** upload a TXT → the worker parses it → Ready; the same bytes again → "Already uploaded as …"; version history; delete → "Deleted and verified" (chroma ✓ object ✓ postgres ✓); upload again → "You deleted this file before". **Calendar:** Connect → mock Google consent → callback through `localhost:3000/api` → back on `/calendar?account_id=…`; the recorded consent text is shown; select two calendars → both "Up to date"; the family calendar got **0 requests**; a future event appears in "Next 7 days" with its location and series under "Repeating"; Sync now; Disconnect → 1 revocation at the provider and the user's token row deleted. |
| GitHub CI on `38695a1` | `mvp1-ci` passes, `web` job included (run 45626698906) |

## Decisions and differences from the plan

- **Object storage (A12, ADR 003).** MinIO wasn't adopted: a Docker Hub tag query returned none, and the Python client's last release was November 2025. A filesystem backend behind `ObjectStore` serves MVP 1. **The team needs to choose** an S3-compatible backend before Pilot Readiness.
- **Validation failures are synchronous rejections.** Nothing is stored, and the problem response is the visible status. Failures found later, while parsing (MVP1 3), will appear as `parse_status = failed`.
- **Commits merged.** The plan listed six commits. Replace and the tombstone check share the upload service, so they're one commit, and scan detection lives in the validator, so it shares that commit. The behaviour is the same.
- **Columns added** beyond the plan's tables: `source_items.title`, `artifacts.original_filename`, `document_versions.error_code` and `updated_at`.
- **The SSE stream polls** the database every second (configurable). LISTEN/NOTIFY can replace the polling when the parser worker exists.

## Still open

- **MVP1 3** consumes the `source_item.changed` event: it parses and chunks the document, sets `parse_status` and `searchable`, and handles encoding detection for TXT beyond UTF-8, UTF-16 and cp1252.
- **Orphaned objects** from a failed commit, and verified deletion of objects (E12), belong to MVP1 5.
- **Not done yet:** `Idempotency-Key` on uploads, and the upload UI (MVP1 0 / 8).
