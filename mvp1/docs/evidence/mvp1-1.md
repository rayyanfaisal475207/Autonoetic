# Evidence — MVP1 1 Account, consent and source foundation

| Field | Value |
|---|---|
| Epic | MVP1 1 — Account, consent and source foundation (mvp1/README.md §7) |
| Lanes | P (backend), E (screens) |
| Status | **Done**: backend and screens. The screens were added after MVP1 0 (see "Screens" below) |
| Recorded | 2026-11-25 |
| Final commit verified | `236f968` (backend), `429ea0a` (screens) |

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

## Screens (lane E, after MVP1 0)

| Commit | Module |
|---|---|
| `612e420` (MVP1 0) | Sign-in and registration (the exact product-terms text is sent and its hash stored) |
| `5a4e5cc` | **Sources:** every source with a per-purpose switch (`allow`/`deny`) next to "Effective now" from the API's `eligible` map, with a reason when not in use. **Settings:** profile (only changed fields are sent), sessions (this device, sign out one or all others) and consents (history; withdraw after a dialog that states the impact). **Withdrawn product terms:** a banner on every signed-in page, a "withdrawn" state instead of errors in data panels, and re-acceptance of the full terms in Settings → Consents. |
| `429ea0a` | Component tests and Playwright flows with axe |

| Check | Result |
|---|---|
| Component tests (Vitest) | 20 web tests and 6 client tests pass. Covered: deny updates to the server's recomputed eligibility; "allowed but blocked" stays *not used* with the reason (the UI never overrides the server); a failed toggle reports next to the switch and reverts; changed-fields-only `PATCH`; at least one language required; session sign-out; withdraw only after confirming; re-acceptance sends exactly the displayed terms; source consents named after their source. |
| Playwright with axe (stateful mock API) | 9 flows pass. **0 WCAG 2.2 AA violations** on Sources, Settings, the open withdraw dialog and the withdrawn state. |
| Against the real API in Docker (no mocks) | Register → Sources: deny chat, then reload, and the choice persists; allow again → Settings: time zone and Roman Urdu saved and kept after reload → withdraw the product terms → banner, and Sources shows the withdrawn state → accept again → Sources in use again. The audit log for that user: `account.registered`, `source.registered`, `session.created`, `source.permission_changed` ×2, `profile.updated`, `consent.granted` ×2, `consent.withdrawn`. Consent rows: v1.0 withdrawn, then v1.0 active. |
| GitHub CI on `429ea0a` | `mvp1-ci` passes, `web` job included (run 45621639869) |

Screen decisions:
- **Consent is accepted only where the full text is shown** (Settings → Consents), not from the banner, which links there.
- **The screens show eligibility; they never compute it.** The "Not used: …" reason only explains the API's decision using fields it returned.
- Permission switches are native checkboxes with `role="switch"`. The confirmation dialog is Radix `AlertDialog` 1.2.1.

## Still open

- **Not in this epic:** `Idempotency-Key` storage on mutating POSTs, password change and reset, and the account delete/export flows (MVP4 6).
- **Backfill:** users created before migration 0004 have no upload source. Only local test data is affected, and the next registration creates it automatically.
