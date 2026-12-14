# Google Calendar — 7-day Testing-mode expiry check

| Field | Value |
|---|---|
| Purpose | Close the last open item of MVP1 7: confirm what happens when Google expires a Testing-mode refresh token after 7 days, and record the exact error |
| Due | **After 14 Dec 2026, 17:24 PKT** (12:24 UTC): the `reauth_by` of the account connected again on 7 Dec, 17:24 PKT (see [Reset on 7 Dec](#reset-on-7-dec-2026)). Step 1 shows it again |
| Who | Whoever ran the staging proof, with the same **synthetic test account** (never a personal account) |
| Takes | About 20 minutes |
| Moved (2026-12-14) | To the proof stack `autonoetic-z6`, after **2026-12-20, 14:49 PKT** (09:49 UTC), with the Gmail/Drive expiry check; see [Moved on 14 Dec](#moved-on-14-dec-2026) |
| Records go to | `docs/evidence/mvp1-7.md` (Staging proof table, row 10) and step 8 of [google-calendar-checklist.md](google-calendar-checklist.md) |

## Why

In Testing mode with the External user type, Google expires refresh tokens 7 days after they are issued ([checklist](google-calendar-checklist.md), "Token lifecycle"). The staging proof on 29 Nov reconnected the test account (step 8), so its refresh token was issued then and should expire 7 days later: **7 Dec, 00:13 Pakistan time** (6 Dec, 19:13 UTC, which is why earlier notes say "6 Dec"). Google doesn't document which error the token endpoint gives for this expiry. We handle it as `invalid_grant`, and this check confirms that, along with the move to `reauth_required`, its audit row, and a clean reconnect.

## Reset on 7 Dec 2026

The check was first due after 7 Dec, 00:13 PKT. Before it ran, Docker's data disk was lost on 7 Dec, and with it the local database that held the connected account, so the token under test was gone. The stack was rebuilt from git the same day (Docker's disks now in `D:\DockerDesktop`), a new app account was created, and the same synthetic test account was connected at **17:24 PKT**: `status` `connected`, `oauth_mode` `testing`, `reauth_by` **14 Dec, 17:24 PKT**. Two calendars are selected: the primary (7 events) and Family (1). The audit log has `connection.authorization_started`, `connection.connected` and `connection.calendars_selected`. The check now runs after 14 Dec, 17:24 PKT.

## Moved on 14 Dec 2026

The 2026-12-07 Calendar grant isn't in the normal stack's database: that database was created on 2026-12-05 11:35 UTC and its append-only audit log has no rows from 2026-12-06 or 2026-12-07, so the reconnect after the 12-07 disk loss was made in a database this stack no longer mounts (cause not established; the MVP1 11 demo loader removes only its own synthetic user, so it is not the cause). The 7-day expiry check moves to the proof stack (autonoetic-z6), together with the Gmail/Drive expiry check after 2026-12-20 14:49 PKT: a deviation from the runbook's stack, same code path. On that stack account A's one Google connection (Testing mode) holds both Calendar scopes, `drive.file` and `gmail.readonly` on one token, granted 2026-12-13 09:49 UTC (14:49 PKT, `connection.reauthorized`), `reauth_by` 2026-12-20 14:49 PKT (checked 2026-12-14). *Baseline for 2026-12-20 (taken 2026-12-14, about 13:35 UTC, on the proof stack):* account A's primary calendar selected at 13:30 UTC (`connection.calendars_selected`, no new grant: `reauth_by` still 2026-12-20 14:49 PKT); Calendar 1 source, **2 events** ("Proof check event 1" 2026-12-15 10:00 PKT and "Proof check event 2" 2026-12-16 15:00 PKT, both synthetic, created for this check); Gmail 1 mailbox, **65 messages**, 0 attachments; Drive **11 files**; all three source types connected and scheduled for polling. On 2026-12-20 all three must be `reauth_required`, *Sync now* refused (409), polling stopped, and after reconnecting these counts unchanged. Run the queries below with `docker compose -p autonoetic-z6` in place of the normal project.

## Until the check: don't reset the clock

**Before relying on a stack for the check, confirm its database holds the grant (step 1) and note the database's creation date; a rebuilt or swapped Docker disk silently replaces it.**

Until you've done the check:

- **Don't reconnect or revoke** the test account in the app or in Google: that issues a new token and restarts the 7 days.
- **Don't delete the Docker volumes** (`docker compose down -v`, or removing `autonoetic_pgdata`): the connected account lives there.
- **Don't change `AUTONOETIC_TOKEN_KEYS` or `AUTONOETIC_ACTIVE_TOKEN_KEY_ID` in `mvp1\.env`**: a token the app can't decrypt shows up as `reauth_required / token_unreadable`, which is a different finding.
- The stack can stay stopped; the token expires either way.

## Commands

Run everything from `D:\Autonoetic\mvp1` in PowerShell. Start the local stack (the same `memory` profile as the staging proof):

```powershell
docker compose --env-file .env -f infra/compose/compose.yaml --profile memory up -d
```

The queries below run `psql` inside the Postgres container as the owner, who sees every row. The database also holds older test accounts from earlier local runs (disconnected, or `token_unreadable`). Every query picks **the account under test: the Google account with the latest `reauth_by`**. Times are shown in Pakistan time.

```powershell
docker compose --env-file .env -f infra/compose/compose.yaml exec postgres psql -U autonoetic -d autonoetic -c "SELECT status, oauth_mode, reauth_by AT TIME ZONE 'Asia/Karachi' AS reauth_by_pkt, last_error_code FROM connected_accounts WHERE id = (SELECT id FROM connected_accounts WHERE provider = 'google' ORDER BY reauth_by DESC LIMIT 1);"
```

## Steps

1. **Check the expiry time.** Run the query above. Record `status` (expect `connected`) and `reauth_by_pkt` (after the reconnect on 7 Dec it was 14 Dec, 17:24). If it is still in the future, wait until after it.
   - If `status` is already `reauth_required` with `last_error_code = token_unreadable`, the token key changed: record it, and don't count it as the expiry result.
   - If there is no row, or its `status` is `disconnected`, the database was reset or the account was disconnected. Record that, reconnect, and plan the check 7 days later.
2. **Before the expiry is noticed, count the events** (on 7 Dec after the reconnect: primary 7, Family 1; only these two calendars are selected) (to check later that reconnecting adds no duplicates):

   ```powershell
   docker compose --env-file .env -f infra/compose/compose.yaml exec postgres psql -U autonoetic -d autonoetic -c "SELECT s.display_name, s.connection_status, count(e.id) AS events FROM sources s LEFT JOIN calendar_events e ON e.source_id = s.id WHERE s.connected_account_id = (SELECT id FROM connected_accounts WHERE provider = 'google' ORDER BY reauth_by DESC LIMIT 1) GROUP BY 1, 2 ORDER BY 1;"
   ```

3. **Trigger a sync.** After `reauth_by`, sign in at `http://localhost:3000` with the app account created on 7 Dec, open **Calendar** and press **Sync now** (or wait up to 15 minutes for the next poll). The first refresh of the access token should fail.
4. **Check what the user sees.** The connection card should show the **Reconnect needed** badge and "Syncing has stopped. What was synced is kept. Reconnect to continue." *Sync now* should be refused. Take a screenshot.
5. **Check the record.** Run the step-1 query again: expect `status = reauth_required`. **Record `last_error_code` exactly** (expected `invalid_grant`; anything else is a finding). Then the audit row, which should exist exactly once, with actor `system`:

   ```powershell
   docker compose --env-file .env -f infra/compose/compose.yaml exec postgres psql -U autonoetic -d autonoetic -c "SELECT created_at AT TIME ZONE 'Asia/Karachi' AS at_pkt, actor, action, details FROM audit_log WHERE action LIKE 'connection.%' ORDER BY created_at DESC LIMIT 5;"
   ```

   Rerun the step-2 query: every calendar source of the account should be `reauth_required`, with its events kept.
6. **If it is still `connected`** an hour after `reauth_by`, press *Sync now* again. If it still works, record "token outlived 7 days at <time>" and check again the next day: Google's 7 days is approximate. That is a finding too, not a failure.
7. **Reconnect.** Press **Reconnect** on the card and consent with the same test account. Expect:
   - `status = connected`, and `reauth_by` renewed to 7 days from now (step-1 query);
   - an audit row `connection.reauthorized` (step-5 query);
   - after a *Sync now*, the step-2 counts **unchanged** (no duplicate events) and every selected source `connected`.
8. **Stop the stack** if you like (`docker compose --env-file .env -f infra/compose/compose.yaml stop`; never `down -v`).

## Record the result

Add this row to the **Staging proof** table in `docs/evidence/mvp1-7.md`, change the Status line's "Open: the 7-day Testing-mode expiry" to done, and tick step 8 in `google-calendar-checklist.md`:

```
| 10 Testing-mode expiry (YYYY-MM-DD HH:MM PKT) | `reauth_by` was 2026-12-14 17:24 PKT; after it, *Sync now*: the token endpoint answered `...`
  (`last_error_code`); account and sources `reauth_required`, polling stopped, events kept; audited once as
  `connection.reauth_required` (actor `system`). Reconnect: `connected`, `reauth_by` +7 days, incremental sync,
  event counts unchanged (... / ... / ...); audited `connection.reauthorized`. |
```

Commit it on a branch (`mvp1/mvp1-7-expiry-check`), with the message `docs(calendar): record the Testing-mode expiry check`, and no AI attribution (`mvp1/README.md` §10).
