# Runbook — Email digest

| Field | Value |
|---|---|
| Owner | Muhammad Rayyan Faisal (`rayyanfaisal475207`) |
| Backup owner | Zarsham Waleed (`zarshamwaleed`) |
| Applies to | MVP3 M3-14: the `email_digest` scheduled job (`autonoetic/email/digest.py`), `GET`/`PUT /api/v1/digest`, the `digest_settings` table, the operator's SMTP relay |
| Last walked through | 2026-12-31, against the mock SMTP relay (`tests/integration/test_digest.py`) and the queries below on a local PostgreSQL; not yet with a real relay |

The in-app feed is the required channel. The digest is optional: once a day, at 18:00 in the user's zone, the user's new unread suggestions and goal check-ins go out as one email, titles only. It goes only to the account's own address, and only once Google has verified that address. The job runs on the maintenance worker like every scheduled job ([scheduler.md](scheduler.md)).

## Turn it on or off

There are two switches, and both must be on:

1. **The operator's relay.** Set the SMTP settings below on the `api`, `worker` and `maintenance-worker` services, then recreate them with `up -d`. A plain `restart` keeps the old environment. The API needs them to show the switch as available; the workers need them to send. With `AUTONOETIC_SMTP_HOST` or `AUTONOETIC_SMTP_FROM` empty, the switch shows as unavailable and no email is ever sent. Emptying them turns the digest off for everyone, and each user's own choice is kept for later.
2. **The user's switch.** Settings → Email digest in the web app, or `PUT /api/v1/digest` with `{"enabled": true}`. The API answers 412 when the relay is not configured or the address is not verified. Turning it on starts from that moment: nothing older is ever emailed. Each change writes an audit event, `digest.enabled` or `digest.disabled`.

To stop one user's digest without changing their choice (for example while a relay problem is investigated), pause that user's `email_digest` job ([scheduler.md](scheduler.md), "Pause or resume a user's jobs").

## SMTP settings

| Setting | Default | Meaning |
|---|---|---|
| `AUTONOETIC_SMTP_HOST` | empty | The relay's host name. Empty: the digest is off. |
| `AUTONOETIC_SMTP_PORT` | `587` | `587` for STARTTLS, `465` for TLS |
| `AUTONOETIC_SMTP_SECURITY` | `starttls` | `starttls`, `tls`, or `none`. `none` is refused at start-up unless `AUTONOETIC_ENVIRONMENT` is `local` or `test`. |
| `AUTONOETIC_SMTP_USERNAME` | empty | Log in only when set |
| `AUTONOETIC_SMTP_PASSWORD` | empty | A secret: keep it in `.env` or the deployment's secrets, never in the repository |
| `AUTONOETIC_SMTP_FROM` | empty | The sender, e.g. `Autonoetic <digest@example.org>`. Empty: the digest is off. |
| `AUTONOETIC_SMTP_TIMEOUT_S` | `20` | Seconds before a connection or reply times out |

They are in `mvp1/.env.example` and passed to the three services by `infra/compose/compose.yaml` (`x-smtp-env`). The certificate is checked against the system's trust store for both `starttls` and `tls`.

## Read a user's digest state

As the owner role (on the local stack, from `mvp1/`: `docker compose --env-file .env -f infra/compose/compose.yaml --profile proactivity exec postgres psql -U autonoetic -d autonoetic`):

```sql
SELECT enabled, enabled_at, last_digest_date, last_status, last_sent_at, last_error, updated_at
FROM digest_settings WHERE user_id = '<user id>';

SELECT scheduled_for, status, attempts, outcome, finished_at
FROM scheduled_job_runs WHERE user_id = '<user id>' AND job_kind = 'email_digest'
ORDER BY scheduled_for DESC LIMIT 14;
```

No row in `digest_settings` means the user never turned it on.

`last_status` is about the day in `last_digest_date` (the user's local date):

| `last_status` | Meaning |
|---|---|
| `sending` | The day was claimed and the mail handed to the relay. If it stays `sending`, the worker stopped after the relay accepted the mail but before it recorded it. That day gets no second email, and the items go in the next day's digest. |
| `sent` | Sent. `last_sent_at` is when. |
| `failed` | The relay refused or could not be reached. `last_error` says why (next table). |

The run's `outcome` says what the job decided:

| `outcome` | Meaning |
|---|---|
| `sent` | One email sent |
| `relay_off` | The worker has no `AUTONOETIC_SMTP_HOST` or `AUTONOETIC_SMTP_FROM` |
| `off` | The user's switch is off (or was never turned on) |
| `inactive` | The account is not active |
| `unverified` | The account's address is not verified (see below) |
| `already_sent` | Today's digest was already sent, or is `sending` |
| `nothing_new` | Nothing eligible since the last one |
| `DigestSendError` (status `queued` or `failed`) | The send failed; `last_error` in `digest_settings` has the cause |
| `late` (status `missed`) | The scheduler was down for more than 6 h past 18:00; no digest that day |

## `last_error` codes

`last_error` is the class name of the error, never the relay's text.

| `last_error` | Likely cause | What to do |
|---|---|---|
| `SMTPAuthenticationError` | Wrong `AUTONOETIC_SMTP_USERNAME` or `AUTONOETIC_SMTP_PASSWORD` | Fix the secret and recreate the services |
| `SMTPNotSupportedError` | The relay does not offer STARTTLS on this port | Use `tls` on 465, or the relay's STARTTLS port |
| `SSLError`, `SSLCertVerificationError` | TLS on a non-TLS port, or a certificate the host does not trust | Check port and mode; the relay's certificate must be valid for `AUTONOETIC_SMTP_HOST` |
| `SMTPSenderRefused` | The relay will not send as `AUTONOETIC_SMTP_FROM` | Use a sender the relay allows (its domain, SPF and DKIM) |
| `SMTPRecipientsRefused` | The relay refused the user's address | Check the relay's log for that recipient; nothing to change in the app |
| `SMTPDataError` | The relay refused the message (size, policy, a temporary `4xx`) | Read the relay's log; temporary codes clear on retry |
| `SMTPConnectError`, `SMTPServerDisconnected`, `ConnectionRefusedError`, `TimeoutError`, `gaierror` | The relay cannot be reached or dropped the connection | Check the host name, port, firewall and that the relay is up |
| `DigestSendError` | A check in the app stopped the mail before it left: `AUTONOETIC_SMTP_FROM` has no address, or the message would have gone to anyone but the account holder | Fix `AUTONOETIC_SMTP_FROM`. The second case is a bug: escalate |

## A failed send and its retry

1. The job records `failed` and the error in `digest_settings`, then fails the run. The scheduler puts the run back to `queued` and sends it again after 300 s, up to 5 attempts in all ([scheduler.md](scheduler.md)).
2. Each new attempt sees that the day was `failed`, not `sent`, so it claims the day again and sends. At most one email per day reaches the user, however many attempts fail first.
3. After 5 failed attempts the run is `failed` for good. Nothing is lost: the items have no email receipt, so they go in the next day's digest if they are still unread (the 20 newest; older ones wait for the day after).
4. After fixing the cause, to send today's digest now instead of tomorrow, make a manual `email_digest` run for the user ([scheduler.md](scheduler.md), "Re-run a missed or failed job safely"). If today's digest was already sent, it answers `already_sent` and sends nothing.

Each item sent gets an `email` receipt with status `sent` (`delivery_receipts`), so it is never emailed twice. Each digest sent writes an audit event, `digest.sent`, with item and group counts only.

## Why a user gets no digest

Go down this list; the run's `outcome` usually names the answer.

1. **The relay is not configured** (`relay_off`): the settings above are missing on the worker. The web app shows the switch as unavailable.
2. **The switch is off** (`off`): the user never turned it on, or turned it off. Only the user turns it on.
3. **The address is not verified** (`unverified`): the account's address counts as verified only when the user has linked Google Sign-In (Settings → Sign-in methods) **with the same address** as the account. A password-only account, or one linked to a Google account with another address, gets no digest. The fix is the user's: link the matching Google account.
4. **Nothing was eligible** (`nothing_new`). Only these go in a digest:
   - suggestions and goal check-ins (briefings and other feed items never do);
   - written after the switch was turned on;
   - still unread at 18:00, and neither withdrawn nor archived: an item the user read in the app before then is left out;
   - not in an earlier digest;
   - for a suggestion, every source item it rests on still active, and its source still allowed for proactive use (a disconnected or excluded source takes its suggestions out).
5. **Already sent today** (`already_sent`), or the day is stuck at `sending` (see above).
6. **The job did not run:** it is paused, the scheduler was down past the 6 h grace (`missed`), or the account is not active (`inactive`). See [scheduler.md](scheduler.md).
7. **It was sent but not seen** (`sent`, with `last_sent_at` set): check the relay's log for delivery and the user's spam folder. Digests carry `Auto-Submitted: auto-generated` and no reply address.

## Escalation

- A digest sent to any address other than the account's own, or carrying a body, quoted source text or another user's item, is a high-severity incident: empty `AUTONOETIC_SMTP_HOST` on every service to stop all mail, then follow the incident process. The code re-checks every message before it leaves (`check_only_to_holder`), so `DigestSendError` from that check is a bug report, not a user problem.
- Relay failures lasting more than a day: users still have everything in the in-app feed; record it and fix the relay.
