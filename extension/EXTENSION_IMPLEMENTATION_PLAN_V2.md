# Autonoetic Browser Extension — Implementation Plan v2 (module-wise)

| Field | Value |
|---|---|
| Status | Draft for team review. It replaces [`EXTENSION_IMPLEMENTATION_PLAN.md`](EXTENSION_IMPLEMENTATION_PLAN.md) (v1, 27 Sep 2026) **once approved**. Until then, both files stay in the repository. |
| Prepared | 25 November 2026 |
| Functional scope authority | `Autonoetic_Browser_Extension_Scope_Specification.docx` (26 Sep 2026), called **the extension spec** below |
| Implementation authority | `Autonoetic_Updated_Implementation_Plan.md` / `.docx` (27 Sep 2026), called **the main plan**. Its *Browser-Extension Integration* section defines `ext-contract 1.0.0`. |
| Other sources | `Autonoetic_Project_Specification.docx` v1.0 (**project spec**); `Autonoetic Browser Extension.docx` (**theory doc**); `mvp1/README.md` and `mvp1/docs/` (current code state); v1 extension plan |
| Platform | Google Chrome, Manifest V3 |
| Code location | `mvp1/apps/extension/` ([ADR 001](../mvp1/docs/adr/001-mvp1-code-location.md); CODEOWNERS already lists this path) |
| Working branch | `browser-extension`. Commits are authored as `zarshamwaleed`, with no AI co-author or attribution lines (§9.5). |

**How to read this plan.** Sections 1–3 explain what the extension is and how it is built. Section 4 is the core: 31 small extension modules (M00–M30) and 7 backend integration modules (B1–B7). Each one can be built, tested and committed on its own. Sections 5–11 cover order, integration, security, testing, release, milestones and open questions.

**Labels used in this plan:**

| Label | Meaning |
|---|---|
| **[Spec]** | Required by the extension spec, the main plan or the project spec. Not open to change in implementation. |
| **[v1]** | An implementation choice taken from the v1 extension plan. It is kept for consistency but still needs team approval (v1 plan §14). |
| **[Suggestion]** | New in this plan. The documents leave a gap here. Review before building. |

---

## Contents

1. [Overview](#1-overview)
2. [Architecture](#2-architecture)
3. [Tech stack and tools](#3-tech-stack-and-tools)
4. [Module breakdown](#4-module-breakdown)
5. [Module order and dependency map](#5-module-order-and-dependency-map)
6. [Integration plan](#6-integration-plan)
7. [Security, privacy and permissions](#7-security-privacy-and-permissions)
8. [Testing strategy](#8-testing-strategy)
9. [Packaging, deployment and git workflow](#9-packaging-deployment-and-git-workflow)
10. [Milestones and timeline](#10-milestones-and-timeline)
11. [Open questions, assumptions and conflicts](#11-open-questions-assumptions-and-conflicts)
- [Appendix A — Mapping to v1 plan IDs](#appendix-a--mapping-to-v1-plan-ids)
- [Appendix B — Acceptance traceability](#appendix-b--acceptance-traceability)

---

## 1. Overview

### 1.1 Purpose

The extension is a **privacy-first selective memory collector** for web activity (extension spec §1, §30). It follows one principle: **Observe → Protect → Score → Understand → Remember**.

- It does **not** keep a copy of browsing history.
- It does **not** send every page to an AI model.
- It decides **locally**, before anything leaves the browser, whether a page is **private**, **metadata-only** or eligible for **full processing**.
- It measures visits and active engagement without double-counting.
- It computes a transparent 0–100 importance score.
- It sends readable page text only for important pages the user allows, or pages the user explicitly saves.

### 1.2 How it fits into Autonoetic

- **Role:** an optional, separately developed data source for the Personal World Model (main plan, *Product Definition*). Its evidence enters the same canonical path as other sources: `source_item → evidence → projections`.
- **Priority:** the main plan records it as a **Must-Have engineering deliverable built as an independent workstream**. It stays **outside the formal evaluated research claim** unless its cases and measures are separately approved (main plan, *Recorded scope decisions*; extension spec header). See conflict C1 in §11.
- **When it joins the core system:** it is built against a **versioned mock backend** first. It joins the real backend at **MVP 4** (main plan backlog `MVP4 4`, `MVP4 5`). If the integration slips, the extension is evaluated standalone and left out of the pilot (main plan risk R9).
- **Who owns what** (extension spec §4; main plan *Extension boundary*):

| Component | Owns | Must not own |
|---|---|---|
| Chrome extension (this plan, M00–M30) | Consent state, pause, privacy-rule enforcement, activity measurement, local dedupe, event queue, user controls | Canonical memories, identity, graph state, unrestricted content analysis |
| Autonoetic `/ext/v1` API (B1–B3) | Authentication, tenant binding, validation, idempotency, privacy re-checks, canonical writes | Overriding a private or blocked decision made by the extension |
| Processing services (B4) | Text processing, summaries, topics, entities, embeddings | Processing content without a valid full-processing authorization |
| Personal World Model (B5–B7) | Memory states, provenance, identity, relationships, correction, deletion | Treating a browser observation as a verified durable fact |

### 1.3 Final scope

**In scope** (extension spec §3.1):

- Chrome activity **from installation and explicit enablement onward**.
- URL, title, domain, timestamp and approved visit and engagement signals.
- Three privacy levels: private, metadata-only and full processing.
- Site and page rules, allowlists, blocklists and temporary pause.
- Session-aware visit counting, an engagement cap, recency and deduplication.
- A transparent weighted importance score (0–100).
- Readable-text extraction only when privacy **and** score (or an explicit Save) permit it.
- Backend-derived summaries, topics, entities, embeddings and relationships.
- Temporary, possible-interest and durable memory states.
- Save, Ignore and Delete.
- Provenance, conflict handling, cascading deletion, the three disconnect choices and retention.

**Out of scope for the first version** (extension spec §3.2; main plan *Not in the FYP*):

- Importing history from before enablement.
- Collecting every page, or any activity outside Chrome.
- Incognito windows.
- Keylogging, passwords, form fields, cookies, tokens and payment data.
- Any collection from private or blocked pages, including content read before the privacy decision.
- Browser automation: messaging, purchasing, posting or form submission.
- Screenshot or image understanding.
- A learned importance model (Random Forest, XGBoost and similar). This stays future work.
- Judging productivity, character, mental state or sensitive traits from browsing.
- Other Chromium browsers. These are future work once Chrome behaviour is stable.

### 1.4 Non-negotiable invariants

These are tested on every build. A single failure blocks a commit or release (main plan *Safety invariants*; v1 plan §1.1).

| ID | Invariant | Source |
|---|---|---|
| INV-1 | Before consent, or while paused, the extension transmits **zero** events and stores **zero** new activity. | Spec §5, §7.1, §24 |
| INV-2 | A **private** page produces zero stored or transmitted data: no URL, title or hash. | Spec §7 |
| INV-3 | A **metadata-only** page never transmits readable page text. | Spec §7, §24 |
| INV-4 | Readable text is sent only with a current full-processing decision **and** eligibility (score ≥ 61 or an explicit Save). | Spec §10, §11 |
| INV-5 | No password, form value, cookie, token, credential or keystroke is ever read. | Spec §3.2, §20.1 |
| INV-6 | Backend or relevance signals never make a privacy decision less restrictive. | Spec §7.1; main plan boundary invariant 3 |
| INV-7 | Retries never create duplicate visits, content records or memories. | Spec §9, §21 |
| INV-8 | The extension talks only to `/ext/v1`. It never writes to PostgreSQL, Chroma or Neo4j and never depends on Neo4j. | Main plan boundary invariants 1–2 |

---

## 2. Architecture

### 2.1 Components

| Component | What it is | Main job |
|---|---|---|
| **Manifest** | `manifest.json`, generated by the build tool | Declares MV3, least-privilege permissions, optional host permissions, `incognito: not_allowed` and the CSP |
| **Background service worker** | `entrypoints/background.ts` | Holds all logic: observer, privacy gate, measurement, scoring, queue, sync and alarms. **Stateless between wake-ups.** |
| **Core library** | `src/core/` (plain TypeScript, no `chrome.*`) | Pure, testable logic: URL normalization, privacy precedence, sessions, engagement, scoring and dedupe |
| **Platform adapters** | `src/platform/` | Thin wrappers over `chrome.tabs`, `windows`, `idle`, `alarms`, `storage`, `identity`, `scripting` and `permissions`, so they can be faked in tests |
| **Storage** | `chrome.storage.local`, `chrome.storage.session` and IndexedDB | Consent, rules, tokens and config; per-tab timers; activity log, queue, tombstones and diagnostics |
| **Extractor (injected script)** | `entrypoints/extractor.ts`, an unlisted script | Injected **only** into eligible tabs. It runs Readability after removing form elements and returns plain text. |
| **Popup** | `entrypoints/popup/` (React) | Status, Pause/Resume, the current page's state, quick rules, and Save/Ignore/Delete |
| **Options / settings** | `entrypoints/options/` (React) | Privacy rules, activity review, memory and identity review, status, deletion and disconnect |
| **Onboarding** | `entrypoints/onboarding/` (React) | Sign-in, consent explanation, starting mode, private-site review, Enable, connection test |
| **Messaging** | `src/messaging/` | A typed request/response protocol between the UI pages and the service worker. UI pages never see tokens. |
| **API client** | `src/transport/` | HTTPS to `/ext/v1`: batching, retries, retry classification and contract validation |

### 2.2 Component diagram

```mermaid
flowchart LR
  subgraph Chrome["Chrome (Manifest V3)"]
    EV[Tab, window and idle events] --> OBS[M09 Observer]
    OBS --> NORM[M11 URL normalizer and page class]
    NORM --> GATE{M12 Privacy gate<br/>local hard gate}
    GATE -->|paused / private / unsupported| DROP[Drop: nothing stored]
    GATE -->|metadata-only or full| SES[M16 Sessions + M17 Engagement]
    SES --> DED[M18 Event identity and dedupe]
    DED --> SCO[M19-M20 Importance score]
    SCO -->|full + score 61+ or Save| EXT[M21 Extractor<br/>injected on demand]
    SCO --> Q[(M10 IndexedDB queue)]
    EXT --> Q
    Q --> TX[M10 Transport]
    POP[M13 Popup] <--> MSG[M05 Message router]
    OPT[M14/M23-M27 Options pages] <--> MSG
    ONB[M08 Onboarding] <--> MSG
    MSG <--> GATE
    MSG <--> FB[M22 Feedback]
    FB --> Q
    SYNC[M15 Config, rules and commands] --> GATE
    ST[(M06 Storage)] --- GATE & SES & DED & Q
  end
  TX -->|HTTPS + bearer token<br/>ext-contract| API["/ext/v1 (B1-B3)"]
  SYNC <--> API
  API --> PG[(PostgreSQL canonical)]
  PG -. outbox .-> CH[(Chroma)]
  PG -. outbox .-> NEO[(Neo4j, optional)]
  API --> PROC[B4-B7 processing, memory,<br/>identity, deletion]
```

### 2.3 Life of one page visit

```mermaid
sequenceDiagram
  participant T as Tab event
  participant SW as Service worker
  participant DB as IndexedDB
  participant API as /ext/v1
  T->>SW: tabs.onUpdated(url, title)
  SW->>SW: state == enabled? (else stop)
  SW->>SW: normalize URL, classify page
  SW->>SW: resolve privacy level (pause > page/site rules > default)
  alt private / paused / unsupported
    SW-->>SW: drop (no write, no hash)
  else metadata-only or full
    SW->>DB: open or extend visit session, count engagement
    SW->>SW: score = 0.30G+0.20P+0.15I+0.10V+0.10E+0.15F
    opt full AND (score >= 61 OR Save) AND not tombstoned
      SW->>T: scripting.executeScript(extractor)
      T-->>SW: {text, lang, length}
    end
    SW->>DB: enqueue metadata event (+ content event)
    SW->>API: POST /events:batch (≤ 50), then POST /content
    API-->>SW: per-event accepted / duplicate / rejected
    SW->>DB: remove sent items, record result
  end
```

### 2.4 Runtime rules for MV3

- **The service worker can be stopped at any time.** Chrome stops it after about 30 s idle. Nothing important is kept only in memory. **[Spec: main plan]**
  - Durable state goes in `chrome.storage.local` and IndexedDB.
  - Per-tab working state goes in `chrome.storage.session` and is rebuilt on wake.
- **Timers use `chrome.alarms`** (minimum period 30 s), never long `setTimeout` calls. **[v1]**
- **No statically declared content scripts.** The extractor is injected with `scripting.executeScript` only when M21's eligibility check passes. **[v1]**
- **UI pages are thin.** They ask the service worker for state through the message router and never call the API or read tokens. **[v1]**
- **All time comes from an injected `Clock`.** This mirrors the backend rule that bans `datetime.now` in domain code. A lint rule bans `Date.now()` in `src/core`. **[Spec: main plan *Deterministic fixtures*]**

### 2.5 Local data model

| Store | Key | Contents | Retention |
|---|---|---|---|
| `storage.local: consent` | — | `state`, `consent_epoch`, `consent_version`, `starting_mode`, `account_hint` (display email) | Until disconnect |
| `storage.local: rules` | — | Privacy rules, `rule_version`, starter-list state | Until the user removes them |
| `storage.local: auth` | — | Refresh token, `device_id`, `install_id` | Cleared on disconnect or revoke |
| `storage.local: config` | — | `config_version`, weights, bands, `contract_version`, scoring context and its ETag | Replaced on sync |
| `storage.session: tabs` | tab ID | Active-interval start, last heartbeat, current `visit_session_id`, last normalized URL | Browser session |
| `storage.session: auth` | — | Access token (15 min) | Browser session |
| IndexedDB `activity` | `url_id` + `visit_session_id` | Visit counts, capped engagement, score components, privacy level and rule, processing state | 30 days (spec §18) |
| IndexedDB `queue` | `event_id` | Pending metadata, content and feedback events, attempts, next retry time, `batch_id` | Until sent or expired (metadata 30 days, content 24 h) **[v1]** |
| IndexedDB `tombstones` | `url_id` / `content_version_id` | Deleted items, to block re-extraction | Mirrors the backend tombstone period (2 years) |
| IndexedDB `diag` | sequence | Diagnostic events with **hashed** URLs only, never page text | 7 days **[v1]** |

The `unlimitedStorage` permission is **not** requested. The main plan requires a separate justification for any storage expansion.

---

## 3. Tech stack and tools

The main plan fixes only **"TypeScript MV3 with the team-selected reproducible bundler"**. It says the tooling is chosen during extension setup without changing the contract. Every tool below that is not marked [Spec] is therefore a choice for the team to approve. Most come from the v1 plan; the rest are new suggestions.

### 3.1 Extension (client)

| Tool | Use | Why | Label |
|---|---|---|---|
| **TypeScript** (strict) | All extension code | Required by the main plan; type safety for the contract | [Spec] |
| **Manifest V3** | Extension platform | MV2 no longer runs in current Chrome; required by the main plan | [Spec] |
| **WXT** (Vite-based) | Build, manifest generation, multi-entry (background, popup, options, onboarding, extractor), dev reload, `wxt zip` | Handles MV3 details. Fallback: Vite + `@crxjs/vite-plugin`. | [v1] |
| **React + TypeScript** | Popup, options and onboarding UI | Same stack as the web app (Next.js + React) | [v1] |
| **Tailwind CSS** | UI styling | Same styling system as the web app (main plan *Frontend*) | [Suggestion] |
| **Node.js 22 LTS + npm** (`package-lock.json`, `npm ci`) | Package management | Reproducible installs. The extension has its own `package.json` (main plan *Monorepo*). | [Suggestion] |
| **`@mozilla/readability`** | Readable-text extraction | Mature article extractor (Apache-2.0); runs only on eligible pages | [v1] |
| **`tldts`** | Registrable domain for site rules (`co.uk`, `github.io`) | Correct public-suffix handling | [v1] |
| **`idb`** | Small promise wrapper over IndexedDB | Simple, typed, small | [v1] |
| **`uuid`** (v7) | `event_id`, `install_id`, `visit_session_id`, `batch_id` | The contract requires UUIDv7 event IDs | [Spec: format] / [Suggestion: library] |
| **AJV in standalone mode** | Validates every outgoing payload against the contract JSON Schemas | Required by the main plan (*Contract tests (b)*). **Validators must be precompiled at build time**, because MV3's CSP forbids the `new Function` that AJV uses at runtime. | [Spec: AJV] / [Suggestion: standalone] |
| **`json-schema-to-typescript`** | Generates TS types from `mvp1/packages/contracts-ts/schemas/ext/*.json` | One source of truth: Pydantic → JSON Schema → TS | [Suggestion] |
| **ESLint + `typescript-eslint`** | Lint, including custom rules (no `Date.now` in core, no `chrome.*` outside adapters) | Main plan CI lists `eslint, tsc` | [Spec] |

### 3.2 Testing

| Tool | Use | Label |
|---|---|---|
| **Vitest** | Unit and integration tests | [Spec: main plan *Load / contract testing*] |
| **fast-check** | Property tests (normalization idempotent, privacy never loosens, cap never exceeded, score within 0–100) | [v1] |
| **WXT fake browser** (`@webext-core/fake-browser`) | Simulated `chrome.*` for service-worker integration tests | [v1] |
| **Playwright** | End-to-end tests with a real Chromium and the unpacked build (`--load-extension`, persistent context) | [Spec] |
| **`@axe-core/playwright`** | Accessibility checks on the popup and options pages | [v1] |
| **Schemathesis** | Backend side: the real `/ext/v1` against its OpenAPI spec | [Spec] |
| **pytest** | Mock backend and backend modules (matches `mvp1/`) | [Spec] |

### 3.3 Mock backend and shared contract

| Tool | Use | Label |
|---|---|---|
| **Python 3.12 + FastAPI** in the `mvp1/` uv workspace | `mvp1/tools/mock-ext-backend` imports `autonoetic_contracts` | [Spec: main plan *Mock backend*] |
| **Pydantic v2 → JSON Schema** (`autonoetic_contracts.schema_export`) | The `ext-contract` models live in `mvp1/packages/contracts-py`. JSON Schemas are exported to `contracts-ts`; CI `contract-drift` already checks them. | [Spec] |

---

## 4. Module breakdown

### 4.0 How modules work

- **One module = one focused feature** that you can build, test and commit by itself (§9.5).
- **A module is done** when:
  - its acceptance criteria pass;
  - its tests run green in CI;
  - the privacy canary suite (§8.3) is still green;
  - its rows in [Appendix B](#appendix-b--acceptance-traceability) point to passing tests.
- **Effort scale [Suggestion]** for one developer:
  - **Low** ≈ 1–2 days;
  - **Medium** ≈ 3–5 days;
  - **High** ≈ 1–2 weeks.
- **Paths:**
  - `ext/` means `mvp1/apps/extension/`;
  - `contracts/` means `mvp1/packages/contracts-py/`;
  - `backend/` means `mvp1/services/backend/autonoetic/`.
- **Phases** are the extension spec's delivery phases (§25). Each phase has a completion gate (§10).

| Phase | Modules |
|---|---|
| 0 Contract and test fixtures | M00–M04 |
| 1 Basic extension | M05–M10 |
| 2 Privacy controls | M11–M15 |
| 3 Measurement and deduplication | M16–M18 |
| 4 Importance scoring | M19–M20 |
| 5 Selective processing | M21–M22 |
| 6–7 Memory, identity and evidence (review surfaces) | M23–M25 |
| 8 Deletion and disconnect | M26–M28 |
| 9 Hardening and release | M29–M30 |
| Backend integration (needed for phases 5–8 against the real backend) | B1–B7 |

---

### Phase 0 — Contract and test fixtures

#### M00 — Repository scaffold, manifest and CI

- **Goal:** an empty but buildable MV3 extension with the approved least-privilege manifest, quality gates and CI. It shows "Collection off" and does nothing else.
- **Spec:** extension spec §22 (least privilege), §27 (manifest, APIs, build tooling); main plan *Monorepo*, *CI pipeline*.
- **Tasks:**
  - [ ] Write ADR `mvp1/docs/adr/002-extension-tooling.md` recording the tool choices in §3 (the main plan requires an ADR per architectural decision).
  - [ ] Create `ext/` with WXT + TypeScript strict + React.
  - [ ] Configure the manifest:
    - `manifest_version: 3`;
    - `permissions: [storage, tabs, idle, alarms, identity, scripting, activeTab]`;
    - `optional_host_permissions: ["https://*/*", "http://*/*"]`;
    - `host_permissions`: the Autonoetic API origin only (per build environment);
    - `incognito: "not_allowed"`;
    - extension-page CSP `script-src 'self'; object-src 'self'`.
  - [ ] Explicitly exclude `history`, `cookies`, `webRequest`, `webNavigation`, `debugger` and `unlimitedStorage`.
  - [ ] Set `minimum_chrome_version`. **[Suggestion]** Use `"120"` (when the 30-s alarm minimum arrived); confirm against current Chrome during setup.
  - [ ] Add a manifest `key` for a stable development extension ID, so the OAuth redirect `https://<id>.chromiumapp.org/` stays fixed. **[Suggestion]** Keep the private key out of git.
  - [ ] Add per-environment config (`dev`, `staging`, `pilot`) holding **only** the API origin. No secrets.
  - [ ] Add npm scripts: `dev`, `build`, `zip`, `lint`, `typecheck`, `test`, `test:e2e`.
  - [ ] Add a script that fails if the built manifest's permissions differ from `tests/manifest/approved-permissions.json`.
  - [ ] Add a bundle scan that fails on API-key patterns, remote script URLs or `eval` / `new Function`.
  - [ ] Add CI workflow `.github/workflows/extension-ci.yml`, triggered by `mvp1/apps/extension/**`: install → lint → typecheck → unit → build → manifest check → bundle scan. E2E is added in M04.
  - [ ] Popup placeholder that shows "Collection off".
- **Inputs / outputs:** none → a loadable build at `ext/.output/chrome-mv3/`.
- **Depends on:** nothing. Can start immediately.
- **Files:** `ext/package.json`, `package-lock.json`, `tsconfig.json`, `wxt.config.ts`, `eslint.config.js`, `vitest.config.ts`, `.gitignore`, `README.md`, `entrypoints/background.ts`, `entrypoints/popup/{index.html,main.tsx,App.tsx}`, `src/config/env.ts`, `scripts/check-manifest.mjs`, `scripts/scan-bundle.mjs`, `tests/manifest/approved-permissions.json`; repository root `.github/workflows/extension-ci.yml`; `mvp1/docs/adr/002-extension-tooling.md`.
- **Acceptance criteria:**
  - [ ] `npm ci && npm run build` works on a clean machine.
  - [ ] The unpacked build loads in Chrome with no console errors and shows "Collection off".
  - [ ] The built manifest equals the approved permission set.
  - [ ] CI is green, and the manifest check fails if a permission is added.
- **How to test:** run the scripts locally; load unpacked at `chrome://extensions` in developer mode; open a CI pull request that adds `history` and confirm it fails.
- **Effort:** Low–Medium.
- **Risks:** WXT unsuitable → switch to Vite + CRXJS (same layout). A CI path filter that is too broad → scope it to the extension folder.

#### M01 — Extension contract `ext-contract 1.0.0` in the shared contracts package

- **Goal:** define the extension ↔ backend contract once, as Pydantic models exported to JSON Schema and TypeScript. Today it **does not exist**: Foundation 6 explicitly left it out (`mvp1/docs/evidence/f6.md`).
- **Spec:** main plan *Browser-Extension Integration* (event schemas, endpoints, retry classification), *API and Event Contracts* (problem+json, Idempotency-Key); extension spec §20, §20.1; main plan backlog Foundation 6 ("extension contract").
- **Tasks:**
  - [ ] Add the package `contracts/autonoetic_contracts/ext/` with models, all with `extra="forbid"` (i.e. `additionalProperties: false`):
    - `MetadataEvent` and `ContentEvent` — fields exactly as in the main plan (§6.2 here);
    - `BatchRequest` (≤ 50 events) and `BatchResult` (per-event `{event_id, status: accepted|duplicate|rejected, code, retryable}`);
    - `FeedbackEvent` (Save / Ignore / Delete, exactly once by `event_id`);
    - `ScoringContext` (labels + keyword sets);
    - `ExtConfig`, `PrivacyRule` / `PrivacyRuleSet`;
    - `Command` (`pause_collection`, `purge_queue`, `update_rules`, `revoke`, `disconnect(choice)`) and `CommandAck`;
    - `DeletionRequest` (item / site / period / all) and `DeletionStatus`;
    - `SyncStatus`;
    - `TokenRequest` / `TokenResponse` and `Compat`.
  - [ ] Add an `ext-contract` semver helper. The main plan versions `ext-contract` separately with three-part semver; the shared `compat.py` uses two-part `MAJOR.MINOR` (see C6 in §11). The backend supports the current and the previous minor version.
  - [ ] Add error codes to `ErrorCode` for the extension:
    - `device_revoked`, `consent_withdrawn`, `contract_unsupported`, `metadata_missing`, `privacy_violation`;
    - the proposed `tombstoned` (C9).
  - [ ] Note in the module docstring that `/ext/v1` routes must raise `ProblemError(403, DEVICE_REVOKED)`, because a plain `HTTPException(403)` is reported as 404 by `api/errors.py`.
  - [ ] Add a lint test that fails if any field name in the ext models contains `password`, `cookie`, `token` (except the auth token models), `credential` or `form`.
  - [ ] Export the JSON Schemas to `mvp1/packages/contracts-ts/schemas/ext/`, update `index.json`, and bump `autonoetic-contracts` to **1.1.0** (additive minor) in `CHANGELOG.md`.
  - [ ] Extension side: `scripts/gen-contract.mjs` generates `src/contract/types.gen.ts` (json-schema-to-typescript) and `src/contract/validators.gen.js` (AJV standalone). CI fails if the generated files are stale.
- **Inputs / outputs:** main plan schema text → Python models, JSON Schemas, TS types and precompiled validators.
- **Depends on:** nothing technically. Needs **two approvals**, because it touches `packages/contracts-*` (main plan *Reviews*).
- **Files:** `contracts/autonoetic_contracts/ext/{__init__,events,batch,feedback,scoring,config,commands,deletion,status,auth,compat}.py`; `contracts/autonoetic_contracts/errors.py` (new codes); `contracts/tests/test_ext_contract.py`; `mvp1/packages/contracts-ts/schemas/ext/*.schema.json`; `ext/scripts/gen-contract.mjs`; `ext/src/contract/*.gen.*`.
- **Acceptance criteria:**
  - [ ] All schemas reject unknown fields.
  - [ ] The forbidden-field lint passes.
  - [ ] `contract-drift` CI is green.
  - [ ] TS types and validators are generated and compile.
  - [ ] Tag `ext-contract-v1.0.0` exists (**create only after team approval**; §9.6).
- **How to test:** `uv run pytest` in `contracts-py` (valid and invalid examples per model); `uv run --package autonoetic-contracts python -m autonoetic_contracts.schema_export --check packages/contracts-ts/schemas`; `npm run typecheck` in `ext/`.
- **Effort:** Medium.
- **Risks:**
  - Contract churn later → freeze it with fixtures (M02); additive changes only, as minor versions.
  - Review bottleneck (two approvals) → open this pull request first, because everything else depends on it.

#### M02 — Contract fixtures and acceptance catalogue

- **Goal:** a shared set of example payloads and a checklist of every acceptance scenario, usable **before** any browser code exists (Phase 0 gate).
- **Spec:** extension spec §25 Phase 0; main plan *Contract tests (c)*: "shared fixture set `contracts/fixtures/ext/*.json` replayed against both the mock and the real backend".
- **Tasks:**
  - [ ] Write fixtures for: private (must never be sent, so it is a negative fixture); paused; metadata-only; full processing; Save on a metadata-only page (permission prompt); oversized content (> 100 KB); forbidden field (a `password` key); duplicate batch; stale consent epoch; revoked device; unsupported contract; content without its metadata event; metadata event carrying `readable_text`.
  - [ ] Mark each fixture `expect: valid | invalid` with the expected backend result code.
  - [ ] Write `extension/ACCEPTANCE_CATALOGUE.md`: every spec §24 and §23 item as a checkbox, linked to test IDs (copied from [Appendix B](#appendix-b--acceptance-traceability)).
- **Inputs / outputs:** M01 schemas → fixtures plus the catalogue.
- **Depends on:** M01.
- **Files:** `mvp1/packages/contracts-py/fixtures/ext/*.json` (**[Suggestion]**: inside the contracts package so both Python and TS can read them); `contracts/tests/test_ext_fixtures.py`; `extension/ACCEPTANCE_CATALOGUE.md`.
- **Acceptance criteria:**
  - [ ] Every `valid` fixture validates and every `invalid` fixture fails, in both pytest and the extension's AJV validators.
- **How to test:** pytest over the fixtures; a Vitest test that loads the same files.
- **Effort:** Low.
- **Risks:** fixtures drift from the schemas → a CI test validates them on every run.

#### M03 — Mock extension backend

- **Goal:** a deterministic stand-in for `/ext/v1`, so the extension can be built and privacy-tested without the real backend. The real backend's auth and database work (F7, MVP1 1) has not started yet.
- **Spec:** main plan *Mock backend and contract tests*: FastAPI importing `contracts-py`; scripted scenarios; fault injection (401, 403 revoked, 409, 429 with `Retry-After`, 500, latency); a `/_inspect` endpoint.
- **Tasks:**
  - [ ] Implement every `/ext/v1` endpoint from §6.3 with schema validation from `autonoetic_contracts.ext`.
  - [ ] Implement fake OAuth: the authorize page auto-approves for a test user; the token endpoint does PKCE S256 checks; refresh rotation with **family revocation on reuse**.
  - [ ] Keep idempotency by `event_id` in memory, so a replayed batch returns `duplicate`.
  - [ ] Privacy re-check: a metadata-only event carrying `readable_text` returns 422 `privacy_violation`.
  - [ ] Fault injection via header `X-Mock-Scenario` or a scenario file: 401, 403 `device_revoked`, 403 `consent_withdrawn`, 409 `contract_unsupported`, 409 `tombstoned`, 413, 422, 429 + `Retry-After`, 500, latency, connection drop.
  - [ ] `GET /_inspect` returns every received request body; `POST /_reset` clears it.
  - [ ] Command queue control: `POST /_commands` queues a command for the extension to pull.
  - [ ] Add the package to the uv workspace in `mvp1/pyproject.toml`.
- **Inputs / outputs:** contract models → a running server (for example on `127.0.0.1:8790`).
- **Depends on:** M01, M02.
- **Files:** `mvp1/tools/mock-ext-backend/{pyproject.toml,README.md}`, `mock_ext_backend/{app.py,oauth.py,scenarios.py,store.py}`, `scenarios/*.yaml`, `tests/test_*.py`; `mvp1/pyproject.toml` (workspace member).
- **Acceptance criteria:**
  - [ ] Every M02 fixture gets its expected result.
  - [ ] Every fault scenario returns the documented status and problem+json body.
  - [ ] `/_inspect` records exactly what was sent.
  - [ ] Starts with one command.
- **How to test:** pytest with FastAPI's `TestClient`; replay all fixtures.
- **Effort:** Medium.
- **Risks:** the mock drifts from the real backend → both import the same contract models, and the fixtures are replayed against the real backend in B2.

#### M04 — Test site and Playwright harness

- **Goal:** deterministic web pages and a real-browser test harness for the end-to-end and privacy-leak suites.
- **Spec:** extension spec §23 evaluation evidence; main plan *Testing Strategy* (Playwright).
- **Tasks:**
  - [ ] Build a static test site with a **unique canary string** on every page (title, path or body), for example `CANARY-PRIVATE-7F3A`:
    - `article.html` (long readable article) and `short.html`;
    - `spa/` (pushState routes);
    - `login.html` (password form);
    - `bank.test/` (sensitive-category host);
    - `inject.html` (text telling an AI to change settings);
    - `huge.html` (> 100 KB text);
    - `doc.pdf`;
    - `changing.html` (content changes per load);
    - `iframe.html`;
    - `?token=CANARY` URLs.
  - [ ] Map test hosts to localhost with the Chromium flag `--host-resolver-rules="MAP *.test 127.0.0.1"`. **[Suggestion]**
  - [ ] Harness: a Playwright persistent context with `--disable-extensions-except` and `--load-extension` pointing at the build, plus the mock backend started as a fixture.
  - [ ] Helpers: `enableCollection(mode)`, `setRule(scope, level)`, `pause()`, `advanceIdle()`, `inspectSent()`, `readIndexedDb()`, `killServiceWorker()`.
  - [ ] Add an E2E job to `extension-ci.yml` (Linux, `xvfb-run`).
- **Inputs / outputs:** M00 build + M03 mock → the E2E runner.
- **Depends on:** M00, M03.
- **Files:** `mvp1/tools/ext-test-site/**`; `ext/playwright.config.ts`; `ext/tests/e2e/{fixtures.ts,helpers.ts,smoke.spec.ts}`.
- **Acceptance criteria:**
  - [ ] The smoke test loads the extension, opens the popup and reads "Collection off" in CI.
  - [ ] `inspectSent()` returns an empty list.
- **How to test:** `npm run test:e2e` locally and in CI.
- **Effort:** Medium.
- **Risks:**
  - Extension E2E in CI is flaky → use xvfb rather than headless, retry once, and keep the logic in unit tests.
  - The service worker can't be killed from Playwright directly → use the CDP `ServiceWorker.stopWorker` or `chrome.runtime.reload` workaround, tried during this module.

---

### Phase 1 — Basic extension

#### M05 — Runtime core: clock, platform adapters and message router

- **Goal:** the small foundation every other module uses. Pure logic stays testable; `chrome.*` is wrapped; UI ↔ worker messages are typed and checked.
- **Spec:** extension spec §22 (untrusted pages, no secrets reaching pages); main plan *Deterministic fixtures* (Clock).
- **Tasks:**
  - [ ] `Clock` interface with `SystemClock` and `FakeClock`.
  - [ ] Lint rules: no `Date.now()` or `new Date()` without an argument in `src/core/**`; no `chrome.` in `src/core/**`.
  - [ ] Adapters in `src/platform/` for tabs, windows, idle, alarms, storage, identity, scripting and permissions.
  - [ ] Typed message protocol (`protocol.ts`: request → response union types).
  - [ ] Router that accepts messages **only** from the extension's own pages (`sender.id === chrome.runtime.id` and an extension-page URL). No `externally_connectable`; no `onMessageExternal` listener.
  - [ ] Alarm registry: one place that creates and dispatches named alarms (`flush`, `heartbeat`, `config`, `commands`, `retention`).
- **Inputs / outputs:** none → `src/core/clock.ts`, `src/platform/*`, `src/messaging/*`.
- **Depends on:** M00.
- **Files:** `ext/src/core/clock.ts`, `ext/src/platform/*.ts`, `ext/src/messaging/{protocol,router,client}.ts`, `ext/src/alarms.ts`, `ext/eslint-rules/*`.
- **Acceptance criteria:**
  - [ ] A message from a non-extension sender is rejected (unit test).
  - [ ] The lint rules catch a planted `Date.now()` in core.
- **How to test:** Vitest with the fake browser.
- **Effort:** Low.
- **Risks:** over-engineering → keep the adapters thin (one function per API used).

#### M06 — Local storage layer

- **Goal:** typed, versioned local persistence that survives service-worker restarts (§2.5).
- **Spec:** main plan *Authentication and device registration* (durable state in `chrome.storage.local` / IndexedDB; storage minimized).
- **Tasks:**
  - [ ] IndexedDB schema v1 with stores `activity`, `queue`, `tombstones` and `diag`; an upgrade-function framework.
  - [ ] Typed accessors for `storage.local` (consent, rules, auth, config) and `storage.session` (tabs, access token).
  - [ ] Set `chrome.storage.session.setAccessLevel({accessLevel: "TRUSTED_CONTEXTS"})`, so injected scripts can never read it. This is the default; assert it.
  - [ ] `purgeAll()` (used by disconnect and delete-all) and `purgeWhere(predicate)` (used by scoped deletion).
  - [ ] Lint rule: no direct `chrome.storage` or `indexedDB` use outside `src/storage/`.
- **Inputs / outputs:** M05 adapters → `src/storage/*`.
- **Depends on:** M05.
- **Files:** `ext/src/storage/{db.ts,schema.ts,migrations.ts,local.ts,session.ts,purge.ts}`.
- **Acceptance criteria:**
  - [ ] Data survives a forced service-worker restart.
  - [ ] `purgeAll()` leaves every store empty.
  - [ ] An upgrade from a previous schema keeps data.
- **How to test:** unit tests with `fake-indexeddb`; E2E `killServiceWorker()`, then re-read.
- **Effort:** Medium.
- **Risks:** IndexedDB quota or eviction → small records; daily retention (M28); measure size in M29.

#### M07 — Sign-in, device registration and compatibility check

- **Goal:** bind the browser to the correct Autonoetic account **without trusting any client-supplied user or tenant ID**.
- **Spec:** extension spec §5 step 2, §20 *Authenticate extension*, §22; main plan *Authentication and device registration*, *Compatibility negotiation*.
- **Tasks:**
  - [ ] PKCE (S256) verifier, challenge and `state` generation.
  - [ ] `chrome.identity.launchWebAuthFlow` to `/ext/v1/oauth/authorize`, with redirect `chrome.identity.getRedirectURL("cb")`. A `state` mismatch aborts.
  - [ ] `POST /ext/v1/oauth/token` with `{code, code_verifier, install_id, ext_version, contract_version}`.
  - [ ] Store the access token (15 min) in `storage.session` and the refresh token (30 days, rotating) in `storage.local`.
  - [ ] Refresh on a 401 once; if refresh fails → state `signed_out`.
  - [ ] `POST /ext/v1/devices/register-check` as the connection test.
  - [ ] `GET /ext/v1/compat` on startup and every 6 h **[v1]**. Unsupported → stop sending, keep the queue per retention, and show "Update required".
  - [ ] Show the connected account's email in the popup, so the user can confirm the right account (spec §5 step 2).
  - [ ] Sign-out: revoke locally, clear tokens and stop collection.
- **Inputs / outputs:** mock (later real) OAuth → tokens, `device_id`, compat state.
- **Depends on:** M01, M03, M06.
- **Files:** `ext/src/auth/{pkce.ts,flow.ts,tokens.ts,compat.ts}`.
- **Acceptance criteria:**
  - [ ] Sign-in, sign-out and revoke work end to end against the mock.
  - [ ] Reusing an old refresh token → signed out.
  - [ ] 403 `device_revoked` → collection stopped and queue purged.
  - [ ] 409 `contract_unsupported` → sending stopped and banner shown.
  - [ ] No token value ever appears in a message to a UI page.
- **How to test:** unit tests (PKCE vectors, state mismatch); E2E against M03 fault scenarios; a test that inspects every message the UI receives.
- **Effort:** High.
- **Risks:**
  - The redirect URL changes with the extension ID → stable `key` (M00).
  - The real OAuth server (B1) is not ready → the mock covers it until MVP 4.

#### M08 — Consent onboarding and collection state machine

- **Goal:** collection stays **visibly off** until the user signs in, understands what is collected, picks a starting mode, reviews the private-site list and presses **Enable**.
- **Spec:** extension spec §5 (all 7 steps), §17 (re-enable = new authorized period); project spec §6.4, §14.2; main plan *Consent flows*.
- **Tasks:**
  - [ ] State machine `installed_off → signed_in → reviewing → enabled ⇄ paused → stopped → reviewing`. Every listener checks `state == enabled` first.
  - [ ] Onboarding screens:
    1. what metadata may be collected and when page text may be processed;
    2. what is **never** collected (INV-5);
    3. the three privacy levels;
    4. starting mode: Metadata only or Full processing;
    5. private-site review;
    6. Enable;
    7. connection test and sync state.
  - [ ] Starting mode: **no option preselected [v1]**, with "Metadata only" marked as the recommended choice **[Suggestion]**. This respects the project spec's "default to no collection or metadata-only" without pre-choosing for the user (conflict C2).
  - [ ] Starter private list, with `origin = sensitive_default` (the canonical `privacy_rules` enum): banking and payments, health, government ID, sign-in and auth pages, webmail, `localhost` and private IP ranges. The user can remove any entry. **No AI classification** (project spec §6.4). **[v1]**
  - [ ] Choosing Full processing triggers `chrome.permissions.request` for the optional host permissions. If declined → Metadata only, and the UI says so.
  - [ ] Set the `consent_epoch` at Enable and record `consent_version`. Every event carries the epoch.
  - [ ] Re-enabling after a stop creates a new epoch and never back-fills.
  - [ ] Open onboarding automatically on first install (`runtime.onInstalled`).
- **Inputs / outputs:** M07 auth → consent state and the starter rule list.
- **Depends on:** M06, M07.
- **Files:** `ext/entrypoints/onboarding/**`, `ext/src/consent/{state-machine.ts,epoch.ts,starter-list.ts}`.
- **Acceptance criteria:**
  - [ ] A fresh install plus 10 browsing actions → zero events and zero activity rows (**INV-1**).
  - [ ] Leaving onboarding without Enable → still zero.
  - [ ] No mode is preselected.
  - [ ] Declining the host permission → Metadata only.
  - [ ] No visit before the epoch is ever sent.
- **How to test:** E2E plus `/_inspect` and IndexedDB inspection; unit tests on the state machine (every transition).
- **Effort:** Medium.
- **Risks:** the `tabs` permission shows a "Read your browsing history" install warning → onboarding explains exactly what is and isn't read; no history API is requested.

#### M09 — Tab and navigation observer

- **Goal:** turn tab, window and idle events into candidate observations without any content script.
- **Spec:** extension spec §6 (visit measurement signals), §27 (active-tab and inactivity mechanism).
- **Tasks:**
  - [ ] Listen to `tabs.onUpdated` (URL and title, including SPA pushState), `tabs.onActivated`, `tabs.onRemoved`, `windows.onFocusChanged` and `idle.onStateChanged`.
  - [ ] Build a candidate `{tab_id, window_id, url, title, at}`.
  - [ ] Pass it to the normalizer (M11) and the privacy gate (M12) **before anything is stored**.
  - [ ] Ignore everything unless the state is `enabled`. Ignore incognito tabs defensively, even though the manifest blocks them.
  - [ ] Until M11 and M12 exist, use a stub gate that drops everything, so nothing leaks early.
- **Inputs / outputs:** browser events → candidates.
- **Depends on:** M05, M08.
- **Files:** `ext/src/observe/{observer.ts,candidate.ts}`.
- **Acceptance criteria:**
  - [ ] SPA navigation produces a new candidate.
  - [ ] Nothing is stored while paused or before Enable.
  - [ ] A closed tab ends its engagement interval.
- **How to test:** fake-browser integration tests; E2E on `spa/`.
- **Effort:** Medium.
- **Risks:** duplicate `onUpdated` events → dedupe happens in M16 by session, not here.

#### M10 — Event queue, transport and retries

- **Goal:** reliable delivery of **only already-authorized** events, with bounded, idempotent and visible retries.
- **Spec:** extension spec §21 (all bullets); main plan *Retry classification*, *Error classification*, *Idempotency*.
- **Tasks:**
  - [ ] Enqueue validated events (precompiled AJV) into IndexedDB `queue`.
  - [ ] Flush triggers: 10 queued events, the 60-s `flush` alarm, network regained, popup opened. **[v1]**
  - [ ] Batches of ≤ 50 events, each with a persisted `batch_id` sent as `Idempotency-Key` and reused on retry. **[Suggestion]**
  - [ ] Process per-event results:
    - `accepted` / `duplicate` → remove;
    - `rejected` + `retryable = false` → drop and record a visible failure.
  - [ ] Classify responses as in §6.5: 401 refresh once; 403 stop + purge; 409 contract stop; 413/422 split or drop; 429/5xx/network back off.
  - [ ] Backoff: 30 s, 2 min, 8 min, 30 min, 60 min with full jitter (5 attempts), honouring `Retry-After`. Then mark the batch `failed`, with a visible Retry button. **[v1]** This applies the main plan's "verified browser scheduling minimum" (C7).
  - [ ] **Before every send:** re-check the consent state, token validity and each item's current privacy decision. Purge items that a stricter rule now forbids; drop expired items.
  - [ ] Queue cap of 5,000 events; oldest metadata-only events expire first, and the user is told. **[v1]**
  - [ ] Content items expire after 24 h unsent. **[v1]**
- **Inputs / outputs:** events from M18, M21 and M22 → HTTP calls and queue state.
- **Depends on:** M01, M06, M07.
- **Files:** `ext/src/transport/{queue.ts,flush.ts,backoff.ts,classify.ts,client.ts}`.
- **Acceptance criteria:**
  - [ ] Offline → queued; online → delivered once.
  - [ ] A service worker killed mid-flush → no loss and no duplicates (**INV-7**).
  - [ ] `Retry-After` is honoured.
  - [ ] A stricter rule purges incompatible queued items before the next send.
  - [ ] Every sent body validates against the contract.
- **How to test:** unit tests with `FakeClock` for backoff; fake-browser integration; E2E with mock faults (429, 500, drop).
- **Effort:** High.
- **Risks:**
  - Alarm timing is not exact → backoff is a minimum delay, not a precise time.
  - Silent data loss → the failure state is always visible (M25).

---

### Phase 2 — Privacy controls

#### M11 — URL normalization and page classification

- **Goal:** a stable page identity (`url_id`) that removes noise but keeps meaningful differences, plus page classes that decide what is supported.
- **Spec:** extension spec §8 (measurement rule), §9 (normalize without erasing identity), §27 (URL rules, unsupported page types).
- **Tasks (rule set `norm_v1` [v1]):**
  - [ ] Support only `http` and `https`. Everything else is **unsupported → private**: `chrome://`, `chrome-extension://`, `about:`, `file://`, `view-source:`, `data:`, `blob:`, `devtools:` and the Chrome Web Store.
  - [ ] Lower-case the scheme and host; convert hosts to punycode; drop default ports.
  - [ ] Remove user-info (`user:pass@`).
  - [ ] Remove the fragment, except SPA routes `#/` and `#!/`.
  - [ ] Remove tracking parameters: `utm_*`, `gclid`, `fbclid`, `msclkid`, `mc_cid`, `mc_eid`, `igshid`, `ref_src`.
  - [ ] **Sensitive parameters** (names containing `token`, `auth`, `session`, `code`, `state`, `password`, `passwd`, `key`, `secret`, `signature`, `sig`) → mark the page `sensitive_url`, cap it at Metadata only, and reduce the URL to origin + path.
  - [ ] Sort the remaining query parameters; decode unreserved percent-encodings; remove a trailing slash except on the root.
  - [ ] Keep `www.`. Site rules match the registrable domain anyway.
  - [ ] `url_id = sha256(normalized_url)`. **Never computed for private pages.**
  - [ ] Page classes: `normal`, `pdf_viewer` (metadata only in v1), `sensitive_url`, `unsupported`.
- **Inputs / outputs:** raw URL → `{normalized_url, url_id, page_class, registrable_domain}`.
- **Depends on:** M05 (pure core; can be built in parallel with Phase 1).
- **Files:** `ext/src/core/normalize/{normalize.ts,params.ts,classify.ts}`, `ext/tests/golden/urls.json`.
- **Acceptance criteria:**
  - [ ] A golden table of ≥ 150 URL pairs passes.
  - [ ] `norm(norm(u)) == norm(u)` (property test).
  - [ ] Unsupported schemes → private.
  - [ ] No sensitive parameter value ever appears in a sent URL (E2E `?token=CANARY`).
- **How to test:** Vitest golden table plus fast-check; E2E canary.
- **Effort:** Medium.
- **Risks:**
  - Over-normalization merges distinct pages → conservative rules, the golden table, and a version (`norm_v1`) so rules can change safely.
  - Sensitive data in the URL path → path segments are not altered in v1; recorded as a known limitation (C12).

#### M12 — Privacy rule engine (local hard gate)

- **Goal:** for every candidate, decide **private / metadata-only / full** locally, before scoring, storage or transmission.
- **Spec:** extension spec §7 (levels), §7.1 (precedence and conflict rule), §7.2; main plan boundary invariant 3; project spec §6.4.
- **Tasks:**
  - [ ] Rule model: `{id, scope: site|page, pattern_normalized, level, origin: user|sensitive_default, author: extension|web_app, rule_version}`.
    - Site rules match the registrable domain and its subdomains (`tldts`).
    - Page rules match the exact normalized URL.
  - [ ] Resolution order (spec §7.1). The first step that applies decides:
    1. paused → nothing;
    2. explicit private **page** rule;
    3. explicit private or blocked **site** rule;
    4. page or site **metadata-only** rule;
    5. page or site **full** rule;
    6. the user's default mode.
  - [ ] Conflict rule: at the same step, the more restrictive rule wins until the user changes one.
  - [ ] Unsupported pages → private; `sensitive_url` and `pdf_viewer` are capped at metadata-only.
  - [ ] Output: `{level, privacy_rule_ref: {scope, rule_version}, rule_id}`. Only `scope` and `rule_version` are sent (contract); `rule_id` stays local.
  - [ ] Changes apply immediately: rule edits and pause re-evaluate open tabs without a restart.
- **Inputs / outputs:** M11 output + rules + pause state → a decision.
- **Depends on:** M06, M11.
- **Files:** `ext/src/core/privacy/{rules.ts,resolve.ts,match.ts}`, `ext/src/privacy/gate.ts`.
- **Acceptance criteria:**
  - [ ] A table-driven test of all 6 steps × 3 levels passes.
  - [ ] Property test: adding a rule never loosens a decision unless it is a user-authored rule at a higher-precedence step.
  - [ ] Private page → zero bytes sent and zero local rows (**INV-2**).
  - [ ] Pause takes effect immediately.
- **How to test:** Vitest plus fast-check; E2E canary suite (§8.3).
- **Effort:** Medium–High.
- **Risks:** a precedence bug leaks data → the exhaustive table test, the property test and the blocking canary suite.

#### M13 — Popup

- **Goal:** the quick-control surface the spec requires.
- **Spec:** extension spec §19 *Extension popup*, *Current page state*; §7.2 quick controls.
- **Tasks:**
  - [ ] Show collection status, Pause/Resume and the connected account.
  - [ ] Show the current page's **state**: private, metadata-only, eligible for processing, processed, queued, failed or not collected. Also show *which rule* decided it.
  - [ ] Quick actions: "Don't collect this site", "Don't collect this page", "Metadata only here", "Allow full processing here". Allowing full processing requests the host permission for that origin within the click.
  - [ ] Placeholders for Save / Ignore / Delete (enabled by M22), a settings link and a failure banner area (filled by M25).
  - [ ] Accessibility: keyboard operable, visible focus, and state never shown by colour alone.
- **Inputs / outputs:** messages to and from the worker → UI.
- **Depends on:** M05, M12.
- **Files:** `ext/entrypoints/popup/**`, `ext/src/ui/components/*`.
- **Acceptance criteria:**
  - [ ] Each quick action creates the correct rule, and the page state updates instantly.
  - [ ] axe reports no serious violations.
  - [ ] The popup is interactive in ≤ 200 ms (provisional).
- **How to test:** React component tests; E2E popup flows; axe.
- **Effort:** Medium.
- **Risks:** the popup closes before an async action finishes → the worker owns every action; the popup only sends the message.

#### M14 — Privacy settings page

- **Goal:** full rule management.
- **Spec:** extension spec §19 *Privacy settings*; §7.2 "Review blocked and allowed domains".
- **Tasks:**
  - [ ] Default-mode selector.
  - [ ] Lists of private, metadata-only and full-processing sites and pages, each with remove and edit.
  - [ ] A "starter list" view where each sensitive-default entry can be removed.
  - [ ] Validate input patterns through M11 normalization.
  - [ ] Show pending remote rules that would *loosen* privacy, awaiting the user's confirmation (from M15).
- **Inputs / outputs:** rules ↔ UI.
- **Depends on:** M12, M13.
- **Files:** `ext/entrypoints/options/{index.html,main.tsx}`, `ext/entrypoints/options/privacy/*`.
- **Acceptance criteria:**
  - [ ] Removing a rule re-evaluates open tabs.
  - [ ] An invalid pattern is rejected with a clear message.
  - [ ] Accessible (axe).
- **How to test:** component tests; E2E.
- **Effort:** Medium.
- **Risks:** the user loosens a starter rule by accident → a confirmation step for removing sensitive-default rules. **[Suggestion]**

#### M15 — Config sync, rule sync and command channel

- **Goal:** keep weights, rules and remote commands consistent between the extension, the web app and the backend **without weakening the local gate**.
- **Spec:** extension spec §20 *Manage privacy rules*; main plan *Configuration and rule synchronization*, `/commands`.
- **Tasks:**
  - [ ] `GET /config` (weights, bands, `config_version`) on startup, every 6 h and after a `config` command.
  - [ ] `PUT /privacy-rules` on every local rule change, with `rule_version` incremented.
  - [ ] `GET /commands` on the 60-s alarm. Handle `pause_collection`, `purge_queue`, `update_rules`, `revoke` and `disconnect(choice)` idempotently, each acknowledged once with `POST /commands/{id}/ack`.
  - [ ] Remote rules that **add** restriction apply automatically. Remote rules that **remove** restriction wait for user confirmation (M14) (**INV-6**).
- **Inputs / outputs:** API ↔ local config, rules and commands.
- **Depends on:** M07, M10, M12.
- **Files:** `ext/src/sync/{config.ts,rules-sync.ts,commands.ts}`.
- **Acceptance criteria:**
  - [ ] A restrictive web-app rule applies within one alarm period.
  - [ ] A loosening rule waits for confirmation.
  - [ ] `purge_queue` empties the queue and is acknowledged once.
  - [ ] Repeated delivery of a command is harmless.
- **How to test:** fake-browser integration with the mock's `/_commands`; E2E.
- **Effort:** Medium.
- **Risks:** polling every 60 s costs battery or network → a single small GET, skipped while signed out; measured in M29.

---

### Phase 3 — Measurement and deduplication

#### M16 — Visit sessions and revisits

- **Goal:** count visits reproducibly: **one counted visit per normalized URL per 30-minute session**.
- **Spec:** extension spec §8 (visit count, revisit), §24 ("unless a defined new-information event occurs").
- **Tasks [v1 definitions]:**
  - [ ] Visit session: starts at the first qualifying navigation to a `url_id` and lasts 30 min from its start. Refreshes, back/forward and duplicate events inside it add nothing.
  - [ ] New-information event: inside an open session, a new counted visit only if `content_version_id` changes (full pages) or the title changes (metadata-only pages).
  - [ ] Revisit: a counted visit in a **later** session for the same `url_id` (`is_revisit = true`).
  - [ ] Recency input: store the time of each counted visit (decay is applied once, in M20).
  - [ ] Persist session state in `storage.session` and `activity`, so restarts don't double-count.
- **Inputs / outputs:** gated candidates → `{visit_session_id, visit_count_in_session, is_revisit}`.
- **Depends on:** M09, M11, M12.
- **Files:** `ext/src/core/sessions/visit-session.ts`, `ext/src/measure/sessions.ts`.
- **Acceptance criteria:**
  - [ ] 10 refreshes in 5 minutes → 1 visit.
  - [ ] A revisit after 31 min → new session and `is_revisit`.
  - [ ] Deterministic replay: the same event script → identical records.
- **How to test:** Vitest with `FakeClock` and recorded event scripts (§8.4); E2E on `changing.html`.
- **Effort:** Medium.
- **Risks:** an ambiguous spec reading of a "30-minute session" (fixed window vs sliding) → fixed window **[v1]**, listed for confirmation (Q4).

#### M17 — Active engagement time

- **Goal:** measure **active** attention only, capped at 30 minutes per session.
- **Spec:** extension spec §8 (engagement: active time from load until navigation, tab loss or inactivity; cap 30 min; idle and background tabs excluded), §24.
- **Tasks:**
  - [ ] Time counts only while the tab is the active tab of the **focused** window **and** `chrome.idle` reports `active` (detection interval 60 s). **[v1]**
  - [ ] Store the interval start and a heartbeat (`heartbeat` alarm) in `storage.session`.
  - [ ] On wake, an interval whose last heartbeat is > 2 min old is closed at that heartbeat (conservative). **[v1]**
  - [ ] Cap at 1,800 s per visit session.
- **Inputs / outputs:** focus, idle and tab events → `engagement_active_s`.
- **Depends on:** M09, M16.
- **Files:** `ext/src/core/engagement/intervals.ts`, `ext/src/measure/engagement.ts`.
- **Acceptance criteria:**
  - [ ] 45 min of reading → 1,800 s.
  - [ ] A background tab for 1 h → 0 s.
  - [ ] 10 min idle on the active tab → excluded.
  - [ ] A killed worker loses or duplicates no more than the heartbeat rule allows.
- **How to test:** `FakeClock` replay scripts; property test (never above the cap, never negative); E2E with `advanceIdle()`.
- **Effort:** High.
- **Risks:**
  - Worker restarts → the heartbeat rule.
  - Reading video with no input counts as idle → accepted limitation of `chrome.idle` (documented).

#### M18 — Event identity and deduplication

- **Goal:** one event per meaningful occurrence; content is reused when unchanged; deleted items never come back.
- **Spec:** extension spec §9 (all bullets), §16 step 6 (re-extraction prevention).
- **Tasks:**
  - [ ] `event_id` = UUIDv7, created when the observation is committed locally and **reused on every retry**.
  - [ ] One metadata event per visit session. Long sessions are checkpointed on the alarm and update the same `event_id` until sent. **[v1]**
  - [ ] `content_version_id = sha256(normalized readable text)`. If it is unchanged since the last accepted content for that `url_id` → no new content event.
  - [ ] Local tombstone cache that blocks re-sending a deleted `url_id` or `content_version_id`.
- **Inputs / outputs:** session and engagement data → queued events with stable IDs.
- **Depends on:** M10, M16, M17.
- **Files:** `ext/src/core/identity/{event-id.ts,content-version.ts}`, `ext/src/dedupe/tombstones.ts`.
- **Acceptance criteria:**
  - [ ] A retried batch never produces two IDs for one visit.
  - [ ] Unchanged content → no second content event.
  - [ ] Changed content → a new `content_version_id`.
  - [ ] A mock replay returns `duplicate` for every event.
- **How to test:** unit tests; E2E replay against the mock.
- **Effort:** Medium.
- **Risks:** hashing large text in the worker is slow → `crypto.subtle.digest` on ≤ 100 KB is fast; measured in M29.

---

### Phase 4 — Importance scoring

#### M19 — Scoring context and relevance components (G, P, I)

- **Goal:** compute goal, project and interest relevance from the **minimum** data the backend shares.
- **Spec:** extension spec §10 (G 30%, P 20%, I 15%), §20 *Fetch scoring context*; main plan `/scoring-context` ("labels + keyword sets (v1); embeddings optional later", ETag).
- **Tasks:**
  - [ ] `GET /scoring-context` with ETag, every 6 h and on a config change; cache in `storage.local`.
  - [ ] Keyword-set relevance **[v1]**: BM25-style term overlap between the page title (plus readable text when full processing is already permitted) and each active goal, project and interest keyword set. Take the best match per category, scaled to 0–100.
  - [ ] **Never** score private content. Metadata-only pages use the title only.
  - [ ] Empty context (no goals yet) → G = P = I = 0, stated in the score explanation.
- **Inputs / outputs:** context + page text → `{G, P, I}`.
- **Depends on:** M15, M18.
- **Files:** `ext/src/scoring/context.ts`, `ext/src/core/scoring/relevance.ts`.
- **Acceptance criteria:**
  - [ ] Golden relevance vectors pass.
  - [ ] Private and paused pages are never scored.
  - [ ] ETag 304 → no re-download.
- **How to test:** Vitest with fixture contexts; mock ETag scenario.
- **Effort:** Medium.
- **Risks:**
  - Keyword relevance is weak, so important pages score below 61 → Save always works; weights are provisional and calibrated later.
  - Real goal data exists only from MVP 3 → the mock context until then (C10).

#### M20 — Importance score, bands and explanation

- **Goal:** the transparent, reproducible score and its treatment bands.
- **Spec:** extension spec §10 formula and bands, §24 ("reproducible from stored component values").
- **Tasks:**
  - [ ] `Importance = 0.30G + 0.20P + 0.15I + 0.10V + 0.10E + 0.15F`. Weights and bands come from `config_version` (`weights_version`, for example `extw_1`).
  - [ ] **V** (visit frequency with recency): `min(100, 25 × Σ exp(−age_days / 7))` over counted visits in the last 30 days. **Recency decay lives only here.** **[v1]**
  - [ ] **E** = `min(100, 100 × capped_active_s / 1800)`. **[v1]**
  - [ ] **F** = 100 if Saved, else 0. **Ignore** does not lower the score; it marks the item `suppressed`, so it is never processed or promoted. **[v1]** (Q5)
  - [ ] Bands: 0–30 low, 31–60 medium, 61–80 important, 81–100 very important.
  - [ ] Store the components, `weights_version` and score on every event (the contract's `importance` object).
  - [ ] A human-readable explanation string for the review screens.
  - [ ] Low-band pages never trigger extraction.
- **Inputs / outputs:** G, P, I, V, E, F → `{score, components, weights_version, band}`.
- **Depends on:** M16, M17, M19.
- **Files:** `ext/src/core/scoring/{score.ts,bands.ts,explain.ts}`, `ext/tests/golden/scores.json`.
- **Acceptance criteria:**
  - [ ] 50 golden vectors → exact expected scores.
  - [ ] Band boundaries 30/31, 60/61 and 80/81 are correct.
  - [ ] The score is recomputable from the stored components.
  - [ ] Low score → no content request.
- **How to test:** Vitest golden vectors and a property test (0 ≤ score ≤ 100).
- **Effort:** Low–Medium.
- **Risks:** floating-point rounding differs between client and backend → round to an integer at the end, with one documented rounding rule.

---

### Phase 5 — Selective content processing

#### M21 — Readable-text extraction

- **Goal:** send readable text **only** for authorized, eligible pages, without ever reading form inputs.
- **Spec:** extension spec §11 steps 1–6, §22 (untrusted page instructions), §24; main plan content event (≤ 100 KB).
- **Tasks:**
  - [ ] Eligibility check. **All** of these must hold:
    - state is `enabled`;
    - level is `full` and the host permission is granted;
    - page class is `normal`;
    - the page is not tombstoned and not suppressed;
    - score ≥ 61 **or** the user pressed Save.
  - [ ] Inject the bundled extractor into the **main frame only** with `scripting.executeScript({files})`.
  - [ ] The extractor clones the DOM, **removes `input`, `textarea`, `select`, `[contenteditable]`, `[type=password]` and hidden elements**, runs Readability, and returns `{text, title, lang, length}` with whitespace collapsed.
  - [ ] Truncate at 100 KB, with `truncated = true`.
  - [ ] Treat the text as **data only**: no code path interprets it, and nothing in it changes settings.
  - [ ] Build the content event (`readable_text`, `extraction_method: "readability@<version>"`, `language`, `content_version_id`). It is sent only after its metadata event is accepted.
  - [ ] Extraction failure → processing state `failed`, shown to the user. Metadata is still recorded.
- **Inputs / outputs:** an eligible tab → a queued content event.
- **Depends on:** M12, M18, M20.
- **Files:** `ext/entrypoints/extractor.ts` (unlisted script), `ext/src/extract/{eligibility.ts,inject.ts,sanitize.ts}`.
- **Acceptance criteria:**
  - [ ] Metadata-only page → `executeScript` is never called (**INV-3**).
  - [ ] Score 60 → no extraction; score 61 with full → extraction (**INV-4**).
  - [ ] `login.html` → no input values in the payload (**INV-5**).
  - [ ] `huge.html` → capped at 100 KB and flagged.
  - [ ] `inject.html` → settings unchanged.
- **How to test:** unit tests on eligibility; E2E canary suite.
- **Effort:** Medium–High.
- **Risks:**
  - Readability fails on SPAs → a visible `failed` state; no fallback scraper in v1.
  - Injection fails on restricted pages → those pages are classified `unsupported`.

#### M22 — Feedback: Save, Ignore and Delete

- **Goal:** the explicit user signals and their exact effects.
- **Spec:** extension spec §10 *Explicit save*, §15; main plan `/feedback` ("exactly once by `event_id`").
- **Tasks:**
  - [ ] Popup and review buttons produce a `FeedbackEvent` with a UUIDv7 `event_id`, debounced so a double-click sends one event.
  - [ ] **Save** → F = 100 and durable-memory eligibility.
    - If the page is private or metadata-only, **ask for page-specific full-processing permission first**: create a page rule and request the host permission within the click.
    - Declining sends nothing.
  - [ ] **Ignore** → `suppressed` (never extracted or promoted). The raw record is kept until retention expiry.
  - [ ] **Delete** → immediate local purge, a local tombstone and `POST /deletions` (scope item); M26 handles status.
- **Inputs / outputs:** user clicks → feedback events and local state.
- **Depends on:** M10, M12, M13, M21.
- **Files:** `ext/src/feedback/{save.ts,ignore.ts,delete.ts}`.
- **Acceptance criteria:**
  - [ ] Double-click → one event.
  - [ ] After Ignore → never extracted or promoted.
  - [ ] Delete → gone locally at once.
  - [ ] Save on a metadata-only page asks first.
- **How to test:** unit tests; E2E with `/_inspect`.
- **Effort:** Medium.
- **Risks:** the user expects Save to override privacy silently → the prompt explains why permission is needed (spec requirement).

---

### Phases 6–7 — Review surfaces (memory, identity, evidence)

#### M23 — Activity review ("what was collected and why")

- **Goal:** the user can see every collected item, why it was collected and its processing state, and delete it.
- **Spec:** extension spec §7.2 ("See what was collected and why"), §19 *Activity review*.
- **Tasks:**
  - [ ] An options tab listing local activity: source, time, privacy level and the rule that set it, score with components and explanation, processing state, and Delete.
  - [ ] Filter by site and date; paginate.
  - [ ] With contract 1.1 (C9): merge the server view from `GET /activity`.
- **Inputs / outputs:** IndexedDB (and later the API) → UI.
- **Depends on:** M14, M20, M22.
- **Files:** `ext/entrypoints/options/activity/*`.
- **Acceptance criteria:**
  - [ ] Every collected item appears with all fields.
  - [ ] Private pages never appear.
  - [ ] Delete works from the list.
- **How to test:** component tests from fixtures; E2E.
- **Effort:** Medium.
- **Risks:** a large list is slow → pagination and an IndexedDB index on time.

#### M24 — Memory and identity review

- **Goal:** the spec's memory-review and identity-review surfaces.
- **Spec:** extension spec §19 *Memory review* (temporary / possible / durable with evidence, confidence, correction and deletion) and *Identity review* (Same Person / Different People / Not Sure); §13, §15.
- **Tasks:**
  - [ ] **If contract 1.1 is approved [v1 proposal]:**
    - `GET /memory?tier=`, `POST /memory/{id}` (save / ignore / delete / correct);
    - `GET /identity-reviews`, `POST /identity-reviews/{id}` (same / different / not_sure).
  - [ ] **Fallback:** deep links to the web app's memory and identity pages.
  - [ ] "Not sure" → no merge and no repeat prompt within 30 days (with B6).
- **Inputs / outputs:** backend memory and identity data → UI and actions.
- **Depends on:** M23; B5 and B6 (or the web-app pages).
- **Files:** `ext/entrypoints/options/{memory,identity}/*`.
- **Acceptance criteria:**
  - [ ] Each screen renders from fixtures.
  - [ ] Each action reaches the backend exactly once.
  - [ ] The fallback links open the right web-app page.
- **How to test:** component tests; E2E against the mock (contract 1.1 scenarios).
- **Effort:** Medium.
- **Risks:** contract 1.1 not approved, or web-app pages missing → decide in Q1 before starting this module.

#### M25 — Failure and sync-status surface

- **Goal:** every failure is visible, with safe retry guidance. Partial failure never broadens collection.
- **Spec:** extension spec §19 *Failure state*, §20 *Read sync status*, §21.
- **Tasks:**
  - [ ] Popup banner plus an options "Status" tab covering offline, auth, permission, queue, processing and deletion failures.
  - [ ] Each failure has a specific message and a safe action (Retry, Sign in again, Grant permission, Update extension).
  - [ ] `GET /status` (queue, processing, failures, last success, without payloads) merged with local queue state.
- **Inputs / outputs:** queue, auth and API status → UI.
- **Depends on:** M10, M13.
- **Files:** `ext/src/status/*`, `ext/entrypoints/options/status/*`.
- **Acceptance criteria:**
  - [ ] Each failure type shows its message and action.
  - [ ] No failure path changes privacy settings.
- **How to test:** E2E with every mock fault.
- **Effort:** Low–Medium.
- **Risks:** too many alerts → one banner with the most severe failure; details in the tab.

---

### Phase 8 — Deletion and disconnect

#### M26 — Scoped deletion

- **Goal:** delete one item, one site, a period or all extension data, locally at once and then on the backend, with verifiable status.
- **Spec:** extension spec §7.2, §16 (steps 1–7); main plan *Deletion orchestration* (statuses `in_progress / completed / partially_failed`).
- **Tasks:**
  - [ ] Deletion UI for each scope, with a confirmation that explains what is removed.
  - [ ] Local purge first (activity, queue, tombstone added), then `POST /deletions` (with `Idempotency-Key`).
  - [ ] Poll `GET /deletions/{id}` and show progress and partial failure, with a safe retry.
  - [ ] Keep deletion and blocking as separate actions. Deleting a site does not create a privacy rule by itself; the confirmation offers an optional "Also stop collecting this site" checkbox. **[Suggestion]**
- **Inputs / outputs:** user choice → local purge plus a backend request.
- **Depends on:** M10, M22; B7 for the real cascade.
- **Files:** `ext/src/deletion/{scopes.ts,local-purge.ts,request.ts}`, `ext/entrypoints/options/delete/*`.
- **Acceptance criteria:**
  - [ ] Every scope leaves no local rows.
  - [ ] Status polling shows all three states.
  - [ ] A revisited deleted page is not re-extracted (tombstone).
- **How to test:** IndexedDB inspection in E2E; mock deletion scenarios; real cascade checked with B7.
- **Effort:** Medium.
- **Risks:** the user believes backend deletion finished when it hasn't → status stays visible until `completed`.

#### M27 — Disconnect choices and re-enable

- **Goal:** the three approved disconnect choices, explained before confirmation.
- **Spec:** extension spec §17; main plan *Extension boundary*, disconnect states `usable / excluded / delete_requested / deleted`.
- **Tasks:**
  - [ ] Disconnect flow with three choices:
    - **Stop collection only** (default, least destructive);
    - **Stop and ignore existing** (`stop_and_exclude`);
    - **Stop and delete all**.
  - [ ] Show a plain summary of what remains and what is deleted for each choice.
  - [ ] For every choice: stop alarms, purge the queue, revoke tokens and set the state to `stopped`. Then call the backend for the chosen choice (via the B1 disconnect endpoint or `/deletions` scope `all`; see C11).
  - [ ] Data kept under Stop-only can still be deleted later.
  - [ ] Re-enable → back to onboarding, a **new consent epoch**, no import of the stopped period.
  - [ ] Handle the incoming `disconnect(choice)` command (from the web app) the same way.
- **Inputs / outputs:** user choice → local state plus the backend retained-data policy.
- **Depends on:** M15, M26; B7.
- **Files:** `ext/src/deletion/disconnect.ts`, `ext/entrypoints/options/disconnect/*`.
- **Acceptance criteria:**
  - [ ] Each choice produces the stated collection and memory behaviour (backend state `usable` / `excluded` / `deleted`).
  - [ ] Re-enable imports nothing.
- **How to test:** E2E against the mock; integration against the real backend at MVP 4.
- **Effort:** Medium.
- **Risks:** the contract has no explicit "disconnect" endpoint for an extension-initiated choice (C11) → resolve in M01 review.

#### M28 — Local retention jobs

- **Goal:** local data never outlives its retention period.
- **Spec:** extension spec §18; main plan *Retention schedule*.
- **Tasks:**
  - [ ] A daily `retention` alarm (also run on startup) that deletes:
    - raw activity > 30 days;
    - diagnostic log > 7 days;
    - content queue items > 24 h;
    - metadata queue items > 30 days;
    - tombstones past the backend tombstone period.
  - [ ] Log counts only (no URLs) to `diag`.
- **Inputs / outputs:** clock + stores → purged rows.
- **Depends on:** M06.
- **Files:** `ext/src/retention/jobs.ts`.
- **Acceptance criteria:**
  - [ ] With `FakeClock`, exactly the expired rows are deleted at each boundary.
- **How to test:** Vitest with `fake-indexeddb` and `FakeClock`.
- **Effort:** Low.
- **Risks:** a missed run while the browser is closed → also runs on startup.

---

### Phase 9 — Hardening and release

#### M29 — Hardening: security review, performance and reliability drills

- **Goal:** evidence that the extension is safe, light and robust before controlled use.
- **Spec:** extension spec §22, §23 (performance: "targets set after profiling"), Phase 9 gate.
- **Tasks:**
  - [ ] Security review against the §7.6 checklist; record results in `extension/evidence/security-review.md`.
  - [ ] Dependency audit (`npm audit` / OSV-Scanner) and licence check (no copyleft in the bundle without approval).
  - [ ] Performance profiling on a scripted browsing workload. Provisional targets **[v1]**:
    - no long tasks on non-eligible pages;
    - extraction ≤ 150 ms p95;
    - service worker ≤ 50 MB;
    - ≤ 1 batch request per minute;
    - ≤ 20 MB local storage after 30 simulated days;
    - popup ≤ 200 ms.
    Finalize the targets from the measurements.
  - [ ] Reliability drills:
    - 2 h offline;
    - repeated worker kills;
    - expired or revoked refresh token;
    - 30 min of backend 500s;
    - a rule tightened with 200 events queued;
    - a contract mismatch.
  - [ ] Re-verify the Chrome facts this plan relies on (§11 A3) against current Chrome documentation.
- **Inputs / outputs:** the full build → reports.
- **Depends on:** all of M00–M28.
- **Files:** `ext/tests/perf/*`, `extension/evidence/{security-review,performance,reliability}.md`.
- **Acceptance criteria:**
  - [ ] All drills behave as expected.
  - [ ] Targets are met, or deviations are recorded and accepted.
  - [ ] No high-severity audit finding is open.
- **How to test:** Playwright + CDP performance metrics; chaos scripts against the mock.
- **Effort:** Medium.
- **Risks:** late discovery of a design problem → run a small performance smoke test from Phase 3 onward. **[Suggestion]**

#### M30 — Packaging and release

- **Goal:** a versioned, installable build for controlled use.
- **Spec:** extension spec Phase 9 ("pilot packaging"); main plan *Required accounts* (Chrome Web Store developer account, or unlisted or unpacked distribution), tags `ext-v{x.y.z}`.
- **Tasks:**
  - [ ] Set the manifest `version` and tag `ext-v1.0.0` (only after approval).
  - [ ] `npm run zip` produces the upload artifact.
  - [ ] Write the privacy-practices text: single purpose, data use, no sale, limited use, and the permission justifications (`tabs`, `idle`, `scripting`, optional host access).
  - [ ] Choose distribution: an **unlisted Chrome Web Store item [v1]**, or the unpacked build for registered testers.
  - [ ] Write the release checklist (§9.3).
- **Inputs / outputs:** the M29-approved build → a release artifact.
- **Depends on:** M29.
- **Files:** `ext/store/{listing.md,privacy-practices.md}`, `extension/evidence/release-v1.0.0.md`.
- **Acceptance criteria:**
  - [ ] The full acceptance suite (Appendix B) is green.
  - [ ] The team approves controlled use (Phase 9 gate).
- **How to test:** install the zip in a clean Chrome profile; run the manual checklist (§8.6).
- **Effort:** Low–Medium.
- **Risks:** Web Store review delay or rejection → submit the unlisted item early; unpacked fallback.

---

### Backend integration modules (B1–B7)

These live in the main backend (`mvp1/services/backend/autonoetic/`). They belong to the Platform and Data workstreams, not only the extension. They are listed here because extension phases 5–8 can only be **verified** against the real backend once they exist. Until then, the mock (M03) stands in.

**Prerequisites in the main plan:**

- F7 (security skeleton: auth, RLS, consent, outbox);
- MVP1 1 (accounts);
- MVP1 2–5 (ingestion, parsing, extraction, deletion);
- MVP 2 identity;
- MVP 3 goals and behaviour.

**None of these have started yet** (`mvp1/README.md` §12).

| ID | Module | Goal and main tasks | Depends on | Acceptance and tests | Effort |
|---|---|---|---|---|---|
| **B1** | `/ext/v1` router, device OAuth and tokens | Authorize page "Connect this browser" (requires a web session); PKCE token endpoint; `devices` and `device_tokens` tables; 15-min access / 30-day rotating refresh with family revocation; `register-check`; `compat`; per-device rate limits; request size limits. The user comes from the token **only**. `ProblemError` for 403 codes. | M01, F7, MVP1 1 | Cross-user token misuse → 403; refresh reuse revokes the family; a forged `user_id` is ignored; the isolation suite includes `/ext/v1` | High |
| **B2** | Event validation and idempotent ingestion | Validate `events:batch`; privacy re-check (content fields on a metadata-only event → 422 `privacy_violation` + security audit event); consent-epoch check; idempotent insert of `source_items(kind=browser_visit, provider_item_id=url_id)`, `activity_events(browser.visit_session)` and `evidence`, plus an outbox event in the same transaction. Works with Neo4j disabled. | B1, MVP1 2 | Replay → `duplicate`; metadata with `readable_text` → 422; Neo4j down → accepted; M02 fixtures replayed; Schemathesis | Medium |
| **B3** | Scoring context, config, rules and commands | `GET /scoring-context` (labels + keyword sets from goals, projects and interests; ETag); `GET /config` (`config_version` weights and bands); `PUT /privacy-rules` (mirror into `privacy_rules`; the extension stays the enforcement point); `GET /commands` + ack (web-app actions create commands). | B1; goals from MVP 3 | Context holds only labels and keywords; a stricter web-app rule becomes `update_rules`; commands are acknowledged once | Medium |
| **B4** | Content processing pipeline | `POST /content` only for an accepted `full` metadata event (else 409 `metadata_missing`); tombstone check; `document_versions` keyed by `content_version_id` (reused if unchanged); chunk → embed → summary, topics, entity proposals through the core pipeline; evidence records. | B2, MVP1 3–4 | Only authorized content is processed; unchanged content is reused; tombstoned content is rejected | High |
| **B5** | Browser memory lifecycle | `behaviour_observations(observation_type=browser_interest)`. Spec §12 rules as versioned config: temporary 7 d → possible interest (topic ≥ 3 times in 7 d); possible → durable (≥ 5 visits across ≥ 2 weeks, or Save); possible demoted after 30 d without reinforcement; durable → possible after 60 d. Corrections and deletes override reinforcement. | B4, MVP 3 behaviour | Fake-clock timelines hit every promotion and demotion on the configured day; Save promotes; no memory without evidence | Medium |
| **B6** | Identity, relationships and conflicts for browser evidence | Browser evidence submits identity candidates only; the core identity service decides with the spec §13 policy (same email → merge; same name + context > 90% → merge; 50–90% → ask; < 50% → separate, no repeated prompts). Relationship owner and status (spec §13.1). Conflicts through the global hierarchy; superseded evidence preserved (spec §14). | B4, MVP 2 identity | Spec §13 and §13.1 tables as fixtures; supersession keeps history; no uncertain auto-merge | Medium |
| **B7** | Deletion cascade, disconnect, retention and status | Spec §16 steps 1–7 via the core deletion orchestrator (C29): exclusively derived facts, summaries, chunks, embeddings, graph edges and suggestions removed; shared memories recomputed; hash-only tombstone. Disconnect sets `retained_data_policy`. Retention jobs (raw 30 d, temporary 7 d, possible 30 d). `GET /status` without payloads. | B2–B6, MVP1 5 | Zero residue in PostgreSQL, Chroma, Neo4j and object storage; re-ingestion blocked; each disconnect choice correct; status never contains URLs or text | High |

---

## 5. Module order and dependency map

### 5.1 Dependency graph

```mermaid
flowchart TD
  M00[M00 scaffold] --> M05[M05 runtime core]
  M01[M01 contract] --> M02[M02 fixtures] --> M03[M03 mock backend]
  M00 --> M04[M04 E2E harness]
  M03 --> M04
  M05 --> M06[M06 storage]
  M05 --> M11[M11 URL normalizer]
  M06 --> M07[M07 auth]
  M01 --> M07
  M03 --> M07
  M07 --> M08[M08 consent]
  M08 --> M09[M09 observer]
  M06 --> M10[M10 queue/transport]
  M07 --> M10
  M06 --> M12[M12 privacy engine]
  M11 --> M12
  M12 --> M13[M13 popup] --> M14[M14 settings]
  M10 --> M15[M15 sync/commands]
  M12 --> M15
  M09 --> M16[M16 sessions]
  M12 --> M16
  M16 --> M17[M17 engagement]
  M17 --> M18[M18 identity/dedupe]
  M10 --> M18
  M15 --> M19[M19 relevance]
  M18 --> M19 --> M20[M20 score]
  M20 --> M21[M21 extraction]
  M21 --> M22[M22 feedback]
  M13 --> M22
  M22 --> M23[M23 activity review] --> M24[M24 memory/identity review]
  M10 --> M25[M25 failure surface]
  M22 --> M26[M26 deletion] --> M27[M27 disconnect]
  M06 --> M28[M28 retention]
  M24 & M25 & M27 & M28 --> M29[M29 hardening] --> M30[M30 release]
  B1[B1 ext API/auth] --> B2[B2 ingestion] --> B4[B4 content] --> B5[B5 lifecycle]
  B1 --> B3[B3 context/config]
  B4 --> B6[B6 identity/conflicts]
  B5 & B6 --> B7[B7 deletion/retention]
```

### 5.2 Recommended build sequence (one developer)

| Step | Modules | Why this order |
|---|---|---|
| 1 | **M01**, then **M00** (start M00 while M01 waits for review) | The contract unblocks everything and needs two approvals; the scaffold does not depend on it |
| 2 | M02 → M03 → M04 | Phase 0 gate: privacy scenarios can be replayed before browser logic exists |
| 3 | M05 → M06 → M11 | Core and storage; the normalizer is pure and quick to test |
| 4 | M07 → M08 → M09 | Sign-in and consent before any observation |
| 5 | M12 → M10 | The privacy gate **before** the transport, so nothing can be sent ungated |
| 6 | M13 → M14 → M15 | Phase 2 gate (privacy controls) |
| 7 | M16 → M17 → M18 | Phase 3 gate (measurement) |
| 8 | M19 → M20 | Phase 4 gate (scoring) |
| 9 | M21 → M22 | Phase 5 gate (against the mock; real verification needs B4) |
| 10 | M25 → M23 → M24 | Review surfaces (M24 waits for decision Q1) |
| 11 | M28 → M26 → M27 | Phase 8 (mock first; real cascade needs B7) |
| 12 | M29 → M30 | Phase 9 gate |

**Note:** Step 5 puts M12 before M10 on purpose. The spec's phase numbering puts privacy (Phase 2) after transport (Phase 1), but building the gate first means no early build can ever transmit ungated data. M09 uses a drop-everything stub gate until M12 exists. **[Suggestion]**

### 5.3 What can be built in parallel

| Parallel track | Modules | Condition |
|---|---|---|
| Pure core logic | M11, M16 core, M17 core, M20 core | Only needs M05 (Clock); no browser APIs |
| UI shells | M13, M14, M23 layouts with fixture data | Only needs M05 messaging types |
| Python side | M03 (mock), then B1–B7 | M01 must be merged; B-modules also need their main-plan prerequisites |
| Test assets | M04 test site, golden tables (URLs, scores) | Independent of runtime code |

If a second team member helps, a natural split is **client logic (M05–M22)** vs **UI + test infrastructure (M04, M13, M14, M23–M25)**.

---

## 6. Integration plan

### 6.1 Boundary rules [Spec: main plan]

1. The extension talks **only** to `/ext/v1` over HTTPS. It never touches PostgreSQL, Chroma, Neo4j, Redis or object storage.
2. Acceptance needs only the PostgreSQL write; the graph is optional.
3. Privacy is decided locally; the backend can only make a decision **more** restrictive.
4. The backend derives the user from the token, never from a client field.

### 6.2 Data formats [Spec: main plan *Event schemas*]

**Metadata event** (`ext-contract/1.0.0/metadata-event`):

```json
{
  "event_id": "uuidv7 (client-generated, idempotency key)",
  "event_version": "1.0.0",
  "install_id": "uuid",
  "consent_epoch": "2026-12-01T10:00:00Z",
  "observed_at": "timestamp",
  "visit_session_id": "uuid (30-min session rule)",
  "privacy_level": "metadata_only | full",
  "privacy_rule_ref": {"scope": "site|page|default", "rule_version": 12},
  "url_id": "sha256(normalized_url)",
  "normalized_url": "string | null (only when the privacy level permits)",
  "domain": "string",
  "title": "string | null",
  "visit_count_in_session": 1,
  "engagement_active_s": 312,
  "is_revisit": true,
  "importance": {"score": 64, "components": {"G": 70, "P": 55, "I": 40, "V": 30, "E": 52, "F": 0}, "weights_version": "extw_1"},
  "content_version_id": "sha256(readable_text) | null",
  "processing_state": "metadata_only | eligible | queued_content",
  "retry_count": 0
}
```

- **Content event** adds `readable_text` (≤ 100 KB), `extraction_method`, `language` and `content_version_id` (required). It is accepted only when `privacy_level = full` and it references an accepted metadata event.
- **No** password, form, cookie, token or credential field exists. `additionalProperties: false`.
- **Private events are never created**, so `private` is not a valid `privacy_level` value on the wire.

### 6.3 Endpoints (`/ext/v1`) and the modules that use them

| Endpoint | Purpose | Extension module | Backend module |
|---|---|---|---|
| `/oauth/authorize` (via `launchWebAuthFlow`), `POST /oauth/token`, `POST /devices/register-check` | Sign-in, device binding, connection test | M07 | B1 |
| `GET /compat` | Contract compatibility | M07 | B1 |
| `POST /events:batch` (≤ 50) | Metadata events | M10, M18 | B2 |
| `POST /content` | One content event | M21 | B4 |
| `GET /scoring-context` (ETag) | Goal, project and interest labels + keywords | M19 | B3 |
| `POST /feedback` | Save / Ignore / Delete, exactly once | M22 | B2/B5 |
| `GET /config`, `PUT /privacy-rules` | Weights and bands; rule mirror | M15 | B3 |
| `GET /commands`, `POST /commands/{id}/ack` | Web-app → extension commands | M15, M27 | B3 |
| `POST /deletions`, `GET /deletions/{id}` | Scoped deletion with status | M26, M27 | B7 |
| `GET /status` | Queue, processing, failures, last success (no payloads) | M25 | B7 |
| *Proposed 1.1:* `GET /activity`, `GET /memory`, `POST /memory/{id}`, `GET/POST /identity-reviews`, 409 `tombstoned` | Review surfaces | M23, M24 | B5, B6 |

### 6.4 Request conventions [Spec: main plan *API and Event Contracts*]

- `Authorization: Bearer <access token>` (audience `ext`).
- `Idempotency-Key` on every mutating POST (batches, content, feedback, deletions).
- Errors are RFC 9457 `application/problem+json` with `code`, `retryable` and `retry_after_s`.

### 6.5 Retry and error handling [Spec: main plan *Retry classification*]

| Response | Extension behaviour |
|---|---|
| Per-event `accepted` / `duplicate` | Remove from the queue |
| Per-event `rejected`, `retryable = false` | Drop; record a visible failure |
| 401 | Refresh the token once, then retry; on failure → `signed_out` |
| 403 `device_revoked` / `consent_withdrawn` | Stop collection; purge the queue; show the state |
| 409 `contract_unsupported` | Stop sending; show "Update required" |
| 409 `metadata_missing` | Re-send the metadata event first, then the content |
| 409 `tombstoned` (proposed) | Drop; add to the local tombstone cache |
| 413 / 422 | Split the batch, or drop the offending event (non-retryable) |
| 429 / 5xx / network | Backoff (M10); visible failure after 5 attempts |

### 6.6 Backend processing of accepted events [Spec: main plan]

- **Metadata event:** `source_items(kind=browser_visit, provider_item_id=url_id)`, `activity_events(browser.visit_session)`, `evidence` (metadata only) and an outbox event.
- **Content event:**
  - `document_versions`;
  - chunks → embeddings (Chroma);
  - summary, topics and entity extraction;
  - identity candidates (the backend decides);
  - a `browser_interest` observation with the spec §12 lifecycle;
  - Neo4j projection only when enabled.

### 6.7 Connection to other FYP components

| FYP component | How the extension connects |
|---|---|
| Auth (C03) and devices | Device OAuth with PKCE; the web app can revoke devices |
| Policy/Consent (C04) | `consents(consent_type = extension_collection)`; the `privacy_rules` mirror |
| Behaviour (C20–C22) | `browser.visit_session` activity events; `browser_interest` observations |
| World-State / memory (C13) | Browser interests in the temporary → possible → durable tiers |
| Identity (C12) | Identity candidates only; the backend decides |
| Feedback (C28) | Save / Ignore / Delete, with the same semantics as the web app's research-discovery controls |
| Deletion (C29) | Item, site, period and all scopes; tombstones |
| Web app (C01) | Rule edits become commands; memory and identity review (possible fallback for M24); device list and revoke |
| Synthetic worlds (Foundation 4) | The world generator includes browser events, which can drive integration tests of B2–B5 **[Spec: main plan Foundation 4]** |

### 6.8 Integration checklist (MVP 4) [Spec: main plan *Integration acceptance*]

- [ ] Events are accepted with Neo4j disabled.
- [ ] Delete → backend cascade verified in PostgreSQL, Chroma, Neo4j and object storage.
- [ ] Disconnect choices produce `usable`, `excluded` or `delete_requested/deleted`.
- [ ] Cross-user token misuse → 403.
- [ ] Replaying a batch produces no duplicate `source_items` or chunks.
- [ ] A metadata-only event carrying `readable_text` → 422 + a security audit event.

---

## 7. Security, privacy and permissions

### 7.1 Permissions

| Permission | Why it is needed | When |
|---|---|---|
| `tabs` | URL and title of tabs for metadata mode, with no host access | Install |
| `idle` | Exclude idle time from engagement | Install |
| `alarms` | Flush, heartbeat, sync and retention timers | Install |
| `storage` | Settings, rules, tokens, queue | Install |
| `identity` | `launchWebAuthFlow` for sign-in | Install |
| `scripting` + `activeTab` | Inject the extractor into eligible tabs; `activeTab` covers a Save on the current tab | Install |
| Host: the Autonoetic API origin | Talk to `/ext/v1` | Install |
| Optional host: `https://*/*`, `http://*/*` | Read page text for **full processing** only | Requested when the user first chooses Full processing or allows it for a site or page |

**Never requested:** `history`, `cookies`, `webRequest`, `webNavigation`, `debugger`, `unlimitedStorage`, `externally_connectable`. Incognito is `not_allowed`.

### 7.2 What is never collected [Spec §3.2, §20.1]

Passwords, form values, cookies, auth tokens, payment data, keystrokes, history before enablement, incognito activity, private or blocked pages, and content from metadata-only pages.

### 7.3 Data protection

| Area | How |
|---|---|
| Local gate first | M12 runs before scoring, storage and queueing (INV-1–3) |
| Data minimization | Each feature receives only its signals (spec §6); sensitive URL parameters are stripped (M11); `url_id` is never computed for private pages |
| Transport | HTTPS only, to the API origin only; short-lived (15-min) access tokens; rotating refresh tokens |
| Secrets | No API keys or provider credentials in the bundle (bundle scan, M00); the build config holds only the API origin |
| Tokens | Kept in worker-only storage; never sent to UI pages or injected scripts (`TRUSTED_CONTEXTS`) |
| Untrusted pages | Extracted text is data only; no `eval`; CSP `script-src 'self'`; prompt-injection page test (M21) |
| Isolation | Per-user isolation on the backend (RLS, per-user Chroma collections); the extension token for user A cannot submit for user B (isolation suite (e)) |
| Logs | The local diagnostic log keeps hashed URLs, never text, for 7 days; backend operational logs are redacted and kept 14 days (main plan) |
| Immediate effect | Pause, rule changes and deletion work without a browser restart |
| Retention | Local (M28) and backend (B7) jobs; tombstones keep hashes only |

### 7.4 Consent

- **Off until enabled:** collection is off after install and stays off until the onboarding Enable step (M08).
- **Consent epoch:** every event carries the `consent_epoch`.
- **Consent record:** the backend stores `consents(extension_collection, version, text_hash)`.
- **Re-consent:** changed consent text requires re-consent.

### 7.5 Threats [Spec: main plan *Threat model*]

| Threat | Control |
|---|---|
| Malicious update or supply chain | Lockfile, pinned versions, dependency audit, manifest-permission diff gate, bundle scan |
| Token theft | Short-lived access tokens, refresh rotation with family revocation, device revocation from the web app |
| Page script attacking the extension | No `externally_connectable`; sender checks on messages; injected script has no storage access |
| Prompt injection in page text | Text treated as untrusted data on both sides; no action from content |
| Backend tries to loosen privacy | Remote loosening rules need user confirmation (INV-6) |

### 7.6 Security checklist (run in M29)

- [ ] Built manifest equals the approved set.
- [ ] Bundle has no secrets, remote code or `eval`.
- [ ] Message router rejects foreign senders.
- [ ] Tokens never reach UI or page contexts.
- [ ] Canary suite green (INV-1–5).
- [ ] Sensitive URL parameters never leave the browser.
- [ ] Pause, rules and delete apply without restart.
- [ ] Dependency audit clean.
- [ ] Licences approved.
- [ ] Backend: size, type and source validation; privacy re-check; isolation suite on `/ext/v1`.

---

## 8. Testing strategy

### 8.1 Test levels

| Level | What it proves | Tooling | When |
|---|---|---|---|
| Unit | Pure logic: precedence, normalization, sessions, engagement, scoring, dedupe, backoff | Vitest | Every commit |
| Property | Invariants for generated inputs | fast-check | Every commit |
| Fake-browser integration | Worker modules wired together against a simulated `chrome.*` | WXT fake browser + `FakeClock` + `fake-indexeddb` | Every commit |
| Contract | Every outgoing payload and every mock response matches `ext-contract` | AJV (extension); pytest + Schemathesis (backend); shared fixtures (M02) | Every commit / backend PR |
| End-to-end | Real Chromium: tabs, idle, permissions, popup, worker restarts | Playwright + test site (M04) + mock (M03) | Every PR; nightly full run |
| Privacy leak (**blocking**) | Nothing forbidden ever leaves the browser | Canary suite (§8.3) | Every PR |
| Accessibility | Popup, options and onboarding are usable by keyboard and screen readers | axe + manual keyboard check | Every PR touching UI |
| Backend | B1–B7, including deletion residue across all stores | pytest + testcontainers | Every backend PR |
| Performance | Overhead within targets | Playwright + CDP metrics | From Phase 3 (smoke); Phase 9 (full) |
| Manual | Real-browsing sanity and UX | Checklist §8.6 | Each phase gate |

### 8.2 Browsers tested

| Browser | How | Why |
|---|---|---|
| **Google Chrome stable** (latest), Windows 11 | Manual checklist; Playwright `channel: "chrome"` locally | The supported platform (spec header); the team develops on Windows |
| **Chromium** (Playwright build), Linux | Automated E2E in CI | Reproducible CI runs |
| Chrome at `minimum_chrome_version` | One manual smoke test before release | Confirms the minimum version claim **[Suggestion]** |
| Edge, Brave, other Chromium browsers | **Not tested** in v1 | Future work (spec §26) |
| Firefox, Safari | Not supported | Out of scope |

### 8.3 Canary privacy suite (blocking) [v1]

Each test page carries a unique canary string. The suite browses under each mode and rule, then inspects **everything** the mock received (`/_inspect`) and everything in IndexedDB.

| Scenario | Assertion |
|---|---|
| Before consent / signed in but not enabled | No request bodies; `activity` empty |
| Paused | Same, for the paused interval |
| Private site or page rule | The page canary never appears anywhere |
| Starter-list hosts (`bank.test`, `login.html`, `localhost`) | Treated as private until the user removes the rule |
| Metadata-only | Body canary never appears; title canary only in the metadata event |
| Full, score < 61 | Body canary never appears |
| Full, score ≥ 61 | Body canary appears only in `POST /content` |
| `?token=CANARY` | Token canary never appears |
| Login form | No input-value canary anywhere |
| Incognito window | Nothing observed (manifest `not_allowed`) |

### 8.4 Deterministic replay

- Recorded browsing scripts (JSON sequences of tab, idle and focus events with times) replay through the fake browser with `FakeClock`.
- The same script must produce byte-identical activity records and scores on every run (spec §8 measurement rule).
- Backend lifecycle (B5) and retention (B7) tests replay synthetic timelines with a fake clock.

### 8.5 Environments

| Environment | Backend | Use |
|---|---|---|
| Local dev | Mock (M03) | Daily development |
| CI | Mock + fixtures | Automated suites |
| Staging | Real backend on synthetic accounts (`actions-extension` profile) | Integration once B1–B2 exist; full integration in MVP 4 |
| Pilot | Real backend after the real-data gate | Controlled use after Phase 9 approval |

**Synthetic data only** until the main plan's real-data gate. No real browsing data in fixtures.

### 8.6 Manual test checklist (each phase gate)

- [ ] Install a fresh build in a new Chrome profile: collection is off.
- [ ] Sign in: the correct account email is shown.
- [ ] Onboarding shows the "never collected" list; no mode is preselected.
- [ ] Browse 10 sites in metadata mode; activity review shows them with the correct rule.
- [ ] Pause, browse, resume: nothing is recorded for the paused period.
- [ ] Mark a site private: its existing items stay until deleted; new visits are dropped.
- [ ] Full processing on an article: extraction happens only after the score threshold or a Save.
- [ ] Save on a metadata-only page asks for permission first.
- [ ] Go offline, browse, go online: the queue drains once; a visible state is shown while offline.
- [ ] Delete one item, one site and all data; check the activity review and the status.
- [ ] Each disconnect choice shows its summary before confirmation.

---

## 9. Packaging, deployment and git workflow

### 9.1 Build and load locally

```powershell
cd mvp1/apps/extension
npm ci
npm run dev        # WXT dev mode with reload, pointing at the mock backend
npm run build      # production build in .output/chrome-mv3/
```

1. Open `chrome://extensions`.
2. Turn on **Developer mode**.
3. Click **Load unpacked** and select `.output/chrome-mv3/`.

Start the mock backend (from `mvp1/`):

```powershell
uv run --package mock-ext-backend uvicorn mock_ext_backend.app:app --port 8790
```

### 9.2 Environments and config

| Build | API origin | Distribution |
|---|---|---|
| `dev` | `http://127.0.0.1:8790` (mock) or the local backend `:8000` | Unpacked |
| `staging` | Staging VM URL | Unpacked for the team |
| `pilot` | Pilot URL | Unlisted Chrome Web Store item, or unpacked for registered testers |

### 9.3 Release checklist (M30)

- [ ] The acceptance matrix (Appendix B) is all green.
- [ ] The canary suite is green.
- [ ] The §7.6 security checklist is signed.
- [ ] Performance targets are met or deviations recorded.
- [ ] The manifest `version` is bumped; `CHANGELOG.md` is updated.
- [ ] `npm run zip`; the artifact is installed and checked in a clean profile.
- [ ] The privacy-practices text and permission justifications are written.
- [ ] Team approval for controlled use is recorded in `extension/evidence/release-v1.0.0.md`.

### 9.4 Publishing (only if the team decides to)

- Requires a Chrome Web Store developer account (one-time fee; main plan *Required accounts*).
- Publish as **Unlisted** for the pilot. Fill in the single purpose, the permission justifications and the data-use disclosures.
- Review time varies, so submit early in Phase 9. The fallback is the unpacked build for registered testers.

### 9.5 Git workflow for this workstream

These rules follow your instructions and the repository's commit policy (`mvp1/README.md` §10, `.githooks/`).

- **Branch:** all extension work happens on `browser-extension`. Nothing is committed to, merged into or pushed to `main` from this workstream unless you decide so later, through a reviewed pull request.
- **Identity:** commits are authored as `zarshamwaleed`. This is set locally in this clone (`git config user.name`), and the name is on `.github/commit-authors.txt`.
- **No attribution:**
  - no `Co-Authored-By` trailer;
  - no "Generated with" line;
  - no AI attribution of any kind.
  - The `commit-msg` hook and the CI `commit-policy` job reject them. Enable the hooks once per clone: `git config core.hooksPath .githooks`.
- **One commit per module** (WIP commits are fine; squash them locally before moving on if you prefer).
- **Message format** (Conventional Commits, as the main plan requires):

```text
feat(ext): add local privacy rule engine and precedence

What changed and why. Tests run and their result.

Refs: M12
```

- **Scope:** `ext` for extension code, `contracts` for M01, `mockext` for M03 **[Suggestion]**. The main plan and `mvp1/README.md` don't list an extension scope yet.
- **After each commit:** run `git log -1 --format=full`. Confirm the author is `zarshamwaleed` and that there is no trailer.

### 9.6 Tags (only after approval)

`ext-contract-v1.0.0` (after M01 approval), `ext-phase-0` … `ext-phase-9` (after each gate), `ext-v1.0.0` (release). The main plan defines the `ext-contract-v*` and `ext-v*` tag names.

---

## 10. Milestones and timeline

**No calendar dates exist in the documents.** The project spec (§18) and the main plan say dates are attached by the team after capacity review. The milestones below are therefore tied to the **main plan's MVP sequence** and to the **extension spec's phase gates**. The durations are a rough [Suggestion] for one developer, based on the effort ratings in §4.

| Milestone | Modules | Completion gate (extension spec §25) | Main-plan alignment | Rough duration [Suggestion] |
|---|---|---|---|---|
| **X0 Contract and fixtures** | M00–M04 | Tests can replay private, metadata and full-processing scenarios before browser integration | Completes the missing Foundation 6 piece; during MVP 1 | 2–3 weeks |
| **X1 Basic extension** | M05–M10 | Activity begins only after consent; no history is imported | During MVP 1 (mock-backed) | 3–4 weeks |
| **X2 Privacy controls** | M11–M15 | Private and paused transmit nothing; metadata-only transmits no content | During MVP 1–2 | 2–3 weeks |
| **X3 Measurement and dedupe** | M16–M18 | Recorded signals match deterministic fixtures | During MVP 2 | 2–3 weeks |
| **X4 Importance scoring** | M19–M20 | Scores reproduce exactly; low-value pages avoid deep processing | During MVP 2–3 (mock context; real goals from MVP 3) | 1–2 weeks |
| **X5 Selective processing** | M21–M22 (+B4) | Only authorized important content reaches the pipeline | Client during MVP 3 (mock); verified with B4 in MVP 4 | 2 weeks |
| **X6–7 Review surfaces** | M23–M25 (+B5, B6) | Lifecycle tests pass; memories inspectable; ambiguity tests pass | MVP 3–4 | 2–3 weeks |
| **X8 Deletion and disconnect** | M26–M28 (+B7) | Deletion and permission tests prove the required outcomes | MVP 4 (`MVP4 4`, `MVP4 5`) | 2 weeks |
| **X9 Hardening and release** | M29–M30 | Acceptance suite passes; team approves controlled use | Before **Pilot Readiness** | 1–2 weeks |

**Timing rules [Spec: main plan]:**

- The main plan's C35 description says the extension's mock-backed phases 0–4 run from MVP 1 through MVP 3.
- Phases 5–8 need backend modules that depend on MVP 2–3 core work. Their full verification happens in MVP 4 integration.
- The extension **never blocks** a core readiness milestone. If it is not ready by MVP 4, it is left out of the pilot and evaluated standalone (risk R9).
- Leave buffer for exam periods (main plan risk R12).

---

## 11. Open questions, assumptions and conflicts

### 11.1 Conflicts between documents

| # | Conflict | Documents | Resolution used in this plan |
|---|---|---|---|
| C1 | **Priority.** The extension is "Could Have" in the project spec, but a "Must-Have engineering deliverable" in the main plan. | Project spec §6, §6.4 vs main plan *Recorded scope decisions* | Follow the main plan (newer; the extension spec agrees it is an independent workstream). **The recorded decision's sign-off columns are still empty — the team should sign it.** |
| C2 | **Default mode.** The project spec says "default to no collection or metadata-only"; the theory doc's settings show "Smart Mode" preselected; the extension spec lets the user choose a starting mode; v1 says neither is preselected. | Project spec §6.4; theory doc §6; extension spec §5; v1 M04 | Collection off until Enable; no preselection; Metadata only labelled "recommended" (M08). "Smart Mode" is not used. |
| C3 | **Person-matching rules.** The theory doc auto-merges "same name + same context" and asks the user for "no email + ambiguous". The extension spec merges only above 90% and keeps cases below 50% separate without prompting. | Theory doc §21 vs extension spec §13 | Follow the extension spec (B6). |
| C4 | **Relevance method.** The theory doc compares page embeddings locally; the main plan's v1 `/scoring-context` returns keyword sets, with embeddings optional later. | Theory doc §10, §14 vs main plan *Endpoints* | Keyword sets in v1 (M19); local embeddings are future work (spec §26). |
| C5 | **Possible-interest demotion.** The theory doc says "Possible → Temporary after 30 days"; the extension spec says "demote after 30 days without reinforcement" without naming the target. | Theory doc §19 vs extension spec §12 | Demote to temporary, which then expires after 7 days unless reinforced (B5). **Confirm (Q6).** |
| C6 | **Version format.** `ext-contract` uses three-part semver (`1.0.0`); the shared contracts package's `compat.py` uses two-part `MAJOR.MINOR`. | Main plan *Conventions* vs `contracts-py/compat.py` | A separate semver helper for `ext-contract`, as the main plan states (M01). |
| C7 | **Retry timing.** The general error classification says base 1 s, cap 64 s; the extension retry section says to use the browser's verified scheduling minimum (30-s alarms). | Main plan *Error classification* vs *Retry classification* | Extension uses 30 s → 60 min, 5 attempts (M10). |
| C8 | **Where the mock and contract are built.** Backlog Foundation 6 includes the extension contract; the main plan's mock section says "built during MVP 1"; the F6 evidence explicitly **excluded** `ext-contract`; the v1 plan assumed it was frozen at F6. | Main plan Appendix A vs *Mock backend* vs `mvp1/docs/evidence/f6.md` | The contract does not exist yet. M01 creates it as an additive `autonoetic-contracts 1.1.0`. |
| C9 | **Review endpoints.** Extension spec §19 requires activity, memory and identity review in the extension, but `ext-contract 1.0.0` has no endpoints for them. | Extension spec §19 vs main plan *Endpoints* | Proposed additive contract 1.1, or web-app deep links (v1 §4.3). **Decide (Q1).** |
| C10 | **Scoring data before MVP 3.** The extension needs goal, project and interest data, but goal tables arrive in MVP 3, and MVP 1 stores goals only as proposals. | Extension spec §10 vs `mvp1/README.md` A9 | Mock context until MVP 3; real context through B3. |
| C11 | **Disconnect endpoint.** Disconnect choices exist as a *command* from the web app (`disconnect(choice)`), but there is no extension-initiated disconnect endpoint. | Main plan *Endpoints* | Propose `POST /ext/v1/disconnect {choice}` in M01, or map "Stop and delete" to `/deletions` scope `all` and "Stop and exclude" to a new call. **Decide in M01 review.** |
| C12 | **Missing event field.** Extension spec §20.1 asks for a "deletion state" in the event contract; the main plan's metadata event has none. | Extension spec §20.1 vs main plan schema | Deletion state is tracked by deletion requests and local tombstones; no new event field. **Confirm (Q7).** |
| C13 | **Commit identity.** The v1 plan and `mvp1/README.md` §10.1 say commits are authored as `rayyanfaisal475207`; your instruction is `zarshamwaleed`. | v1 plan §11.1 vs your instruction | `zarshamwaleed` (already on the allow-list). `mvp1/README.md` §10.1 should eventually say "an author on the allow-list". |
| C14 | **Code location.** v1 says `apps/extension/` or `extension/app/`; ADR 001 says the plan's paths are relative to `mvp1/`. | v1 §2 vs ADR 001 | `mvp1/apps/extension/` (already in CODEOWNERS). |
| C15 | **Error mapping.** The backend reports any plain `HTTPException(403)` as 404, but the extension contract relies on 403 `device_revoked` / `consent_withdrawn`. | `services/backend/autonoetic/api/errors.py` vs main plan *Retry classification* | `/ext/v1` raises `ProblemError(403, …)` with the new codes (M01, B1). |
| C16 | **Rule `origin` values.** v1 uses `user|starter_list|web_app`; the canonical `privacy_rules` table uses `{user, sensitive_default}`. | v1 M07 vs main plan *Sources* table | `origin ∈ {user, sensitive_default}`, plus a separate `author ∈ {extension, web_app}` (M12). |
| C17 | **Log retention.** v1 keeps the extension diagnostic log 7 days; the main plan keeps backend operational logs 14 days; the extension spec leaves both to the implementation plan. | v1 §2 vs main plan *Retention schedule* | Two different stores: local diagnostic 7 days, backend logs 14 days. |

### 11.2 Open questions for the team

| # | Question | Default used in this plan |
|---|---|---|
| Q1 | Approve the additive `ext-contract 1.1` review endpoints, or use web-app deep links for memory and identity review? | Build M23 locally first; decide before M24 |
| Q2 | Approve the tooling: WXT, React, Tailwind, npm, AJV standalone, json-schema-to-typescript? | As in §3; recorded in ADR 002 |
| Q3 | Approve the starter private-site categories in onboarding? | v1 list (M08) |
| Q4 | Is the 30-minute visit session a fixed window from its start, or a sliding window? | Fixed window (M16) |
| Q5 | Score component definitions: keyword relevance; V with the single recency decay; F = Save only; Ignore = suppress rather than a negative score? | As in M19–M20 |
| Q6 | Possible interest demoted after 30 days goes to *temporary* (then expires) or is removed directly? | Temporary (B5) |
| Q7 | Is a per-event "deletion state" field needed (spec §20.1), or are deletion requests and tombstones enough? | Not added |
| Q8 | Extension-initiated disconnect endpoint (C11)? | Propose `POST /disconnect` in M01 |
| Q9 | Pilot distribution: unlisted Web Store item, or unpacked only? | Unlisted item |
| Q10 | Who owns the backend modules B1–B7? Platform/Data lanes, or the extension developer? | Listed separately; owners to be assigned |
| Q11 | Should the extension spec's §28 approval checklist be ticked and dated now? | Not done in the document; the team should record approval |
| Q12 | Is the "Extension Q&A" document (named as a governing source in extension spec §29) available? It is not in the repository. | The extension spec is treated as its approved summary |
| Q13 | Does this v2 plan replace v1 once approved (and v1 is then marked superseded)? | Yes, after team review |

### 11.3 Assumptions

- **A1:** The extension spec reflects the approved Extension Q&A decisions, because the Q&A document is not in the repository.
- **A2:** The `.docx` and `.md` versions of the main plan are the same version (both 27 Sep 2026). A word-level comparison found only formatting differences, plus diagrams that are images in the `.docx` and Mermaid source in the `.md`.
- **A3:** These Chrome platform facts hold today. They are taken from the v1 plan and must be re-verified at M00 and M29:
  - MV2 is disabled;
  - the service worker stops after about 30 s idle;
  - the minimum `chrome.alarms` period is 30 s;
  - the default `chrome.idle` detection interval is 60 s;
  - the `launchWebAuthFlow` redirect format is `https://<id>.chromiumapp.org/`;
  - the `tabs` permission install warning reads "Read your browsing history";
  - `incognito: "not_allowed"` is supported.
- **A4:** Development uses synthetic data only until the main plan's real-data gate.
- **A5:** The backend stays the single authority for identity, memory and deletion. The extension never needs direct database access.
- **A6:** The effort ratings and durations in §4 and §10 are estimates for one developer and will change with team capacity.
- **A7:** The untracked local file `Autonoetic Browser Extension.docx` (theory doc) was read but is not committed by this plan.

### 11.4 Known limitations (accepted for v1)

- Sensitive data inside URL **paths** (not query parameters) is not detected.
- `chrome.idle` treats passive reading or watching video without input as idle after 60 s.
- Readability may fail on some SPAs. The page then stays metadata-only, with a visible `failed` state.
- Keyword-based relevance is coarse. Explicit Save is the reliable signal.

---

## Appendix A — Mapping to v1 plan IDs

| v2 | v1 | Change |
|---|---|---|
| M00 | EXT-M01 | Paths moved to `mvp1/`; stable dev key added |
| M01 | EXT-M00 (schemas) | Now Pydantic in `contracts-py`; new error codes; AJV standalone |
| M02 | EXT-M00 (fixtures, catalogue) | Split out |
| M03 | EXT-T1 | `mvp1/tools/mock-ext-backend` in the uv workspace |
| M04 | EXT-T2 | Host-resolver rule for test hosts |
| M05 | part of EXT-M01/M02 | New: Clock, adapters, router |
| M06 | EXT-M02 | — |
| M07 | EXT-M03 | — |
| M08 | EXT-M04 | Rule origin aligned to `sensitive_default` |
| M09 | EXT-M05 | Stub gate until M12 |
| M10 | EXT-M06 | Persisted `batch_id` as `Idempotency-Key` |
| M11 | EXT-M09 | — |
| M12 | EXT-M07 | `origin` / `author` split |
| M13, M14 | EXT-M08 | Split into popup and settings |
| M15 | EXT-M15 | — |
| M16, M17 | EXT-M10 | Split into sessions and engagement |
| M18 | EXT-M11 | — |
| M19, M20 | EXT-M12 | Split into relevance and score |
| M21 | EXT-M13 | — |
| M22 | EXT-M14 | — |
| M23, M24, M25 | EXT-M16 | Split into activity, memory/identity and failure surfaces |
| M26, M27, M28 | EXT-M17 | Split into deletion, disconnect and retention |
| M29, M30 | EXT-M18 | Split into hardening and release |
| B1 | EXT-B1 | — |
| B2 | EXT-B2 | — |
| B3 | parts of EXT-B1/B2/M15 | New: context, config, rules and commands endpoints |
| B4 | EXT-B3 | — |
| B5 | EXT-B4 | — |
| B6 | EXT-B5 | — |
| B7 | EXT-B6 + EXT-B7 | Merged |

## Appendix B — Acceptance traceability

### B.1 Extension spec §24 acceptance criteria

| ID | Criterion | Modules | Evidence |
|---|---|---|---|
| AC-01 | Collection disabled until enabled after consent | M08 | Fresh-install zero-events E2E; state-machine tests |
| AC-02 | No pre-installation history imported | M00, M08, M09 | No `history` permission (manifest check); epoch tests |
| AC-03 | Pause and Private: no collection or transmission | M12, M10 | Canary suite; pause E2E |
| AC-04 | Metadata-only never sends readable content | M12, M21 | `executeScript` never called; canary suite |
| AC-05 | Full processing limited to authorized pages and fields | M21, B2 | Eligibility tests; login-form canary; B2 422 test |
| AC-06 | At most one counted visit per URL per 30-min session unless new information | M16 | Refresh test; revisit test; replay |
| AC-07 | Refreshes, idle and background tabs don't inflate engagement | M17 | Cap, background and idle tests |
| AC-08 | Scores reproducible from stored components and weights | M20 | Golden vectors; recompute test |
| AC-09 | Low scores trigger no expensive processing | M20, M21 | Score-60 / score-61 test |
| AC-10 | Promotion, demotion and retention match the rules | B5, B7, M28 | Fake-clock timelines |
| AC-11 | Ambiguous people never auto-merged | B6, M24 | Identity fixtures; "Not sure" test |
| AC-12 | Conflicting evidence preserved with current or outdated state | B6 | Supersession tests |
| AC-13 | Delete removes exclusively derived data and suggestions | M22, M26, B7 | Local purge; backend residue tests |
| AC-14 | Deleted content blocked from re-ingestion | M18, M26, B4, B7 | Tombstone tests |
| AC-15 | Three disconnect choices work as described | M27, B7 | Per-choice state tests |
| AC-16 | Retries bounded, idempotent and visible | M10, M18, M25 | Backoff, kill-mid-flush and replay tests |
| AC-17 | Every stored memory traceable to authorized evidence | B2, B4, B5 | Evidence-link tests |

### B.2 Extension spec §23 evaluation areas

| Area | Evidence produced by |
|---|---|
| Privacy | Canary suite report (§8.3) |
| Measurement | M16–M17 replay reports |
| Scoring | M20 golden vectors |
| Deduplication | M18 + B2/B4 replay tests |
| Memory lifecycle | B5 timeline report |
| Identity | B6 fixture report |
| Temporal evidence | B6 supersession report |
| Deletion | B7 residue report; M26 tombstone test |
| Disconnect | M27 report |
| Reliability | M10 tests; M29 drills |
| Performance | M29 profiling report |

**Update rule:** a module is not done until every row it touches points to passing tests. When a spec rule, contract field or test changes, the same commit updates this appendix and `extension/ACCEPTANCE_CATALOGUE.md`.
