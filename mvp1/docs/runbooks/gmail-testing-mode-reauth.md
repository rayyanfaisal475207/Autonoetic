# Runbook — Gmail Testing-mode weekly reauthorization

| Field | Value |
|---|---|
| Owner | Zarsham Waleed (`zarshamwaleed`) |
| Backup owner | Muhammad Rayyan Faisal (`rayyanfaisal475207`) |
| Applies to | Google connections (Calendar, Drive, Gmail share one grant) while the OAuth consent screen is in **Testing** mode (`AUTONOETIC_GOOGLE_OAUTH_MODE=testing`); synthetic test accounts only |
| Last walked through | 2026-12-09, against the mock providers; the real expiry is recorded by the Gmail staging proof ([checklist](../connectors/gmail-checklist.md), step 7) |

In Testing mode Google expires a test user's refresh token **seven days after consent**. `gmail.readonly` is a restricted scope, so the product stays in Testing mode until verification, and every synthetic test account has to reconnect once a week. Expiry never loses data: the connection waits in `reauth_required` with its messages, labels, history cursor and selection kept.

## Symptoms and detection

- **24 hours before:** the Connections screen shows the warning (`reauth_warn_from`, which is `reauth_by` minus 24 h; `reauth_by` is consent time plus 7 days, or Google's hint).
- **At expiry:** the next sync's token refresh fails with `invalid_grant`; the account becomes `reauth_required` (audited as `connection.reauth_required`), its sources stop syncing, and the screen asks the user to reconnect.
- **Push (MVP2 11):** renewals and stops for the account fail with an auth code (`push_channel_operations_total{outcome="unauthorized_after_refresh"}` or `no_tokens`), and pushes for its channels stop once the channels expire. See [push channel renewal failure](push-channel-renewal-failure.md); nothing there needs action beyond the reconnect below.
- Accounts due within a day, as the owner role on the staging database (IDs and times only):

```sql
SELECT id, status, reauth_by FROM connected_accounts
WHERE provider = 'google' AND oauth_mode = 'testing' AND status <> 'disconnected'
  AND reauth_by < now() + interval '1 day'
ORDER BY reauth_by;
```

## Immediate actions

1. **Who reconnects:** only the team member who owns the synthetic test account, signed in to the app as that account's synthetic user. Never connect a personal Gmail or Drive (mvp2/README.md §11).
2. Before a demonstration or an evaluation run, reconnect the accounts that will be used **the day before**, so `reauth_by` is a week ahead during the run.
3. On the Connections screen choose **Reconnect** for the Google account and grant every scope that was granted before (Calendar, Drive and Gmail). Unticking Gmail keeps Calendar connected but leaves the mailbox waiting in `reauth_required`.

## Diagnosis

- **Expired earlier than `reauth_by`:** the user changed the account's password (Google revokes tokens with Gmail scopes), revoked access in the Google account, or the account passed 100 refresh tokens for the client. Reconnecting is the fix in every case; record the reason in the staging notes.
- **Reconnected but still `reauth_required`:** the new grant lacks a scope a source needs. The connection lists `scopes_granted`; reconnect and tick the missing one.
- **Reconnected after a long gap:** if Gmail no longer accepts the stored history cursor (404), the first sync is a full resync of the selected labels, within the daily resync budget; it is expected, not an error.
- **The warning didn't appear:** check `reauth_by` is set (Testing mode only) and that the web app shows `reauth_warn_from`.

## Recovery and verification

1. After reconnecting, the account's status is `connected` and `reauth_by` is seven days ahead.
2. Sources stopped by the expiry resume from their stored cursors (`connection.reauthorized` in the audit log); messages, labels and the selection are as before.
3. The next sync of each source succeeds (`sync_jobs`), and, where push is on, the Calendar, Drive and Gmail channels are opened again after it (`push_channels` with a new `active` row each); a test edit then arrives through push.
4. Record the date in the staging notes; set a reminder six days ahead.

## Escalation

- If reconnecting fails for every account, check the OAuth client and consent screen in the Cloud console (test users list, at most 100, and the client's redirect URI) before anything else.
- The weekly reauthorization ends only when the app is verified for `gmail.readonly` and published (MVP 5 scope); until then it is expected operation, not an incident.
