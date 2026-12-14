# Evidence — MVP1 7 Google Calendar read

| Field | Value |
|---|---|
| Epic | MVP1 7 — Google Calendar read (mvp1/README.md §7) |
| Lane | P — Platform / backend (screens: lane E) |
| Status | **Done: backend, screens and the staging proof with real Google** (2026-11-29, checklist steps 1–9; its four findings fixed). Open: the 7-day Testing-mode expiry (steps: [google-calendar-expiry-check.md](../connectors/google-calendar-expiry-check.md)). *2026-12-14:* The 2026-12-07 Calendar grant isn't in the normal stack's database: that database was created on 2026-12-05 11:35 UTC and its append-only audit log has no rows from 2026-12-06 or 2026-12-07, so the reconnect after the 12-07 disk loss was made in a database this stack no longer mounts (cause not established; the MVP1 11 demo loader removes only its own synthetic user, so it is not the cause). The 7-day expiry check moves to the proof stack (autonoetic-z6), together with the Gmail/Drive expiry check after 2026-12-20 14:49 PKT: a deviation from the runbook's stack, same code path. |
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
| Staging proof with a synthetic test account | **Done 2026-11-29**, against real Google (see [Staging proof](#staging-proof-real-google-2026-11-29)). One bug was found and fixed: the callback lost the session on Google's redirect (`7c223e6`, `8ca02c0`). Still to confirm: the 7-day expiry. |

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

## Staging proof (real Google, 2026-11-29)

Run against Google's real OAuth and Calendar endpoints. Setup:
- The team's dev Cloud project (Testing, External) with one synthetic test account, called *test account* here (its address is not recorded).
- The local Compose `memory` stack at `7c223e6`, with stub models.
- DEV-01's calendars imported with `python -m autonoetic_mock_providers.ics` (dates moved +43 weeks).

| Step | Result |
|---|---|
| 1–2 Console and settings | Consent screen in Testing, the test account added as a test user, a web client with the `localhost:3000` redirect URI. The client ID and secret are in `.env`, with a generated token key. **Scope classification:** the console's Data access page marks neither scope as sensitive. That is the tester's reading on 2026-11-29; Google's documentation suggested both would be. It matters only for publishing beyond Testing. |
| 3 Calendars | Imported: the primary calendar (6 events), "FYP Group" (1) and "Family" (1). **Google also lists "Holidays in Pakistan"**, a public calendar it subscribes every account to, so 4 calendars are listed, not 3. |
| 4 Connect | First attempt: **401 `unauthenticated` at the callback** (bug, below). After the fix: connected. Granted scopes are exactly `calendar.calendarlist.readonly` and `calendar.events.readonly`. `reauth_by` = connect + 7 days. All 4 calendars listed. |
| 5 Selection | Primary, FYP Group and Family were selected first. Then Family was unselected and Holidays selected. **Family:** `disconnected`, its 1 event kept, no sync after the change. **Holidays:** initial sync of 14 events. **`calendar.events.readonly` reads a subscribed (public) calendar**, which was open in the checklist. A private calendar shared from another account is still untested. |
| 6 Changes | All four from `CHANGES.md` arrived in incremental syncs from the saved sync tokens: the moved meeting (Thu 3 Dec 15:30–16:15); the cancelled call (kept as `cancelled`); the edited 28 Dec occurrence (its own row with `recurring_event_id` and `original_start_at` 09:00, at 11:00–12:30 in Room 2.20); the cancelled 6 Jan occurrence (a cancellation record with `recurring_event_id` and `original_start_at`). Both series kept their rules (`COUNT=16`). |
| 7 Removed calendars | **Deleted calendar (FYP Group):** Google answers **404 `notFound`**. The source becomes `permission_lost`, its event stays (not retrievable), and `claim_due_syncs` stops polling it. A manual *Sync now* still retries it and gets the same 404. **Holidays removed from the Google list:** it keeps syncing, because a public calendar stays readable. Collection stops only when it is unselected in Autonoetic. |
| 8 Revoke and reconnect | Access removed on the Google account's connections page. *Sync now*: the Calendar API answered **401**, the one refresh attempt got **400 `invalid_grant`**, and the account and its sources moved to `reauth_required` (`last_error_code = invalid_grant`); polling stopped. Reconnect: the **same** connected account returned to `connected` with `reauth_by` renewed (+7 days); syncs resumed **incrementally from the kept cursors**, with no duplicate events (8 / 14 / 1 / 1 rows, one per provider event). Audited as `connection.reauthorized`. **Not yet confirmed:** the error for the 7-day Testing-mode expiry itself (due 2026-12-06). |
| 9 Disconnect | *Stop collection*. Google's revoke endpoint answered **200 OK**, the token row was deleted (0 rows), every source went to `disconnected` with its events kept, and no sync ran afterwards. Audited as `connection.disconnected`. |

**Bug found and fixed:** the session cookie is `SameSite=Strict`, so Google's cross-site redirect arrived without it. The fix is described under [Decisions](#decisions-and-differences-from-the-plan) (callback from Google's site).

**Findings:**
1. **Privacy: fixed.** The worker logged every Google request URL at INFO (httpx). The primary calendar's ID is the account's **email address**, and the URLs carry sync tokens. Now `autonoetic/logging_policy.py` holds the `httpx` and `httpcore` loggers at WARNING. It runs in the API (`create_app`), and in the worker, relay and scheduler both at import and after Celery sets up logging. Tests: `tests/unit/test_logging_policy.py`; the first test shows the URL *is* logged without the policy.
2. **Unreadable token: fixed.** A token that no configured key can decrypt made the sync task raise `DecryptionError` on every poll. Seen with an account from an earlier local run whose key is no longer configured; key rotation that drops a key would do the same. Now `StoredTokenSource` marks the account `reauth_required` with `last_error_code = token_unreadable`, the sync fails cleanly with nothing sent to Google, and polling stops until the user reconnects. A disconnect deletes unreadable tokens without revoking them, logging a warning that names no account, so the disconnect always completes. Tests: `test_unreadable_tokens_need_reauth_instead_of_failing_every_poll`, `test_disconnect_completes_when_tokens_are_unreadable`. **Checked on the local stack** (`f693122`):
   - Before the fix, the stale account had crashed every poll for an hour, leaving 60 `sync_jobs` rows stuck in `running`.
   - After the rebuild, its next poll marked it `reauth_required / token_unreadable`: both calendars failed cleanly, there were no tracebacks, and it has not been claimed again.
   - The stuck rows from before the fix remain in that local database.
3. **Audit: fixed.** The system's move to `reauth_required` was not audited; connects, reauthorizations, selections and disconnects were. Both paths now go through `connectors/sdk/accounts.py: mark_reauth_required`. That is the token source (`invalid_grant`, no refresh token, `token_unreadable`) and the runner (a 401 that survives a refresh).
   - The move is audited as `connection.reauth_required`, actor `system`, with the error code. It is audited only when the status actually changes, so two calendars failing together write one row.
   - A `disconnected` account is never flipped back.
   - Test: `test_the_move_to_reauth_required_is_audited_once`.
4. **Calendar list: fixed.** The list was stored only at connect, so a deleted or unsubscribed calendar stayed on offer. It is now refreshed at reconnect and during the hourly reconciliation, once per account per round (`LIST_REFRESH_AFTER` = 50 min), not once per calendar.
   - A calendar Google no longer lists is removed from the candidates, unless a source was ever made from it. That row stays, so its state (`permission_lost`, stopped, retained data) stays visible.
   - A failed or empty listing changes nothing.
   - Removing candidates needs `DELETE` on `calendar_candidates`, granted by migration `0017_candidate_refresh`; row-level security still applies.
   - Test: `test_reconciliation_refreshes_the_calendar_list`, which also checks that a calendar that left the list can no longer be selected.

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
- **Callback from Google's site (found in the staging proof).** The session cookie is `SameSite=Strict` (ADR 002), so the browser leaves it off the redirect from `accounts.google.com` and the callback answered 401 `unauthenticated`. The mock provider never showed this, because `localhost:8099` is the same site as `localhost:3000`. Without the cookie, the callback now returns a same-site bounce page (`no-store`, `no-referrer`, `default-src 'none'`). The page reloads the callback once with `same_site=1`, and that reload carries the cookie. The session stays `Strict`. The attempt stays bound to the signed-in user, because `state` is looked up under that user's own rows. After the bounce, a missing session is an ordinary `unauthenticated` failure, sent back to the web app. Test: `test_callback_from_another_site_bounces_once_to_carry_the_session`.

## Screens (after MVP1 0)

| Commit | Module |
|---|---|
| `3ff2c0d` | The callback always returns to the web app when `connections_return_url` is set (Compose: `http://localhost:3000/calendar`): `?account_id=` on success, `?error=<code>` on refusal, expired or reused state, missing scopes or an unreachable provider. `ConnectionOut.selection_consent` exposes the consent text recorded per selected calendar. New test: `test_callback_returns_to_the_web_app_on_success_and_failure`, 21 calendar tests in total. |
| `fdf34ee` | **Calendar screen.** It covers: connect and reconnect through Google, with plain-language return notices; the Testing-mode "reconnect by" date; per-calendar selection showing the exact consent text; live sync status, polled while a sync runs (up to date, first sync, delayed, permission lost, access expired); Sync now; disconnect (stop collection or stop and exclude); the next 7 days in the user's time zone. Repeating series are listed by rule, moved and cancelled occurrences on their day. |
| `38695a1` | Component and Playwright tests |

| Check | Result |
|---|---|
| Playwright with axe (mocked API) | 11 flows pass across the app. Documents: upload, follow processing over SSE to Ready, delete with confirmation, then "Deleted and verified" with every store ticked. Calendar: return from Google, status, events, save a choice, disconnect dialog. **0 WCAG 2.2 AA violations** on both screens and their dialogs. |
| Real stack in Docker (`memory` profile, mock Google on the host, no API mocks) | **Documents:** upload a TXT → the worker parses it → Ready; the same bytes again → "Already uploaded as …"; version history; delete → "Deleted and verified" (chroma ✓ object ✓ postgres ✓); upload again → "You deleted this file before". **Calendar:** Connect → mock Google consent → callback through `localhost:3000/api` → back on `/calendar?account_id=…`; the recorded consent text is shown; select two calendars → both "Up to date"; the family calendar got **0 requests**; a future event appears in "Next 7 days" with its location and series under "Repeating"; Sync now; Disconnect → 1 revocation at the provider and the user's token row deleted. |
| GitHub CI on `38695a1` | `mvp1-ci` passes, `web` job included (run 45626698906) |

Screen decisions:
- **Series are listed by rule ("Weekly on Mon · 9:00–10:30"),** not under the date the series started. Occurrences aren't expanded until MVP1 6, and dating a master by its first instance put January lectures into a November week.
- **The events list reloads when a sync completes.** The newest `last_success_at` is part of its query key; otherwise it showed the empty list captured before the first sync.
- The Google redirect goes through `lib/navigation.ts`, so component tests can follow it without a real navigation.

## Still open

- **Staging proof leftovers:**
  - confirm the 7-day Testing-mode expiry and record the token endpoint's error ([steps](../connectors/google-calendar-expiry-check.md)). *2026-12-14:* The 2026-12-07 Calendar grant isn't in the normal stack's database: that database was created on 2026-12-05 11:35 UTC and its append-only audit log has no rows from 2026-12-06 or 2026-12-07, so the reconnect after the 12-07 disk loss was made in a database this stack no longer mounts (cause not established; the MVP1 11 demo loader removes only its own synthetic user, so it is not the cause). The 7-day expiry check moves to the proof stack (autonoetic-z6), together with the Gmail/Drive expiry check after 2026-12-20 14:49 PKT: a deviation from the runbook's stack, same code path. On that stack account A's one Google connection (Testing mode) holds both Calendar scopes, `drive.file` and `gmail.readonly` on one token, granted 2026-12-13 09:49 UTC (14:49 PKT, `connection.reauthorized`), `reauth_by` 2026-12-20 14:49 PKT (checked 2026-12-14). *Baseline for 2026-12-20 (taken 2026-12-14, about 13:35 UTC, on the proof stack):* account A's primary calendar selected at 13:30 UTC (`connection.calendars_selected`, no new grant: `reauth_by` still 2026-12-20 14:49 PKT); Calendar 1 source, **2 events** ("Proof check event 1" 2026-12-15 10:00 PKT and "Proof check event 2" 2026-12-16 15:00 PKT, both synthetic, created for this check); Gmail 1 mailbox, **65 messages**, 0 attachments; Drive **11 files**; all three source types connected and scheduled for polling. On 2026-12-20 all three must be `reauth_required`, *Sync now* refused (409), polling stopped, and after reconnecting these counts unchanged.;
  - optionally, read a private calendar shared from a second synthetic account.
- All four staging-proof findings are fixed. One observation stays as designed: a manual *Sync now* retries a `permission_lost` calendar, which lets it recover if access returns.
- **Later epics:**
  - MVP 2: push channels;
  - MVP4 6: the stop-and-delete disconnect and source-scope deletion;
  - MVP1 6: occurrence expansion.
