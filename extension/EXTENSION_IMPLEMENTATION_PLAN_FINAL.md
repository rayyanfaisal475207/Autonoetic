# Autonoetic Browser Extension — Final Implementation Plan

| Field | Value |
|---|---|
| Status | **Final.** Supersedes [`EXTENSION_IMPLEMENTATION_PLAN.md`](EXTENSION_IMPLEMENTATION_PLAN.md) (v1, 27 Sep 2026) and [`EXTENSION_IMPLEMENTATION_PLAN_V2.md`](EXTENSION_IMPLEMENTATION_PLAN_V2.md) (v2 draft). Those files are kept for history only. |
| Prepared | 25 November 2026 |
| Functional scope | `Autonoetic_Browser_Extension_Scope_Specification.docx` (**extension spec**) |
| Implementation authority | `Autonoetic_Updated_Implementation_Plan.md` / `.docx` (**main plan**), especially *Browser-Extension Integration* |
| Also used | `Autonoetic_Project_Specification.docx` v1.0 (**project spec**); `Autonoetic Browser Extension.docx` (**theory doc**); `mvp1/README.md` and `mvp1/docs/` (current code state) |
| Platform | Google Chrome, Manifest V3 |
| Code location | `mvp1/apps/extension/` |
| Branch and author | `browser-extension`; commits authored as `zarshamwaleed`; no AI co-author or attribution lines |
| Build approach | **Extension first.** Part 1 (modules M00–M30) is fully buildable and testable against a mock backend. Part 2 (B1–B7) connects it to the real backend at MVP 4. |

---

## Contents

0. [Start here](#0-start-here)
1. [Overview](#1-overview)
2. [Final decisions](#2-final-decisions)
3. [Architecture](#3-architecture)
4. [Tech stack](#4-tech-stack)
5. [Part 1 — Extension modules (M00–M30)](#5-part-1--extension-modules-m00m30)
6. [Part 2 — Backend integration modules (B1–B7)](#6-part-2--backend-integration-modules-b1b7)
7. [Build order and dependency map](#7-build-order-and-dependency-map)
8. [Integration contract](#8-integration-contract)
9. [Security, privacy and permissions](#9-security-privacy-and-permissions)
10. [Testing strategy](#10-testing-strategy)
11. [Packaging, deployment and git workflow](#11-packaging-deployment-and-git-workflow)
12. [Milestones](#12-milestones)
13. [Team sign-off, assumptions and limitations](#13-team-sign-off-assumptions-and-limitations)
- [Appendix A — Acceptance traceability](#appendix-a--acceptance-traceability)
- [Appendix B — Module ID mapping to v1](#appendix-b--module-id-mapping-to-v1)

---

## 0. Start here

**How to use this plan:**

- Build the modules **in the order of §7.2**, one at a time.
- For each module:
  1. read its **Goal** and **Tasks**;
  2. build it;
  3. make every **Acceptance criteria** box true;
  4. run its tests;
  5. commit with the listed **Commit** message (§11.5).
- Then move to the next module. Don't start a module until the modules in its **Depends on** row are done.

**Your first four modules:**

| Order | Module | Why first |
|---|---|---|
| 1 | M00 Scaffold, manifest and CI | Gives you a loadable extension in Chrome on day one |
| 2 | M01 Extension contract | Everything that talks to the backend depends on it |
| 3 | M02 Fixtures and acceptance catalogue | Defines the test scenarios before any logic |
| 4 | M03 Mock backend | Lets you build and test without the real backend, which doesn't exist yet |

**One-time setup:**

```powershell
git checkout browser-extension
git config user.name        # must print zarshamwaleed
git config core.hooksPath .githooks
```

**Tools to install:** Node.js (current LTS), Google Chrome stable, Python 3.12, uv, and Git. Docker is needed only for Part 2.

---

## 1. Overview

### 1.1 What the extension is

A **privacy-first selective memory collector** for web activity (extension spec §1, §30). Its principle is **Observe → Protect → Score → Understand → Remember**.

1. **Observe:** after the user enables it, it watches tab activity: URL, title, time and focus.
2. **Protect:** a **local privacy gate** decides for each page: **private** (drop everything), **metadata-only** (URL, title, domain, time and counters, never page text) or **full processing**. This happens before anything is stored, scored or sent.
3. **Score:** it measures visits (one per URL per 30-minute session) and active engagement (capped at 30 minutes). It then computes a transparent score: `0.30G + 0.20P + 0.15I + 0.10V + 0.10E + 0.15F` (0–100).
4. **Understand:** only for full-processing pages with score ≥ 61, or pages the user explicitly saves, it extracts readable text and sends it to the backend. The backend creates summaries, topics, entities and embeddings.
5. **Remember:** the backend moves evidence through **temporary → possible interest → durable** memory. The user can review, Save, Ignore, Delete, delete in bulk or disconnect at any time.

### 1.2 How it fits into Autonoetic

- **Role:** a separately developed, optional data source for the Personal World Model. Its evidence follows the same canonical path as every source: `source_item → evidence → projections` (main plan).
- **Priority:** a Must-Have **engineering deliverable**, built as an independent workstream. It stays **outside the formal evaluated research claim** unless separately approved (decision D01).
- **Integration point:** only the versioned HTTPS API `/ext/v1`. The extension never touches PostgreSQL, Chroma, Neo4j or Redis.
- **Timing:** built mock-first during MVP 1–3, integrated at MVP 4 (main plan `MVP4 4`, `MVP4 5`). If the integration slips, it is evaluated standalone and left out of the pilot (main plan risk R9).

| Part | Owns | Must not own |
|---|---|---|
| Extension (Part 1) | Consent, pause, privacy-rule enforcement, measurement, local dedupe, queue, user controls | Canonical memory, identity, graph state, unrestricted content analysis |
| `/ext/v1` API (B1–B3) | Authentication, tenant binding, validation, idempotency, privacy re-check, canonical writes | Overriding a private or blocked decision made in the browser |
| Processing and memory (B4–B7) | Summaries, entities, embeddings, memory lifecycle, identity, conflicts, deletion | Processing content without full-processing authorization |

### 1.3 Scope

**In scope:**

- Chrome activity from enablement onward.
- URL, title, domain, timestamp and engagement signals.
- The three privacy levels; site and page rules; pause; a starter list of private sites.
- Sessions, engagement cap, recency and deduplication.
- The weighted score.
- Selective readable-text extraction.
- Save, Ignore and Delete.
- Activity, memory and identity review.
- Scoped deletion, the three disconnect choices and retention.
- Visible failures and bounded retries.

**Out of scope:**

- Browser history from before enablement.
- Incognito windows.
- Browsers other than Chrome.
- Passwords, form values, cookies, tokens, payment data and keystrokes.
- Any collection on private pages, including reading content before the privacy decision.
- Browser automation.
- Screenshot or image understanding.
- A learned importance model (future work).
- Judging productivity, character, mental state or sensitive traits.

### 1.4 Invariants (tested on every build; one failure blocks a commit)

| ID | Invariant |
|---|---|
| INV-1 | Before consent, or while paused: **zero** events sent and **zero** activity stored. |
| INV-2 | A private page produces zero stored or sent data: no URL, title or hash. |
| INV-3 | A metadata-only page never sends readable text. |
| INV-4 | Text is sent only with a full-processing decision **and** (score ≥ 61 or Save). |
| INV-5 | No password, form value, cookie, token, credential or keystroke is ever read. |
| INV-6 | Backend or relevance signals never loosen a privacy decision. |
| INV-7 | Retries never create duplicate visits, content or memories. |
| INV-8 | The extension talks only to `/ext/v1` and never depends on Neo4j. |

---

## 2. Final decisions

These answer every open question and conflict found across the project documents. Each was chosen to work **in any case**: whether the real backend is early or late, whether goal data exists yet, and whether the team later picks a stricter or looser policy. A decision marked **sign-off** follows the documents but changes or extends one of them, so the team should record approval.

| ID | Question or conflict | Final answer | Why this works in any case | Modules |
|---|---|---|---|---|
| D01 | Extension priority: "Could Have" in the project spec vs "Must-Have engineering deliverable" in the main plan | **Must-Have engineering deliverable, independent workstream, outside the evaluated research claim.** | Follows the newest approved document; it can never block core milestones, and a slip only drops it from the pilot. **Sign-off:** the main plan's recorded-decision row needs names and a date. | All |
| D02 | Default privacy mode: project spec "no collection or metadata-only", theory doc "Smart Mode", extension spec "user chooses" | Collection is **off** until Enable. The starting-mode screen **preselects Metadata only**. Full processing requires an active switch **and** granting the host permission. "Smart Mode" is not used. | Satisfies all three documents: off by default, metadata-only as the default mode, and the user still chooses. It is the safest default even if the user clicks through. | M08, M12 |
| D03 | Contract status: Foundation 6 skipped `ext-contract` | M01 creates **`ext-contract 1.0.0`** in the shared contracts package (`autonoetic-contracts` 1.1.0). | Nothing can talk to the backend without it; it is built first. | M01 |
| D04 | Review screens need endpoints that the main plan's list lacks (activity, memory, identity) | Put them **in `ext-contract 1.0.0` from the start**: `GET /activity`, `GET /memory`, `POST /memory/{id}/actions`, `GET /identity-reviews`, `POST /identity-reviews/{id}`. **Fallback:** deep links to the web app if the backend side is late. | The contract isn't frozen yet, so adding them now costs nothing and avoids a version bump later. The extension works with the mock immediately; the fallback covers a late backend. **Sign-off:** an addition to the main plan's endpoint list. | M01, M23, M24 |
| D05 | No extension-initiated disconnect endpoint | Add **`POST /ext/v1/disconnect {choice}`** with `stop_collection` (default), `stop_and_exclude` and `stop_and_delete`. This maps to `retained_data_policy` `usable` / `excluded` / `delete_requested`. | One explicit, idempotent call for each spec §17 choice; the web-app `disconnect(choice)` command uses the same handler. **Sign-off:** endpoint addition. | M01, M27, B7 |
| D06 | Token revocation on sign-out and disconnect | Add **`POST /ext/v1/oauth/revoke`**. | Guarantees server-side revocation, not just local token deletion. | M01, M07, B1 |
| D07 | Extension spec §20.1 asks for a "deletion state"; the event schema has none | Events stay as defined. **`deletion_state` (`active` / `delete_requested` / `deleted`) is carried on activity items** (`GET /activity`) and in local records. | Meets the spec requirement where it is meaningful, without an odd field on events that are by definition active. | M01, M23 |
| D08 | Re-extraction signal | Add problem code **`tombstoned`** (409) on `POST /content`. Also add codes `device_revoked`, `consent_withdrawn`, `contract_unsupported`, `metadata_missing`, `privacy_violation`, plus per-event `consent_epoch_stale`. | A clear machine code for every case the extension must handle. | M01, M10, M18 |
| D09 | The backend turns every plain `HTTPException(403)` into 404 | `/ext/v1` raises `ProblemError(403, <code>)`, which keeps its status. | The existence-hiding rule stays for the web API; the extension still gets the 403 codes it needs. | M01, B1 |
| D10 | Version format: `ext-contract` uses three-part semver, the contracts package uses `MAJOR.MINOR` | `ext-contract` keeps **semver** (`1.0.0`) with its own helper, as the main plan says. The backend supports the current and previous minor version. | Matches the main plan exactly and leaves the shared helper untouched. | M01 |
| D11 | Person-matching rules: theory doc vs extension spec | **Extension spec §13:** same email → merge; same name + context > 90% → merge; 50–90% → ask the user; < 50% → keep separate without repeat prompts. | It is the approved, stricter rule. An incorrect merge is the most damaging failure. | B6, M24 |
| D12 | Relevance: local embeddings (theory doc) vs keyword sets (main plan v1) | **Keyword-set relevance in v1.** The relevance function is an interface, so embeddings from `scoring-context` can be plugged in later without changing the score. | Works without shipping a model in the browser; upgradeable. | M19 |
| D13 | Scoring before goal data exists (goal tables arrive in MVP 3) | With no goals, G = P = I = 0 and the score is capped at 35. **No automatic text processing happens until goals exist; Save still works.** The mock provides a context for testing. | Safe by default: nothing is processed without either relevance or explicit consent. | M19, M20 |
| D14 | Visit session: fixed or sliding window | **Fixed 30-minute window** from the first counted visit. A new counted visit inside the window only on a new-information event (content hash change on full pages, title change on metadata-only pages). | Deterministic and reproducible, as spec §8 requires. Refresh spam can never extend a session forever. | M16 |
| D15 | Score components | V = `min(100, 25 × Σ exp(−age_days/7))` over the last 30 days (**the only place recency decay is applied**); E = `min(100, 100 × active_s / 1800)`; F = 100 if Saved else 0; **Ignore = suppressed** (never processed or promoted) rather than a negative score. | Spec formula exactly; recency counted once; Ignore can't be gamed into a "mildly negative" score that still promotes. | M20, M22 |
| D16 | Possible-interest demotion target | **Possible interest → temporary** after 30 days without reinforcement; temporary then expires after 7 days unless reinforced. | Keeps a grace window and history; matches the theory doc and the extension spec's retention. | B5 |
| D17 | Starter private list | A **deterministic, built-in sensitive-site list** (no AI), applied as private with `origin = sensitive_default`: banking and payments, health, government ID, webmail, sign-in and auth pages, `localhost` and private IP ranges. The user can turn each category off or exempt one site. | Protects the most sensitive pages even if the user never opens settings; satisfies project spec §6.4 ("avoid LLM-based privacy classification"). | M08, M12, M14 |
| D18 | Retry timing: main plan general rule (1–64 s) vs extension rule (browser minimum) | **30 s, 2 min, 8 min, 30 min, 60 min**, with full jitter, 5 attempts, honouring `Retry-After`. Then a visible failure with a Retry button. | Chrome alarms can't fire sooner than 30 s, and the schedule survives the service worker being stopped. | M10 |
| D19 | Rule `origin` values | `origin ∈ {user, sensitive_default}` (canonical table) plus `author ∈ {extension, web_app}`. | Aligns with the database; keeps who-wrote-it separate from why-it-exists. | M12, M15 |
| D20 | Log retention | Local diagnostic log: **7 days**, hashed URLs only. Backend operational logs: **14 days**, redacted (main plan). Tombstones: **2 years** or account lifetime, hashes only (main plan). | Short and justified; both are in the main plan's retention schedule. | M28, B7 |
| D21 | Tooling | TypeScript (strict) + **WXT** + React + Tailwind + npm (lockfile), with Vite + CRXJS as the fallback; AJV **standalone** validators; `json-schema-to-typescript`; Vitest, fast-check, Playwright, axe. Mock backend: Python FastAPI in the `mvp1/` uv workspace. | Mature, reproducible, and the same UI stack as the web app. AJV standalone is required because MV3 forbids runtime code generation. | M00, M01, M03 |
| D22 | Code and tool locations | Extension `mvp1/apps/extension/`; mock `mvp1/tools/mock-ext-backend/`; test site `mvp1/tools/ext-test-site/`; contract `mvp1/packages/contracts-py/autonoetic_contracts/ext/`. | Follows ADR 001 and the existing CODEOWNERS entry. | All |
| D23 | Commit identity | **`zarshamwaleed`**, already on `.github/commit-authors.txt`. | Passes the pre-commit hook and the CI commit policy. | All |
| D24 | Review surfaces location | Activity review is built **locally** (always works). Memory and identity review use the D04 endpoints, with web-app deep links as the fallback. | The user can always see what was collected, even offline. | M23, M24 |
| D25 | Pilot distribution | **Unpacked builds** for development and team dogfooding. An **unlisted Chrome Web Store item** for the pilot, submitted at the start of Phase 9, with the unpacked build as the fallback. | Never blocked by store review. | M30 |
| D26 | Backend module ownership | The extension developer builds **B1–B3** (the `/ext/v1` surface, which they designed in M01). The **Data lane** builds B4–B7 on its core pipeline. **Sign-off:** owner names. | Whoever wrote the contract implements its API; core processing stays with the people who own it. | B1–B7 |
| D27 | Missing "Extension Q&A" document | The extension spec is treated as its approved summary. | It explicitly says it is governed by the Q&A and states the decisions. | — |
| D28 | Build order: spec phases put privacy (2) after transport (1) | Build the **privacy gate (M12) before the transport (M10)**. The observer uses a drop-everything stub until the gate exists. | No intermediate build can ever transmit ungated data. | M09, M10, M12 |
| D29 | Path-based sensitive URLs | Not detected in v1 (query parameters only); a recorded limitation. Users can make any page private. | Avoids fragile heuristics; the user control covers the gap. | M11 |

---

## 3. Architecture

### 3.1 Components

| Component | Location | Job |
|---|---|---|
| Manifest | generated by WXT | MV3, least-privilege permissions, optional host access, `incognito: not_allowed`, strict CSP |
| Background service worker | `entrypoints/background.ts` | All logic. **Stateless between wake-ups.** |
| Core library | `src/core/` | Pure TypeScript with no `chrome.*`: normalization, privacy precedence, sessions, engagement, scoring, IDs |
| Platform adapters | `src/platform/` | Thin wrappers over `chrome.*`, faked in tests |
| Storage | `src/storage/` | `chrome.storage.local` / `.session` + IndexedDB |
| Extractor | `entrypoints/extractor.ts` | Injected only into eligible tabs; strips form elements; runs Readability |
| Popup | `entrypoints/popup/` | Status, pause, current page state, quick rules, Save/Ignore/Delete |
| Options | `entrypoints/options/` | Privacy settings, activity, memory, identity, status, delete, disconnect |
| Onboarding | `entrypoints/onboarding/` | Sign-in → explanation → mode → private list → Enable → connection test |
| Messaging | `src/messaging/` | Typed UI ↔ worker protocol; only the extension's own pages may send |
| Transport | `src/transport/` | Queue, batching, retries, contract validation, HTTPS client |

### 3.2 Component diagram

```mermaid
flowchart LR
  subgraph Chrome["Chrome (Manifest V3)"]
    EV[Tab, window and idle events] --> OBS[M09 Observer]
    OBS --> NORM[M11 URL normalizer]
    NORM --> GATE{M12 Privacy gate}
    GATE -->|paused / private / unsupported| DROP[Drop: nothing stored]
    GATE -->|metadata-only or full| SES[M16 Sessions + M17 Engagement]
    SES --> DED[M18 Event identity]
    DED --> SCO[M19-M20 Score]
    SCO -->|full and score 61+ or Save| EXT[M21 Extractor]
    SCO --> Q[(M10 Queue)]
    EXT --> Q
    Q --> TX[M10 Transport]
    UI[Popup / Options / Onboarding] <--> MSG[M05 Message router]
    MSG <--> GATE
    MSG <--> FB[M22 Feedback] --> Q
    SYNC[M15 Config, rules, commands] --> GATE
  end
  TX -->|HTTPS, ext-contract 1.0.0| API["/ext/v1 (B1-B3)"]
  SYNC <--> API
  API --> PG[(PostgreSQL)]
  PG -. outbox .-> CH[(Chroma)]
  PG -. outbox .-> NEO[(Neo4j, optional)]
  API --> PROC[B4-B7 processing, memory, identity, deletion]
```

### 3.3 Life of one visit

```mermaid
sequenceDiagram
  participant T as Tab
  participant SW as Service worker
  participant DB as IndexedDB
  participant API as /ext/v1
  T->>SW: tabs.onUpdated(url, title)
  SW->>SW: enabled? else stop
  SW->>SW: normalize URL; resolve privacy
  alt paused / private / unsupported
    SW-->>SW: drop (no write, no hash)
  else metadata-only or full
    SW->>DB: update visit session + engagement
    SW->>SW: compute score
    opt full AND (score >= 61 OR Save) AND not tombstoned
      SW->>T: executeScript(extractor)
      T-->>SW: {text, lang, length}
    end
    SW->>DB: enqueue metadata (+ content) event
    SW->>API: POST /events:batch, then POST /content
    API-->>SW: accepted / duplicate / rejected per event
  end
```

### 3.4 MV3 runtime rules

- Chrome can stop the service worker after about 30 s idle, so **no important state lives only in memory**.
  - Durable state: `storage.local` and IndexedDB.
  - Per-tab state: `storage.session`.
- **Timers are `chrome.alarms`** (minimum 30 s). The named alarms are `flush` (60 s), `heartbeat` (60 s), `commands` (60 s), `config` (6 h), `compat` (6 h) and `retention` (daily).
- **No static content scripts.** The extractor is injected on demand only.
- **UI pages never call the API or see tokens.**
- **Time comes from an injected `Clock`.** Lint bans `Date.now()` in `src/core`.

### 3.5 Local data model

| Store | Contents | Retention |
|---|---|---|
| `storage.local: consent` | `state`, `consent_epoch`, `consent_version`, `starting_mode`, `account_hint` | Until disconnect |
| `storage.local: rules` | Privacy rules, `rule_version`, starter-category settings and exemptions | Until removed |
| `storage.local: auth` | Refresh token, `device_id`, `install_id` | Until sign-out or disconnect |
| `storage.local: config` | `config_version`, weights, bands, `contract_version`, scoring context and its ETag | Replaced on sync |
| `storage.session: tabs` | Active-interval start, last heartbeat, `visit_session_id`, last URL | Browser session |
| `storage.session: auth` | Access token | Browser session |
| IndexedDB `activity` | Per `url_id` + session: counts, engagement, score components, privacy level and rule, processing state, `deletion_state` | 30 days |
| IndexedDB `queue` | Pending events, attempts, next retry, `batch_id` | Until sent; metadata ≤ 30 days, content ≤ 24 h |
| IndexedDB `tombstones` | Deleted `url_id` / `content_version_id` | 2 years |
| IndexedDB `diag` | Diagnostics with hashed URLs only | 7 days |

`unlimitedStorage` is never requested.

---

## 4. Tech stack

| Area | Choice | Reason |
|---|---|---|
| Language | TypeScript, `strict` | Required by the main plan; contract type safety |
| Platform | Chrome Manifest V3 | Required; MV2 no longer runs |
| Build | WXT (Vite-based); fallback Vite + `@crxjs/vite-plugin` | MV3 manifest generation, multi-entry builds, reload, zip |
| UI | React + Tailwind CSS | Same stack as the Autonoetic web app |
| Packages | npm with `package-lock.json`; Node.js version pinned in `.nvmrc` and CI | Reproducible installs (`npm ci`) |
| Text extraction | `@mozilla/readability` | Mature article extractor (Apache-2.0) |
| Domains | `tldts` | Correct registrable-domain matching (`co.uk`, `github.io`) |
| IndexedDB | `idb` | Small typed wrapper |
| IDs | `uuid` (v7) | UUIDv7 event IDs required by the contract |
| Validation | AJV **standalone** (precompiled at build) | Contract validation of every outgoing payload; MV3 CSP forbids runtime compilation |
| Types | `json-schema-to-typescript` | TS types generated from the contract JSON Schemas |
| Lint | ESLint + `typescript-eslint` + custom rules | Main plan CI; enforces the Clock and adapter boundaries |
| Unit and property tests | Vitest, fast-check, `fake-indexeddb`, WXT fake browser | Fast, deterministic |
| E2E | Playwright (persistent Chromium context with the unpacked build), `@axe-core/playwright` | Real browser behaviour; accessibility |
| Mock backend | Python 3.12, FastAPI, `autonoetic_contracts`, pytest (uv workspace) | Main plan: the mock imports the shared contracts |
| Contract source | Pydantic v2 → JSON Schema (`schema_export`) → `contracts-ts` | Existing pipeline with a CI drift check |

---

## 5. Part 1 — Extension modules (M00–M30)

**Conventions:**

- **Paths:** `ext/` = `mvp1/apps/extension/`; `contracts/` = `mvp1/packages/contracts-py/`.
- **Effort** for one developer: **Low** ≈ 1–2 days; **Medium** ≈ 3–5 days; **High** ≈ 1–2 weeks.
- **Done** means: every acceptance box is ticked, the module's tests pass, the canary privacy suite (§10.3) is still green, and Appendix A rows point to passing tests.

| Phase (extension spec §25) | Modules |
|---|---|
| 0 Contract and test fixtures | M00–M04 |
| 1 Basic extension | M05–M10 |
| 2 Privacy controls | M11–M15 |
| 3 Measurement and deduplication | M16–M18 |
| 4 Importance scoring | M19–M20 |
| 5 Selective processing | M21–M22 |
| 6–7 Memory, identity and evidence (review) | M23–M25 |
| 8 Deletion and disconnect | M26–M28 |
| 9 Hardening and release | M29–M30 |

---

### Phase 0 — Contract and test fixtures

#### M00 — Scaffold, manifest and CI

- **Goal:** a buildable, loadable MV3 extension with the final permission set and quality gates. It shows "Collection off".
- **Tasks:**
  - [ ] Write ADR `mvp1/docs/adr/002-extension-tooling.md` recording D21 and D22.
  - [ ] Create `ext/` with WXT, TypeScript strict, React and Tailwind. Pin Node in `.nvmrc`.
  - [ ] Configure the manifest:
    - `manifest_version: 3`;
    - `permissions: [storage, tabs, idle, alarms, identity, scripting, activeTab]`;
    - `optional_host_permissions: ["https://*/*", "http://*/*"]`;
    - `host_permissions`: the API origin of the build only;
    - `incognito: "not_allowed"`;
    - CSP `script-src 'self'; object-src 'self'`;
    - `minimum_chrome_version: "120"` (confirm against current Chrome at setup).
  - [ ] Add a manifest `key` so the development extension ID (and therefore the OAuth redirect URL) is stable. Keep the private key out of git (`.gitignore`).
  - [ ] Add environment config `dev` / `staging` / `pilot` holding the API origin only. No secrets.
  - [ ] Add npm scripts: `dev`, `build`, `zip`, `lint`, `typecheck`, `test`, `test:e2e`, `gen:contract`.
  - [ ] Add a manifest check that fails if the built permissions differ from `tests/manifest/approved-permissions.json`.
  - [ ] Add a bundle scan that fails on key patterns, remote script URLs, `eval` or `new Function`.
  - [ ] Add `.github/workflows/extension-ci.yml` (paths `mvp1/apps/extension/**`): `npm ci` → lint → typecheck → unit → build → manifest check → bundle scan.
  - [ ] Popup placeholder: "Collection off".
- **Inputs / outputs:** none → a loadable build in `ext/.output/chrome-mv3/`.
- **Depends on:** nothing.
- **Files:** `ext/{package.json,package-lock.json,.nvmrc,tsconfig.json,wxt.config.ts,eslint.config.js,vitest.config.ts,tailwind.config.ts,.gitignore,README.md}`, `ext/entrypoints/background.ts`, `ext/entrypoints/popup/*`, `ext/src/config/env.ts`, `ext/scripts/{check-manifest,scan-bundle}.mjs`, `ext/tests/manifest/approved-permissions.json`, `.github/workflows/extension-ci.yml`, `mvp1/docs/adr/002-extension-tooling.md`.
- **Acceptance criteria:**
  - [ ] A clean `npm ci && npm run build` works.
  - [ ] The build loads at `chrome://extensions` (Load unpacked) with no errors and shows "Collection off".
  - [ ] The manifest check passes, and fails if `history` is added.
  - [ ] The bundle scan passes.
- **Test:** run the scripts; load unpacked; add a forbidden permission temporarily and confirm the check fails.
- **Effort:** Low–Medium.
- **Risks:** WXT problems → switch to Vite + CRXJS, keeping the same layout.
- **Commit:** `build(ext): scaffold MV3 extension, manifest and CI`

#### M01 — Extension contract `ext-contract 1.0.0`

- **Goal:** the single source of truth for every extension ↔ backend message, including the D04–D08 additions.
- **Tasks:**
  - [ ] Create the package `contracts/autonoetic_contracts/ext/`. All models use `extra="forbid"`. Models, with the field lists in §8:
    - `MetadataEvent`, `ContentEvent`, `BatchRequest` (≤ 50), `BatchResult`;
    - `FeedbackEvent`;
    - `ScoringContext`, `ExtConfig`, `PrivacyRule`, `PrivacyRuleSet`;
    - `Command`, `CommandAck`;
    - `DeletionRequest`, `DeletionStatus`;
    - `DisconnectRequest`, `DisconnectResult`;
    - `SyncStatus`;
    - `ActivityItem` (with `deletion_state`), `ActivityPage`;
    - `MemoryItem`, `MemoryPage`, `MemoryAction`;
    - `IdentityReview`, `IdentityDecision`;
    - `TokenRequest`, `TokenResponse`, `RevokeRequest`, `Compat`.
  - [ ] Add an `ext-contract` semver helper (`ext/compat.py`), supporting the current and previous minor version.
  - [ ] Add to `ErrorCode`: `device_revoked`, `consent_withdrawn`, `contract_unsupported`, `metadata_missing`, `privacy_violation`, `tombstoned`. Add the per-event result code `consent_epoch_stale`.
  - [ ] Document (docstring + README) that `/ext/v1` must raise `ProblemError(403, …)`, never `HTTPException(403)` (D09).
  - [ ] Add a lint test that no event, content, feedback or activity model has a field containing `password`, `cookie`, `credential`, `form` or `token`. Only the auth models may contain `token`.
  - [ ] Export the schemas to `mvp1/packages/contracts-ts/schemas/ext/`, update `index.json`, bump `autonoetic-contracts` to **1.1.0**, and update `CHANGELOG.md`.
  - [ ] Extension side: `npm run gen:contract` generates `src/contract/types.gen.ts` and `src/contract/validators.gen.js` (AJV standalone). CI fails if they are stale.
- **Inputs / outputs:** §8 → Python models, JSON Schemas, TS types and validators.
- **Depends on:** M00 (only for the generator step).
- **Files:** `contracts/autonoetic_contracts/ext/{__init__,events,batch,feedback,scoring,config,commands,deletion,disconnect,status,activity,memory,identity,auth,compat}.py`; `contracts/autonoetic_contracts/errors.py`; `contracts/tests/test_ext_contract.py`; `mvp1/packages/contracts-ts/schemas/ext/*.schema.json`; `ext/scripts/gen-contract.mjs`; `ext/src/contract/*.gen.*`.
- **Acceptance criteria:**
  - [ ] Every model rejects unknown fields.
  - [ ] The forbidden-field test passes.
  - [ ] `schema_export --check` passes.
  - [ ] TS types and validators compile.
  - [ ] Valid and invalid examples behave as expected in pytest **and** AJV.
- **Test:** `uv run pytest` in `contracts-py`; `uv run --package autonoetic-contracts python -m autonoetic_contracts.schema_export --check packages/contracts-ts/schemas` (from `mvp1/`); `npm run typecheck`.
- **Effort:** Medium.
- **Risks:** later contract changes → additive minor versions only, with fixtures guarding behaviour. Contract pull requests need two approvals when merged (main plan *Reviews*).
- **Commit:** `feat(contracts): add ext-contract 1.0.0 schemas and error codes`

#### M02 — Contract fixtures and acceptance catalogue

- **Goal:** shared example payloads and the full checklist of acceptance scenarios, before any browser logic.
- **Tasks:**
  - [ ] Write fixtures, each marked `expect: valid|invalid` with the expected backend result: paused (negative), metadata-only, full, Save on a metadata-only page, oversized content (> 100 KB), forbidden `password` field, duplicate batch, stale consent epoch, revoked device, unsupported contract, content without metadata, metadata carrying `readable_text`, tombstoned content, each disconnect choice, each deletion scope.
  - [ ] Write `extension/ACCEPTANCE_CATALOGUE.md` from Appendix A, as checkboxes.
- **Depends on:** M01.
- **Files:** `contracts/fixtures/ext/*.json`, `contracts/tests/test_ext_fixtures.py`, `ext/tests/contract/fixtures.test.ts`, `extension/ACCEPTANCE_CATALOGUE.md`.
- **Acceptance criteria:**
  - [ ] Every fixture validates or fails as marked, in both Python and TS.
- **Test:** pytest and Vitest over the same files.
- **Effort:** Low.
- **Risks:** fixture drift → validated on every CI run.
- **Commit:** `test(contracts): add ext-contract fixtures and acceptance catalogue`

#### M03 — Mock extension backend

- **Goal:** a deterministic `/ext/v1` stand-in, so Part 1 never waits for the real backend.
- **Tasks:**
  - [ ] Implement **every** §8.3 endpoint with validation through `autonoetic_contracts.ext`.
  - [ ] Fake OAuth: an auto-approve authorize page for a test user; PKCE S256 checks; refresh rotation with **family revocation on reuse**; revoke.
  - [ ] In-memory idempotency by `event_id` and `Idempotency-Key`; a privacy re-check (422 `privacy_violation`); a consent-epoch check.
  - [ ] Seeded data for activity, memory (all three tiers) and identity reviews; a configurable scoring context (empty and populated).
  - [ ] Fault injection via header `X-Mock-Scenario` or a scenario file: 401, 403 `device_revoked`, 403 `consent_withdrawn`, 409 `contract_unsupported`, 409 `tombstoned`, 409 `metadata_missing`, 413, 422, 429 + `Retry-After`, 500, latency, connection drop.
  - [ ] Test-only routes: `GET /_inspect` (every request body received), `POST /_reset`, `POST /_commands` (queue a command).
  - [ ] Add the package to the `mvp1/pyproject.toml` workspace members.
- **Inputs / outputs:** contract → a server on `127.0.0.1:8790`.
- **Depends on:** M01, M02.
- **Files:** `mvp1/tools/mock-ext-backend/{pyproject.toml,README.md}`, `mock_ext_backend/{app.py,oauth.py,store.py,scenarios.py,seed.py}`, `scenarios/*.yaml`, `tests/*.py`; `mvp1/pyproject.toml`.
- **Acceptance criteria:**
  - [ ] All M02 fixtures get their expected results.
  - [ ] Every fault returns the documented problem+json response.
  - [ ] `/_inspect` is exact.
  - [ ] The server starts with one command.
- **Test:** pytest with `TestClient`; replay the fixtures.
- **Effort:** Medium.
- **Risks:** mock vs real drift → both use the same models, and B2 replays the same fixtures against the real backend.
- **Commit:** `feat(mockext): add mock extension backend with fault injection`

#### M04 — Test site and Playwright harness

- **Goal:** real-browser end-to-end tests and the canary privacy suite.
- **Tasks:**
  - [ ] Build a static site where every page carries a unique canary (title, path or body):
    - `article.html`, `short.html`;
    - `spa/` (pushState);
    - `login.html` (password form);
    - `bank.test/`, `mail.test/`;
    - `inject.html` (prompt-injection text);
    - `huge.html` (> 100 KB);
    - `doc.pdf`;
    - `changing.html`;
    - `iframe.html`;
    - `?token=CANARY` URLs.
  - [ ] Map test hosts with `--host-resolver-rules="MAP *.test 127.0.0.1"`.
  - [ ] Harness: a persistent Chromium context with `--disable-extensions-except` and `--load-extension`; the mock started as a fixture.
  - [ ] Helpers: `enableCollection(mode)`, `setRule(scope, level)`, `pause()`, `advanceIdle()`, `inspectSent()`, `readIndexedDb()`, `killServiceWorker()` (via CDP `ServiceWorker.stopWorker`).
  - [ ] Add an E2E job to `extension-ci.yml` (`xvfb-run` on Linux).
- **Depends on:** M00, M03.
- **Files:** `mvp1/tools/ext-test-site/**`, `ext/playwright.config.ts`, `ext/tests/e2e/{fixtures.ts,helpers.ts,smoke.spec.ts}`.
- **Acceptance criteria:**
  - [ ] The smoke test opens the popup, reads "Collection off" and finds `inspectSent()` empty, locally and in CI.
- **Test:** `npm run test:e2e`.
- **Effort:** Medium.
- **Risks:** flaky extension E2E → xvfb instead of headless, one retry, logic covered by unit tests.
- **Commit:** `test(ext): add test site and Playwright extension harness`

---

### Phase 1 — Basic extension

#### M05 — Runtime core: clock, adapters and message router

- **Goal:** the shared foundation: injected time, faked browser APIs and safe typed messaging.
- **Tasks:**
  - [ ] `Clock` with `SystemClock` and `FakeClock`.
  - [ ] Lint rules: no `Date.now()` / argument-less `new Date()` in `src/core`; no `chrome.` in `src/core`.
  - [ ] Adapters for tabs, windows, idle, alarms, storage, identity, scripting and permissions.
  - [ ] A typed message protocol (request → response unions).
  - [ ] A router that accepts only `sender.id === chrome.runtime.id` from extension pages. No `onMessageExternal`; no `externally_connectable`.
  - [ ] An alarm registry for the named alarms in §3.4.
- **Depends on:** M00.
- **Files:** `ext/src/core/clock.ts`, `ext/src/platform/*.ts`, `ext/src/messaging/{protocol,router,client}.ts`, `ext/src/alarms.ts`, `ext/eslint-rules/*`.
- **Acceptance criteria:**
  - [ ] A foreign sender is rejected.
  - [ ] Lint catches a planted `Date.now()` in core.
- **Test:** Vitest with the fake browser.
- **Effort:** Low.
- **Risks:** over-engineering → one adapter function per API actually used.
- **Commit:** `feat(ext): add runtime core, clock, adapters and message router`

#### M06 — Local storage layer

- **Goal:** typed, versioned persistence that survives worker restarts (§3.5).
- **Tasks:**
  - [ ] IndexedDB v1 stores `activity`, `queue`, `tombstones` and `diag`, with an upgrade framework.
  - [ ] Typed `storage.local` and `storage.session` accessors.
  - [ ] Assert `storage.session` access level `TRUSTED_CONTEXTS`, so injected scripts can't read tokens.
  - [ ] `purgeAll()` and `purgeWhere(predicate)`.
  - [ ] Lint rule: storage APIs are used only inside `src/storage/`.
- **Depends on:** M05.
- **Files:** `ext/src/storage/{db,schema,migrations,local,session,purge}.ts`.
- **Acceptance criteria:**
  - [ ] Data survives `killServiceWorker()`.
  - [ ] `purgeAll()` leaves every store empty.
  - [ ] Upgrading from an earlier schema keeps data.
- **Test:** Vitest + `fake-indexeddb`; E2E restart test.
- **Effort:** Medium.
- **Risks:** storage growth → retention (M28), measured in M29.
- **Commit:** `feat(ext): add versioned local storage layer`

#### M07 — Sign-in, device registration and compatibility

- **Goal:** bind the browser to the right Autonoetic account; never trust a client-supplied user ID.
- **Tasks:**
  - [ ] PKCE S256 verifier, challenge and `state`.
  - [ ] `chrome.identity.launchWebAuthFlow` → `/ext/v1/oauth/authorize`, with redirect `chrome.identity.getRedirectURL("cb")`. A `state` mismatch aborts.
  - [ ] `POST /oauth/token` with `{code, code_verifier, install_id, ext_version, contract_version}`.
  - [ ] Store the access token (15 min) in `storage.session` and the refresh token (30 days, rotating) in `storage.local`.
  - [ ] On a 401, refresh once; if that fails → `signed_out`.
  - [ ] `POST /devices/register-check` as the connection test.
  - [ ] `GET /compat` at startup and every 6 h. Unsupported → stop sending, keep the queue, show "Update required".
  - [ ] Show the account email in the popup.
  - [ ] Sign-out → `POST /oauth/revoke`, clear tokens, stop collection.
- **Depends on:** M01, M03, M06.
- **Files:** `ext/src/auth/{pkce,flow,tokens,compat}.ts`.
- **Acceptance criteria:**
  - [ ] Sign-in, sign-out and revoke work against the mock.
  - [ ] Refresh-token reuse → signed out.
  - [ ] 403 `device_revoked` → collection stopped and queue purged.
  - [ ] 409 `contract_unsupported` → banner shown and sending stopped.
  - [ ] No token ever reaches a UI page.
- **Test:** PKCE test vectors; mock fault E2E; a test that inspects every UI-bound message.
- **Effort:** High.
- **Risks:** the redirect changes with the extension ID → stable `key` (M00).
- **Commit:** `feat(ext): add PKCE sign-in, device registration and compat check`

#### M08 — Consent onboarding and collection state machine

- **Goal:** collection stays visibly off until informed, explicit enablement (extension spec §5).
- **Tasks:**
  - [ ] State machine `installed_off → signed_in → reviewing → enabled ⇄ paused → stopped → reviewing`. Every listener checks `enabled` first.
  - [ ] Screens:
    1. what may be collected and when text may be processed;
    2. what is **never** collected;
    3. the three privacy levels;
    4. starting mode, **Metadata only preselected** (D02); choosing Full processing requests the optional host permission, and declining keeps Metadata only;
    5. starter private list (D17) with per-category toggles;
    6. **Enable**;
    7. connection test and sync state.
  - [ ] Starter list as a deterministic matcher: known domains, host keywords and auth paths for banking/payments, health, government ID, webmail and sign-in pages; `localhost` and private IPs. No AI.
  - [ ] Set the `consent_epoch` and `consent_version` at Enable. Re-enabling → a new epoch, no back-fill.
  - [ ] Open onboarding on first install (`runtime.onInstalled`).
- **Depends on:** M06, M07.
- **Files:** `ext/entrypoints/onboarding/**`, `ext/src/consent/{state-machine,epoch,starter-list}.ts`, `ext/src/consent/starter-list.json`.
- **Acceptance criteria:**
  - [ ] Fresh install + 10 browsing actions → zero events and rows (INV-1).
  - [ ] Leaving without Enable → still zero.
  - [ ] Metadata only is preselected.
  - [ ] Declined permission → Metadata only.
  - [ ] Nothing from before the epoch is ever sent.
- **Test:** state-machine unit tests (every transition); E2E + `/_inspect`.
- **Effort:** Medium.
- **Risks:** the `tabs` install warning ("Read your browsing history") scares users → onboarding states plainly that history is never imported.
- **Commit:** `feat(ext): add consent onboarding and collection state machine`

#### M09 — Tab and navigation observer

- **Goal:** turn browser events into candidate observations without content scripts.
- **Tasks:**
  - [ ] Listen to `tabs.onUpdated` (URL and title, including SPA pushState), `tabs.onActivated`, `tabs.onRemoved`, `windows.onFocusChanged` and `idle.onStateChanged`.
  - [ ] Build candidates `{tab_id, window_id, url, title, at}` → normalizer → privacy gate, **before anything is stored**.
  - [ ] Ignore everything unless `enabled`. Defensively ignore incognito tabs.
  - [ ] Until M12 lands, a stub gate drops everything (D28).
- **Depends on:** M05, M08.
- **Files:** `ext/src/observe/{observer,candidate}.ts`.
- **Acceptance criteria:**
  - [ ] SPA navigation → a new candidate.
  - [ ] Nothing stored while paused or before Enable.
  - [ ] Closing a tab ends its interval.
- **Test:** fake-browser integration; E2E on `spa/`.
- **Effort:** Medium.
- **Risks:** duplicate events → sessions (M16) absorb them.
- **Commit:** `feat(ext): add tab and navigation observer`

#### M10 — Event queue, transport and retries

- **Goal:** reliable, idempotent, visible delivery of already-authorized events only (extension spec §21).
- **Tasks:**
  - [ ] Enqueue only payloads that pass the precompiled AJV validator.
  - [ ] Flush on 10 queued events, the `flush` alarm, network regained or the popup opening.
  - [ ] Batches of ≤ 50, with a persisted `batch_id` as the `Idempotency-Key`, reused on retry.
  - [ ] Handle per-event results and HTTP classes as in §8.5.
  - [ ] Backoff per D18; after 5 attempts → `failed`, with Retry.
  - [ ] **Before each send:** re-check consent, token and each item's current privacy decision. Purge items a stricter rule now forbids; drop expired items.
  - [ ] Queue cap of 5,000 (oldest metadata expires first, and the user is told); content items expire after 24 h.
- **Depends on:** M01, M06, M07, M12 (built after the gate, D28).
- **Files:** `ext/src/transport/{queue,flush,backoff,classify,client}.ts`.
- **Acceptance criteria:**
  - [ ] Offline → queued; online → sent once.
  - [ ] Worker killed mid-flush → no loss and no duplicates (INV-7).
  - [ ] `Retry-After` honoured.
  - [ ] A stricter rule purges queued items before the next send.
  - [ ] Every sent body validates against the contract.
- **Test:** `FakeClock` backoff tests; fake-browser integration; E2E with mock faults.
- **Effort:** High.
- **Risks:** alarm timing is approximate → treat delays as minimums.
- **Commit:** `feat(ext): add event queue, batching and bounded retries`

---

### Phase 2 — Privacy controls

#### M11 — URL normalization and page classification

- **Goal:** a stable `url_id` that removes noise and keeps meaning (rule set `norm_v1`).
- **Tasks:**
  - [ ] `http`/`https` only. Everything else is **unsupported → private**: `chrome://`, `chrome-extension://`, `about:`, `file://`, `view-source:`, `data:`, `blob:`, `devtools:` and the Chrome Web Store.
  - [ ] Lower-case scheme and host; punycode; drop default ports; remove `user:pass@`.
  - [ ] Drop the fragment, except `#/` and `#!/` routes.
  - [ ] Strip tracking parameters: `utm_*`, `gclid`, `fbclid`, `msclkid`, `mc_cid`, `mc_eid`, `igshid`, `ref_src`.
  - [ ] Sensitive parameters (names containing `token`, `auth`, `session`, `code`, `state`, `password`, `passwd`, `key`, `secret`, `signature`, `sig`) → class `sensitive_url`, capped at Metadata only, URL reduced to origin + path.
  - [ ] Sort the remaining parameters; decode unreserved escapes; remove the trailing slash except on the root; keep `www.`.
  - [ ] `url_id = sha256(normalized_url)`, never computed for private pages.
  - [ ] Classes: `normal`, `pdf_viewer` (metadata only), `sensitive_url`, `unsupported`.
- **Depends on:** M05.
- **Files:** `ext/src/core/normalize/{normalize,params,classify}.ts`, `ext/tests/golden/urls.json`.
- **Acceptance criteria:**
  - [ ] A golden table of ≥ 150 pairs passes.
  - [ ] Normalization is idempotent (property test).
  - [ ] Unsupported → private.
  - [ ] The `?token=CANARY` value never leaves the browser.
- **Test:** Vitest golden table + fast-check; E2E canary.
- **Effort:** Medium.
- **Risks:** over-merging distinct pages → conservative rules, the golden table, and the versioned `norm_v1`.
- **Commit:** `feat(ext): add URL normalization norm_v1 and page classes`

#### M12 — Privacy rule engine (local hard gate)

- **Goal:** decide private / metadata-only / full locally, before anything else.
- **Tasks:**
  - [ ] Rule model `{id, scope: site|page, pattern_normalized, level, origin: user|sensitive_default, author: extension|web_app, rule_version}`. Site rules match the registrable domain and its subdomains (`tldts`); page rules match the exact normalized URL.
  - [ ] Precedence (extension spec §7.1). The first step that applies wins:
    1. paused;
    2. private page rule;
    3. private site rule or starter category;
    4. metadata-only rule;
    5. full rule;
    6. default mode.
  - [ ] At the same step, the more restrictive rule wins.
  - [ ] Unsupported → private; `sensitive_url` and `pdf_viewer` are capped at metadata-only.
  - [ ] Starter categories can be turned off, or a site exempted, only by the user (D17).
  - [ ] Output `{level, privacy_rule_ref: {scope, rule_version}, rule_id}`.
  - [ ] Rule changes and pause re-evaluate open tabs immediately.
- **Depends on:** M06, M11.
- **Files:** `ext/src/core/privacy/{rules,resolve,match}.ts`, `ext/src/privacy/gate.ts`.
- **Acceptance criteria:**
  - [ ] An exhaustive table test of 6 steps × 3 levels passes.
  - [ ] Property test: no automatic loosening.
  - [ ] Private page → zero bytes and zero rows (INV-2).
  - [ ] Pause takes effect instantly.
- **Test:** Vitest + fast-check; canary E2E.
- **Effort:** Medium–High.
- **Risks:** a precedence bug leaks data → exhaustive tests plus the blocking canary suite.
- **Commit:** `feat(ext): implement local privacy rule engine and precedence`

#### M13 — Popup

- **Goal:** quick controls and the current page's state (extension spec §19).
- **Tasks:**
  - [ ] Show status, Pause/Resume and the account email.
  - [ ] Current page state: private, metadata-only, eligible for processing, processed, queued, failed or not collected — plus the deciding rule.
  - [ ] Quick actions: Don't collect this site / this page; Metadata only here; Allow full processing here. The last one requests the host permission within the click.
  - [ ] Slots for Save / Ignore / Delete (M22) and the failure banner (M25); a settings link.
  - [ ] Keyboard operable, visible focus, never colour alone.
- **Depends on:** M05, M12.
- **Files:** `ext/entrypoints/popup/**`, `ext/src/ui/components/*`.
- **Acceptance criteria:**
  - [ ] Each quick action creates the right rule and the state updates instantly.
  - [ ] axe is clean.
  - [ ] Interactive in ≤ 200 ms.
- **Test:** component tests; E2E; axe.
- **Effort:** Medium.
- **Risks:** the popup closes mid-action → the worker owns every action.
- **Commit:** `feat(ext): add popup with status, page state and quick rules`

#### M14 — Privacy settings page

- **Goal:** full rule management.
- **Tasks:**
  - [ ] Default-mode selector.
  - [ ] Private, metadata-only and full lists (site and page) with edit and remove.
  - [ ] Starter categories with toggles and site exemptions; turning one off asks for confirmation.
  - [ ] Pattern input validated through M11.
  - [ ] "Pending remote rules" that would loosen privacy, each with Confirm / Reject (from M15).
- **Depends on:** M12, M13.
- **Files:** `ext/entrypoints/options/{index.html,main.tsx}`, `ext/entrypoints/options/privacy/*`.
- **Acceptance criteria:**
  - [ ] Removing a rule re-evaluates open tabs.
  - [ ] Invalid patterns are rejected with a clear message.
  - [ ] axe is clean.
- **Test:** component tests; E2E.
- **Effort:** Medium.
- **Risks:** accidental loosening → the confirmation step.
- **Commit:** `feat(ext): add privacy settings page`

#### M15 — Config sync, rule sync and command channel

- **Goal:** consistent weights, rules and remote commands without weakening the local gate.
- **Tasks:**
  - [ ] `GET /config` at startup, every 6 h and on command.
  - [ ] `PUT /privacy-rules` on every local change (`rule_version` + 1).
  - [ ] `GET /commands` on the alarm: `pause_collection`, `purge_queue`, `update_rules`, `revoke`, `disconnect(choice)`. Each is idempotent and acknowledged once.
  - [ ] Remote rules that add restriction apply at once; loosening rules wait for confirmation (INV-6).
- **Depends on:** M07, M10, M12.
- **Files:** `ext/src/sync/{config,rules-sync,commands}.ts`.
- **Acceptance criteria:**
  - [ ] A restrictive remote rule applies within one alarm.
  - [ ] A loosening rule waits.
  - [ ] `purge_queue` works and is acknowledged once.
  - [ ] Repeated commands are harmless.
- **Test:** integration with the mock's `/_commands`; E2E.
- **Effort:** Medium.
- **Risks:** polling cost → one small GET per minute, skipped when signed out; measured in M29.
- **Commit:** `feat(ext): add config sync, rule sync and command channel`

---

### Phase 3 — Measurement and deduplication

#### M16 — Visit sessions and revisits

- **Goal:** one counted visit per URL per 30-minute session (D14).
- **Tasks:**
  - [ ] A fixed 30-minute window from the first counted visit. Refresh, back/forward and duplicate events add nothing.
  - [ ] A new-information event inside the window (content hash or title change) → a new counted visit.
  - [ ] Revisit = a counted visit in a later session (`is_revisit = true`).
  - [ ] Store the time of every counted visit (for recency in M20).
  - [ ] Persist state, so restarts don't double-count.
- **Depends on:** M09, M11, M12.
- **Files:** `ext/src/core/sessions/visit-session.ts`, `ext/src/measure/sessions.ts`.
- **Acceptance criteria:**
  - [ ] 10 refreshes in 5 min → 1 visit.
  - [ ] Return after 31 min → new session and revisit.
  - [ ] Replaying a script gives identical records.
- **Test:** `FakeClock` replay scripts; E2E on `changing.html`.
- **Effort:** Medium.
- **Risks:** none significant once D14 is fixed.
- **Commit:** `feat(ext): add visit sessions and revisit detection`

#### M17 — Active engagement time

- **Goal:** count only active attention, capped at 30 minutes per session.
- **Tasks:**
  - [ ] Count time only while the tab is active **and** its window is focused **and** idle state is `active` (60-s detection).
  - [ ] Store the interval start and a 60-s heartbeat in `storage.session`. On wake, an interval with no heartbeat for > 2 min is closed at its last heartbeat.
  - [ ] Cap at 1,800 s per session.
- **Depends on:** M09, M16.
- **Files:** `ext/src/core/engagement/intervals.ts`, `ext/src/measure/engagement.ts`.
- **Acceptance criteria:**
  - [ ] 45 min of reading → 1,800 s.
  - [ ] Background for 1 h → 0 s.
  - [ ] 10 min idle → excluded.
  - [ ] A killed worker stays within the heartbeat rule.
- **Test:** replay scripts; property test (0 ≤ value ≤ cap); E2E `advanceIdle()`.
- **Effort:** High.
- **Risks:** passive video watching counts as idle → a recorded limitation.
- **Commit:** `feat(ext): add active engagement measurement with 30-minute cap`

#### M18 — Event identity and deduplication

- **Goal:** one event per meaningful occurrence; unchanged content is reused; deleted content never returns.
- **Tasks:**
  - [ ] `event_id` = UUIDv7 at local commit, reused on every retry.
  - [ ] One metadata event per session, checkpointed on the alarm under the same `event_id` until sent.
  - [ ] `content_version_id = sha256(normalized text)`; unchanged → no new content event.
  - [ ] A tombstone cache blocks deleted `url_id` and `content_version_id`; a 409 `tombstoned` reply adds to it.
- **Depends on:** M10, M16, M17.
- **Files:** `ext/src/core/identity/{event-id,content-version}.ts`, `ext/src/dedupe/tombstones.ts`.
- **Acceptance criteria:**
  - [ ] A retried batch keeps its IDs.
  - [ ] Unchanged content is not re-sent; changed content gets a new version.
  - [ ] A mock replay returns `duplicate` for every event.
- **Test:** unit tests; E2E replay.
- **Effort:** Medium.
- **Risks:** hashing cost → `crypto.subtle.digest` on ≤ 100 KB, profiled in M29.
- **Commit:** `feat(ext): add event identity and content-version dedupe`

---

### Phase 4 — Importance scoring

#### M19 — Scoring context and relevance (G, P, I)

- **Goal:** goal, project and interest relevance from the minimum shared data (D12, D13).
- **Tasks:**
  - [ ] `GET /scoring-context` with ETag, every 6 h and on a config change; cached.
  - [ ] Keyword-set relevance: BM25-style overlap between the title (plus text, only if full processing is already permitted) and each keyword set. Best match per category, scaled 0–100.
  - [ ] A `RelevanceProvider` interface, so embeddings can replace keywords later.
  - [ ] Empty context → G = P = I = 0, stated in the explanation. Private content is never scored.
- **Depends on:** M15, M18.
- **Files:** `ext/src/scoring/context.ts`, `ext/src/core/scoring/relevance.ts`.
- **Acceptance criteria:**
  - [ ] Golden relevance vectors pass.
  - [ ] Private and paused pages are never scored.
  - [ ] A 304 response means no re-download.
- **Test:** Vitest with empty and populated mock contexts.
- **Effort:** Medium.
- **Risks:** weak relevance → Save always works; weights come from config and can be calibrated centrally.
- **Commit:** `feat(ext): add scoring context and keyword relevance`

#### M20 — Importance score, bands and explanation

- **Goal:** the exact, reproducible spec score (D15).
- **Tasks:**
  - [ ] `score = round(0.30G + 0.20P + 0.15I + 0.10V + 0.10E + 0.15F)`, with weights and bands from `config_version`.
  - [ ] V, E and F as in D15; recency decay only inside V.
  - [ ] Bands: 0–30 low, 31–60 medium, 61–80 important, 81–100 very important.
  - [ ] Store `{score, components, weights_version}` on every event.
  - [ ] A human-readable explanation for the review screens.
  - [ ] Low or medium scores never trigger extraction.
- **Depends on:** M16, M17, M19.
- **Files:** `ext/src/core/scoring/{score,bands,explain}.ts`, `ext/tests/golden/scores.json`.
- **Acceptance criteria:**
  - [ ] 50 golden vectors match exactly.
  - [ ] Boundaries 30/31, 60/61 and 80/81 are correct.
  - [ ] The score is recomputable from the stored components.
- **Test:** Vitest; property test (0 ≤ score ≤ 100).
- **Effort:** Low–Medium.
- **Risks:** client/backend rounding difference → a single documented rule (round half up at the end).
- **Commit:** `feat(ext): add importance score, bands and explanation`

---

### Phase 5 — Selective processing

#### M21 — Readable-text extraction

- **Goal:** text only for authorized, eligible pages, never from form fields.
- **Tasks:**
  - [ ] Eligibility. **All** of these must hold:
    - `enabled`;
    - level `full` with the host permission granted;
    - class `normal`;
    - not tombstoned, not suppressed;
    - score ≥ 61 **or** Save.
  - [ ] Inject the bundled extractor into the main frame only.
  - [ ] The extractor clones the DOM, removes `input`, `textarea`, `select`, `[contenteditable]`, `[type=password]` and hidden elements, runs Readability, and returns `{text, title, lang, length}`.
  - [ ] Truncate at 100 KB (`truncated = true`).
  - [ ] Text is data only and never interpreted.
  - [ ] Build the content event (`extraction_method: "readability@<version>"`); send it after its metadata event is accepted; on 409 `metadata_missing`, re-send the metadata first.
  - [ ] Failure → state `failed` (visible); metadata is kept.
- **Depends on:** M12, M18, M20.
- **Files:** `ext/entrypoints/extractor.ts`, `ext/src/extract/{eligibility,inject,sanitize}.ts`.
- **Acceptance criteria:**
  - [ ] Metadata-only → `executeScript` never called (INV-3).
  - [ ] 60 → no extraction; 61 + full → extraction (INV-4).
  - [ ] `login.html` → no input values (INV-5).
  - [ ] `huge.html` is capped.
  - [ ] `inject.html` leaves settings unchanged.
- **Test:** eligibility unit tests; canary E2E.
- **Effort:** Medium–High.
- **Risks:** Readability fails on some SPAs → a visible `failed` state; no fallback scraper.
- **Commit:** `feat(ext): add selective readable-text extraction`

#### M22 — Feedback: Save, Ignore and Delete

- **Goal:** explicit user signals with exactly-once effects.
- **Tasks:**
  - [ ] Popup and review buttons produce a `FeedbackEvent` (UUIDv7, debounced).
  - [ ] **Save** → F = 100. On a private or metadata-only page, **first ask for page-specific full-processing permission**: create the page rule and request the host permission in the click. Declining sends nothing.
  - [ ] **Ignore** → `suppressed` (never processed or promoted). The raw record is kept until retention.
  - [ ] **Delete** → local purge + tombstone + `POST /deletions` (scope `item`).
- **Depends on:** M10, M12, M13, M21.
- **Files:** `ext/src/feedback/{save,ignore,delete}.ts`.
- **Acceptance criteria:**
  - [ ] Double-click → one event.
  - [ ] Ignored items are never extracted.
  - [ ] Delete is instant locally.
  - [ ] Save asks first on metadata-only pages.
- **Test:** unit tests; E2E with `/_inspect`.
- **Effort:** Medium.
- **Risks:** users expect Save to bypass privacy → the prompt explains why.
- **Commit:** `feat(ext): add Save, Ignore and Delete feedback`

---

### Phases 6–7 — Review surfaces

#### M23 — Activity review ("what was collected and why")

- **Goal:** the user sees every collected item, its reason and its state, and can delete it (D24).
- **Tasks:**
  - [ ] Options tab listing items from local IndexedDB: time, site, privacy level and rule, score with components and explanation, processing state, `deletion_state`, Delete.
  - [ ] Merge the server view from `GET /activity` when online (D07).
  - [ ] Filter by site and date; paginate.
- **Depends on:** M14, M20, M22.
- **Files:** `ext/entrypoints/options/activity/*`.
- **Acceptance criteria:**
  - [ ] Every collected item appears with all fields.
  - [ ] Private pages never appear.
  - [ ] Delete works from the list.
  - [ ] The page works offline (local data).
- **Test:** component tests; E2E.
- **Effort:** Medium.
- **Risks:** large lists → a time index and pagination.
- **Commit:** `feat(ext): add activity review screen`

#### M24 — Memory and identity review

- **Goal:** the extension spec §19 memory and identity surfaces (D04).
- **Tasks:**
  - [ ] Memory tab: `GET /memory?tier=temporary|possible_interest|durable` showing evidence, confidence and correction state. Actions via `POST /memory/{id}/actions` `{save|ignore|delete|correct}`.
  - [ ] Identity tab: `GET /identity-reviews` showing ambiguous people with sources and context. Buttons **Same person / Different people / Not sure** via `POST /identity-reviews/{id}`.
  - [ ] If the endpoints return 404 or `contract_unsupported`, show deep links to the web app's memory and identity pages instead.
- **Depends on:** M23 (mock data from M03; real data from B5/B6).
- **Files:** `ext/entrypoints/options/{memory,identity}/*`.
- **Acceptance criteria:**
  - [ ] Both tabs render from mock data.
  - [ ] Each action reaches the backend exactly once.
  - [ ] "Not sure" causes no merge and no repeat prompt (mock rule).
  - [ ] The fallback links work.
- **Test:** component tests; E2E against the mock.
- **Effort:** Medium.
- **Risks:** backend late → the fallback.
- **Commit:** `feat(ext): add memory and identity review screens`

#### M25 — Failure and sync-status surface

- **Goal:** every failure is visible with safe guidance; nothing ever broadens collection.
- **Tasks:**
  - [ ] A popup banner (the most severe failure) plus an options **Status** tab covering offline, auth, permission, queue, processing and deletion failures.
  - [ ] Each failure has a specific message and a safe action: Retry, Sign in again, Grant permission, Update.
  - [ ] Merge `GET /status` (no payloads) with local queue state.
- **Depends on:** M10, M13.
- **Files:** `ext/src/status/*`, `ext/entrypoints/options/status/*`.
- **Acceptance criteria:**
  - [ ] Every mock fault shows its message and action.
  - [ ] No failure path changes privacy settings.
- **Test:** E2E across all mock faults.
- **Effort:** Low–Medium.
- **Risks:** alert fatigue → one banner, with details in the tab.
- **Commit:** `feat(ext): add failure and sync-status surface`

---

### Phase 8 — Deletion and disconnect

#### M26 — Scoped deletion

- **Goal:** delete an item, a site, a period or everything — locally at once, then on the backend with verifiable status.
- **Tasks:**
  - [ ] A deletion screen for each scope, with a confirmation explaining what will be removed.
  - [ ] Local purge + tombstones first, then `POST /deletions` (`Idempotency-Key`).
  - [ ] Poll `GET /deletions/{id}` and show `in_progress`, `completed` or `partially_failed`, with a safe retry.
  - [ ] Deleting a site offers an optional "Also stop collecting this site" checkbox. Deleting and blocking stay separate actions.
- **Depends on:** M10, M22 (real cascade: B7).
- **Files:** `ext/src/deletion/{scopes,local-purge,request}.ts`, `ext/entrypoints/options/delete/*`.
- **Acceptance criteria:**
  - [ ] Every scope leaves no local rows.
  - [ ] All three statuses display.
  - [ ] A revisited deleted page is not re-extracted.
- **Test:** IndexedDB inspection E2E; mock deletion scenarios.
- **Effort:** Medium.
- **Risks:** the user assumes the backend is done → the status stays visible until `completed`.
- **Commit:** `feat(ext): add scoped deletion with status tracking`

#### M27 — Disconnect choices and re-enable

- **Goal:** the three disconnect choices, each explained before confirmation (D05).
- **Tasks:**
  - [ ] Disconnect screen:
    - **Stop collection only** (default);
    - **Stop and ignore existing**;
    - **Stop and delete all**.
    Each shows a plain summary of what remains and what is deleted.
  - [ ] For every choice: stop alarms, purge the queue, `POST /disconnect {choice}`, `POST /oauth/revoke`, clear tokens, state `stopped`.
  - [ ] Data kept under Stop-only can still be deleted later (M26).
  - [ ] Re-enable → onboarding → a new consent epoch; nothing from the stopped period is imported.
  - [ ] The incoming `disconnect(choice)` command runs the same flow.
- **Depends on:** M15, M26 (real behaviour: B7).
- **Files:** `ext/src/deletion/disconnect.ts`, `ext/entrypoints/options/disconnect/*`.
- **Acceptance criteria:**
  - [ ] Each choice produces the stated behaviour (mock state `usable` / `excluded` / `delete_requested`).
  - [ ] Re-enable imports nothing.
- **Test:** E2E against the mock.
- **Effort:** Medium.
- **Risks:** the network fails mid-disconnect → the local stop happens first; the backend calls retry through the queue.
- **Commit:** `feat(ext): add disconnect choices and re-enable flow`

#### M28 — Local retention jobs

- **Goal:** no local data outlives its period (D20).
- **Tasks:**
  - [ ] A daily `retention` alarm (also run at startup) that deletes:
    - activity > 30 days;
    - diagnostics > 7 days;
    - content queue > 24 h;
    - metadata queue > 30 days;
    - tombstones > 2 years.
  - [ ] Record deletion counts only (no URLs).
- **Depends on:** M06.
- **Files:** `ext/src/retention/jobs.ts`.
- **Acceptance criteria:**
  - [ ] With `FakeClock`, exactly the expired rows are removed at each boundary.
- **Test:** Vitest + `fake-indexeddb`.
- **Effort:** Low.
- **Risks:** the browser is closed for days → the startup run.
- **Commit:** `feat(ext): add local retention jobs`

---

### Phase 9 — Hardening and release

#### M29 — Hardening: security, performance and reliability

- **Goal:** evidence that the extension is safe, light and robust.
- **Tasks:**
  - [ ] Run the §9.6 security checklist → `extension/evidence/security-review.md`.
  - [ ] Dependency audit (`npm audit` / OSV-Scanner) and licence check.
  - [ ] Performance profiling on a scripted workload:
    - no long tasks on non-eligible pages;
    - extraction ≤ 150 ms p95;
    - service worker ≤ 50 MB;
    - ≤ 1 batch request per minute;
    - ≤ 20 MB storage after 30 simulated days;
    - popup ≤ 200 ms.
    Finalize the targets from the measurements.
  - [ ] Reliability drills:
    - 2 h offline;
    - repeated worker kills;
    - revoked refresh token;
    - 30 min of 500s;
    - a rule tightened with 200 items queued;
    - a contract mismatch.
  - [ ] Re-verify the Chrome facts in §13.2 (A3).
- **Depends on:** M00–M28.
- **Files:** `ext/tests/perf/*`, `extension/evidence/{security-review,performance,reliability}.md`.
- **Acceptance criteria:**
  - [ ] All drills pass.
  - [ ] Targets are met, or deviations are recorded and accepted.
  - [ ] No open high-severity finding.
- **Test:** Playwright + CDP metrics; chaos scripts against the mock.
- **Effort:** Medium.
- **Risks:** late surprises → a small performance smoke test in CI from Phase 3 onward.
- **Commit:** `chore(ext): harden, profile and record reliability drills`

#### M30 — Packaging and release

- **Goal:** a versioned, installable build for controlled use (D25).
- **Tasks:**
  - [ ] Set the manifest `version` 1.0.0 and update `ext/CHANGELOG.md`.
  - [ ] Produce the upload artifact with `npm run zip`.
  - [ ] Write the store listing and privacy practices: single purpose, data use, no sale, limited use, permission justifications (`tabs`, `idle`, `scripting`, optional host access).
  - [ ] Submit an unlisted Web Store item; keep the unpacked build ready as the fallback.
  - [ ] Complete the §11.3 checklist and record it.
- **Depends on:** M29.
- **Files:** `ext/store/{listing.md,privacy-practices.md}`, `ext/CHANGELOG.md`, `extension/evidence/release-v1.0.0.md`.
- **Acceptance criteria:**
  - [ ] Appendix A is all green.
  - [ ] The zip installs cleanly in a new profile.
  - [ ] The team approves controlled use.
- **Test:** clean-profile install plus the manual checklist (§10.6).
- **Effort:** Low–Medium.
- **Risks:** store review delay → the unpacked fallback.
- **Commit:** `chore(ext): package extension v1.0.0`

---

## 6. Part 2 — Backend integration modules (B1–B7)

Build these **after** Part 1, when the core backend has its prerequisites:

- F7 (auth, RLS, consent, outbox);
- MVP1 1–5 (accounts, ingestion, extraction, deletion);
- MVP 2 identity;
- MVP 3 goals and behaviour.

They live in `mvp1/services/backend/autonoetic/` (`api/ext_v1/` and `extension/`). Ownership follows D26.

| ID | Module | Main tasks | Depends on | Acceptance | Effort | Commit |
|---|---|---|---|---|---|---|
| **B1** | `/ext/v1` router, device OAuth and tokens | "Connect this browser" authorize page (needs a web session); PKCE token; revoke; `devices` and `device_tokens`; 15-min / 30-day rotating tokens with family revocation; `register-check`; `compat`; size and rate limits; user derived only from the token; `ProblemError` 403 codes | M01, F7, MVP1 1 | Cross-user token misuse → 403; refresh reuse revokes the family; forged IDs ignored; the isolation suite covers `/ext/v1` | High | `feat(api): add /ext/v1 auth and device tokens` |
| **B2** | Event validation and idempotent ingestion | Validate batches; privacy re-check (422 + security audit); epoch check; idempotent `source_items(browser_visit)`, `activity_events(browser.visit_session)` and `evidence`, plus an outbox event in one transaction; works with Neo4j off | B1, MVP1 2 | Replay → `duplicate`; `readable_text` on metadata → 422; Neo4j down → accepted; M02 fixtures and Schemathesis pass | Medium | `feat(ingestion): add idempotent browser event ingestion` |
| **B3** | Scoring context, config, rules, commands, activity and status | `GET /scoring-context` (labels + keywords; ETag), `GET /config`, `PUT /privacy-rules` (mirror into `privacy_rules`), `GET /commands` + ack, `GET /activity` (with `deletion_state`), `GET /status` | B1, B2; goals from MVP 3 | Context contains labels and keywords only; web-app rule edits become `update_rules`; status and activity never contain page text | Medium | `feat(api): add ext scoring context, config, commands and status` |
| **B4** | Content processing pipeline | `POST /content` only for an accepted `full` metadata event (409 `metadata_missing` otherwise); tombstone check (409 `tombstoned`); `document_versions` by `content_version_id`; chunk → embed → summary, topics and entity proposals via the core pipeline; evidence | B2, MVP1 3–4 | Only authorized content processed; unchanged content reused; tombstoned content rejected | High | `feat(extraction): add browser content processing pipeline` |
| **B5** | Browser memory lifecycle + memory endpoints | `browser_interest` observations with the extension spec §12 rules as versioned config (D16); Save promotes; corrections and deletes override reinforcement; `GET /memory`, `POST /memory/{id}/actions` | B4, MVP 3 behaviour | Fake-clock timelines hit every promotion and demotion; no memory without evidence | Medium | `feat(memory): add browser memory lifecycle and review endpoints` |
| **B6** | Identity, relationships, conflicts + identity endpoints | Identity candidates only; core identity decides per D11; relationship owner and status (extension spec §13.1); conflicts via the global hierarchy with history kept; `GET/POST /identity-reviews` | B4, MVP 2 identity | Extension spec §13 and §13.1 tables pass as fixtures; no uncertain auto-merge; supersession keeps history | Medium | `feat(identity): route browser identity and conflicts through core services` |
| **B7** | Deletion cascade, disconnect and retention | Extension spec §16 steps 1–7 via the C29 orchestrator; hash-only tombstones; `POST /deletions` + status; `POST /disconnect` → `retained_data_policy`; retention jobs (raw 30 d, temporary 7 d, possible 30 d) | B2–B6, MVP1 5 | Zero residue in PostgreSQL, Chroma, Neo4j and object storage; re-ingestion blocked; each disconnect choice correct | High | `feat(deletion): add browser deletion cascade, disconnect and retention` |

**MVP 4 integration checklist** (main plan *Integration acceptance*):

- [ ] Events accepted with Neo4j disabled.
- [ ] Delete cascade verified in all stores.
- [ ] Disconnect → `usable` / `excluded` / `delete_requested→deleted`.
- [ ] Cross-user token misuse → 403.
- [ ] Batch replay creates no duplicates.
- [ ] Metadata event with `readable_text` → 422 + audit event.
- [ ] All Part 1 E2E suites pass against the real backend (staging) as well as the mock.

---

## 7. Build order and dependency map

### 7.1 Dependency graph

```mermaid
flowchart TD
  M00 --> M01 --> M02 --> M03
  M00 --> M04
  M03 --> M04
  M00 --> M05 --> M06 --> M07
  M03 --> M07
  M07 --> M08 --> M09
  M05 --> M11
  M06 --> M12
  M11 --> M12
  M12 --> M10
  M07 --> M10
  M12 --> M13 --> M14
  M10 --> M15
  M12 --> M15
  M09 --> M16
  M12 --> M16
  M16 --> M17 --> M18
  M10 --> M18
  M15 --> M19
  M18 --> M19 --> M20 --> M21 --> M22
  M13 --> M22
  M22 --> M23 --> M24
  M10 --> M25
  M13 --> M25
  M06 --> M28
  M22 --> M26 --> M27
  M15 --> M27
  M24 & M25 & M27 & M28 --> M29 --> M30
  M01 --> B1 --> B2 --> B4 --> B5
  B1 --> B3
  B2 --> B3
  B4 --> B6
  B5 & B6 --> B7
```

### 7.2 Build sequence

| Step | Module | Phase gate reached |
|---|---|---|
| 1 | M00 Scaffold | — |
| 2 | M01 Contract | — |
| 3 | M02 Fixtures | — |
| 4 | M03 Mock backend | — |
| 5 | M04 E2E harness | **Phase 0** |
| 6 | M05 Runtime core | — |
| 7 | M06 Storage | — |
| 8 | M11 URL normalization | — |
| 9 | M07 Sign-in | — |
| 10 | M08 Consent | — |
| 11 | M09 Observer (stub gate) | — |
| 12 | M12 Privacy engine | — |
| 13 | M10 Queue and transport | **Phase 1** |
| 14 | M13 Popup | — |
| 15 | M14 Settings | — |
| 16 | M15 Sync and commands | **Phase 2** |
| 17 | M16 Sessions | — |
| 18 | M17 Engagement | — |
| 19 | M18 Identity and dedupe | **Phase 3** |
| 20 | M19 Relevance | — |
| 21 | M20 Score | **Phase 4** |
| 22 | M21 Extraction | — |
| 23 | M22 Feedback | **Phase 5** (mock) |
| 24 | M25 Failure surface | — |
| 25 | M23 Activity review | — |
| 26 | M24 Memory and identity review | **Phases 6–7** (mock) |
| 27 | M28 Retention | — |
| 28 | M26 Deletion | — |
| 29 | M27 Disconnect | **Phase 8** (mock) |
| 30 | M29 Hardening | — |
| 31 | M30 Release | **Phase 9** |
| 32+ | B1 → B2 → B3 → B4 → B5 → B6 → B7 | MVP 4 integration; re-run phases 5–8 against the real backend |

### 7.3 Parallel work (if a teammate helps)

| Track | Modules | Can start after |
|---|---|---|
| Pure core logic | M11, M16/M17 core, M20 core | M05 |
| UI shells with fixture data | M13, M14, M23, M24, M25 layouts | M05 |
| Test assets | M04 site, golden URL and score tables | M00 |
| Backend | B1–B3 | M01 + F7/MVP1 1 |

---

## 8. Integration contract

### 8.1 Rules

1. HTTPS to `/ext/v1` only.
2. Only the PostgreSQL write is needed to accept an event; the graph is optional.
3. The backend can only tighten privacy, never loosen it.
4. The user comes from the token only.
5. `Authorization: Bearer <access token>` (audience `ext`).
6. `Idempotency-Key` on every mutating POST.
7. Errors are RFC 9457 `application/problem+json` with `code`, `retryable` and `retry_after_s`.

### 8.2 Main payloads

**Metadata event** (from the main plan, unchanged):

```json
{
  "event_id": "uuidv7",
  "event_version": "1.0.0",
  "install_id": "uuid",
  "consent_epoch": "2026-12-01T10:00:00Z",
  "observed_at": "timestamp",
  "visit_session_id": "uuid",
  "privacy_level": "metadata_only | full",
  "privacy_rule_ref": {"scope": "site|page|default", "rule_version": 12},
  "url_id": "sha256(normalized_url)",
  "normalized_url": "string | null",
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

**Other payloads:**

| Payload | Fields |
|---|---|
| Content event | `event_id`, `metadata_event_id`, `url_id`, `content_version_id`, `readable_text` (≤ 100 KB), `truncated`, `extraction_method`, `language`, `observed_at` |
| Feedback event | `event_id`, `install_id`, `feedback_type: save\|ignore\|delete`, `target: {url_id, content_version_id?, memory_id?}`, `observed_at` |
| Activity item | `url_id`, `domain`, `title?`, `last_observed_at`, `privacy_level`, `importance`, `processing_state`, `deletion_state: active\|delete_requested\|deleted` |
| Memory item | `memory_id`, `tier: temporary\|possible_interest\|durable`, `label`, `evidence[]`, `confidence`, `correction_state`, `updated_at` |
| Identity review | `review_id`, `candidates[]: {name, context, source}`, `confidence` |
| Disconnect request | `choice: stop_collection\|stop_and_exclude\|stop_and_delete` |
| Deletion request | `scope: item\|site\|period\|all`, `target` (`url_id`, `domain` or `{from, to}`) |

The schemas have **no** password, form, cookie or credential fields, and `additionalProperties` is `false` everywhere. **Private pages never produce an event.**

### 8.3 Endpoints (`ext-contract 1.0.0`)

| Endpoint | Purpose | Ext module | Backend |
|---|---|---|---|
| `GET /oauth/authorize` (via `launchWebAuthFlow`), `POST /oauth/token`, `POST /oauth/revoke` | Sign-in, refresh, revoke | M07, M27 | B1 |
| `POST /devices/register-check` | Connection test | M07, M08 | B1 |
| `GET /compat` | Contract compatibility | M07 | B1 |
| `POST /events:batch` (≤ 50) | Metadata events | M10, M18 | B2 |
| `POST /content` | Content event | M21 | B4 |
| `GET /scoring-context` (ETag) | Labels + keyword sets | M19 | B3 |
| `POST /feedback` | Save / Ignore / Delete | M22 | B2, B5 |
| `GET /config`, `PUT /privacy-rules` | Weights and bands; rule mirror | M15 | B3 |
| `GET /commands`, `POST /commands/{id}/ack` | Web app → extension | M15, M27 | B3 |
| `GET /activity?cursor=&limit=` | Server activity view | M23 | B3 |
| `GET /memory?tier=&cursor=`, `POST /memory/{id}/actions` | Memory review | M24 | B5 |
| `GET /identity-reviews`, `POST /identity-reviews/{id}` | Identity review | M24 | B6 |
| `POST /deletions`, `GET /deletions/{id}` | Scoped deletion | M26 | B7 |
| `POST /disconnect` | Disconnect choice | M27 | B7 |
| `GET /status` | Sync status without payloads | M25 | B3 |

### 8.4 Backend processing (main plan)

- **Metadata event:** `source_items(kind=browser_visit, provider_item_id=url_id)` + `activity_events(browser.visit_session)` + `evidence` + an outbox event.
- **Content event:**
  - `document_versions`;
  - chunks → Chroma embeddings;
  - summary, topics and entity proposals;
  - identity candidates;
  - a `browser_interest` observation;
  - a Neo4j projection only when enabled.

### 8.5 Response handling

| Response | Extension action |
|---|---|
| `accepted` / `duplicate` | Remove from the queue |
| `rejected`, `retryable=false` (including `consent_epoch_stale`) | Drop; visible failure |
| 401 | Refresh once, then `signed_out` |
| 403 `device_revoked` / `consent_withdrawn` | Stop; purge the queue; show the state |
| 409 `contract_unsupported` | Stop sending; "Update required" |
| 409 `metadata_missing` | Send the metadata event first |
| 409 `tombstoned` | Drop; add a local tombstone |
| 413 / 422 | Split or drop (non-retryable) |
| 429 / 5xx / network | D18 backoff; visible after 5 attempts |

### 8.6 Links to other FYP components

| Component | Link |
|---|---|
| Auth (C03) | Device OAuth; the web app lists and revokes devices |
| Policy/Consent (C04) | `consents(extension_collection)`; `privacy_rules` mirror |
| Behaviour (C20–C22) | `browser.visit_session` events; `browser_interest` observations |
| World state (C13) | Temporary → possible → durable tiers |
| Identity (C12) | Candidates only; the backend decides |
| Feedback (C28) | Save / Ignore / Delete semantics shared with the web app |
| Deletion (C29) | Item, site, period and all scopes; tombstones |
| Web app (C01) | Rule edits as commands; fallback for memory and identity review |
| World generator (Foundation 4) | Synthetic browser events drive B2–B5 tests |

---

## 9. Security, privacy and permissions

### 9.1 Permissions

| Permission | Why | When |
|---|---|---|
| `tabs` | URL and title for metadata mode, without host access | Install |
| `idle` | Exclude idle time | Install |
| `alarms` | Timers that survive worker shutdown | Install |
| `storage` | Settings, rules, tokens, queue | Install |
| `identity` | Sign-in flow | Install |
| `scripting`, `activeTab` | Inject the extractor into eligible tabs; Save on the current tab | Install |
| API origin host permission | Talk to `/ext/v1` | Install |
| Optional `https://*/*`, `http://*/*` | Read page text, for full processing only | When the user first chooses full processing |

**Never requested:** `history`, `cookies`, `webRequest`, `webNavigation`, `debugger`, `unlimitedStorage`, `externally_connectable`. Incognito is `not_allowed`.

### 9.2 Never collected

Passwords, form values, cookies, tokens, payment data, keystrokes, history before enablement, incognito activity, private pages, and text from metadata-only pages.

### 9.3 Protection measures

| Area | Measure |
|---|---|
| Local hard gate | M12 runs before scoring, storage and sending |
| Minimization | Each feature receives only its signals; sensitive parameters stripped; no hash for private pages |
| Transport | HTTPS to one origin; 15-min access tokens; rotating refresh with family revocation; server-side revoke |
| Secrets | None in the bundle (bundle scan); config holds the API origin only |
| Tokens | Worker-only storage (`TRUSTED_CONTEXTS`); never sent to UI or page scripts |
| Untrusted pages | Text is data only; no `eval`; strict CSP; prompt-injection test page |
| Isolation | Backend RLS and per-user collections; user A's token can't submit for user B |
| Logs | Local diagnostics hashed, 7 days; backend logs redacted, 14 days |
| Immediate control | Pause, rules and deletion apply without a restart |
| Retention | Local (M28) and backend (B7) jobs; hash-only tombstones |

### 9.4 Consent

- **Off until enabled:** collection is off until Enable.
- **Defaults:** Metadata only is preselected (D02); full processing needs a deliberate choice plus a permission grant.
- **Epoch:** every event carries the `consent_epoch`.
- **Consent record:** the backend stores `consents(extension_collection, version, text_hash)`.
- **Re-consent:** changed consent text requires re-consent.

### 9.5 Threats and controls

| Threat | Control |
|---|---|
| Malicious dependency or update | Lockfile, audit, manifest diff check, bundle scan |
| Token theft | Short-lived tokens, rotation, family revocation, device revoke |
| Page attacks the extension | No external messaging; sender checks; extractor has no storage access |
| Prompt injection in page text | Text treated as data on both sides; no action from content |
| Backend loosens privacy | Remote loosening needs user confirmation |

### 9.6 Security checklist (M29)

- [ ] Manifest equals the approved set.
- [ ] Bundle has no secrets, remote code or `eval`.
- [ ] Router rejects foreign senders.
- [ ] Tokens never reach UI or page contexts.
- [ ] Canary suite green.
- [ ] Sensitive parameters never sent.
- [ ] Controls apply without restart.
- [ ] Dependency audit clean.
- [ ] Licences approved.
- [ ] Backend validation, privacy re-check and isolation suite cover `/ext/v1`.

---

## 10. Testing strategy

### 10.1 Test levels

| Level | Proves | Tooling | When |
|---|---|---|---|
| Unit | Pure logic | Vitest | Every commit |
| Property | Invariants on generated inputs | fast-check | Every commit |
| Fake-browser integration | Worker modules wired together | WXT fake browser, `FakeClock`, `fake-indexeddb` | Every commit |
| Contract | Every payload matches the contract | AJV; pytest; Schemathesis (backend); shared fixtures | Every commit |
| E2E | Real Chromium behaviour | Playwright + test site + mock | Every PR; nightly |
| Privacy canary (**blocking**) | Nothing forbidden leaves the browser | §10.3 | Every PR |
| Accessibility | Keyboard and screen-reader use | axe + manual check | UI changes |
| Backend | B1–B7, including deletion residue | pytest + testcontainers | Backend PRs |
| Performance | Overhead within targets | Playwright + CDP | Smoke from Phase 3; full in M29 |
| Manual | Real browsing and UX | §10.6 | Every phase gate |

### 10.2 Browsers

| Browser | How |
|---|---|
| **Google Chrome stable**, Windows 11 | Manual checklist; Playwright `channel: "chrome"` locally |
| **Chromium** (Playwright), Linux | Automated CI |
| Chrome at `minimum_chrome_version` | One smoke test before release |
| Edge, Brave, Firefox, Safari | Not supported in v1 |

### 10.3 Canary privacy suite (blocking)

| Scenario | Must hold |
|---|---|
| Before consent, or signed in but not enabled | No request bodies; no activity rows |
| Paused | Same, for the paused period |
| Private site or page; starter categories (`bank.test`, `mail.test`, `login.html`, `localhost`) | Canary never appears in requests or IndexedDB |
| Metadata-only | Body canary never appears; title canary only in metadata events |
| Full, score < 61 | Body canary never appears |
| Full, score ≥ 61 | Body canary only in `POST /content` |
| `?token=CANARY` | Never appears |
| Login form | No input value appears |
| Incognito | Nothing observed |

### 10.4 Deterministic replay

- Recorded event scripts with `FakeClock` produce byte-identical records and scores on every run.
- Backend lifecycle and retention tests use fake-clock timelines.

### 10.5 Environments

| Environment | Backend |
|---|---|
| Local | Mock (M03) |
| CI | Mock + fixtures |
| Staging | Real backend, synthetic accounts (`actions-extension` profile) |
| Pilot | Real backend after the real-data gate and Phase 9 approval |

**Synthetic data only** until the main plan's real-data gate.

### 10.6 Manual checklist (each phase gate)

- [ ] Fresh profile install: collection is off.
- [ ] Sign-in shows the right email.
- [ ] Onboarding shows the "never collected" list; Metadata only is preselected.
- [ ] Ten sites browsed appear in activity review with the deciding rule.
- [ ] Pause, browse, resume: nothing recorded while paused.
- [ ] Mark a site private: new visits are dropped.
- [ ] Full processing extracts only after the threshold or a Save.
- [ ] Save on a metadata-only page asks for permission first.
- [ ] Offline, then online: the queue drains once; offline state shown.
- [ ] Delete an item, a site and everything; status is shown.
- [ ] Each disconnect choice shows its summary first.

---

## 11. Packaging, deployment and git workflow

### 11.1 Build and run

```powershell
cd mvp1/apps/extension
npm ci
npm run dev       # dev build with reload, pointing at the mock
npm run build     # production build in .output/chrome-mv3/
npm run zip       # store/upload artifact
```

**Load in Chrome:** open `chrome://extensions`, turn on **Developer mode**, click **Load unpacked**, and select `.output/chrome-mv3/`.

**Start the mock** (from `mvp1/`):

```powershell
uv run --package mock-ext-backend uvicorn mock_ext_backend.app:app --port 8790
```

### 11.2 Builds

| Build | API origin | Distribution |
|---|---|---|
| `dev` | `http://127.0.0.1:8790` (mock) or `http://127.0.0.1:8000` | Unpacked |
| `staging` | Staging VM | Unpacked (team) |
| `pilot` | Pilot URL | Unlisted Web Store item; unpacked fallback |

### 11.3 Release checklist

- [ ] Appendix A all green.
- [ ] Canary suite green.
- [ ] §9.6 checklist signed.
- [ ] Performance targets met or deviations recorded.
- [ ] Version and changelog updated.
- [ ] Zip tested in a clean profile.
- [ ] Privacy-practices text and permission justifications written.
- [ ] Team approval recorded.

### 11.4 Publishing

- A Chrome Web Store developer account is needed (one-time fee).
- Publish as **Unlisted**, with the single purpose, permission justifications and data-use disclosures.
- Submit at the start of Phase 9; the unpacked build is the fallback.

### 11.5 Git workflow

- **Branch:** all work on `browser-extension`. Nothing goes to `main` unless you later open and approve a pull request.
- **Author:** `zarshamwaleed` (local `git config user.name`), on the commit-author allow-list.
- **No attribution:**
  - no `Co-Authored-By` trailer;
  - no "Generated with" line;
  - no AI attribution.
  - The hooks (`git config core.hooksPath .githooks`) and the CI commit policy enforce this.
- **One commit per module**, using the **Commit** line in each module. Format (Conventional Commits):

```text
feat(ext): implement local privacy rule engine and precedence

What changed and why. Tests run and their result.

Refs: M12
```

- **Scopes:** `ext`, `contracts`, `mockext`, plus the backend scopes for B-modules.
- **After each commit:** `git log -1 --format=full`. Confirm the author is `zarshamwaleed` and that there is no trailer.

### 11.6 Tags (after team approval)

`ext-contract-v1.0.0` (after M01 review), `ext-phase-0` … `ext-phase-9`, `ext-v1.0.0`.

---

## 12. Milestones

The project documents set no calendar dates; the team attaches dates after capacity review (project spec §18). The milestones are therefore tied to the MVP sequence. Durations are estimates for one developer.

| Milestone | Modules | Gate (extension spec §25) | MVP alignment | Duration |
|---|---|---|---|---|
| X0 Contract and fixtures | M00–M04 | Private, metadata and full scenarios replay before browser integration | During MVP 1 | 2–3 weeks |
| X1 Basic extension | M05–M10 | Activity only after consent; no history imported | During MVP 1 | 3–4 weeks |
| X2 Privacy controls | M11–M15 | Private and paused send nothing; metadata-only sends no content | MVP 1–2 | 2–3 weeks |
| X3 Measurement | M16–M18 | Signals match deterministic fixtures | MVP 2 | 2–3 weeks |
| X4 Scoring | M19–M20 | Scores reproduce exactly; low-value pages avoid processing | MVP 2–3 | 1–2 weeks |
| X5 Selective processing | M21–M22 | Only authorized important content is processed | MVP 3 (mock) | 2 weeks |
| X6–7 Review | M23–M25 | Memories inspectable; ambiguity handled safely | MVP 3 (mock) | 2–3 weeks |
| X8 Deletion and disconnect | M26–M28 | Deletion and permission outcomes proven | MVP 3–4 (mock) | 2 weeks |
| X9 Hardening and release | M29–M30 | Acceptance suite passes; controlled use approved | Before Pilot Readiness | 1–2 weeks |
| Integration | B1–B7 + re-run X5–X8 on the real backend | Main plan MVP 4 integration checklist | MVP 4 | 4–6 weeks (shared with the Data lane) |

**Rules:**

- The extension **never blocks** a core readiness milestone. If integration isn't ready by MVP 4, the extension is evaluated standalone and left out of the pilot.
- Plan buffer for exam periods.

---

## 13. Team sign-off, assumptions and limitations

### 13.1 Items needing a team signature

All technical questions are answered in §2. Only these need a team record, because they change or extend an approved document or need names:

- [ ] D01 — sign the main plan's recorded scope decision for the extension.
- [ ] D04, D05, D06, D08 — approve the additions to the main plan's `/ext/v1` endpoint list and error codes. This happens through the M01 contract review (two approvals).
- [ ] D26 — assign the owners of B1–B7.
- [ ] Tick and date the extension spec §28 approval checklist.
- [ ] Create the Chrome Web Store developer account before Phase 9.
- [ ] Update `mvp1/README.md` §10.1 to say "an author on the allow-list" instead of a single name.

### 13.2 Assumptions

- **A1:** The extension spec reflects the approved Extension Q&A, which is not in the repository.
- **A2:** The `.docx` and `.md` versions of the main plan are the same version (word-level comparison: formatting differences only).
- **A3:** These Chrome facts hold today; re-verify at M00 and M29:
  - MV2 is disabled;
  - the service worker stops after about 30 s idle;
  - the minimum alarm period is 30 s;
  - the default idle detection interval is 60 s;
  - the `launchWebAuthFlow` redirect is `https://<id>.chromiumapp.org/`;
  - `incognito: "not_allowed"` is supported.
- **A4:** Development uses synthetic data only until the real-data gate.
- **A5:** Effort and durations are estimates and will change with capacity.

### 13.3 Known limitations (accepted for v1)

- Sensitive data in URL paths is not detected (D29).
- Passive reading or watching without input counts as idle after 60 s.
- Readability can fail on some SPAs; the page then stays metadata-only with a visible `failed` state.
- Keyword relevance is coarse; Save is the reliable signal.
- Until goal data exists (MVP 3), pages are processed only on Save (D13).

---

## Appendix A — Acceptance traceability

### A.1 Extension spec §24 acceptance criteria

| ID | Criterion | Modules | Evidence |
|---|---|---|---|
| AC-01 | Collection disabled until enabled after consent | M08 | Zero-events E2E; state-machine tests |
| AC-02 | No pre-installation history | M00, M08, M09 | No `history` permission; epoch tests |
| AC-03 | Pause and Private: no collection or transmission | M12, M10 | Canary suite |
| AC-04 | Metadata-only never sends content | M12, M21 | `executeScript` never called; canary suite |
| AC-05 | Full processing limited to authorized pages and fields | M21, B2 | Eligibility tests; login canary; B2 422 test |
| AC-06 | One counted visit per URL per 30-min session unless new information | M16 | Refresh, revisit and replay tests |
| AC-07 | Refresh, idle and background don't inflate engagement | M17 | Cap, background and idle tests |
| AC-08 | Scores reproducible from components and weights | M20 | Golden vectors |
| AC-09 | Low scores trigger no expensive processing | M20, M21 | 60 / 61 test |
| AC-10 | Promotion, demotion and retention match the rules | B5, B7, M28 | Fake-clock timelines |
| AC-11 | Ambiguous people never auto-merged | B6, M24 | Identity fixtures; "Not sure" test |
| AC-12 | Conflicts preserved with current or outdated state | B6 | Supersession tests |
| AC-13 | Delete removes exclusively derived data | M22, M26, B7 | Local purge; residue tests |
| AC-14 | Deleted content not re-ingested | M18, M26, B4, B7 | Tombstone tests |
| AC-15 | Three disconnect choices work | M27, B7 | Per-choice tests |
| AC-16 | Retries bounded, idempotent and visible | M10, M18, M25 | Backoff, kill-mid-flush and replay tests |
| AC-17 | Every memory traceable to authorized evidence | B2, B4, B5 | Evidence-link tests |

### A.2 Extension spec §23 evaluation areas

| Area | Evidence from |
|---|---|
| Privacy | Canary suite report |
| Measurement | M16–M17 replay reports |
| Scoring | M20 golden vectors |
| Deduplication | M18 + B2/B4 replay |
| Memory lifecycle | B5 timelines |
| Identity | B6 fixtures |
| Temporal evidence | B6 supersession |
| Deletion | B7 residue report; M26 tombstone test |
| Disconnect | M27 report |
| Reliability | M10 tests; M29 drills |
| Performance | M29 profiling |

A module is done only when its rows point to passing tests. Any change to a rule, field or test updates this appendix and `extension/ACCEPTANCE_CATALOGUE.md` in the same commit.

## Appendix B — Module ID mapping to v1

The module IDs are the same as in the v2 draft.

| Final | v1 | Final | v1 |
|---|---|---|---|
| M00 | EXT-M01 | M16, M17 | EXT-M10 |
| M01, M02 | EXT-M00 | M18 | EXT-M11 |
| M03 | EXT-T1 | M19, M20 | EXT-M12 |
| M04 | EXT-T2 | M21 | EXT-M13 |
| M05 | new (from EXT-M01/M02) | M22 | EXT-M14 |
| M06 | EXT-M02 | M23, M24, M25 | EXT-M16 |
| M07 | EXT-M03 | M26, M27, M28 | EXT-M17 |
| M08 | EXT-M04 | M29, M30 | EXT-M18 |
| M09 | EXT-M05 | B1, B2 | EXT-B1, EXT-B2 |
| M10 | EXT-M06 | B3 | new (from EXT-B1/B2/M15) |
| M11 | EXT-M09 | B4, B5, B6 | EXT-B3, EXT-B4, EXT-B5 |
| M12 | EXT-M07 | B7 | EXT-B6 + EXT-B7 |
| M13, M14 | EXT-M08 | | |
| M15 | EXT-M15 | | |
