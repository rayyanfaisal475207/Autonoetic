# Evidence — MVP1 1 Account, consent and source foundation

| Field | Value |
|---|---|
| Epic | MVP1 1 — Account, consent and source foundation (mvp1/README.md §7) |
| Lanes | P (backend), E (screens) |
| Status | **Backend done. Screens pending**: they depend on MVP1 0 (wireframes and the Next.js app), which hasn't started |
| Recorded | 2026-11-25 |
| Final commit verified | `236f968` |

## What was delivered

| Commit | Module |
|---|---|
| `92274f2` | `GET`/`PATCH /profile`: display name, IANA timezone, locale, preferred format, notification mode, quiet hours, critical opt-in, English and Roman Urdu language preferences. `GET /sessions` (current session marked), `POST /sessions/{id}/revoke`, `POST /sessions/revoke-others`. All changes are audited. |
| `19da86f` | Migration `0004_source_policy`: `source_permissions` and the single SQL eligibility rule (`product_consent_active`, `source_permitted`, `source_consent_withdrawn`, `source_eligible`). `PolicyEnforcer`. The "Uploaded documents" source is created at registration. `GET /sources`, `GET /sources/{id}`, allow and deny per purpose. `POST /consents` to grant or re-grant a consent. Data routes require product consent (403 `consent_required`). Contracts 1.1.0. |
| `236f968` | Forbidden-source, consent-withdrawal, profile and session tests. The OpenAPI-generated isolation check now covers the new routes. |

Already in place from F7: register, login, logout, `/me`, consent records and withdrawal, the audit trail, `AuthContext`.

## Done-when criteria (plan) → evidence

| Criterion | Evidence |
|---|---|
| Authentication tests pass | Register, login (same 401 for unknown email and wrong password), logout, session expiry and revocation, revoke-others keeping the current session |
| RLS suite green | Isolation suite passes, now including `source_permissions` and the session/source routes: another user's IDs return 404 |
| Consent withdrawal works | Withdrawing product consent: `/sources` returns 403 `consent_required` and `eligible_source_ids` is empty, while `/me`, `/profile`, `/consents` and `/sessions` keep working. Granting consent again restores access. A withdrawn source consent blocks that source until a new grant. |
| Forbidden-source access returns no evidence | `source_eligible` is false and `eligible_source_ids` excludes the source when: the purpose is denied, it's `permission_lost` or `deleting`, its data is `excluded` or `delete_requested`, its source consent was withdrawn, or it belongs to another user. Retrievers (MVP1 6) must filter through `eligible_source_ids`. |

## Verification

| Check | Result |
|---|---|
| Integration suites (isolation, foundation, connector contract, accounts/sources) against `postgres:16-alpine` | **84 passed** |
| Backend unit tests | 39 passed |
| Contracts tests; schemas regenerated for 1.1.0 | 56 passed; drift check clean |
| ruff, format check, mypy `--strict` | Clean |
| GitHub CI on `236f968` | `mvp1-ci` pass (run 45480515219), `commit-policy` pass (run 45480514953) |
| Compose stack in Docker | Migrate applied `0004_source_policy`. Register → 201; the upload source is listed and eligible for chat. Withdraw product consent → `/sources` 403 while `/profile` returns 200. Grant again → `/sources` 200. |

## Decisions and differences from the plan

- **Policy rules live in SQL** (`source_eligible` and its helpers), so the API, the retrievers (MVP1 6), the proactive gates (MVP1 10) and actions share one definition. They run as SECURITY INVOKER under RLS. MVP1 5's `retrieval_eligibility` will build on `source_eligible`.
- **"PolicyEnforcer middleware"** is implemented as FastAPI dependencies (`AuthDep`, `ConsentedDep`) plus the `PolicyEnforcer` class, not as ASGI middleware. Dependencies make the immutable `AuthContext` explicit in every route signature.
- **Consent withdrawal returns 403 `consent_required`** (a new error code, contracts 1.1.0). It doesn't reveal any resource's existence: it applies to every data route.
- **Default purposes:** chat, proactive and planning are allowed; actions and research export need an explicit opt-in.
- **Permission toggles** are body-less `POST …/permissions/{purpose}/allow|deny` routes, so the generated isolation check can call every route with a foreign ID.

## Still open

- **Screens** (planned commit `feat(web): add sign-up, sign-in, consent and sources screens`) after MVP1 0.
- **Not in this epic:** `Idempotency-Key` storage on mutating POSTs, password change and reset, and the account delete/export flows (MVP4 6).
- **Backfill:** users created before migration 0004 have no upload source. Only local test data is affected, and the next registration creates it automatically.
