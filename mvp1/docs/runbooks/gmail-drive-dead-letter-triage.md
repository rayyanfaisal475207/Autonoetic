# Runbook — Gmail and Drive dead-letter triage

| Field | Value |
|---|---|
| Owner | Zarsham Waleed (`zarshamwaleed`) |
| Backup owner | Muhammad Rayyan Faisal (`rayyanfaisal475207`) |
| Applies to | Gmail mailbox (`gmail_mailbox`) and Drive file (`gdrive_file`) sources: the shared sync runner (`autonoetic/connectors/sdk/runner.py`), `sync_jobs`, `sync_failures`, and the worker's connector events. Synthetic test accounts only |
| Last walked through | 2026-12-14, on the Z6 proof stack's records (the transport errors of 2026-12-13, below) |

A **dead letter** is work the system gave up on. There are two kinds, and they are triaged differently:

1. **A failed sync, a row in `sync_failures` with `dead_lettered_at` set.** The runner writes one for every sync run that fails, and one for every single message it couldn't read (Gmail `malformed`). The source's cursor is left unchanged, so nothing is skipped: the next poll (≤ 15 min), the hourly reconciliation or **Sync now** tries again. The connection card counts the unresolved rows as items that couldn't be processed (`sync.failed_items`), and the user (or you, during triage) sets a row's `resolution` with the card's **Retry** or **Discard** (the API below). Nothing sets it by itself.
   A run that ends `collection_stopped` is not a dead letter. The user disconnected, excluded or deleted the source, or withdrew consent, during a retry wait, so the runner stopped before the next attempt (REQ-4.2-09).
2. **A connector event that failed for the last time:** the worker's task for a `source.connection_changed` event (a sync, revoke or push-channel request) raised an exception five times. The `DeadLetters` alert fires (`autonoetic_dead_letters_total{event_type="source.connection_changed"}`). This is a bug or a configuration problem, not a Google problem.

Never copy a message's or file's content, subject or file name into notes or tickets. IDs and error codes are enough.

## Symptoms and detection

- **On the Connections screen:**
  - a Gmail card or Drive file shows *Delayed* or an error, and its "synced … ago" keeps growing;
  - a Drive file shows "Gone from Drive" (`removed`), "In Drive's trash", or lost access (`permission_lost`);
  - the account asks to reconnect (`reauth_required`).
- **Alert:** `DeadLetters` (page), for the second kind.
- **Queries**, as the owner role on the database. They return IDs, codes and times only.

Recent sync dead letters, by source type and error:

```sql
SELECT s.source_type, f.error_class, f.error_code, count(*) AS rows,
       min(f.created_at) AS first, max(f.created_at) AS last
FROM sync_failures f JOIN sync_jobs j ON j.id = f.sync_job_id
JOIN sources s ON s.id = j.source_id
WHERE f.dead_lettered_at > now() - interval '1 day' AND f.resolution IS NULL
  AND s.source_type IN ('gmail_mailbox', 'gdrive_file')
GROUP BY 1, 2, 3 ORDER BY last DESC;
```

Did the source recover afterwards?

```sql
SELECT s.id, s.source_type, s.connection_status, j.kind, j.status, j.error_code, j.started_at
FROM sync_jobs j JOIN sources s ON s.id = j.source_id
WHERE s.id = :source_id ORDER BY j.started_at DESC LIMIT 10;
```

## Immediate actions

1. **Check the scope.** One source, one user, or every Google source? Every source at once points to the network, Google, the OAuth client or the worker, not to data.
2. **Any sign that one user's sync touched another user's data is a high-severity incident.** For example, a `sync_failures` row whose job belongs to a different user, or IDs that resolve under another tenant. Stop the worker (`docker compose stop worker`) and escalate.
3. **Don't delete `sync_failures` rows.** They are the audit trail. Resolve them through the API (below), never by SQL.
4. **For a `DeadLetters` alert,** read the worker's log around the alert time for the exception, by event type. Then check the configuration before anything else: "set the Google OAuth client and token keys" means the worker started without `AUTONOETIC_GOOGLE_CLIENT_ID` or the token keys.

## Diagnosis

| `error_class` / `error_code` | What it means | What to do |
|---|---|---|
| `retryable` / `transport_error`, `http_500`, `http_503` … (attempts 5) | Google couldn't be reached, or answered 5xx, five times in one run. **Seen 2026-12-13 15:02–16:04 UTC:** 11 Drive and 1 Gmail reconciliations, while the machine had no network. Every later run succeeded. | Usually nothing: the next poll recovers. Confirm with the recovery query, then resolve as `retried`. If it persists across all sources, check the network, DNS and Google's status page. |
| `rate_limited` / `http_429`, `rate_limited` | Quota: Gmail units per user (a token bucket per account, `gmail_quota_per_minute`), Drive's 325,000 units per minute per user. | Waits by itself (`Retry-After` is honoured). If it repeats, look for a sync loop: many jobs per minute for one source in `sync_jobs`. |
| `auth` / `invalid_grant`, `no_tokens`, `token_unreadable` | The grant is gone: the 7-day Testing expiry, a revocation, a password change, or a token key that no longer decrypts. The account is `reauth_required` and polling stops. | [Gmail Testing-mode reauthorization](gmail-testing-mode-reauth.md): reconnect. Data and cursors are kept. |
| `non_retryable` / `forbidden`, `not_found` on a Drive file | Lost access to one picked file: unshared, deleted, or moved out of reach. The source is `permission_lost`. When someone else stops sharing a file, it usually shows up instead as a `removed` change, which is not a failure ("Gone from Drive"). | Expected. The user picks the file again if it comes back, or chooses Stop. Resolve as `discarded`. |
| `retryable` / `daily_limit` | A daily cap set by the project owner on the Cloud console (403 `dailyLimitExceeded`); not retried within the run. | Raise or remove the cap in the console (APIs & Services → the API → Quotas); the next day's poll recovers. |
| `malformed` (item row, `provider_item_id` = a Gmail message ID) | One message couldn't be read or parsed. The others were stored, and the cursor moved on. The hourly reconciliation lists the label again and retries the message, so the same ID dead-letters again every hour while the cause remains. | One row: watch it. The same ID repeating: a parser bug. Reproduce it with the message in a synthetic world against the mock (never by pulling real content), fix it, and resolve the rows as `retried` after a clean reconciliation. |
| Job `error_code = cursor_invalid` (not a failure) | Gmail's history cursor answered 404, or Drive refused the change token. The runner did **one** full resync. Gmail allows one per account per day. | Expected after a long gap, such as a reconnection after the 7-day expiry. A second resync on the same day is refused, and the source waits for the next day. |
| `DeadLetters` alert, `event_type="source.connection_changed"` | The sync, revoke or channel task itself raised five times: a bug or a missing setting. The Google API wasn't the cause. | Worker log. Fix the configuration, or file a bug with the exception and the event ID. After the fix, press Sync now (or wait for the next poll) to redo the work. |

## Recovery and verification

1. Fix the cause, if there is one. Then press **Sync now** on the Connections screen (`POST /api/v1/connections/{account_id}/sync`) or wait for the next poll (≤ 15 min).
2. Verify with the recovery query:
   - the source's latest job is `succeeded`;
   - `connection_status` is back to up to date;
   - for Gmail, the "messages in use" count is as expected, with no duplicates;
   - for Drive, the file's version count hasn't jumped.
3. **Resolve the dead letters** through the API, signed in as the user (the card's **Retry** and **Discard** buttons call the same routes):
   - `GET /api/v1/sources/{source_id}/failures` lists the unresolved rows (IDs, class, code, attempts);
   - `POST /api/v1/sources/{source_id}/failures/retry` marks them `retried` and queues one full sync of the source, so every item is read again (the sink is idempotent; an item that fails again is a new row). It returns 409 for a source that isn't being collected: reconnect or select it first;
   - `POST /api/v1/sources/{source_id}/failures/discard` marks them `discarded` when the work is not wanted (a file gone for good). Nothing is read again.

   Both take an optional body `{"failure_ids": [...]}`; without it they act on every unresolved row of the source. Each call is audited (`sync_failures.retried`, `sync_failures.discarded`).

4. Note the date, the error codes and the cause in the staging notes, with IDs only.

## Escalation

- **Possible cross-user exposure** (another tenant's IDs in a sync, or data from an unselected label or unpicked file showing up): high severity. Stop the worker, keep the rows and logs, and tell both members at once.
- **A label or pick boundary crossed** (a message with only an unselected label stored, or an unpicked file fetched): high severity, even with no other user involved. It breaks the consent model (ADR 011, ADR 012).
- **Every Google source failing with `auth` at once:** check the OAuth client and the consent screen in the Cloud console (test users, redirect URI, client not deleted) before reconnecting accounts.
- **Repeated `malformed` rows for the same message, or repeated `DeadLetters` alerts:** open a bug for the owner of the connector (MVP2 4 Drive, MVP2 5 Gmail).
