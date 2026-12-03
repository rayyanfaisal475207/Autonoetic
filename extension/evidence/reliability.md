# Reliability drills — Autonoetic browser extension (M29)

Run on 2026-11-27 with `npm run test:perf` (`tests/perf/drills.spec.ts`), against the mock backend in Chromium 159. Each drill prints a `DRILL {...}` line.

Long outages are compressed. A fault is queued for a set number of calls, and "Retry now" brings each backed-off attempt forward. This replays hours of backoff (30 s → 2 min → 8 min → 30 min → 60 min) in seconds, with the same attempt counts and the same final behaviour. In the drills that count attempts, the one-minute flush alarm is cleared first, so it cannot add an attempt of its own between two retries (changed 2026-12-03, after a slow CI container showed that race).

| Drill (plan M29) | What happened | Result |
|---|---|---|
| 2 h offline | 3 session events; 6 refused sends (`unavailable`); the worker was killed after the second, and all 3 events were still queued with none delivered. When the network came back, all 3 were delivered exactly once (3 delivered, 3 unique IDs), and every refusal came before the first success. | ✅ |
| Repeated worker kills | The worker was killed after each of 5 page visits, once the visit was stored and its event queued (as Chrome stops an idle worker; a hard kill in the middle of handling a tab event would lose that event, which Chrome never does). All 5 sessions were kept, and all 5 events were delivered once each (5 unique IDs). | ✅ |
| Revoked device / refresh token | With the device revoked in the account, the extension signed out, removed unsent items, and showed "This browser was disconnected" with "Sign in again". Privacy rules were unchanged. | ✅ |
| 30 min of 500s | 5 attempts with `server_error`, then the item stopped retrying (`failed`, attempts bounded at 5). "Could not be sent" was shown with "Retry now". After recovery, Retry delivered it exactly once. | ✅ |
| A rule tightened with 200 items queued | 200 session events queued, then the site was made private: **0** requests sent and the queue was emptied (privacy re-check before sending). | ✅ |
| A contract mismatch | `contract_unsupported`: "Update required" was shown, nothing more was sent (only the refused request reached the mock), and the 2 queued events were kept for an updated version. | ✅ |

Related drills in the regular E2E suite:

- a worker stopped in the middle of a flush retries with the same IDs, bytes and idempotency key (`events.spec.ts`);
- every mock fault shows its own message and safe action (`status.spec.ts`);
- a disconnect made offline completes when the account is reachable (`disconnect.spec.ts`).

**All drills pass.**
