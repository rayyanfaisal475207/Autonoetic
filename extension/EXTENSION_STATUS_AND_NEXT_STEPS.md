# Autonoetic Browser Extension — What Is Done and What Is Left

| | |
|---|---|
| Last updated | 28 November 2026 |
| Branch | `browser-extension` (last extension commit `42d39b1`, version 1.0.0) |
| Read with | [`EXTENSION_IMPLEMENTATION_PLAN_FINAL.md`](EXTENSION_IMPLEMENTATION_PLAN_FINAL.md) (the detailed plan) and [`ACCEPTANCE_CATALOGUE.md`](ACCEPTANCE_CATALOGUE.md) (the full tick list) |

**In one sentence:** the extension is built and tested. It cannot fully work yet only because the main Autonoetic backend it sends data to does not exist. Once the core project (MVP 1–3) is built, we build seven backend modules (B1–B7), connect the extension to them, and release.

---

## 1. Where the extension fits in the FYP

- The main implementation plan treats the extension as a **Must-Have engineering deliverable** built as an **independent workstream**. It is not part of the evaluated research claim.
- The plan has two backlog items for it:

| Main-plan epic | What it means | Status |
|---|---|---|
| **MVP4 4** — Complete extension independently | Build the extension against a mock backend | ✅ **Done** |
| **MVP4 5** — Integrate extension with backend | Build B1–B7 on the real backend and connect | ⏳ **Waits for the core project** |

- Until the backend exists, the extension talks to a **mock backend** (`mvp1/tools/mock-ext-backend`). The mock follows the same contract (`ext-contract 1.0.0`) the real backend must follow, so the extension itself should need almost no changes later.

---

## 2. What we have built (done)

All 31 extension modules (M00–M30) are built, tested and committed. Nothing has been pushed.

### What the extension does, in simple words

| Area | What it does |
|---|---|
| **Consent** | Collection is **off** after install. Nothing is collected or sent until the user signs in, reads what is collected, and presses Enable. Old browsing history is never imported. |
| **Sign-in** | Secure sign-in to the user's Autonoetic account (OAuth with PKCE). The access token stays inside the extension's background worker. |
| **Privacy** | Every page is decided **on the device first**: private (nothing kept), metadata only (address, title, time) or full (page text allowed). |
| | Banking, health, government ID, webmail, sign-in and local-network pages are private from the start. |
| | Users can add site and page rules, and pause at any time. Rules apply instantly. |
| | Rules coming from the web app can only make privacy **stricter** automatically. |
| **Visits** | One visit per page per 30 minutes; refreshes don't count again. Coming back later counts as a revisit. |
| **Reading time** | Counts only when the tab is active, the window is focused and the user is not idle. Capped at 30 minutes per visit. |
| **Events** | One event per visit. Each event has a fixed ID, so retries never create duplicates. Events wait until the visit ends, then are sent in batches with safe retries. |
| **Importance score** | Each page gets a 0–100 score from the user's goals, projects and interests (keywords), visits, reading time and Save. Every score comes with an explanation in words. |
| **Page text** | Read **only** from full-processing pages the user allowed, and only when they are important (score above 60) or saved. |
| | Never from forms, passwords or hidden parts. Capped at 100 KB. |
| | Unchanged or deleted text is never sent again. |
| **Save / Ignore / Delete** | From the popup. Each works once, even on a double click. Delete removes the page at once and it is never collected again. |
| **Review screens** (settings page) | **Activity:** everything collected and why. **Memory:** what the assistant remembers. **People:** "same person?" questions. **Delete:** one site, a period or everything. **Disconnect:** three choices. **Status:** every problem in plain words, with a safe button such as Retry or Sign in again. |
| **Deletion** | Deletes locally at once, then asks the account to delete. The user sees the status until it is "completed". |
| **Disconnect** | Three choices: stop only, stop and ignore what was collected, or stop and delete everything. Each is explained before it happens. |
| **Retention** | Local data is cleaned automatically: visits after 30 days, diagnostics after 7, queued text after 24 hours, deletion markers after 2 years. |

### Proof that it works

| Check | Result |
|---|---|
| Unit tests | 685 passing |
| Browser tests (real Chromium, against the mock) | 97 passing, including a full **privacy canary suite**: nothing private ever appears in what is sent or stored |
| Performance (targets from the plan) | background memory 3 MB (target 50 MB) · popup opens in ~100 ms (200 ms) · reading a page ~15 ms (150 ms) · 9.5 MB stored after 30 heavy days (20 MB) |
| Reliability drills | offline, worker crashes, revoked device, long server errors, rule tightened with 200 items queued, contract mismatch — all pass |
| Security review | No open high-severity finding. 0 known vulnerabilities in dependencies; all licences permissive. |
| Release zip | Version 1.0.0 builds and installs cleanly in a fresh browser profile |

Evidence files: [`evidence/security-review.md`](evidence/security-review.md), [`evidence/performance.md`](evidence/performance.md), [`evidence/reliability.md`](evidence/reliability.md), [`evidence/release-v1.0.0.md`](evidence/release-v1.0.0.md).

### How to run it today (with the mock backend)

From `mvp1/`:

```powershell
# 1. Mock backend (port 8790)
uv run --package mock-ext-backend python -m mock_ext_backend --port 8790
# 2. Test website with sample pages (port 8791), in another terminal
cd tools/ext-test-site; node server.mjs --port 8791
# 3. Build the extension, in another terminal
cd apps/extension; npm ci; npm run build
```

Then load `mvp1/apps/extension/.output/chrome-mv3` in Chrome: open `chrome://extensions`, turn on Developer mode, and choose **Load unpacked**.

| Command (in `mvp1/apps/extension`) | What it does |
|---|---|
| `npm run verify` | Contract check, lint, types, unit tests, build, manifest and bundle checks (run before every commit) |
| `npm run test:e2e` | All browser tests against the mock |
| `npm run test:perf` | Performance targets and reliability drills |
| `npm run zip` + `npm run check:zip -- <folder>` | Build the release zip and test it in a clean profile |

---

## 3. What is left (future work)

### 3.1 Why we must wait

The extension sends data to the backend's `/ext/v1` API. On the real backend, that API is seven modules, **B1–B7**. Each one plugs the extension into a part of the **core FYP backend**, and that core is not built yet: today only foundations F1 and F6 are done. So the order is:

```
Core project (Foundations → MVP 1 → MVP 2 → MVP 3)  →  B1–B7  →  release the extension
```

### 3.2 The seven backend modules, and what each needs first

| Module | What it does (simple) | Build it after this core work |
|---|---|---|
| **B1** Login and device tokens | "Connect this browser" page, tokens for the extension, revoking a device | **F7** security skeleton, **MVP1 1** accounts and consent |
| **B2** Receiving events | Accept visit batches, check privacy again, store each event once (works even if Neo4j is off) | **MVP1 2** ingestion; **MVP3 3** activity events |
| **B3** Settings and status | Goals as keywords for scoring, weights, rule sync, commands, Activity list, Status counts | **MVP3 1** goals (the rest can come earlier) |
| **B4** Processing page text | Accept text only for allowed visits, store each version once, chunk, embed and extract | **MVP1 3–4** parsing and extraction; **MVP2 1** identity candidates |
| **B5** Browser memory | Turn repeated reading into memories (temporary → possible interest → lasting); Memory tab endpoints | **MVP3 4** behaviour observations |
| **B6** People and conflicts | People matching through the core identity service, only safe merges, keep history; People tab endpoints | **MVP2 1–2** identity and conflicts |
| **B7** Deletion and disconnect | Delete from every store with zero leftovers, block re-collection, the three disconnect choices, retention jobs | **MVP1 5** deletion; **MVP4 6** retention and export |

**Optional early start (needs team approval, because the main plan places this at MVP 4):** after F7 and MVP1 1–3, build only **B1 + B2**. This shows real extension data in the database much earlier. B3–B7 must still wait.

### 3.3 Finishing checklist — do this when the core is ready

**Step 1 — Build B1–B7** in `mvp1/services/backend/autonoetic/` (`api/ext_v1/` and `extension/`), in order: B1 → B2 → B3 → B4 → B5 → B6 → B7. Each one must:

- pass the shared contract fixtures in `mvp1/packages/contracts-py/fixtures/ext/` (the same ones the mock passes);
- pass Schemathesis against the real `/ext/v1`;
- tick the "real backend" column in [`ACCEPTANCE_CATALOGUE.md`](ACCEPTANCE_CATALOGUE.md).

**Step 2 — Point the extension at the real backend (staging):**

```powershell
cd mvp1/apps/extension
$env:AUTONOETIC_API_ORIGIN = "https://<staging API address>"
$env:AUTONOETIC_WEB_APP_ORIGIN = "https://<staging web app address>"   # only if different from the API
npm run build:staging
```

**Step 3 — Run the extension's tests against staging as well as the mock.** Then run the six integration checks from the main plan:

- [ ] Events are accepted while Neo4j is turned off.
- [ ] Delete removes everything in PostgreSQL, Chroma, Neo4j and file storage (zero leftovers).
- [ ] Each disconnect choice gives the right result: `usable`, `excluded`, or `delete_requested` then `deleted`.
- [ ] One user's extension token can't send data for another user (403).
- [ ] Sending the same batch twice creates no duplicates.
- [ ] A metadata-only event carrying page text is rejected (422) and logged as a security event.

**Step 4 — Release:**

- [ ] Choose the **production** API address (and web app address) and build the zip: `$env:AUTONOETIC_API_ORIGIN="https://…"; npm run zip`, then `npm run check:zip`.
- [ ] Prepare the store items: icon, screenshots with **synthetic** data only, privacy policy URL, support email.
- [ ] Submit to the Chrome Web Store as **Unlisted**, using the texts in `mvp1/apps/extension/store/`. Keep the unpacked build as the fallback.
- [ ] Do one manual walkthrough on the release build (the list is in [`evidence/release-v1.0.0.md`](evidence/release-v1.0.0.md)).
- [ ] Record the team's approval in that file.
- [ ] Bump the version (for example 1.1.0) and update `mvp1/apps/extension/CHANGELOG.md` if anything changed during integration.

---

## 4. Important notes for whoever builds the backend

These rules are already built into the extension. The backend must match them.

1. **The contract is fixed.** `ext-contract 1.0.0` lives in `mvp1/packages/contracts-py` (`autonoetic_contracts.ext`). Build the real endpoints from it. Do not change it without a new contract version.
2. **The user comes from the token, never from the request body.** The backend must ignore any user or tenant ID sent by the extension.
3. **Privacy is decided first in the extension.** The backend may only make a decision **stricter**: re-check every event and reject page text on metadata-only events.
4. **Events have fixed IDs** (UUIDv7) and batches have an `Idempotency-Key`. A repeat must answer `duplicate` and store nothing new.
5. **Consent epoch:** reject events observed before the user's latest consent (`consent_epoch_stale`).
6. **Page text comes after its visit event.** Accept `POST /content` only for an accepted visit event with privacy `full`. Otherwise answer 409 `metadata_missing`. For deleted text, answer 409 `tombstoned`.
7. **Neo4j must never block anything.** Accepting an event needs only the PostgreSQL write.
8. **Commands must be per device.** A command such as `disconnect` must go only to the device it was meant for, never to a browser that connects later. Our tests found the mock gets this wrong: it keeps commands per account.
9. **Web app pages.** The extension links to `<web app>/memory` and `<web app>/identity` when the backend cannot show those reviews. The web app should have these pages, or tell us the real paths.
10. **Weights, bands and limits** come from `GET /config`, so they can be tuned and frozen centrally (MVP 5 freeze).

---

## 5. Things to decide before release

| Decision | Current assumption | Who decides |
|---|---|---|
| Production API address | Not chosen (we tested with a placeholder) | Team |
| Web app address | `http://localhost:3000` for local builds; otherwise the same address as the API | Team / web app owner |
| Build B1 + B2 early (before MVP 4)? | No; follow the plan unless the team approves | Team |
| Chrome Web Store account | Needed only at release (one-time fee) | Team |

---

## 6. Where things are

| What | Where |
|---|---|
| Extension code | `mvp1/apps/extension/` |
| Detailed extension plan (M00–M30, B1–B7) | `extension/EXTENSION_IMPLEMENTATION_PLAN_FINAL.md` |
| Tick list of every requirement | `extension/ACCEPTANCE_CATALOGUE.md` (63 done, 43 waiting for the backend or team approval) |
| Shared contract | `mvp1/packages/contracts-py/autonoetic_contracts/ext/`, schemas in `mvp1/packages/contracts-ts/schemas/` |
| Mock backend | `mvp1/tools/mock-ext-backend/` |
| Test website | `mvp1/tools/ext-test-site/` |
| Evidence (security, performance, reliability, release) | `extension/evidence/` |
| Store texts | `mvp1/apps/extension/store/` |
| Changelog | `mvp1/apps/extension/CHANGELOG.md` |
| CI | `.github/workflows/extension-ci.yml` |
