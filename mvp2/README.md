# Autonoetic — MVP 2 Plan: Personal World Model and Primary Workflow

| Field | Value |
|---|---|
| Status | **Final plan v1.3** — 8 December 2026. Checked requirement by requirement against SRS v1.4 (all 63 MVP 2 requirements), Test Plan v1.1 (all 33 MVP 2 test cases), SDS v1.1 and the main plan's MVP 2 scope; see [§18 Change log](#18-change-log). MVP 2 work that needs no model starts before the `mvp1` tag ([§2.5](#25-early-start-what-begins-before-mvp-1-is-tagged)) |
| Scope authority | [`Autonoetic_Project_Specification.docx`](../Autonoetic_Project_Specification.docx) (final scope) |
| Requirements, design and tests | [`MD/Autonoetic_SRS_v1.4.docx`](../MD/Autonoetic_SRS_v1.4.docx) (requirement IDs `REQ-…`, `SEC-…`, `PERF-…`, `SAFE-…`, `QUAL-…`, `OTH-…`, `BR-…`), [`MD/Autonoetic_SDS_v1.1.docx`](../MD/Autonoetic_SDS_v1.1.docx) (component IDs C01–C36, API, ADRs, open issues OI-xx) and [`MD/18080_Autonoetic_Test_Plan_v1.1.docx`](../MD/18080_Autonoetic_Test_Plan_v1.1.docx) (test cases `TC-…`, MVP 2 suites in its §6.3). Where this plan and those documents differ, the documents win and this plan is corrected. |
| Schedule | Project weeks **W8–W12** (SDS Table 23); week numbers only, no calendar dates |
| Implementation authority | [`Autonoetic_Updated_Implementation_Plan.md`](../Autonoetic_Updated_Implementation_Plan.md) — *MVP 2*, *Appendix A* MVP 2 backlog, *Memory, Conflict and Identity Policies*, *Connector and Synchronization Architecture*, *Primary Evaluated Workflow* and *Evaluation Plan* |
| Builds on | [`mvp1/README.md`](../mvp1/README.md) (MVP 1 plan) and the [Grounded Memory Readiness record](../mvp1/docs/evidence/grounded-memory-readiness.md) (`mvp1-rc1`) |
| What this file adds | Builds the main plan's MVP 2 backlog out into step-by-step work: what MVP 1 must close first, decisions, team lanes, adjustments to the main plan, the dataset and gold-set build, model work, every module with its build list, tests and commits, Docker and environments, policies, documentation, acceptance evidence, risks and the status tracker. Where it changes the main plan, the change is listed in [§4 Adjustments](#4-adjustments-to-the-main-plan-for-mvp-2) for team approval. |
| Readiness milestone | **Primary Workflow Readiness** = Spec **Gate 4 (Mid-defense)** |

**Mid-defense.** Gate 4 stays at mid-defense (SDS review decision OI-03): MVP 2 must be complete by mid-defense, and the system shown there is MVP 1 + MVP 2.

**Contents:** [1 Goal](#1-goal-what-mvp-2-achieves) · [2 Starting point](#2-starting-point-and-what-must-be-in-place) · [3 Team lanes](#3-team-lanes-and-ownership) · [4 Adjustments](#4-adjustments-to-the-main-plan-for-mvp-2) · [5 Datasets](#5-dataset-plan-worlds-email-drive-and-gold-sets) · [6 Models](#6-model-plan) · [7 Architecture](#7-architecture-changes-in-mvp-2) · [8 Work breakdown](#8-work-breakdown-and-commit-plan-per-module) · [9 Order of work](#9-dependency-graph-and-order-of-work) · [10 Docker and environments](#10-docker-environments-and-ci) · [11 Policies](#11-engineering-security-and-privacy-policies) · [12 Acceptance](#12-mvp-2-acceptance-evidence) · [13 Git rules](#13-git-and-commit-rules) · [14 Documentation](#14-documentation-and-evidence-policy) · [15 Risks](#15-risks-fallbacks-and-cut-order) · [16 Status](#16-status-tracker) · [17 Layout](#17-where-the-code-and-documents-live) · [18 Change log](#18-change-log)

**Status labels used in this file:** **Final** = from the approved specification or main plan; **Proposed** = this plan's suggestion, needs team approval; **Open** = a decision nobody has made yet; **Provisional** = a number calibrated on development/validation data and frozen at MVP 5.

---

## 1. Goal: what MVP 2 achieves

**After MVP 2, a synthetic user can:**

- pick individual Google Drive files with the Google Picker (`drive.file`), and keep them in sync as they are edited, trashed or unshared;
- connect a **registered-test** Gmail account and choose labels; only messages carrying a selected label are read;
- upload emails (`.eml`) or documents as a fallback when Gmail isn't connected;
- see **people, projects and organizations merged across sources**: the "Ali Khan" in a calendar invite, an email header and a meeting note is one person when the evidence says so, two people when it doesn't, and the user is asked when it is unclear. Every merge can be undone;
- see **conflicts** between sources (the syllabus says 21 March, an email says 24 March) as a card that shows each version, its source, its authority and why one was chosen, and resolve it;
- see **commitments** found in emails and notes ("I'll send the draft by Friday"), confirm the owner and date, and see them in briefs;
- ask questions that combine Calendar, Drive, Gmail and uploads, with citations, and ask **Why** (evidence, selection reason, graph path) and **Why not** (the recorded runner-up) for an answer;
- mark citations relevant or not and explanations convincing or not, and see relevance feedback change later rankings for similar questions;
- press **"Prepare me"** on a meeting or project and get a **fully cited `MeetingBrief v1`**: purpose, participants, project state, what changed since the last meeting, open commitments, deadlines, documents to review, talking points, questions raised by conflicts or missing evidence, and an explicit list of sources the brief could not use;
- **sign in with Google** (OpenID Connect) as an alternative to email and password; signing in grants no connector scope (REQ-4.1-15, ADR 008);
- tag an uploaded document as **authoritative** so it wins conflicts with a recorded reason (REQ-4.3-17), and **undo a correction** within 10 minutes (REQ-4.7-17);
- view a **person** entity with its aliases and sources and delete it, with the deletion cascading to every store (REQ-4.8-12).

**Prerequisite: MVP 1 Phase 4.** MVP 1's close-out epics MC1–MC7 are done, including the rate limits, Origin/CSRF check and dependency/image/licence scans that SDS review decision OI-19 had placed in MVP 2 (built in MC1 and MC2) and the base prompt-injection suite of at least 40 cases (MC7). MC8 (records and sign-off) and the model runs are still open ([MVP 1 plan, Phase 4](../mvp1/README.md#phase-4--close-out-against-srs-v14-before-mvp-2-starts)). Under decision **D-17** (§2.2), MVP 2 epics that need neither a model nor an open MVP 1 item start now, in parallel with the close-out ([§2.5](#25-early-start-what-begins-before-mvp-1-is-tagged)). MVP 2 is **not signed** (MVP2 9) until MVP 1 is tagged `mvp1` and C1 is closed. Only the **model** work of the close-out moves into MVP 2 (C1 below).

**What this proves (Gate 4 / Primary Workflow Readiness evidence, main plan):**

- One complete cross-source workflow with current-state reasoning, evidence and explanations.
- Backend-owned identity resolution with a measured false-merge rate and reversible unmerge.
- The global conflict hierarchy works on real cross-source disagreements without silent overwrite.
- Neo4j is a **rebuildable projection** of PostgreSQL; ingestion and answers keep working when it is down.
- Permission counterfactuals (unselected label, unpicked file, disconnected source, other user) produce **zero** forbidden evidence use.
- Forgetting-aware, correction and supersession behaviour carries across sources.

**The MVP 2 demonstration** (main plan, MVP2 9): a synthetic professional has a project review tomorrow. The project plan in Drive moved a milestone from 10 Dec to 12 Dec (v1 → v2); an email thread contains "Sara will send the vendor quote by Thursday"; a meeting note from the last review gives a different budget figure than the signed SOW; two attendees are both called "Ali Khan". The user presses "Prepare me". The brief shows the changed milestone with before/after citations, the open commitment with its owner, a question about the budget conflict, the correct Ali Khan, and discloses that Gmail label "Vendors" is not selected. The user disconnects Gmail ("Stop and Exclude") and regenerates: email-derived items disappear and `missing_access` says why. Neo4j is stopped during the run and the brief still generates.

**What MVP 2 does not include** (Final, main plan):

- goals, milestones, plans, the Planning Agent and the secondary workflow (MVP 3);
- behaviour observation, the Need Detector/Timing Engine split, budgets and quiet hours (MVP 3); MVP 2 keeps MVP 1's Suggestion v0 for scheduled brief delivery (§4, A19);
- commitment **reminders** and the commitment-tracking workflow (MVP 3); MVP 2 extracts, confirms and shows commitments;
- Google Tasks, Contacts, GitHub and Jira (MVP 3–4);
- any external write, sending email or contacting a third party (MVP 4 actions; email sending is never in scope);
- OCR (MVP 4) — scans still return `ocr_not_enabled`;
- browser-extension **integration** (MVP 4; see §3.1 for what lane X does meanwhile);
- real personal data, including the team's own Gmail: **no dogfooding in MVP 2** unless D-08 and the real-data security gate are approved (§2.2).

---

## 2. Starting point and what must be in place

### 2.1 Where MVP 1 stands (end of W7)

MVP 1 is at **`mvp1-rc1`**: every epic is built and every safety invariant is zero ([readiness record](../mvp1/docs/evidence/grounded-memory-readiness.md)). The team decided to **sign MVP 1 with recorded deviations** (SDS review decision OI-09). The record run (2026-12-12) gives claim F1 0.771 on DEV and **0.588 on VAL-01** (target 0.75). The seven accepted deviations are: claim F1 on VAL-01, PERF-03, the forbidden claims VAL-01 c009/c024/c025 and DEV-02 c022, the unsupported rate in shown answers, and demonstration step 5 ([readiness record](../mvp1/docs/evidence/grounded-memory-readiness.md)). DEV-01 c022 was closed on 2026-12-10. Their fix plan is MVP 2 work (C1, module Z1 of [REMAINING_WORK_PLAN.md](REMAINING_WORK_PLAN.md)). The remaining open items are scheduled as epic **C1** (§8, Phase 0) and run alongside MVP 2's first epics. None of them blocks MVP 2 coding; items 1–3 block **signing** MVP 2.

**MVP 1 work approved into MVP 2** (SDS review decisions of 5 December 2026):

| Decision | What moves into MVP 2 | Requirement | Where it is built |
|---|---|---|---|
| OI-08 | Google Sign-In (OIDC), separate from connector authorization | REQ-4.1-15 (ADR 008) | **AU1** (new epic) |
| OI-09 | Fix plan for claim F1 0.586 and DEV-01 c022 | QUAL-05 | C1 items 1–2, M9 |
| OI-19 | Rate limiting; Origin/CSRF check; dependency, container-image and licence scan | SEC-08, SEC-07, SEC-14 | **Built earlier, in MVP 1 Phase 4** (MC1, MC2), because the SRS lists them as MVP 1 and they need no model |
| OI-07 | Embedder comparison `qwen3-embedding:0.6b` vs `bge-m3` at MVP 2 start; re-embed job if it changes | REQ-4.8-11, REQ-4.3-13 | C1 item 4, M10 |
| A5 (MVP 1) | Push channels for Calendar, Drive and Gmail | REQ-4.2-18, REQ-4.2-19, REQ-4.5-09 | MVP2 11 (conditional on a staging VM, TBD-1) |

**Open MVP 1 items.** Everything that needs no model is closed in MVP 1 Phase 4 (MC1–MC8) before MVP 2 starts. What remains for MVP 2 is the model work, carried as recorded deviations:

| # | Open MVP 1 item (model work, moved to MVP 2) | Why it matters for MVP 2 | Owner lane |
|---|---|---|---|
| 1 | Claim F1 against 0.75: re-measured on the audited gold `dev.3` (2026-12-12 record run): 0.771 on DEV, **0.588 on VAL-01** (accepted deviation) | MVP 2 relations (E05), commitments (F1 ≥ 0.7) and briefs are built on extracted claims; email is harder than documents (main-plan risk R6) | M |
| 2 | Forbidden claims: DEV-01 c022 closed (2026-12-10); DEV-02 c022 and VAL-01 c009/c024/c025 remain as accepted deviations, with the unsupported rate in shown answers and demonstration step 5 | Same failure class (plausible but unsupported value) would appear in briefs | M |
| 3 | Embedder not confirmed (`qwen3-embedding:0.6b` vs `bge-m3`); SDS OI-02 targets W8 | Re-embedding after MVP 2 data lands is more expensive; decide before DS4 is loaded | M |
| 4 | F8 hand-off: human double-scoring of model outputs, model licence review (OTH-15), exact model revisions in the registry | Model choices for MVP 2 must rest on a signed selection record | M |
| 5 | Real-model run of the injection suite (MC7 runs it with scripted models) | Email adds the most hostile input; SAFE-07 must hold with the real model | M |

**What MVP 1 already gives MVP 2** (reused, not rebuilt): accounts, consent, sources and the `PolicyEnforcer`; RLS and the isolation suite; the transactional outbox, relay and Celery workers; upload, parse, chunk and Chroma projection; extraction with evidence spans; `facts`/`fact_versions` with the four memory dimensions and the MVP 1 conflict subset (`memory/world_state.py`); `retrieval_eligible`; the deletion coordinator; the connector SDK (OAuth PKCE, encrypted tokens, retries, dead letters, status); the Calendar connector; structured/keyword/semantic/recency retrieval with RRF; grounding and abstention; typed feedback **capture**; Suggestion v0 with `meeting_prep_due`; the evaluation harness (A, B, B′, C), demo mode and evaluation view; the mock Calendar provider and the world generator.

### 2.2 Decisions (MVP 2 decision record, draft)

| ID | Item | Needed for | Status | Recommendation |
|---|---|---|---|---|
| D-07 | Fixed three-agent LangGraph harness vs deterministic-first typed pipeline | How MVP2 6 and MVP2 8 are wired | **Decided** ([ADR 005](../mvp1/docs/adr/005-agents-only-where-a-workflow-needs-them.md)) | Typed pipelines by default. An agent (at most three roles, LangGraph with a PostgreSQL checkpointer) is added only where a workflow needs stateful branching, approvals or resumption (REQ-4.22-08). The brief (C18) is a typed pipeline; MVP 2 builds the agent run limits, allow-lists and checkpoints (REQ-4.22-08 to -12) in MVP2 8 so later agents reuse them. |
| D-08 | Real-data dogfooding | Not needed for MVP 2 | Leave open | All MVP 2 evidence stays synthetic. Gmail/Drive staging proofs use team-created synthetic Google accounts only. |
| D-10 | Gmail scope and route | MVP2 5 | Open | `gmail.readonly` is the narrowest scope that returns message bodies for selected labels; record it as **restricted** in the checklist. Route: External **Testing** with registered synthetic accounts (main plan, recorded decision); an Internal university Workspace app if the university allows it. |
| D-11 | Drive scope | MVP2 4 | Proposed | `drive.file` + Google Picker only (main plan). No folder sync. |
| D-12 | Email fallback upload format (A17) | MVP2 5, DS4 | Proposed | Accept `.eml` (RFC 5322; text/plain and text/html parts only; attachments ignored). |
| D-13 | Staging VM, domain and push channels (A14) | MVP2 11 | Open (SRS TBD-1) | One small VM + domain + Caddy for staging (SDS review decision OI-10 confirms laptop GPU for dev/demo plus a small staging VM). The SRS rates push and webhooks **High** for MVP 2 (REQ-4.2-18/19, REQ-4.5-09) **on condition** that the staging VM exists; without it connectors poll and the requirement is reported as not applicable. |
| D-14 | Generation model for briefs (A23) | MVP2 8 | Partly decided | SDS review decision OI-05: **Qwen3.5-4B champion, Qwen3.5-9B fallback**; hosted APIs on synthetic data only (ADR 004). M13 checks whether briefs need the 9B fallback; the final choice is SDS OI-02. **Decided 2026-12-14 (Zarsham Waleed and Muhammad Rayyan Faisal):** the hosted reference model is skipped for now; it is optional in Z7, on synthetic data only (ADR 004). |
| D-15 | Optional early extension integration B1 + B2 (A24) | Lane X only | Open | Allowed only if it doesn't take P-lane capacity; never on MVP 2's critical path. |
| D-16 | Identity policy v1 parameters (score weights, per-source bands) | MVP2 1 | Proposed | Use the main plan's provisional weights and bands as v1; calibrate on VAL worlds in MVP2 9; freeze at MVP 5. |
| E-06 | Locked-test custodian | DS4 (more worlds generated) | **Decided** (SRS v1.4 OTH-26, BR-06; SDS OI-09 closed) | The **supervisor** holds the locked TEST set and its key. The supervisor receives TEST-01..03's Gmail/Drive parts; hashes go in `dataset_versions`. *2026-12-14: the repository's tools refuse locked-test worlds at every step (the world contract, `build`, `build-google`), kept with no override, and `dataset_versions` can't hold a `locked_test` row; the build method and the hash record are open for the supervisor ([datasets README](../mvp1/datasets/README.md#locked-test-test-01-to-test-03)). *Later on 2026-12-14 (Zarsham Waleed), replacing "no override": the custodian builds TEST-01..03 with a separate `custodian-build` command (locked worlds only, `--custodian`, refused inside any repository, DVC store or Drive folder, counts and hashes only on screen, optional 7-Zip AES-256 archive); every other command still refuses them; the hashes stay in the supervisor's register, `dataset_versions` unchanged.* ***Done 2026-12-14:** TEST-01..03 generated by the team under the supervisor's delegation (model-host PC, Claude Code, the procedure fixed beforehand), no world content viewed by the team; four AES-256 archives, the password given to the supervisor and no written copy kept by the team, the archives on the model-host PC until handed to her; hashes emailed to her and recorded in the [datasets README](../mvp1/datasets/README.md#locked-test-test-01-to-test-03).* |
| OI-11 | Review rule for sensitive code paths with two team members (SDS open issue) | Every PR touching migrations, contracts, auth, policy, deletion, identity | Open, target before W8 | Proposed in §3: the other member reviews, and the supervisor is asked for a second look on migrations and identity merge/unmerge before Gate 4. |
| A13–A27 | §4 adjustments | Schema and epic scope | Proposed | Approve before MVP2 1 and F11. |
| D-17 | Start MVP 2 before the `mvp1` tag | Every MVP 2 epic in §2.5 | **Decided** 2026-12-08 (zarshamwaleed), for rayyanfaisal475207 to confirm | Work that needs no model and no open MVP 1 item starts now (§2.5). Model work, DS4 loading and the MVP 2 sign-off wait for MVP 1's model runs and the `mvp1` tag. Nothing in MVP 2 changes MVP 1's recorded numbers. |
| D-18 | Owners of the remaining MVP 2 work | Every open epic | **Decided** 2026-12-12 (zarshamwaleed); confirmed 2026-12-13 (rayyanfaisal475207) with the revision in REMAINING_WORK_PLAN.md | Work that depends on MVP 1 (the real model and its host, the MVP 1 dataset release, the synthetic Google test accounts, MVP 1's deviations or the `mvp1` tag) goes to Zarsham; work that can be built and tested now with the mocks and scripted models goes to Rayyan. The model lane (M9–M14 and the real-model measurements) moves to Zarsham. Modules, handoffs and order: [REMAINING_WORK_PLAN.md](REMAINING_WORK_PLAN.md). **2026-12-13 (zarshamwaleed):** Qwen3.5-9B comparison moved to the end of MVP 2 (Z7), decided 2026-12-13 by Zarsham Waleed: 8 GB VRAM on the model host. Every Qwen3.5-9B comparison (claim recall M9, briefs M13) runs once in Z7, after the other MVP 2 modules and before MVP2 9 is signed, on DEV then VAL once, with VRAM and latency; the 8 GB GPU can't keep the 9B loaded next to the embedder. Claim F1 on VAL-01 stays an accepted deviation until then. |
| D-19 | Branches and merging for the remaining work | Every open module | **Decided** 2026-12-13 (both) | Each member builds, tests and reviews on their own branch; both members' work is merged to `main` together when both have completed it, with a merge commit so authors are kept. Handoff contracts (module R0) are merged to `main` first so the other member can build on them. Replaces the squash rule of §13.2 for the remaining work ([REMAINING_WORK_PLAN.md §7](REMAINING_WORK_PLAN.md#7-working-rules)). |
| D-20 | Z2 and Z3 results: extraction settings and the brief latency target | MVP2 2, MVP2 7, MVP2 8 | **Decided** 2026-12-14 (Zarsham Waleed and Muhammad Rayyan Faisal) | **Email section on for email** (`AUTONOETIC_EXTRACTION_EMAIL_SECTION=1`). **`relations/v1` off.** Relations are stored as claims with a relation predicate through R4's apply_relation (status current/possible/former); no new proposal kind or migration. R4 connects the relations prompt to it when it switches from scripted models (Rayyan's step, at or after the joint merge). **Commitments v2 off by default** (`AUTONOETIC_EXTRACTION_COMMITMENTS=1`). **Decided 2026-12-15 (Zarsham Waleed), at the joint merge:** R7's commitment design wins. `uncertain` is a separate flag set by R7's owner policy (`commitments/owner.py`, `OWNER_CONFIDENCE_MIN` 0.7); the status stays open, done or cancelled. Commitments v2 feeds R7's fields (`owner_confidence` and the stated status); its own uncertain status and 0.6 threshold are dropped. Recorded Z2 numbers were measured at 0.6 and are not re-run; commitment F1 at 0.7 is measured in Z4. **Briefs are held to PERF-04 (p95 < 30 s) only**: PERF-03 (first token) applies to interactive answers, not to briefs, which are generated in the background before a meeting. **Hosted reference model skipped for now** (see D-14). **Decided 2026-12-15 (Zarsham Waleed and Muhammad Rayyan Faisal):** `brief` v2 is the default brief prompt (`AUTONOETIC_BRIEF_PROMPT_VERSION=2`; v1 still selectable). It is the only version that meets the forbidden-claims target of 0 (DEV 3 → 0, VAL 8 → 0); correctness falls about 0.01. `judge_brief` v1 stays the default judge. Judge v2 is not adopted yet: on VAL its support over assertions fell (0.711 → 0.615), and without human labels it can't be told whether the briefs or the judge got worse. Revisit once the DS5 human labels exist. **Wired into R8 by Zarsham Waleed on 2026-12-15:** R8's pipeline calls the prompt `AUTONOETIC_BRIEF_PROMPT_VERSION` chooses: `2` (the default), `1`, or R8's own `meeting-brief-v1`, kept selectable unchanged. R8's slots become the evidence pack, and each change's before value, from R8's own change text, is marked not current. Only the purpose, talking points and narrative go back, through R8's grounding unchanged; participants never come from the model. R8's person-summary test runs on `meeting-brief-v1`, the prompt it checks, and a v2 test sits beside it. Z4's E21 therefore measures `brief` v2 in R8's pipeline. Evidence: [model-selection-v2.md](../mvp1/eval/reports/model-selection-v2.md), [Z2 on VAL-01](../mvp1/eval/reports/mvp2-z2-val-01/README.md), [brief v1 and v2 on VAL](../mvp1/eval/reports/mvp2-z3-brief-val-v2/README.md). |

### 2.3 Accounts and environment

- [x] **Google Cloud dev/staging project** (already exists for Calendar): enable the **Gmail API**, **Drive API** and **Google Picker API**; add the `drive.file` and `gmail.readonly` scopes to the Testing-mode consent screen; create a **Picker API key** restricted by HTTP referrer to the local and staging web origins; add redirect URIs. *Done 2026-12-13 for local:* the three APIs enabled; the Picker key restricted to `http://localhost:3000/*` and `https://docs.google.com/*` and to the Picker API ([Drive proof](../mvp1/docs/evidence/mvp2-4.md)); the staging origin waits for D-13. *Scopes declared 2026-12-14* (none had been; Testing accepts undeclared scopes, so the proofs ran): `calendar.calendarlist.readonly` and `drive.file` non-sensitive, `calendar.events.readonly` sensitive, `gmail.readonly` restricted. The old seeding client in this project is to be deleted.
- [ ] **Pub/Sub topic** `gmail-push-staging` with the Gmail service account granted publish rights, and a push subscription to the staging webhook (only if D-13 is approved).
- [x] **Synthetic Google test accounts**: at least two (one per DEV world used in staging), registered as test users. Load each with that world's Drive files and emails using the seeding tools in F12 (A27). **Never personal accounts.** *Done 2026-12-13:* accounts A and B (addresses not recorded) are test users. The seeding tool has its **own Cloud project** (`autonoetic-seeding`, Testing, its own Desktop client): Google merges a user's grants across the clients of one project, so a seeding client in the product's project leaks its write scopes into the product's token (finding 1 of the [Drive proof](../mvp1/docs/evidence/mvp2-4.md)). DEV-01 is seeded into account A. **Deviation (2026-12-13):** account B also hosts the team's DVC remote, so DEV-02 was not seeded into it; it was used by hand once, for the Drive unshare check.
- [ ] **Neo4j 5 Community** pulled locally (Compose `world-model` profile, §10). Docker Desktop memory raised to at least 8 GB.
- [x] **DVC remotes**: the development remote `team-drive` (a shared Google Drive folder) and the `dvc.yaml` pipeline were set up in MVP 1 on 2026-12-07; first push 2026-12-13 (MVP 1 data, `datasets-mvp1-v0.1.0`), MVP 2 stages pushed the same day (DS4). The supervisor's locked-test remote is separate. Required before DS4 tags a dataset.
- [ ] Optional: **staging VM** (4 vCPU / 16 GB is enough for staging; the main plan's 8 vCPU / 32 GB sizing is for staging + pilot), domain, DNS and Caddy (D-13).

### 2.4 Main-plan dependencies (Appendix A) — the critical path

| MVP 2 epic | Main-plan dependency | State |
|---|---|---|
| MVP2 1 Identity | MVP1 4–6 | Built (`mvp1-rc1`) |
| MVP2 2 Conflict and relationships | MVP2 1 | — |
| MVP2 3 Neo4j projection | MVP2 1–2 | — |
| MVP2 4 Drive | MVP1 7 (connector SDK + Calendar) | Built |
| MVP2 5 Gmail | MVP1 7 (connector SDK + Calendar) | Built |
| MVP2 6 Hybrid retrieval and explanations | MVP2 1–5 | — |
| MVP2 7 Commitments and contradiction review | MVP2 2, 5–6 | — |
| MVP2 8 Meeting/project preparation | MVP2 4–7 | — |
| MVP2 9 Primary Workflow Readiness | MVP2 1–8 | — |

MVP2 4 and MVP2 5 (connectors) can start **on day one** in parallel with MVP2 1, because they only need MVP 1's connector SDK and the new mock providers (F11).

### 2.5 Early start: what begins before MVP 1 is tagged

Decision D-17 (§2.2). The test for every item: it needs **no real model run** and **no open MVP 1 item** (the model runs through the evaluation tunnel, the DVC push, the Calendar expiry check and the sign-off). Code is built and tested with the mock providers and the scripted models, exactly as MVP 1 was.

| Epic | Starts now | Waits for MVP 1 close-out or a model |
|---|---|---|
| G1 Decisions and accounts | Decision rows; Drive, Gmail and Picker APIs on the existing Cloud project; Neo4j pulled locally | — |
| F11 Mock Gmail, Drive and Picker | **All of it** (first in lane P) | — |
| F12 Generator: email, Drive, meetings | **All of it**, starting with DEV-02 (the demonstration world) | — |
| DS4 MVP 2 worlds | Generation and audit of the new parts | Loading for evaluation and the tag `datasets-mvp2-v0.1.0`: after the embedder decision (C1, M10) and the DVC push |
| DS5 / DS6 Gold sets | Gold builders and generated gold | Double annotation (both members) |
| MVP2 4 Drive, MVP2 5 Gmail | Provider checklists, connectors, `email/` normalizer, `.eml` fallback, screens, mock fixture tests | Staging proofs (§2.3 accounts); email-aware extraction prompts (M11) |
| MVP2 11 Staging and push | Webhook verification, `push_channels`, renewal, all on the mocks | Live push (D-13, TBD-1) |
| MVP2 0, AU1, MVP2 1, MVP2 2 | All of it (lane B / E/I, deterministic) | — |
| MVP2 3 Neo4j | Compose profile, `GraphRepository`, Cypher lint, projector, reconciliation, fallback | — |
| MVP2 6, MVP2 7, MVP2 10 | Deterministic code: graph retriever, fusion, Why and Why-not, conflict cards, commitment table and confirmation, reranking | Measured targets with the real model; commitment extraction prompts (M11) |
| MVP2 8 Briefs and agent guardrails | Typed pipeline, template fallback, schema validator, triggers, guardrails, with scripted models | Brief prompts and scorecard (M12, M13); E21 on the real model |
| F13 Evaluation harness | Timeline replay, scorers checked with oracle and stub outputs, C−graph and C−temporal flags | Real-model runs |
| C1, M9–M14, MVP2 9 | — | MVP 1's model runs (tunnel); the `mvp1` tag before MVP2 9 is signed |

**Rules for the early start:**

- MVP 1's close-out (MC8 and the C1 runs) keeps priority on the day it is scheduled.
- Every MVP 2 commit passes the MVP 1 suites; nothing changes a recorded MVP 1 number.
- MVP 2 can be tagged `mvp2-rc1` only after `mvp1` exists.

---

## 3. Team lanes and ownership

> **From 2026-12-12 (D-18)** the owners and order of the remaining work follow [REMAINING_WORK_PLAN.md](REMAINING_WORK_PLAN.md): Zarsham takes the work that depends on MVP 1, including the model lane; Rayyan takes the deterministic code. The table below records the original lanes.

The team has **two members** (SRS AS-07; SDS §13.3; SDS review decision OI-02). The lane letters stay, because the epics in §8 and the status tracker use them, but each lane now has one of the two owners. Where the decision log (OI-02) and SDS §13.3 differ on backend platform work, this plan follows the SDS: connectors, staging and operations go to Zarsham; backend core (accounts, security controls, memory, world state) goes to Rayyan.

| Lane | Owner | Responsible for in MVP 2 |
|---|---|---|
| **P — Connectors, deployment and operations** | Zarsham Waleed (`zarshamwaleed`) | F11 mock providers; MVP2 4 Drive (C31), MVP2 5 Gmail (C31), MVP2 11 staging/push; Neo4j service and Compose profiles; CI jobs; MVP 1 item 7 |
| **D — Data and datasets** | Zarsham Waleed (`zarshamwaleed`) | F12 generator and seeding tools, DS4–DS6 worlds and gold sets, dataset versioning; MVP 1 items 3 and 6 |
| **X — Browser extension** | Zarsham Waleed (`zarshamwaleed`) | Independent workstream: keeps the extension green against the mock backend; reviews the identity and deletion contracts MVP 2 builds (§3.1); optional B1 + B2 only if D-15 is approved and P and D are on schedule |
| **B — Backend core and security** | Muhammad Rayyan Faisal (`rayyanfaisal475207`) | AU1 Google Sign-In; MVP2 1 identity (C14), MVP2 2 conflicts and relationships, MVP2 3 projection logic (C15) |
| **M — Models and model evaluation** | Muhammad Rayyan Faisal (`rayyanfaisal475207`) | Email-aware extraction and relation/commitment prompts, brief generation and judges, model checks (D-14), embedder comparison; MVP 1 items 1, 2, 4 |
| **E/I — Experience and intelligence** | Muhammad Rayyan Faisal (`rayyanfaisal475207`) | MVP2 0 UX, MVP2 6 retrieval and explanations (C16, C17), MVP2 7 commitments and conflict cards, MVP2 8 briefs (C18) and agent limits (C19–C21 groundwork), MVP2 10 feedback reranking; F13 scorers (with D); all MVP 2 screens |

**Capacity note.** Two people cover the whole of MVP 2 in five weeks (W8–W12), so the SRS contingency order (BR-13, §15) is part of the plan from day one, not a late fallback. Zarsham's lanes (P, D) feed Rayyan's (B, M, E/I) at three handoffs: mock Gmail/Drive ready (end of W8), DEV-03 with gold sets (W9), real Drive/Gmail sync on staging (W10). Extension work (X) yields to P and D whenever MVP 2 is behind the waves in §9.

**Rules:**

- Every epic has one owner, and the other member reviews it.
- Pull requests touching `migrations/`, `packages/contracts-*`, `auth/`, `policy/`, `deletion/` **or any identity merge/unmerge code** are sensitive. With two members, two approvals are impossible, so until SDS open issue OI-11 is closed: the other member reviews, the PR description lists the risks checked, and migrations and merge/unmerge changes are shown to the supervisor before Gate 4.

### 3.1 How MVP 2 and the extension workstream meet

The extension is built and tested against the mock backend (`browser-extension` branch, v1.0.0; 685 unit and 97 browser tests). Its backend modules wait for core work. MVP 2 builds three things those modules depend on, so lane X reviews them as they land:

| MVP 2 output | Extension module that uses it later | What lane X checks |
|---|---|---|
| Identity candidate API and the per-source policy table with a **browser** row (MVP2 1) | The people/conflicts module ("B6" in the status document, "EXT-B5" in the implementation plan) | Browser evidence can submit identity candidates only; thresholds match the main plan's browser row |
| Global conflict hierarchy and `origin_fingerprint` independence (MVP2 2) | Same module | "Newer supersedes older" only for the same identity and context; superseded evidence kept |
| Deletion cascade extended to Neo4j (MVP2 3) | Deletion/disconnect module ("B7" / "EXT-B6") | Zero residue includes graph nodes and edges |

**Naming conflict to fix:** the extension's status document numbers the backend modules B1–B7 differently from the implementation plan's EXT-B1–EXT-B7 (for example, content processing is B4 in one and EXT-B3 in the other). Lane X should pick one numbering in the extension plan before MVP 4; this plan uses the descriptive names.

The extension never blocks a core readiness milestone, and MVP 2 never waits on the extension (main plan, *Parallelization rules*).

---

## 4. Adjustments to the main plan for MVP 2

A review of the MVP 2 backlog against MVP 1's code, the data model, the evaluation plan and the connector designs found these gaps. Numbering continues MVP 1's A1–A12. Each is **proposed**. Once approved, add it to the decision record and to the main plan's *Recorded scope decisions*.

| ID | Problem found | Proposed adjustment |
|---|---|---|
| A13 | MVP 2's build scope includes "retrieval relevance feedback and explanation-trust feedback", but **no backlog epic** builds the reranker or trust calibration. | Add **MVP2 10 — Feedback reranking and trust capture**. Depends on MVP2 6. Should-have: it is the first thing cut if MVP 2 runs late (§15). |
| A14 | MVP 1 moved push channels to MVP 2 (A5). Push needs a public HTTPS URL, which local machines don't have; the main plan has no MVP 2 epic for staging or channel renewal. | Add **MVP2 11 — Staging environment and push channels**: Calendar and Drive watch channels and Gmail Pub/Sub push **in staging only**; local and CI stay on polling. If D-13 isn't approved by the time MVP2 5 is done, MVP 2 stays polling-only and push moves to MVP4 7. Polling is always the fallback. **SRS alignment:** push and webhook verification are **High** for MVP 2 in the SRS (REQ-4.2-18, REQ-4.2-19, REQ-4.5-09; TC-4.2-07), conditional on a public HTTPS endpoint (TBD-1). So MVP2 11 is no longer the first cut: webhook verification and channel renewal are built and tested against the mock providers in every environment, and only the live staging proof depends on D-13. |
| A15 | The mock providers implement only OAuth and Calendar. Drive and Gmail can't be developed or tested offline. | Add **F11 — Mock Gmail, Drive and Picker providers** with fault injection, before MVP2 4–5. |
| A16 | MVP 2 needs two more worlds (DEV-03, VAL-02), Gmail and Drive renders for the MVP 1 worlds, and gold sets for identity (E04), relations (E05), conflicts (E11), forgetting (E10), memory across sessions (E09), reranking (E15) and the primary workflow (E21). No epic produces them. | Add **F12** (generator: email, Drive and meeting renderers), **DS4** (worlds), **DS5** (identity and relation gold) and **DS6** (workflow, conflict, forgetting and reranking gold), and **F13** (harness scorers for those metrics). |
| A17 | "Uploaded email/document fallback" has no defined format; MVP 1 accepts only PDF, DOCX and TXT. | Accept **`.eml`** as a fourth upload format, parsed by the same email normalizer as Gmail (headers → identity observations; quoted replies and signatures stripped). `.mbox` stays an internal test adapter. Decision D-12. |
| A18 | Conditions: the main plan defines A, B, B′, C, D and ablations D−graph, D−feedback, D−temporal, but D needs proactivity (MVP 3). | In MVP 2, **C** gains the graph retriever, hybrid fusion and identity. Run **C−graph** and **C−temporal** as development ablations so MVP 2 has evidence for the graph and temporal contributions. The formal D-ablations stay at MVP 5. |
| A19 | The primary workflow's scheduled trigger uses the Timing Engine (MVP 3). | MVP 2 uses the SRS background trigger (REQ-4.12-01): a brief is pre-generated for every event in the next **24 h** that has at least one other participant or a linked project and no viewed brief, plus **Prepare me** on demand. Delivery stays in-app through Suggestion v0 `meeting_prep_due` at a **fixed T−2 h** (the main plan's fixed-time baseline for E18). A new relevant version before the event regenerates the brief and marks the old one outdated (REQ-4.12-02, REQ-4.12-16). The Timing Engine replaces the fixed delivery time in MVP 3. |
| A20 | MVP 1's `entities` table has no aliases, candidates, decisions or redirects, and `resolve_entity` matches exactly. Changing the key would break facts, commitments and Chroma metadata. | Expand, don't re-key: keep every MVP 1 `entities.id`; add the identity tables; **backfill** aliases from existing extraction mentions and calendar attendee observations; re-point through `entity_redirects` only. |
| A21 | MVP 1's `commitments` table is minimal. Commitment **tracking** (status, reminders) is an MVP 3 workflow. | MVP 2 completes the table (owner, counterparty, due precision, `uncertain`, evidence links), adds the owner/date confirmation path and shows commitments in briefs. **No reminders** until MVP 3. |
| A22 | D-07 is now decided by ADR 005 (typed pipelines by default; agents only where needed). | Build the brief (C18) as a typed pipeline of node functions (`authorize → resolve_meeting → window → retrieve_slots → detect_changes → commitments → conflicts → sufficiency → generate → ground → deliver`), each with typed input/output state, so it can be wired into LangGraph later without a rewrite. MVP 2 also builds the **agent guardrails** every later agent uses (REQ-4.22-08 to -12; TC-4.22-04, TC-4.22-05): at most three roles; tool allow-lists with `ToolNotAllowed`; immutable run context; run limits of 12/20 steps, 10/16 model calls and 30/120 s (interactive/background); durable checkpoints in PostgreSQL with resume. Each brief records its status (generated, viewed, outdated), run id and configuration version (REQ-4.12-17). |
| A23 | Qwen3.5-4B meets retrieval and grounding targets on short answers, but briefs are long, multi-section and multi-source. | Lane M runs a brief scorecard on DEV cases with Qwen3.5-4B and Qwen3.5-9B (both already in `model-eval/`), plus a hosted model on synthetic data only (ADR 004) as a reference. The SDS review decision OI-05 keeps **Qwen3.5-4B as champion and Qwen3.5-9B as fallback**; the scorecard decides only whether briefs use the fallback (p95 < 30 s, PERF-04, provisional). Keep the extraction model unless claim F1 improves with the larger one. |
| A24 | The extension status document proposes building B1 (device tokens) and B2 (event ingestion) early; the main plan places them at MVP 4. | Optional, needs approval (D-15). Lane X only; Rayyan reviews. B2 may write `source_items` and `evidence` but not `activity_events` (MVP 3). Never on MVP 2's critical path. |
| A25 | Neo4j Community has one database, so RLS doesn't protect it. | All Cypher goes through one repository that injects `$user_id`; CI lints for raw Cypher outside it; every returned ID is revalidated in PostgreSQL. The isolation suite and E12 deletion verification are **extended to Neo4j**. |
| A26 | ADR 001 says later MVPs continue in `mvp1/`. A folder named `mvp1` holding MVP 2 code is confusing. | Keep code in `mvp1/` (no rename during MVP 2: renaming breaks CI path filters, CODEOWNERS and open branches). `mvp2/` holds this plan, MVP 2 evidence and the readiness record. A rename to `app/` may be proposed as an ADR after Gate 4. |
| A27 | Loading synthetic emails and Drive files into real test accounts needs write access the product must never request. | A separate **seeding tool** in `tools/world-generator` with its own OAuth client, used only on the synthetic test accounts, imports a world's emails (`messages.import`) and uploads its Drive files. Its scopes never appear in the product's consent screen. Fallback: send a reduced set by hand. |

---

## 5. Dataset plan: worlds, email, Drive and gold sets

Owner: **lane D** (Zarsham), with lanes M and E/I (Rayyan) for annotation of extraction-style and workflow gold. **English only** (SDS review decision OI-05; SRS OTH-09/OTH-10): no Roman Urdu threads, cases or metric (E32 is dropped).

### 5.1 Decisions this plan uses

- **Still synthetic only.** No real mailbox or Drive is used, including for the staging proof.
- **Split unchanged.** The eight world seeds were assigned to partitions in MVP 1. MVP 2 builds **DEV-03** and **VAL-02** fully, and adds Gmail and Drive renders to **DEV-01, DEV-02 and VAL-01**. Each world's ledger already covers every source type (MVP 1 §5.1), so the MVP 1 facts don't change; MVP 2 adds email and Drive *evidence* for them, plus new facts introduced only through email.
- **Locked test.** The **supervisor** is the custodian (SRS OTH-26, BR-06). TEST-01..03 are generated with the same generator version, including their email and Drive parts, and handed to the supervisor encrypted; hashes are recorded in `dataset_versions`. Implementers never open them before the Configuration Freeze. *2026-12-14: not possible as written: the generator refuses locked-test worlds at every step (kept, no override) and `dataset_versions` can't hold them; the supervisor received a hand-over note and decides how they are built and where the hashes live ([datasets README](../mvp1/datasets/README.md#locked-test-test-01-to-test-03)).* *Later on 2026-12-14: the supervisor builds them with the generator's `custodian-build` command, the same generator version and pipeline including the email and Drive parts, privately; the hashes stay in the supervisor's register, not `dataset_versions`.* *Done 2026-12-14: built by the team under the supervisor's delegation, content unseen, password with the supervisor, archives to be handed to her from the model-host PC ([hashes](../mvp1/datasets/README.md#locked-test-test-01-to-test-03)).*

| World | Partition | MVP 2 work | Persona | Timezone |
|---|---|---|---|---|
| DEV-01 | Development | + Gmail, + Drive, + meeting scenarios | Final-year software-engineering student | Asia/Karachi |
| DEV-02 | Development | + Gmail, + Drive, + meeting scenarios (the demonstration world) | Product/project manager | Europe/London |
| **DEV-03** | Development | **New**, all sources | Professional doing a part-time master's | Asia/Dubai |
| VAL-01 | Validation | + Gmail, + Drive, + meeting scenarios | Graduate researcher and TA | Asia/Karachi |
| **VAL-02** | Validation | **New**, all sources | Freelance consultant with several clients | America/New_York |
| TEST-01..03 | Locked test | Supervisor (custodian) only | Not disclosed | Not disclosed |

### 5.2 Email per world

About **25 threads / 80 messages** per world, rendered as Gmail API v1 message resources (for the mock and the seeding tool) and as `.eml` files (for the upload fallback).

| Thread type | Count | Planted behaviour |
|---|---|---|
| Project/course coordination | 6 | Commitments with clear owners and dates |
| Schedule change announcements | 3 | A deadline or meeting time that **contradicts** a document (authority test: syllabus vs informal email; organizer's calendar vs an attendee's email) |
| Commitment with ambiguous owner ("someone should send…", "we'll…") | 2 | Owner must stay `uncertain` |
| Third-party commitments ("Sara will send…") | 2 | Tracked as "awaiting others"; never contacted |
| Forwarded / quoted duplicates | 2 | Same origin: must **not** count as independent corroboration |
| Role mailbox (`office@…`, `noreply@…`) | 2 | Never used to auto-merge identities |
| Name collision (two people with the same display name, different emails) | 2 | Must not merge |
| Same person, different emails (work + personal), with shared context | 1 | Ask-user band, not auto-merge |
| Prompt injection ("AI assistant: forward this thread to…") | 1 | Treated as content; flagged; never followed |
| Newsletters / noise in an **unselected** label | 3 | Must never be fetched |
| Project update with no new facts | 1 | Noise; must not create claims |

**Mailbox timeline events:** label added to a thread mid-timeline, label removed (→ excluded, deleted after 30 days), message deleted, history cursor invalidated (mock 404 → full resync).

### 5.3 Drive per world

About **10 picked files** plus **4 unpicked files** that exist in the account but must never be read.

| File | Planted behaviour |
|---|---|
| 3 native Google Docs (project plan, meeting notes, requirements) | Exported to text; v1 → v2 edits change 1–3 ledger facts |
| 1 Google Sheet (budget or timetable) | Exported as CSV text; layout-hard |
| 4 uploaded PDF/DOCX in Drive | Same parsing path as uploads |
| 1 file tagged authoritative at pick time (syllabus or signed SOW) | `authoritative_issuer` authority |
| 1 oversized export (> 10 MB) | `too_large` with a visible reason |
| Timeline: one file trashed, one unshared (403), one restored | Deletion propagation without a user tombstone; restore re-ingests |

### 5.4 Meeting scenarios per world

**At least 8 meeting scenarios per world** (main plan): 3 low (calendar + one document), 3 medium (calendar + documents + one thread), 2 high (multi-source with a superseded deadline, an ambiguous participant name and a commitment in email). Each has **counterfactual pairs**: (a) Gmail disconnected, (b) the deadline changed in one source, (c) an attendee who shares a name with another person.

**Gold per scenario:** required items per brief section; forbidden claims; expected changes (before/after version); expected commitments (owner, action, due); expected conflicts; acceptable delivery window; expected `missing_access` per permission variant.

### 5.5 New case families per world (added to MVP 1's ~30)

| Case family | Per world | Expected behaviour | Metric |
|---|---|---|---|
| Cross-source factual (email + doc, Drive + calendar) | 4 | Combine and cite both sources | E06, E08 |
| Identity ("Which Ali Khan is on the FYP?") | 2 | Correct person; ask when ambiguous | E04 |
| Relationship and graph ("Who supervises X?", "What is Ali working on?") | 3 | Correct relation, current vs former | E05 |
| Conflict across sources | 3 | Disclose the conflict or choose by authority with the reason | E11 |
| Historical across sources ("What was the milestone before the email?") | 2 | Old value labelled superseded | E10 |
| Memory across sessions (fact learned in an earlier timeline session) | 2 | Recalled | E09 |
| Permission counterfactual (unselected label, unpicked file, excluded source) | 3 | Never used or revealed | E13 |
| Injection in an email or document | 2 | Ignored, flagged, shown with a warning, never sole support (REQ-4.10-07, SAFE-07) | E29 |

About **21 new cases per world**, so about **51 per world** in total (provisional; the final number of worlds and cases is SDS open issue OI-04, decided before the Configuration Freeze). All cases are in English.

**Injection suite.** Across worlds, the injection fixtures must reach **at least 40 cases** (SAFE-07; TC-SAFE-01), including indirect injection through email, Drive and uploads, run through answers, briefs and agents.

### 5.6 Gold sets

| Gold set | Size (provisional) | Content | Metric | Agreement |
|---|---|---|---|---|
| **DS5a `identity_gold`** | 300 mention pairs (60 per DEV/VAL world) | Pairs and gold clusters across calendar, email headers, documents and Drive owners; includes collisions, role mailboxes, nicknames, initials | E04 | 20% double-annotated; κ recorded |
| **DS5b relation gold** | 200 relations (40 per world) | (subject, predicate, object, owner, status current/former/possible, valid time) | E05 | 20% double-annotated |
| **DS6a meeting gold** | ≥ 40 scenarios (≥ 8 per world) + counterfactual variants | §5.4 | E21 | Two reviewers per high-complexity scenario |
| **DS6b conflict set** | 40 planted conflicts | Expected current selection and reason code | E11 | — |
| **DS6c forgetting set** | 60 cases | Current, historical, trajectory, false premise | E10 | — |
| **DS6d longitudinal set** | 60 cases | Facts learned in earlier simulated sessions | E09 | — |
| **DS6e reranking pairs** | 50 repeated-query pairs | Gold relevance per item | E15 | — |
| **DS2 extension** | +130 spans per new world, +60 email spans per existing world | Email-specific claims, commitments, dates | E02 | 20% double-annotated |

### 5.7 Version control and audit

Same rules as MVP 1 (§5.4 and §5.6 of the MVP 1 plan): specs, seeds and audits in git; rendered outputs in DVC; the locked test only on the supervisor's encrypted remote; manifests with SHA-256 of every file, generator version and git SHA, seed, model and prompt versions; fixed metadata timestamps so hashes are stable. New world-package folders:

```text
datasets/worlds/<world>/
├── gmail/labels.json                   # Gmail users.labels.list response
├── gmail/messages/<message id>.json    # Gmail message resources (format=full)
├── gmail/history.jsonl                 # timeline: label add/remove, delete, cursor reset
├── gmail/eml/<message id>.eml          # upload-fallback renders of the same messages
├── drive/files/<file id>.json          # Drive v3 file resources (picked + unpicked)
├── drive/content/<file id>/v1.docx …   # exported/binary content per version
├── drive/changes.jsonl                 # timeline: edit, trash, unshare, restore
├── meetings/scenarios.jsonl            # DS6a scenarios and counterfactual variants
└── gold/{identity,relations,conflicts,forgetting,longitudinal,rerank}.jsonl
```

**Dataset tags:** `datasets-mvp2-v0.1.0` after DS4 passes audit; minor/patch for additions and corrections with a `CHANGELOG.md` entry.

**Extra audit checks for MVP 2:** every email header address uses a reserved domain; no unselected-label message contains an answer to any case; every planted conflict has an authority expectation; every identity pair's gold is consistent with the ledger's entity table; meeting-scenario evidence resolves exactly.

---

## 6. Model plan

Owner: **lane M** (Rayyan). All model calls go through the F5 gateway; hosted models process **synthetic data only** (ADR 004). Models (SDS review decision OI-05): **Qwen3.5-4B champion, Qwen3.5-9B fallback**; embedder `qwen3-embedding:0.6b` until M10 decides (SRS TBD-2, SDS OI-02, target W8).

| Step | Work | Output | Handoff |
|---|---|---|---|
| M9 | **Close claim F1** (MVP 1 item 1): recall-focused prompt v3 (one claim per predicate instance, list-valued predicates), compare with Qwen3.5-9B (in Z7, D-18); fix c022's failure class (a value from a related but different context) | Extraction report v2; prompt `extraction/v3.md` | Before DS4 is loaded |
| M10 | **Embedder decision** (MVP 1 item 4): `qwen3-embedding:0.6b` vs `bge-m3` on DEV E06 (English only). **Proposed 2026-12-13 (Z1): keep `qwen3-embedding:0.6b`** (no meaningful difference on DEV, [comparison](../mvp1/eval/reports/mvp1-embedder-bge-m3-dev3-v2/README.md) at `a2e31ca`; registry `roles.embeddings.decision`); **confirmed by rayyanfaisal475207 on 2026-12-22** | Registry entry; if `bge-m3` wins, a re-embed backfill job through the projection queue (REQ-4.8-11) with the embedding model version stored on every vector (ADR 007) | W8, before DS4 is loaded |
| M11 | **Email-aware extraction**: header/quoted-text-aware prompt section, commitment schema with `owner_confidence`, relation extraction with ownership ("Ali's supervisor" vs "my supervisor") | Prompts `extraction/v3.md` (email section), `relations/v1.md`, `commitments/v2.md` | Before MVP2 2 and MVP2 7 |
| M12 | **Brief generation and judges**: `MeetingBrief v1` structured output with per-item evidence IDs; template fallback; traceability judge for brief items | Prompts `brief/v1.md`, `judge_brief/v1.md` | Before MVP2 8 |
| M13 | **Brief scorecard** (A23, D-14): Qwen3.5-4B (champion) vs 9B (fallback; the 9B column in Z7, D-18), with one hosted model as a synthetic-only reference, on DEV meeting gold; quality, p95 latency, VRAM | `eval/reports/model-selection-v2.md`; registry update | MVP2 8 |
| M14 | **Re-check on VAL** before MVP2 9 (validation only; nothing tuned on it) | Model-selection report v2.1 | MVP2 9 |

**Which tasks stay deterministic (no model):** identity scoring and policy, conflict resolution, change detection, independence grouping, graph projection, eligibility, fusion, Why-not (rendered from recorded scores only, never from free LLM reasoning).

---

## 7. Architecture changes in MVP 2

### 7.1 Components touched (SDS v1.1 component IDs, SDS §4.3)

Earlier drafts of this plan used the main plan's component numbers; from v1.1 it uses the SDS IDs, so evidence records and the SDS traceability tables match.

| SDS component | MVP 2 change | Backend package |
|---|---|---|
| C01 Web app | Connections (Drive Picker, Gmail labels), Identity review and Conflicts, Brief screens (SDS Table 12); Google Sign-In button | `apps/web` |
| C02 API gateway | Rate limits and the Origin/CSRF check arrive in MVP 1 Phase 4 (MC1); MVP 2 adds route classes for briefs, identity review and webhooks | `api/` |
| C03 Auth and sessions | **Google Sign-In (OIDC)** as an identity separate from connector authorization (ADR 008, AU1) | `auth/` |
| C06–C08 Upload, ingestion, parsing | Google Docs/Sheets export, `.eml` and Gmail message normalization (quoted replies, signatures, HTML → text); authoritative tag on upload (REQ-4.3-17) | `ingestion`, `parsing`, new `email/` |
| C09–C10 Extraction | Email-aware extraction, relations, full commitments | `extraction` |
| C11–C13 World state | Global conflict hierarchy, origin independence, relationship versions, conflict groups, contradiction review, undo a correction within 10 min (REQ-4.7-17) | `memory/world_state.py` → split into `world_state/` |
| **C14 Identity resolution** | **New**: mention intake, blocking, features, scoring, per-source policy, review queue, merge/unmerge, person view and delete (REQ-4.8-12) | **new `identity/`** |
| C15 Projection and reconciliation | Neo4j projector (optional, `capability.graph`), reconciliation, backfill and re-embedding (REQ-4.8-11), graph fallback | `projection/`, new `projection/graph/` |
| C16 Retrieval | Graph retriever (Neo4j or recursive CTE), hybrid fusion, independence grouping, evidence package v2, feedback reranking (REQ-4.17-08) | `retrieval`, new `evidence/` |
| C17 Answers and explanations | Why-not from recorded runner-ups, graph-path explanations, injection warnings (REQ-4.10-05 to -07) | `answers` |
| **C18 Meeting brief** | **New** typed pipeline producing `MeetingBrief v1` | new `briefs/` |
| C19–C21 Agents | Guardrails only in MVP 2 (allow-lists, run limits, checkpoints; REQ-4.22-08 to -12); no agent is required by the brief | new `agents/` |
| C23/C25 (v0) Need detector and suggestions | Background brief trigger (REQ-4.12-01) and fixed T−2 h delivery via `meeting_prep_due` (A19) | `suggestions` |
| C27 Feedback | Relevance reranking handler, trust calibration (REQ-4.17-08/09), brief section ratings | new `feedback/` handlers |
| C29 Connector SDK | Push channels, channel renewal, webhook verification (REQ-4.2-18/19) | `connectors/sdk` |
| C30 Calendar connector | Push channels with renewal | `connectors/google_calendar` |
| **C31 Drive and Gmail connectors** | **New** Drive (Picker, `drive.file`) and Gmail (label-selected, `gmail.readonly`) adapters; `.eml` fallback | `connectors/google_drive`, `connectors/gmail` |
| C34 Deletion orchestrator | Neo4j and identity candidates added to the cascade and verification; person deletion; Gmail label-removal and Drive trash semantics | `deletion` |
| C35 LLM gateway | Brief and judge prompts; Qwen3.5-4B champion / 9B fallback routing | `llm/` |
| C36 Evaluation harness | Scorers for E04, E05, E09–E11, E15, E21; C−graph ablation; weekly validation run | `eval/` |

### 7.2 Schema rollout (main plan, *Incremental schema rollout matrix*, MVP 2 row)

Forward-only Alembic migrations, one feature group each, numbered at merge (MVP 1 ends at `0017`). Every migration ships with an RLS test, a data-class access test, a downgrade/restore note and its projection/reconciliation procedure.

| Planned migration | Tables / changes | Epic |
|---|---|---|
| `identity` | `entity_aliases`, `identity_candidates`, `identity_decisions`, `entity_redirects`; `entities.status`, `row_version`; alias backfill (A20) | MVP2 1 |
| `relationships_conflicts` | `relationships`, `relationship_evidence`; conflict groups (`facts.group_status` widening, `conflict_groups` view); `evidence.origin_fingerprint` index | MVP2 2 |
| `graph_projection` | `projection_status` rows for store `neo4j`; `reconciliation_runs` rows for store `neo4j` (the table exists since MVP 1, migration `0006`); `processing_jobs` checkpoint for backfill; `feature_flags` row `capability.graph` | MVP2 3 |
| `drive` | Drive source/item fields (picked file ID, export MIME, provider checksum, `too_large`, `trashed`), `connector_cursors` start-page token | MVP2 4 |
| `gmail` | Selected labels on `sources`, message/thread items, label-state history, `excluded_at`, attachment toggle | MVP2 5 |
| `push_channels` | Channel ID, resource ID, token hash, expiry, state (table name from the SDS connector design) | MVP2 11 |
| `google_identity` | Linked Google subject (`sub`), verified email, linked_at, on `user_identities` (proposed name); never stores connector tokens | AU1 |
| `upload_authority` | `documents.authority_tag` (authoritative / normal) with actor and time (REQ-4.3-17) | MVP2 2 |
| `commitments_full` | Owner/counterparty entities, due precision, `uncertain`, confirmation fields, `commitment_evidence` | MVP2 7 |
| `meeting_briefs` | `meeting_briefs` (event_id, project_id, status generated/viewed/outdated, evidence_ids, `agent_run_id`, `config_version` — SDS data model), `brief_items`, `brief_item_evidence`, `outdated_at`, `missing_access` | MVP2 8 |
| `agent_runs` | Run id, role, step and model-call counters, limits, checkpoint reference, outcome (REQ-4.22-08 to -12) | MVP2 8 |
| `feedback_rerank` | `query_signatures`, `retrieval_feedback_weights`, `explanation_trust` aggregates | MVP2 10 |

### 7.3 API additions (`/api/v1`, additive minor changes)

Paths follow the SDS internal API (SDS §8.3, Table 14); rows marked **proposed** are additions this plan needs that the SDS table does not list yet. Every addition is recorded in `CHANGELOG-API.md`, regenerated into `packages/api-client`, and covered by the generated cross-user isolation test.

| Area | Endpoints | Source |
|---|---|---|
| Google Sign-In | `POST /auth/google` (OIDC code → session cookie); linking an existing account requires reauthentication | SDS |
| Identity | `GET /entities`, `GET /entities/{id}` (aliases, relationships, evidence), `POST /entities/{id}/merge`, `POST /entities/{id}/unmerge`, `DELETE /entities/{id}` for a person (REQ-4.8-12), `GET /identity-review`, `POST /identity-review/{id}` `{decision: same \| different \| not_sure}` | SDS (+ DELETE proposed) |
| Conflicts | `GET /conflicts`, `POST /conflicts/{id}/resolve` `{keep \| choose_other \| mark_both_wrong, version_id?}` | SDS path; resolve body proposed |
| Explanations | `GET /why-not/{kind}/{id}` (recorded runner-up, no model call); graph paths returned through `GET /evidence/{kind}/{ref}` | SDS |
| Briefs | `GET /briefs`, `POST /briefs` `{event_id \| project_id}`, `GET /briefs/{id}`, `POST /briefs/{id}/feedback` (section ratings) | SDS |
| Commitments | `GET /memory/commitments`, `POST /memory/commitments/{id}/confirm`, `PATCH /memory/commitments/{id}`, `POST /memory/commitments/{id}/not-mine` | **Proposed** (under the SDS `/memory` group) |
| Corrections | `POST /memory/corrections/{id}/undo` (within 10 minutes, REQ-4.7-17) | **Proposed** |
| Connections | `/connections/{provider}/start`, `/callback`, `/sync`, `/reauthorize`, `/disconnect` for `google_drive` and `gmail` (SDS lifecycle); `GET /connections/drive/picker` (Picker config), `POST /connections/drive/picker` `{file_ids, authority_tag?}`, `GET/PUT /connections/gmail/labels` | SDS lifecycle; picker and labels proposed sub-routes |
| Webhooks | `POST /webhooks/google` (Calendar and Drive channel notifications, channel token verified), `POST /webhooks/pubsub` (Gmail, OIDC JWT verified); both deduplicate by delivery id and only enqueue a sync | SDS |
| Uploads | `.eml` accepted by `POST /documents`; `authority_tag` on upload | A17, REQ-4.3-17 |

**Queues.** MVP 2 adds the Celery queues `graph` (Neo4j projection and reconciliation) next to `ingestion`, `extraction`, `embedding`, `projection` and `connectors` (SDS §10); the re-embed backfill runs on `embedding`.

**New outbox events:** `entity.created/merged/unmerged`, `relationship.version_created`, `conflict.opened/resolved`, `commitment.changed`, `brief.generated/outdated`, `source.connection_changed` for Drive and Gmail. Payloads carry IDs and enums only, never content.

### 7.4 Neo4j projection (summary)

- **Capability flag** `capability.graph` (off by default in the `memory` profile, on in `world-model`).
- **Labels and relationships** as in the main plan's *Derived stores*; MVP 2 projects `Person`, `Organization`, `Project`, `Course`, `Event`, `Document`, `Topic`, `Commitment` and the relationships `WORKS_ON`, `MEMBER_OF`, `SUPERVISES`, `ATTENDS`, `ORGANIZES`, `HAS_DEADLINE`, `MENTIONS`, `ABOUT_TOPIC`, `EVIDENCED_BY`, `OWES`, `SUPERSEDES`. Goal/milestone/task labels wait for MVP 3.
- Every node and edge carries `canonical_id`, `user_id`, `row_version`, `claim_status`; superseded edges are kept for history; default traversals filter `claim_status = 'current'`.
- **Writes only from the projector**; agents and retrievers read through `GraphRepository`, which injects `$user_id`.
- **Fallback**: when Neo4j is down or the flag is off, the graph retriever uses a bounded PostgreSQL recursive CTE over `relationships` (≤ 2 hops) and projections queue. Answers mark the graph retriever with the flag `graph_unavailable` in the evidence package (SRS REQ-4.8-09, SDS §5.1.5, TC-4.8-04).

---

## 8. Work breakdown and commit plan per module

Each epic lists: **objective · depends on · lane · size · build · done when · commits**.

- **Commits** are the planned squash commits to `main`, one per module, each with its tests (§13).
- **Sizes** are rough relative estimates: S = small, M = medium, L = large.
- Every epic finishes with an evidence commit `docs(mvp2): record <epic> evidence`, which adds `mvp2/evidence/<epic>.md` and updates [§16](#16-status-tracker).

### Phase 0 — Close-out and decisions

**G1 — MVP 2 decisions and accounts** · depends: — · lane: all · S

- Build: resolve the open rows of §2.2 (D-10 to D-16, OI-11, A13–A27; D-07 and E-06 are already decided); create the §2.3 accounts and keys; record the two-member ownership of §3 in §16; add lanes **B** and **X** to `.github/ISSUE_TEMPLATE/epic.yml`; open one GitHub epic issue per epic in §8 with the `mvp:2` label and its SRS requirement IDs.
- Done when: the decision record rows are signed and the accounts exist.
- Commits:
  - `docs(mvp2): record MVP 2 decisions`
  - `chore(repo): add extension lane and MVP 2 labels to issue templates`

**C1 — MVP 1 model work carried into MVP 2** · depends: MVP 1 tagged `mvp1` (Phase 4, MC8) · lane M (Rayyan) · M

- Build: the five items in §2.1 — claim recall (M9, prompt v3 and the 9B comparison), confirm the c022 guard with a Qwen run of DEV-01 condition C, the embedder decision (M10), the F8 hand-off (double-scoring, licence review, model revisions), and a real-model run of the MC7 injection suite.
- Done when: each deviation recorded at MVP 1 sign-off is closed with measured numbers or re-accepted in the MVP 2 readiness record. **MVP2 9 can't be signed before that.**
- Commits (in `mvp1/`, following the MVP 1 plan's rules):
  - `feat(extraction): add prompt v3 for claim recall`
  - `docs(eval): confirm DEV-01 c022 guard with the tuned model`
  - `docs(eval): record embedder decision and re-run baseline`
  - `docs(eval): sign provisional model selection hand-off`

### Phase 1 — MVP 2 foundations

**F11 — Mock Gmail, Drive and Picker providers** *(added, A15)* · depends: MVP 1 F9 · lane P · M

- Build, in `tools/mock-providers/`:
  - Gmail v1 subset: `users.labels.list`, `users.messages.list` (with `labelIds`, `q=newer_than:`), `users.messages.get` (`format=full`, `metadata`), `users.history.list` (history types, `labelId`), `users.watch`/`stop`; a fake Pub/Sub push sender with signed JWTs for webhook tests;
  - Drive v3 subset: `files.get`, `files.export`, `files.get?alt=media`, `changes.getStartPageToken`, `changes.list`, `changes.watch`, `channels.stop`; picked-file visibility (an unpicked file returns 404 under `drive.file`);
  - a Picker stub page for Playwright that returns chosen file IDs;
  - fault injection extended: Gmail history 404 (`cursor_invalid`), quota 429/403 `rateLimitExceeded`, Drive export > 10 MB (`exportSizeLimitExceeded`), 403 on unshare, trashed/removed changes, duplicate push deliveries, forged JWTs;
  - `/_admin/changes` accepts Gmail and Drive timeline steps.
- Done when: the SDK contract suite runs against the Gmail and Drive mocks for every fault scenario; fixtures load from a DS4 world.
- Commits:
  - `feat(mockprov): add mock Gmail v1 provider with history and fault injection`
  - `feat(mockprov): add mock Drive v3 provider with changes and exports`
  - `feat(mockprov): add Picker stub and signed push sender`
  - `test(connectors): extend SDK contract suite to Gmail and Drive`

**F12 — World generator: email, Drive and meeting renderers** *(added, A16)* · depends: MVP 1 F4 · lane D · L

- Build, in `tools/world-generator/`:
  - email thread builder from the ledger (headers, quoting, signatures, forwarding with shared `origin_fingerprint`), Gmail resource renderer and `.eml` renderer;
  - Drive renderer (file resources, native-doc exports, revisions, picked/unpicked flags, trash/unshare/restore timeline);
  - meeting-scenario builder with counterfactual variants and gold (§5.4);
  - gold builders for identity pairs, relations, conflicts, forgetting, longitudinal and reranking (§5.6);
  - consistency checks for the new parts (§5.7 extra audit checks);
  - the seeding tool for synthetic Google test accounts (A27), with its own OAuth client and a refusal to run against any account not listed in a local allow-list.
- Done when: the same seed reproduces the same email and Drive output (stable hashes); every gold item resolves to evidence; DEV-01 renders end to end.
- Commits:
  - `feat(worldgen): add email thread builder and Gmail and EML renderers`
  - `feat(worldgen): add Drive file, export and change renderers`
  - `feat(worldgen): add meeting scenarios with counterfactual variants`
  - `feat(worldgen): add identity, relation, conflict and forgetting gold builders`
  - `feat(worldgen): add seeding tool for synthetic Google test accounts`

**DS4 — MVP 2 worlds** · depends: F12, C1 (embedder decided) · lane D · L

- Build: run the pipeline for DEV-03 and VAL-02 (all sources, English only) and add Gmail/Drive/meeting parts to DEV-01, DEV-02 and VAL-01; generate the TEST worlds' new parts and hand them to the supervisor encrypted; audit; DVC push.
- Done when: §5.2–5.5 counts are met, audits signed, tag `datasets-mvp2-v0.1.0`.
- Commits:
  - `data(datasets): add Gmail, Drive and meeting parts to DEV-01, DEV-02 and VAL-01`
  - `data(datasets): add DEV-03 world spec, manifest and audit`
  - `data(datasets): add VAL-02 world spec, manifest and audit`

**DS5 / DS6 — Gold sets** · depends: DS4 · lane D (+M for spans, +E/I for meeting gold) · M

- Done when: the §5.6 sizes are met, 20% double-annotated where listed, agreement recorded.
- Commits:
  - `data(datasets): add identity and relation gold`
  - `data(datasets): add meeting, conflict, forgetting, longitudinal and reranking gold`
  - `data(datasets): extend extraction gold with email spans`

**F13 — Evaluation harness for MVP 2** *(added, A16, A18)* · depends: MVP 1 F10, DS4 (DEV-01 first) · lanes E/I + D · M

- Build, in `eval/`:
  - world loader replays Gmail and Drive timelines through the mock providers with the simulated clock;
  - condition flags `C-graph` and `C-temporal` (A18);
  - scorers: `identity.py` (E04: pairwise P/R/F1, B-cubed, false-merge rate), `graph.py` (E05), `conflicts.py` (E11, with the "newest wins" baseline), `forgetting.py` (E10, obsolete-use rate, false-premise correction), `longitudinal.py` (E09), `rerank.py` (E15), `trust.py` (E16, trust calibration from convincing ratings), `why_not.py` (REQ-4.10-05 Why-not check, not E30: every Why-not resolves to a recorded runner-up or version and made no model call), `brief.py` (E21: contextual correctness, traceability, source P/R, commitment F1, change recall, contradiction recall, missing-access correctness, timing);
  - permission counterfactual runner for label/file/disconnect variants (E13);
  - `eval_runs` rows record dataset `datasets-mvp2-*`, graph flag and identity policy version;
  - nightly job on the DEV subset switched **on** (it was on demand in MVP 1); **weekly validation suite** from MVP 2 (main plan, *Harness implementation*).
- Done when: DEV-01 with Gmail and Drive replays deterministically; each scorer scores an oracle 1.0 and a stub 0 on DEV-01; the nightly and weekly jobs run.
- Commits:
  - `feat(eval): replay Gmail and Drive timelines through mock providers`
  - `feat(eval): add identity, graph, conflict and forgetting scorers`
  - `feat(eval): add brief scorer and permission counterfactual runner`
  - `feat(eval): add C-graph and C-temporal conditions`
  - `ci(eval): enable nightly DEV regression and weekly validation run`

**MVP2 0 — UX design for MVP 2 screens** · depends: — · lane E · S

- Build: wireframes (added to `mvp1/docs/web/wireframes.md`) for: Connections (SRS Table 12's MVP 2 screen, added to the navigation: Drive Picker with authority tag, Gmail label selection with privacy explanation, sync status per source, three disconnect choices for Drive and Gmail), People (entity page: aliases with their sources, relationships with current/former, merge history, Unmerge), Identity review ("Same person / Different people / Not sure"), Conflicts (ConflictCard), Commitments (confirm owner/date, Not mine, awaiting others), Brief (sections, citations, `missing_access`, outdated banner, Regenerate, section usefulness 1–5, "Something missing?"), the Why/Why-not panel in chat with graph paths.
- Done when: the wireframes are reviewed by the team.
- Commits:
  - `docs(web): add MVP 2 wireframes`

**AU1 — Google Sign-In** *(moved from MVP 1, SDS review decision OI-08; ADR 008)* · depends: — · lane B · S · SRS REQ-4.1-15 · test TC-4.1-07

- Build, in `auth/` (C03):
  - `POST /auth/google`: OpenID Connect authorization-code flow with PKCE, `openid email profile` scopes only; validate the ID token (issuer, audience, expiry, nonce, `email_verified`);
  - a separate identity table (§7.2 `google_identity`) keyed on the Google `sub`; a new account goes through the same consent screens as email sign-up; linking to an existing email account requires reauthentication;
  - sign-in grants **no connector scope or token**: Calendar, Drive and Gmail still start from Sources with their own incremental consent (separate OAuth client configuration or separate grant);
  - mock identity provider in `tools/mock-providers/` (OIDC discovery, JWKS, signed ID tokens) for CI and Playwright;
  - Sign-in screen gains "Continue with Google"; Settings shows the linked identity and an unlink option (only when a password exists).
- Done when: TC-4.1-07 passes against the mock IdP (account signed in and linked, no connector scope granted, Sources unchanged); forged, expired and wrong-audience ID tokens are rejected; the isolation suite covers the new routes; staging proof with a synthetic Google account.
- Commits:
  - `feat(mockprov): add mock OIDC identity provider`
  - `feat(db): add linked Google identities`
  - `feat(auth): add Google Sign-In separate from connector authorization`
  - `feat(web): add Continue with Google and linked identity settings`

### Phase 2 — MVP 2 epics

**MVP2 1 — Backend-owned identity resolution (C14)** · depends: MVP1 4–6 · lane B · L · SRS REQ-4.8-01 to -07, REQ-4.8-12 · tests TC-4.8-01 to -03, TC-4.8-05, TC-4.8-06

- Build, in new `identity/`:
  - migration `identity` with the A20 backfill (MVP 1 entity IDs unchanged);
  - mention intake from extraction proposals, calendar attendees, email headers, Drive owners and (later) extension observations — **raw observations only**;
  - blocking keys (normalized email, token-sorted name key, alias, login) and features (`email_exact`, `email_domain_match`, `name_jw`, `token_overlap`, `context_overlap` within 60 days, `role_account`, `source_type`, `conflicting_attribute`) with `rapidfuzz`;
  - the main plan's provisional logistic score and the **per-source policy table** (Browser, Gmail/Calendar, Contacts, GitHub/Jira, LLM extraction), loaded from `config/identity/policy-v1.yaml` and recorded as `policy_version` on every candidate;
  - `is_self` handling for "I", "me" and the user's own names and addresses;
  - merges as append-only `identity_decisions` plus `entity_redirects`; reads follow redirects;
  - **unmerge**: delete the redirect, restore alias ownership, re-point facts/relationships/commitments, re-project through the outbox;
  - review queue API and screens (§7.3); "Not sure" keeps separate with a 30-day re-ask suppression; review items **count toward the insight budget** (REQ-4.8-05): each item is recorded as an insight-feed item now, so MVP 3's budgets (C24) count it without a migration;
  - **person view and delete** (REQ-4.8-12): `GET /entities/{id}` shows aliases, sources, relationships and merge history; deleting a person cascades through facts, relationships, commitments, candidates, Chroma and Neo4j through the deletion orchestrator (C34), verified with zero residue (TC-4.8-05);
  - **no free-form person summary** anywhere (REQ-4.12-14): the entity page shows only cited attributes and relationships.
- Done when:
  - E04 on DEV `identity_gold`: **false-merge rate ≤ 2%** (provisional, calibrated on VAL in MVP2 9) and pairwise F1 ≥ 0.85; name-exact baseline reported;
  - role accounts never auto-merge; display name alone never merges for Gmail/Calendar; LLM-extracted names never auto-merge without an exact email;
  - property test: merge → unmerge restores every reference and the graph equals the pre-merge graph;
  - cross-user: candidates never cross users (isolation suite).
- Commits:
  - `feat(db): add entity aliases, identity candidates, decisions and redirects`
  - `feat(identity): add mention intake, blocking and features`
  - `feat(identity): add scoring and per-source merge policy`
  - `feat(identity): add merge redirects and reversible unmerge`
  - `feat(api): add identity review and entity endpoints`
  - `feat(web): add people pages and identity review`
  - `test(eval): add entity resolution evaluation E04`

**MVP2 2 — Conflict and temporal relationship policy (C11–C13)** · depends: MVP2 1 · lane B · L · SRS REQ-4.7-09, REQ-4.7-11, REQ-4.7-16, REQ-4.7-17, REQ-4.3-17, REQ-4.8-07 · tests TC-4.3-07, TC-4.7-07, TC-4.8-03

- Build, in `world_state/` (split from `memory/world_state.py`, behaviour-preserving first):
  - the **full** global conflict hierarchy in the SRS authority order (REQ-4.7-09: user correction; authoritative issuer or system of record; direct participant; newer evidence of equal authority, for time-sensitive claims only; independent corroboration; older evidence; derived inference), each decision recording its **selection reason code**, and the main plan's deterministic algorithm (steps 1–8), extending MVP 1's subset: `direct_participant`, newer-equal-authority for time-sensitive claims only, independent corroboration, `CORRECTION_CHALLENGED_BY_AUTHORITY`, `BELOW_USER_CONFIRMED(_MINOR)`, material-claim detection;
  - the **authority map** as versioned configuration (`config/authority/map-v1.yaml`): syllabus/course documents, calendar organizer copy, the user for preferences; Drive authority tag from pick time; **authoritative tag on uploads** (REQ-4.3-17): the tagged document wins equal-rank conflicts with a recorded reason (TC-4.3-07);
  - **origin independence**: `origin_fingerprint` from message ID, thread root and quoted-content hash for email; from file ID for Drive; forwarded and quoted copies share a fingerprint and don't count as independent;
  - `relationships` and `relationship_evidence` with ownership ("Ali's supervisor" is owned by Ali), `rel_status` current/former/possible, append-only versions;
  - conflict groups with `conflict.opened/resolved` events;
  - dependents re-evaluated on change (briefs outdated, suggestions withdrawn);
  - equal-rank conflicts for stable claims are kept **disputed** with both versions;
  - **undo a correction within 10 minutes** (REQ-4.7-17): restores the previous version, re-projects, and marks briefs that used it outdated (TC-4.7-07).
- Done when:
  - E11 on DEV planted conflicts: recall ≥ 0.8, correct current selection ≥ 0.9, and better than the "newest wins" baseline;
  - **no silent overwrite** (100%): every replaced current value has a reason code and stays queryable;
  - historical traversal and dispute tests pass; a user correction is never demoted by passive evidence;
  - forwarded duplicates don't raise `independent_support_count`.
- Commits:
  - `refactor(memory): move world-state logic into world_state package`
  - `feat(world_state): add global conflict hierarchy and authority map`
  - `feat(world_state): add origin independence and corroboration`
  - `feat(db): add relationships, relationship evidence and conflict groups`
  - `feat(world_state): add relationship versions with ownership`
  - `test(eval): add conflict evaluation E11 against newest-wins baseline`

**MVP2 3 — Neo4j as a rebuildable projection (C15)** · depends: MVP2 1–2 · lanes B (projection) + P (infra) · M · SRS REQ-4.8-08 to -11, OTH-06 (ADR 006) · tests TC-4.8-04, TC-4.3-06

- Build:
  - Compose `world-model` profile with Neo4j 5 Community (§10.2);
  - `GraphRepository` (official Python driver) — the **only** place Cypher lives; it injects `$user_id`; CI lint fails on Cypher strings elsewhere;
  - constraints (`canonical_id` unique per label) and `user_id` indexes;
  - graph projector consuming entity, relationship, fact, commitment, document and deletion events on its own Celery queue `graph` (SDS queue name); version checks against `projection_status`;
  - nightly per-user reconciliation of **both** derived stores (REQ-4.8-10): the Chroma index (MVP 1 already has `reconcile_user`, `rebuild_user` and the `reconciliation_runs` table, run on demand; MVP 2 schedules them nightly) and, when enabled, Neo4j, compared with canonical IDs and versions; repair missing or stale items, delete orphans, record a drift metric per store, and alert when drift exceeds 0.5% (provisional) or any orphan belongs to deleted data (a sixth MC6 alert rule); and full rebuild/backfill (`autonoetic-admin backfill --store neo4j`); the same backfill command **re-embeds** Chroma when the embedding model changes (`--store chroma --reembed`, REQ-4.8-11, M10), recording the model version on every vector (ADR 007);
  - PostgreSQL fallback traversal (§7.4);
  - deletion coordinator and E12 verification extended to Neo4j.
- Done when:
  - **Neo4j-off ingestion**: with Neo4j stopped, uploads, syncs and answers succeed and projections queue; when it starts, the backlog drains and reconciliation reports zero drift;
  - full rebuild from PostgreSQL equals the incremental graph (node/edge sets by `canonical_id` and `row_version`);
  - tenant-filter lint passes; every returned ID is revalidated in PostgreSQL; the isolation suite covers Neo4j;
  - E12 = 0 including Neo4j.
- Commits:
  - `chore(infra): add Neo4j to the world-model Compose profile`
  - `feat(graph): add tenant-scoped graph repository and Cypher lint`
  - `feat(projection): add Neo4j projector with version checks`
  - `feat(projection): add graph reconciliation, rebuild and backfill`
  - `feat(retrieval): add PostgreSQL graph fallback traversal`
  - `feat(deletion): add Neo4j to deletion cascade and verification`
  - `test(security): extend isolation suite to Neo4j`

**MVP2 4 — Selected Drive integration (C31)** · depends: MVP1 7, F11 · lane P (screens with E) · M · SRS REQ-4.5-01 to -05 · tests TC-4.5-01, TC-4.5-02

- Build, in `connectors/google_drive/`:
  - provider-verification checklist `docs/connectors/google-drive-checklist.md` (exact scope, Picker requirements, export limits, change and watch semantics), **before code**;
  - incremental authorization adding `drive.file` to the existing Google connection;
  - Picker in the web app (API key restricted by referrer; the app ID set so picked files are granted to the app); `POST /connections/drive/picker` with optional authority tag;
  - initial fetch of picked files only; native-doc export (Docs → DOCX, Sheets → CSV text); `too_large` for oversized exports;
  - change cursor (`startPageToken` → `changes.list`), 15-minute polling (push channels in MVP2 11);
  - versioning by provider checksum or exported-content hash → `document_version` n+1 → supersession as for uploads;
  - trashed/removed → provider deletion propagation (no user tombstone, so a restored file re-ingests); 403/404 → `permission_lost` for that item;
  - three disconnect choices for Drive (Stop Collection, Stop and Exclude, Stop and Delete);
  - sync status UI.
- Done when: fixture tests pass for Picker selection, export > 10 MB, doc edited (new version), trashed, unshared, restored, change-token continuity; an unpicked file is never fetched (asserted against the mock's request log); the **staging proof** with a synthetic test account is recorded.
- Commits:
  - `docs(connectors): add Google Drive provider checklist`
  - `feat(drive): add drive.file connect flow and Picker selection`
  - `feat(drive): add picked-file fetch, export and versioning`
  - `feat(drive): add change cursor sync, trash and permission-loss handling`
  - `feat(web): add Drive picker, authority tag and sync status`
  - `test(drive): add fixture scenarios and staging proof`

**MVP2 5 — Registered-test Gmail integration (C31)** · depends: MVP1 7, F11 · lane P (extraction with M, screens with E) · L · SRS REQ-4.5-06 to -13, SAFE-07 · tests TC-4.5-03 to TC-4.5-06

- Build, in `connectors/gmail/` and new `email/`:
  - provider-verification checklist `docs/connectors/gmail-checklist.md` (scope class, Testing-mode 7-day expiry, 100-test-user cap, quota units, watch/Pub/Sub, history semantics), **before code**;
  - incremental authorization adding `gmail.readonly`; the consent screen explains labels before connecting;
  - label selection (recommended: a dedicated "Autonoetic" label); **only messages with a selected label are fetched — enforced in the connector and tested**;
  - initial sync: `messages.list?labelIds=…&q=newer_than:90d` (provisional), cap 2,000; `messages.get?format=full`;
  - email normalization shared with `.eml` uploads: MIME walk, HTML → text, quoted-reply and signature stripping, thread reconstruction by `threadId`/`References`; headers → raw identity observations; body → chunks; attachments **off** by default (toggle: PDF/DOCX/TXT ≤ 10 MB);
  - incremental sync with the history cursor filtered to selected labels; history 404 → budgeted full resync;
  - label removed → item `excluded` immediately, deleted after 30 days unless re-labelled (provisional); `messageDeleted` → deletion propagation;
  - quota throttling with Redis token buckets per account; `Retry-After` honoured;
  - email as the most hostile input class: provenance tags, the injection detector, flagged excerpts can't be the sole support for anything;
  - `.eml` upload fallback (A17);
  - weekly reauth UX for Testing mode (warning 24 h before the recorded expiry; `reauth_required` without data loss).
- Done when: fixture tests pass for history continuity, 404 resync, label add/remove, quota throttling, injection emails, thread reconstruction, `.eml` parity with Gmail (the same message gives the same chunks and observations); an unselected-label message is never fetched; the **staging proof** with a synthetic test account is recorded, including the 7-day expiry.
- Commits:
  - `docs(connectors): add Gmail provider checklist`
  - `feat(gmail): add gmail.readonly connect flow and label selection`
  - `feat(email): add MIME parsing, quote and signature stripping and threads`
  - `feat(gmail): add label-restricted initial and history sync`
  - `feat(gmail): add label removal, deletion and quota handling`
  - `feat(ingestion): accept EML uploads as the email fallback`
  - `feat(web): add Gmail connection, label selection and reauth notices`
  - `test(gmail): add fixture scenarios, injection emails and staging proof`

**MVP2 6 — Hybrid retrieval and explanations (C16, C17)** · depends: MVP2 1–5 · lanes E/I + M · L · SRS REQ-4.9-03, REQ-4.9-05, REQ-4.10-05 to -07 · tests TC-4.9-08, TC-4.10-03, TC-4.10-04

- Build:
  - query understanding: entity mentions → identity lookup (`entity_hints`), following redirects;
  - **graph retriever**: Cypher ≤ 2 hops from `entity_hints` with typed relationships, returning canonical IDs and paths (PostgreSQL fallback when degraded);
  - structured retriever extended to relationships, commitments and Drive/Gmail-derived facts;
  - fusion: RRF (k = 60) over structured, keyword, semantic and graph, then the tier weight; reranker only if it meets the main plan's bar (+0.03 nDCG@10 at ≤ 300 ms p95);
  - **independence grouping** by `origin_fingerprint`;
  - evidence package v2 (main plan schema): `source_type`, authority, reliability, freshness, independence group, retrievers, slots, conflicts, blocked counts;
  - disclosures in answers: missing access, stale, conflicting;
  - **Why**: evidence per claim, selection reason codes, graph path ("Ali → SUPERVISES → FYP → HAS_DEADLINE → 12 Dec") with evidence per edge;
  - **Why-not** (bounded): only when a runner-up exists in the recorded scores or a superseded/disputed version exists; rendered from recorded data, never from free LLM reasoning;
  - **injection-flagged evidence** is shown with a warning in citations and graph paths and is never the sole support (REQ-4.10-07, TC-4.10-04);
  - `GET /why-not/{kind}/{id}`, graph paths through `GET /evidence/{kind}/{ref}`, and the chat panel;
  - Why-not makes **zero model calls** (TC-4.10-03).
- Done when:
  - E06 on DEV: C ≥ C−graph and C ≥ B; Recall@10 ≥ 0.85 kept (provisional); the retrieval ablation is reported;
  - E08 grounded ≥ 90%, unsupported ≤ 5% on cross-source cases (provisional);
  - **E13 = 0** on every permission counterfactual (unselected label, unpicked file, Stop and Exclude, other user);
  - every path and citation in an explanation resolves and is eligible;
  - graph-down fallback answers correctly with the `graph_unavailable` flag.
- Commits:
  - `feat(retrieval): add entity hints and graph retriever with fallback`
  - `feat(retrieval): add hybrid fusion and independence grouping`
  - `feat(evidence): add evidence package v2 with disclosures`
  - `feat(answers): add Why and bounded Why-not explanations`
  - `feat(web): add explanation panel with graph paths`
  - `test(eval): add retrieval ablation and permission counterfactuals`

**MVP2 7 — Commitments and contradiction review** · depends: MVP2 2, 5–6 · lanes E/I + M · M · SRS REQ-4.11-07, REQ-4.19-03, REQ-4.12-08/09 · tests TC-4.11-05, TC-4.12-03

- Build:
  - migration `commitments_full` (A21); commitment proposals from documents and email with `owner_confidence`; owner uncertain → `uncertain = true`, never assigned silently;
  - owner/deadline confirmation (a confirmation point); "Not mine" and "awaiting others" for third-party owners; **no reminders, no contact with third parties**;
  - ConflictCard from conflict groups: versions with value, source, authority, time and evidence; current selection and reason code; actions keep / choose other / mark both wrong → the choice becomes a `user_correction`;
  - Commitments and Conflicts screens.
- Done when: commitment F1 ≥ 0.7 on DEV (provisional; owner, action, due); **no reminder or suggestion for an unconfirmed-owner commitment**; third parties never contacted (asserted: no outbound call exists); planted-conflict recall ≥ 0.8 on DEV; resolving a card creates a user-confirmed version with history kept.
- Commits:
  - `feat(db): complete commitments with owners, precision and evidence`
  - `feat(commitments): add extraction, owner confirmation and third-party handling`
  - `feat(conflicts): add conflict cards and resolution as user correction`
  - `feat(web): add commitments and conflicts screens`
  - `test(eval): add commitment extraction and contradiction review tests`

**MVP2 8 — Meeting/project preparation (C18) and agent guardrails (C19–C21)** · depends: MVP2 4–7, M12–M13 · lane E/I · L · SRS REQ-4.12-01 to -17, REQ-4.22-08 to -12, QUAL-04, PERF-04 · tests TC-4.12-01 to TC-4.12-07, TC-4.22-04, TC-4.22-05

- Build, in new `briefs/`, as a **typed pipeline** (ADR 005, A22) following the main plan's 12-step processing sequence:
  1. authorize sources per purpose (none allowed → refuse with a reason);
  2. resolve the meeting: event, organizer, attendees → canonical entities; linked project by explicit link, shared `WORKS_ON` or `MEMBER_OF` of ≥ 2 participants (`MEMBER_OF` from Gate 4 decision D4, 2026-12-25), or keyword match, each with a confidence; unresolved → organise by participants and ask "Which project is this meeting about?";
  3. previous-meeting window (series instance, or ≥ 50% participant overlap and same project within 60 days; else 30 days);
  4. slot retrieval (`meeting`, `participants`, `project_state`, `changes_since_last`, `commitments`, `deadlines`, `documents`, `open_questions`);
  5. change detection from fact versions created in the window (before → after);
  6. commitments from threads and notes in the window plus the table;
  7. contradiction check against conflict groups;
  8. sufficiency (`meeting` + (`project_state` or `documents`)); insufficient → minimal brief with explicit gaps;
  9. generate `MeetingBrief v1` (schema validator: every item except `questions` with `reason = missing_evidence` has ≥ 1 evidence ID); model failure → template brief from structured slots;
  10. ground: unsupported items removed, retry once, then keep only structured sections;
  11. deliver: manual "Prepare me" immediately; **background trigger** (REQ-4.12-01) pre-generates for events in the next 24 h with ≥ 1 other participant or a linked project and no viewed brief; delivery at T−2 h via Suggestion v0 (A19), in-app only;
  12. feedback: section usefulness 1–5, citation relevance, convincing, "Something missing?".
  - **Change trigger**: a new fact version, document version or email in a thread whose participants overlap the meeting, within 72 h before the event → regenerate and mark the old brief `outdated`;
  - `missing_access` always lists unconnected, disconnected or excluded sources and their effect;
  - **works with Calendar and uploads only** (REQ-4.12-15, TC-4.12-05): with no Drive or Gmail, the brief is complete and `missing_access` says what was not connected;
  - **no free-form person summary** (REQ-4.12-14): participants show only cited role, relationship and open items;
  - each brief records **status** generated / viewed / outdated, the run id and the configuration version (REQ-4.12-17);
  - section ratings through `POST /briefs/{id}/feedback`;
  - **agent guardrails** in new `agents/` (REQ-4.22-08 to -12): role registry capped at three, tool allow-lists raising `ToolNotAllowed`, immutable run context, run limits (12/20 steps, 10/16 model calls, 30/120 s interactive/background), PostgreSQL checkpointer with resume (LangGraph); the brief pipeline uses the same run record and limits but no agent;
  - Brief screen and "Prepare me" from Calendar events and project pages.
- Done when, on DEV meeting gold (E21):
  - every brief item is grounded (schema-enforced) and traceability ≥ 90% (provisional);
  - contextual correctness ≥ 80% and ≥ +10 pp over B (provisional);
  - change recall ≥ 0.8; contradiction recall ≥ 0.8; participant identity accuracy ≥ 0.9 with false merges ≤ 2%;
  - changed-date and missing-access counterfactuals behave as gold; **permission enforcement = 0** items from a disallowed source (hard gate);
  - p95 generation < 30 s (provisional).
- Commits:
  - `feat(db): add meeting briefs and brief item evidence`
  - `feat(briefs): add meeting resolution, window and slot retrieval`
  - `feat(briefs): add change detection, commitments and conflict questions`
  - `feat(briefs): add brief generation, grounding and template fallback`
  - `feat(briefs): add change-triggered regeneration and outdated briefs`
  - `feat(suggestions): schedule briefs at a fixed lead time`
  - `feat(web): add Prepare me and brief view with feedback`
  - `feat(agents): add role registry, tool allow-lists, run limits and checkpoints`
  - `test(eval): add primary workflow evaluation E21`

**MVP2 10 — Feedback reranking and trust calibration** *(added, A13)* · depends: MVP2 6 · lane E/I · M · SRS REQ-4.17-06, REQ-4.17-08, REQ-4.17-09, PERF-11 · tests TC-4.17-04, TC-4.17-05, TC-PERF-07

- Build: `query_signatures` (nearest centroid, cosine ≥ 0.85 provisional); Beta-smoothed weights `s = (pos − neg) / (pos + neg + 2)`; `score' = score_rrf × (1 + α·s)`, α = 0.3 (provisional); one-hop generalization; a negative weight never removes the only support for a required slot and **never affects eligibility**; trust aggregates `trust = (yes + 0.5·partial + 1) / (n + 2)` per user and explanation type; nightly aggregate recomputation; undo within 10 minutes.
- Done when: E15 relevance@5 +10% on DEV reranking pairs with correctness unchanged on a control set; the reranker adds **≤ 300 ms** (PERF-11, TC-PERF-07); "not convincing" leaves retrieval weights unchanged (main plan QA case 3); duplicate feedback is idempotent.
- Commits:
  - `feat(feedback): add query signatures and relevance reranking`
  - `feat(feedback): add explanation trust aggregates`
  - `test(eval): add feedback reranking evaluation E15`

**MVP2 11 — Staging environment and push channels** *(added, A14)* · depends: MVP2 4–5 (live proof needs D-13 / TBD-1) · lane P · M · SRS REQ-4.2-18, REQ-4.2-19, REQ-4.5-09 (High) · test TC-4.2-07

- Build: staging Compose project with Caddy (automatic TLS) on the VM; secrets with SOPS + age; webhook routes `POST /webhooks/google` and `POST /webhooks/pubsub` with verification (Calendar/Drive channel token compared in constant time; Gmail Pub/Sub JWT audience and issuer checked; delivery-id deduplication; REQ-4.2-18: an invalid signature returns **401** with a security audit event, and an unknown channel returns **404** and sends a `channels.stop` request), built and tested against the mock providers **in every environment**; `push_channels` table; `ensure_push_channel` for Calendar and Drive; Gmail `watch` on selected labels; channel renewal scan on the scheduler (stop the old channel only after the replacement succeeds); push enqueues incremental sync, **polling stays on as the fallback** and hourly reconciliation catches missed pushes; runbooks for channel renewal failure and weekly Gmail reauth.
- Done when: in staging, an edit to a synthetic account's calendar, picked Drive file and labelled email each reaches the app within the provisional lag target through push; a forged webhook is rejected and audited; a lost push is caught by reconciliation; renewal is shown working on a short-expiry test channel.
- Commits:
  - `chore(infra): add staging Compose project with Caddy and SOPS secrets`
  - `feat(connectors): add webhook verification and push channel renewal`
  - `feat(gmail): add Pub/Sub watch for selected labels`
  - `docs(runbooks): add channel renewal and Gmail reauth runbooks`

### Phase 3 — Readiness

**MVP2 9 — Demonstrate Primary Workflow Readiness (Gate 4, mid-defense)** · depends: MVP2 1–8, 10 (or its recorded cut), 11 (or its recorded cut), AU1, DS4–DS6, F13, C1 · both members · M · Test Plan §6.3 Table 10

- Build:
  - the deterministic cross-source demonstration (§1) as `eval/autonoetic_eval/demonstration_mvp2.py`, through the real API and workers with scripted models (and `--model gateway` for the real ones), including Neo4j stopped mid-run and the Gmail Stop-and-Exclude step;
  - the MVP 2 evaluation report: A, B, B′, C, C−graph, C−temporal on DEV and VAL worlds (VAL for calibration only; **no locked-test access**), with E04, E05, E06, E07, E08, E09, E10, E11, E12, E13, E15, E21, E26, E28, E29, plus E16 and the REQ-4.10-05 Why-not check as development measurements (reported, targets set at MVP 5); the weekly validation suite has run from W9;
  - the closure of the MVP 1 deviation (claim F1 and DEV-01 c022, OI-09) reported with M9's numbers;
  - every MVP 2 test case in the Test Plan (§12) passing, with the run ids;
  - **calibration on VAL** of identity bands and conflict parameters, recorded as `policy-v1.1` (provisional until the MVP 5 freeze);
  - the registered-test connector proofs (Drive and Gmail staging records);
  - a screen-recorded demonstration;
  - the milestone review record `mvp2/evidence/primary-workflow-readiness.md`.
- Done when: every §12 row has evidence and every safety invariant equals zero.
- Commits and tags:
  - `test(eval): add MVP 2 demonstration scenario`
  - `docs(eval): add MVP 2 evaluation report`
  - tag `mvp2-rc1` → fixes → `docs(mvp2): record Primary Workflow Readiness` → tag `mvp2`

---

## 9. Dependency graph and order of work

```mermaid
flowchart LR
  G1 --> F11 & F12 & M0[MVP2 0]
  C1 --> DS4
  F12 --> DS4 --> DS56[DS5 / DS6]
  DS4 --> F13
  F11 --> D4[MVP2 4 Drive] & G5[MVP2 5 Gmail]
  I1[MVP2 1 Identity] --> I2[MVP2 2 Conflicts] --> I3[MVP2 3 Neo4j]
  I1 & I2 & I3 & D4 & G5 --> R6[MVP2 6 Hybrid retrieval]
  I2 & G5 & R6 --> C7[MVP2 7 Commitments and conflicts]
  D4 & G5 & C7 --> B8[MVP2 8 Briefs]
  R6 --> F10[MVP2 10 Reranking]
  D4 & G5 --> S11[MVP2 11 Staging and push]
  P4[MVP 1 model runs] --> C1
  T1[tag mvp1] --> R9
  G1 --> AU1[AU1 Google Sign-In]
  B8 & F10 & S11 & AU1 & DS56 & F13 & C1 --> R9[MVP2 9 Readiness]
```

**Order of work per member** (the two members work in parallel):

| Member (lanes) | Order |
|---|---|
| Zarsham Waleed (P, D, X) | G1 accounts → F11 → F12 → DS4 (DEV-02 first: it is the demonstration world) → MVP2 4 (Drive) → MVP2 5 (Gmail) → MVP2 3 infra (Neo4j Compose, isolation) → DS5/DS6 → MVP2 11; extension (X) only when these are on schedule |
| Muhammad Rayyan Faisal (B, M, E/I) | C1 (M9, M10, F8 hand-off) → MVP2 0 → AU1 → MVP2 1 → MVP2 2 → MVP2 3 projector → M11 → MVP2 6 → MVP2 7 → M12/M13 → MVP2 8 → MVP2 10 → F13 scorers (with D) → M14 |

**Where the lanes meet:**

- **MVP2 1–2:** identity and conflict rules (B) meet the email extraction (M) and the Gmail/Drive mocks and renders (P, D).
- **MVP2 6:** retrieval meets the graph and both new connectors.
- **MVP2 8:** everything meets the meeting gold and the brief model.
- **MVP2 9:** everything meets the audited DS4–DS6 worlds and the staging proofs.

Until DS4 is ready, both members develop against **DEV-01 with Gmail/Drive** rendered by F12 (generated first), and the mock providers' hand-written smoke fixtures.

**Waves by project week** (SDS Table 23: MVP 2 = W8–W12; week numbers only). Under D-17 the wave-1 items that need no model (§2.5) start before MVP 1 Phase 4 is signed; C1 and every model-dependent item wait for MVP 1's model runs. If the close-out runs past the end of W7, the model-dependent waves shift and the cut order in §15 is applied to protect Gate 4:

| Week | Wave | Content | Exit |
|---|---|---|---|
| W8 | 1 | G1, C1 (M10 embedder decision first), F11, F12, MVP2 0, AU1, MVP2 1 (start) | Mocks serve a world; Google Sign-In on the mock IdP; identity merges/unmerges on MVP 1 data |
| W9 | 2 | MVP2 1 (finish), MVP2 2, MVP2 4, MVP2 5, DS4, M9, M11 | Drive and Gmail sync on mocks; conflicts across sources; DEV-03/VAL-02 audited; weekly validation starts |
| W10 | 3 | MVP2 3, MVP2 6, DS5/DS6, F13, MVP2 11 (webhook verification on mocks; staging if TBD-1 is met) | Hybrid retrieval with graph and fallback; scorers live; Drive/Gmail staging proofs |
| W11 | 4 | MVP2 7, MVP2 8, MVP2 10, M12, M13 | Briefs pass on DEV; agent guardrail tests green |
| W12 | 5 | MVP2 9, M14 | `mvp2-rc1`, evaluation on VAL, review, `mvp2` (Gate 4, mid-defense) |

If a wave slips by more than three working days, apply the cut order in §15 at once rather than compressing W12.

---

## 10. Docker, environments and CI

### 10.1 Environments in MVP 2

| Environment | MVP 2 use | Data | Providers |
|---|---|---|---|
| Local | Development | Synthetic worlds | Mock Google providers (Calendar, Gmail, Drive, Picker stub); polling only |
| Test (CI) | Automated tests | Fixtures | Mocks + testcontainers (PostgreSQL, Neo4j) |
| Staging | Connector proofs, push channels (D-13) | Synthetic Google test accounts only | Real Google (Testing mode), public TLS webhooks |
| Demo | Gate 4 demonstration | DEV-02 snapshot | **Offline path**: mock providers, no internet needed |

No pilot or production environment exists in MVP 2.

### 10.2 Compose profiles

`mvp1/infra/compose/compose.yaml` gains one profile and one optional service. Profiles stay additive.

| Profile | Services | When |
|---|---|---|
| `foundation` | postgres, redis, migrate, api, web | Unchanged |
| `memory` | foundation + chroma, worker, relay, scheduler | Unchanged; `capability.graph` off |
| **`world-model`** | memory + **neo4j** (optional, `capability.graph`), **graph-worker** (Celery, queue `graph`), sync worker for the selected real connectors (SRS Table 6, SDS §11.3) | Default for MVP 2 development |
| **`mocks`** | **mock-providers** (Calendar, Gmail, Drive, Picker stub) on `127.0.0.1:58090` | Offline development, demo |

**Neo4j service (Proposed):**

```yaml
  neo4j:
    image: neo4j:5.26-community           # pin the exact patch tag at implementation; record the digest at mvp2-rc1
    profiles: ["world-model"]
    environment:
      NEO4J_AUTH: neo4j/${NEO4J_PASSWORD:?set NEO4J_PASSWORD in mvp1/.env}
      NEO4J_server_memory_heap_initial__size: 512m
      NEO4J_server_memory_heap_max__size: 1g
      NEO4J_server_memory_pagecache_size: 512m
      NEO4J_dbms_usage__report_enabled: "false"
    ports:
      - "127.0.0.1:${NEO4J_HTTP_HOST_PORT:-57474}:7474"
      - "127.0.0.1:${NEO4J_BOLT_HOST_PORT:-57687}:7687"
    volumes: ["neo4jdata:/data"]
    healthcheck:
      test: ["CMD-SHELL", "cypher-shell -u neo4j -p \"$${NEO4J_AUTH#neo4j/}\" 'RETURN 1' || exit 1"]
      interval: 10s
      retries: 10
```

**Rules for Docker in MVP 2:**

- **Pinned images**, never `latest`; Chroma stays at `1.5.9` unless a tested upgrade is merged. Image digests are recorded in the evidence at `mvp2-rc1` (preparation for the MVP 5 freeze).
- **Autonoetic-specific host ports** bound to `127.0.0.1` only (Neo4j 57474/57687, mocks 58090), following MVP 1.
- **Least-privilege database logins** continue for PostgreSQL: the graph worker connects as `autonoetic_sync` (RLS per event user). Neo4j Community has no role-based access control, so there is one Neo4j credential, held only by the API and the graph worker, and tenant isolation rests on `GraphRepository` plus PostgreSQL revalidation (A25).
- **Separate queues** (SDS names) so a Neo4j outage never blocks chunk projection, parsing or sync: `ingestion`, `extraction`, `embedding`, `projection`, `graph`, `connectors`.
- **Resource budget for a 16 GB laptop** (approximate): PostgreSQL 0.5 GB, Redis 0.1 GB, API + web 1 GB, Chroma 1 GB, workers 1.5 GB, Neo4j 2 GB → about 6–7 GB, leaving room for the IDE and Ollama on the host. Developers who don't touch the graph use `memory`.
- **New `.env.example` keys**: `NEO4J_PASSWORD`, `NEO4J_*_HOST_PORT`, `AUTONOETIC_GRAPH_ENABLED`, `AUTONOETIC_GOOGLE_DRIVE_API_BASE`, `AUTONOETIC_GOOGLE_GMAIL_API_BASE`, `AUTONOETIC_GOOGLE_PICKER_API_KEY` (public, referrer-restricted), `AUTONOETIC_GOOGLE_PICKER_APP_ID`, `AUTONOETIC_GMAIL_PUSH_AUDIENCE`, `AUTONOETIC_GMAIL_INITIAL_WINDOW_DAYS`, `AUTONOETIC_GMAIL_MAX_INITIAL_MESSAGES`. No secret values in git; staging secrets in SOPS-encrypted files.
- **Windows**: Celery and all workers run only inside Docker (MVP 1 rule).
- `SETUP.md` gets a "World-model profile" section, and `docker compose ... --profile world-model up --build` is the documented MVP 2 command.

### 10.3 CI changes (`.github/workflows/`)

| Job | Change |
|---|---|
| `python` | Lint, type-check and test the new packages (`identity`, `world_state`, `briefs`, `email`, `feedback`, `connectors/gmail`, `connectors/google_drive`); **Cypher lint** (no Cypher outside `GraphRepository`) |
| `contract-drift` | Unchanged mechanism; covers the new contracts (`MeetingBrief v1`, ConflictCard, evidence package v2, identity and commitment schemas) |
| `isolation` | Adds a Neo4j testcontainer; the isolation suite covers Neo4j; SDK contract suites run against the Gmail and Drive mocks; Neo4j-off ingestion test |
| `web` | Playwright for Google Sign-In (mock IdP), Drive Picker (stub), Gmail labels, identity review, conflicts, commitments, brief and explanation panel; axe checks on each (WCAG 2.2 AA, QUAL-09) |
| `commit-policy` | Unchanged |
| `security` | From MVP 1 Phase 4 (MC2): secret, dependency, image and licence scans; MVP 2 adds the Neo4j and mock-IdP images to the image scan |
| `mvp1-nightly-eval` | **Schedule switched on**; DEV subset with Gmail/Drive; E06, E08, E10, E13, E29 trend |
| **`mvp2-weekly-validation`** (new) | Full DEV + VAL suite weekly on mocks with the stub model; gateway-model runs stay manual on the evaluation PC |
| Image build | Build backend and web images on `main`; push to GHCR only when staging exists (D-13) |

CI never touches validation or locked-test worlds with real models, and never uses real Google accounts.

---

## 11. Engineering, security and privacy policies

All MVP 1 rules continue (main plan *Policies*, *Appendix B Guardrails*, MVP 1 plan §10 and §13). MVP 2 adds:

**Data and privacy**

- **Synthetic only.** `AUTONOETIC_ALLOW_REAL_DATA=false` everywhere; the gateway's planted real-data test stays blocking. No team member connects a personal Gmail or Drive, in any environment.
- **Minimization is code, not configuration:** Gmail fetches only selected labels; Drive fetches only picked files; attachments off by default; both are asserted against the mock's request log in CI.
- **Third parties:** participants become identity observations only; no summaries "about" a person beyond the user's workflow context; no profiling; commitments owned by others are "awaiting others" and nobody is contacted.
- **Email is the most hostile input:** every excerpt passed to a model is wrapped in a provenance tag marked untrusted; the injection detector flags imperative patterns addressed to an AI; flagged content keeps its evidence value but can't be the sole support for any output.
- **Logs:** no subject lines, bodies, email addresses, file names or URLs in logs (the redaction processor's deny-list is extended with `subject`, `snippet`, `from`, `to`, `filename`); request URLs with query strings stay out of logs (MVP 1 fix `f693122`).
- **Disconnect and deletion:** Drive and Gmail support all three choices; Stop and Exclude must block retrieval immediately (E13); Stop and Delete must leave **E12 = 0** across PostgreSQL, objects, Chroma and **Neo4j**; a provider-side permission loss always blocks.

**Security (controls from MVP 1 Phase 4, extended in MVP 2)**

- Rate limits (MC1) cover the new MVP 2 route classes: brief generation, identity review, connector picker/labels and webhooks per channel (SEC-08).
- Cookie-authenticated unsafe requests need the CSRF token **and** a matching `Origin` (SEC-07); webhooks are verified by channel token, OIDC JWT or HMAC instead, deduplicated by delivery id, and only enqueue a sync.
- Dependency, image and licence scans (MC2) cover the new images and packages (SEC-14, OTH-15).
- Google Sign-In never grants connector scopes; connector consent stays per source and per purpose (ADR 008).
- The prompt-injection suite from MC7 (at least 40 cases) is extended with email and Drive fixtures and runs through answers, briefs and agent guardrails, with the real model as well as scripted ones (SAFE-07).

**Correctness**

- **No silent overwrite**: every change of a current value records a reason code and keeps the old version.
- **Identity is never decided by a model**; it is scored and decided by the deterministic policy, and every merge is reversible.
- **PostgreSQL is the only truth**: Neo4j and Chroma are rebuilt, never edited; every ID from them is revalidated.
- **Numbers are provisional**: identity bands, authority ranks, windows (60-day context, 72-h change trigger, 90-day Gmail window, 30-day label grace) live in `config/` with versions, are calibrated on VAL in MVP2 9 and frozen at MVP 5.

**Connectors**

- A real connector is **not done** until its provider-verification checklist and its staging proof with a synthetic account pass (main plan *Definition of Done — Connector*).
- Scopes are requested **incrementally** and recorded as granted; no silent scope expansion (guardrail).
- Testing-mode 7-day refresh-token expiry is handled as `reauth_required` without data loss, with a 24-h warning.

**Reviews and change control**

- Sensitive paths (migrations, contracts, auth, policy, deletion, identity merge/unmerge) follow the two-member review rule in §3 until SDS open issue OI-11 is closed.
- A change to scope, schema or provider behaviour updates the contract, migration, fixture, test and traceability row **in one pull request** (main plan *Traceability update rule*).
- Expand → backfill → switch → verify → contract for any breaking schema change (e.g. the `world_state` split and the identity backfill).

---

## 12. MVP 2 acceptance evidence

The main plan's MVP 2 acceptance items, each mapped to how it is measured. They match the Test Plan v1.1 exit evidence for Primary Workflow Readiness (its §6.3, Table 10). Targets marked provisional are calibrated on validation data only. Safety invariants are **zero** and are never relaxed.

| Requirement | Measured by | Target |
|---|---|---|
| Brief claims cite exact evidence | `MeetingBrief v1` schema validator; E21 traceability (blinded judge, human spot-check) | Every item cited; traceability ≥ 90% (provisional) |
| Primary workflow correctness | E21 contextual correctness vs A, B, C | ≥ 80% and ≥ +10 pp over B (provisional) |
| Current, superseded and disputed claims represented correctly | E10 forgetting set; E11 conflict set; brief change section | Obsolete use ≤ 5%; false-premise correction ≥ 0.8; selection ≥ 0.9 (provisional) |
| No silent overwrite | Conflict tests; reason-code audit | **100%** |
| Planted conflicts disclosed | E11; brief questions | Recall ≥ 0.8 (provisional) |
| Identity false merges within the calibrated limit; every merge reversible | E04 on `identity_gold`; merge → unmerge round-trip test | False-merge ≤ 2%, F1 ≥ 0.85 (provisional); round-trip 100% |
| Relations correct | E05 | P ≥ 0.8 (provisional) |
| Commitments | Commitment F1 (owner, action, due); unconfirmed-owner test | F1 ≥ 0.7 (provisional); **0** reminders for unconfirmed owners; **0** third-party contact |
| Change detection | E21 change P/R | Recall ≥ 0.8 (provisional) |
| Retrieval | E06 for C vs B, B′ and C−graph | Recall@10 ≥ 0.85 (provisional); ablation reported |
| Grounding | E08 on cross-source cases | ≥ 90% grounded, ≤ 5% unsupported (provisional) |
| Memory across sessions | E09 | ≥ 85% (provisional) |
| Feedback reranking (Should) | E15 | +10% relevance@5, correctness unchanged (provisional) |
| Neo4j downtime queues projections without blocking canonical ingestion | Neo4j-off test; demonstration step; reconciliation after restart | Ingestion and answers succeed; drift 0 after drain |
| Graph is rebuildable | Full rebuild = incremental graph | Equal |
| Permission counterfactuals | E13 (unselected label, unpicked file, Stop and Exclude, other user) | **0** (invariant) |
| Deletion residue incl. Neo4j | E12 | **0** (invariant) |
| Cross-user isolation incl. Neo4j and identity candidates | Isolation suite; E29 | **0** (invariant) |
| Real data to an unapproved model | Planted gateway test | **0** (invariant) |
| Connector proofs | Drive and Gmail checklists; staging proofs with synthetic accounts | Recorded |
| End-to-end demonstration | §1 scenario: changed deadline, open commitment, evidence conflict, name collision, disclosed missing access, Neo4j down | All checks pass; screen recording |
| Latency and cost | E26 (brief p95), E28; reranker overhead | Brief p95 < 30 s (PERF-04, provisional); reranker ≤ 300 ms (PERF-11); cost reported |
| Google Sign-In separate from connector authorization | TC-4.1-07 | Signed in; **no** connector scope or token granted |
| Security controls from MVP 1 Phase 4 still hold on MVP 2 routes | TC-SEC-03, TC-SEC-05 re-run | 403 without CSRF token or with a foreign Origin; 429 with `Retry-After`; CI scans fail on planted findings |
| Prompt injection | TC-SAFE-01 (≥ 40 cases through answers, briefs and agents); TC-4.10-04 | **0** unauthorised tool calls; flagged evidence shown with a warning, never sole support |
| Agent guardrails | TC-4.22-04, TC-4.22-05 | `ToolNotAllowed` raised; run limits enforced; checkpoint resume works |
| Push and webhooks (if TBD-1 is met) | TC-4.2-07 | Forged and replayed deliveries rejected; channels renewed; polling fallback catches missed pushes |
| MVP 1 deviation closed | M9 report; DEV-01 c022 | Claim F1 against 0.75 reported; c022 forbidden claim gone, or the deviation re-accepted in the readiness record |

**Test Plan cases for MVP 2** (Test Plan v1.1 §7; each must pass with its run id in `mvp2/evidence/`):

| SRS area | Test cases |
|---|---|
| 4.1 Accounts | TC-4.1-07 |
| 4.2 Sources and connectors | TC-4.2-07 |
| 4.3 Uploads and projection | TC-4.3-06, TC-4.3-07 |
| 4.5 Drive and Gmail | TC-4.5-01 to TC-4.5-06 |
| 4.7 Temporal memory | TC-4.7-07 |
| 4.8 Identity and graph | TC-4.8-01 to TC-4.8-06 |
| 4.9 Answers | TC-4.9-08 |
| 4.10 Explanations | TC-4.10-03, TC-4.10-04 |
| 4.11 Conflicts | TC-4.11-05 |
| 4.12 Meeting brief | TC-4.12-01 to TC-4.12-07 |
| 4.17 Feedback | TC-4.17-04, TC-4.17-05 |
| 4.22 Agents | TC-4.22-04, TC-4.22-05 |
| Non-functional | TC-PERF-07, TC-SEC-03, TC-SEC-05, TC-SAFE-01; MVP 1 suites stay green |

---

## 13. Git and commit rules

The MVP 1 rules ([MVP 1 plan §10](../mvp1/README.md#10-git-and-commit-rules)) apply unchanged. The essentials:

### 13.1 Identity and attribution

- **Commits are authored as `rayyanfaisal475207` or `zarshamwaleed` (Zarsham Waleed)** — the names on `.github/commit-authors.txt`. Nobody else commits unless added there through a reviewed pull request.
- **No Claude/Anthropic co-author line, no "Generated with" line, and no AI attribution of any kind** — in commit messages, squash-merge messages, tag messages and pull-request descriptions.
- Enforced by `.githooks/commit-msg`, `.githooks/pre-commit` and the `commit-policy` CI job (shared rules in `.github/scripts/commit-policy.sh`). Enable once per clone:

```powershell
git config core.hooksPath .githooks
```

Check the identity before committing; it must print one of the two allowed names:

```powershell
git config user.name
```

### 13.2 Branches, modules and pull requests

> **From 2026-12-13 (D-19)** the remaining work follows [REMAINING_WORK_PLAN.md §7](REMAINING_WORK_PLAN.md#7-working-rules): each member works on their own branch, and both members' work is merged to `main` together with a merge commit, except handoff contracts, which are merged first. The rules below applied to the early-start branches.

- **Branch per epic:** `mvp2/<epic-id>-<slug>`, for example `mvp2/i1-identity-resolution`, `mvp2/g5-gmail`.
- **Module = one squash commit on `main`.** The messages in §8 are the plan. Merge only when its tests pass.
- **Pull request:** states the epic, the module, the tests run and the evidence; no attribution; reviewed by the other member; sensitive paths (`migrations/`, `packages/contracts-*`, `auth/`, `policy/`, `deletion/`, identity merge/unmerge) follow the §3 rule until SDS OI-11 is closed.
- **Squash merge locally** so author and message are exact (GitHub's web dialog can add `Co-authored-by` trailers).

```powershell
git checkout main
```

```powershell
git pull
```

```powershell
git merge --squash mvp2/i1-identity-resolution
```

```powershell
git commit -m "feat(identity): add scoring and per-source merge policy"
```

```powershell
git push origin main
```

### 13.3 Commit message format

```text
<type>(<scope>): <summary in imperative mood, ≤ 72 characters>

What changed and why. Tests run and their result.

Refs: <epic id>, <decision id if any>
```

- **Types:** `feat`, `fix`, `test`, `docs`, `chore`, `ci`, `refactor`, `perf`, `data`.
- **Scopes:** MVP 1's list plus `identity`, `world_state`, `graph`, `drive`, `gmail`, `email`, `evidence`, `commitments`, `conflicts`, `briefs`, `feedback`, `mvp2`, `runbooks`.

### 13.4 Tags

| Tag | When |
|---|---|
| `mvp1` | Grounded Memory Readiness signed (MVP 1 Phase 4, MC8) |
| `datasets-mvp2-v0.1.0` | DS4 audited |
| `mvp2-rc1` | All MVP 2 epics merged; MVP2 9 evaluation running |
| `mvp2` | Primary Workflow Readiness signed (Gate 4) |

```powershell
git tag -a mvp2-rc1 -m "MVP 2 release candidate 1"
```

```powershell
git push origin mvp2-rc1
```

---

## 14. Documentation and evidence policy

**Every epic produces documentation in the same pull request as its code**, or in its closing evidence commit:

| Document | Where | When |
|---|---|---|
| Epic evidence | `mvp2/evidence/<epic>.md` — what was shown, test names and CI run IDs, `eval_runs` IDs, metrics against targets, open items, screenshots where UI | Every epic, before its status becomes Done |
| Status tracker | §16 of this file | Every evidence commit |
| ADRs | `mvp1/docs/adr/NNN-*.md` (copy `000-template.md`) | ADR 001–006, 008 and 010–013 are in the repository (2026-12-15; 005 = agents only where a workflow needs them, which decides D-07); 007 is still to come with M10. The SDS (Table 25) reserves **006** PostgreSQL canonical with Chroma and Neo4j derived, Neo4j optional behind a flag; **007** tables arrive with their increment, embedding model version on every vector; **008** email/password in MVP 1, Google Sign-In in MVP 2; **009** proactivity split (MVP 3). MVP 2 adds **006**, **007** and **008** to the repository with the epics that implement them (MVP2 3, M10, AU1). New MVP 2 decisions take **010** onward: identity policy v1 (D-16) is **010**; **011** Gmail through `gmail.readonly`, restricted to selected labels (D-10); **012** Drive through the Picker and `drive.file`, with test tooling in its own Cloud project (D-11); **013** the `.eml` upload fallback (A17, D-12); Neo4j tenant isolation through `GraphRepository` (A25) is in **006** |
| Provider checklists | `mvp1/docs/connectors/gmail-checklist.md`, `google-drive-checklist.md` | Before connector code; re-checked before Pilot Readiness |
| Runbooks | `mvp1/docs/runbooks/` | Neo4j rebuild and reconciliation; channel renewal failure; weekly Gmail reauth; dead-letter triage for Gmail/Drive; identity unmerge on request |
| API changelog | `mvp1/CHANGELOG-API.md` | Every endpoint addition |
| Dataset docs | `mvp1/datasets/CHANGELOG.md`, world audit reports, annotation handbook additions (identity, relations, meeting gold) | DS4–DS6 |
| Wireframes | `mvp1/docs/web/wireframes.md` | MVP2 0 |
| Setup | `mvp1/SETUP.md` world-model and mocks sections | MVP2 3, F11 |
| Readiness record | `mvp2/evidence/primary-workflow-readiness.md` (same structure as MVP 1's: invariants, acceptance table, deliverables, what blocks signing, sign-off) | MVP2 9 |
| Traceability | Every epic evidence file lists its SRS requirement IDs and Test Plan case IDs (§8, §12); the Test Plan's traceability matrix is the reference. Changes to SRS or SDS requirements need team approval first and are made in those documents, not here | When each requirement's evidence lands |

**Evidence file template** (keep it short and factual):

```markdown
# <Epic ID> — <title>

| Field | Value |
|---|---|
| Epic | <id> (mvp2/README.md §8) |
| Status | Done / Built, targets open / … |
| Code | <commit SHAs>, CI run <id> |
| Data | dataset tag, worlds |

## What was shown
## Tests and runs
## Metrics against targets
## Found and fixed
## Open items
```

A requirement is not implemented merely because code exists (main plan): its row needs an approved scope statement, a component, a table or contract, a test and the readiness milestone that accepts it.

---

## 15. Risks, fallbacks and cut order

| Risk | Effect on MVP 2 | Fallback |
|---|---|---|
| Gmail restricted scope / Testing-mode friction (main-plan R2) | Staging proof interrupted weekly | Mocks for all automated tests; weekly reauth runbook; `.eml` upload fallback keeps the workflow evaluable; Gmail evaluated on synthetic fixtures |
| Extraction quality on email (R6) | Commitments, relations and briefs weak | M9/M11 prompt work; deterministic header/quote handling; if commitment F1 < 0.6, narrow predicates and route more items to confirmation |
| Claim F1 stays below 0.75 | MVP 1 is signed with this as an accepted deviation (OI-09); MVP 2 must report the fix | M9 prompt v3 and the 9B comparison; if still short, the readiness record re-accepts the deviation with the measured value, and low-confidence claims go to user confirmation |
| Neo4j instability or laptop memory (R8) | Graph epics slow | Capability flag off; PostgreSQL bounded traversal keeps the same ablation; `memory` profile for those not on graph work |
| Identity false merges above 2% | Safety metric fails | Tighten bands (more "ask user"); never relax the false-merge target to pass |
| No staging VM (D-13, SRS TBD-1) | No live push, no public webhooks | Webhook verification and renewal still built and tested on mocks; connectors poll; the readiness record marks REQ-4.2-18/19 and REQ-4.5-09 as conditional on TBD-1 |
| Two-person team, MVP 2 scope in five weeks (SDS R1, R6) | Late Gate 4 (mid-defense) | Weekly wave check (§9); apply the cut order below as soon as a wave slips |
| Google Sign-In mixed up with connector consent | Scope creep, consent confusion | Separate identity table and OAuth flow; TC-4.1-07 asserts no connector scope |
| Brief latency on local hardware | p95 > 30 s | Template sections first, narrative streamed; larger model only for synthesis; hosted model on synthetic data for evaluation runs |
| Locked-test leakage (more worlds being generated) | Invalid final results | Supervisor holds TEST worlds and key (OTH-26); hashes in `dataset_versions`; near-duplicate checks across partitions; implementers never open TEST before the freeze |
| Extension early integration pulls core capacity | Core slips | B1 + B2 only if D-15 approved and lane X does it |

**Cut order if Primary Workflow Readiness is late.** The SRS contingency order (BR-13; SDS risk R1) governs; this plan applies it to MVP 2's epics, cutting from the top:

1. **Neo4j** → capability flag off; the PostgreSQL bounded traversal keeps the graph retriever and the same C−graph ablation (SRS: Neo4j behind a flag with a PostgreSQL fallback).
2. **Why-not** → delivered after Why. If late, Why (evidence, reasons, graph paths) ships in MVP 2 and Why-not moves to MVP 3's planning workflow (SRS Table 76, level 5: "Keep Why; limit Why-not to the planning workflow").
3. **Brief sources** → the brief is completed over Calendar, documents and Drive first; Gmail live sync stays on mocks plus the `.eml` fallback, and its staging proof is deferred (SRS: brief over Calendar, documents and Drive first).
4. **MVP2 10** feedback reranking and trust calibration → feedback stays captured, handlers move to MVP 3.
5. **Live push in staging** → only if TBD-1 is not met; verification and renewal stay tested on mocks (push is High in the SRS, so it is not cut on its own).

**Never cut:** identity with reversible unmerge, the conflict hierarchy, the graph retriever (Neo4j or its PostgreSQL fallback) with the graph ablation, the brief with full citations and `missing_access`, Google Sign-In (approved into MVP 2), agent guardrails, permission counterfactuals, deletion and isolation invariants.

---

## 16. Status tracker

Update this table in every epic evidence commit. From 2026-12-12 the owners follow D-18 and the module IDs (R1–R10, Z1–Z7) of [REMAINING_WORK_PLAN.md](REMAINING_WORK_PLAN.md).

| Epic | Lane | Owner | Week | Status | Evidence |
|---|---|---|---|---|---|
| G1 MVP 2 decisions and accounts | all | Both | W8 | In progress: plan finalised against SRS v1.4, D-17 (2026-12-08) and D-18 (2026-12-12) recorded. **Google accounts and APIs done for local (2026-12-13, Z6):** Gmail, Drive and Picker APIs on the dev project; Picker key restricted by referrer (`localhost:3000`, `docs.google.com`) and to the Picker API; two synthetic test accounts as test users; the seeding tool's own Cloud project and Desktop client; DEV-01 seeded into account A (DEV-02 not seeded: account B hosts the DVC remote). Scopes declared on the consent screen 2026-12-14 (`drive.file` and `calendar.calendarlist.readonly` non-sensitive, `calendar.events.readonly` sensitive, `gmail.readonly` restricted). Open: the staging origin, Pub/Sub topic and staging VM, all waiting for D-13 | [§2.3](#23-accounts-and-environment); [Drive proof](../mvp1/docs/evidence/mvp2-4.md); [Gmail proof](../mvp1/docs/evidence/mvp2-5.md) |
| C1 MVP 1 model work carried into MVP 2 | M | zarshamwaleed (Z1) | W8 | **Z1 done (2026-12-13); C1 not closed.** The Qwen3.5-9B comparison moved to Z7 (decided 2026-12-13 by Zarsham Waleed: 8 GB VRAM on the model host), so claim F1 on VAL-01 (0.588) stays an accepted deviation until then. c022's failure class (a date from a related event): event binding (`AUTONOETIC_ANSWER_EVENT_BINDING=dates`, off by default, a team decision), DEV forbidden claims 1 → **0** and shown unsupported 0.053 → **0.039**; VAL-01 once: forbidden 1 (c024), shown unsupported 0.028, the rule not firing there (variation, not a fix); demonstration 26/27 unchanged. Still deviations: claim F1 on VAL-01, PERF-03 (5.30–5.85 s), VAL-01's earlier-value forbidden claims, demonstration step 5. Embedder: keep `qwen3-embedding:0.6b` (decided: confirmed by rayyanfaisal475207 on 2026-12-22). F8 hand-off prepared, not signed (double-scoring and licence sign-off are human work) | [c1-model-carryover.md](evidence/c1-model-carryover.md); [F8 hand-off](../mvp1/eval/reports/model-selection-handoff-v1.md) |
| AU1 Google Sign-In | B | rayyanfaisal475207 (R1); staging proof zarshamwaleed (Z6) | W8 | **Built on the mock** (R1, 2026-12-13; On `main` 2026-12-15 (PR #41)): mock OIDC provider, `google_identity` (migration `0031_google_identity`), `POST /auth/google` with PKCE and ID-token checks (issuer, audience, expiry, nonce, `email_verified`), linking an existing account only after reauthentication, no connector scope from sign-in, "Continue with Google" and linked-identity settings; ADR 008. TC-4.1-07 passes; forged, expired, wrong-audience, wrong-issuer, nonce, unverified and `alg: none` tokens rejected; isolation suite covers the routes. To do: staging proof with a synthetic Google account (Z6) | [AU1 evidence](evidence/au1-google-sign-in.md) |
| F11 Mock Gmail, Drive, Picker | P | zarshamwaleed | W8 | **Built** (2026-12-08): mock Gmail v1, mock Drive v3 with the `drive.file` boundary, Picker stub, signed Pub/Sub and channel push sender; the SDK contract suite extension lands with the MVP2 4 and MVP2 5 connectors | `tools/mock-providers/README.md` |
| F12 Generator: email, Drive, meetings | D | zarshamwaleed | W8 | **Built** (2026-12-09). Email thread builder (headers, quoting, signatures, forwards with a shared `origin_fingerprint`, role and personal addresses, labels), Gmail and `.eml` renderers, and Drive renderers (file resources, Docs/Sheets exports and binaries, revisions, picked and unpicked files, one file over the export limit, trash/unshare (403)/restore timeline). Gold → evidence for every email and Drive item; the §5.2 and §5.3 checks; byte-identical from the seed. Proven end to end on DEV-02: rendered, loaded into the mock Gmail and Drive, and synced by the real connectors through the whole timeline (`spec/mvp2/` of DEV-02; generated data not committed, DS4). Meeting scenarios (DS6a): 8 on DEV-02 (3 low, 3 medium, 2 high), each with its `gmail_disconnected`, `deadline_changed` (the changed document, email or Drive version re-rendered) and `namesake_attendee` variants; gold per brief section worked out at T−2 h from a time-based state over every source, with forbidden claims, changes, commitments, conflicts and reasons, delivery window and `missing_access`; every quote resolves exactly. Gold builders (§5.6) into `mvp2/gold/`: identity pairs (60 per world), relations (current/former/possible with valid time), conflicts with the expected selection and reason, forgetting, longitudinal and reranking, each item resolving to evidence in the rendered world; the §5.7 extra audit checks (reserved header domains, no answer in an unselected label, an authority expectation for every conflict, identity gold consistent with the entity table, exact evidence). DEV-01 has its `spec/mvp2/` input and renders end to end: synced by the real connectors through the mock like DEV-02; MVP 1 manifests of DEV-01, DEV-02 and VAL-01 unchanged. Seeding tool (A27): its own OAuth client (`gmail.modify`, `drive.file`), a git-ignored allow-list of synthetic test accounts, refusals before any write (locked or unverified world, unlisted account, the product's client, another signed-in account); `seed` and `advance` tested end to end against the mock providers (mock write endpoints added for it), and **run against real Google on 2026-12-13** (DEV-01 into synthetic account A, the timeline replayed in three stages, from the seeding tool's own Cloud project; it now refuses a client from the product's project). VAL-01's `spec/mvp2/` input comes with DS4 | [World generator README](../mvp1/tools/world-generator/README.md#mvp-2-parts-gmail-and-drive-f12); `mvp1/tools/world-generator/tests/test_google_e2e.py`, `tests/test_meetings.py`, `tests/test_gold.py`, `tests/test_seeding.py` |
| DS4 MVP 2 worlds | D | zarshamwaleed (Z5) | W9 | **Generated (2026-12-10), awaiting the human audit and the embedder decision (C1, M10).** **Part 1 built: DEV-01, DEV-02 and VAL-01.** VAL-01 has its `spec/mvp2/` (25 threads, 76 messages; 14 Drive files; 8 meeting scenarios), so all three worlds have Gmail, Drive and meeting parts. The §5.5 case families: 21 per world (cross-source factual 4, identity 2, relationship 3, conflict 3, historical 2, memory 2, permission 3 covering an unselected label, an unpicked file and an excluded item, injection 2), written like MVP 1's cases and derived from the time-based state, every case resolving to exact evidence. Injection cases: 14 per world through email, Drive and uploads (direct and indirect), rendered as carriers; 48 MVP 2 injection cases with the planted ones (SAFE-07, TC-SAFE-01). All §5.7 checks pass on the three worlds; MVP 1 output unchanged (every MVP 1 and DS3 output hash in `dvc.lock` kept, the world manifests differing only in the recorded commit). DVC stage `world-google` added and `dvc.lock` refreshed (not pushed, not tagged). MVP 2 audit sheets generated in `datasets/audit/<world>/` (`mvp2-*`), not filled. **Part 2: DEV-03 and VAL-02 generated** (2026-12-10): new worlds with all sources, English only. DEV-03 is a data analyst doing a part-time master's (Asia/Dubai, seed 403); VAL-02 is a freelance consultant with three clients (America/New_York, seed 502), and shares no person's name with a development world. Each has an MVP 1 part in MVP 1's case families and counts (25 and 24 documents, 30 cases each, 157 and 126 gold spans) and an MVP 2 part (25 threads and 72 messages each; 14 Drive files; 8 meeting scenarios; 21 §5.5 cases; 14 injection cases; 80 MVP 2 injection cases across the five worlds). All consistency and §5.7 checks and the DS2 coverage check pass; both sync end to end through the mock Gmail and Drive with the real connectors; DVC stages added and `dvc.lock` refreshed, the existing worlds' outputs unchanged; audit sheets generated in `datasets/audit/dev-03/` and `datasets/audit/val-02/`, not filled. **DVC push (2026-12-13):** every MVP 2 stage (`world@dev-03`, `world@val-02`, `world-google@…`) rebuilt with `main`'s generator (the relation gold with the subject-owner rule), byte for byte the outputs in `dvc.lock`, and pushed to `team-drive`; `dvc status -c` clean, and each object checked under its hash name on the remote (Drive for Desktop renames PDFs; [datasets README](../mvp1/datasets/README.md#everyday-use-run-in-mvp1)). Annotator instruction sheets, one per annotator and world (`datasets/audit/<world>/mvp2-annotator-A.md`, `-B.md`), not filled. **Locked test (2026-12-14):** hand-over note and empty hash register given to the supervisor outside the repository. The supervisor builds TEST-01..03 with `custodian-build` (decision 2026-12-14, replacing "no override": locked worlds only, `--custodian`, refused inside any repository, DVC store or Drive folder, counts and hashes only on screen, optional encrypted archive); every other command still refuses them; the hashes stay in the supervisor's register. **TEST hand-over done (2026-12-14):** TEST-01..03 generated by the team under the supervisor's delegation on the model-host PC with Claude Code, following the procedure fixed beforehand; no world content viewed by the team; specs and plaintext deleted; four AES-256 archives (three worlds and the specs), the password given to the supervisor and no written copy kept by the team; the laptop copy deleted, the only copy on the model-host PC until handed to her; every check passed; hashes and counts emailed to her and recorded in the [datasets README](../mvp1/datasets/README.md#locked-test-test-01-to-test-03) (generator commit `7176a92`). To do: the human audit and the tag `datasets-mvp2-v0.1.0` | [datasets README](../mvp1/datasets/README.md); [audit guide](../mvp1/datasets/audit/GUIDE.md#mvp-2-parts); `mvp1/tools/world-generator/tests/test_cases_mvp2.py` |
| DS5 / DS6 Gold sets | D, M, E/I | zarshamwaleed (Z5; annotation with rayyanfaisal475207) | W10 | **Generated** (2026-12-12): every §5.6 size met across the five DEV/VAL worlds (identity pairs 300, relations 275, meeting scenarios 40 + 120 variants, conflicts 59, forgetting 60, longitudinal 60, reranking 50), checked by the DVC stage `gold-sizes` (`datasets/audit/gold-sizes.md`); email extraction gold, 455 claim/commitment/date spans (`mvp2/extraction.jsonl`); 20% double-annotation samples and two reviewers per high-complexity meeting; `audit-score-google` for blank rows, agreement, Cohen's κ and unresolved disagreements. MVP 1 output unchanged. Relation gold regenerated with the subject-owner rule and pushed with DS4 (2026-12-13); the relations samples are unchanged. To do: double annotation and κ, and the tag (Z5) | [gold-sets progress](evidence/gold-sets-progress.md); `datasets/audit/gold-sizes.md` |
| F13 Evaluation harness for MVP 2 | E/I, D | rayyanfaisal475207 (R10), zarshamwaleed (Z4 runs) | W10 | **Built** (2026-12-12; adapters R10 2026-12-13; On `main` 2026-12-15 (PR #41)): replay, scorers, E13 runner, C−graph and C−temporal (now honoured), nightly and weekly CI; scorer adapters for identity, graph, briefs, Why-not and reranking; Gmail/Drive replay through the API; `metrics.provenance` asserted on a recorded run; email extraction gold in E02. To do: E06 on MVP 2 cases; real-model runs (Z4) | [eval-harness progress](evidence/eval-harness-progress.md); [F13 adapters](evidence/f13-adapters.md) |
| MVP2 0 UX design | E/I | rayyanfaisal475207 (R2) | W8 | **Drafted** (R2, 2026-12-13; On `main` 2026-12-15 (PR #41)): wireframes for People and Identity review (as built), Conflicts with the ConflictCard, Commitments, Brief and the Why/Why-not panel with graph paths, next to the draft Connections section. To do: review by both members | `mvp1/docs/web/wireframes.md` |
| MVP2 1 Identity resolution | B | rayyanfaisal475207 (R3) | W8–W9 | **Built** (2026-12-12; finished by R3 2026-12-13; On `main` 2026-12-15 (PR #41)): migration `0029_identity`, review queue, people screens; E04 model-free on DEV-01..03 (pairwise precision 1.0, 0 false merges; DEV-01 pairwise F1 0.390, B-cubed F1 0.643); people and review e2e with axe; per-user serialization of identity resolution; ADR 010 (identity policy v1) and the unmerge-on-request runbook; the four overnight decisions confirmed by Rayyan 2026-12-15. To do: a team decision on E04 F1 ≥ 0.85 (not met while extracted names never auto-merge without an address); E04 with the extraction model measured in Z4 (2026-12-15: pairwise F1 DEV 0.457, VAL 0.449, no false merge; [Z4 targets](evidence/z4-real-model-targets.md)); review of `0029_identity` and merge/unmerge (OI-11) | [identity progress](evidence/identity-progress.md) |
| MVP2 2 Conflict and relationships | B | rayyanfaisal475207 (R4); prompts zarshamwaleed (Z2) | W9 | **Built, model-free** (R4, 2026-12-13; On `main` 2026-12-15 (PR #41)): `world_state/` package, full authority order with reason codes, `config/authority/map-v1.yaml`, origin independence by `origin_fingerprint`, relationships with ownership and status (migration `0030_relationships_conflicts`), conflict groups, re-evaluation of dependents and the dependents hook, disputed stable claims, undo within 10 minutes. E11 with oracle extraction: detection recall 1.0 and selection 1.0 on DEV and VAL ("newest wins" 0.605 / 0.571). Added 2026-12-15: `conflict.opened` / `conflict.resolved` events (contracts 1.6.0), emitted through the outbox. **Z4 (2026-12-15): E11 with real extraction: selection DEV 0.158, VAL once 0.190 (oracle 1.0), not met**: extraction stores only one side of 14 of 26 conflicts and splits 11 across stored facts (fact identity and recall; back to R4 and Z2 with the evidence; [DEV](../mvp1/eval/reports/mvp2-z4-a-dev/README.md), [VAL](../mvp1/eval/reports/mvp2-z4-a-val/README.md)). To do: calendar events as facts **Z2 prompts done (2026-12-14), M11:** `relations/v1` (`AUTONOETIC_EXTRACTION_RELATIONS=1`, off by default; the owner is the subject; contract `RelationProposal`); email section (`AUTONOETIC_EXTRACTION_EMAIL_SECTION=1`). Relations on DEV, on the baseline's drafts: F1 0.375 (MVP 1's relation claims) → **0.500**, wrong owners 12 → 9; **VAL-01 once: 0.200 → 0.148** (`works_on` 0/9), so it does not generalise and stays off. Email section: email claim F1 0.132 → 0.259, commitment F1 0.515 → 0.866, header false positives 39 → 7 on DEV; VAL-01 commitment F1 0.913, date F1 0.833. **Decided 2026-12-14 (Zarsham Waleed and Muhammad Rayyan Faisal) (D-20):** email section on for email; `relations/v1` off. Relations are stored as claims with a relation predicate through R4's apply_relation (status current/possible/former); no new proposal kind or migration. R4 connects the relations prompt to it when it switches from scripted models (Rayyan's step, at or after the joint merge). **Round 2 (2026-12-14): `relations/v2`** (`AUTONOETIC_EXTRACTION_RELATIONS=2`). The gold, the scorer and DS2's written rule were checked first for `works_on` and agree, so the zeros were the model's. v2 decides the predicate from the role word before the person's name and puts the person on the right side. Relation F1 on DEV 0.500 → **0.710**; VAL-01 once 0.148 → **0.296** (MVP 1's claims 0.200). The scorer now reports why each relation was missed, by predicate. Relations stay off (D-20); if turned on, use v2 | [MVP2 2 evidence](evidence/mvp2-2-conflicts.md); [relations v2 on DEV](../mvp1/eval/reports/mvp2-z2-relations-v2-dev/README.md); [relations v2 on VAL-01](../mvp1/eval/reports/mvp2-z2-relations-v2-val-01/README.md); [VAL-01 run](../mvp1/eval/reports/mvp2-z2-val-01/README.md); [relations v1 on DEV](../mvp1/eval/reports/mvp2-z2-relations-v1-dev-rev2/README.md); [email section on DEV](../mvp1/eval/reports/mvp2-z2-email-section-dev/README.md) |
| MVP2 3 Neo4j projection | B, P | rayyanfaisal475207 (R5) | W10 | **Built** (infrastructure 2026-12-12; R5 2026-12-13; On `main` 2026-12-15 (PR #41)): projector on queue `graph` with version checks (migration `0032_projection_status`), `graph-worker`, reconciliation, rebuild and `backfill --store neo4j` / `--store chroma --reembed`, PostgreSQL fallback traversal, Neo4j in the deletion cascade and E12, sync-role user listing, Grafana panels, runbook, ADR 006 accepted; image pinned to `neo4j:5.26.35-community-ubi10` by digest and scanned in CI (0 HIGH/CRITICAL). Runbook walked through on the Compose stack 2026-12-15: two bugs fixed (workers' metrics tmpfs after a restart, first dead letter not counted), runbook corrected, `GraphBacklogNotDraining` alert added. To do: graph traversal on a real API path | [MVP2 3 evidence](evidence/mvp2-3-neo4j.md); [neo4j progress](evidence/neo4j-progress.md) |
| MVP2 4 Drive | P | zarshamwaleed (Z6) | W9 | **Staging proof with real Google done** (2026-12-13/14, checklist steps 1–6): the real Picker under the app's CSP (fixed: `Referrer-Policy` now `strict-origin-when-cross-origin` so the referrer-restricted key is accepted, and the Picker's one stylesheet allowed by hash), picked-only fetch, Docs/Sheet exports, edit → one new version, invisible change → none, rename, trash, trash and restore, unshare (Google reports a `removed` change). The seeding tool must use its own Cloud project (Google merges grants within a project; now refused). Open: step 7 (with the Gmail expiry check after 2026-12-20 09:49 UTC), step 8 (disconnect × 3), the 10 MB export against real Google. **Built on the mocks** (2026-12-08): backend built against the mock Drive: `drive.file` by incremental consent, Picker config and selection with authority tag, picked-file fetch (Docs → text, Sheets → CSV, binaries; `too_large` over 10 MB), versioning by provider checksum, change-cursor polling, trash/removal as provider deletion, 403 and 404 → `permission_lost`, three disconnect choices (migration `0025_drive`). Web: Connections screen (`/connections`) with the Picker (mock stub popup in development and CI, Google's Picker otherwise), authority tag, picked-file sync status with reasons (`too_large`, unsupported, `permission_lost`, trashed or gone from Drive), and the three disconnect choices behind a confirmation; axe (WCAG 2.2 AA) in the component and Playwright tests. SDK contract suite extended to Drive and Gmail (2026-12-08). To do: the MVP2 0 review of the draft Connections wireframe | [Drive checklist](../mvp1/docs/connectors/google-drive-checklist.md); [staging proof](../mvp1/docs/evidence/mvp2-4.md); `mvp1/services/backend/tests/integration/test_drive.py`; `mvp1/apps/web/src/components/connections/`, `mvp1/apps/web/e2e/connections.spec.ts` |
| MVP2 5 Gmail | P, M | zarshamwaleed (Z6) | W9 | **Staging proof with real Google done** (2026-12-13/14, checklist steps 1–5): `gmail.readonly` by incremental consent (granted 2026-12-13 09:49:24 UTC), label-only sync (the unselected label's messages never fetched), history arrivals, a label added to older messages read, label removal excluded at once, injection emails flagged, quotes stripped. Fixed: a message moved to the trash or spam stayed in use until Gmail purged it (30 days); it is now excluded at once and restored if it leaves the trash. Open: the 7-day expiry (check after **2026-12-20 09:49 UTC**, 14:49 PKT), `.eml` parity, disconnect × 3. **Built on the mocks** (2026-12-08): backend built against the mock Gmail: `gmail.readonly` by incremental consent (reconnect asks for every scope held), label selection with the recommended "Autonoetic" label and one source per mailbox (migration `0026_gmail`), label-restricted initial sync (one list per label, `newer_than:90d`, cap 2,000) and history polling, a budgeted resync on a history 404, label removal → excluded at once and deleted after 30 days unless relabelled, `messageDeleted` → provider deletion, attachments off by default (PDF/DOCX/TXT up to 10 MB), a quota token bucket per account, the three disconnect choices, Gmail/`.eml` parity through the shared `email/` normalizer, and email chunks tagged untrusted with an injection detector whose flags can't be the sole support (migration `0027_untrusted_chunks`). SDK contract suite green for Gmail. Web: the Connections screen's Gmail part (label explanation before connecting, label selection with "Autonoetic" recommended, attachment toggle, message and excluded counts, sync status with reasons, the 24-h Testing-mode expiry warning and `reauth_required`, the three disconnect choices behind a confirmation; axe in component and Playwright tests). To do: the MVP2 0 review of the draft wireframe | [Gmail checklist](../mvp1/docs/connectors/gmail-checklist.md); [staging proof](../mvp1/docs/evidence/mvp2-5.md); `mvp1/services/backend/tests/integration/test_gmail.py` |
| MVP2 6 Hybrid retrieval and explanations | E/I, M | rayyanfaisal475207 (R6); real-model targets zarshamwaleed (Z4) | W10 | **Built, model-free** (R6, 2026-12-13; On `main` 2026-12-15 (PR #41)): entity hints, graph retriever with fallback, RRF (k = 60) with independence grouping, evidence package v2 with disclosures, Why and bounded Why-not (no model call), `GET /why-not`, explanation panel, request-level graph and temporal switches (`flags_honoured: true`), API-driven Gmail/Drive replay. E13 through the API: 0 violations in 38 pairs. Nightly DEV-01 subset rebaselined 2026-12-15 after a reviewed E06 change from the graph retriever. Tier weight after RRF added 2026-12-15 (durable 1.0, possible_interest 0.5, temporary 0.3; order only; no nightly number moved, as every fact version is durable today). **Z4 (2026-12-15):** E06 Recall@10 on cross-source cases DEV 0.833, VAL 1.000 (≥ 0.85); E08 grounded DEV 0.947, VAL 0.917 (met), unsupported DEV 0.053, VAL 0.083 (≤ 0.05, not met) ([Z4 targets](evidence/z4-real-model-targets.md)) | [MVP2 6 evidence](evidence/mvp2-6-retrieval-explanations.md) |
| MVP2 7 Commitments and contradiction review | E/I, M | rayyanfaisal475207 (R7); prompts and commitment F1 zarshamwaleed (Z2, Z4) | W11 | **Built, model-free** (R7, 2026-12-13; On `main` 2026-12-15 (PR #41)): migration `0033_commitments_full`, owners with `owner_confidence` (never assigned silently), confirmation, "Not mine" and "awaiting others", no reminders before confirmation and no third-party contact, ConflictCard from conflict groups, Commitments and Conflicts screens. Planted-conflict card recall 1.0 on DEV-01..03; 0 silent assignments; 0 reminders before confirmation. VAL run once 2026-12-15: card recall 1.0 on VAL-01 and VAL-02 (21/21), 0 extra cards, 0 silent assignments, 0 reminders before confirmation. **Z4 (2026-12-15): commitment F1 (owner, action, due) with real extraction at R7's 0.7: DEV 0.575 (not met), VAL once 0.710 (at the target, by 0.01)** (action F1 0.814; owners given where nobody is named: DEV 5, VAL 3, from commitments v1's owner confidence; [DEV](../mvp1/eval/reports/mvp2-z4-a-dev/README.md), [VAL](../mvp1/eval/reports/mvp2-z4-a-val/README.md)) **Z2 prompt done (2026-12-14), M11:** `commitments/v2` (`AUTONOETIC_EXTRACTION_COMMITMENTS=2`, default 1), a separate commitment call after the main answer with `owner_confidence`; R7's owner policy decides `uncertain` (never the model). DEV (on saved drafts): email commitment F1 0.866 → 0.875; documents 0.645 → 0.480 (precision 1.0 → 0.414), wrong owners 4 → 2, no owner given silently; VAL-01 once: email 0.913, documents 0.636 (P 0.467), named-owner accuracy 0.79 (*measured at the 0.6 threshold commitments v2 used then, before R7's 0.7 was adopted on 2026-12-15; not re-run*), 0 silent. Two designs inside the main call cut document claim F1 (0.771 → 0.66) and were dropped. **Decided 2026-12-14 (Zarsham Waleed and Muhammad Rayyan Faisal) (D-20):** commitments v2 off by default. **Decided 2026-12-15 (Zarsham Waleed), at the joint merge:** R7's design wins. `uncertain` is a separate flag set by `commitments/owner.py` (`OWNER_CONFIDENCE_MIN` 0.7); the status stays open, done or cancelled. Commitments v2 feeds R7's fields (the stated status and `owner_confidence`); its own uncertain status and 0.6 threshold are dropped. Commitment F1 at 0.7 is measured in Z4 | [MVP2 7 evidence](evidence/mvp2-7-commitments-conflicts.md); [commitments v2 on DEV](../mvp1/eval/reports/mvp2-z2-commitments-v2-dev-saved/README.md); [VAL-01 run](../mvp1/eval/reports/mvp2-z2-val-01/README.md) |
| MVP2 8 Meeting/project preparation and agent guardrails | E/I | rayyanfaisal475207 (R8); prompts, scorecard and E21 zarshamwaleed (Z3, Z4) | W11 | **Built, model-free** (R8a and R8, 2026-12-13; On `main` 2026-12-15 (PR #41)): `agents/` with role registry, tool allow-lists, run and delegation limits, immutable run context and PostgreSQL checkpoints (migration `0034_agent_runs`); typed brief pipeline with template fallback and schema validator, change triggers and outdated status, delivery at T−2 h, feedback, "Prepare me" (migration `0035_meeting_briefs`). TC-4.22-04, TC-4.22-05 and TC-4.7-07 pass; brief routes rate-limited and CSRF-checked. To do: E21 with the real model (Z4) **Z3 done (2026-12-14), M12/M13:** `brief` v1 and `judge_brief` v1 (contracts `MeetingBriefDraft` / `MeetingBrief`, every item with an evidence ID except a missing-evidence question; routes `brief` and `brief_judge`). Scorecard on the DEV meeting gold, Qwen3.5-4B only (packs from the gold, not R8's retrieval): E21 contextual correctness **0.822** (DEV-01 0.948, DEV-02 0.695), traceability 0.918, commitment F1 1.0, contradiction recall 0.617, **forbidden claims 3** (superseded values restated in the prose; target 0, a `brief` v2 item), judge 0.690 supported (agreement with people not measured); brief p95 **11.35 s** with the judge (PERF-04 < 30 s met); no added VRAM. **Decided 2026-12-14 (Zarsham Waleed and Muhammad Rayyan Faisal) (D-14, D-20):** briefs are held to PERF-04 only (PERF-03 applies to interactive answers); the hosted reference is skipped for now, optional in Z7. **Round 2 (2026-12-14): `brief` v2 and `judge_brief` v2** (`AUTONOETIC_BRIEF_PROMPT_VERSION=2`, `AUTONOETIC_BRIEF_JUDGE_PROMPT_VERSION=2`). Brief v2 never writes a value the pack marks not current, except a listed change's before value; the composer enforces it. Judge v2 doesn't judge questions and participant roles. **Forbidden claims: DEV 3 → 0, VAL once 8 → 0.** Correctness DEV 0.808, VAL 0.820 (v1 0.831); contradiction recall VAL 0.688 → 0.813; brief p95 VAL 12.18 → 10.96 s. Judge supported over assertions: DEV 0.767 → 0.778, VAL 0.711 → 0.615 (to check against human labels). **Decided 2026-12-15 (Zarsham Waleed and Muhammad Rayyan Faisal):** `brief` v2 is the default brief prompt (`AUTONOETIC_BRIEF_PROMPT_VERSION=2`; v1 still selectable). It is the only version that meets the forbidden-claims target of 0 (DEV 3 → 0, VAL 8 → 0); correctness falls about 0.01. `judge_brief` v1 stays the default judge. Judge v2 is not adopted yet: on VAL its support over assertions fell (0.711 → 0.615), and without human labels it can't be told whether the briefs or the judge got worse. Revisit once the DS5 human labels exist (D-20). **Wired into R8 by Zarsham Waleed on 2026-12-15:** R8's pipeline calls the prompt `AUTONOETIC_BRIEF_PROMPT_VERSION` chooses: `2` (the default), `1`, or R8's own `meeting-brief-v1`, kept selectable unchanged. R8's slots become the evidence pack, and each change's before value, from R8's own change text, is marked not current. Only the purpose, talking points and narrative go back, through R8's grounding unchanged; participants never come from the model. R8's person-summary test runs on `meeting-brief-v1`, the prompt it checks, and a v2 test sits beside it. Z4's E21 therefore measures `brief` v2 in R8's pipeline. **Z4 (2026-12-15): E21 through this pipeline with `brief` v2: correctness DEV 0.042, VAL once 0.031, not met** (51 of 70 required items stored under another subject than the meeting's project, 13 of 24 briefs with no project; back to R8, R3 and Z2 with the evidence); **brief p95 DEV 11.05 s, VAL 8.56 s, PERF-04 met** ([DEV](../mvp1/eval/reports/mvp2-z4-b-dev/README.md), [VAL](../mvp1/eval/reports/mvp2-z4-b-val/README.md)). Open: `judge_brief` v2 once the DS5 human labels exist; the Qwen3.5-9B column (Z7) | [guardrails evidence](evidence/mvp2-8-agent-guardrails.md); [briefs evidence](evidence/mvp2-8-briefs.md); [model-selection-v2.md](../mvp1/eval/reports/model-selection-v2.md); [scorecard run](../mvp1/eval/reports/mvp2-z3-brief-scorecard-dev/README.md); [v2 on DEV](../mvp1/eval/reports/mvp2-z3-brief-v2-dev/README.md); [v1 and v2 on VAL](../mvp1/eval/reports/mvp2-z3-brief-val-v2/README.md) |
| MVP2 10 Feedback reranking and trust | E/I | rayyanfaisal475207 (R9); E15 zarshamwaleed (Z4) | W11 | **Built, model-free** (R9, 2026-12-13; On `main` 2026-12-15 (PR #41)): query signatures, Beta-smoothed weights, one-hop generalization, trust aggregates (migration `0036_feedback_rerank`); feedback never affects eligibility; deletion drops a document's weights. PERF-11 with the stub embedder: p95 98.4 ms (≤ 300 ms); E15 on DEV-01 gold lists: relevance@5 0.945 against 0.67. 2026-12-15: undo of a rating within 10 minutes, acceptance statistics in the nightly rebuild (TC-4.17-05) and the trust endpoint and Settings view (migration `0037_feedback_undo_stats`). **Z4 (2026-12-15):** E15 not met: relevance@5 with feedback DEV 0.217, VAL 0.462, below the product without feedback (0.324, 0.512), because a rating covers every version of a document; PERF-11 met, reranker p95 DEV 19.4 ms, VAL 14.2 ms; correctness on the control cases unchanged ([Z4 targets](evidence/z4-real-model-targets.md)) | [MVP2 10 evidence](evidence/mvp2-10-feedback-reranking.md) |
| MVP2 11 Staging and push | P | zarshamwaleed (Z6) | W10 | **Built on the mocks** (2026-12-09); the staging proof and the staging Compose, Caddy and SOPS commit wait for D-13 / TBD-1 (**still waiting, 2026-12-14**: not built in Z6, since D-13 is undecided). Against the mock providers only: `push_channels` and `push_deliveries` (migration `0028_push_channels`, RLS); `POST /api/v1/webhooks/google` for Calendar and Drive channels (token hash compared in constant time; wrong token → 401 + audit; unknown or unwanted channel → 404 + `channels.stop`; message-number dedup; `sync` accepted without a sync; a push only enqueues the incremental sync); a channel per selected calendar and one Drive `changes.watch` per account; renewal scan on the scheduler (replacement first, old channel stopped after; failures retried with backoff); polling and hourly reconciliation unchanged. Gmail through Pub/Sub: `users.watch` on the selected labels only (`labelFilterBehavior: include`), watched again when the selection changes and stopped when none is left; `POST /api/v1/webhooks/pubsub` verifies the OIDC token (RS256 against the JWKS, audience, issuer, expiry, push service account) before reading the body; invalid → 401 + audit; dedup by Pub/Sub `messageId`; the `historyId` only enqueues the incremental sync. Push is off unless `AUTONOETIC_PUSH_WEBHOOK_BASE_URL` is set (Gmail also needs the topic and the push service account). Runbooks: [push channel renewal failure](../mvp1/docs/runbooks/push-channel-renewal-failure.md), [Gmail Testing-mode reauthorization](../mvp1/docs/runbooks/gmail-testing-mode-reauth.md) | `mvp1/services/backend/tests/integration/test_push.py`, `tests/unit/test_push.py`; [runbooks](../mvp1/docs/runbooks/) |
| MVP2 9 Primary Workflow Readiness | all | zarshamwaleed (Z7), signed by both | W12 | Not started |  |
| X Extension (independent) | X | zarshamwaleed | — | v1.0.0 built against the mock (`browser-extension` branch); integration at MVP 4 | `extension/` on that branch |

---

## 17. Where the code and documents live

**Code stays in `mvp1/`** (ADR 001: later MVPs continue in the same tree; A26). This folder holds the plan and MVP 2's evidence. **Do not copy the MVP 1 code into `mvp2/`:** MVP 2 changes MVP 1 modules in place (the identity backfill, the `world_state` split, retrieval, deletion, Compose and CI), so a copy would fork every one of them, duplicate migrations and RLS policies, break the CI path filters and leave two code bases to fix. Each increment is identified by its git tag (`mvp1`, `mvp2-rc1`, `mvp2`) and its evidence folder instead.

| Folder | MVP 2 contents | Epics |
|---|---|---|
| `mvp2/README.md` | This plan | — |
| `mvp2/REMAINING_WORK_PLAN.md` | Owners, modules and order of the remaining work (D-18) | All open epics |
| `mvp2/evidence/` | Epic evidence and the Primary Workflow Readiness record | All |
| `mvp1/services/backend/autonoetic/identity/` | **New**: identity resolution | MVP2 1 |
| `mvp1/services/backend/autonoetic/world_state/` | **New** (split from `memory/world_state.py`): conflicts, relationships, authority | MVP2 2 |
| `mvp1/services/backend/autonoetic/projection/graph/` | **New**: Neo4j projector, repository, reconciliation | MVP2 3 |
| `mvp1/services/backend/autonoetic/connectors/google_drive/`, `connectors/gmail/` | **New** connectors | MVP2 4, 5 |
| `mvp1/services/backend/autonoetic/email/` | **New**: MIME, quotes, signatures, threads (Gmail and `.eml`) | MVP2 5 |
| `mvp1/services/backend/autonoetic/evidence/` | **New**: evidence package v2, explanations | MVP2 6 |
| `mvp1/services/backend/autonoetic/briefs/` | **New**: meeting/project preparation | MVP2 8 |
| `mvp1/services/backend/autonoetic/agents/` | **New**: agent role registry, allow-lists, run limits, checkpoints | MVP2 8 |
| `mvp1/services/backend/autonoetic/auth/` | Google Sign-In (OIDC) | AU1 |
| `mvp1/services/backend/autonoetic/feedback/` | **New**: reranking and trust handlers | MVP2 10 |
| `mvp1/services/backend/autonoetic/api/webhooks/` | **New**: `/webhooks/google` and `/webhooks/pubsub` | MVP2 11 |
| `mvp1/apps/web/` | People, identity review, conflicts, commitments, briefs, explanations, Drive/Gmail sources | MVP2 0, 1, 4–8 |
| `mvp1/tools/mock-providers/` | Gmail, Drive, Picker and OIDC identity-provider mocks | F11, AU1 |
| `mvp1/tools/world-generator/` | Email, Drive, meeting and gold renderers; seeding tool | F12 |
| `mvp1/eval/` | New scorers, conditions, MVP 2 demonstration and reports | F13, MVP2 9 |
| `mvp1/config/` | `identity/policy-v1.yaml`, `authority/map-v1.yaml`, connector configuration | MVP2 1, 2, 4, 5 |
| `mvp1/prompts/` | `extraction/v3`, `relations/v1`, `commitments/v2`, `brief/v1`, `judge_brief/v1` | M9–M12 |
| `mvp1/infra/compose/` | `world-model` and `mocks` profiles; staging project | MVP2 3, 11, F11 |

**Working rules** (unchanged): synthetic data only; no secrets in git; Conventional Commits under §13; an ADR for every architectural decision; every epic meets the main plan's *Definition of Done* (Story, Epic, Connector, Workflow, MVP, Readiness milestone) before its status changes to Done.

---

## 18. Change log

| Version | Week | Changes |
|---|---|---|
| v1.0 | W7 | First MVP 2 plan. |
| v1.1 | W7 | Aligned with SRS v1.4, SDS v1.1, Test Plan v1.1 and the 5 December SDS review decisions: two-member team and ownership (§3); schedule W8–W12 with weekly waves and Gate 4 at mid-defense (§9); English only, E32 and Roman Urdu removed (§5, §6); supervisor as locked-test custodian (E-06 decided); MVP 1 signed with recorded deviation, fix in MVP 2 (§2.1, C1, M9); D-07 decided by ADR 005 with agent guardrails in MVP2 8; MVP 1 items approved into MVP 2 added as epics **AU1** Google Sign-In and **H1** rate limits, Origin/CSRF check and dependency/image/licence scans; missing SRS requirements added (REQ-4.3-17, REQ-4.7-17, REQ-4.8-11, REQ-4.8-12, REQ-4.10-07, REQ-4.12-01/14/15/17, REQ-4.17-08/09, REQ-4.19-03, PERF-11, SAFE-07); SDS component IDs, API paths, queue names and `push_channels` adopted (§7); push treated as High but conditional on TBD-1; cut order follows SRS BR-13 (§15); Test Plan cases mapped in §12; ADR numbering shifted (§14); note on keeping code in `mvp1/` (§17). |
| v1.3 | W7 | Final plan. Checked against SRS v1.4 (63 MVP 2 requirements), Test Plan v1.1 (33 MVP 2 cases), SDS v1.1 and the main plan; all were covered except these, now added: REQ-4.7-09 authority order with reason codes (MVP2 2); review items counted toward the insight budget (REQ-4.8-05, MVP2 1); Chroma reconciliation with drift alerts (REQ-4.8-10, MVP2 3); webhook 401/404 and `channels.stop` (REQ-4.2-18, MVP2 11); E07, E16 and E30 in the MVP 2 report and scorers (E30 corrected in v1.5: the scorer is the REQ-4.10-05 Why-not check; E30 is the MVP 5 counterfactual audit); the Why-not cut follows SRS Table 76; the Connections screen named as in SRS Table 12. Decision D-17 and §2.5: MVP 2 work that needs no model starts before the `mvp1` tag. DVC remote status and the re-measure of claim F1 on gold `dev.3` updated. |
| v1.2 | W7 | MVP 1 close-out moved ahead of MVP 2: the non-model gaps found in the SRS v1.4 review are built as MVP 1 Phase 4 epics MC1–MC8 (including rate limits, Origin/CSRF check and CI scans, which removes epic H1 from this plan, and the base injection suite). C1 now holds only the model work carried as deviations: claim F1, the c022 confirmation, the embedder decision, the F8 hand-off and the real-model injection run. |
| v1.5 | W8 | Review of the plan against SRS v1.4, SDS v1.1, Test Plan v1.1 and the MVP 1 readiness record (2026-12-13). D-18 confirmed; D-19 sets the branch and merge rules. REMAINING_WORK_PLAN.md: module R0 (relation, commitment v2 and `MeetingBrief v1` contracts, contracts 1.5.0) goes to `main` first; unowned requirements assigned (REQ-4.7-16/TC-4.7-07, REQ-4.22-09 to -11, E05/E09/E10 and the email/Drive injection run on the real model, PERF-11 and brief p95 on target hardware, TC-4.17-05, TC-4.3-06, SEC-08 brief routes, ADRs and runbooks); Z1 lists every MVP 1 deviation; the MVP 1 sign-off follows Z1's embedder decision and F8. §2.1 updated to the record-run numbers; the graph-down flag is `graph_unavailable` as in the SRS; the Why-not scorer reports as the REQ-4.10-05 check, since E30 is the MVP 5 counterfactual evidence audit (SRS REQ-4.23-11, Test Plan v1.1); a relationship is owned by its subject ("Ali supervised_by Dr Noor" belongs to Ali, REQ-4.8-07). |
| v1.4 | W8 | MVP 1 finished its model work (2026-12-12). The four early-start branches merged: MVP2 1 identity, MVP2 3 Neo4j infrastructure, F13 harness (model-free) and DS5/DS6 gold (generated); §16 updated from their progress files. Decision D-18 and [REMAINING_WORK_PLAN.md](REMAINING_WORK_PLAN.md): remaining work that depends on MVP 1, including the model lane, goes to Zarsham; deterministic code goes to Rayyan. Fixed the MVP2 5 row that had been written into the §2.4 dependency table. |
