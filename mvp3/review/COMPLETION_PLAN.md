# MVP 1–3 completion plan (SRS v1.4 gaps)

Approved by Rayyan on 2027-01-01. Inputs: `SRS-GAPS.md` and `findings-A.md` … `findings-D.md` in this folder.

**Scope.** All 52 unapproved gaps are built or recorded before MVP 4.

**Rules for every package:**
- General solutions only: no per-document or per-case rules.
- Synthetic data only (ADR 004).
- VAL is held out. It is scored once, at the end, scores only.
- TEST stays locked.
- Commits are authored by rayyanfaisal475207 with no AI attribution.
- The browser-extension branch is never touched.

## Decisions (2027-01-01)

| Item | Decision |
|---|---|
| Scope | All 52 gaps |
| REQ-4.3-10 chunking | Keep 300 / max 450, no overlap. Approved deviation; the SRS row is edited in place |
| REQ-4.17-04, -07 feedback | Build pending → 5 retries → dead letter; rejected-with-reason; security audit on a cross-user 404 |
| REQ-4.21-01, REQ-4.2-14 | Source-scope deletion for all six connectors, plus Calendar Stop and Delete, now |
| REQ-4.8-01, REQ-4.20-25 | Deferred to the extension workstream (MVP 4 integration) |
| REQ-4.7-01, -02 | Deterministic URL, course-code and duration extractors; typed preference schema |
| Pipeline default | v1 becomes the default at M3-26 readiness, with v0 kept as a rollback setting |
| REQ-4.17-02 | Add ignore, save and the action outcomes (acted, completed, not completed) now |
| Embedding switch (REQ-4.3-13) | One active-version pointer per deployment (chosen default) |
| Source filter (REQ-4.9-02) | Lives in the query plan; the chat UI can set it (chosen default) |

## Packages

Each package is one PR with its own migration number, so packages never collide. A package's PR lists the SRS rows it closes and the tests that prove them.

### R1: Model gateway resilience (L), migration none
- **REQ-4.22-02:** the gateway reads its routes from `config/models/registry.yaml`, validated at start.
- **REQ-4.22-04:** one retry for a recoverable failure, as a gateway rule for every adapter, plus a per-route circuit breaker (open, half-open, closed).
- **REQ-4.22-06:** a champion → fallback (R0/R1 tasks only) → template → abstention chain. Each step is recorded on the trace.
- **REQ-4.22-05:** a `model` component in `/health`, and a degraded banner in the web shell.
- **REQ-4.22-14:** prompts move to versioned files. Their hash is stored at deployment, and CI fails when the wording changes without a version bump.
- **REQ-4.22-07:** a test that secrets never reach prompts (TC-4.22-03).
- **Also:** the registry gains `licence`, `licence_reviewed`, `retention` and `training_use` per model, with a check (SEC-16, OTH-15).
- **Proof:**
  - the eval stub-model replays stay equal;
  - a fault-injection test covers every chain step.

### R2: Feedback pipeline (M), migration 0058
- **REQ-4.17-07:** the `handler_status` values become pending, applied, rejected and dead. A worker applies handlers outside the event's transaction, with 5 retries and backoff, then dead letter. Metrics and an alert cover the dead-letter count.
- **REQ-4.17-04:** invalid feedback is stored as rejected with a reason code. A cross-user target answers 404 and writes a security audit event.
- **REQ-4.17-02:** adds the `ignore`, `save`, `acted`, `completed` and `not_completed` types. The contracts and OpenAPI are regenerated, and the CHANGELOG-API has an entry.
- **Proof:** E22 and E23 stay at 1.0 on DEV, plus unit tests for each status move.

### R3: Connectors and deletion (L), migration 0059
- **REQ-4.21-01:** source-scope deletion, "delete this source's data", for all six connectors, through the existing deletion process. Users get a retry control for failed deletions.
- **REQ-4.2-14:** Calendar Stop and Delete, on the other five connectors' path.
- **REQ-4.2-09:** source permission (connected, not excluded, consent held) is rechecked before every retry.
- **REQ-4.2-08:** sync progress counts on the connection status.
- **REQ-4.2-12:** a count of items that couldn't be processed, shown on the card, with retry and discard through the API. This replaces the runbook SQL.
- **REQ-4.2-16:** a feed warning 24 hours before the Testing-mode expiry.
- **REQ-4.2-17:** a test that no failure widens scopes, eligibility or the source set (TC-4.2-06).
- **PERF-10:** a recorded deletion-to-unusable latency and cleanup lag.
- **Proof:**
  - the connector contract suite passes for all six;
  - the E12 residue count is 0 after source-scope deletion;
  - isolation passes.

### R4: Accounts, documents and audit (M), migration 0060
- **REQ-4.1-02:** a common-password list, checked on the server. The form text becomes true.
- **REQ-4.1-01:** the server picks the current consent text and version itself, and validates the time zone at registration.
- **REQ-4.1-10:** the consent-withdrawn screen links to the deletion controls.
- **SEC-11:** `GET /audit-events` returns the user's own user-visible actions, listed on the Account screen.
- **REQ-4.3-12:** a document becomes searchable only after all its chunks are embedded.
- **REQ-4.3-13:** a per-deployment active embedding version, switched only when the re-embed has finished.
- **REQ-4.4-07:** a test pinning description authority from the authority map.
- **PERF-06:** a recorded processing-time test on a 100-page synthetic document.
- **Proof:**
  - the E01 and E06 DEV numbers stay equal;
  - isolation passes for the new route.

### R5: Retrieval, answers and memory (L), migration 0061
- **REQ-4.9-03:** goals and commitments become chat candidates in the structured retriever.
- **REQ-4.9-06, -07:** the evidence package gets required slots (filled or missing), a partial status and one targeted re-query. An abstention names the missing slots.
- **REQ-4.9-02:** the query plan gets a source filter and a purpose.
- **REQ-4.9-09:** deterministic checks for email addresses and proper nouns in claims.
- **REQ-4.11-01:** the memory list shows every memory type, with source and period filters.
- **REQ-4.11-03:** a correction can set a valid time.
- **REQ-4.7-03:** extraction failure or partial status appears on the documents screen.
- **REQ-4.7-16:** plans get a re-evaluator on the dependents hook.
- **REQ-4.8-05:** identity-review questions count toward the insight budget.
- **Proof:** E03, E05 and E19 on DEV are not worse; the answer tests are extended.

### R6: Extraction and behaviour (M), migration 0062
- **REQ-4.7-01:** deterministic URL, course-code-pattern and duration extractors, merged with the model output as dates and emails already are.
- **REQ-4.7-02:** a typed preference proposal schema on the claim path.
- **REQ-4.14-02:** the 7 missing behaviour features, including planned-versus-actual, suggestion outcome rate and notification receptiveness. Each feature follows SAFE-05's neutral, time-bounded wording.
- **Proof:** E02 on DEV is not worse; behaviour tests cover each feature.

### R7: Records and checklists (S), lane A here
- Edit the SRS rows in place for the decided items: REQ-4.3-10 and the deferrals of REQ-4.8-01 and REQ-4.20-25. The decision records go to `mvp3/decisions/`.
- `datasets/LICENCES.md`, a dataset licence register, with a test against the world manifests (OTH-13).
- Staging checklist items:
  - PERF-05 delivery lag;
  - SEC-05 TLS 1.2+ and at-rest encryption;
  - SAFE-09 real-model E20;
  - the REQ-4.2-20 provider proofs.
- The QUAL-09 plain-language checklist review, in the readiness record.
- REQ-4.23-01: a note that the product ablation runs are MVP 5, as approved in WORK_PLAN M3-20.

## Order

**Wave 1:** R1, R2 and R3, each in its own session and worktree.
**Wave 2:** R4, R5 and R6, as wave 1 sessions finish. R7 runs here alongside both waves.
- R5 waits for R2 if both touch the suggestion budget files. R2 owns `feedback/`; R5 owns `suggestions/gates.py`.
- Each package lands by the usual route: merge onto main, CI green, commit policy, then fast-forward.

## After the packages: M3-26 release candidate

1. Every MVP 1, 2 and 3 suite on the release candidate. Pipeline defaults switch to v1.
2. The DEV evaluation, then **one** held-out run on VAL-01..04, scores only. It includes E17 and E14 with `--database` and the VAL-04 E19 re-score.
3. The readiness record in `mvp1/docs/evidence/`, listing what stays open:
   - E21 not met;
   - E04 at 0.837;
   - staging proofs;
   - the OTH-28 human audit.
4. Sign-off by Rayyan and Zarsham, then the MVP 3 tag.

## Human work (not code)

- **OTH-28:** the MVP 2/3 double-annotation audit, by Rayyan and Zarsham (`datasets/audit/GUIDE.md`).
- **Staging:** the staging checklist, run by Rayyan.
