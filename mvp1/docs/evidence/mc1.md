# Evidence — MC1 Account and request security

| Field | Value |
|---|---|
| Epic | MC1 — Account and request security (mvp1/README.md §7, Phase 4) |
| Lane | P |
| SRS | REQ-4.1-04, REQ-4.1-05, SEC-07, SEC-08, SEC-09 |
| Status | **Done.** Lockout, sliding sessions, CSRF and Origin checks, security headers, rate limits and Idempotency-Key replay are built and tested. Limits and lockout numbers are provisional configuration. |
| Recorded | 2026-12-06 |
| Final commit verified | `9616bfa` |

## What was delivered

| Commit | Module |
|---|---|
| `0829953` | **Sign-in lockout and sliding expiry.** Migration `0018_sign_in_lockout` adds a failure counter, window start and lock time to `auth_identities`, changed only by `SECURITY DEFINER` functions, so the API role still cannot read hashes or counters. 10 failures within 15 minutes lock the account for 15 minutes (settings). A locked account gets the same 401 as a wrong password or an unknown email, the lock is audited once (`account.locked`), failures while locked do not extend it, and a successful sign-in clears the counter. `auth_resolve_session` now takes the session lifetime and moves `expires_at` forward on every use; `require_auth` renews the cookie (14 days, REQ-4.1-04). |
| `00a5f43` | **CSRF token and Origin check** (SEC-07). Unsafe requests that carry the session cookie need the double-submit token (readable `autonoetic_csrf` cookie echoed in `X-CSRF-Token`) and, when the browser sends one, an `Origin` or `Referer` from `AUTONOETIC_WEB_ORIGINS`; otherwise 403 `csrf_failed`. Sign-in and every authenticated request set the token; sign-out clears it. The generated API client, chat stream and upload send the header. Test clients and the evaluation harness echo the cookie, so the check is on in every test. |
| `3c19847` | **Security headers** (SEC-07). API: `Content-Security-Policy: default-src 'none'; frame-ancestors 'none'…`, `X-Frame-Options: DENY`, `nosniff`, `no-referrer`, same-origin opener and resource policies, HSTS where cookies are secure; refusals carry them too. Web: a per-request nonce-based CSP from `src/proxy.ts` (`script-src 'self' 'nonce-…' 'strict-dynamic'`, no framing, plugins or foreign form targets), pages rendered per request so Next.js applies the nonce, HSTS outside local and test. |
| `ef589d9` | **Rate limits** (SEC-08). Token buckets per route class (auth per client IP; upload, chat, connector sync, feedback and default per user), in Redis through an atomic Lua script so API processes share them; in memory in the test environment. Over the limit: 429 `rate_limited` with `Retry-After` and `retry_after_s`. Defaults are provisional (policy version 2026-12-06) and `AUTONOETIC_RATE_LIMITS` overrides them class by class. An unreachable limiter lets requests through with a warning. The client IP is the socket peer unless trusted proxy hops are configured. |
| `3e88910` | **Fix: harness rate limits.** The evaluation harness asks a world's questions back to back under a simulated clock, so the chat limit refused most of a DEV-01 replay (the two replays then scored differently). The harness now gives every route class a bucket no replay can empty; product limits are unchanged. |
| `7c64595` | **Idempotency-Key replay** (SEC-09). Migration `0019_idempotency_keys` (RLS per user). Every creating or mutating route the plan lists (documents and versions, document deletion, chat sessions and messages, consents and withdrawal, fact corrections and deletion, confirmations, feedback) claims the key before it runs. A 2xx response, streamed chat answers included, is stored when it finishes and replayed for 24 hours with `Idempotent-Replayed: true`; the same key for a different request gives 422 `idempotency_key_reused`; a request still running gives 409; a failed request releases the key. Uploads hash the parsed parts, so a retry with a new multipart boundary still replays. `/feedback` replays through the shared layer; its `client_event_id` uniqueness stays. |
| `df3ae89` | **Fix: upload files on replay.** When the check replays or refuses, the route never runs and FastAPI left the parsed upload's temporary files open; CI's isolation job caught the `ResourceWarning`. The check now closes the parsed form before answering. |
| `9616bfa` | **Fix: stored replies after deletion.** A stored response can quote documents, facts and events. Deleting a document or fact, excluding a disconnected source, denying a source purpose and withdrawing a consent now drop the user's finished stored responses in the same transaction, so a replay cannot return removed data (E12 = 0) or get past a withdrawn consent. Found in review before merge. |

## Done-when (§7) and verification

| Criterion | Result |
|---|---|
| TC-SEC-03: 403 without the CSRF token or with a foreign Origin | `test_csrf.py`: missing or wrong token, foreign Origin, `null` Origin and foreign Referer give 403 even with the token; the web origin and safe or signed-out requests pass |
| TC-SEC-03: 429 with `Retry-After` | `test_rate_limits.py`: per-user bucket gives 429 with `Retry-After: 1` and refills after a second; route classes are separate; sign-in limited per IP and a spoofed `X-Forwarded-For` gets no new bucket; two API apps share a Redis bucket; Redis down lets requests through |
| TC-SEC-03: an identical replay returns the stored response within 24 hours | `test_idempotency.py` and `test_answers.py`: replay of JSON, multipart upload and a streamed answer with nothing created again; reuse with another body or route 422; still running 409; abandoned claim taken over; failure releases the key; replay at 23 h 59 min, a fresh run after 24 h; keys are per user; document deletion, consent withdrawal and a denied purpose drop stored replies |
| Lockout tests, no account enumeration | `test_sign_in_lockout.py`: the tenth failure inside the window locks; failures outside it do not add up; unknown emails change nothing; locked, wrong and unknown answer identically; the API role cannot read the counters; sessions slide and the cookie is renewed |
| Header tests on the API and web | Unit `test_security_headers.py` (API, refusals, HSTS rule, docs page); web unit `security-headers.test.ts`; end-to-end test checks the CSP header and that sign-in causes no CSP violation |
| The isolation suite covers the new behaviour | `idempotency_keys` added to the fail-closed table list; every table still has RLS |
| E2E flows still pass with the CSRF header | Playwright **19 passed** on the production build (with the CSRF and header changes) |
| Tests | Backend unit **195**, integration **270 passed** (idempotency tests also with `ResourceWarning` as an error); eval harness 14 unit and **4** integration (DEV-01 two-replay check green after the harness fix); contracts 60; web lint, type check and **63** unit tests; API client 9; OpenAPI document unchanged |

## Decisions and differences from the plan

- **Sliding session expiry was added to MC1.** The audit missed REQ-4.1-04; it shares the session function with the lockout, so it went into the first commit.
- **The CSRF check applies only when the session cookie is present.** Sign-in and registration have no session to ride on; they are limited per IP instead. The Google OAuth callback is a `GET` and keeps its own `state` check.
- **The evaluation harness is not rate-limited in practice.** It is a machine client on a simulated clock; its stack configures buckets it cannot empty. Found by the harness's two-replay check before merge.
- **Rate limits fail open.** A Redis outage should not take the product down; it is logged. Lockout (in PostgreSQL) still protects sign-in.
- **`X-Forwarded-For` is not trusted by default.** Next.js only sets it when it is missing, so a client could choose its own IP. A deployment with a trusted reverse proxy sets `AUTONOETIC_FORWARDED_FOR_HOPS`.
- **Stored replies never outlive the data they show.** Any deletion or withdrawal drops the user's finished stored responses; the next retry runs under the new rules. Claims still running are kept, since the request making the change is usually one of them.
- **Only successful responses are stored for replay.** An error changes nothing, so a retry with the same key runs again, which also covers errors that a later action fixes (for example accepting the terms).
- **`Idempotency-Key` stays optional outside `/feedback`.** The web client always sends one; a request without it runs normally.
- **The web CSP keeps inline style attributes** (`style-src-attr 'unsafe-inline'`); they cannot run code, and UI libraries set them.

## Still open

- Rate-limit and lockout numbers are provisional; review them with real traffic in the pilot.
- Running the end-to-end tests here needed the installed Chromium build (Playwright's own build was not downloaded); CI installs its own.
