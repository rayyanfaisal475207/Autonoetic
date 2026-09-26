# Autonoetic Browser Extension — Implementation Plan

| Field | Value |
|---|---|
| Governing scope | `Autonoetic_Browser_Extension_Scope_Specification.docx` (26 Sep 2026) — referred to below as **the extension spec** |
| Backend contract | `ext-contract 1.0.0`, as defined in `Autonoetic_Updated_Implementation_Plan.md` → *Browser-Extension Integration* |
| Workstream | Platform (extension client and contract), with Data (backend processing) for the backend modules |
| Relationship to the main plan | Independent workstream. Developed against a versioned mock backend from Pre-MVP Foundation 6; integrated with the real backend at MVP 4 (backlog items MVP4 4–5). Outside the formal evaluated research claim unless separately approved. |
| Prepared | 27 September 2026 |

This plan does not change the extension spec. It turns the spec into buildable modules, fixes the implementation choices the spec deliberately left open (§27), and defines the tests that prove each spec requirement. Where the plan adds something the spec does not state, it is marked **Plan decision** so the team can review it.

---

## 1. What the extension must achieve

The extension is a **privacy-first selective memory collector** (spec §1, §30). It must:

1. Collect nothing until the user signs in, reviews the collection rules and explicitly enables collection. No browser history from before enablement is ever read.
2. Decide locally, for every page, whether it is **private**, **metadata-only** or eligible for **full processing** — before anything is scored or transmitted.
3. Measure visits and active engagement without double-counting refreshes, idle tabs or background tabs.
4. Compute a transparent 0–100 importance score and send readable page text only for important pages the user allows (or explicitly saves).
5. Hand evidence to the Autonoetic backend, which owns identity, memory, conflicts, deletion and graph projection.
6. Give the user pause, site/page rules, review, Save/Ignore/Delete, deletion and three disconnect choices — all effective without a browser restart.

### 1.1 Non-negotiable invariants (tested on every build)

| ID | Invariant | Spec source |
|---|---|---|
| INV-1 | While paused, or before consent, the extension transmits **zero** events and stores **zero** new activity. | §5, §7.1, §24 |
| INV-2 | A page resolved as **private** produces **zero** stored or transmitted data (no URL, no title, no hash). | §7 |
| INV-3 | A **metadata-only** page never transmits readable page text. | §7, §24 |
| INV-4 | Readable text is transmitted only with a current full-processing decision **and** eligibility (score ≥ 61 or explicit Save). | §10, §11 |
| INV-5 | No password, form value, cookie, token, credential or keystroke is ever read. | §3.2, §20.1 |
| INV-6 | Backend or relevance signals can never make a privacy decision less restrictive. | §7.1 |
| INV-7 | Retries cannot create duplicate visits, content records or memories. | §9, §21 |
| INV-8 | The extension never writes to PostgreSQL, ChromaDB or Neo4j and never depends on Neo4j. | main plan boundary invariants |

These map to the main plan's zero-tolerance safety invariants: a single failure blocks a release.

---

## 2. Implementation choices (answers to spec §27)

The spec lists these as implementation choices, not scope questions. Each is a **Plan decision**; changing one later needs only a plan update, not a scope change.

| Spec §27 item | Decision | Reason |
|---|---|---|
| Manifest version and Chrome APIs | **Manifest V3** (MV2 is disabled in current Chrome — verified 26 Sep 2026). APIs: `tabs`, `windows`, `idle`, `alarms`, `storage`, `identity`, `scripting`, `activeTab`. No `history`, `cookies`, `webRequest`, `webNavigation` or `debugger`. | Least privilege (spec §22). `tabs` gives URL/title for metadata mode without host permissions. |
| Host permissions | Only the Autonoetic API origin is a required host permission. Page access (`https://*/*`, `http://*/*`) is an **optional** host permission requested only when the user enables Full Processing for the first time, or when they Save a page (covered by `activeTab`). | Spec §5: request permissions only when the selected mode needs them. Metadata-only users never grant page access. |
| Incognito | Manifest `"incognito": "not_allowed"`. | Stronger than Chrome's default (user can't enable it by mistake); matches the main plan's incognito exclusion. |
| Repository structure and build | TypeScript, **WXT** (Vite-based MV3 framework) with React for popup/options UI. Fallback if WXT is unsuitable: plain Vite + `@crxjs/vite-plugin`. | Handles MV3 manifest generation, multi-entry builds and dev reloading; the UI stack matches the web app. |
| Code location | Main monorepo `apps/extension/` (main plan repository layout). If development starts in this documentation repository first, use `extension/app/` with the same internal layout and move it with `git mv` when the monorepo exists. | One layout either way; history preserved. |
| Endpoint names and schemas | `ext-contract 1.0.0` exactly as in the main plan (§4 below). Review-surface endpoints are a proposed additive **1.1.0** (§4.3). | The contract is shared with the backend and frozen early. |
| URL normalization and unsupported pages | Rules in §6 (module EXT-M09). | Deterministic `url_id`. |
| Active-tab and inactivity detection | `tabs.onActivated`, `tabs.onUpdated`, `windows.onFocusChanged` and `chrome.idle` (detection interval 60 s, the documented default). Active time counts only when the tab is the active tab of the focused window **and** idle state is `active`. | No content script needed for engagement; works in metadata-only mode. |
| Readable-text extraction | `@mozilla/readability` injected with `chrome.scripting.executeScript` into eligible pages only. Payload cap 100 KB of text (contract value). | Mature, well-understood article extraction; runs only when needed. |
| Embeddings local or backend | **Backend.** v1 scoring uses keyword-set relevance computed locally against `GET /scoring-context`; the backend computes embeddings after content is accepted. Local embeddings are future work (spec §26). | Keeps the bundle small and avoids shipping a model in the browser. |
| Local queue, retries, batching, sync | Queue in IndexedDB; batch ≤ 50 events (contract limit); flush on 10 queued events or every 60 s via `chrome.alarms` (Chrome minimum 30 s — verified). Backoff: 30 s, 2 min, 8 min, 30 min, 60 min (5 attempts), then a visible failure. Queue cap 5,000 events; oldest metadata-only events expire first. | Survives service-worker termination (≈30 s idle — verified); bounded and visible (spec §21). |
| Operational-log and tombstone durations | Extension diagnostic log: 7 days, URLs hashed, never page text. Backend tombstones: the main plan's retention schedule (2 years or account lifetime, IDs/hashes only). | Short and justified (spec §18). |
| Performance targets | Provisional targets in §10.3, finalized after the Phase 9 profiling run. | Spec §23: targets set after profiling. |
| Team owners, milestones, review, release approval | Platform workstream owns the extension client and contract; Data owns backend modules EXT-B2–B7. Phase gates in §7; git discipline and release approval in §11. | Aligned with the main plan's workstreams. |

---

## 3. Architecture

### 3.1 Components inside the extension

```mermaid
flowchart LR
  subgraph Browser["Chrome (MV3)"]
    TAB[Tab / window / idle events] --> OBS[EXT-M05 Navigation observer]
    OBS --> NORM[EXT-M09 URL normalizer and page classifier]
    NORM --> PRIV{EXT-M07 Privacy engine<br/>local hard gate}
    PRIV -->|private or paused| DROP[Drop: nothing stored]
    PRIV -->|metadata-only / full| MEAS[EXT-M10 Session and engagement]
    MEAS --> IDN[EXT-M11 Event identity and dedupe]
    IDN --> SCORE[EXT-M12 Importance scorer]
    SCORE -->|score 61+ and full, or Save| EXTR[EXT-M13 Readable-text extraction]
    SCORE --> Q[(EXT-M02 IndexedDB queue and activity log)]
    EXTR --> Q
    Q --> SYNC[EXT-M06 Transport and sync]
    UI[EXT-M08 / M16 Popup and options UI] --> PRIV
    UI --> FB[EXT-M14 Feedback]
    FB --> Q
    CMD[EXT-M15 Config and commands] --> PRIV
    DEL[EXT-M17 Deletion and disconnect] --> Q
  end
  SYNC -->|HTTPS, ext-contract| API[Autonoetic /ext/v1]
  API --> BE[EXT-B1–B7 backend modules]
  BE --> PG[(PostgreSQL canonical)]
  PG -.outbox.-> CH[(ChromaDB)]
  PG -.outbox.-> NEO[(Neo4j, optional)]
```

### 3.2 Runtime model (MV3 constraints)

- **Service worker** (`background.ts`) holds all logic. It can be terminated after about 30 s idle (verified), so it keeps **no state in memory that matters**:
  - durable state: `chrome.storage.local` (settings, rules, tokens, consent) and IndexedDB (activity log, queue, tombstone cache);
  - per-tab working state: `chrome.storage.session` (active-tab timer starts, current session IDs), rebuilt on wake.
- **Timers** use `chrome.alarms` (≥ 30 s), never `setTimeout` for anything longer than a single event handler.
- **Content scripts are not declared statically.** Readability is injected only into eligible tabs, with `scripting.executeScript`.
- **Popup and options pages** read state through a typed message API to the service worker; they never read tokens.

### 3.3 Local data model

| Store | Key | Contents | Retention |
|---|---|---|---|
| `storage.local: consent` | — | `state`, `consent_epoch`, `consent_version`, `starting_mode`, `account_hint` | Until disconnect |
| `storage.local: rules` | — | Privacy rules list, `rule_version`, starter private-site list state | Until deleted by the user |
| `storage.local: auth` | — | Refresh token, device ID, token family; access token held in `storage.session` only | Cleared on disconnect or revoke |
| `storage.local: config` | — | `config_version`, weights, bands, lifecycle display settings, contract version | Replaced on sync |
| `storage.session: tabs` | tab ID | Active timer start, current `visit_session_id`, last normalized URL | Browser session |
| IndexedDB `activity` | `url_id` + `visit_session_id` | Visit counts, capped engagement, score components, privacy level, processing state | 30 days (raw activity, spec §18) |
| IndexedDB `queue` | `event_id` | Pending metadata/content/feedback events, attempts, next retry time | Until sent, or expiry (metadata 30 days; content 24 h) |
| IndexedDB `tombstones` | `url_id` / `content_version_id` | Items the user deleted, to block automatic re-extraction | Mirrors the backend tombstone period |
| IndexedDB `diag` | sequence | Diagnostic events with hashed URLs only | 7 days |

No `unlimitedStorage` permission is requested (main plan: storage use is minimized; expansion needs a separate justification).

---

## 4. Backend contract used by the extension

### 4.1 `ext-contract 1.0.0` (frozen at Pre-MVP Foundation 6)

Taken unchanged from the main plan:

| Endpoint | Used by module |
|---|---|
| OAuth: `launchWebAuthFlow` → `/ext/v1/oauth/authorize`; `POST /ext/v1/oauth/token` (PKCE); `POST /ext/v1/devices/register-check` | EXT-M03 |
| `GET /ext/v1/compat` | EXT-M03, EXT-M15 |
| `POST /ext/v1/events:batch` (≤ 50) | EXT-M06 |
| `POST /ext/v1/content` | EXT-M13 |
| `GET /ext/v1/scoring-context` (ETag) | EXT-M12 |
| `POST /ext/v1/feedback` | EXT-M14 |
| `GET /ext/v1/config`, `PUT /ext/v1/privacy-rules` | EXT-M15 |
| `GET /ext/v1/commands`, `POST /ext/v1/commands/{id}/ack` | EXT-M15, EXT-M17 |
| `POST /ext/v1/deletions`, `GET /ext/v1/deletions/{id}` | EXT-M17 |
| `GET /ext/v1/status` | EXT-M06, EXT-M16 |

Event fields, content-event fields, result semantics and retry classification are exactly as defined in the main plan. JSON Schemas live in `packages/contracts` (`ext-contract/1.0.0/*.json`) with `additionalProperties: false`.

### 4.2 Error handling summary

| Response | Extension action |
|---|---|
| per-event `accepted` / `duplicate` | Remove from queue |
| per-event `rejected`, `retryable = false` | Drop; record a visible local failure |
| 401 | Refresh token once, retry once |
| 403 `device_revoked` / `consent_withdrawn` | Stop collection; purge queue; show state |
| 409 `contract_unsupported` | Stop sending; show "update required" |
| 409 `tombstoned` (content previously deleted) — proposed additive code, §4.3 | Drop; add to local tombstone cache |
| 413 / 422 | Split batch, or drop the offending event (non-retryable) |
| 429 / 5xx / network | Backoff schedule (§2); visible failure after 5 attempts |

### 4.3 Proposed additive contract `ext-contract 1.1.0` — REQUIRES TEAM APPROVAL

The extension spec §19 requires **activity review, memory review and identity review surfaces in the extension**, but `ext-contract 1.0.0` has no endpoints for them. This plan proposes these **additive** endpoints (a minor version; 1.0.0 clients keep working):

| Endpoint | Purpose | Spec |
|---|---|---|
| `GET /ext/v1/activity?cursor=` | Server view of accepted items: source, time, privacy level, score, processing state | §19 activity review |
| `GET /ext/v1/memory?tier=temporary\|possible_interest\|durable` | Browser-derived memory items with evidence, confidence and correction state | §19 memory review |
| `POST /ext/v1/memory/{id}` `{action: save \| ignore \| delete \| correct}` | Memory actions from the extension | §15, §19 |
| `GET /ext/v1/identity-reviews` / `POST /ext/v1/identity-reviews/{id}` `{decision: same \| different \| not_sure}` | Ambiguous-person review | §13, §19 |
| `409 tombstoned` result code on `POST /content` | Re-extraction prevention signal | §16 |

**Fallback if not approved:** the extension's review screens deep-link to the equivalent web-app pages (the backend already exposes memory and identity review for the web app). The spec requirement is then met through the web app, and the plan records that decision.

---

## 5. Module overview

Modules are the unit of work, review, testing and **commit** (§11). IDs are stable task references.

| Module | Name | Spec phase | Depends on | Owner |
|---|---|---|---|---|
| EXT-M00 | Contract schemas, fixtures and acceptance test catalogue | 0 | — | Platform |
| EXT-T1 | Mock extension backend (`tools/mock-ext-backend`) | 0 | M00 | Platform |
| EXT-T2 | Test site and Playwright harness | 0 | M01 | Platform |
| EXT-M01 | Scaffold, manifest, build and CI | 0 | — | Platform |
| EXT-M02 | Local storage layer (IndexedDB + storage) with migrations | 1 | M01 | Platform |
| EXT-M03 | Authentication, device registration, compatibility | 1 | M00, M02, T1 | Platform |
| EXT-M04 | Consent, onboarding and collection state machine | 1 | M02, M03 | Platform |
| EXT-M05 | Navigation and tab observer | 1 | M01, M04 | Platform |
| EXT-M06 | Event queue, transport and sync | 1 (hardened in 9) | M00, M02, M03 | Platform |
| EXT-M07 | Privacy rule engine | 2 | M02, M09 | Platform |
| EXT-M08 | Privacy controls UI (popup + settings) | 2 | M07 | Platform |
| EXT-M09 | URL normalization and page classification | 2–3 | M01 | Platform |
| EXT-M10 | Sessions, engagement, recency and revisits | 3 | M05, M09 | Platform |
| EXT-M11 | Event identity and deduplication | 3 | M06, M10 | Platform |
| EXT-M12 | Scoring context and importance scorer | 4 | M10, M11, M15 | Platform |
| EXT-M13 | Selective readable-content extraction | 5 | M07, M12 | Platform |
| EXT-M14 | Feedback: Save, Ignore, Delete | 5–6 | M06, M07, M13 | Platform |
| EXT-M15 | Configuration sync and command channel | 2–6 | M03, M06 | Platform |
| EXT-M16 | Review surfaces: activity, memory, identity, failures | 6–7 | M06, M14, contract 1.1 (or web-app fallback) | Platform |
| EXT-M17 | Deletion, disconnect and local retention | 8 | M06, M15, B6 | Platform |
| EXT-M18 | Hardening, performance and release | 9 | all | Platform |
| EXT-B1 | Backend `/ext/v1` API, auth and device tokens | 1 (mock first) | core auth | Platform |
| EXT-B2 | Event validation and canonical ingestion | 1–3 | B1, core canonical schema | Data |
| EXT-B3 | Content processing pipeline | 5 | B2, core parsing/extraction | Data |
| EXT-B4 | Browser memory lifecycle engine | 6 | B3, core world-state | Data |
| EXT-B5 | Identity, relationship and conflict handling for browser evidence | 7 | B3, core identity (C12), world-state (C13) | Data |
| EXT-B6 | Deletion cascade, tombstones and disconnect states | 8 | B2–B5, core deletion (C29) | Data |
| EXT-B7 | Retention jobs and sync status | 8 | B2, B6 | Data |

```mermaid
flowchart TD
  M00[M00 contract] --> T1[T1 mock backend]
  M01[M01 scaffold] --> T2[T2 test harness]
  M01 --> M02[M02 storage]
  M02 --> M03[M03 auth]
  T1 --> M03
  M03 --> M04[M04 consent]
  M04 --> M05[M05 observer]
  M02 --> M06[M06 queue and sync]
  M03 --> M06
  M01 --> M09[M09 URL normalization]
  M09 --> M07[M07 privacy engine]
  M07 --> M08[M08 privacy UI]
  M05 --> M10[M10 sessions and engagement]
  M09 --> M10
  M10 --> M11[M11 identity and dedupe]
  M06 --> M11
  M06 --> M15[M15 config and commands]
  M11 --> M12[M12 scoring]
  M15 --> M12
  M12 --> M13[M13 content extraction]
  M07 --> M13
  M13 --> M14[M14 feedback]
  M14 --> M16[M16 review surfaces]
  M15 --> M17[M17 deletion and disconnect]
  M16 --> M18[M18 hardening and release]
  M17 --> M18
  B1[B1 ext API] --> B2[B2 ingestion] --> B3[B3 content pipeline] --> B4[B4 memory lifecycle]
  B3 --> B5[B5 identity and conflicts]
  B4 --> B6[B6 deletion and disconnect]
  B5 --> B6 --> B7[B7 retention and status]
```

---

## 6. Module specifications

Each module lists its purpose, the spec requirements it covers, its design, deliverables, tests and done criteria. Test IDs are referenced by the traceability matrix in §9.

### EXT-M00 — Contract schemas, fixtures and acceptance catalogue (Phase 0)

- **Purpose:** freeze the extension ↔ backend contract and the test scenarios before any browser code exists (spec §25 Phase 0).
- **Covers:** spec §20, §20.1; Phase 0 gate.
- **Deliverables:**
  - JSON Schemas: `metadata-event`, `content-event`, `feedback-event`, `batch-result`, `scoring-context`, `config`, `privacy-rules`, `command`, `deletion-request`, `status`, `error`.
  - Fixture set `contracts/fixtures/ext/`: private, paused, metadata-only, full-processing, Save-on-private (permission prompt), oversized content, forbidden field (e.g. a `password` key), duplicate batch, stale consent epoch, revoked device.
  - The acceptance catalogue (§9) as a checklist file in the repository.
- **Tests:**
  - T-M00-01 every fixture validates (or deliberately fails) against its schema;
  - T-M00-02 schemas reject unknown fields (`additionalProperties: false`);
  - T-M00-03 no schema contains a field named like password, cookie, token, credential or form value (lint).
- **Done:** schemas tagged `ext-contract-v1.0.0`; the backend and extension both import them; the Phase 0 gate passes.

### EXT-T1 — Mock extension backend (Phase 0)

- **Purpose:** let the extension be built and tested without the real backend (main plan: `tools/mock-ext-backend`).
- **Design:** FastAPI app importing the contract package. Deterministic scripted scenarios. Fault injection by header or scenario file: 401, 403 `device_revoked`, 409 `contract_unsupported`, 409 `tombstoned`, 413, 422, 429 with `Retry-After`, 500, added latency, connection drop. `GET /_inspect` returns every received request body; `POST /_reset` clears it.
- **Tests:**
  - T-T1-01 each fault scenario returns the documented status and body;
  - T-T1-02 `/_inspect` records exactly what was sent (used by the privacy tests).
- **Done:** runs with one command in CI and locally.

### EXT-T2 — Test site and Playwright harness (Phase 0)

- **Purpose:** deterministic pages for end-to-end tests of real browser behaviour.
- **Test pages** (a local static site served during tests):
  - `article.html` (long readable article), `short.html`, `spa/` (pushState navigation);
  - `login.html` (password form), `bank.test` (sensitive-category host via hosts mapping);
  - `inject.html` (text telling an AI to change settings), `huge.html` (> 100 KB of text);
  - `pdf/doc.pdf`, `changing.html` (content changes between loads), `iframe.html`, `?token=` URLs.
- **Harness:** Playwright with a Chromium persistent context loading the unpacked build (`--load-extension`), plus the mock backend. Helpers: `enableCollection(mode)`, `setRule(scope, level)`, `advanceIdle()`, `inspectSent()`, `killServiceWorker()`.
- **Tests:** T-T2-01 harness smoke test loads the extension and reaches the popup.
- **Done:** the E2E job runs in CI (Linux, with a virtual display).

### EXT-M01 — Scaffold, manifest, build and CI (Phase 0)

- **Purpose:** a buildable MV3 extension with least-privilege permissions and quality gates.
- **Design:**
  - WXT + TypeScript (strict) + React for UI entries (`popup`, `options`, `onboarding`).
  - Manifest (generated): `manifest_version: 3`; background service worker (module); `permissions: [storage, tabs, idle, alarms, identity, scripting, activeTab]`; `optional_host_permissions: [https://*/*, http://*/*]`; `host_permissions`: the Autonoetic API origin only; `incognito: not_allowed`; extension-page CSP `script-src 'self'; object-src 'self'`.
  - Environment config: API origin per build (`dev`, `staging`, `pilot`); **no secrets in the bundle**.
  - CI: lint (ESLint), typecheck, unit tests (Vitest), contract tests (AJV), build, bundle scan (no API keys, no remote code, no `eval`), **manifest permission diff check** (fails if permissions change without the `ext-permission-change` PR label), E2E (Playwright).
- **Tests:**
  - T-M01-01 the built manifest equals the approved permission set;
  - T-M01-02 the bundle contains no secret patterns or remote script URLs;
  - T-M01-03 the extension loads in Chromium with no console errors.
- **Done:** an `ext-v0.1.0` build that loads and shows "Collection off".

### EXT-M02 — Local storage layer (Phase 1)

- **Purpose:** typed, versioned local persistence that survives service-worker restarts (§3.3).
- **Design:** `idb` wrapper with a schema version and upgrade functions; typed accessors for `storage.local` and `storage.session`; a single `purgeAll()` used by disconnect/delete; every write goes through this module (no direct `chrome.storage` calls elsewhere — lint rule).
- **Tests:**
  - T-M02-01 upgrade from each previous schema version preserves data;
  - T-M02-02 state survives a forced service-worker restart (E2E `killServiceWorker()`, then re-read);
  - T-M02-03 `purgeAll()` leaves every store empty;
  - T-M02-04 the expiry job removes records past retention (fake clock).
- **Done:** all later modules use it.

### EXT-M03 — Authentication, device registration and compatibility (Phase 1)

- **Purpose:** bind the browser to the correct Autonoetic account without trusting any client-supplied tenant ID (spec §5 step 2, §20, §22).
- **Design:**
  - `chrome.identity.launchWebAuthFlow` with PKCE (S256) and `state` against `/ext/v1/oauth/authorize`; redirect `https://<extension-id>.chromiumapp.org/cb` (verified format).
  - Token exchange sends `install_id`, `ext_version`, `contract_version`.
  - Access token (15 min) kept in `storage.session`; refresh token (30 days, rotating) in `storage.local`. Refresh on 401 once; on refresh failure → `signed_out`.
  - `GET /compat` on startup and every 6 h; an unsupported contract → "update required", and sending stops.
  - The connected account's email is shown in the popup so the user can confirm the right account (spec §5 step 2).
- **Tests:**
  - T-M03-01 PKCE verifier/challenge correctness (unit);
  - T-M03-02 a state mismatch aborts sign-in;
  - T-M03-03 refresh rotation; reusing an old refresh token → signed out (mock backend enforces family revocation);
  - T-M03-04 403 `device_revoked` stops collection and purges the queue;
  - T-M03-05 409 `contract_unsupported` stops sending and shows the banner;
  - T-M03-06 no token value appears in any message sent to popup/options pages.
- **Done:** sign-in, sign-out and revoke work end to end against the mock backend.

### EXT-M04 — Consent, onboarding and collection state machine (Phase 1)

- **Purpose:** collection stays off until informed, explicit enablement (spec §5; main plan: no collection before consent).
- **State machine:**

```mermaid
stateDiagram-v2
  [*] --> installed_off
  installed_off --> signed_in: sign-in succeeds
  signed_in --> reviewing: onboarding opened
  reviewing --> enabled: user picks starting mode, reviews private-site list, presses Enable
  reviewing --> signed_in: user leaves onboarding (stays OFF)
  enabled --> paused: Pause
  paused --> enabled: Resume
  enabled --> stopped: Disconnect (any of 3 choices)
  paused --> stopped: Disconnect
  stopped --> reviewing: Re-enable (new consent epoch)
```

- **Onboarding content (spec §5):**
  - what metadata may be collected, and when page text may be processed;
  - what is never collected (INV-5);
  - the three privacy levels;
  - the starting mode choice (Metadata Only or Full Processing — **neither preselected**);
  - the private-site review list;
  - the connection test.
- **Starter private-site list — Plan decision:** onboarding step 4 ("reviews the private-site controls") presents a starter list of categories set to Private: banking/payments, health, government ID, sign-in/authentication pages, webmail, `localhost` and private IP ranges. The user can remove any entry. This applies the core spec's "default to no collection or metadata-only" to the most sensitive sites without any AI classification (core spec §6.4 forbids LLM privacy classification of raw pages).
- **Consent epoch:** set at the moment of Enable. Every event carries it, and the backend rejects events older than the epoch. Re-enabling creates a new epoch and never back-fills the disabled period (spec §17).
- **Permissions:** choosing Full Processing triggers the optional host-permission prompt. If declined, the mode falls back to Metadata Only and the UI says so.
- **Tests:**
  - T-M04-01 fresh install → zero events for 10 browsing actions (E2E + `/_inspect`) — **INV-1**;
  - T-M04-02 leaving onboarding without pressing Enable → still zero events;
  - T-M04-03 no mode is preselected;
  - T-M04-04 declining host permission → Metadata Only, no content ever sent;
  - T-M04-05 events carry the consent epoch; visits before the epoch never appear;
  - T-M04-06 re-enabling after a stop sends nothing from the stopped interval.
- **Done:** Phase 1 consent gate evidence.

### EXT-M05 — Navigation and tab observer (Phase 1)

- **Purpose:** turn browser tab events into candidate observations, without content scripts.
- **Design:** listeners on `tabs.onUpdated` (URL and title changes, including pushState navigations), `tabs.onActivated`, `tabs.onRemoved`, `windows.onFocusChanged` and `idle.onStateChanged`. Each candidate is `{tab_id, window_id, url, title, at}`. Candidates go to the normalizer (M09) and privacy engine (M07) **before** anything is stored, and are ignored entirely unless the state machine is `enabled`.
- **Tests:**
  - T-M05-01 SPA pushState produces a new candidate with the new URL;
  - T-M05-02 a title-only update on the same URL is observed but creates no new visit (handled by M10);
  - T-M05-03 no listener stores anything while paused (unit with a fake browser);
  - T-M05-04 a closed tab ends the engagement interval.
- **Done:** candidates flow for all supported page types.

### EXT-M06 — Event queue, transport and sync (Phase 1; hardened in Phase 9)

- **Purpose:** reliable delivery of only already-authorized events (spec §21).
- **Design:**
  - Enqueue validated events (AJV against the contract schema) into IndexedDB.
  - Flush triggers: 10 queued events, the 60 s alarm, network regained, popup opened.
  - Batch ≤ 50; per-event results update the queue.
  - Backoff per §2; after 5 failed attempts the batch is marked `failed` and shown in the popup with a "Retry" control.
  - **Before every send:** re-check the consent state and the current privacy decision of each queued item. Items made stricter by a rule change are purged (spec §21); expired items are dropped.
  - Nothing is queued while paused or for private pages (enforced upstream and re-asserted here).
- **Tests:**
  - T-M06-01 offline → events queue; online → delivered once;
  - T-M06-02 service worker killed mid-flush → no loss and no duplicates (idempotent `event_id`) — **INV-7**;
  - T-M06-03 429 with `Retry-After` honoured; 5xx backoff follows the schedule (fake clock);
  - T-M06-04 a stricter rule added while items are queued → incompatible items purged before the next send;
  - T-M06-05 queue cap reached → oldest metadata-only events dropped first, and the user is told;
  - T-M06-06 content items expire after 24 h unsent;
  - T-M06-07 every sent body validates against the contract (AJV inside the transport).
- **Done:** Phase 1 transport evidence; hardened again in M18.

### EXT-M07 — Privacy rule engine (Phase 2)

- **Purpose:** the local hard gate (spec §7).
- **Rule model:** `{id, scope: site|page, pattern (normalized), level: private|metadata_only|full, origin: user|starter_list|web_app, rule_version}`. Site rules match the registrable domain (via `tldts`) and its subdomains; page rules match the exact normalized URL.
- **Resolution order (spec §7.1)** — the first step that applies decides:
  1. Paused → collect nothing.
  2. Explicit private **page** rule.
  3. Explicit private or blocked **site** rule.
  4. Explicit page or site **metadata-only** rule.
  5. Explicit page or site **full-processing** rule.
  6. The user's default mode for unmatched sites.
- **Conflict rule:** if two rules at the same step disagree, the more restrictive wins until the user changes one (spec §7.1). Rules received from the backend or web app can only add restriction automatically; a less restrictive remote rule is held as "pending your confirmation" (INV-6).
- **Unsupported pages** (from M09) always resolve to `private`.
- **Output:** `{level, rule_ref: {scope, rule_id, rule_version}}`, attached to every event (contract field `privacy_rule_ref`).
- **Tests:**
  - T-M07-01 table-driven test of every precedence combination (all 6 steps × all levels);
  - T-M07-02 property test: adding any rule never makes a URL's decision less restrictive, unless it is a user-authored less restrictive rule at a higher-precedence step;
  - T-M07-03 a remote less-restrictive rule is not applied automatically;
  - T-M07-04 private page → zero bytes sent and zero local rows (E2E + `/_inspect`) — **INV-2**;
  - T-M07-05 pause/resume takes effect immediately, without a restart;
  - T-M07-06 subdomain matching and `tldts` edge cases (co.uk, github.io).
- **Done:** Phase 2 privacy gate evidence (with M08).

### EXT-M08 — Privacy controls UI (Phase 2)

- **Purpose:** user control over collection (spec §7.2, §19).
- **Popup:**
  - collection status and Pause/Resume;
  - the current page's privacy level and the rule that decided it;
  - quick actions: "Don't collect this site", "Don't collect this page", "Metadata only here", "Allow full processing here";
  - Save / Ignore / Delete (enabled in Phases 5–6);
  - a link to settings.
- **Settings page:** default mode; lists of private, metadata-only and full-processing sites/pages with removal; starter-list review; "What was collected and why" (M16).
- **Accessibility:** keyboard operable; visible focus; status never conveyed by colour alone.
- **Tests:**
  - T-M08-01 each quick action creates the correct rule, and the current page's state updates instantly;
  - T-M08-02 removing a rule re-evaluates the current tab;
  - T-M08-03 axe accessibility checks on popup and settings;
  - T-M08-04 current-page state shows one of: private, metadata-only, eligible for processing, processed, queued, failed, not collected (spec §19).
- **Done:** Phase 2 gate evidence.

### EXT-M09 — URL normalization and page classification (Phase 2–3)

- **Purpose:** stable page identity without erasing meaningful differences (spec §8, §9).
- **Normalization rules (Plan decision; versioned as `norm_v1`):**
  1. Only `http` and `https` are supported. Everything else is **unsupported → private**: `chrome://`, `chrome-extension://`, `edge://`, `about:`, `file://`, `view-source:`, `data:`, `blob:`, `devtools:`, and the Chrome Web Store (where extensions cannot run).
  2. Lower-case scheme and host; convert internationalized hosts to punycode; drop default ports (80/443).
  3. Remove user-info (`user:pass@`) entirely.
  4. Remove the fragment, **except** hash-routes beginning with `#/` or `#!/` (SPA routes), which are kept.
  5. Remove tracking parameters: `utm_*`, `gclid`, `fbclid`, `msclkid`, `mc_cid`, `mc_eid`, `igshid`, `ref_src`.
  6. Remove sensitive parameters and mark the page as **sensitive-URL**: any name containing `token`, `auth`, `session`, `code`, `state`, `password`, `passwd`, `key`, `secret`, `signature` or `sig`. A sensitive-URL page is capped at Metadata Only, with the URL reduced to origin + path.
  7. Sort the remaining query parameters by name (stable); decode unreserved percent-encodings.
  8. Remove a trailing slash, except on the root path.
  9. `www.` is **not** removed (it can be a different site), but site rules match the registrable domain, so `www.example.com` and `example.com` share site rules.
- **`url_id`** = SHA-256 of the normalized URL (contract). It is never computed for private pages.
- **Page classes:**
  - `normal`;
  - `pdf_viewer` — metadata only; no content extraction in v1;
  - `sensitive_url`;
  - `unsupported`;
  - `login_form_suspected` — a password input is present. Checked only when a content script is already permitted; otherwise not checked.
- **Tests:**
  - T-M09-01 a golden table of ≥ 150 URL pairs (input → normalized) covering every rule above;
  - T-M09-02 property test: normalization is idempotent (`norm(norm(u)) == norm(u)`);
  - T-M09-03 unsupported schemes resolve to private;
  - T-M09-04 sensitive parameters never appear in any sent URL (E2E with `?token=` pages).
- **Done:** `norm_v1` frozen with the golden table.

### EXT-M10 — Sessions, engagement, recency and revisits (Phase 3)

- **Purpose:** reproducible behavioural signals without double-counting (spec §8).
- **Definitions (Plan decisions within the spec's rules):**

| Signal | Definition |
|---|---|
| Visit session | Starts at the first qualifying navigation to a normalized URL and lasts 30 minutes from its start. Further navigations to the same URL inside the window (refresh, back/forward, duplicate events) add no visit. |
| New-information event | Inside an open session, a new counted visit is allowed only if the page's `content_version_id` changes (full-processing pages) or its title changes (metadata-only pages). This is the "defined new-information event" of spec §24. |
| Active engagement | Seconds during which the tab is the active tab **and** its window is focused **and** the idle state is `active`. Idle (60 s detection), locked, background and unfocused time do not count. |
| Engagement cap | 1,800 s per visit session (spec: 30 minutes). |
| Revisit | A counted visit in a later session for the same `url_id`. A refresh inside a session is never a revisit. |
| Recency | Days since the last counted visit. Decay is applied **once**, inside the visit-frequency component (M12), and nowhere else (spec §8). |

- **Timer persistence:** the active-interval start is stored in `storage.session`, so a service-worker restart neither loses nor double-counts time. On wake, an interval with no heartbeat for > 2 minutes is closed at its last heartbeat (conservative).
- **Tests:**
  - T-M10-01 10 refreshes in 5 minutes → 1 visit;
  - T-M10-02 a revisit after 31 minutes → new session, `is_revisit = true`;
  - T-M10-03 45 minutes of active reading → engagement 1,800 s (capped);
  - T-M10-04 a background tab for 1 hour → 0 s;
  - T-M10-05 idle for 10 minutes on the active tab → idle time excluded;
  - T-M10-06 service worker killed during an interval → no time lost or duplicated beyond the 2-minute heartbeat rule;
  - T-M10-07 deterministic replay: a recorded event script produces identical signals on repeated runs (spec §8 measurement rule).
- **Done:** Phase 3 measurement gate evidence.

### EXT-M11 — Event identity and deduplication (Phase 3)

- **Purpose:** one event per meaningful occurrence (spec §9).
- **Design:**
  - `event_id` = UUIDv7 generated when the observation is committed locally, and reused on every retry.
  - One metadata event per visit session. Long sessions are checkpointed on the 60 s alarm, updating the same `event_id` until it is sent.
  - Content is identified by `content_version_id` = SHA-256 of the normalized readable text. If unchanged since the last accepted content event for that `url_id`, no new content event is created (reuse — spec §9).
  - A local tombstone cache blocks re-sending deleted `url_id`/`content_version_id`.
- **Tests:**
  - T-M11-01 retrying a batch never produces two events with different IDs for one visit;
  - T-M11-02 unchanged content → no second content event;
  - T-M11-03 changed content → new `content_version_id`;
  - T-M11-04 backend replay of the same batch → `duplicate` for every event (with EXT-B2).
- **Done:** Phase 3 dedupe evidence.

### EXT-M12 — Scoring context and importance scorer (Phase 4)

- **Purpose:** the transparent, reproducible score of spec §10.
- **Formula (spec; provisional weights from `config_version`):** `Importance = 0.30G + 0.20P + 0.15I + 0.10V + 0.10E + 0.15F`, each component 0–100.
- **Component definitions (Plan decisions):**

| Component | Computation |
|---|---|
| G, P, I (goal / project / interest relevance) | Keyword-set relevance: BM25-style term overlap between the page's title (plus readable text when full processing is already permitted) and each active goal, project or interest keyword set from `GET /scoring-context`; best match per category, scaled 0–100. Private content is never scored. |
| V (visit frequency, with recency) | `min(100, 25 × Σ exp(−age_days / 7))` over counted visits of this `url_id` in the last 30 days. Recency decay lives only here. |
| E (engagement) | `min(100, 100 × capped_active_seconds / 1800)` for the current session. |
| F (explicit feedback) | 100 if the item is Saved, otherwise 0. **Ignore** does not lower the score; it marks the item `suppressed`, so it is never processed or promoted (spec §15). |

- **Bands (spec, provisional):** 0–30 low, 31–60 medium, 61–80 important, 81–100 very important.
- **Stored with every event:** the component values, weights version and score, so the backend and tests can reproduce the number exactly (spec §24).
- **Scoring context:** fetched with ETag every 6 h and on config change; cached locally; contains only labels and keyword sets (minimum necessary — spec §20).
- **Tests:**
  - T-M12-01 golden vectors: 50 component sets → exact expected scores;
  - T-M12-02 band boundaries (30/31, 60/61, 80/81);
  - T-M12-03 private and paused pages are never scored;
  - T-M12-04 the score is reproducible from stored components (spec acceptance);
  - T-M12-05 a weights change via config → new `weights_version` recorded;
  - T-M12-06 low-score pages trigger no extraction and no content request (spec §24).
- **Done:** Phase 4 scoring gate evidence.

### EXT-M13 — Selective readable-content extraction (Phase 5)

- **Purpose:** send readable text only for authorized, important pages (spec §11).
- **Eligibility — all of these must hold:**
  - the collection state is `enabled`;
  - the privacy level is `full` and the host permission is granted;
  - the page class is `normal`;
  - the page is not tombstoned and not suppressed by Ignore;
  - the score is ≥ 61, **or** the user pressed Save (with page-specific permission if the page was private or metadata-only — spec §10).
- **Design:**
  - `scripting.executeScript` injects the bundled Readability and a small extractor into the tab's main frame only.
  - The extractor first removes `input`, `textarea`, `select` and `[contenteditable]` elements, then runs Readability on the rendered article DOM. Form fields, inputs and hidden elements are never read.
  - It returns `{text, title, lang, length}`, with whitespace collapsed.
  - Text is truncated at 100 KB, recorded as `truncated = true`.
- **Untrusted content:** extracted text is data only; nothing in it can change extension behaviour (spec §22 prompt-injection rule).
- **Tests:**
  - T-M13-01 metadata-only page → `executeScript` is never called — **INV-3**;
  - T-M13-02 score 60 → no extraction; score 61 with full → extraction — **INV-4**;
  - T-M13-03 login page (`login.html`) → no input values in the payload — **INV-5**;
  - T-M13-04 `huge.html` → capped at 100 KB and flagged truncated;
  - T-M13-05 `inject.html` → extension settings unchanged after processing;
  - T-M13-06 Save on a private page → permission prompt; declining sends nothing.
- **Done:** Phase 5 selective-processing gate evidence (with EXT-B3).

### EXT-M14 — Feedback: Save, Ignore, Delete (Phase 5–6)

- **Purpose:** explicit user signals (spec §15).
- **Design:** popup and review buttons produce feedback events with a UUIDv7 `event_id` (exactly-once on the backend).
  - **Save** → F = 100 and durable-memory eligibility (subject to privacy permission).
  - **Ignore** → `suppressed`; no promotion; the raw record is kept until retention expiry.
  - **Delete** → local purge of the item + `POST /deletions` (scope item) + a local tombstone.
- **Tests:**
  - T-M14-01 double-clicking Save → one feedback event;
  - T-M14-02 after Ignore → never extracted or promoted;
  - T-M14-03 Delete → gone locally at once; the backend cascade is verified (with B6);
  - T-M14-04 Save on a metadata-only page asks for page permission first.
- **Done:** feedback evidence for Phase 6.

### EXT-M15 — Configuration sync and command channel (Phase 2–6)

- **Purpose:** keep rules, weights and commands consistent between the extension, web app and backend (main plan: configuration and rule synchronization).
- **Design:**
  - `GET /config` returns weights, bands, lifecycle display values and `config_version`.
  - `PUT /privacy-rules` is called on every local rule change (`rule_version` increments).
  - `GET /commands` runs on the 60 s alarm. Commands (`pause_collection`, `purge_queue`, `update_rules`, `revoke`, `disconnect(choice)`) are each acknowledged.
  - Remote rule changes follow M07's rule: added restriction applies automatically.
- **Tests:**
  - T-M15-01 a web-app rule adding restriction applies within one alarm period;
  - T-M15-02 a web-app rule removing restriction waits for user confirmation;
  - T-M15-03 `purge_queue` empties the queue and is acknowledged once;
  - T-M15-04 commands are idempotent on repeat delivery.
- **Done:** config and commands evidence.

### EXT-M16 — Review surfaces (Phase 6–7)

- **Purpose:** the spec §19 surfaces beyond the popup.
- **Screens:**
  - **Activity review:** collected items with source, time, privacy level, score (with components), processing state and Delete. Uses local data, plus `GET /activity` if contract 1.1 is approved.
  - **Memory review:** temporary, possible-interest and durable items with evidence, confidence, correction and deletion.
  - **Identity review:** ambiguous people with Same person / Different people / Not sure.
  - **Failure state:** offline, authentication, permission, queue, processing and deletion failures, each with safe retry guidance.
- **Contract dependency:** uses `ext-contract 1.1.0` (§4.3). If that is not approved, these screens deep-link to the web app's memory and identity pages.
- **Tests:**
  - T-M16-01 each screen renders from fixtures (component tests);
  - T-M16-02 memory actions reach the backend exactly once;
  - T-M16-03 "Not sure" produces no merge and no repeat prompt within 30 days (with B5);
  - T-M16-04 every failure type shows a specific message and a safe action.
- **Done:** UX surfaces evidence.

### EXT-M17 — Deletion, disconnect and local retention (Phase 8)

- **Purpose:** complete, verifiable removal and the three disconnect choices (spec §16–§18).
- **Deletion scopes:** one item, one site, a period, or all extension data. For each: local purge first (immediate), then `POST /deletions`. The UI shows `in progress / completed / partially failed` from `GET /deletions/{id}`, with safe retry (spec §16 step 7).
- **Disconnect choices (spec §17; main plan names):**

| Choice | New collection | Existing browser memories | Extension actions |
|---|---|---|---|
| Stop Collection (default) | Stopped | Remain usable | Stop alarms; purge queue; revoke tokens; state `stopped` |
| Stop and Exclude | Stopped | Kept but excluded from reasoning and suggestions | As above + `disconnect(stop_and_exclude)` to the backend |
| Stop and Delete | Stopped | Browser data and exclusively derived information deleted | As above + deletion scope "all" |

  The consequences are explained before confirmation. Data kept under Stop Collection can still be deleted later from the web app.
- **Local retention job (daily alarm):** raw activity > 30 days deleted; diagnostic log > 7 days deleted; content queue items > 24 h deleted.
- **Tests:**
  - T-M17-01 each deletion scope leaves no local rows (IndexedDB inspection);
  - T-M17-02 each disconnect choice produces the expected backend state (`usable` / `excluded` / `deleted`) — spec acceptance;
  - T-M17-03 re-enabling after disconnect starts a new epoch and imports nothing;
  - T-M17-04 the retention job (fake clock) deletes exactly the expired rows;
  - T-M17-05 a deleted page visited again → metadata allowed per rules, but content is not re-extracted automatically (tombstone).
- **Done:** Phase 8 gate evidence (with B6, B7).

### EXT-M18 — Hardening, performance and release (Phase 9)

- **Purpose:** release readiness (spec §22, §23, Phase 9).
- **Work:**
  - security review against the §10.1 checklist;
  - performance profiling on a representative browsing script (§10.3);
  - offline and failure drills;
  - packaging for the pilot: either an unlisted Chrome Web Store item or a signed unpacked build for registered testers (decided at release);
  - privacy notice text for the store listing;
  - version `ext-v1.0.0`.
- **Tests:** the full acceptance suite (§9), plus the performance and security suites (§10).
- **Done:** team approval for controlled use (spec Phase 9 gate).

### 6.1 Backend modules (in the main backend, `services/backend/autonoetic/extension/`)

| Module | Purpose and design | Key tests |
|---|---|---|
| **EXT-B1** `/ext/v1` API, auth and device tokens | OAuth authorize/token with PKCE; device registration; rotating refresh tokens with family revocation; `compat`; request-size limits; per-device rate limits. The user is derived from the token only. | Cross-user token misuse → 403; refresh reuse revokes the family; forged `user_id` fields ignored |
| **EXT-B2** Event validation and canonical ingestion | Schema validation; **privacy re-check** (content fields on a metadata-only event → 422 + security audit event); consent-epoch check; idempotent insert of `source_items(kind = browser_visit)`, `activity_events` and `evidence`, with outbox events in the same transaction. Accepts events with Neo4j disabled. | Replay → `duplicate`; metadata event with `readable_text` → 422; Neo4j down → accepted |
| **EXT-B3** Content processing pipeline | Accepts content only for an accepted metadata event with `full`; tombstone check (409 `tombstoned`); document version keyed by `content_version_id` (reused if unchanged); chunk → embed → extract summary, topics and entity proposals through the core pipeline; evidence records. | Only authorized important content reaches processing; unchanged content reused; tombstoned content rejected |
| **EXT-B4** Browser memory lifecycle engine | Spec §12 rules as versioned configuration (below). Implemented as `behaviour_observations` with `observation_type = browser_interest` and the four memory dimensions. | Replayed timelines (fake clock) hit every promotion/demotion on the configured day; Save promotes immediately; delete overrides reinforcement |
| **EXT-B5** Identity, relationships and conflicts | Browser evidence submits identity candidates only; the core identity service decides using the browser policy (below). Relationship ownership ("my supervisor" vs "Ali's supervisor") and current/former/possible status. Conflicts go through the core global conflict hierarchy, which keeps the extension spec's ordering (user correction first; newer supersedes older only for the same identity and context) and preserves superseded evidence. | Identity fixtures (spec §13 table); relationship-ownership phrases (spec §13.1 table); supersession keeps history |
| **EXT-B6** Deletion cascade, tombstones, disconnect | Spec §16 steps 1–7 via the core deletion orchestrator: raw record, exclusively derived facts, summaries, chunks, embeddings, graph edges and suggestions; shared memories with independent evidence recomputed; tombstone (hash only); status with partial-failure retry. Disconnect choices set `retained_data_policy`. | Zero residue in PostgreSQL, Chroma, Neo4j and object storage after deletion; re-ingestion blocked; each disconnect choice correct |
| **EXT-B7** Retention jobs and sync status | Raw browser activity 30 days; temporary observations 7 days; possible interests 30 days unless reinforced; `GET /status` (queue, processing, failures, last success) without payloads. | Fake-clock retention; status never contains URLs or text |

**EXT-B4 lifecycle rules (spec §12):**
- temporary (7 days) → possible interest when a topic appears ≥ 3 times in 7 days;
- possible interest → durable after ≥ 5 visits across ≥ 2 weeks, or a Save;
- possible interest is demoted after 30 days without reinforcement;
- durable is demoted to possible interest after 60 days without reinforcement, keeping its history;
- user corrections and deletes always override passive reinforcement.

**EXT-B5 browser identity policy (spec §13):**
- verified same email → merge;
- same name and same context above 90% → merge;
- 50–90% → ask the user;
- below 50% → keep separate;
- uncertain people are never merged automatically.

---

## 7. Delivery phases (spec §25) and module mapping

| Phase | Modules | Completion gate (spec §25) | Evidence to attach | Tag |
|---|---|---|---|---|
| 0 Contract and test fixtures | M00, T1, T2, M01 | Tests can replay private, metadata and full-processing scenarios before browser integration | Contract schemas + fixtures; mock backend scenarios; T-M00-*, T-T1-*, T-M01-* green | `ext-phase-0`, `ext-contract-v1.0.0` |
| 1 Basic extension | M02, M03, M04, M05, M06, B1 (mock → real stub) | Activity begins only after consent and no history is imported | T-M04-01…06, T-M06-01…02 | `ext-phase-1` |
| 2 Privacy controls | M07, M08, M09 (rules part), M15 (rules sync) | Private and paused cases transmit nothing; metadata-only transmits no content | T-M07-*, T-M08-*, INV-1…3 E2E | `ext-phase-2` |
| 3 Measurement and deduplication | M09 (full), M10, M11, B2 | Recorded signals match deterministic test fixtures | T-M09-*, T-M10-*, T-M11-* | `ext-phase-3` |
| 4 Importance scoring | M12 | Scores reproduce exactly and low-value pages avoid deep processing | T-M12-* | `ext-phase-4` |
| 5 Selective processing | M13, M14 (Save), B3 | Only authorized important content reaches the processing pipeline | T-M13-*, B3 tests | `ext-phase-5` |
| 6 Memory integration | M14 (Ignore/Delete), M16 (memory), B4 | Lifecycle tests pass and memories remain inspectable | B4 timeline tests, T-M16-01…02 | `ext-phase-6` |
| 7 Identity and evidence | M16 (identity), B5 | Ambiguity and supersession tests pass without unsafe merges | B5 tests, T-M16-03 | `ext-phase-7` |
| 8 Deletion and disconnect | M17, B6, B7 | Deletion and permission tests prove the required outcomes | T-M17-*, B6/B7 tests | `ext-phase-8` |
| 9 Hardening and release | M18 | Acceptance suite passes and the team approves controlled use | Full §9 matrix green; performance and security reports | `ext-phase-9`, `ext-v1.0.0` |

**Timing against the main plan:**
- Phase 0 is part of Pre-MVP Foundation 6 (contract freeze).
- Phases 1–5 run in parallel with MVPs 1–3, against the mock backend and backend stubs.
- Phases 6–8 need backend modules B4–B6, which depend on core world-state, identity and deletion work (MVPs 2–3). Their full verification happens during MVP 4 integration (main plan backlog MVP4 4–5).
- Phase 9 completes before Pilot Readiness.
- The extension never blocks the core readiness milestones (main plan rule).

---

## 8. Testing strategy

### 8.1 Test levels

| Level | What it proves | Tooling | Runs |
|---|---|---|---|
| Unit | Pure logic: privacy precedence, normalization, sessionization, scoring, dedupe, backoff | Vitest; core logic is plain TypeScript with no Chrome APIs | Every commit |
| Property-based | Invariants hold for generated inputs: normalization idempotent; privacy never loosens automatically; engagement never exceeds the cap; score always 0–100 | fast-check | Every commit |
| Fake-browser integration | Service-worker modules wired together against a simulated `chrome.*` API | WXT testing utilities (`fakeBrowser`), injected `Clock` for time | Every commit |
| Contract | Every outgoing payload and every mock response matches `ext-contract` | AJV (extension side); Schemathesis against real `/ext/v1` (backend side); shared fixtures | Every commit (extension); every backend PR |
| End-to-end | Real Chromium behaviour: tabs, idle, permissions, popup, service-worker restarts | Playwright persistent context with `--load-extension`, test site (EXT-T2), mock backend (EXT-T1) | Every PR to `main`; nightly full run |
| Privacy leak | Nothing forbidden ever leaves the browser | E2E + canary strings (below) | Every PR (**blocking**) |
| Backend | B1–B7 behaviour, including deletion residue checks across PostgreSQL, Chroma, Neo4j, object storage | pytest + testcontainers (main plan test stack) | Every backend PR |
| Performance | Browsing overhead within targets (§10.3) | Playwright + Chrome DevTools Protocol performance metrics | Phase 9, then weekly |
| Security | §10.1 checklist items that can be automated | Bundle scan, dependency audit (`npm audit` / OSV-Scanner), manifest diff | Every PR |

### 8.2 Canary-based privacy tests (blocking)

Every test page contains a unique canary string in its title, URL path or body (for example `CANARY-PRIVATE-7F3A`). The privacy suite browses the test site under each mode and rule, then inspects **everything** the mock backend received (`/_inspect`) and everything stored in IndexedDB.

| Scenario | Assertion |
|---|---|
| Before consent / after sign-in but before Enable | No request bodies at all; IndexedDB `activity` empty |
| Paused | Same as above for the paused interval |
| Private site and private page rules | The page's canary never appears in any request or local store |
| Starter-list categories (`bank.test`, login page, `localhost`) | Treated as private until the user removes the rule |
| Metadata-only | Body canary never appears; title canary may appear only in the metadata event |
| Full processing, score below 61 | Body canary never appears |
| Full processing, score 61+ | Body canary appears only in `POST /content` |
| Sensitive URL (`?token=CANARY`) | The token canary never appears anywhere |
| Login form page | No input value canary anywhere |

A single canary leak fails the build (INV-1 to INV-5).

### 8.3 Deterministic time and replay

- All time comes from an injected `Clock`. A lint rule forbids `Date.now()` in `src/core`.
- **Recorded browsing scripts** (JSON sequences of tab/idle/focus events with timestamps) replay through the fake browser. The same script must produce byte-identical activity records and scores on every run (spec §8 measurement rule).
- Backend lifecycle tests (B4, B7) replay synthetic timelines with a fake clock to hit every promotion, demotion and retention boundary on the configured day.

### 8.4 Environments

| Environment | Backend | Purpose |
|---|---|---|
| Local dev | Mock backend (EXT-T1) | Daily development |
| CI | Mock backend + contract fixtures | Automated suites |
| Staging | Real backend on synthetic accounts (`foundation`…`actions-extension` profiles) | Integration from Phase 5; full integration in MVP 4 |
| Pilot | Real backend after the real-data gate | Controlled use after Phase 9 approval |

---

## 9. Requirements traceability

### 9.1 Spec acceptance criteria (§24) → modules and tests

| ID | Acceptance criterion (spec §24) | Modules | Tests |
|---|---|---|---|
| AC-01 | Collection is disabled until the user enables it after consent | M04 | T-M04-01, T-M04-02, T-M04-03 |
| AC-02 | No pre-installation history is imported | M04, M05 | T-M04-05, T-M04-06; manifest has no `history` permission (T-M01-01) |
| AC-03 | Pause and Private produce no collection or transmission | M07, M06 | T-M07-04, T-M07-05, §8.2 canary suite |
| AC-04 | Metadata-only never sends readable page content | M07, M13 | T-M13-01, §8.2 canary suite |
| AC-05 | Full processing is limited to authorized pages and approved fields | M13, B2 | T-M13-02, T-M13-03, B2 422 test |
| AC-06 | One URL: at most one counted visit per 30-minute session unless a defined new-information event occurs | M10 | T-M10-01, T-M10-02, T-M10-07 |
| AC-07 | Refreshes, idle tabs and background tabs do not inflate engagement | M10 | T-M10-03, T-M10-04, T-M10-05 |
| AC-08 | Importance scores are reproducible from stored component values and the approved weights | M12 | T-M12-01, T-M12-04 |
| AC-09 | Low-scoring activity does not trigger expensive AI processing | M12, M13 | T-M12-06, T-M13-02 |
| AC-10 | Memory promotion, demotion and retention match the approved initial rules | B4, B7 | B4 timeline tests, B7 retention tests |
| AC-11 | Ambiguous people are never automatically merged | B5, M16 | B5 identity fixtures, T-M16-03 |
| AC-12 | Conflicting evidence is preserved with a clear current or outdated state | B5 | B5 supersession tests |
| AC-13 | Delete removes exclusively derived summaries, facts, embeddings, graph relationships and active suggestions | M14, M17, B6 | T-M14-03, T-M17-01, B6 residue tests |
| AC-14 | Deleted content is blocked from automatic re-ingestion | M11, M17, B3, B6 | T-M17-05, B3 tombstone test |
| AC-15 | The three disconnect choices work exactly as described | M17, B6 | T-M17-02, T-M17-03 |
| AC-16 | Retries are bounded, idempotent and visible | M06, M11 | T-M06-02, T-M06-03, T-M11-01, T-M11-04 |
| AC-17 | Every stored memory remains traceable to authorized evidence | B2, B3, B4 | B2/B3 evidence-link tests; B4 "no memory without evidence" test |

### 9.2 Spec evaluation areas (§23) → evidence

| ID | Area | Required evidence (spec §23) | Produced by |
|---|---|---|---|
| EV-01 | Privacy | Private and paused produce zero transmitted events; metadata-only transmits no readable content | §8.2 canary suite report |
| EV-02 | Measurement | Refreshes excluded; 30-minute visit rule; idle excluded; engagement capped at 30 minutes | T-M10-* report with replay scripts |
| EV-03 | Scoring | Formula reproduced from recorded components; thresholds lead to the defined treatment | T-M12-* golden vectors |
| EV-04 | Deduplication | Retries and repeat visits create no duplicate summaries, embeddings or graph nodes | T-M11-*, B2/B3 replay tests |
| EV-05 | Memory lifecycle | Promotion, demotion, expiry and Save behave as approved | B4 timeline report |
| EV-06 | Identity | Clear matches merge, ambiguous ones request review, low-confidence ones stay separate | B5 fixture report |
| EV-07 | Temporal evidence | Newer information supersedes older active state without deleting history | B5 supersession report |
| EV-08 | Deletion | Raw and exclusively derived data removed; no automatic re-extraction | B6 residue report, T-M17-05 |
| EV-09 | Disconnect | All three choices produce the stated behaviour | T-M17-02 report |
| EV-10 | Reliability | Offline queues, retries, expired authorization and partial failures stay visible and never weaken privacy | T-M06-*, T-M03-03/04, §10.2 drills |
| EV-11 | Performance | The extension does not materially degrade ordinary browsing | §10.3 profiling report |

### 9.3 Update rule

A module is not done until every AC/EV row it touches points to passing tests. When a spec rule, contract field or test changes, the same pull request updates this matrix.

---

## 10. Non-functional requirements

### 10.1 Security checklist (spec §22)

| Item | Implementation | Verified by |
|---|---|---|
| Least-privilege permissions | Manifest in §2; optional host permissions only for Full Processing | T-M01-01; manifest diff CI gate |
| Local privacy enforcement before transmission | M07 gate before scoring, storage and queueing | §8.2 canary suite |
| Encrypted transport, short-lived sessions | HTTPS only (API origin); 15-minute access tokens; rotating refresh tokens | T-M03-03; host permission limited to the API origin |
| No secrets in the bundle | Environment config holds only the API origin; no API keys | T-M01-02 bundle scan |
| Webpage instructions are untrusted | Extracted text is data; no code path reads page text as instructions; no dynamic code execution | T-M13-05; CSP `script-src 'self'`; no `eval` (bundle scan) |
| Message validation | Service-worker message handlers accept messages only from the extension's own pages (`sender.id === chrome.runtime.id`); no `externally_connectable` | Unit tests on the message router |
| Tokens never reach pages | Tokens live in the service worker's storage; UI gets status only; injected extractor has no access to storage | T-M03-06 |
| Backend validation of size, type, source, authorization | B1/B2 schema validation, size limits, privacy re-check | B2 tests |
| Per-user isolation of storage, queues, vectors and graph | Backend RLS and per-user collections (main plan) | Main plan isolation suite includes `/ext/v1` routes |
| Redacted logs | Diagnostic log stores hashed URLs only; backend logs never contain page text | Log canary test |
| Changes apply without restart | Pause, rules and deletion take effect immediately | T-M07-05, T-M08-01 |
| Supply chain | Lockfile; pinned versions; dependency audit in CI; licence check (no copyleft in the bundle without approval) | CI dependency job |

### 10.2 Reliability drills (Phase 9)

| Drill | Expected behaviour |
|---|---|
| Offline for 2 hours of browsing | Queue grows within cap; delivered once on reconnect; no duplicates |
| Service worker killed repeatedly during browsing | No lost or duplicated visits beyond the heartbeat rule; queue intact |
| Refresh token expired/revoked | `signed_out` state; collection stops; nothing queued until re-sign-in |
| Backend returns 500 for 30 minutes | Backoff schedule; visible failure after 5 attempts; privacy unchanged |
| Rule tightened while 200 events are queued | Incompatible items purged before the next send |
| Contract version mismatch | Sending stops; "update required" shown; queue kept per retention |

### 10.3 Performance targets (provisional; finalized after Phase 9 profiling)

| Metric | Provisional target | Method |
|---|---|---|
| Added main-thread long tasks on non-eligible pages | None (no content script runs there) | CDP long-task trace, with and without the extension |
| Readable-text extraction on `article.html` | ≤ 150 ms p95; runs only on eligible pages | CDP trace around `executeScript` |
| Service-worker memory | ≤ 50 MB steady state | CDP memory metrics |
| Network use in typical browsing | ≤ 1 batch request per minute; content only for eligible pages | Mock backend request log |
| Local storage after 30 days of simulated browsing (≈ 3,000 visits) | ≤ 20 MB | IndexedDB size measurement |
| Popup open time | ≤ 200 ms to interactive | Playwright timing |

---

## 11. Git discipline and release process

These rules are mandatory for every extension commit, tag and release.

### 11.1 Commit identity

- **Every extension commit is authored and committed as `rayyanfaisal475207`** (project instruction), using that account's configured email.
- Set it once per clone:

```bash
git config user.name "rayyanfaisal475207"
```

- Check before committing:

```bash
git config user.name
```

### 11.2 No Claude co-author or attribution

- **Commits must not include a Claude or Anthropic co-author trailer**, and must not contain "Generated with Claude" or any similar AI attribution line.
- This applies to commit messages, squash-merge messages, tag messages and pull-request merge messages.
- It is enforced in three places: a `commit-msg` hook, a `pre-commit` author check, and a CI job.

**`.githooks/commit-msg`:**

```sh
#!/bin/sh
# Reject Claude/Anthropic co-author or attribution lines (project rule).
if grep -Eiq '^co-authored-by:.*(claude|anthropic)|noreply@anthropic\.com|generated with \[?claude' "$1"; then
  echo "Commit rejected: Claude/Anthropic co-author or attribution lines are not allowed." >&2
  exit 1
fi
```

**`.githooks/pre-commit`:**

```sh
#!/bin/sh
# Extension commits are authored as rayyanfaisal475207 (project rule).
if [ "$(git config user.name)" != "rayyanfaisal475207" ]; then
  echo "Commit rejected: set git user.name to rayyanfaisal475207 first." >&2
  exit 1
fi
```

**Enable the hooks once per clone:**

```bash
git config core.hooksPath .githooks
```

**CI job `commit-policy`** (runs on every PR and on every push to `main`): for each new commit, fail if the author name is not `rayyanfaisal475207`, or if the message matches the forbidden pattern above.

### 11.3 One commit per module, one tag per phase

- **Branch per module:** `ext/<module-id>-<slug>`, for example `ext/m07-privacy-engine`, `ext/b4-memory-lifecycle`.
- Work-in-progress commits on the branch are allowed.
- **`main` receives exactly one squash commit per module**, created locally so the author and message are controlled (GitHub's web squash dialog can add trailers automatically):

```bash
git checkout main
git pull
git merge --squash ext/m07-privacy-engine
git commit        # message format below; author rayyanfaisal475207
git push origin main
```

- **Phase completion** gets one evidence commit plus an annotated tag:

```bash
git add extension/evidence/phase-2.md
git commit -m "docs(ext-phase-2): record privacy-controls gate evidence"
git tag -a ext-phase-2 -m "Extension phase 2 gate: privacy controls"
git push origin main ext-phase-2
```

### 11.4 Commit message format

```text
<type>(ext-<module-id>): <imperative summary>

Module: EXT-M07 Privacy rule engine
Spec: §7, §7.1, §7.2, §24 (AC-03, AC-04)
Tests: T-M07-01..06 added; all passing in CI
Invariants: INV-2, INV-6 verified by the canary privacy suite
```

- `<type>` is `feat`, `fix`, `test`, `docs`, `refactor`, `build` or `chore`.
- There is **no co-author trailer**.
- A reviewer's approval is recorded in the pull request, not in the commit message.

### 11.5 Planned commit sequence

| Order | Branch | Commit subject on `main` | Phase tag after |
|---|---|---|---|
| 1 | `ext/m00-contract` | `feat(ext-m00): freeze ext-contract 1.0.0 schemas and fixtures` | — (also tag `ext-contract-v1.0.0`) |
| 2 | `ext/t1-mock-backend` | `feat(ext-t1): add mock extension backend with fault injection` | — |
| 3 | `ext/m01-scaffold` | `build(ext-m01): scaffold MV3 extension, manifest and CI` | — |
| 4 | `ext/t2-test-harness` | `test(ext-t2): add test site and Playwright extension harness` | `ext-phase-0` |
| 5 | `ext/m02-storage` | `feat(ext-m02): add versioned local storage layer` | — |
| 6 | `ext/m03-auth` | `feat(ext-m03): add PKCE sign-in, device registration and compat check` | — |
| 7 | `ext/b1-ext-api` | `feat(ext-b1): add /ext/v1 auth and device token endpoints` | — |
| 8 | `ext/m04-consent` | `feat(ext-m04): add consent onboarding and collection state machine` | — |
| 9 | `ext/m05-observer` | `feat(ext-m05): add tab and navigation observer` | — |
| 10 | `ext/m06-transport` | `feat(ext-m06): add event queue, batching and bounded retries` | `ext-phase-1` |
| 11 | `ext/m09-normalize` | `feat(ext-m09): add URL normalization norm_v1 and page classes` | — |
| 12 | `ext/m07-privacy-engine` | `feat(ext-m07): implement local privacy rule engine and precedence` | — |
| 13 | `ext/m08-privacy-ui` | `feat(ext-m08): add popup and privacy settings controls` | — |
| 14 | `ext/m15-config-commands` | `feat(ext-m15): add config sync, rule sync and command channel` | `ext-phase-2` |
| 15 | `ext/m10-sessions` | `feat(ext-m10): add visit sessions, engagement and revisit measurement` | — |
| 16 | `ext/m11-dedupe` | `feat(ext-m11): add event identity and content-version dedupe` | — |
| 17 | `ext/b2-ingestion` | `feat(ext-b2): add validated idempotent browser event ingestion` | `ext-phase-3` |
| 18 | `ext/m12-scoring` | `feat(ext-m12): add scoring context and importance scorer` | `ext-phase-4` |
| 19 | `ext/m13-extraction` | `feat(ext-m13): add selective readable-text extraction` | — |
| 20 | `ext/m14-feedback` | `feat(ext-m14): add Save, Ignore and Delete feedback` | — |
| 21 | `ext/b3-content-pipeline` | `feat(ext-b3): add browser content processing pipeline` | `ext-phase-5` |
| 22 | `ext/b4-memory-lifecycle` | `feat(ext-b4): add browser memory lifecycle engine` | — |
| 23 | `ext/m16-review-surfaces` | `feat(ext-m16): add activity, memory and identity review screens` | `ext-phase-6` |
| 24 | `ext/b5-identity-conflicts` | `feat(ext-b5): route browser identity and conflicts through core services` | `ext-phase-7` |
| 25 | `ext/b6-deletion` | `feat(ext-b6): add browser deletion cascade, tombstones and disconnect states` | — |
| 26 | `ext/b7-retention-status` | `feat(ext-b7): add browser retention jobs and sync status` | — |
| 27 | `ext/m17-deletion-disconnect` | `feat(ext-m17): add deletion scopes, disconnect choices and local retention` | `ext-phase-8` |
| 28 | `ext/m18-hardening` | `chore(ext-m18): harden, profile and package extension v1.0.0` | `ext-phase-9`, `ext-v1.0.0` |

Backend module commits (B1–B7) go to the backend repository or monorepo path, following the same identity and trailer rules.

### 11.6 Verification commands

```bash
# Author and subject of recent commits
git log --format='%h %an <%ae> %s' -n 30

# Must print nothing: any Claude/Anthropic trailer or attribution
git log --format='%H %B' | grep -Ei 'co-authored-by:.*(claude|anthropic)|noreply@anthropic\.com|generated with \[?claude'

# Phase and release tags
git tag --list 'ext-*'
```

### 11.7 Versioning and release approval

- **Version numbers:** extension `ext-vMAJOR.MINOR.PATCH`, kept in the manifest `version` field; contract `ext-contract-vX.Y.Z`, changed only through a reviewed contract PR (a minor version for additive changes).
- **Release approval (Phase 9):**
  - the full traceability matrix (§9) is green;
  - the canary privacy suite is green;
  - the §10.1 checklist is signed;
  - performance targets are met or deviations recorded;
  - the team approves controlled use (spec Phase 9).
- **Permission changes:** any change to manifest permissions requires the `ext-permission-change` label and an updated store privacy disclosure.

---

## 12. Definition of done

**Module:**
1. Its tests (§6) pass in CI.
2. The canary privacy suite and invariant tests pass.
3. The contract validation passes.
4. Its traceability rows (§9) point to passing tests.
5. The module section in this plan is marked done, with any deviation noted.
6. The code has been reviewed by another team member in the PR.
7. It is squash-committed to `main` by `rayyanfaisal475207` in the §11.4 format, with no forbidden trailer.

**Phase:** every module in the phase is done; the spec §25 completion gate is demonstrated; `extension/evidence/phase-N.md` lists the passing test runs and screenshots; the phase tag is pushed.

**Release (`ext-v1.0.0`):** Phase 9 criteria in §11.7.

---

## 13. Risks

| Risk | Impact | Mitigation |
|---|---|---|
| MV3 service-worker termination causes lost or double-counted time | Wrong measurement (AC-06/07) | No in-memory state; `storage.session` timers; heartbeat rule; forced-restart E2E tests (T-M02-02, T-M10-06) |
| The `tabs` permission shows a "read your browsing history" install warning | Users hesitate to install | Onboarding explains exactly what is and isn't collected; metadata-only needs no page access; store listing privacy disclosure |
| Readability fails on some SPAs or unusual layouts | Missing content for eligible pages | Metadata still recorded; extraction failure shown as a processing state; extend extraction only after separate review (spec §26) |
| Keyword-set relevance is too weak for good scores | Important pages stay below 61 | Explicit Save always works; weights and bands are provisional and calibrated on validation data; backend embeddings refine memory decisions |
| Contract 1.1 not approved | Review surfaces missing inside the extension | Web-app deep-link fallback (§4.3) |
| Backend modules B4–B6 arrive late (core dependencies) | Phases 6–8 blocked | Phases 1–5 proceed against the mock backend; the extension never blocks core readiness milestones |
| Privacy regression in a later change | Spec violation | Canary suite blocking on every PR; manifest diff gate; invariant tests |
| Chrome Web Store review time or policy rejection | Pilot distribution delayed | Unlisted item submitted early in Phase 9; signed unpacked build as the fallback for registered testers |
| Chrome API behaviour changes | Breakage | Re-verify MV3 facts (service-worker lifetime, alarms minimum, storage quota, identity redirect) at Phase 9 using the provider-verification checklist |

---

## 14. Decisions the team needs to confirm

| Item | Proposed default | Where |
|---|---|---|
| Additive `ext-contract 1.1.0` review-surface endpoints | Approve; otherwise use web-app deep links | §4.3 |
| Starter private-site list shown in onboarding | Approve the category list | EXT-M04 |
| Build framework | WXT (fallback: Vite + CRXJS) | §2 |
| Visit-session definition (fixed 30-minute window from session start; new-information event = content or title change) | Approve | EXT-M10 |
| Score component definitions (keyword relevance; V with the single recency decay; F = Save only; Ignore = suppress) | Approve as provisional | EXT-M12 |
| Sensitive URL parameter list | Approve | EXT-M09 |
| Pilot distribution channel | Unlisted Chrome Web Store item | EXT-M18 |
| Extension spec approval checklist (spec §28) | Tick all items and record the approval date | Spec document |

---

## 15. Code layout

```text
apps/extension/                 # or extension/app/ until the monorepo exists
├── entrypoints/
│   ├── background.ts           # service worker: wires modules to chrome.* events
│   ├── popup/                  # EXT-M08, M14
│   ├── options/                # EXT-M08, M16, M17
│   └── onboarding/             # EXT-M04
├── src/
│   ├── core/                   # pure TypeScript, no chrome.* (unit/property tested)
│   │   ├── privacy/            # EXT-M07
│   │   ├── normalize/          # EXT-M09
│   │   ├── sessions/           # EXT-M10
│   │   ├── identity/           # EXT-M11
│   │   └── scoring/            # EXT-M12
│   ├── platform/               # thin chrome.* adapters (tabs, idle, alarms, identity, scripting)
│   ├── storage/                # EXT-M02
│   ├── auth/                   # EXT-M03
│   ├── consent/                # EXT-M04
│   ├── observe/                # EXT-M05
│   ├── transport/              # EXT-M06
│   ├── extract/                # EXT-M13 (Readability injector)
│   ├── feedback/               # EXT-M14
│   ├── sync/                   # EXT-M15
│   └── deletion/               # EXT-M17
├── tests/
│   ├── unit/  property/  integration/  contract/
│   ├── e2e/                    # Playwright + test site + mock backend
│   └── perf/
└── wxt.config.ts
packages/contracts/ext-contract/1.0.0/   # EXT-M00 JSON Schemas + fixtures
tools/mock-ext-backend/                  # EXT-T1
tools/ext-test-site/                     # EXT-T2
services/backend/autonoetic/extension/   # EXT-B1–B7
extension/                               # this folder: plan, acceptance catalogue, evidence/phase-N.md
.githooks/                               # commit-msg and pre-commit hooks (§11.2)
```
