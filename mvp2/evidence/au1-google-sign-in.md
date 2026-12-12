# AU1 — Google Sign-In, separate from connector authorization

| Field | Value |
|---|---|
| Epic | AU1 (mvp2/README.md §8); SRS REQ-4.1-15, SEC-08; Test Plan TC-4.1-07; ADR 008 |
| Status | Built and tested against the mock identity provider; staging proof open (Z6) |
| Code | Branch `claude/rayyan-r1-google-signin-f90505` (from `mvp2/rayyan` @ `0cfc42f`): `befb0bb` mock provider, `36eeea4` database, `b3b65df` API, `eb308a6` web, and the commit holding this file. Not pushed, so no CI run yet |
| Data | Synthetic only: mock provider user `ayesha.signin@example.edu` (sub `mock-google-sub-0001`) and generated `*@example.edu` test accounts. No dataset or world used |

## What was shown

- **Continue with Google** on the sign-in and register pages. The API (`POST /auth/google/start`) returns the provider's authorization URL with `openid email profile`, PKCE S256, `state`, `nonce` and `prompt=select_account`, and sets a sealed, HttpOnly, SameSite=Lax flow cookie (10 minutes, path `/api/v1/auth/google`). No `access_type=offline` and no `include_granted_scopes`.
- **Callback** at `/auth/google/callback` posts `code` and `state` once to `POST /auth/google`. The API checks `state` against the cookie, exchanges the code with the verifier, and verifies the ID token in full: RS256 only, JWKS signature, issuer, audience and `azp`, expiry and not-before, nonce, and `email_verified` strictly `true`. Four outcomes:
  - `signed_in`: the Google subject is already linked. A normal session opens and the browser returns to a same-site `next`.
  - `signup_required`: a new person. They accept the same product terms as email sign-up, then `POST /auth/google/signup` creates the account. The account is synthetic, and the real-data gate is enforced.
  - `link_required`: the verified email already has an account. Google is linked only after that account's password (`POST /auth/google/link`), and failed attempts count towards lockout. There is no linking by email alone.
  - `linked`: the person linked Google from Settings. This needs the password first (`POST /auth/google/link/start`), then the same signed-in session completing the round trip within 10 minutes.
- **Settings → Sign-in methods** shows whether a password is set and the linked Google email with dates. Unlink needs the password, and is offered only when a password exists. The panel says that Google sign-in does not connect Calendar, Drive or Gmail.
- **No connector scope or token.** The sign-in client configuration (`AUTONOETIC_GOOGLE_SIGNIN_*`) is separate from the connector client. `google_identity` has no token columns. TC-4.1-07 checks that after a Google sign-up there is no `connected_accounts` row and no row in `secrets.oauth_tokens`. The provider was asked only for `openid email profile`, and no refresh token was issued. Sources still lists only uploads, and starting Calendar still goes through the connector client with its own Calendar scope.
- **Mock OIDC provider** in `tools/mock-providers`: discovery, JWKS, authorize (refuses scopes beyond `openid email profile`, missing PKCE or nonce), single-use code and token endpoint, and on request forged, expired, wrong-audience, wrong-issuer, wrong-nonce, missing-nonce, unverified-email and `alg: none` ID tokens.
- **Data**: migration `0031_google_identity` adds the table, which is unique on `(issuer, subject)` and on `user_id`. It has RLS for `app_rw`, no access for `eval_ro`, and column-limited `UPDATE`. Three `SECURITY DEFINER` functions back it: `auth_google_lookup`, `auth_register_google_user` and `auth_password_set`.
- **Rate limit**: new route class `auth_google` (capacity 20, 10 per minute), per IP before sign-in and per user after. Policy version `2026-12-13`.
- **Audit**: `session.created` (`method: google`), `account.registered` (`method: google`), `identity.google_linked`, `identity.google_unlinked`, and `auth.google_rejected` with its reason. No token or email address is written to the audit log, and a test checks this.

## Tests and runs

All runs were local, on 2026-12-13, on the branch tip (Windows 11, Docker Desktop). The branch is not pushed, so there is no CI run ID yet.

| Command (from `mvp1/`) | Result |
|---|---|
| `uv run ruff check …` and `uv run ruff format --check …` over the five packages | Pass |
| `uv run python -m autonoetic.projection.graph.cypher_lint` | Pass |
| mypy: backend `autonoetic` (228 files), contracts (13), mock providers (12), world generator (28), eval (43) | Pass, no issues |
| `pytest` in services/backend (unit) | 532 passed (includes `tests/unit/test_google_signin.py`: 21 test functions, 40 cases) |
| `pytest` in packages/contracts-py | 102 passed |
| `pytest` in tools/mock-providers | 86 passed (includes `tests/test_oidc.py`: 12 test functions, 24 cases) |
| `pytest` in tools/world-generator | 249 passed |
| `pytest` in eval | 76 passed |
| `pytest -m integration` in services/backend | 545 passed (includes `tests/integration/test_google_signin.py`: 12 test functions, 19 cases; and the AU1 additions to `test_isolation.py`) |
| `schema_export --check packages/contracts-ts/schemas` | Pass (contracts 1.5.0 unchanged) |
| `uv export … requirements.txt` then `git diff --exit-code` | Pass |
| `openapi_export --check ../../packages/api-client/openapi.json`; `npm run check --workspace @autonoetic/api-client` | Pass |
| `npm run lint`, `npm run typecheck` (web) | Pass |
| `npm test` (web, vitest) | 21 files, 134 tests passed (includes `google-sign-in.test.tsx`, 9 tests, and `sign-in-methods.test.tsx`, 4 tests, with axe checks) |
| `npm run build` (web) | Pass; `/auth/google/callback` built |
| `npm run e2e --workspace @autonoetic/web` (Playwright, Chromium) | 33 passed (includes `e2e/google-sign-in.spec.ts`, 4 tests, with axe checks) |

Not run on this branch: `pytest -m integration` in eval. That suite is unchanged by AU1 and was stopped to save memory and disk on a shared machine. It is run on the merged `mvp2/rayyan`.

## Metrics against targets

| Target (README §8 AU1 "Done when") | Result |
|---|---|
| TC-4.1-07 passes against the mock IdP: signed in and linked, no connector scope granted, Sources unchanged | Pass (`test_tc_4_1_07_google_sign_up_links_the_account_and_grants_no_connector_scope`) |
| Forged, expired and wrong-audience ID tokens rejected | Pass, plus wrong issuer, wrong or missing nonce, unverified email and `alg: none` (`test_bad_id_tokens_are_rejected_and_audited`, 8 cases; unit tests in `test_google_signin.py`) |
| Isolation suite covers the new routes | Pass: `google_identity` is in the empty-tenant tables. The unlink route is in the foreign-ID sweep. Added tests: identities never cross users, no token columns, closed to `eval_ro`, the definer lookup returns only the requested identity, and `auth_password_set` answers only for the signed-in user. `test_sign_in_methods_never_show_another_users_identity` also checks this |
| Web unit, axe and Playwright e2e for "Continue with Google" | Pass (counts above) |
| Staging proof with a synthetic Google account | **Open**: Z6 (Zarsham) |

## Found and fixed

- A sign-up attempt made while a link was pending cleared the pending cookie, so the following link attempt failed with 400 instead of asking for the password. Now sign-up clears that cookie only on 409.
- Compose passes an unset flow key as `""`, which would have crashed key derivation. An empty key is now treated as unset: a random key in local and test, and refused by the settings validator elsewhere.
- Integration tests left sockets open, because each app built its own HTTP client. The harness now shares one client and closes it.

## Open items

- **Staging proof (Z6, Zarsham):** a real Google client on staging with a synthetic Google account. It must check the cross-site return with the SameSite=Lax flow cookie in a real browser, Google's bare `accounts.google.com` issuer, and the consent screen showing only name and email.
- **Migration order:** `0031_google_identity` has `down_revision = "0029_identity"`. Re-point it to `0030_relationships_conflicts` (R4) when both are merged into `mvp2/rayyan`; the file says so.
- **`mvp1/CHANGELOG-API.md`** did not exist on this branch, so it is created here. If another module creates it too, merge the two entries.
- **Google branding:** the button is text only ("Continue with Google"). Google's branding guidelines (logo and colours) should be checked before a public pilot.
- `CONTRACTS_VERSION` unchanged: no new error codes or contracts.
