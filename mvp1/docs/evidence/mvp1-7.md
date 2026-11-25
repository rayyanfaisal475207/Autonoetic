# Evidence — MVP1 7 Google Calendar read

| Field | Value |
|---|---|
| Epic | MVP1 7 — Google Calendar read (mvp1/README.md §7) |
| Lane | P — Platform / backend (screens: lane E) |
| Status | **Backend done.** Open: the status screens (wait for MVP1 0) and the staging proof (needs the team's Google Cloud project and a synthetic test account) |
| Recorded | 2026-11-25 |
| Final commit verified | `2bcf6fa` |

## What was delivered

| Commit | Module |
|---|---|
| `d0ba0a6` | Provider checklist (`docs/connectors/google-calendar-checklist.md`), verified against Google's documentation. Narrow read scopes `calendar.calendarlist.readonly` + `calendar.events.readonly`. Cancelled exceptions of recurring events stay as records. Settings: OAuth mode, minimization window, callback return URL. The mock honours `timeMin`, refuses it with a sync token, and can grant fewer scopes than requested. |
| `305adc6` | Migration `0008_calendar`: `calendar_candidates`, `calendar_events`, `identity_observations`, `sync_schedule`, `calendar_event_eligible`, `claim_due_syncs` (SECURITY DEFINER, sync role only), and `connected_accounts.reauth_by`. Event normalization (instants, all-day dates, time zones, HTML-free descriptions). The canonical sink, which turns descriptions into chunk versions. |
| `b391dda` | Sync service (poll, reconcile, revoke) and scheduler (atomic claims, requests through the outbox). Worker consumer `calendar_connector`. `scheduler` Compose service and shared Google settings. |
| `15b1df3` | `/connections` API: start, callback, reauthorize, calendar selection, manual sync, disconnect and status; plus `GET /calendar/events`. |
| `2bcf6fa` | 20 calendar integration scenarios; the isolation suite covers the new tables and `{account_id}` routes. |

## Done-when (plan) → evidence

| Criterion | Evidence |
|---|---|
| Fixture test: initial sync | Two of three calendars selected → 6 events. Recurring master with its RRULE, moved exception with master ID and original start, all-day event as dates. Status `up_to_date` with event counts and the next sync time. |
| Fixture test: incremental update | Moved time and edited description after a 15-minute poll. The new description version is current and the old chunk is ineligible. Jobs are `initial` then `incremental`. |
| Fixture test: cancelled recurring instance | Stored as a `cancelled` exception (master `lecture-ml`, original start 2026-01-26 04:00 UTC). It stays eligible as information, the series is untouched, and `/calendar/events` lists it next to the series. A cancelled one-off event → `deleted_at_provider`, ineligible, its chunks too. |
| Fixture test: 410 resync | One full resync (`cursor_invalid`), same event IDs, no duplicate items |
| Fixture test: DST boundary | 01:30 EST → 03:30 EDT on 2026-03-08 is stored as 06:30–07:30 UTC (one hour). A New York weekly series keeps its zone and RRULE. The first occurrence after the change has its original start at 13:00 UTC (EDT), not 14:00. |
| Fixture test: deleted calendar (404 → `permission_lost`) | Status `error / permission_lost`, events ineligible, no further polls |
| An unselected calendar is never used | Listing at connect makes no event requests. The unselected calendar gets **0 requests** in tests and in Docker. A calendar deselected later stops being polled. |
| Staging proof with a synthetic test account | **Not done.** Runbook in the checklist. Needs the dev/staging Cloud project, OAuth Testing mode and test users (§2 blockers). |

Also covered:
- **Connect and scopes:** Testing-mode `reauth_by` = +7 days. A grant missing a scope is refused (403 `precondition_failed`).
- **Raw observations:** attendees are stored as given, and two "Ali Khan" observations with different emails stay separate. `hangoutLink` is dropped.
- **Search:** descriptions are keyword-searchable and projected to Chroma.
- **Window:** events older than the 90-day window are not stored.
- **Schedule:** polls run every 15 minutes, claims are never handed out twice, and reconciliation runs hourly. Reconciliation catches an event removed upstream without a change notice.
- **Reauthorization:** Testing-mode expiry → `reauth_required`; manual sync is refused (409) and polling stops. Reconnecting the same Google account resumes with no duplicates.
- **Manual refresh** works.
- **Disconnect:**
  - `stop_collection` revokes at the provider and deletes the token row, and the retained data stays usable;
  - `stop_and_exclude` blocks the data;
  - `stop_and_delete` → 422 (MVP4 6).
- **Retries:** rate-limit 403s are retried.
- **Isolation:** another tenant can't see or change the connection, and the worker refuses another user's source.

## Verification

| Check | Result |
|---|---|
| Backend unit tests | 90 passed |
| Integration tests (`postgres:16-alpine` + `chromadb/chroma:1.5.9` + mock provider) | **162 passed**: 20 calendar tests, plus isolation, connector contract, pipeline, deletion and the rest |
| Mock-provider tests | 12 passed |
| ruff, format check, mypy `--strict` (backend and mock) | Clean |
| GitHub CI on `2bcf6fa` | `mvp1-ci` pass: python, isolation (with Chroma and the mock provider), contract-drift, docker-build, secret-scan (run 45608899851). `commit-policy` success (run 45608899615). |
| Docker `memory` profile with the mock provider on the host | Connect flow over HTTP (consent redirect → callback): scopes are the narrow pair, `reauth_by` +7 days, 3 calendars listed. Selected 2: both synced, the third had 0 requests. With the real clock, the 90-day window kept only the two recurring series from the January fixture, as designed. A future event added at the provider arrived after a manual refresh, with its description chunk (embedded) and raw attendee observations. With the schedule moved into the past, the `scheduler` service claimed two reconciliations within 30 s and moved the next poll to +15 min and the next reconciliation to +1 h. Disconnect: 1 revocation call at the provider, token row deleted, retained events still listed. No worker errors. |

## Decisions and differences from the plan

- **Narrow scopes instead of `calendar.readonly`.** Google's method pages show that `calendarList.list` accepts `calendar.calendarlist.readonly` and `events.list` accepts `calendar.events.readonly`. The callback also accepts `calendar.readonly` if a grant ever carries it. Staging must confirm that subscribed calendars are readable with the narrow pair.
- **Disconnect default = Stop collection.** The README asked for "the D-09 default" (D-09 is the retention decision). In MVP 1, disconnect stops collection, revokes the grant and keeps the data usable. This matches the plan's source-disconnection rule: `disconnected` + `usable` stays eligible. `stop_and_exclude` is available. `stop_and_delete` needs source-scope deletion and the full three-choice screen (MVP4 6). Until then, documents can be deleted individually.
- **Selection is the full list.** `PUT /connections/{id}/calendars` takes every calendar to keep. One left out stops being collected; its data is kept.
- **Calendar list refresh happens at connect and reconnect.** The API lists calendars only with the fresh token of a completed authorization, because it can never read stored tokens. A periodic re-list in the worker can be added if users ask for it.
- **The minimization window applies on both sides:** Google's `timeMin` on the full listing, and the sink for incremental changes, because Google forbids `timeMin` with a sync token. Recurring series are always kept. **90 days is provisional.**
- **Occurrences aren't expanded.** Masters keep their RRULE and exceptions keep their original start. `/calendar/events` returns the series plus exceptions for a range. Expanding occurrences for questions like "when is my next lecture" belongs to MVP1 6's structured retriever.
- **A reconciliation that fails** (for example on an expired grant) leaves the full listing owed, so the first sync after reconnecting is a full listing.
- **Scheduling uses one table plus one definer function,** not Celery beat. The claim and the outbox request happen in one transaction, and `FOR UPDATE SKIP LOCKED` means two schedulers never claim the same run. The function returns IDs only and runs only for the sync role.
- **Calendar sources default to `personal` sensitivity** and `system_of_record` authority (event times). The plan's "informal" authority for description text isn't modelled on chunks yet; MVP1 4 and 6 can use `item_kind = calendar_event` to tell the two apart.
- **Callback host.** The session cookie must reach the callback, so the registered redirect URI has to use the same host as the web app. Mixing `localhost` and `127.0.0.1` breaks it, as seen in the Docker check.

## Still open

- **Lane E (after MVP1 0):** connection and sync-status screens, using `GET /connections`, which already returns the state, last success, next sync and the reconnect deadline.
- **Staging proof:** steps 1–10 in the checklist, run by the team with a synthetic Google test account. Record the scope classifications and the real error shapes for a deleted calendar and an expired Testing token.
- **Later epics:**
  - MVP 2: push channels;
  - MVP4 6: the stop-and-delete disconnect and source-scope deletion;
  - MVP1 6: occurrence expansion.
