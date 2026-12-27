# Provider-verification checklist — Google Tasks (`tasks.readonly`, selected lists, MVP3 M3-02)

Filled in from Google's public documentation on the verification date, alongside the connector code (mvp3/WORK_PLAN.md, M3-02). **The Cloud console rows and the staging proof are not done yet.** They need the team's Google Cloud dev/staging project with the Tasks API enabled and a synthetic test account (mvp2/README.md §2.3), as Z6 did for Gmail and Drive. Never a personal Google account, in any environment (D-08). Re-verify before staging and before the pilot.

Quota numbers, intervals and the cursor overlap below go into versioned connector configuration (`GoogleTasksConfig`, `TasksRuntime`), not code. They are provisional until the staging proof and frozen at MVP 5.

| Field | Verified value | Source (doc URL or console screen) |
|---|---|---|
| Verification date (UTC) | 2026-12-27 (documentation). Console and staging proof: **open** | — |
| Verified by | M3-02 session (documentation pass). Console check and staging proof: to be assigned (Z6 route) | — |
| Application mode | **Testing** (External user type), the same OAuth client and consent screen as Calendar, Drive and Gmail, with registered synthetic test users only (`AUTONOETIC_GOOGLE_OAUTH_MODE=testing`; D-10). The test-user and lifetime user caps are the Gmail checklist's. | [gmail-checklist.md](gmail-checklist.md) |
| Requested scopes | `https://www.googleapis.com/auth/tasks.readonly` only ("View your tasks"), added to the existing Google connection by **incremental authorization**, as Gmail and Drive are (`POST /connections/google_tasks/start`). The callback refuses a grant without it (granular consent). `tasks.readonly` is accepted by both methods the connector calls: `tasklists.list` and `tasks.list`. | https://developers.google.com/identity/protocols/oauth2/scopes#tasks; https://developers.google.com/workspace/tasks/reference/rest/v1/tasks/list |
| Scope classification | **Not stated** on Google's scope page. To record from the Cloud console's Data access page in the staging proof. | Cloud console → Data access (open) |
| Least-privilege alternative considered | `https://www.googleapis.com/auth/tasks` is full access ("Create, edit, organize, and delete all your tasks"), not needed before MVP 4's safe actions. No narrower scope exists. List restriction is not a scope Google offers: it is **enforced by the connector** (one source per selected list; only that list's `tasks.list` is called) and asserted against the mock's request log in CI. **Decision: `tasks.readonly`.** | as above |
| Consent and verification | As for the other Google scopes on the Testing route: no verification while the app is in Testing with registered synthetic users. | [gmail-checklist.md](gmail-checklist.md) |
| Token lifecycle | Same Google token as Calendar, Drive and Gmail (one grant, one token). Testing mode: refresh tokens expire 7 days after consent. **Open:** whether adding `tasks.readonly` by incremental consent restarts the 7-day clock (the Gmail question). | [google-calendar-expiry-check.md](google-calendar-expiry-check.md) |
| Reauthorization behaviour | `invalid_grant` → every selected list moves to `reauth_required` without data loss; the per-list cursors and tasks stay. The SDK path is the one the contract suite checks (`test_contract_invalid_grant_requires_reauth_without_data_loss[tasks]`). | `tests/integration/test_connector_contract.py` |
| Synchronization | **Lists:** `tasklists.list` (`maxResults` 100 here; Google's default and maximum are 1000), stored as candidates on consent and re-listed by the hourly reconciliation; nothing is preselected (REQ-4.2-02). **Initial (per selected list):** `tasks.list` with `showCompleted=true`, `showHidden=true` (Google: hidden tasks are completed tasks cleared from the list, and `showHidden` "must also be True to show tasks completed in first party clients"), `showDeleted=true`, `maxResults=100` (Google's maximum; default 20), following `nextPageToken`. **Incremental:** the same call with `updatedMin` = cursor − 5 min overlap (PROPOSED; whether `updatedMin` is inclusive is not stated, so the overlap covers both, and a redelivered task with the same etag changes nothing). The cursor is the newest `updated` seen (an empty list: the epoch). **Due:** Google records "only date information"; the time portion is discarded, so `due` is kept as a `date` with precision `date`, never a time (REQ-4.6-02). **Deletion:** `deleted=true` → the canonical task is `cancelled` and its item `deleted_at_provider` (REQ-4.6-03); a task missing from a complete full listing is cancelled the same way. **Cursor invalid:** Google documents no error for an `updatedMin` that is too old, nor any change-retention window. The connector treats **400 and 410** on an incremental call as the cursor-invalid class (SRS Table 15): one full listing replaces it, without duplicates. The staging proof records what Google actually returns. | https://developers.google.com/workspace/tasks/reference/rest/v1/tasks/list; https://developers.google.com/workspace/tasks/reference/rest/v1/tasks; https://developers.google.com/workspace/tasks/reference/rest/v1/tasklists/list |
| Minimization window | **Selected lists only.** The whole list is read (no historical window: Google caps a list at 20,000 non-hidden tasks). Fields kept: `id`, `title`, `notes`, `status`, `due`, `completed`, `updated`, `parent`, `position`, `hidden`, `deleted`, and the etag as the item version. Dropped: `links`, `webViewLink`, `selfLink`, `assignmentInfo`, `deadline`. Assigned tasks (`showAssigned`, default false) are not requested. A title longer than the contract's 200 characters is cut (Google allows 1,024); notes are kept up to Google's 8,192 and shortened to 300 in the `Task` contract. A deleted task carries no content. | as above |
| Push or poll | **Poll**: every 15 minutes, plus an hourly reconciliation that re-lists each selected list whole and its task lists. Google Tasks has no push notifications. | — |
| Webhook security | Not applicable (no push). | — |
| Limits | "The Tasks API has a courtesy limit of 50,000 queries per day" (per project). No per-user per-minute limit is stated for the REST API. A 15-minute poll costs one call per selected list (more only past 100 changes); reconciliation adds one listing per list and one `tasklists.list` an hour. | https://developers.google.com/workspace/tasks/limits |
| Retry policy | 429, 403 with `rateLimitExceeded`, `userRateLimitExceeded` or `quotaExceeded`, 5xx and timeouts are retryable (`classify_tasks`): ≤ 5 attempts, `Retry-After` honoured. 401 → one refresh. 403 otherwise → permission lost, the source is blocked, no retry. 404 → the list is gone. 400 or 410 on an incremental call → cursor invalid, one full resync. A malformed task (no ID, a completion without its time) is skipped and reported, not retried. | `connectors/google_tasks/connector.py` |
| Data policy | Synthetic accounts only (`AUTONOETIC_ALLOW_REAL_DATA=false`); no dogfooding (D-08). Task text (title, notes, status, due) is versioned and chunked so it is searchable and citable, but **not sent to extraction**: a task is already a structured record. Each list is a source with per-purpose permissions (chat, suggestions, planning on by default; actions and research export off; REQ-4.2-03, -04). | `tasks/sink.py`, `task_eligible()` |
| Failure fallback | The mock Tasks v1 (`tools/mock-providers`, `tasks.py`) serves the smoke and world fixtures with every filter above, the 100-per-page cap, `invalidate_cursors` (400 by default, or 410) and the shared faults. | `tools/mock-providers/README.md` |
| Evidence | Against the mock, 2026-12-27: TC-4.6-01 and the rest of `tests/integration/test_tasks.py` (selected lists only, per-list cursor, date-only due, deletion → cancelled with `source_item.deleted`, the invalid-cursor resync for 400 and 410, reconciliation, permissions per purpose, RLS, deletion with no residue, disconnect × 3, behaviour activity); the shared contract suite's `tasks` profile; the provider-verified milestone end to end (`test_goals.py`, TC-4.13-01); the five non-held-out worlds through the mock (`test_google_e2e.py`). Staging proof: **open**. | test files named |

Not stated on Google's pages, **to check in the staging proof**:

- whether `updatedMin` is inclusive, and whether a deleted task's `updated` moves to its deletion time (the incremental read depends on it; the hourly reconciliation catches a miss either way);
- what `tasks.list` returns for a very old `updatedMin` (400, 410, or simply the changes), and whether Google keeps deleted tasks for a limited time;
- whether clearing completed tasks in Google's apps changes their `updated` (so a poll sees `hidden=true`);
- the scope's classification on the Data access page;
- whether the incremental consent restarts the 7-day Testing-mode clock.

## Staging proof (listed for the provider proofs, as Z6; not run yet)

1. In the dev/staging Cloud project, enable the **Google Tasks API**, add `tasks.readonly` to the Testing-mode consent screen, and record its classification from the Data access page in the table. Confirm the synthetic accounts are listed as test users.
2. In synthetic account A's Google Tasks, create two lists: "Thesis" and "Errands". In "Thesis" add an open task with notes and a due date, a subtask, a task completed before connecting, and one completed then cleared (hidden). Put one task in "Errands".
3. On the existing Google connection, choose **Connect Google Tasks** under Connections. Check:
   - the card shows the consent text before Google's consent screen;
   - Google asks only for `tasks.readonly` (Calendar, Drive and Gmail stay granted);
   - both lists appear and neither is selected.
4. Select "Thesis" only and save. Check:
   - the first sync completes and shows the open and done counts;
   - no request reads "Errands" (app request log);
   - `GET /api/v1/tasks` gives the due date as a date (`due_precision: date`), with no time;
   - the list's per-purpose permissions show chat, suggestions and planning allowed.
5. In Google Tasks: complete the open task, change the subtask's due date, delete the completed task, and add a new task. After the next poll (≤ 15 minutes) or **Sync now**, check each change is a new task version, the deleted task is cancelled and out of planning, and the new task is there. Record whether the deletion arrived through `updatedMin` or only at the hourly reconciliation.
6. Link the open task to a goal milestone first (`PUT /tasks/{id}/link`), then complete it in Google Tasks: after the sync, the milestone is done by `provider_verified`, with no question asked (TC-4.13-01).
7. Cursor: leave the list untouched for as long as the proof allows (at least a day), then sync and record Google's answer to the old `updatedMin`. If Google refuses it, confirm one full resync and no duplicate tasks.
8. Disconnect Google Tasks three times, once with each choice: Stop Collection (tasks still listed), Stop and Exclude (tasks kept, not used), Stop and Delete (no residue). Google Calendar, Drive and Gmail keep working.
9. Record the run in `mvp3/evidence/`: date, account alias (never the address), screenshots of the scope list and the results.

## Decision

- [ ] Scopes approved (least privilege): `tasks.readonly`, Testing route (D-10)
- [ ] Connector configuration updated with the verified values (commit: ______)
- [x] Contract suite green against the mock provider for every fault scenario (2026-12-27)
- [ ] Staging proof recorded with a synthetic test account
- [x] Disconnect × 3 choices and deletion verified against the mock (2026-12-27); on staging: open
