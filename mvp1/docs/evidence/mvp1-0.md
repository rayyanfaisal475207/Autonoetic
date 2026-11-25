# Evidence — MVP1 0 UX design and web scaffold

| Field | Value |
|---|---|
| Epic | MVP1 0 — UX design and web scaffold (mvp1/README.md §7, adjustment A7) |
| Lane | E — Experience |
| Status | **Scaffold done; wireframes drafted and awaiting the team's review.** The plan's done-when has two halves: the web app builds and passes CI (met), and the wireframes are reviewed (open, a team decision) |
| Recorded | 2026-11-25 |
| Final commit verified | `612e420` |

## What was delivered

| Commit | Module |
|---|---|
| `0775740` | [Wireframes](../web/wireframes.md) for every MVP 1 screen the plan lists: onboarding, consent and sources; upload and processing status; calendar connection; chat with citations and abstention; evidence inspector; memory list and detail; suggestion card; settings and privacy; evaluation view; and the app shell. Each covers states (loading, empty, error, offline, abstention), the API it uses and accessibility notes, plus seven cross-screen rules. |
| `6f99b14` | Generated API client `packages/api-client`. The OpenAPI document is exported deterministically from the FastAPI app (`autonoetic.api.openapi_export`, with `--check`). Types come from `openapi-typescript`, and `createApiClient` is built on `openapi-fetch`: it sends cookies, adds an `Idempotency-Key` to every mutation, and maps errors to `ApiError` (RFC 9457 code) or `NetworkError`. |
| `612e420` | `apps/web`: Next.js 16 App Router, TypeScript, Tailwind v4 with shadcn/ui components, TanStack Query. Sign-in, registration (exact product-terms text), a guarded app shell and section placeholders tied to their epics. Panel loading and error states, offline banner, skip link. `/api` proxy and security headers. Vitest, Playwright and axe. CI `web` job, standalone Docker image, `web` service in the Compose `foundation` profile. |

## Done-when (plan) → evidence

| Criterion | Evidence |
|---|---|
| Wireframes reviewed | **Open.** Drafted in `docs/web/wireframes.md`, with a review table at the end for lanes E and I |
| Web app builds | `next build`: 11 static routes. Docker image (standalone, non-root) builds locally and in CI |
| Passes CI | `mvp1-ci` run 45616049160 on `612e420`: **web** (OpenAPI and client drift, ESLint, `tsc`, Vitest, build, Playwright and axe), python, isolation, contract-drift, docker-build (API and web) and secret-scan all pass. `commit-policy` passes. |
| ESLint, `tsc`, Vitest and Playwright in CI | All four run in the `web` job |
| Typed client generated with `openapi-typescript` | `packages/api-client/src/schema.d.ts` (32 paths). CI fails if `openapi.json` or the types drift from the routes |

## Verification

| Check | Result |
|---|---|
| API client tests (Vitest) | 6 passed: idempotency key only on mutations, caller key kept, cookies sent, data, problem → `ApiError`, network → `NetworkError` |
| Web component tests (Vitest and Testing Library, jsdom) | 10 passed. Sign-in returns to `next`, one message for any failed sign-in, no off-site redirects (`//`, `/\`, absolute URLs). Registration needs the terms and sends exactly the displayed text; taken email and weak password are explained, with `aria-invalid`. The 10-second slow message appears. Panel errors with retry show no raw server text. The offline banner toggles. |
| Playwright on the production build (API mocked in the browser) | 6 passed. A signed-out visitor goes to `/sign-in?next=` and comes back after sign-in. Home shows the name, the synthetic badge, the API status and the navigation. Sign-out returns to sign-in. Registration gating. Skip link is the first tab stop. An API outage shows a panel error with retry. |
| Accessibility (axe, tags wcag2a, wcag2aa, wcag21aa, wcag22aa) | **0 violations** on sign-in, registration and home |
| Docker `foundation` profile | The `web` container serves `/sign-in`, `/register`, `/` and `/robots.txt` (200) with `X-Content-Type-Options`, `Referrer-Policy`, `X-Frame-Options` and no `X-Powered-By`. Register and login through `:3000/api` → 201 and 204 with a first-party session cookie, and `/me` returns the user. In the desktop app's browser: signed in at `localhost:3000`, home shows "Welcome, Web Check", "Synthetic account" and "API ok · version 0.1.0 · local", and the navigation collapses into a menu at narrow width. |

## Decisions and differences from the plan

- **Versions.** Each package is pinned at the newest release at least two weeks old (cutoff 2026-11-11), with these exceptions:
  - **TypeScript 5.9.3, not 6 or 7:** `openapi-typescript` 7.13 needs TS 5, and typescript-eslint supports at most 6.0. TS 7 (the native compiler) is supported by neither.
  - **ESLint 9.39.5, not 10:** the plugins in `eslint-config-next` 16.4 (react, jsx-a11y, import) accept at most ESLint 9. npm marks ESLint 9 as out of support; move to 10 when `eslint-config-next` does.
  - **jsdom 28.1.0, not 31:** jsdom 29 and later need Node ≥ 22.13 or 22.22, and this machine runs Node 22.12. CI uses the latest Node 22.
- **`.npmrc` turns off automatic peer installs** (`legacy-peer-deps`). npm 11.0 crashes resolving Vitest's optional peer set. Every peer the workspace needs is listed explicitly, so nothing is lost.
- **Generated types keep defaulted fields optional** (`--default-non-nullable false`). Otherwise request bodies demand fields the API defaults, such as `data_class` at registration.
- **The browser talks only to the web origin.** Next.js rewrites `/api/*` to the API, so the session cookie is first-party. In Compose the Google OAuth callback therefore defaults to `http://localhost:3000/api/v1/connections/google/callback`. This fixes the host mismatch seen in the MVP1 7 Docker check. **Register this URI in the Cloud console.** Next.js fixes rewrites at build time, so the Docker image takes `AUTONOETIC_API_ORIGIN` as a build argument.
- **Every page is a client component.** The session and every datum come from the API with the browser's cookie, and nothing renders user data on the server. That is why every page prerenders as static.
- **Section pages are placeholders.** Each names the epic that builds it and its wireframe section. The screens on APIs that already exist come next:
  - Sources and Settings (MVP1 1);
  - Documents (MVP1 2 and 5);
  - Calendar (MVP1 7).
- **Playwright and Chromium:** the browser binaries are installed to `D:\DevCache\ms-playwright` locally (`PLAYWRIGHT_BROWSERS_PATH`), and CI installs Chromium with system dependencies.

## Still open

- **Wireframe review** by lanes E and I. Record the result in the review table in `docs/web/wireframes.md`.
- **Screens on the existing APIs** (lane E):
  - MVP1 1: sources, permissions, settings, sessions and consents;
  - MVP1 2 and 5: documents, upload and processing status, delete with verification;
  - MVP1 7: connections and sync status.
- **Later:** visual design pass; ESLint 10 when `eslint-config-next` supports it.
