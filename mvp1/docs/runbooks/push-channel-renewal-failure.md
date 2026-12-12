# Runbook — Push channel renewal failure

| Field | Value |
|---|---|
| Owner | Zarsham Waleed (`zarshamwaleed`) |
| Backup owner | Muhammad Rayyan Faisal (`rayyanfaisal475207`) |
| Applies to | Push channels (MVP2 11): Calendar `events.watch`, Drive `changes.watch`, Gmail `users.watch`; the scheduler's renewal scan and the sync worker |
| Last walked through | 2026-12-09, against the mock providers (`tests/integration/test_push.py`); not yet in staging (D-13) |

Push only makes changes arrive sooner. Every source still polls every 15 minutes and reconciles hourly, so a failed renewal or an expired channel loses **no data**: changes arrive at polling speed until push works again. Treat this as a latency problem, not a data incident, unless the webhook audit shows something else (see *Escalation*).

## How renewal works

- Each channel row (`push_channels`) has `renew_at`: a day before it expires (half-way for a channel granted less than two days).
- The scheduler (`python -m autonoetic.workers.runtime scheduler`) claims due rows every 30 s (`claim_due_push_renewals`) when `AUTONOETIC_PUSH_WEBHOOK_BASE_URL` is set, and the worker renews each one.
- Renewal opens the **replacement first**. Only after Google grants it does the old channel become `stopping`, and only then is it stopped at Google (`channels.stop`). A Gmail watch is simply watched again (a new `users.watch` replaces the old one).
- A failed attempt leaves the old channel `active` and untouched, records `last_error_code`, adds one to `renew_failures` and retries after 5 min, doubling to at most 1 h.
- A source with no live channel (it expired, or was never opened) gets a new one after its next successful sync.

## Symptoms and detection

- `autonoetic_push_channel_operations_total{operation="renew", outcome!="ok"}` rising (worker metrics, `:9101`); `outcome` is the provider error code.
- Worker log lines `push channel renew failed for <provider>: <code>` (codes only, no IDs or content).
- Rows with `renew_failures > 0`, or `active` rows whose `expires_at` is close or past:

```sql
SELECT provider, state, renew_failures, last_error_code, expires_at, renew_at, count(*)
FROM push_channels
WHERE state IN ('active', 'stopping') AND (renew_failures > 0 OR expires_at < now() + interval '6 hours')
GROUP BY 1, 2, 3, 4, 5, 6 ORDER BY expires_at;
```

Run it as the owner role on the staging database; it returns no content, only states and codes.

- `autonoetic_webhook_deliveries_total` for the affected webhook dropping to zero while users change their calendars, files or mail: pushes have stopped arriving.
- Users notice nothing except slower updates (up to 15 minutes).

## Immediate actions

1. Confirm polling is running: the scheduler's metrics endpoint (`:9103`) answers, and `sync_jobs` shows `poll` and `reconcile` jobs in the last 15 minutes. If polling has stopped too, this is a scheduler or worker outage, not a push problem: follow the worker runbook first.
2. Read `last_error_code` on the failing rows and go to the matching line in *Diagnosis*.
3. Do **not** delete `push_channels` rows. A row is how a late notification is recognised (404 and a stop) instead of being refused as forged.

## Diagnosis

| `last_error_code` | Meaning | What to do |
|---|---|---|
| `unauthorized`, `unauthorized_after_refresh`, `no_tokens`, `invalid_grant` | The account's grant is gone (Testing-mode expiry, revoked, password change) | The account is or will be `reauth_required`. See [Gmail Testing-mode reauthorization](gmail-testing-mode-reauth.md). Channels resume after the user reconnects and the next sync runs. |
| `forbidden`, `insufficientPermissions` | A scope is missing, or the watch isn't allowed | Check the connection's `scopes_granted` covers the source (Calendar, `drive.file`, `gmail.readonly`). For Gmail, check that `gmail-api-push@system.gserviceaccount.com` may publish to the topic in `AUTONOETIC_GMAIL_PUBSUB_TOPIC`. |
| `http_400`, `invalid_channel`, `invalid_watch` | Google refused the request | Check `AUTONOETIC_PUSH_WEBHOOK_BASE_URL`: HTTPS, a valid certificate (Google refuses self-signed), reachable from the internet, no path. For Drive and Calendar the domain must be verified for the Cloud project if Google asks. |
| `http_429`, `rate_limited`, `http_5xx`, `timeout`, `transport_error` | Google was busy or unreachable | Nothing: retries back off to one per hour. Escalate only if it lasts more than a day. |
| `not_configured` | The worker has no runtime for the provider | The worker's Google settings (`AUTONOETIC_GOOGLE_CLIENT_ID`, `AUTONOETIC_TOKEN_KEYS`) are missing: fix the deployment's secrets and restart the worker. |
| `abandoned` | A worker died while opening a channel | Nothing: the next sync or renewal opens it again. |

Other checks:

- **Stops failing** (`operation="stop"`): a channel stuck in `stopping` keeps notifying until it expires (at most a week); its notifications are still accepted. Retries follow the same backoff, and an expired one is recorded `stopped` without asking Google.
- **The scan claims nothing:** check `AUTONOETIC_PUSH_WEBHOOK_BASE_URL` is set for the scheduler process too (the scan runs only where push is on).
- **Clock skew:** `renew_at` and `expires_at` are compared with the database clock through the scheduler's `now`; a scheduler host clock far off makes renewals early or late. Check NTP.

## Recovery and verification

1. Fix the cause above (grant, scope, topic permission, URL or secrets).
2. Renewal retries on its own within an hour. To retry at once, set the failing rows due, as the owner role on staging:

   ```sql
   UPDATE push_channels SET renew_at = now() WHERE state = 'active' AND renew_failures > 0;
   ```

3. Verify:
   - `autonoetic_push_channel_operations_total{operation="renew", outcome="ok"}` increases;
   - each affected target has one `active` row with `renew_failures = 0` and `expires_at` days ahead, and the replaced row is `stopped`;
   - an edit to the synthetic test account's calendar, picked file or labelled mail produces a `webhook` sync job within the lag target.
4. If a channel expired during the outage, nothing more is needed: the source's next poll reopens it, and reconciliation has already caught whatever the missing pushes would have reported.

## Escalation

- **Push down for more than a day** in staging: record it in the MVP2 11 evidence; the demonstration falls back to polling (mvp2/README.md §15).
- **Security:** a burst of `webhook.rejected` audit rows (wrong channel token, forged or expired Pub/Sub token) or `webhook.unknown_channel` rows for IDs the app never issued is someone probing the webhooks, not a renewal problem. The requests were refused and changed nothing, but treat it as a security event: check the client IP hashes and the rate-limit refusals, and follow the incident process. Any sign that a notification triggered a sync for another user's source is high severity.
