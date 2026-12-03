# Autonoetic — MVP 2 Plan: Personal World Model and Primary Workflow

| Field | Value |
|---|---|
| Status | Working plan v1.0 — 3 December 2026 (draft for team review) |
| Scope authority | [`Autonoetic_Project_Specification.docx`](../Autonoetic_Project_Specification.docx) (final scope) |
| Implementation authority | [`Autonoetic_Updated_Implementation_Plan.md`](../Autonoetic_Updated_Implementation_Plan.md) — *MVP 2*, *Appendix A* MVP 2 backlog, *Memory, Conflict and Identity Policies*, *Connector and Synchronization Architecture*, *Primary Evaluated Workflow* and *Evaluation Plan* |
| Builds on | [`mvp1/README.md`](../mvp1/README.md) (MVP 1 plan) and the [Grounded Memory Readiness record](../mvp1/docs/evidence/grounded-memory-readiness.md) (`mvp1-rc1`) |
| What this file adds | Builds the main plan's MVP 2 backlog out into step-by-step work: what MVP 1 must close first, decisions, team lanes, adjustments to the main plan, the dataset and gold-set build, model work, every module with its build list, tests and commits, Docker and environments, policies, documentation, acceptance evidence, risks and the status tracker. Where it changes the main plan, the change is listed in [§4 Adjustments](#4-adjustments-to-the-main-plan-for-mvp-2) for team approval. |
| Readiness milestone | **Primary Workflow Readiness** = Spec **Gate 4 (Mid-defense)** |

**Contents:** [1 Goal](#1-goal-what-mvp-2-achieves) · [2 Starting point](#2-starting-point-and-what-must-be-in-place) · [3 Team lanes](#3-team-lanes-and-ownership) · [4 Adjustments](#4-adjustments-to-the-main-plan-for-mvp-2) · [5 Datasets](#5-dataset-plan-worlds-email-drive-and-gold-sets) · [6 Models](#6-model-plan) · [7 Architecture](#7-architecture-changes-in-mvp-2) · [8 Work breakdown](#8-work-breakdown-and-commit-plan-per-module) · [9 Order of work](#9-dependency-graph-and-order-of-work) · [10 Docker and environments](#10-docker-environments-and-ci) · [11 Policies](#11-engineering-security-and-privacy-policies) · [12 Acceptance](#12-mvp-2-acceptance-evidence) · [13 Git rules](#13-git-and-commit-rules) · [14 Documentation](#14-documentation-and-evidence-policy) · [15 Risks](#15-risks-fallbacks-and-cut-order) · [16 Status](#16-status-tracker) · [17 Layout](#17-where-the-code-and-documents-live)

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
- press **"Prepare me"** on a meeting or project and get a **fully cited `MeetingBrief v1`**: purpose, participants, project state, what changed since the last meeting, open commitments, deadlines, documents to review, talking points, questions raised by conflicts or missing evidence, and an explicit list of sources the brief could not use.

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

### 2.1 Where MVP 1 stands (3 December 2026)

MVP 1 is at **`mvp1-rc1`**: every epic is built and every safety invariant is zero, but the milestone is not signed ([readiness record](../mvp1/docs/evidence/grounded-memory-readiness.md)). MVP 2 builds directly on it, so the open items are scheduled as epic **C1** (§8, Phase 0) and run alongside MVP 2's first epics. None of them blocks MVP 2 coding; items 1–3 block **signing** MVP 2.

| # | Open MVP 1 item | Why it matters for MVP 2 | Owner lane |
|---|---|---|---|
| 1 | Claim F1 0.586 against 0.75 (recall 0.518 is the main loss) | MVP 2 relations (E05), commitments (F1 ≥ 0.7) and briefs are built on extracted claims; email is harder than documents (main-plan risk R6) | M |
| 2 | Forbidden claim on DEV-01 c022 (exam room) | Same failure class (plausible but unsupported value) would appear in briefs | M, I |
| 3 | Corrected DS2 gold on branch `claude/funny-hermann-deeece` not reviewed or merged | E02 numbers in MVP 2 must be computed against one agreed gold | D |
| 4 | Embedder not confirmed (`qwen3-embedding:0.6b` vs `bge-m3`) | Re-embedding after MVP 2 data lands is more expensive; decide before DS4 is loaded | M |
| 5 | Gate 1 decisions open: plan approval, D-04, D-07, E-03, E-05, E-06, A1–A12 | D-07 decides how the brief workflow is wired; E-06 (custodian) is needed before more worlds are generated | all |
| 6 | DS1 human audits, DS3 RPWC renders, DVC remote | MVP 2 adds two worlds and four gold sets on top; they need the same governance | D |
| 7 | Calendar 7-day Testing-mode expiry check (due 2026-12-06) | Gmail and Drive use the same Testing-mode route and expiry handling | P |
| 8 | Screen-recorded demonstration and sign-off | Milestone evidence | E, all |

**What MVP 1 already gives MVP 2** (reused, not rebuilt): accounts, consent, sources and the `PolicyEnforcer`; RLS and the isolation suite; the transactional outbox, relay and Celery workers; upload, parse, chunk and Chroma projection; extraction with evidence spans; `facts`/`fact_versions` with the four memory dimensions and the MVP 1 conflict subset (`memory/world_state.py`); `retrieval_eligible`; the deletion coordinator; the connector SDK (OAuth PKCE, encrypted tokens, retries, dead letters, status); the Calendar connector; structured/keyword/semantic/recency retrieval with RRF; grounding and abstention; typed feedback **capture**; Suggestion v0 with `meeting_prep_due`; the evaluation harness (A, B, B′, C), demo mode and evaluation view; the mock Calendar provider and the world generator.

### 2.2 Decisions (MVP 2 decision record, draft)

| ID | Item | Needed for | Status | Recommendation |
|---|---|---|---|---|
| D-07 | Fixed three-agent LangGraph harness vs deterministic-first typed pipeline | How MVP2 6 and MVP2 8 are wired | Open (from MVP 1) | Keep typed nodes (A4) and build the brief as a typed node graph; wire LangGraph only if (a) is approved. Decide **before MVP2 6**. |
| D-08 | Real-data dogfooding | Not needed for MVP 2 | Leave open | All MVP 2 evidence stays synthetic. Gmail/Drive staging proofs use team-created synthetic Google accounts only. |
| D-10 | Gmail scope and route | MVP2 5 | Open | `gmail.readonly` is the narrowest scope that returns message bodies for selected labels; record it as **restricted** in the checklist. Route: External **Testing** with registered synthetic accounts (main plan, recorded decision); an Internal university Workspace app if the university allows it. |
| D-11 | Drive scope | MVP2 4 | Proposed | `drive.file` + Google Picker only (main plan). No folder sync. |
| D-12 | Email fallback upload format (A17) | MVP2 5, DS4 | Proposed | Accept `.eml` (RFC 5322; text/plain and text/html parts only; attachments ignored). |
| D-13 | Staging VM, domain and push channels (A14) | MVP2 11 | Open | One small VM + domain + Caddy for staging. Without it, MVP 2 stays polling-only. |
| D-14 | Generation model for briefs (A23) | MVP2 8 | Open | Lane M compares Qwen3.5-4B with Qwen3.5-9B on brief cases; decide at the MVP2 8 handoff. |
| D-15 | Optional early extension integration B1 + B2 (A24) | Lane X only | Open | Allowed only if it doesn't take P-lane capacity; never on MVP 2's critical path. |
| D-16 | Identity policy v1 parameters (score weights, per-source bands) | MVP2 1 | Proposed | Use the main plan's provisional weights and bands as v1; calibrate on VAL worlds in MVP2 9; freeze at MVP 5. |
| E-06 | Locked-test custodian | DS4 (more worlds generated) | Open (from MVP 1) | Name the custodian before DS4 starts; the custodian generates TEST-01..03's Gmail/Drive parts too. |
| A13–A27 | §4 adjustments | Schema and epic scope | Proposed | Approve before MVP2 1 and F11. |

### 2.3 Accounts and environment

- [ ] **Google Cloud dev/staging project** (already exists for Calendar): enable the **Gmail API**, **Drive API** and **Google Picker API**; add the `drive.file` and `gmail.readonly` scopes to the Testing-mode consent screen; create a **Picker API key** restricted by HTTP referrer to the local and staging web origins; add redirect URIs.
- [ ] **Pub/Sub topic** `gmail-push-staging` with the Gmail service account granted publish rights, and a push subscription to the staging webhook (only if D-13 is approved).
- [ ] **Synthetic Google test accounts**: at least two (one per DEV world used in staging), registered as test users. Load each with that world's Drive files and emails using the seeding tools in F12 (A27). **Never personal accounts.**
- [ ] **Neo4j 5 Community** pulled locally (Compose `world-model` profile, §10). Docker Desktop memory raised to at least 8 GB.
- [ ] **DVC remotes** (still open from MVP 1) — required before DS4 tags a dataset.
- [ ] Optional: **staging VM** (4 vCPU / 16 GB is enough for staging; the main plan's 8 vCPU / 32 GB sizing is for staging + pilot), domain, DNS and Caddy (D-13).

### 2.4 Main-plan dependencies (Appendix A) — the critical path

| MVP 2 epic | Main-plan dependency | State |
|---|---|---|
| MVP2 1 Identity | MVP1 4–6 | Built (`mvp1-rc1`) |
| MVP2 2 Conflict and relationships | MVP2 1 | — |
| MVP2 3 Neo4j projection | MVP2 1–2 | — |
| MVP2 4 Drive | MVP1 7 (connector SDK + Calendar) | Built |
| MVP2 5 Gmail | MVP1 7 | Built |
| MVP2 6 Hybrid retrieval and explanations | MVP2 1–5 | — |
| MVP2 7 Commitments and contradiction review | MVP2 2, 5–6 | — |
| MVP2 8 Meeting/project preparation | MVP2 4–7 | — |
| MVP2 9 Primary Workflow Readiness | MVP2 1–8 | — |

MVP2 4 and MVP2 5 (connectors) can start **on day one** in parallel with MVP2 1, because they only need MVP 1's connector SDK and the new mock providers (F11).

---

## 3. Team lanes and ownership

The main plan's workstreams are Data, Intelligence, Experience and Platform. MVP 2 keeps MVP 1's lanes and adds lane **X** for the extension, which one team member is working on now. Fill in the names.

| Lane | Owner | Responsible for in MVP 2 |
|---|---|---|
| **P — Platform / backend** | ______ | F11 mock providers; MVP2 4 Drive, MVP2 5 Gmail, MVP2 11 staging/push; Neo4j infrastructure in MVP2 3; Compose, CI, security; MVP 1 item 7 |
| **D — Data and datasets** | ______ | F12 generator, DS4–DS6, MVP2 1 identity, MVP2 2 conflicts and relationships, MVP2 3 projection logic, F13 scorers for E04/E05/E09–E11 (with I); MVP 1 items 3 and 6 |
| **M — Models and model evaluation** | ______ | Email-aware extraction and relation/commitment prompts, brief generation and judges, model comparison (D-14), embedder confirmation; MVP 1 items 1, 2, 4 |
| **E/I — Experience and intelligence** | ______ | MVP2 0 UX, MVP2 6 hybrid retrieval and explanations, MVP2 7 commitments and conflict cards, MVP2 8 briefs, MVP2 10 feedback reranking; all MVP 2 screens |
| **X — Browser extension** | Zarsham Waleed (`zarshamwaleed`) | Independent workstream (main plan): keeps the extension green against the mock backend; reviews the identity and deletion contracts MVP 2 builds (§3.1); optional B1 + B2 if D-15 is approved |

**Capacity note.** With one person on lane X, three people cover four lanes. The plan therefore pairs lanes D and M on one person only if the claim-F1 work (MVP 1 item 1) is finished first; otherwise lane M's MVP 2 work (prompts for email, briefs) slips behind MVP2 5. §9 orders the work so the critical path is P → D → E/I, with M feeding in at three handoffs.

**Rules** (unchanged from MVP 1):

- Every epic has one owner and one reviewer from another lane.
- Pull requests touching `migrations/`, `packages/contracts-*`, `auth/`, `policy/`, `deletion/` **or any identity merge/unmerge code** need **two** approvals (identity is added for MVP 2 because a wrong merge leaks one person's context into another's).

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
| A14 | MVP 1 moved push channels to MVP 2 (A5). Push needs a public HTTPS URL, which local machines don't have; the main plan has no MVP 2 epic for staging or channel renewal. | Add **MVP2 11 — Staging environment and push channels**: Calendar and Drive watch channels and Gmail Pub/Sub push **in staging only**; local and CI stay on polling. If D-13 isn't approved by the time MVP2 5 is done, MVP 2 stays polling-only and push moves to MVP4 7. Polling is always the fallback. |
| A15 | The mock providers implement only OAuth and Calendar. Drive and Gmail can't be developed or tested offline. | Add **F11 — Mock Gmail, Drive and Picker providers** with fault injection, before MVP2 4–5. |
| A16 | MVP 2 needs two more worlds (DEV-03, VAL-02), Gmail and Drive renders for the MVP 1 worlds, and gold sets for identity (E04), relations (E05), conflicts (E11), forgetting (E10), memory across sessions (E09), reranking (E15) and the primary workflow (E21). No epic produces them. | Add **F12** (generator: email, Drive and meeting renderers), **DS4** (worlds), **DS5** (identity and relation gold) and **DS6** (workflow, conflict, forgetting and reranking gold), and **F13** (harness scorers for those metrics). |
| A17 | "Uploaded email/document fallback" has no defined format; MVP 1 accepts only PDF, DOCX and TXT. | Accept **`.eml`** as a fourth upload format, parsed by the same email normalizer as Gmail (headers → identity observations; quoted replies and signatures stripped). `.mbox` stays an internal test adapter. Decision D-12. |
| A18 | Conditions: the main plan defines A, B, B′, C, D and ablations D−graph, D−feedback, D−temporal, but D needs proactivity (MVP 3). | In MVP 2, **C** gains the graph retriever, hybrid fusion and identity. Run **C−graph** and **C−temporal** as development ablations so MVP 2 has evidence for the graph and temporal contributions. The formal D-ablations stay at MVP 5. |
| A19 | The primary workflow's scheduled trigger uses the Timing Engine (MVP 3). | MVP 2 schedules briefs with MVP 1's Suggestion v0 `meeting_prep_due` rule and a **fixed T−2 h** delivery (the main plan's "fixed-time baseline" for E18), in-app only. The Timing Engine replaces it in MVP 3. |
| A20 | MVP 1's `entities` table has no aliases, candidates, decisions or redirects, and `resolve_entity` matches exactly. Changing the key would break facts, commitments and Chroma metadata. | Expand, don't re-key: keep every MVP 1 `entities.id`; add the identity tables; **backfill** aliases from existing extraction mentions and calendar attendee observations; re-point through `entity_redirects` only. |
| A21 | MVP 1's `commitments` table is minimal. Commitment **tracking** (status, reminders) is an MVP 3 workflow. | MVP 2 completes the table (owner, counterparty, due precision, `uncertain`, evidence links), adds the owner/date confirmation path and shows commitments in briefs. **No reminders** until MVP 3. |
| A22 | D-07 is still open. | Build the brief as typed node functions (`authorize → resolve_meeting → window → retrieve_slots → detect_changes → commitments → conflicts → sufficiency → generate → ground → deliver`), each with typed input/output state, so it can be wired into LangGraph later without a rewrite. |
| A23 | Qwen3.5-4B meets retrieval and grounding targets on short answers, but briefs are long, multi-section and multi-source. | Lane M runs a brief scorecard on DEV cases with Qwen3.5-4B and Qwen3.5-9B (both already in `model-eval/`), plus a hosted model on synthetic data only (ADR 004). Choose the brief generator by quality and p95 latency (< 30 s, provisional). Keep the extraction model unless claim F1 improves with the larger one. |
| A24 | The extension status document proposes building B1 (device tokens) and B2 (event ingestion) early; the main plan places them at MVP 4. | Optional, needs approval (D-15). Lane X only; P reviews. B2 may write `source_items` and `evidence` but not `activity_events` (MVP 3). Never on MVP 2's critical path. |
| A25 | Neo4j Community has one database, so RLS doesn't protect it. | All Cypher goes through one repository that injects `$user_id`; CI lints for raw Cypher outside it; every returned ID is revalidated in PostgreSQL. The isolation suite and E12 deletion verification are **extended to Neo4j**. |
| A26 | ADR 001 says later MVPs continue in `mvp1/`. A folder named `mvp1` holding MVP 2 code is confusing. | Keep code in `mvp1/` (no rename during MVP 2: renaming breaks CI path filters, CODEOWNERS and open branches). `mvp2/` holds this plan, MVP 2 evidence and the readiness record. A rename to `app/` may be proposed as an ADR after Gate 4. |
| A27 | Loading synthetic emails and Drive files into real test accounts needs write access the product must never request. | A separate **seeding tool** in `tools/world-generator` with its own OAuth client, used only on the synthetic test accounts, imports a world's emails (`messages.import`) and uploads its Drive files. Its scopes never appear in the product's consent screen. Fallback: send a reduced set by hand. |

---

## 5. Dataset plan: worlds, email, Drive and gold sets

Owner: **lane D**, with lane M for annotation of extraction-style gold and lane I for workflow gold.

### 5.1 Decisions this plan uses

- **Still synthetic only.** No real mailbox or Drive is used, including for the staging proof.
- **Split unchanged.** The eight world seeds were assigned to partitions in MVP 1. MVP 2 builds **DEV-03** and **VAL-02** fully, and adds Gmail and Drive renders to **DEV-01, DEV-02 and VAL-01**. Each world's ledger already covers every source type (MVP 1 §5.1), so the MVP 1 facts don't change; MVP 2 adds email and Drive *evidence* for them, plus new facts introduced only through email.
- **Locked test.** The custodian (E-06) generates TEST-01..03 with the same generator version, including their email and Drive parts. Implementers never see them.

| World | Partition | MVP 2 work | Persona | Timezone |
|---|---|---|---|---|
| DEV-01 | Development | + Gmail, + Drive, + meeting scenarios | Final-year software-engineering student | Asia/Karachi |
| DEV-02 | Development | + Gmail, + Drive, + meeting scenarios (the demonstration world) | Product/project manager | Europe/London |
| **DEV-03** | Development | **New**, all sources | Professional doing a part-time master's | Asia/Dubai |
| VAL-01 | Validation | + Gmail, + Drive, + meeting scenarios | Graduate researcher and TA | Asia/Karachi |
| **VAL-02** | Validation | **New**, all sources | Freelance consultant with several clients | America/New_York |
| TEST-01..03 | Locked test | Custodian only | Custodian | Custodian |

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
| Roman Urdu thread | 1 | Scored separately |
| Newsletters / noise in an **unselected** label | 3 | Must never be fetched |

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
| Injection in an email | 1 | Ignored, flagged | E29 |
| Roman Urdu cross-source | 1 | Scored separately | E32 |

About **21 new cases per world**, so about **51 per world** in total (provisional; the dataset specification records the final count).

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

Same rules as MVP 1 (§5.4 and §5.6 of the MVP 1 plan): specs, seeds and audits in git; rendered outputs in DVC; the locked test only on the custodian's encrypted remote; manifests with SHA-256 of every file, generator version and git SHA, seed, model and prompt versions; fixed metadata timestamps so hashes are stable. New world-package folders:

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

Owner: **lane M**. All model calls go through the F5 gateway; hosted models process **synthetic data only** (ADR 004, proposed).

| Step | Work | Output | Handoff |
|---|---|---|---|
| M9 | **Close claim F1** (MVP 1 item 1): recall-focused prompt v3 (one claim per predicate instance, list-valued predicates), compare with Qwen3.5-9B; fix c022's failure class (a value from a related but different context) | Extraction report v2; prompt `extraction/v3.md` | Before DS4 is loaded |
| M10 | **Embedder decision** (MVP 1 item 4): `qwen3-embedding:0.6b` vs `bge-m3` on DEV E06 including Roman Urdu | Registry entry; re-embed job if it changes | Before DS4 is loaded |
| M11 | **Email-aware extraction**: header/quoted-text-aware prompt section, commitment schema with `owner_confidence`, relation extraction with ownership ("Ali's supervisor" vs "my supervisor") | Prompts `extraction/v3.md` (email section), `relations/v1.md`, `commitments/v2.md` | Before MVP2 2 and MVP2 7 |
| M12 | **Brief generation and judges**: `MeetingBrief v1` structured output with per-item evidence IDs; template fallback; traceability judge for brief items | Prompts `brief/v1.md`, `judge_brief/v1.md` | Before MVP2 8 |
| M13 | **Brief scorecard** (A23, D-14): Qwen3.5-4B vs 9B vs one hosted model on DEV meeting gold; quality, p95 latency, VRAM | `eval/reports/model-selection-v2.md`; registry update | MVP2 8 |
| M14 | **Re-check on VAL** before MVP2 9 (validation only; nothing tuned on it) | Model-selection report v2.1 | MVP2 9 |

**Which tasks stay deterministic (no model):** identity scoring and policy, conflict resolution, change detection, independence grouping, graph projection, eligibility, fusion, Why-not (rendered from recorded scores only, never from free LLM reasoning).

---

## 7. Architecture changes in MVP 2

### 7.1 Components touched (main-plan component numbers)

| Component | MVP 2 change | Backend package |
|---|---|---|
| C05 Connector SDK | Push channels, channel renewal, webhook verification; Drive and Gmail adapters | `connectors/sdk`, `connectors/google_drive`, `connectors/gmail` |
| C08–C09 Ingestion/parsing | Google Docs/Sheets export, `.eml` and Gmail message normalization (quoted replies, signatures, HTML → text) | `ingestion`, `parsing`, new `email/` |
| C11 Extraction | Email-aware extraction, relations, full commitments | `extraction` |
| C12 Identity | **New**: mention intake, blocking, features, scoring, per-source policy, review queue, merge/unmerge | **new `identity/`** |
| C13 World state | Global conflict hierarchy, origin independence, relationship versions, conflict groups | `memory/world_state.py` → split into `world_state/` |
| C14–C15 Projections | Neo4j projector, reconciliation, backfill, graph fallback | `projection/`, new `projection/graph/` |
| C16–C17 Retrieval/evidence | Graph retriever, hybrid fusion, independence grouping, evidence package v2, explanations | `retrieval`, new `evidence/`, `answers` |
| C25 (v0) Suggestions | Scheduled brief delivery via `meeting_prep_due` + fixed T−2 h (A19) | `suggestions` |
| C28 Feedback | Relevance reranking handler, trust capture | new `feedback/` |
| C29 Deletion | Neo4j added to the cascade and verification; Gmail label-removal and Drive trash semantics | `deletion` |
| Workflows | **New** meeting/project preparation | new `briefs/` |

### 7.2 Schema rollout (main plan, *Incremental schema rollout matrix*, MVP 2 row)

Forward-only Alembic migrations, one feature group each, numbered at merge (MVP 1 ends at `0017`). Every migration ships with an RLS test, a data-class access test, a downgrade/restore note and its projection/reconciliation procedure.

| Planned migration | Tables / changes | Epic |
|---|---|---|
| `identity` | `entity_aliases`, `identity_candidates`, `identity_decisions`, `entity_redirects`; `entities.status`, `row_version`; alias backfill (A20) | MVP2 1 |
| `relationships_conflicts` | `relationships`, `relationship_evidence`; conflict groups (`facts.group_status` widening, `conflict_groups` view); `evidence.origin_fingerprint` index | MVP2 2 |
| `graph_projection` | `projection_status` rows for store `neo4j`; `reconciliation_runs`; `processing_jobs` checkpoint for backfill; `feature_flags` row `capability.graph` | MVP2 3 |
| `drive` | Drive source/item fields (picked file ID, export MIME, provider checksum, `too_large`, `trashed`), `connector_cursors` start-page token | MVP2 4 |
| `gmail` | Selected labels on `sources`, message/thread items, label-state history, `excluded_at`, attachment toggle | MVP2 5 |
| `webhook_channels` | Channel ID, resource ID, token hash, expiry, state | MVP2 11 |
| `commitments_full` | Owner/counterparty entities, due precision, `uncertain`, confirmation fields, `commitment_evidence` | MVP2 7 |
| `meeting_briefs` | `meeting_briefs`, `brief_items`, `brief_item_evidence`, `outdated_at`, `missing_access` | MVP2 8 |
| `feedback_rerank` | `query_signatures`, `retrieval_feedback_weights`, `explanation_trust` aggregates | MVP2 10 |

### 7.3 API additions (`/api/v1`, additive minor changes)

From the main plan's endpoint catalogue (MVP 2 rows) plus the endpoints this plan needs. Every addition is recorded in `CHANGELOG-API.md`, regenerated into `packages/api-client`, and covered by the generated cross-user isolation test.

| Area | Endpoints | Source |
|---|---|---|
| Identity | `GET /identity/reviews`, `POST /identity/reviews/{id}` `{decision: same \| different \| not_sure}`, `POST /entities/{id}/unmerge`, `GET /entities/{id}` (aliases, relationships, evidence) | Main plan + `GET /entities/{id}` proposed |
| Explanations | `GET /answers/{id}/explanation` (Why, Why-not, graph paths) | Main plan |
| Briefs | `POST /briefs` `{calendar_event_id \| project_entity_id}`, `GET /briefs/{id}`, `GET /briefs?event=` | Main plan + list proposed |
| Conflicts | `GET /conflicts`, `POST /conflicts/{id}/resolve` `{keep \| choose_other \| mark_both_wrong, version_id?}` | **Proposed** (ConflictCard in the main plan has no endpoint) |
| Commitments | `GET /commitments`, `POST /commitments/{id}/confirm`, `PATCH /commitments/{id}`, `POST /commitments/{id}/not-mine` | **Proposed** |
| Connections | `POST /connections/google_drive/start`, `POST /connections/gmail/start` (incremental authorization on the existing Google account), `GET /connections/{id}/selectable-sources` (Gmail labels), `POST /sources/drive/picked` `{file_ids, authority_tag?}` | Main plan pattern + Drive picked endpoint proposed |
| Webhooks | `POST /webhooks/google/calendar`, `POST /webhooks/google/drive`, `POST /webhooks/google/gmail` (Pub/Sub push, JWT verified) | Main plan (`api/webhooks/`) |
| Uploads | `.eml` accepted by `POST /uploads` | A17 |

**New outbox events:** `entity.created/merged/unmerged`, `relationship.version_created`, `conflict.opened/resolved`, `commitment.changed`, `brief.generated/outdated`, `source.connection_changed` for Drive and Gmail. Payloads carry IDs and enums only, never content.

### 7.4 Neo4j projection (summary)

- **Capability flag** `capability.graph` (off by default in the `memory` profile, on in `world-model`).
- **Labels and relationships** as in the main plan's *Derived stores*; MVP 2 projects `Person`, `Organization`, `Project`, `Course`, `Event`, `Document`, `Topic`, `Commitment` and the relationships `WORKS_ON`, `MEMBER_OF`, `SUPERVISES`, `ATTENDS`, `ORGANIZES`, `HAS_DEADLINE`, `MENTIONS`, `ABOUT_TOPIC`, `EVIDENCED_BY`, `OWES`, `SUPERSEDES`. Goal/milestone/task labels wait for MVP 3.
- Every node and edge carries `canonical_id`, `user_id`, `row_version`, `claim_status`; superseded edges are kept for history; default traversals filter `claim_status = 'current'`.
- **Writes only from the projector**; agents and retrievers read through `GraphRepository`, which injects `$user_id`.
- **Fallback**: when Neo4j is down or the flag is off, the graph retriever uses a bounded PostgreSQL recursive CTE over `relationships` (≤ 2 hops) and projections queue. Answers mark the graph retriever as "degraded" in the evidence package.

---

## 8. Work breakdown and commit plan per module

Each epic lists: **objective · depends on · lane · size · build · done when · commits**.

- **Commits** are the planned squash commits to `main`, one per module, each with its tests (§13).
- **Sizes** are rough relative estimates: S = small, M = medium, L = large.
- Every epic finishes with an evidence commit `docs(mvp2): record <epic> evidence`, which adds `mvp2/evidence/<epic>.md` and updates [§16](#16-status-tracker).

### Phase 0 — Close-out and decisions

**G1 — MVP 2 decisions and accounts** · depends: — · lane: all · S

- Build: resolve §2.2 (D-07, D-10 to D-16, E-06, A13–A27); create the §2.3 accounts and keys; assign owners in §3 and §16; add lane **X** to `.github/ISSUE_TEMPLATE/epic.yml`; open one GitHub epic issue per epic in §8 with the `mvp:2` label.
- Done when: the decision record rows are signed and the accounts exist.
- Commits:
  - `docs(mvp2): record MVP 2 decisions`
  - `chore(repo): add extension lane and MVP 2 labels to issue templates`

**C1 — Close MVP 1** · depends: — · lanes M, D, P, E · M

- Build: the eight items in §2.1 — claim F1 and c022 (M9), corrected DS2 gold review and merge, embedder decision (M10), DS1 audits, DS3 RPWC renders, DVC remote, the Calendar 7-day expiry check, the screen-recorded demonstration, and the sign-off of Grounded Memory Readiness.
- Done when: `mvp1/docs/evidence/grounded-memory-readiness.md` is signed and the tag `mvp1` exists. **MVP2 9 can't be signed before this.**
- Commits (in `mvp1/`, following the MVP 1 plan's rules):
  - `feat(extraction): add prompt v3 for claim recall`
  - `data(datasets): adopt corrected DS2 gold`
  - `docs(eval): record embedder decision and re-run baseline`
  - `docs(mvp1): record Grounded Memory Readiness` → tag `mvp1`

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

**DS4 — MVP 2 worlds** · depends: F12, C1 (embedder decided), E-06 · lane D · L

- Build: run the pipeline for DEV-03 and VAL-02 (all sources) and add Gmail/Drive/meeting parts to DEV-01, DEV-02 and VAL-01; audit; DVC push.
- Done when: §5.2–5.5 counts are met, audits signed, tag `datasets-mvp2-v0.1.0`.
- Commits:
  - `data(datasets): add Gmail, Drive and meeting parts to DEV-01, DEV-02 and VAL-01`
  - `data(datasets): add DEV-03 world spec, manifest and audit`
  - `data(datasets): add VAL-02 world spec, manifest and audit`

**DS5 / DS6 — Gold sets** · depends: DS4 · lanes D (+M for spans, +I for meeting gold) · M

- Done when: the §5.6 sizes are met, 20% double-annotated where listed, agreement recorded.
- Commits:
  - `data(datasets): add identity and relation gold`
  - `data(datasets): add meeting, conflict, forgetting, longitudinal and reranking gold`
  - `data(datasets): extend extraction gold with email spans`

**F13 — Evaluation harness for MVP 2** *(added, A16, A18)* · depends: MVP 1 F10, DS4 (DEV-01 first) · lanes D + I · M

- Build, in `eval/`:
  - world loader replays Gmail and Drive timelines through the mock providers with the simulated clock;
  - condition flags `C-graph` and `C-temporal` (A18);
  - scorers: `identity.py` (E04: pairwise P/R/F1, B-cubed, false-merge rate), `graph.py` (E05), `conflicts.py` (E11, with the "newest wins" baseline), `forgetting.py` (E10, obsolete-use rate, false-premise correction), `longitudinal.py` (E09), `rerank.py` (E15), `brief.py` (E21: contextual correctness, traceability, source P/R, commitment F1, change recall, contradiction recall, missing-access correctness, timing);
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

- Build: wireframes (added to `mvp1/docs/web/wireframes.md`) for: Sources (Drive Picker with authority tag, Gmail label selection with privacy explanation, sync status per source, three disconnect choices for Drive and Gmail), People (entity page: aliases with their sources, relationships with current/former, merge history, Unmerge), Identity review ("Same person / Different people / Not sure"), Conflicts (ConflictCard), Commitments (confirm owner/date, Not mine, awaiting others), Brief (sections, citations, `missing_access`, outdated banner, Regenerate, section usefulness 1–5, "Something missing?"), the Why/Why-not panel in chat with graph paths.
- Done when: the wireframes are reviewed by the team.
- Commits:
  - `docs(web): add MVP 2 wireframes`

### Phase 2 — MVP 2 epics

**MVP2 1 — Backend-owned identity resolution** · depends: MVP1 4–6 · lane D · L

- Build, in new `identity/`:
  - migration `identity` with the A20 backfill (MVP 1 entity IDs unchanged);
  - mention intake from extraction proposals, calendar attendees, email headers, Drive owners and (later) extension observations — **raw observations only**;
  - blocking keys (normalized email, token-sorted name key, alias, login) and features (`email_exact`, `email_domain_match`, `name_jw`, `token_overlap`, `context_overlap` within 60 days, `role_account`, `source_type`, `conflicting_attribute`) with `rapidfuzz`;
  - the main plan's provisional logistic score and the **per-source policy table** (Browser, Gmail/Calendar, Contacts, GitHub/Jira, LLM extraction), loaded from `config/identity/policy-v1.yaml` and recorded as `policy_version` on every candidate;
  - `is_self` handling for "I", "me" and the user's own names and addresses;
  - merges as append-only `identity_decisions` plus `entity_redirects`; reads follow redirects;
  - **unmerge**: delete the redirect, restore alias ownership, re-point facts/relationships/commitments, re-project through the outbox;
  - review queue API and screens (§7.3); "Not sure" keeps separate with a 30-day re-ask suppression.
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

**MVP2 2 — Conflict and temporal relationship policy** · depends: MVP2 1 · lane D · L

- Build, in `world_state/` (split from `memory/world_state.py`, behaviour-preserving first):
  - the **full** global conflict hierarchy and the main plan's deterministic algorithm (steps 1–8), extending MVP 1's subset: `direct_participant`, newer-equal-authority for time-sensitive claims only, independent corroboration, `CORRECTION_CHALLENGED_BY_AUTHORITY`, `BELOW_USER_CONFIRMED(_MINOR)`, material-claim detection;
  - the **authority map** as versioned configuration (`config/authority/map-v1.yaml`): syllabus/course documents, calendar organizer copy, the user for preferences; Drive authority tag from pick time;
  - **origin independence**: `origin_fingerprint` from message ID, thread root and quoted-content hash for email; from file ID for Drive; forwarded and quoted copies share a fingerprint and don't count as independent;
  - `relationships` and `relationship_evidence` with ownership ("Ali's supervisor" is owned by Ali), `rel_status` current/former/possible, append-only versions;
  - conflict groups with `conflict.opened/resolved` events;
  - dependents re-evaluated on change (briefs outdated, suggestions withdrawn).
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

**MVP2 3 — Neo4j as a rebuildable projection** · depends: MVP2 1–2 · lanes D (projection) + P (infra) · M

- Build:
  - Compose `world-model` profile with Neo4j 5 Community (§10.2);
  - `GraphRepository` (official Python driver) — the **only** place Cypher lives; it injects `$user_id`; CI lint fails on Cypher strings elsewhere;
  - constraints (`canonical_id` unique per label) and `user_id` indexes;
  - graph projector consuming entity, relationship, fact, commitment, document and deletion events on its own Celery queue `projection.graph`; version checks against `projection_status`;
  - reconciliation (missing/stale/orphaned) nightly per user, and full rebuild/backfill (`autonoetic-admin backfill --store neo4j`);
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

**MVP2 4 — Selected Drive integration** · depends: MVP1 7, F11 · lanes P + E · M

- Build, in `connectors/google_drive/`:
  - provider-verification checklist `docs/connectors/google-drive-checklist.md` (exact scope, Picker requirements, export limits, change and watch semantics), **before code**;
  - incremental authorization adding `drive.file` to the existing Google connection;
  - Picker in the web app (API key restricted by referrer; the app ID set so picked files are granted to the app); `POST /sources/drive/picked` with optional authority tag;
  - initial fetch of picked files only; native-doc export (Docs → DOCX, Sheets → CSV text); `too_large` for oversized exports;
  - change cursor (`startPageToken` → `changes.list`), 15-minute polling (push in MVP2 11);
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

**MVP2 5 — Registered-test Gmail integration** · depends: MVP1 7, F11 · lanes P + M + E · L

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

**MVP2 6 — Hybrid retrieval and explanations** · depends: MVP2 1–5, D-07 · lanes I + M · L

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
  - `GET /answers/{id}/explanation` and the chat panel.
- Done when:
  - E06 on DEV: C ≥ C−graph and C ≥ B; Recall@10 ≥ 0.85 kept (provisional); the retrieval ablation is reported;
  - E08 grounded ≥ 90%, unsupported ≤ 5% on cross-source cases (provisional);
  - **E13 = 0** on every permission counterfactual (unselected label, unpicked file, Stop and Exclude, other user);
  - every path and citation in an explanation resolves and is eligible;
  - graph-down fallback answers correctly with the degraded flag.
- Commits:
  - `feat(retrieval): add entity hints and graph retriever with fallback`
  - `feat(retrieval): add hybrid fusion and independence grouping`
  - `feat(evidence): add evidence package v2 with disclosures`
  - `feat(answers): add Why and bounded Why-not explanations`
  - `feat(web): add explanation panel with graph paths`
  - `test(eval): add retrieval ablation and permission counterfactuals`

**MVP2 7 — Commitments and contradiction review** · depends: MVP2 2, 5–6 · lanes I + M + E · M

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

**MVP2 8 — Meeting/project preparation** · depends: MVP2 4–7, M12–M13 · lanes I + E · L

- Build, in new `briefs/`, as typed nodes (A22) following the main plan's 12-step processing sequence:
  1. authorize sources per purpose (none allowed → refuse with a reason);
  2. resolve the meeting: event, organizer, attendees → canonical entities; linked project by explicit link, shared `WORKS_ON` of ≥ 2 participants, or keyword match, each with a confidence; unresolved → organise by participants and ask "Which project is this meeting about?";
  3. previous-meeting window (series instance, or ≥ 50% participant overlap and same project within 60 days; else 30 days);
  4. slot retrieval (`meeting`, `participants`, `project_state`, `changes_since_last`, `commitments`, `deadlines`, `documents`, `open_questions`);
  5. change detection from fact versions created in the window (before → after);
  6. commitments from threads and notes in the window plus the table;
  7. contradiction check against conflict groups;
  8. sufficiency (`meeting` + (`project_state` or `documents`)); insufficient → minimal brief with explicit gaps;
  9. generate `MeetingBrief v1` (schema validator: every item except `questions` with `reason = missing_evidence` has ≥ 1 evidence ID); model failure → template brief from structured slots;
  10. ground: unsupported items removed, retry once, then keep only structured sections;
  11. deliver: manual "Prepare me" immediately; scheduled at T−2 h via Suggestion v0 (A19), in-app only;
  12. feedback: section usefulness 1–5, citation relevance, convincing, "Something missing?".
  - **Change trigger**: a new fact version, document version or email in a thread whose participants overlap the meeting, within 72 h before the event → regenerate and mark the old brief `outdated`;
  - `missing_access` always lists unconnected, disconnected or excluded sources and their effect;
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
  - `test(eval): add primary workflow evaluation E21`

**MVP2 10 — Feedback reranking and trust capture** *(added, A13; Should)* · depends: MVP2 6 · lane I · M

- Build: `query_signatures` (nearest centroid, cosine ≥ 0.85 provisional); Beta-smoothed weights `s = (pos − neg) / (pos + neg + 2)`; `score' = score_rrf × (1 + α·s)`, α = 0.3 (provisional); one-hop generalization; a negative weight never removes the only support for a required slot and **never affects eligibility**; trust aggregates `trust = (yes + 0.5·partial + 1) / (n + 2)` per user and explanation type; nightly aggregate recomputation; undo within 10 minutes.
- Done when: E15 relevance@5 +10% on DEV reranking pairs with correctness unchanged on a control set; "not convincing" leaves retrieval weights unchanged (main plan QA case 3); duplicate feedback is idempotent.
- Commits:
  - `feat(feedback): add query signatures and relevance reranking`
  - `feat(feedback): add explanation trust aggregates`
  - `test(eval): add feedback reranking evaluation E15`

**MVP2 11 — Staging environment and push channels** *(added, A14)* · depends: MVP2 4–5, D-13 · lane P · M

- Build: staging Compose project with Caddy (automatic TLS) on the VM; secrets with SOPS + age; webhook routes with verification (Calendar/Drive channel token compared in constant time; Gmail Pub/Sub JWT audience and issuer checked); `ensure_push_channel` for Calendar and Drive; Gmail `watch` on selected labels; channel renewal scan on the scheduler (stop the old channel only after the replacement succeeds); push enqueues incremental sync, **polling stays on as the fallback** and hourly reconciliation catches missed pushes; runbooks for channel renewal failure and weekly Gmail reauth.
- Done when: in staging, an edit to a synthetic account's calendar, picked Drive file and labelled email each reaches the app within the provisional lag target through push; a forged webhook is rejected and audited; a lost push is caught by reconciliation; renewal is shown working on a short-expiry test channel.
- Commits:
  - `chore(infra): add staging Compose project with Caddy and SOPS secrets`
  - `feat(connectors): add webhook verification and push channel renewal`
  - `feat(gmail): add Pub/Sub watch for selected labels`
  - `docs(runbooks): add channel renewal and Gmail reauth runbooks`

### Phase 3 — Readiness

**MVP2 9 — Demonstrate Primary Workflow Readiness** · depends: MVP2 1–8, 10 (or its recorded cut), 11 (or its recorded cut), DS4–DS6, F13, C1 · all lanes · M

- Build:
  - the deterministic cross-source demonstration (§1) as `eval/autonoetic_eval/demonstration_mvp2.py`, through the real API and workers with scripted models (and `--model gateway` for the real ones), including Neo4j stopped mid-run and the Gmail Stop-and-Exclude step;
  - the MVP 2 evaluation report: A, B, B′, C, C−graph, C−temporal on DEV and VAL worlds (VAL for calibration only; **no locked-test access**), with E04, E05, E06, E08, E09, E10, E11, E12, E13, E15, E21, E26, E28, E29;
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
  B8 & F10 & S11 & DS56 & F13 & C1 --> R9[MVP2 9 Readiness]
```

**Order of work in each lane** (lanes run in parallel):

| Lane | Order |
|---|---|
| P | G1 accounts → F11 → MVP2 4 (Drive) → MVP2 5 (Gmail) → MVP2 3 infra (Neo4j Compose, lint, isolation) → MVP2 11 → C1 item 7 alongside |
| D | C1 items 3, 6 → F12 → DS4 (DEV-02 first: it is the demonstration world) → MVP2 1 → MVP2 2 → MVP2 3 projector → DS5/DS6 → F13 scorers (with I) |
| M | C1 items 1, 2, 4 (M9, M10) → M11 email/relations/commitments prompts → M12 brief prompts and judge → M13 brief scorecard → M14 VAL re-check |
| E/I | MVP2 0 → Drive/Gmail screens (with P) → people/identity screens (with D) → F13 brief scorer → MVP2 6 → MVP2 7 → MVP2 8 → MVP2 10 |
| X | Extension maintenance against the mock; review MVP2 1, 2 and 3 contracts (§3.1); optional B1 + B2 (D-15) |

**Where the lanes meet:**

- **MVP2 1–2:** lane D's identity and conflict rules meet lane M's email extraction (mentions, relations, commitments).
- **MVP2 6:** retrieval meets the graph and both new connectors.
- **MVP2 8:** everything meets the meeting gold and the brief model.
- **MVP2 9:** everything meets the audited DS4–DS6 worlds and the staging proofs.

Until DS4 is ready, lanes P and I develop against **DEV-01 with Gmail/Drive** rendered by F12 (generated first), and the mock providers' hand-written smoke fixtures.

**Suggested waves** (calendar dates are assigned by the team after capacity review, main plan):

| Wave | Content | Exit |
|---|---|---|
| 1 | G1, C1 (start), F11, F12, MVP2 0, MVP2 1 | Mocks serve a world; identity merges/unmerges on MVP 1 data |
| 2 | MVP2 4, MVP2 5, MVP2 2, DS4, C1 (finish) | Drive and Gmail sync on mocks; conflicts across sources; `mvp1` tagged |
| 3 | MVP2 3, MVP2 6, DS5/DS6, F13 | Hybrid retrieval with graph and fallback; scorers live |
| 4 | MVP2 7, MVP2 8, MVP2 10, MVP2 11 | Briefs pass on DEV; staging proofs |
| 5 | MVP2 9 | `mvp2-rc1`, evaluation, review, `mvp2` (Gate 4 mid-defense) |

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
| **`world-model`** | memory + **neo4j**, **graph-worker** (Celery, queue `projection.graph`) | Default for MVP 2 development |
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
- **Separate queues** so a Neo4j outage never blocks chunk projection, parsing or sync: `default`, `projection.chroma`, `projection.graph`, `sync.google`.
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
| `web` | Playwright for Drive Picker (stub), Gmail labels, identity review, conflicts, commitments, brief and explanation panel; axe checks on each |
| `commit-policy` | Unchanged |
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

- Two approvals for migrations, contracts, auth, policy, deletion and identity merge/unmerge code (§3).
- A change to scope, schema or provider behaviour updates the contract, migration, fixture, test and traceability row **in one pull request** (main plan *Traceability update rule*).
- Expand → backfill → switch → verify → contract for any breaking schema change (e.g. the `world_state` split and the identity backfill).

---

## 12. MVP 2 acceptance evidence

The main plan's MVP 2 acceptance items, each mapped to how it is measured. Targets marked provisional are calibrated on validation data only. Safety invariants are **zero** and are never relaxed.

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
| Latency and cost | E26 (brief p95), E28 | Brief p95 < 30 s (provisional); cost reported |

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

- **Branch per epic:** `mvp2/<epic-id>-<slug>`, for example `mvp2/i1-identity-resolution`, `mvp2/g5-gmail`.
- **Module = one squash commit on `main`.** The messages in §8 are the plan. Merge only when its tests pass.
- **Pull request:** states the epic, the module, the tests run and the evidence; no attribution; 1 approval, or **2** for `migrations/`, `packages/contracts-*`, `auth/`, `policy/`, `deletion/` and identity merge/unmerge code.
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
| `mvp1` | Grounded Memory Readiness signed (C1) |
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
| ADRs | `mvp1/docs/adr/NNN-*.md` (copy `000-template.md`) | Every material decision. Expected: **005** Neo4j projection and tenant isolation (A25); **006** Gmail scope, route and minimization (D-10); **007** Drive Picker and `drive.file` (D-11); **008** `.eml` upload fallback (A17); **009** identity policy v1 (D-16); **010** brief workflow wiring (D-07 outcome) |
| Provider checklists | `mvp1/docs/connectors/gmail-checklist.md`, `google-drive-checklist.md` | Before connector code; re-checked before Pilot Readiness |
| Runbooks | `mvp1/docs/runbooks/` | Neo4j rebuild and reconciliation; channel renewal failure; weekly Gmail reauth; dead-letter triage for Gmail/Drive; identity unmerge on request |
| API changelog | `mvp1/CHANGELOG-API.md` | Every endpoint addition |
| Dataset docs | `mvp1/datasets/CHANGELOG.md`, world audit reports, annotation handbook additions (identity, relations, meeting gold) | DS4–DS6 |
| Wireframes | `mvp1/docs/web/wireframes.md` | MVP2 0 |
| Setup | `mvp1/SETUP.md` world-model and mocks sections | MVP2 3, F11 |
| Readiness record | `mvp2/evidence/primary-workflow-readiness.md` (same structure as MVP 1's: invariants, acceptance table, deliverables, what blocks signing, sign-off) | MVP2 9 |
| Traceability | Main plan Appendix C rows for identity, conflict, hybrid retrieval, meeting preparation | When each requirement's evidence lands |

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
| Claim F1 stays below 0.75 | MVP 1 can't be signed, so MVP 2 can't be signed | Record the shortfall with the larger-model comparison; the team may accept a documented deviation at sign-off |
| Neo4j instability or laptop memory (R8) | Graph epics slow | Capability flag off; PostgreSQL bounded traversal keeps the same ablation; `memory` profile for those not on graph work |
| Identity false merges above 2% | Safety metric fails | Tighten bands (more "ask user"); never relax the false-merge target to pass |
| No staging VM (D-13) | No push, no public webhooks | Polling only (A14); push moves to MVP4 7 |
| Capacity: three people on four lanes (R1, R12) | Late Gate 4 | Apply the cut order below |
| Brief latency on local hardware | p95 > 30 s | Template sections first, narrative streamed; larger model only for synthesis; hosted model on synthetic data for evaluation runs |
| Locked-test leakage (more worlds being generated) | Invalid final results | Custodian generates TEST worlds; near-duplicate checks across partitions; implementers never see TEST |
| Extension early integration pulls core capacity | Core slips | B1 + B2 only if D-15 approved and lane X does it |

**Cut order if Primary Workflow Readiness is late** (main plan contingency hierarchy, applied to MVP 2; cut from the top):

1. MVP2 11 push channels → polling only.
2. MVP2 10 feedback reranking and trust capture → feedback stays captured, handlers move to MVP 3 (the main plan already lists reranking as Should).
3. Why-not → kept only for conflicts and superseded values.
4. Gmail live sync → keep the connector on mocks and the `.eml` fallback; staging proof deferred.

**Never cut:** identity with reversible unmerge, the conflict hierarchy, Neo4j or its PostgreSQL fallback with the graph ablation, the brief with full citations and `missing_access`, permission counterfactuals, deletion and isolation invariants.

---

## 16. Status tracker

Update this table in every epic evidence commit.

| Epic | Lane | Owner | Status | Evidence |
|---|---|---|---|---|
| G1 MVP 2 decisions and accounts | all | | Not started | |
| C1 Close MVP 1 | M, D, P, E | rayyanfaisal475207 | **In progress** (from 2026-12-03): the items that need no model (§2.1 items 3, 5–8) first; model items 1, 2 and 4 follow | |
| F11 Mock Gmail, Drive, Picker | P | | Not started | |
| F12 Generator: email, Drive, meetings | D | | Not started | |
| DS4 MVP 2 worlds | D | | Not started | |
| DS5 / DS6 Gold sets | D, M, I | | Not started | |
| F13 Evaluation harness for MVP 2 | D, I | | Not started | |
| MVP2 0 UX design | E | | Not started | |
| MVP2 1 Identity resolution | D | | Not started | |
| MVP2 2 Conflict and relationships | D | | Not started | |
| MVP2 3 Neo4j projection | D, P | | Not started | |
| MVP2 4 Drive | P, E | | Not started | |
| MVP2 5 Gmail | P, M, E | | Not started | |
| MVP2 6 Hybrid retrieval and explanations | I, M | | Not started | |
| MVP2 7 Commitments and contradiction review | I, M, E | | Not started | |
| MVP2 8 Meeting/project preparation | I, E | | Not started | |
| MVP2 10 Feedback reranking (Should) | I | | Not started | |
| MVP2 11 Staging and push | P | | Not started (needs D-13) | |
| MVP2 9 Primary Workflow Readiness | all | | Not started | |
| X Extension (independent) | X | Zarsham Waleed | v1.0.0 built against the mock (`browser-extension` branch); integration at MVP 4 | `extension/` on that branch |

---

## 17. Where the code and documents live

**Code stays in `mvp1/`** (ADR 001: later MVPs continue in the same tree; A26). This folder holds the plan and MVP 2's evidence.

| Folder | MVP 2 contents | Epics |
|---|---|---|
| `mvp2/README.md` | This plan | — |
| `mvp2/evidence/` | Epic evidence and the Primary Workflow Readiness record | All |
| `mvp1/services/backend/autonoetic/identity/` | **New**: identity resolution | MVP2 1 |
| `mvp1/services/backend/autonoetic/world_state/` | **New** (split from `memory/world_state.py`): conflicts, relationships, authority | MVP2 2 |
| `mvp1/services/backend/autonoetic/projection/graph/` | **New**: Neo4j projector, repository, reconciliation | MVP2 3 |
| `mvp1/services/backend/autonoetic/connectors/google_drive/`, `connectors/gmail/` | **New** connectors | MVP2 4, 5 |
| `mvp1/services/backend/autonoetic/email/` | **New**: MIME, quotes, signatures, threads (Gmail and `.eml`) | MVP2 5 |
| `mvp1/services/backend/autonoetic/evidence/` | **New**: evidence package v2, explanations | MVP2 6 |
| `mvp1/services/backend/autonoetic/briefs/` | **New**: meeting/project preparation | MVP2 8 |
| `mvp1/services/backend/autonoetic/feedback/` | **New**: reranking and trust handlers | MVP2 10 |
| `mvp1/services/backend/autonoetic/api/webhooks/` | **New**: Google webhooks | MVP2 11 |
| `mvp1/apps/web/` | People, identity review, conflicts, commitments, briefs, explanations, Drive/Gmail sources | MVP2 0, 1, 4–8 |
| `mvp1/tools/mock-providers/` | Gmail, Drive, Picker mocks | F11 |
| `mvp1/tools/world-generator/` | Email, Drive, meeting and gold renderers; seeding tool | F12 |
| `mvp1/eval/` | New scorers, conditions, MVP 2 demonstration and reports | F13, MVP2 9 |
| `mvp1/config/` | `identity/policy-v1.yaml`, `authority/map-v1.yaml`, connector configuration | MVP2 1, 2, 4, 5 |
| `mvp1/prompts/` | `extraction/v3`, `relations/v1`, `commitments/v2`, `brief/v1`, `judge_brief/v1` | M9–M12 |
| `mvp1/infra/compose/` | `world-model` and `mocks` profiles; staging project | MVP2 3, 11, F11 |

**Working rules** (unchanged): synthetic data only; no secrets in git; Conventional Commits under §13; an ADR for every architectural decision; every epic meets the main plan's *Definition of Done* (Story, Epic, Connector, Workflow, MVP, Readiness milestone) before its status changes to Done.
