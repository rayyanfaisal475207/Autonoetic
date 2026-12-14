# Evidence — MVP2 4 Google Drive (`drive.file` + Picker)

| Field | Value |
|---|---|
| Epic | MVP2 4 — Google Drive (mvp2/README.md §8) |
| Lane | P — Platform / backend (screens: lane E) |
| Status | **Staging proof with real Google done** (2026-12-13/14, checklist steps 1–6; three findings fixed, one recorded). Open: step 7 (revoke or 7-day expiry, done together with the Gmail expiry check after 2026-12-20 09:49 UTC) and step 8 (the three disconnect choices against real Google, after that check) |
| Recorded | 2026-12-14 |
| Checklist | [google-drive-checklist.md](../connectors/google-drive-checklist.md) |

The backend, screens, mock fixture tests and contract suite were delivered on 2026-12-08 (mvp2/README.md §16, MVP2 4). This file records the proof against real Google, following the [Calendar proof](mvp1-7.md#staging-proof-real-google-2026-11-29).

## Setup

- **Cloud projects.** The product's dev project (`autonoetic-dev`: Testing, External) holds the product's web client, the Drive, Gmail and Picker APIs, and the Picker API key (website restrictions `http://localhost:3000/*` and `https://docs.google.com/*`, API restriction Google Picker API only). The seeding tool (A27) has its own project, `autonoetic-seeding` (Testing, External, its own Desktop client); see finding 1 for why.
- **Accounts.** Two synthetic test accounts, both test users in both projects, called *account A* and *account B* here (their addresses are not recorded). **Deviation:** account B also hosts the team's DVC remote (`Autonoetic-DVC`, Google Drive for Desktop). Nothing was seeded into account B; only DEV-01 was seeded, into account A. Account B was used once, by hand, to share and unshare one new file (step 6); its DVC folder was not opened, and it still held its 2,056 objects afterwards.
- **Stack.** The local Compose `memory` profile as its own project, `autonoetic-z6`, with its own volumes, so the local stack holding the Calendar expiry check was not touched. Stub models and the hash embedder (`AUTONOETIC_LLM_ROUTES={}`, `AUTONOETIC_EMBEDDER=hash`): no model calls. Built from this branch, with the fixes below rebuilt in as they were made.
- **Data.** DEV-01's 14 Drive files uploaded to account A's My Drive by the seeding tool (`seed`), then its Drive timeline replayed with `advance` in stages (edits, trash, trash and restore). The 10 files of DEV-01's `drive/picker.json` were picked; the 4 others never.

## Staging proof (real Google, 2026-12-13/14)

| Step | Result |
|---|---|
| 1 Console | Drive and Picker APIs enabled, Picker key created as above, the project number set as the Picker's app ID (`AUTONOETIC_GOOGLE_CLOUD_PROJECT_NUMBER`). **Scope classification (2026-12-14):** the Data access page first listed no scope at all (Testing mode accepts undeclared scopes, so the proof ran). Declared then: `drive.file` and `calendar.calendarlist.readonly` **non-sensitive**, `calendar.events.readonly` **sensitive**, `gmail.readonly` **restricted**. This contradicts the Calendar proof's reading ("neither scope as sensitive", [mvp1-7.md](mvp1-7.md#staging-proof-real-google-2026-11-29)), most likely because the scopes weren't declared then either. Only Google's verification for publishing beyond Testing depends on it. |
| 2 Data | 14 files: 4 Google Docs, 1 Google Sheet, 3 PDFs, 3 DOCX among the picked; CV draft, Family trip plan, Personal budget and Scholarship application.docx never picked. **Not reproducible here:** a Doc whose export is over 10 MB (the uploaded copy is small), as `seeding plan` reported beforehand. |
| 3 Connect | Calendar connected first (account A; consent listed only the two Calendar permissions). **Allow Drive access** asked only for `drive.file`; stored scopes became exactly the Calendar pair + `drive.file`. `reauth_by` moved from 2026-12-20 08:22:06 to 08:25:33 UTC: the app counts the incremental consent as a new 7-day start. Whether Google does too is checked at the expiry (step 7). |
| 4 Pick | First two attempts failed (findings 2 and 3). After the fixes: Google's Picker under the app's CSP, 9 files picked as Normal and FYP handbook.pdf as Authoritative. All 10: `fetched`, one parsed and searchable version each. Docs exported as text and the Sheet as CSV (checksum `sha256:` of the export); PDFs and DOCX downloaded (Drive's `md5:`). **Unpicked files:** their real Drive IDs (from the seeding state) are in no `drive_files` or `source_items` row and no log line. The app's logs hold no Google URLs at all (privacy policy, MVP1 7), so a per-ID request log doesn't exist; the request-level guarantee rests on the code path (only IDs the Picker returned, plus `changes.list`, which under `drive.file` lists only files the app can access) and the console metrics below. |
| 5 Changes | Replayed edits of Quality engineering project plan, StudySync sprint board and Midterm demo checklist: **one new `document_version` each** (2 versions), one change per edited file in the incremental job. **Invisible change:** Quality engineering project plan's Drive `version` moved 11 → 12 with no edit, and no version was made; Midterm demo checklist was also opened without typing and got only its edit's version. **Rename** (Assignment 2 brief.pdf → "(final)") recorded, Drive `version` 4 → 6, no new version. **Trash:** FYP group contract.docx → `trashed`, source item `deleted_at_provider`, shown "In Drive's trash", not used. **Trash then restore with a poll between** (the Sheet, by hand): "In Drive's trash", then active again with its one version (same checksum, no duplicate). StudySync architecture.docx was trashed and restored between two polls, so the app saw only the net result (no change). |
| 6 Unshare | Account B uploaded a new text file to its My Drive root and shared it with account A as Viewer; picked in the app (Shared with me) → fetched, 1 version. Account B removed access; at the next sync **`changes.list` reported it as removed** (1 seen, 1 deleted, no error), so it became `deleted_at_provider`, shown "Gone from Drive: deleted or no longer shared with you". **Not `permission_lost`:** Google signals lost access as a `removed` change, not a 403 or 404, so the app never asked for the file. The screen wording covers both; recorded, not changed. |
| Console metrics | Drive API, product project, 30 days to 2026-12-14: `DriveAbout.Get` 1, `DriveChanges.GetStartPageToken` 51, `DriveChanges.List` 432, `DriveFiles.Create` 28, `DriveFiles.Export` 64, `DriveFiles.Get` 107; **0% errors** on every method; p50 0.1 s, p95 0.52 s, p99 0.94 s. `Create` is the seeding tool's: 14 from the first seed while its client was in this project (finding 1); the other 14 are not explained by this view (the re-upload ran in the seeding project). The console gives counts per method only, not file IDs. |
| Overnight | 2026-12-13 15:02–16:04 UTC: 11 Drive reconciliations failed with `transport_error` (the machine could not reach Google); every later reconciliation succeeded. |

**Findings:**

1. **Merged grants (fixed).** The seeding tool's Desktop client was first created in the product's project. Google merges a user's grants across every client of one project, and the product asks with `include_granted_scopes=true`, so after seeding, the product's Calendar connection stored **`gmail.modify` and `drive.file`** that the user never granted it, and Drive showed "Allowed" unasked. Worse for this proof, `drive.file` is per project: every seeded file counted as "created by this app", so the product's token could read the 4 unpicked files too. Fixed: the seeding tool now has its own project; the grant was revoked in account A, the 14 files deleted and uploaded again by the new project, and Google reconnected (consent then listed only Calendar). The seeding tool now refuses a client whose ID starts with the product client's project number (`seeding.py`, test `same_project` in `tests/test_seeding.py`); its README says to use a separate project.
2. **Picker key rejected (fixed).** Google's Picker frame showed "The API developer key is invalid" although the key, its restrictions and its project were right. The web app sent `Referrer-Policy: same-origin`, so the cross-site Picker frame carried no referrer and Google could not match the key's website restrictions. Now `strict-origin-when-cross-origin`: other sites get the origin only, never a path or query (`apps/web/src/lib/security-headers.ts`, pinned in its test).
3. **Picker file list cut off (fixed).** The Picker library inserts one `<style>` element for its dialog; `style-src` blocked it, so the dialog's frame kept the browser's default 150 px height and showed only its header. That stylesheet is now allowed by its SHA-256 hash; `'unsafe-inline'` stays out (test unchanged on that point). If Google changes it, the Picker shrinks again and the console prints the new hash. Google Identity Services' own inline style (`client:440`) stays blocked: it styles a prompt the app doesn't use. The other console messages ("unload is not allowed", passive listeners, COOP `window.closed`) come from Google's frames and change nothing.
4. **Unshare shape (recorded).** See step 6: a `removed` change, not `permission_lost`.

**Configuration:** Compose now passes `AUTONOETIC_GOOGLE_PICKER_API_KEY`, `AUTONOETIC_GOOGLE_CLOUD_PROJECT_NUMBER` (and the Gmail window) to the API and worker, and `.env.example` lists them. Before, the values in `.env` never reached the containers.

## Verification

| Check | Result |
|---|---|
| `apps/web`: `vitest run src/lib/security-headers.test.ts` | 6 passed |
| `tools/world-generator`: `pytest tests/test_seeding.py` | 15 passed (with the new `same_project` refusal) |
| ruff, format check, mypy on the changed Python | Clean |
| `docker compose config` with the new variables | Valid; values reach `api` and `worker` |

## Still open

- **Step 7, reauthorization:** with the Gmail 7-day expiry check after 2026-12-20 09:49 UTC (Drive and Calendar share the token, so they should move to `reauth_required` together).
- **Step 8, disconnect × 3 against real Google:** after the expiry check, so the grant under test isn't reset first.
- **The 10 MB export limit** against real Google: needs a Doc over 10 MB, which the seeding tool doesn't produce.
- **The 14 unexplained `DriveFiles.Create` calls** in the product project's metrics.
