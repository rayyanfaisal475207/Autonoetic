# Browser Extension — Acceptance Catalogue

This is the checklist that proves the extension meets its specification. It is the working copy of Appendix A of [`EXTENSION_IMPLEMENTATION_PLAN_FINAL.md`](EXTENSION_IMPLEMENTATION_PLAN_FINAL.md).

**Rules:**

- **Ticking a box:** tick an item only when the named tests exist **and** pass in CI, and add the test file or ID in the *Evidence* column.
- **Changes:** when a rule, contract field or test changes, update this file in the same commit.
- **Phase gates:** a phase gate (§12 of the plan) passes only when every row it touches is ticked.

**Shared contract fixtures:** [`mvp1/packages/contracts-py/fixtures/ext/`](../mvp1/packages/contracts-py/fixtures/ext/) (module M02).

- **Who uses them:**
  - the contract tests (`tests/test_ext_fixtures.py` in Python, `tests/unit/contract-fixtures.test.ts` in the extension);
  - the mock backend (M03);
  - later the real `/ext/v1` (B2).
- **Format:** each fixture states whether its payload is schema-valid and what the backend must answer.
- **Regenerate** from `mvp1/packages/contracts-py`:

```powershell
uv run python scripts/build_ext_fixtures.py
```

---

## 1. Invariants (blocking on every build)

| | ID | Invariant | Modules | Evidence |
|---|---|---|---|---|
| ☑ | INV-1 | Before consent, or while paused: zero events sent and zero activity stored | M08, M12 | Fresh install ✔ (`smoke.spec.ts`); signed in but not enabled ✔ (`onboarding.spec.ts`); M30 canary suite with sending on: before consent and after "Not now", no request bodies and no activity rows; paused, nothing recorded or sent for the paused period (`tests/e2e/canary.spec.ts`) ✔ |
| ☑ | INV-2 | A private page produces zero stored or sent data: no URL, title or hash | M12 | Gate stops private pages before any next stage (`src/privacy/privacy.test.ts`) ✔; E2E: bank, mail, localhost and login pages leave no canary in requests, IndexedDB or chrome.storage, and no URL in counts (`tests/e2e/privacy.spec.ts`) ✔; contract: no `private` wire level ✔; M16: private pages create no activity record and leave no private canary in IndexedDB or chrome.storage (`tests/e2e/sessions.spec.ts`) ✔; M18: with real events sent to the mock, nothing of the bank, mail or login pages is in any request or in IndexedDB (`tests/e2e/events.spec.ts`) ✔ |
| ☑ | INV-3 | A metadata-only page never sends readable text | M12, M21 | Fixtures `metadata-with-readable-text`, `content-metadata-only-level` ✔; M21: metadata-only pages never reach the injector (`src/extract/extract.test.ts`) ✔; E2E with page access granted: a metadata-only page is not injected and queues no content (`tests/e2e/extraction.spec.ts`) ✔ |
| ☑ | INV-4 | Text is sent only with full processing **and** (score ≥ 61 or Save) | M20, M21 | Score gate 60 → no, 61 → yes (`score.test.ts`) ✔; eligibility needs enabled, `full` with host access, a normal page, no tombstone, not ignored, score above the medium band or Save (`extract.test.ts`) ✔; content waits until its metadata event is accepted (`transport.test.ts`) ✔; E2E: an important full page is extracted once and its content follows its metadata event (`extraction.spec.ts`) ✔ |
| ☑ | INV-5 | No password, form value, cookie, token, credential or keystroke is ever read | M01, M21 | Contract forbidden-field test ✔; the extractor reads a sanitized clone without form fields, contenteditable or hidden content (`src/extract/sanitize.ts`); E2E: on `login.html` neither the input, password, textarea and contenteditable values nor text typed by the user reach the extracted text or IndexedDB (`extraction.spec.ts`) ✔ |
| ☑ | INV-6 | Backend or relevance signals never loosen a privacy decision | M12, M15 | Engine takes no relevance or backend input; property tests: private or metadata-only rules never loosen, full rules change only default decisions (`src/core/privacy/engine.test.ts`) ✔; remote rules tighten automatically and anything looser (including removing a stricter rule) waits for the user (`src/sync/sync.test.ts`, `tests/e2e/sync.spec.ts`) ✔ |
| ☐ | INV-7 | Retries never create duplicate visits, content or memories | M10, M18, B2 | Fixture `duplicate-batch` (mock ✔ M03); content-derived idempotency key reused on retry, and an answer lost after the backend kept the batch stores each event once (`src/transport/transport.test.ts`) ✔; M18: session events keep one UUIDv7 from local commit; payloads freeze once on the wire, so a retry (also after a 503) sends the same IDs and bytes under the same key, and a replay is all `duplicate` (`src/measure/events.test.ts`) ✔; E2E: worker stopped mid-flush retries with the same key and body, two events stored once (`tests/e2e/events.spec.ts`) ✔; still to add: real backend (B2) |
| ☐ | INV-8 | The extension talks only to `/ext/v1` and never depends on Neo4j | M00, B2 | Manifest host check ✔ (M00); Neo4j-disabled ingestion (B2) |

A ✔ inside the Evidence column marks a part that is already proven. The row's box stays empty until every part is proven.

## 2. Extension spec §24 acceptance criteria

| | ID | Criterion | Modules | Evidence |
|---|---|---|---|---|
| ☑ | AC-01 | Collection is disabled until the user enables it after consent | M08 | State machine ✔; onboarding E2E ✔; zero events and no activity while browsing before Enable, with observation and sending active (`tests/e2e/canary.spec.ts`) ✔ |
| ☑ | AC-02 | No pre-installation history is imported | M00, M08, M09 | No `history` permission ✔; consent epoch at every Enable ✔; every event carries the epoch and sessions from before it are never sent (`events.test.ts`); re-enabling after a disconnect sends only new activity (`disconnect.spec.ts`) ✔ |
| ☑ | AC-03 | Pause and Private produce no collection or transmission | M12, M10 | Pause beats every rule ✔; private pages leave no trace ✔; paused-period canary run with transport active (`tests/e2e/canary.spec.ts`) ✔ |
| ☑ | AC-04 | Metadata-only never sends readable page content | M12, M21 | The injector is never called for metadata-only pages (`extract.test.ts`, `extraction.spec.ts`) ✔; canary suite ✔ |
| ☐ | AC-05 | Full processing is limited to authorized pages and approved fields | M21, B2 | M21: eligibility tests, host access per origin, login canary (`extract.test.ts`, `extraction.spec.ts`) ✔; still to add: fixture `metadata-with-readable-text` → 422 against the real backend (B2) |
| ☑ | AC-06 | One counted visit per URL per 30-minute session unless new information | M16 | Replay and property tests (`src/core/sessions/visit-session.test.ts`) ✔; tracker: refreshes, concurrent events for one load, revisit after 31 min, title change, worker restart (`src/measure/sessions.test.ts`) ✔; E2E: five reloads give one record with one visit (`tests/e2e/sessions.spec.ts`) ✔ |
| ☑ | AC-07 | Refreshes, idle tabs and background tabs do not inflate engagement | M17 | Replay and property tests: 45 min → 1,800 s, 1 h background → 0 s, 10 min idle excluded including the detection minute, lock, focus loss, pause, stale-worker rule (`src/core/engagement/intervals.test.ts`) ✔; pipeline: navigation, private pages, pages made private while read, worker restart (`src/measure/engagement.test.ts`) ✔; E2E: active tab only, idle excluded, killed worker keeps its interval (`tests/e2e/engagement.spec.ts`) ✔; contract cap 1800 s ✔ |
| ☑ | AC-08 | Scores are reproducible from stored components and weights | M20 | 50 golden vectors from an independent Python Decimal oracle, plus V and E vectors (`tests/golden/scores.json`, `score.test.ts`) ✔; property: the score recomputes exactly from the stored integer components, 0 ≤ score ≤ 100, monotonic ✔; E2E: real events carry the components and the config's `weights_version` (`tests/e2e/events.spec.ts`) ✔ |
| ☑ | AC-09 | Low-scoring activity does not trigger expensive processing | M20, M21 | Score 60 / 61 and band boundaries (`score.test.ts`) ✔; the extractor is never called below the medium band (`extract.test.ts`) ✔ |
| ☐ | AC-10 | Promotion, demotion and retention match the approved rules | B5, B7, M28 | M28: local retention removes exactly the expired rows at each boundary (activity 30 days after last seen, diagnostics 7 days, queued content 24 h, queued metadata 30 days, tombstones 2 years), daily and at every start, counts only (`src/retention/retention.test.ts`, `tests/e2e/retention.spec.ts`) ✔; still to add: promotion and demotion on the backend (B5, B7) |
| ☐ | AC-11 | Ambiguous people are never automatically merged | B6, M24 | Contract review band 50–90% ✔; M24: the People tab shows each candidate with its source and context, and only "Same person" can merge; "Not sure" merges nobody and is not asked again, one decision per review (`src/review/remote.test.ts`, `tests/e2e/review.spec.ts`) ✔; still to add: the backend's matching (B6) |
| ☐ | AC-12 | Conflicting evidence is preserved with current or outdated state | B6 | Supersession tests |
| ☐ | AC-13 | Delete removes exclusively derived data and active suggestions | M22, M26, B7 | M22: item Delete removes the page's records and queued items at once, unlinks its tabs, tombstones it so it is never collected again, and sends a deletion request (`src/feedback/feedback.test.ts`, `tests/e2e/feedback.spec.ts`) ✔; M26: site (with subdomains), period and everything scopes leave no local rows, withdraw queued items, keep pending deletion requests, and are followed to completed or partially_failed with a safe retry (`src/deletion/deletion.test.ts`, `tests/e2e/deletion.spec.ts`) ✔; still to add: backend residue tests (B7) |
| ☐ | AC-14 | Deleted content is not automatically re-ingested | M18, M26, B4, B7 | Fixture `content-tombstoned`; M18: a tombstoned `url_id` or `content_version_id` blocks events, a `tombstoned` reply (batch result or 409) adds a tombstone, unchanged content is never re-sent (`src/measure/events.test.ts`, `src/core/identity/identity.test.ts`, `transport.test.ts`) ✔; M26: every scope tombstones the deleted pages and their content versions; a deleted page visited again is neither collected nor extracted (`deletion.test.ts`, `deletion.spec.ts`) ✔; still to add: backend (B4, B7) |
| ☐ | AC-15 | The three disconnect choices work exactly as described | M27, B7 | Contract choice → policy mapping ✔; M27: each choice explained before confirming; this browser stops at once (kept / excluded / deleted locally, unsent events withdrawn, the user's deletions still sent), the account receives the choice (mock policy usable / excluded / delete_requested), then the token is revoked; offline it finishes when the account is reachable; re-enabling imports nothing; the account's disconnect command runs the same flow (`src/deletion/disconnect.test.ts`, `tests/e2e/disconnect.spec.ts`) ✔; still to add: the backend's handling (B7) |
| ☑ | AC-16 | Retries are bounded, idempotent and visible | M10, M18, M25 | Backoff 30 s → 60 min with full jitter and a Retry-After floor, failed after 5 attempts, failures counted by code (`transport.test.ts`) ✔; kill-mid-flush E2E (`tests/e2e/events.spec.ts`) ✔; M25: every mock fault (unavailable, server_error, rate_limited, validation, payload_too_large, tombstoned, contract_unsupported, device_revoked, consent_withdrawn) shows its own message and safe action, an expired token refreshes silently, the popup shows the most severe as one banner, the Status tab lists all with the backend's counts, Retry now clears the failure, and no fault changes the privacy rules (`src/status/status.test.ts`, `tests/e2e/status.spec.ts`) ✔ |
| ☐ | AC-17 | Every stored memory is traceable to authorized evidence | B2, B4, B5 | Evidence-link tests; contract: memory needs evidence ✔ |

## 3. Extension spec §23 evaluation areas

| | Area | Evidence produced by |
|---|---|---|
| ☑ | Privacy | Canary suite report (plan §10.3): every row of the canary table passes with sending on (`tests/e2e/canary.spec.ts`, with `privacy.spec.ts`, `events.spec.ts`, `extraction.spec.ts`) ✔ |
| ☑ | Measurement | M16–M17 replay reports: deterministic FakeClock replay scripts for sessions and engagement (`visit-session.test.ts`, `intervals.test.ts`) ✔ |
| ☑ | Scoring | M20 golden vectors: 50 score vectors from an independent Decimal oracle plus V and E vectors (`tests/golden/scores.json`) ✔ |
| ☐ | Deduplication | M18 + B2/B4 replay: M18 replay is all `duplicate` and the kill-mid-flush E2E stores each event once ✔; B2/B4 to come |
| ☐ | Memory lifecycle | B5 timelines |
| ☐ | Identity | B6 fixtures |
| ☐ | Temporal evidence | B6 supersession |
| ☐ | Deletion | B7 residue report; M26 tombstone test ✔ (`deletion.spec.ts`) |
| ☑ | Disconnect | M27 report: three choices, offline completion, re-enable and the command path (`tests/e2e/disconnect.spec.ts`) ✔ |
| ☑ | Reliability | M10 tests; M29 drills: offline, repeated worker kills, revoked device, a long run of 500s, a rule tightened with 200 queued, contract mismatch — all pass (`tests/perf/drills.spec.ts`, `extension/evidence/reliability.md`) ✔ |
| ☑ | Performance | M29 profiling: worker heap 3.1 MB, popup 99 ms p95, extraction 11 ms p95 (huge page 14.6 ms), 1 batch per minute, 9.5 MB after 30 heavy days, 0 long tasks — all targets met (`tests/perf/perf.spec.ts`, `extension/evidence/performance.md`) ✔ |

## 4. Canary privacy suite scenarios (M04 onward; blocking)

Each test page carries a unique canary string. The suite inspects everything the mock backend received (`/_inspect`) and everything in IndexedDB.

| | Scenario | Must hold |
|---|---|---|
| ☑ | Before consent / signed in but not enabled | No request bodies; no activity rows. ✔ (`tests/e2e/canary.spec.ts`) |
| ☑ | Paused | Same, for the paused period ✔ (`tests/e2e/canary.spec.ts`) |
| ☑ | Private site or page; starter categories (`bank.test`, `mail.test`, `login.html`, `localhost`) | The canary never appears ✔ (`tests/e2e/canary.spec.ts`) |
| ☑ | Metadata-only | Body canary never appears; title canary only in metadata events ✔ (`tests/e2e/canary.spec.ts`) |
| ☑ | Full, score < 61 | Body canary never appears ✔ (`tests/e2e/canary.spec.ts`) |
| ☑ | Full, score ≥ 61 | Body canary only in `POST /content` ✔ (`tests/e2e/canary.spec.ts`) |
| ☑ | `?token=CANARY` | Never appears ✔ (`tests/e2e/canary.spec.ts`) |
| ☑ | Login form | No input value appears, including text typed by the user, with full processing and a high score ✔ (`tests/e2e/canary.spec.ts`) |
| ☑ | Incognito | Nothing observed: `incognito: not_allowed` (`check:manifest`); the extension cannot open or see incognito windows, and no web page was decided (`tests/e2e/canary.spec.ts`); the observer drops incognito tabs (`observer.test.ts`) ✔ |

## 5. Contract fixtures (M02) — backend expectations

The mock backend (M03) must give exactly these answers, and so must the real backend (B2–B7). The *Mock* and *Real* columns are ticked when each backend passes the fixture. Mock: all pass in `mvp1/tools/mock-ext-backend/tests/test_fixtures.py` (M03).

| Fixture | Endpoint | Schema | Expected answer | Mock | Real |
|---|---|---|---|---|---|
| `metadata-only-visit` | events:batch | valid | 200, event accepted | ☑ | ☐ |
| `full-processing-visit` | events:batch | valid | 200, event accepted | ☑ | ☐ |
| `private-level-event` | events:batch | invalid | 422 `validation_failed` | ☑ | ☐ |
| `metadata-with-readable-text` | events:batch | invalid | 422 `privacy_violation` + audit | ☑ | ☐ |
| `metadata-only-with-content-id` | events:batch | invalid (cross-field) | 422 `privacy_violation` + audit | ☑ | ☐ |
| `forbidden-password-field` | events:batch | invalid | 422 `validation_failed` | ☑ | ☐ |
| `stale-consent-epoch` | events:batch | valid | 200, event rejected `consent_epoch_stale` | ☑ | ☐ |
| `revoked-device` | events:batch | valid | 403 `device_revoked` | ☑ | ☐ |
| `withdrawn-consent` | events:batch | valid | 403 `consent_withdrawn` | ☑ | ☐ |
| `duplicate-batch` | events:batch | valid | 200 accepted, then duplicate on replay | ☑ | ☐ |
| `batch-too-large` | events:batch | invalid | 422 `validation_failed` | ☑ | ☐ |
| `content-for-accepted-visit` | content | valid | 202 | ☑ | ☐ |
| `content-without-metadata` | content | valid | 409 `metadata_missing` | ☑ | ☐ |
| `content-tombstoned` | content | valid | 409 `tombstoned` | ☑ | ☐ |
| `content-oversized` | content | invalid | 413 `payload_too_large` | ☑ | ☐ |
| `content-hash-mismatch` | content | invalid (cross-field) | 422 `validation_failed` | ☑ | ☐ |
| `content-metadata-only-level` | content | invalid | 422 `privacy_violation` + audit | ☑ | ☐ |
| `feedback-save` | feedback | valid | 200, applied once on replay | ☑ | ☐ |
| `feedback-without-target` | feedback | invalid (cross-field) | 422 `validation_failed` | ☑ | ☐ |
| `disconnect-stop-collection` | disconnect | valid | 200, policy `usable` | ☑ | ☐ |
| `disconnect-stop-and-exclude` | disconnect | valid | 200, policy `excluded` | ☑ | ☐ |
| `disconnect-stop-and-delete` | disconnect | valid | 200, policy `delete_requested` | ☑ | ☐ |
| `deletion-item` / `-site` / `-period` / `-all` | deletions | valid | 202, deletion tracked | ☑ | ☐ |
| `deletion-site-with-url` | deletions | invalid (cross-field) | 422 `validation_failed` | ☑ | ☐ |
| `token-unsupported-contract` | oauth/token | valid | 409 `contract_unsupported` | ☑ | ☐ |
| `token-password-grant` | oauth/token | invalid | 422 `validation_failed` | ☑ | ☐ |

## 6. Phase gates

| | Phase | Gate (extension spec §25) | Modules |
|---|---|---|---|
| ☑ | 0 Contract and test fixtures | Private, metadata and full-processing scenarios can be replayed before browser integration | M00–M04: 29 fixtures replay with their declared answers in Pydantic, AJV and the mock; the E2E harness runs in Chromium |
| ☑ | 1 Basic extension | Activity begins only after consent; no history imported | M05–M10: the observer drops every event before Enable (`observer.spec.ts`), Enable sets the consent epoch (`onboarding.spec.ts`), no `history` permission (`check:manifest`), and nothing is contacted before sign-in (`auth.spec.ts`). M18: every event carries the consent epoch, and sessions from before it are never sent (`src/measure/events.test.ts`) ✔ |
| ☑ | 2 Privacy controls | Private and paused transmit nothing; metadata-only transmits no content | M11–M15: private pages and pause stop at the local gate with no trace (`privacy.spec.ts`, `observer.test.ts`); content can only exist for privacy `full` (contract, queue and transport purge); remote rules can never loosen privacy (`sync.spec.ts`). The canary suite is re-run with real events and extraction in M18 and M21 |
| ☑ | 3 Measurement and dedupe | Recorded signals match deterministic fixtures | M16–M18: FakeClock replay of sessions and engagement, one event per session with a stable UUIDv7, retries and replays deduplicated, kill-mid-flush E2E (`visit-session.test.ts`, `intervals.test.ts`, `events.test.ts`, `events.spec.ts`) |
| ☑ | 4 Importance scoring | Scores reproduce exactly; low-value pages avoid deep processing | M19–M20. M19: golden relevance vectors worked out by hand (`tests/golden/relevance.json`), empty context gives G = P = I = 0, private and paused pages are never scored, text only for `full` pages (`relevance.test.ts`, `scoring.test.ts`) ✔; scoring context fetched after sign-in, revalidated with a 304, removed on sign-out (`tests/e2e/scoring.spec.ts`) ✔; M20: exact score from integer components with one half-up rounding rule, empty context capped at 35, bands from config, only scores above the medium band (or Save) may reach extraction, plain-words explanation (`score.test.ts`, `importance.test.ts`) ✔ |
| ☑ | 5 Selective processing | Only authorized important content reaches the pipeline | M21–M22 (+B4). M21: eligibility, sanitized Readability extraction, 100 KB cap, unchanged and tombstoned content not re-sent, content after metadata (`extract.test.ts`, `extraction.spec.ts`) ✔; M22: Save (F = 100, asks for page access first on default metadata-only pages, never overrides private or the user's metadata rule), Ignore (suppressed: never processed or promoted, unsent items withdrawn), Delete (instant, tombstoned); each once, a double click is one event (`feedback.test.ts`, `feedback.spec.ts`) ✔; backend side: B4 |
| ☐ | 6–7 Memory, identity, evidence | Lifecycle tests pass; memories inspectable; no unsafe merges | M23–M25 (+B5, B6). M23: the Activity tab lists every collected item with time, site, privacy level and rule, score with components and reasons, processing state, feedback and the account's view; private pages never appear; filter by site and date, paginate, delete from the list; works offline (`src/review/activity.test.ts`, `tests/e2e/activity.spec.ts`) ✔; M25: failures and status ✔; M24: Memory tab with tier, confidence, correction state and evidence, Save / Correct / Ignore / Delete each applied once; People tab; web app links when the backend does not serve the reviews (`remote.test.ts`, `review.spec.ts`) ✔; lifecycle and matching on the backend: B5, B6 |
| ☑ | 8 Deletion and disconnect | Deletion and permission tests prove the required outcomes | M26–M28 (+B7). M28: local retention ✔; M26: scoped deletion with status ✔; M27: the three disconnect choices and re-enable ✔; backend side: B7 |
| ☐ | 9 Hardening and release | Acceptance suite passes; team approves controlled use | M29–M30. M29: security checklist (no open high-severity finding; backend item open for B1–B7), dependency audit clean, licences permissive, performance targets met, reliability drills pass, Chrome facts re-checked (`extension/evidence/`) ✔; M30: version 1.0.0, changelog, store listing and privacy practices, release zip installs cleanly in a new profile (`scripts/check-zip-install.mjs`, `extension/evidence/release-v1.0.0.md`) ✔; still open: team approval and the store submission (owner: team), backend rows B1–B7 |
