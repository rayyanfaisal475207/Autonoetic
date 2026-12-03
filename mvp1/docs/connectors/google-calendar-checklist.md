# Provider-verification checklist — Google Calendar (read, MVP1 7)

Filled in from Google's public documentation on the verification date. **The Cloud console rows (scope classification, consent screen) and the staging proof are still open.** They need the team's Google Cloud dev/staging project and a synthetic test account (mvp1/README.md §2). Re-verify before staging and before the pilot.

| Field | Verified value | Source (doc URL or console screen) |
|---|---|---|
| Verification date (UTC) | 2026-11-25 (documentation). Console and staging proof: 2026-11-29 | — |
| Verified by | Lane P (documentation pass). Console check: ______ | — |
| Application mode | **Testing** (External user type) for dev and staging, with synthetic test users only. `AUTONOETIC_GOOGLE_OAUTH_MODE=testing`. Registered-test-user limit: **check in console** | Cloud console → OAuth consent screen (pending) |
| Requested scopes | `https://www.googleapis.com/auth/calendar.calendarlist.readonly` and `https://www.googleapis.com/auth/calendar.events.readonly`, requested together at connect (`READ_SCOPES` in `connectors/google_calendar/connector.py`). The callback refuses a grant that lacks either one (granular consent lets the user untick boxes) and accepts `calendar.readonly` in their place. | https://developers.google.com/workspace/calendar/api/auth |
| Scope classification | **Neither scope is marked sensitive** on the console's Data access page (tester's reading, 2026-11-29). The documentation had suggested both would be, as `calendar.readonly` is. It matters only for publishing beyond Testing; re-check before the pilot | Cloud console → Data access (2026-11-29) |
| Least-privilege alternative considered | `calendar.readonly` ("See and download any calendar you can access") works alone but is broader. `calendar.calendarlist.readonly` is enough for `calendarList.list` (method page). `calendar.events.readonly` ("View events on all your calendars") is enough for `events.list`. `calendar.events.owned.readonly` would miss shared and subscribed calendars, which the FYP group calendar is. `calendar.freebusy` and `calendar.settings.readonly` can't call `events.list`. **Decision: the narrow pair.** Confirm in staging that `calendar.events.readonly` reads a subscribed calendar (the docs don't say so explicitly). | https://developers.google.com/workspace/calendar/api/v3/reference/calendarList/list, https://developers.google.com/workspace/calendar/api/v3/reference/events/list |
| Consent and verification | Unverified apps show a warning; public apps with user-data scopes need verification. The FYP route stays in Testing with registered test users, so no verification is needed for MVP 1. | https://developers.google.com/workspace/calendar/api/auth |
| Token lifecycle | Access tokens are about 1 h (`expires_in`) and are refreshed 60 s before expiry. **Testing mode with External user type: refresh tokens expire in 7 days.** Other invalidations: user revocation, 6 months unused, more than 100 refresh tokens per account per client (the oldest is dropped silently). Revocation endpoint: `https://oauth2.googleapis.com/revoke`. | https://developers.google.com/identity/protocols/oauth2 |
| Reauthorization behaviour | The token endpoint refuses the refresh (handled as `invalid_grant`, the OAuth 2.0 error for an expired or revoked grant; **the exact error for Testing-mode expiry isn't stated on Google's page, so confirm in staging**). The account and its calendars move to `reauth_required`, polling stops, and the cursor and data stay. `connected_accounts.reauth_by` = connect time + 7 days in Testing mode, shown on the status page. Reconnecting the same Google account restores the calendars. | https://developers.google.com/identity/protocols/oauth2; `test_testing_mode_expiry_needs_reauth_then_resumes` |
| Synchronization | Initial: `events.list` with `showDeleted=true`, `singleEvents=false` and `timeMin` (window), `maxResults` 250 (the limit is 2500), following `nextPageToken`. `nextSyncToken` comes on the last page only. Incremental: `syncToken` only. Google forbids `timeMin`, `timeMax`, `updatedMin`, `q`, `orderBy`, `iCalUID` and the extended-property filters with a sync token, and `showDeleted` can't be false. Deletion signal: `status = cancelled`. A cancelled exception of a recurring event is guaranteed to carry `id`, `recurringEventId` and `originalStartTime` (kept as a cancellation record); other cancelled events are only guaranteed an `id` (handled as a provider deletion). Cursor invalid: **410** `fullSyncRequired` → one full resync. | https://developers.google.com/workspace/calendar/api/guides/sync, https://developers.google.com/workspace/calendar/api/v3/reference/events, https://developers.google.com/workspace/calendar/api/guides/errors |
| Minimization window | **90 days of history** (`AUTONOETIC_CALENDAR_WINDOW_DAYS`, provisional), future unbounded. Google applies `timeMin` on the full listing; the sink also drops one-off events that ended before the window, because incremental syncs can't filter. Fields kept: id, status, summary, description (plain text), location, start, end, recurrence, recurringEventId, originalStartTime, created, updated, iCalUID, transparency, visibility, organizer and attendees (email, display name, response status, self). **Dropped:** `hangoutLink`, `conferenceData`, attachments, reminders, colours, extended properties, `htmlLink`. | `connectors/google_calendar/connector.py` (`KEPT_FIELDS`) |
| Push or poll | **Poll** every 15 min plus hourly reconciliation (adjustment A5): `sync_schedule` and `claim_due_syncs`, run by the `scheduler` process. Push channels come in MVP 2. | `calendar/schedule.py` |
| Webhook security | Not applicable in MVP 1 (no push channel; `verify_webhook` refuses). | — |
| Limits | 10,000 requests/min per project; 600 requests/min per user per project (sliding windows; updated May 1, 2026, with Standard Tier limits for unenrolled projects from April 1, 2027). Rate-limit shapes: 403 `usageLimits`/`userRateLimitExceeded`, 403 or 429 `rateLimitExceeded` (handle both the same), 403 `quotaExceeded` (Calendar usage limits). A 15-minute poll of a few calendars is far below these. | https://developers.google.com/workspace/calendar/api/guides/quota, https://developers.google.com/workspace/calendar/api/guides/errors |
| Retry policy | 429, 403 rate-limit reasons, 5xx and timeouts are retryable: ≤ 5 attempts, 1 s base, 64 s cap, full jitter, `Retry-After` honoured (Google recommends truncated exponential backoff with a 32–64 s maximum). 401 → one refresh. `invalid_grant` → reauth, no retry. 404 `notFound` (a calendar the user can't access) → `permission_lost`, no retry. 410 → full resync. Malformed → dead letter. | `connectors/sdk/retry.py`, `connectors/google_calendar/connector.py` (`classify_google`) |
| Data policy | Synthetic accounts only (`AUTONOETIC_ALLOW_REAL_DATA=false`). Event descriptions become chunks (embedded with the configured embedder). Calendar sources default to sensitivity `personal`. Tokens are AES-256-GCM encrypted, and only the sync role can read them. | ADR 002; `connectors/sdk/tokens.py` |
| Failure fallback | The mock provider (`tools/mock-providers`) serves the world fixtures with fault injection, so the evaluated workflow never depends on Google being reachable. | `tests/integration/test_calendar.py`, `test_connector_contract.py` |
| Evidence | Contract suite and MVP1 7 fixture tests green against the mock (see `docs/evidence/mvp1-7.md`). **Staging proof: pending.** | — |

Not confirmed from Google's pages, **checked in the staging proof (2026-11-29, `docs/evidence/mvp1-7.md`)**:
- a *deleted* calendar answers **404 `notFound`** and becomes `permission_lost`;
- `calendar.events.readonly` **does** read a subscribed calendar (Google's public holiday calendar). A private calendar shared from another account is untested;
- a revoked grant: the Calendar API answers 401, then the token endpoint answers **400 `invalid_grant`**. The 7-day Testing-mode expiry is to be checked after 2026-12-07 00:13 PKT, which is 2026-12-06 19:13 UTC: step-by-step in [google-calendar-expiry-check.md](google-calendar-expiry-check.md).

## Staging proof (to run with a synthetic test account)

1. In the dev/staging Cloud project, open the OAuth consent screen. Set it to Testing and External, add the synthetic accounts as test users, and add the two scopes above. Record each scope's classification in the table.
2. Set `AUTONOETIC_GOOGLE_CLIENT_ID`, `AUTONOETIC_GOOGLE_CLIENT_SECRET` and `AUTONOETIC_TOKEN_KEYS`, plus the redirect URI registered in the console.
3. Load the world's calendars into the synthetic account (`calendar/events/*.json`): a primary calendar, a shared group calendar and one calendar that won't be selected. `python -m autonoetic_mock_providers.ics datasets/worlds/dev-01` writes them as `.ics` files, with dates moved to around today, plus `CHANGES.md` with the step 6 changes (see `tools/mock-providers/README.md`).
4. Connect, then check:
   - `GET /api/v1/connections` lists all three calendars;
   - the granted scopes are exactly the two above.
5. Select two calendars:
   - the initial sync completes;
   - the unselected calendar has no requests in the Cloud console's API metrics.
6. In Google Calendar, move one event, cancel one event, cancel one occurrence of a recurring event and edit a description. After the next poll (≤ 15 min) or `POST /connections/{id}/sync`, check the stored events and chunks.
7. Remove the shared calendar from the account, then confirm `permission_lost` and record the actual error shape.
8. After 7 days without reconnecting (or after revoking in the Google account's security page), confirm `reauth_required` and record the token endpoint's error. Then reconnect. The steps, commands and what to record are in [google-calendar-expiry-check.md](google-calendar-expiry-check.md).
9. Disconnect (`stop_collection`), then confirm:
   - the grant disappears from the Google account's third-party access page;
   - the token row is gone.
10. Record the run in `docs/evidence/mvp1-7.md`: date, account alias (never the address), screenshots of the scope list and the results.

## Decision

- [x] Scopes approved (least privilege): `calendar.calendarlist.readonly` + `calendar.events.readonly`
- [x] Connector configuration updated with the verified values (commit: see `docs/evidence/mvp1-7.md`)
- [x] Contract suite green against the mock provider for every fault scenario
- [x] Staging proof recorded with a synthetic test account (2026-11-29, steps 1–9; the 7-day expiry remains)
- [ ] Disconnect × 3 choices and deletion verified (MVP 1: stop collection, and stop and exclude; stop and delete comes with MVP4 6)
