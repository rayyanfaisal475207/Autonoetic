# 002 — Browser-extension tooling and layout

| Field | Value |
|---|---|
| Status | Accepted |
| Date | 2026-11-27 |
| Deciders | zarshamwaleed |
| Workstream | Platform |
| Related | Main plan *Technology Decisions* ("TypeScript MV3 with the team-selected reproducible bundler"); `extension/EXTENSION_IMPLEMENTATION_PLAN_FINAL.md` decisions D21, D22, D25; module M00 |

## Context

The main plan fixes only TypeScript and Manifest V3 for the extension and leaves the bundler and libraries to the team. The extension needs:

- multi-entry builds (service worker, popup, options, onboarding, an injected extractor);
- a generated manifest with a least-privilege permission set;
- reproducible installs;
- unit tests that can fake the `chrome.*` APIs.

## Decision

- **Location:** `mvp1/apps/extension/`, with its own `package.json` (ADR 001 layout; CODEOWNERS already lists the path).
- **Language and platform:** TypeScript (strict, plus `noUncheckedIndexedAccess` and `exactOptionalPropertyTypes`) on Chrome Manifest V3, with `minimum_chrome_version` 120.
- **Build:** WXT 0.21 (Vite 8) with `@wxt-dev/module-react`. The fallback, if WXT becomes unsuitable, is Vite + `@crxjs/vite-plugin` with the same folder layout.
- **UI:** React 19 + Tailwind CSS 4, the same stack as the web app.
- **Packages:** npm with an exact-pinned `package-lock.json` and `npm ci`; Node.js 24 LTS pinned in `.nvmrc` (WXT needs Node ≥ 22).
- **Tests:** Vitest 4.1, the version WXT's test plugin and fake browser are built for. Playwright for end-to-end tests arrives in M04.
- **Lint:** ESLint 10 + `typescript-eslint` 8. TypeScript is pinned to 6.0.x, because `typescript-eslint` supports TypeScript below 6.1 only.
- **Environments:** WXT modes map to environments: `development` / `production` → `local` (mock backend at `http://127.0.0.1:8790`); `staging` and `pilot` require `AUTONOETIC_API_ORIGIN` (https). The API origin is the only per-environment value in the bundle.
- **Stable development ID:** the manifest `key` (public key in `config/dev-extension-key.json`) pins the development extension ID `jbmbojfpioapmohcmcncpefdggpmknnf`, so the OAuth redirect `https://jbmbojfpioapmohcmcncpefdggpmknnf.chromiumapp.org/` never changes. The private key stays out of git. Pilot builds omit `key`, because the Chrome Web Store assigns its own ID; the backend must register both redirect URLs.
- **Quality gates:**
  - `check:manifest` compares the built manifest with `tests/manifest/approved-permissions.json`;
  - `scan:bundle` rejects secrets, remote code, `eval` and `new Function`;
  - both run in `extension-ci`.

## Alternatives considered

| Option | Why not chosen |
|---|---|
| Plain Vite + CRXJS | Kept as the fallback; less built-in support for MV3 entrypoints, zipping and a fake browser for tests |
| Plasmo | Heavier framework conventions; less control over the generated manifest |
| Hand-written manifest + esbuild | More custom build code to maintain; no dev reload |
| Vitest 5 | WXT 0.21's test plugin targets Vitest 4 |
| TypeScript 7 | Not yet supported by `typescript-eslint` |
| pnpm | Adds a tool; npm with a lockfile is already reproducible |

## Consequences

- **Permission changes are deliberate:** any manifest permission change needs a matching edit to `approved-permissions.json`, so it shows up in review.
- **Windows tests:** a lower-case drive-letter shell (`d:\`, as VS Code opens it) makes Vitest load twice and fail. `npm test` runs through `scripts/run-vitest.mjs`, which starts Vitest from the real path. Run tests with `npm test`, not `npx vitest`.
- **Automated browser tests use Chromium:** branded Google Chrome ignores `--load-extension`, so automated tests use Playwright's Chromium. Manual testing uses Chrome stable through *Load unpacked*.
