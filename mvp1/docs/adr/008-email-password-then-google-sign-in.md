# 008 — Email and password in MVP 1; Google Sign-In in MVP 2, separate from connector authorization

| Field | Value |
|---|---|
| Status | Accepted (reserved by SDS Table 25; implemented with AU1) |
| Date | 2026-12-13 |
| Deciders | rayyanfaisal475207, zarshamwaleed |
| Workstream | Platform |
| Related | SRS REQ-4.1-15, SEC-08; Test Plan TC-4.1-07; SDS C03; `mvp2/README.md` §7.2 (`google_identity`), §8 AU1, §15 (risk "Google Sign-In mixed up with connector consent"); SDS review decision OI-08; ADR 002 (database roles and RLS) |

## Context

- MVP 1 signs people in with email and password only (argon2id, lockout, server-side sessions, CSRF double-submit). Google Sign-In was moved to MVP 2 by the SDS review (OI-08).
- The product already talks to Google as a **connector** (Calendar, Drive, Gmail). Each connector has its own OAuth client configuration, its own incremental consent and its own encrypted tokens. A person signing in with Google must not, by doing so, grant any of those: mixing identity and data access is the risk listed in §15, and REQ-4.1-15 says sign-in grants no connector scope.
- Linking a Google account to an existing account by email alone would let anyone who controls a Google account with that address take over the Autonoetic account (for example an address that changed owner, or a provider that reports an unverified address).

## Decision

1. **Email and password stay the primary method.** Google Sign-In is an alternative way into the same account, never a replacement: an account keeps its password, and Google can be unlinked only when a password exists.
2. **OpenID Connect authorization-code flow with PKCE (S256), `openid email profile` only.** No `access_type=offline`, no `include_granted_scopes`, no refresh token requested or kept. The token endpoint's access token is discarded; only the ID token is used.
3. **A separate OAuth client configuration** (`AUTONOETIC_GOOGLE_SIGNIN_CLIENT_ID` / `_SECRET` / `_ISSUER` / `_REDIRECT_URI` / `_FLOW_KEY`), distinct from the connector client. Calendar, Drive and Gmail still start from Sources with their own consent.
4. **The ID token is checked in full:** RS256 only (no `none`, no HMAC), signature against the provider's JWKS (fetched from discovery, cached), issuer equal to the configured issuer (Google's bare `accounts.google.com` accepted), audience equal to the sign-in client (and `azp` when several audiences), expiry and not-before with 30 s leeway, nonce equal to the one sent, `email` present and `email_verified` strictly `true`.
5. **Flow state lives in a sealed cookie, not the database.** `/auth/google/start` returns the authorization URL and sets an AES-256-GCM sealed, HttpOnly, SameSite=Lax cookie scoped to `/api/v1/auth/google`, valid 10 minutes, holding state, nonce, PKCE verifier, intent and the return path. The callback must present the same state (login-CSRF binding). A second sealed cookie (15 minutes) carries a verified identity to the sign-up or link step.
6. **A separate identity table**, `google_identity` (issuer, subject, verified email, linked_at, last_sign_in_at), keyed on `(issuer, sub)`, one per user, under RLS. It has no token columns. The pre-authentication lookup and the Google sign-up go through `SECURITY DEFINER` functions, like the password lookup (ADR 002).
7. **No linking by email alone.**
   - A known `(issuer, sub)` signs in.
   - An unknown subject whose verified email belongs to an existing account is asked for **that account's password** (counted towards lockout) before Google is linked.
   - Linking from Settings needs the password first, then a Google round trip completed by the same signed-in session.
   - An unknown subject with an unknown email goes through the same product-terms consent as email sign-up before the account exists.
8. **Rate limits and audit.** A dedicated route class `auth_google` (SEC-08, per IP before sign-in, per user after). Every sign-in, sign-up, link, unlink and rejected token is audited with its reason; tokens and email addresses are never written to the audit log.
9. **A mock OIDC provider** (`tools/mock-providers`, discovery, JWKS, authorize, token, and forged, expired, wrong-audience, wrong-issuer, wrong-nonce, unverified-email and `alg: none` tokens on request) serves CI, the integration suite and local runs. Real Google is proved on staging with a synthetic account.

## Alternatives considered

| Option | Why not chosen |
|---|---|
| Reuse the connector OAuth client and ask for Calendar/Drive/Gmail scopes at sign-in | Exactly the confusion REQ-4.1-15 forbids: one click would grant data access, and revoking sign-in would revoke data access. |
| Link to an existing account when the Google email matches | Account takeover through a recycled or unverified address. The password step costs one prompt, once. |
| Google as the only sign-in method | Ties every account to Google, breaks offline and synthetic test accounts, and is out of scope for MVP 2. |
| Implicit flow or ID token from the browser | No PKCE, token exposed to the page and its history; Google discourages it. |
| Keep flow state in a database table | Needs cleanup, a write before authentication, and its own RLS exception. A sealed, short-lived cookie bound to the browser does the same job. |
| Use a hosted identity broker (Auth0, Firebase Auth, Keycloak) | A new dependency, data processor and licence review for one provider; the flow is small enough to own and test. |

## Consequences

- Easier: people with a Google account sign in with one click; connector consent stays where it was, so Sources and its audits are unchanged.
- Harder: two sign-in paths to keep in step (lockout, sessions, audit); the flow key must be configured and rotated (rotation invalidates only flows in progress).
- Must be tested, and is: TC-4.1-07 against the mock provider (signed in, linked, no connector scope or token, Sources unchanged); forged, expired, wrong-audience, wrong-issuer, wrong-nonce, unverified-email and `alg: none` tokens rejected; login CSRF (state mismatch) rejected; link only after the password; the isolation suite over the new table, functions and routes; the `auth_google` rate limit.
- Open: the staging proof with a synthetic Google account and real browser cookie behaviour (SameSite on the cross-site return) is checked on staging (REMAINING_WORK_PLAN Z6).
