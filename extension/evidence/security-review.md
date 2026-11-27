# Security review — Autonoetic browser extension (M29)

Plan §9.6 checklist, run on 2026-11-27 against branch `browser-extension`, Chromium 159, Node 24.

Each row names the check that proves it. "CI" means it runs on every change (`npm run verify`, the E2E suite, or both).

| # | Check | Result | Evidence |
|---|---|---|---|
| 1 | Manifest equals the approved set | ✅ Pass (CI) | `npm run check:manifest` compares the built manifest with `tests/manifest/approved-permissions.json` for local and pilot builds. Permissions are `storage, tabs, idle, alarms, identity, scripting, activeTab`. There is one host permission (the API origin) and optional `http(s)://*/*` only. `incognito: not_allowed`. There is no `content_scripts`, `externally_connectable` or `web_accessible_resources`. The readable-text extractor (M21) is a bundled file injected on demand, so it needs no new permission. |
| 2 | Bundle has no secrets, remote code or `eval` | ✅ Pass (CI) | `npm run scan:bundle` checks every built file, 13 in each of the local and pilot builds. CSP is `script-src 'self'`. The only injected code is the bundled `extractor.js`. |
| 3 | Router rejects foreign senders | ✅ Pass (CI) | Unit test "refuses requests that do not come from an extension page" (`src/background/main.test.ts`). E2E "web pages cannot reach extension storage" (`tests/e2e/storage.spec.ts`). |
| 4 | Tokens never reach UI or page contexts | ✅ Pass (CI) | Unit test "never returns a token to a UI page" (`main.test.ts`). The access token is kept only in `chrome.storage.session`, which is restricted to the worker (`restrictSessionStorage`). The refresh token is in `chrome.storage.local`, which only extension contexts can read, and is never returned by any request. |
| 5 | Canary suite green | ✅ Pass (CI) | Private pages leave no trace in requests, IndexedDB or `chrome.storage` (`privacy.spec.ts`, `sessions.spec.ts`), including with real events (`events.spec.ts`). No form or typed values reach extracted text (`extraction.spec.ts`, `login.html`). The review screens show nothing private (`activity.spec.ts`). |
| 6 | Sensitive parameters never sent | ✅ Pass (CI) | The normalizer drops tracking parameters and caps URLs with token-like parameters to metadata-only, origin and path (`src/core/normalize`, golden cases). E2E `token_param` canary (`privacy.spec.ts`). Only `scope` and `rule_version` of a local rule go on the wire (`events.test.ts`). |
| 7 | Controls apply without restart | ✅ Pass (CI) | Rule changes and pause apply to the very next event (`privacy.test.ts`). A rule tightened with 200 items queued sends none of them (`tests/perf/drills.spec.ts`). A page made private while being read stops being credited (`engagement.test.ts`) or extracted (`extract.test.ts`). |
| 8 | Dependency audit clean | ✅ Pass | `npm audit --registry=https://registry.npmjs.org`: **0 vulnerabilities**, both production only and all dependencies. The default mirror registry has no audit endpoint, so the audit uses the official registry. |
| 9 | Licences approved | ✅ Pass, pending team sign-off | Production dependencies use permissive licences only: MIT (`ajv`, `ajv-formats`, `react`, `react-dom`, `scheduler`, `tldts`, `tldts-core`), Apache-2.0 (`@mozilla/readability`) and ISC (`idb`). None is copyleft. |
| 10 | Backend validation, privacy re-check and isolation cover `/ext/v1` | ⏳ Open (backend) | Backend modules B1–B7. The extension side is covered: every payload is AJV-validated against `ext-contract 1.0.0` before it is queued, and the privacy decision is re-checked before every send. |

## Further findings from this review

| Finding | Severity | Status |
|---|---|---|
| Local-only test hooks (`test/*`) were present in pilot bundles. They were never registered, because a runtime flag kept them off. | Low | **Fixed.** Registration is now guarded by the build-time `ENVIRONMENT` constant, so staging and pilot bundles contain no test-hook code (checked: 0 occurrences in the pilot `background.js`). |
| Page access was checked for the host only, while the popup grants `<origin>/*` with the port. Pages on non-default ports were then never extracted. | Low (functional) | **Fixed** in M25. Both forms are checked. |
| E2E page access uses a temporary copy of the build whose manifest also grants `http://*.test/*`, because Playwright cannot accept Chrome's permission prompt. | Info | Accepted. Test harness only: the real manifest and `check:manifest` are unchanged. |
| `background.js` is about 627 kB, mostly the precompiled contract validators. | Info | Accepted. It loads once per worker start (worker heap 3.1 MB; popup ready in 99 ms p95; see `performance.md`). Splitting the validators is possible later. |

**Open high-severity findings: none.**

## Chrome facts (plan §13.2, A3)

Re-checked on Chromium 159 where they can be observed.

| Fact | Result |
|---|---|
| MV2 is disabled | Not observable here. The extension is MV3 only (`manifest_version: 3`), so it is unaffected either way. |
| The service worker stops after about 30 s idle | Design does not depend on the exact time. Nothing important lives only in memory, and repeated worker kills lose nothing (`drills.spec.ts`, `engagement.spec.ts`). |
| Minimum alarm period is 30 s | Chromium 159 reported a requested 0.1-minute period unchanged for this unpacked build, consistent with the 30 s minimum applying to packed extensions. All alarms here are 1 minute or longer, so they are unaffected. |
| Default idle detection interval is 60 s | The extension sets 60 s explicitly (`setDetectionInterval(60)`), so it does not rely on the default. |
| `launchWebAuthFlow` redirect is `https://<id>.chromiumapp.org/` | ✅ Observed: `https://jbmbojfpioapmohcmcncpefdggpmknnf.chromiumapp.org/`. |
| `incognito: "not_allowed"` is supported | ✅ The manifest loads with it, and the runtime reports `not_allowed`. |

Re-check these against Chrome's release notes before submitting to the Chrome Web Store (M30).
