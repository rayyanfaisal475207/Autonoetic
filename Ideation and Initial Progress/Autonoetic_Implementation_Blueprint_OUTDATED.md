# Autonoetic — Implementation Blueprint

| Field | Value |
|---|---|
| Document | Project-wide implementation blueprint (architecture, data, contracts, evaluation, delivery) |
| Version | 0.1 — draft for supervisor and team review |
| Prepared | 26 September 2026 |
| Status | **Proposed.** Nothing in this document becomes an approved requirement until the team records it in the decision register (§4). |
| Governing inputs | `Autonoetic_Project_Specification.docx` v1.0 (19 Sep 2026); `Autonoetic_Browser_Extension_Scope_Specification.docx` (26 Sep 2026); `CONTEXT.md` (26 Sep 2026) |
| Time convention | Plan weeks W1–W34 start on the Monday after this blueprint is approved. Calendar dates remain open (spec §22.1). |

### Status labels used throughout

| Label | Meaning |
|---|---|
| **APPROVED** | An explicit decision in spec v1.0 or the approved extension specification. |
| **PROPOSED v1.1** | An entry in the `CONTEXT.md` v1.1 register. Not approved until recorded. |
| **PROVISIONAL** | An approved or proposed numeric value. Stored as versioned configuration, tuned only on validation data, frozen before the held-out test. |
| **OPEN** | Unresolved. Listed in §4.3 with an owner and a latest safe decision week. |
| **REQUIRES TEAM APPROVAL** | A new recommendation made by this blueprint. |
| **DEFERRED** | Deliberately outside the present FYP scope. |

---

## 1. Executive Summary

**What gets built.** Autonoetic is a web application (Next.js frontend, FastAPI backend) that maintains a per-user, evidence-backed Personal World Model. The model is built from uploaded documents and authorized Google sources, with GitHub, Tasks and browser activity added later. The system uses it to:

- answer questions with citations;
- prepare the user for meetings and projects;
- propose goal and work plans;
- deliver a small number of well-timed suggestions;
- execute a bounded set of calendar and task actions, only after exact confirmation.

**How it is built.**

- PostgreSQL is the only canonical store: state, permissions, provenance, audit and deletion all live there.
- ChromaDB (semantic) and Neo4j (graph) are derived, rebuildable projections. Changes reach them through a transactional outbox.
- Exactly three LangGraph agents do bounded reasoning: the **Orchestrator**, the **Memory Agent** and the **Planning Agent**.
- Everything else is a deterministic service the agents call as a tool: ingestion, OCR, connectors, identity resolution, behaviour features, need/timing/suggestion scoring, notifications, actions, deletion and evaluation.
- The browser extension is built independently against a versioned mock backend and integrated at W22–W24.

**How it is proven.** The research claim comes from spec v1.0:

> A persistent, evidence-backed personal world model improves contextual correctness and proactive usefulness over a stateless LLM and conventional RAG.

It is tested with four experimental conditions (A: stateless, B: conventional RAG, C: Autonoetic reactive, D: full Autonoetic). The tests run on 6–10 synthetic personal worlds split by whole world, plus a 5–10 user consented pilot. Thresholds are calibrated on validation data and frozen at **W27**, before the locked test runs at W28–W30. The evaluation harness is built in Phase 0/MVP 1, not at the end.

**How the eight months are used.**

| Phase | Weeks | Evidence gate (spec §18) | Headline outcome |
|---|---|---|---|
| Phase 0 — Foundations and contracts | W1–W2 | Gate 1 sign-off; Gate 2 started | Repo, schema v1, contracts v1, hardware profile, model shortlist |
| MVP 1 — Grounded memory | W3–W9 | Gate 2 feasibility; Gate 3 partial | Uploads + Calendar → cited chat, memory view, one suggestion/session, conditions A/B/C harness |
| MVP 2 — World model and primary workflow | W10–W15 | Gate 3 complete; **Gate 4 mid-defense** | Gmail + Drive, identity service, Neo4j projection, hybrid retrieval, Why/Why-not, meeting-preparation brief end to end |
| MVP 3 — Planning and proactivity | W16–W21 | — | Planning Agent, goals/milestones, behaviour services, need/timing/suggestion pipeline, secondary workflow |
| MVP 4 — Actions, extension and pilot readiness | W22–W26 | **Gate 5 pilot readiness**; calibration | Confirmed calendar/task actions, extension integrated, OCR, catch-up/briefings, security hardening, validation calibration |
| MVP 5 — Freeze, pilot and final evaluation | W27–W34 | **Gates 6, 7, 8** | Freeze at W27, pilot W27–W31, locked-test evaluation, counterfactual audit, final demo |

**Honest capacity statement.** The full Should-tier feature set does not fit comfortably into roughly 34 weeks for four people. This plan protects the research core (contingency levels 1–4) on the critical path. Behavioural profile depth, reflection, research discovery and the local-model mode are placed where they can be cut without harming evaluability (§33).

**Most important findings from reconciliation.**

1. `CONTEXT.md` omits several decisions that spec v1.0 finalized. These include the four experimental conditions, the 5–10 user pilot, the exclusion of voice, Gmail and Drive as Must integrations, and deferral of the Meet/Teams connector. Following the stated authority order, spec v1.0 governs where it is explicit. Each conflict is listed in §2.3.
2. All fifteen v1.1 entries remain **PROPOSED**. However, parts of V1.1-07, -10, -11, -13, -14 and -15 restate principles spec v1.0 already approved. §4.1 separates the approved core of each entry from its proposed extension.
3. Four decisions block coding and must be recorded before W3:
   - the hosted-model data policy (D-01);
   - the canonical schema enums (V1.1-06);
   - whether real data may be used before the pilot gate (D-03);
   - the Google OAuth publishing path (D-04).

---

## 2. Sources, Authority and Decision Status

### 2.1 Source inventory and how each is used

| Source | Date | Authority rank | Used for |
|---|---|---|---|
| `Autonoetic_Project_Specification.docx` v1.0 | 19 Sep 2026 | 3 (final core scope). Its explicit decisions are the latest approved core decisions and override older roadmap material (its §20.3). | Research claim, scope, workflows, safety, privacy, NFRs, evaluation protocol, gates |
| `Autonoetic_Browser_Extension_Scope_Specification.docx` | 26 Sep 2026 | 2 for extension-local behaviour | Extension behaviour, contract obligations, extension acceptance criteria. **Not yet committed to git; approval checklist unticked.** |
| `CONTEXT.md` | 26 Sep 2026 | 1 only where it records an explicit approval; otherwise consolidated direction | Constraints (three agents, four people, ~8 months), v1.1 proposals, UX commitments |
| `docs/02-moscow.md`, `Final FYP Document` | 8 Aug 2026 | 3 (MoSCoW), superseded where spec v1.0 conflicts | Tier baseline for features spec v1.0 does not address |
| `docs/04-mvp-roadmap/mvp1–5.md` | 8 Aug 2026 | 4 | MVP sequencing baseline and acceptance targets |
| `docs/03-architecture-pipeline.md`, blueprints, pipeline image | Jul–Aug 2026 | 5 | Layer vocabulary, legacy component inventory |
| `MVP1_IMPLEMENTATION_PLAN.md`, `MVP1_DATA_PLAN.md`, `MVP1&2_implementation_zarsham.docx` | Aug 2026 | 6 | Query pipeline, fact schema, Track A/B data, MVP2 retrieval design |
| Integrations document | — | 7 | **Missing from the repository.** Integration details below come from spec v1.0 §6, `CONTEXT.md` §9/§12.3 and official provider documentation (§14.15). |
| `Research Review/*.xlsx`, MatrAIx folder | Aug–Sep 2026 | 8 | Research grounding, evaluation methodology. MatrAIx has no documented role (OPEN D-19). |
| `model-eval/RPWC.zip`, `RPWC_Golden_Evaluation_Dataset.json` | 24–26 Aug 2026 | Data asset | Model-selection and development subset after audit (spec §12.7) |

### 2.2 Precedence rule applied

1. An explicit, approved decision wins over any older document.
2. The extension specification wins for extension-local behaviour. It does not decide system-wide memory, conflict or identity policy; those are core concerns (see V1.1-03 to V1.1-06).
3. Where `CONTEXT.md` and spec v1.0 disagree and neither records a later explicit approval, spec v1.0 governs and the conflict is logged below.
4. Where no source decides, this blueprint recommends a default and labels it **REQUIRES TEAM APPROVAL**.
5. The more ambitious option is never chosen merely because it is more ambitious.

### 2.3 Conflict register — `CONTEXT.md` / legacy material versus spec v1.0

| ID | Topic | `CONTEXT.md` / legacy position | Spec v1.0 position | Resolution applied in this blueprint | Status |
|---|---|---|---|---|---|
| X-01 | Agent count and role | Exactly three primary agents (Must) | Deterministic services by default; LangGraph and agent roles only where a bounded workflow requires them (§10.5, §20.3) | Both hold: exactly three agents, each a bounded LangGraph subgraph with typed I/O, tool allow-lists, step/time limits and approval checkpoints. Auth, tenant isolation, permission enforcement and canonical writes stay outside model control. | Compatible reading — confirm (D-02) |
| X-02 | Voice | Whisper STT + TTS for onboarding/interview | Voice excluded from evaluated scope; typed onboarding remains possible (§15, §20.3) | Guided onboarding is **typed only**. STT/TTS dependencies removed. | Spec governs |
| X-03 | Pilot | Four-person internal team pilot, 2 weeks (MVP 1) | 5–10 consented users, 2–3 concurrent, load test at 5 (§17.1) | Team members may be the first consented cohort (dogfooding) once minimum pilot-readiness controls pass. The formal pilot is 5–10 users at W27–W31. | Spec governs; dogfood rule OPEN (D-03) |
| X-04 | Real data before pilot | Track A: team gathers real documents now for the MVP 1 pilot | Real personal data only in the consented pilot; synthetic first (§14.1, §17.1) | Track A collection paused until the D-03 decision. Development uses synthetic data. | OPEN (D-03) |
| X-05 | Experimental design | "Stateless/RAG baseline where relevant" | Four conditions A–D, same LLM, same evidence (§13.1) | Four conditions implemented as feature-flagged pipelines from MVP 1 (§23). | Spec governs |
| X-06 | Integration tiers | Priority notes: Calendar, Gmail, Drive, GitHub, browser, Tasks | Must: docs, Gmail, Calendar, Drive/Docs. Should: Contacts, GitHub, Jira, Discord. Could: browser, YouTube, Slack. Deferred: X (§6) | Spec tiers govern. Google Tasks is not in any tier but is required by the approved task-action set → proposed as Should (D-07). | Spec governs; Tasks OPEN |
| X-07 | Meet/Teams | Process authorized artifacts when available | Meeting recording, automatic transcript capture and speech processing deferred; uploaded transcripts allowed as documents (§6.3) | Meet/Teams connectors **DEFERRED**. Transcripts enter as uploaded documents. A future connector design is outlined in §14.8. | Spec governs |
| X-08 | Hosted LLM | Hosted LLM behind a provider-agnostic wrapper is the initial implementation | Model strategy open; acceptance gate forbids unapproved external data transfer; local deployability is a selection criterion (§11.2, §20.3) | The provider-agnostic gateway is built. Use of a hosted provider on real pilot data requires an approved data-processing decision (D-01). Synthetic data may use approved hosted models. | OPEN (D-01) |
| X-09 | Neo4j timing | Neo4j Must from MVP 2 | Neo4j capability-triggered; required before graph evaluation or ablation (§10.7) | Introduced in MVP 2 because the graph contribution is contingency level 3 and a graph ablation is planned. The bounded-PostgreSQL fallback is kept. | Compatible |
| X-10 | Redis role | Redis + LangGraph short-term memory (Must) | Redis optional in prototype; required once async work begins (§10.7) | Redis used from W1 as queue broker, cache, rate limiter and locks. Durable LangGraph checkpoints stored in PostgreSQL (§7.3). | Compatible (R-03) |
| X-11 | Emotion/stress adaptation | Could Have | Emotional profiling excluded (§3.3) | Excluded unless separately re-approved. | Spec governs |
| X-12 | Counterfactual evidence auditing | Should Have; core contribution #8 | Legacy item to reconsider (§20.2) | Implemented as an evaluation procedure only (no product feature) in MVP 5, subject to D-10. | OPEN (D-10) |
| X-13 | Research contribution framing | Eight integrated contributions | Primary: empirical evaluation of an evidence-backed world model vs stateless and RAG; others secondary (§2.3) | The spec's research question and hypothesis are primary. `CONTEXT.md` items become measured secondary contributions. | Spec governs |
| X-14 | Memory decay | "Confidence, reinforcement, supersession and time decay" | Decay only where time meaningfully reduces reliability (§7.5) | Applied through V1.1-03: behavioural/interest decay only. | Consistent with V1.1-03 |
| X-15 | MVP 1 latency target | Chat latency < 5 s | p95: first token < 3 s; simple answer < 10 s; complex < 30 s (§16.1) | Spec p95 targets govern the final evaluation. The legacy "< 5 s" is kept as an MVP 1 internal target for simple single-source answers, not a research threshold (D-12). | OPEN (D-12) |
| X-16 | Export format | JSON/PDF export | Reauthenticated tenant-only ZIP, CSV views, human-readable summary, expiring link (§14.7) | Spec format. | Spec governs |
| X-17 | Action confirmation | "Ambiguous, destructive or low-confidence actions require confirmation" (implies auto-execution otherwise) | R2 requires exact confirmation or narrow preauthorization; preauthorization only for private reminders initially (§9.2, §9.6) | Every external write needs exact payload-bound confirmation. Preauthorization is limited to Autonoetic-internal reminders (R1). | Spec governs (stricter) |
| X-18 | Offline/local mode | Should Have | Not a guaranteed product mode (§20.3) | The gateway supports OpenAI-compatible local endpoints from MVP 1. The user-facing "local mode" is Should, MVP 5, outside the evaluated claim. | Compatible |
| X-19 | Primary/secondary workflows and demos | Listed as "proposed" (V1.1-14/15) | Already approved (§4.1–§4.3) | Workflows APPROVED; their data sources, metrics and MVP mapping PROPOSED. | Spec governs |
| X-20 | Image understanding | Legacy MoSCoW Must | Deferred; OCR allowed (§15) | OCR only (acknowledged by `CONTEXT.md` §19). | Spec governs |

### 2.4 What this blueprint does not do

- It does not change MoSCoW tiers, the research claim or the extension's approved rules.
- Every numeric value is marked **PROVISIONAL** and lives in versioned configuration (`config_versions`, §11).
- Provider capabilities are stated only as far as official documentation supports, with the verification date (§14.15).

---

## 3. Scope Baseline and Assumptions

### 3.1 In scope (APPROVED)

- **Users and data:** separate accounts with strict per-user isolation. Academic and professional context drawn from uploaded documents and user-selected sources.
- **Memory:**
  - temporal, provenance-aware, correctable personal state;
  - three layers: evidence → current world → predictive/action (spec §7.1).
- **Reasoning and assistance:**
  - grounded chat with citations and abstention;
  - the primary workflow (meeting/project preparation);
  - the secondary workflow (proactive goals, deadlines and planning);
  - five demonstration workflows (spec §4.3).
- **Proactivity:** gated, with budgets.
- **Actions:** autonomy levels Observe, Suggest, Draft and Confirmed execution, for R0–R3 actions.
- **Privacy:** consent, export, deletion and third-party protections.
- **Language and input:** English primary; Roman Urdu exploratory and measured separately; OCR allowed.
- **Evaluation:** synthetic worlds, four conditions, locked test, plus a 5–10 user pilot.

### 3.2 Out of scope (APPROVED exclusions)

- Digital twin; psychological or emotional profiling; sensitive trait inference.
- Unrestricted device or browser surveillance; historical browser import (first extension version).
- Open-ended autonomy; R4 actions (blocked); R5 actions (prohibited).
- Voice (STT, TTS, cloning) and meeting recording.
- General image understanding; Urdu script.
- Cross-user reasoning; multi-tenant SaaS administration; foundation-model training.

### 3.3 Planning assumptions (REQUIRES TEAM APPROVAL where marked)

| ID | Assumption | Consequence if wrong |
|---|---|---|
| A-01 | Four people, each averaging about 20 focused hours/week during term; lower in exam weeks (buffer weeks inside MVP 3/4; risk R12 in §33) | Cut order in §33 applies earlier |
| A-02 | Roughly 34 weeks from blueprint approval to final demo | Compress MVP 4/5; defer extension integration first |
| A-03 | One Linux VM (8 vCPU, 32 GB RAM, 200 GB SSD) is available by W6 for staging/pilot; GPU access is on demand only | If no VM: pilot on a university server; if no GPU: hosted or CPU-quantized models only |
| A-04 | A Google Cloud project owned by the team; OAuth consent screen "External, Testing" or "Internal" (D-04) | Testing-mode token expiry affects pilot UX (§14.15) |
| A-05 | Supervisor acts as independent custodian of the locked test set (REQUIRES TEAM APPROVAL) | Otherwise a team member not tuning retrieval or prompts holds it |
| A-06 | Pilot users are university students/researchers with personal Google accounts or a university Workspace | Determines D-04 |
| A-07 | English-language synthetic worlds; about 10% of cases include Roman Urdu phrasing, scored separately | Roman Urdu results reported as exploratory |

---

## 4. Open Decisions and v1.1 Decision Register

### 4.1 v1.1 register — status confirmation

"Approved core" names the part of an entry that spec v1.0 or the approved extension specification already decides. "Proposed extension" is the part still awaiting a decision. **No attached source approves any complete v1.1 entry, so every entry remains PROPOSED.**

| ID | Topic | Approved core (source) | Proposed extension (awaiting decision) | Status | Must be frozen before |
|---|---|---|---|---|---|
| V1.1-01 | Disconnect | Extension: three disconnect choices; default "stop collection only" (ext §17) | Apply the three choices to all connectors; separate `connection_status` from `retained_data_policy`; change core §6.1 | PROPOSED | **Coding of the connector framework (W3)**: UI wording, states, deletion semantics |
| V1.1-02 | Consent-first collection | Collection disabled until consent (ext §5); core default no-collection or metadata-only (spec §6.4) | Onboarding must confirm Metadata Only or Full Processing; incomplete onboarding stays No Collection | PROPOSED | Extension Phase 1 (W6) |
| V1.1-03 | Decay | Decay only where time reduces reliability (spec §7.5); browser lifecycle parameters (ext §12) | Behavioural/interest decay vs stable-fact non-decay; staleness for time-sensitive facts | PROPOSED core change | Schema v1 (W2); durations at W27 |
| V1.1-04 | Conflict hierarchy | Preserve conflicting evidence; corrections update or dispute state (spec §5.3, §7.5) | Global ordered hierarchy with selection reasons | PROPOSED core change | Fact-resolution service (W7); scoring details at W27 |
| V1.1-05 | Identity | Backend controls canonical identity (ext §13); entity resolution evaluated (spec §11.1) | Global identity service with source-specific, validation-calibrated policies | PROPOSED core change | Identity service (W10); thresholds at W27 |
| V1.1-06 | Schema dimensions | Required metadata list (spec §7.4) | Separate `retention_tier`, `claim_status`, `claim_stability`, authority/reliability, identity status | PROPOSED core change | **Migration 0001 (W2)** |
| V1.1-07 | Canonical/projection | PostgreSQL canonical; Chroma/Neo4j derived; outbox and reconciliation (spec §10.2–§10.3) | Extension never depends on Neo4j; later backfill | PROPOSED (principle APPROVED) | Outbox contract (W2) |
| V1.1-08 | Governance | — | Admit the extension workstream; replace "if revisited" in spec §6.4; version the extension contract separately | PROPOSED | **Before extension Phase 0 work counts as project work (W1)** |
| V1.1-09 | Behaviour services | Behaviour modelling rules (spec §5.4) | Normalization, feature and profile services; no Behaviour Agent | PROPOSED | Activity event schema (W14) |
| V1.1-10 | Proactivity stages | Separation of need detection, intervention, timing and action (spec §8.1) | Three-stage records and metrics as specified in §9 | PROPOSED (principle APPROVED) | Need/timing contracts (W16); gates at W27 |
| V1.1-11 | Feedback | Signal meanings (spec §5.3) | Ten-level priority; typed mutation path through outbox | PROPOSED | Feedback schema (W5) |
| V1.1-12 | Connector framework | Connector-wide requirements (spec §6.1) | Shared SDK plus source-specific workflows | PROPOSED (requirements APPROVED) | Connector SDK (W4) |
| V1.1-13 | Component confidence | Track evidence, entity, relationship, relevance and recommendation confidence separately (spec §8.4) | Add timing, freshness, alignment, action safety and duplicate risk | PROPOSED | Suggestion record schema (W16) |
| V1.1-14 | Evaluated workflows | Primary and secondary workflows (spec §4.1–§4.2) | Evidence sources, datasets and metrics per §16–§17 | Workflows APPROVED; details PROPOSED | Datasets at W24; metrics at W27 |
| V1.1-15 | Demonstrations | Five demonstration workflows (spec §4.3) | Six bounded demos (commitment tracking split out), MVP mapping, acceptance criteria | Demos APPROVED; details PROPOSED | Per MVP exit gate |

### 4.2 Recommended amendments to v1.1 entries (REQUIRES TEAM APPROVAL)

These come from the earlier review of the eight resolutions and are applied in this blueprint as defaults, clearly labelled.

| ID | Amends | Recommendation |
|---|---|---|
| R-V01 | V1.1-01 | Distinguish a user-chosen "Stop Collection" (retained data stays usable) from **permission loss**: provider-side token revocation, scope reduction or failed re-consent. Permission loss sets `retrieval_blocked_reason = permission_lost` until the user re-authorizes or chooses a disconnect option. |
| R-V02 | V1.1-02 | Full Processing as a default requires a locally stored, user-editable sensitive-category blocklist (banking, health, government ID, auth/login, webmail), shipped enabled. Incognito excluded by default. |
| R-V03 | V1.1-03/06 | `claim_stability` ∈ {`behavioural`, `time_sensitive`, `stable`} only. "User-confirmed" moves to the separate `verification` dimension ∈ {`unverified`, `source_verified`, `user_confirmed`}. Staleness is derived from `valid_until` and `stale_after` rather than stored as a claim status. Canonical enum spelling: `pending_verification`. |
| R-V04 | V1.1-04 | A user correction outranks evidence that existed at correction time. Newer authoritative evidence arriving **after** a correction moves the claim to `disputed` and asks the user; it never silently overrides the correction. |
| R-V05 | V1.1-04 | "Corroboration" counts only **independent** evidence: different `origin_fingerprint`, not derived from the same underlying source (spec §8.4). |
| R-V06 | V1.1-04 | An unresolved material conflict may leave all versions `disputed` with no `current` version; proactive delivery is then blocked (spec §8.2). |
| R-V07 | V1.1-05 | Keep the extension's "same name **and** same context" condition; merges are reversible (unmerge); shared or role mailboxes never auto-merge on email; the extension sends raw observations, not identity confidences. |
| R-V08 | V1.1-06 | One SQL function `retrieval_eligibility()` is the only decision point for whether a record may influence an answer, suggestion or action (§12.4). |
| R-V09 | V1.1-01/11 | Rename the disconnect option "Stop and Ignore" to **"Stop and Exclude"** so it cannot be confused with the per-item "Ignore" feedback button. |

### 4.3 Open decisions

Each item has an owner (see the person roles in §32) and the latest week it can be decided without delaying the critical path.

| ID | Decision | Options | Recommended default | Owner | Decide by |
|---|---|---|---|---|---|
| D-01 | May a hosted LLM provider process real pilot data? | (a) No — self-hosted open models only for pilot data; (b) yes, with an approved provider under no-training/limited-retention terms; (c) hosted for synthetic data only | (c) now; decide (a) vs (b) after Gate 2 hardware and model scorecards | P2 + supervisor | W2 for the synthetic policy; W20 for the pilot |
| D-02 | Confirm the X-01 reading of "three agents" | — | Accept | Team | W2 |
| D-03 | May team members use real personal data before Gate 5 (dogfooding)? | (a) No; (b) yes, after a "dogfood mini-gate": signed consent record, isolation tests, encrypted tokens, deletion test | (b) from MVP 2 exit (W15) | Team + supervisor | W8 |
| D-04 | Google OAuth publishing path | (a) External/Testing (≤100 test users; token-expiry limits per §14.15); (b) Internal app in a university Workspace (requires admin cooperation); (c) verification and security assessment for restricted scopes (cost and time) | (a) for development; pursue (b) in parallel for the pilot; (c) not planned | P4 | W6 |
| D-05 | Hosting provider and hardware | University server; commodity VM; cloud credits | Commodity VM + on-demand GPU | P4 | W4 (Gate 2) |
| D-06 | Champion and fallback models per task | From the Gate 2 scorecards | — | P2 | W9 (provisional); W27 (frozen) |
| D-07 | Google Tasks tier | Should (supports approved task actions) / Could | Should, MVP 3 read, MVP 4 write | Team | W12 |
| D-08 | Should-tier connectors: GitHub, Jira, Discord, Contacts — which are built | Build per "stable core" rule (spec §6) | GitHub (MVP 3) and Contacts (MVP 3, enrichment only); Jira optional (MVP 4); Discord deferred unless a workflow needs it | Team | W14 |
| D-09 | Retention schedule (core) | — | See §21.6 proposed values | P4 | Before the pilot (W24) |
| D-10 | Reinstate counterfactual evidence auditing | Evaluation-only / product feature / drop | Evaluation-only (§19.7) | Team | W20 |
| D-11 | Pilot protocol (recruitment, duration, instruments, withdrawal) | — | 4-week pilot, weekly surveys, SUS + custom usefulness items | P3 | W20 |
| D-12 | MVP 1 "< 5 s" latency target | Keep as internal target / drop | Keep as an internal target only | Team | W3 |
| D-13 | Initial action inventory (exact payloads) | — | §20.4 list | P2 | W20 |
| D-14 | Embedding model champion | BGE-small/base, BGE-M3, multilingual-E5 | Choose by scorecard at Gate 2 | P1 | W9 |
| D-15 | Extension owner and weekly capacity | — | P4, about 8 h/week from W4 | Team | W2 |
| D-16 | Research discovery external provider (for the demo) | Semantic Scholar / OpenAlex / arXiv API / none | OpenAlex or Semantic Scholar metadata only, with no user content sent | P2 | W22 |
| D-17 | Ethics process: does the department require formal review for 5–10 non-team users? | — | Ask the supervisor | Team | **W3** |
| D-18 | Notification channels beyond in-app | Email digest / Web Push / none | In-app + optional email digest | P3 | W18 |
| D-19 | Role of the MatrAIx material | Synthetic-persona generation inspiration / simulated-user evaluation / none | Inspiration only for world generation (§22.3) | Team | W4 |
| D-20 | Recency baseline (spec cites ConvoMem) | Add as ablation B′ / omit | Add as a cheap ablation | P4 | W9 |
| D-21 | Drive folder-level sync (needs the restricted `drive.readonly` scope) | Picked files only (`drive.file`) / request the restricted scope | Picked files only; revisit only if pilot users need folder sync | P4 | Only if needed |

---

## 5. End-State Architecture

### 5.1 Architecture principles

| # | Principle | Source |
|---|---|---|
| P-1 | PostgreSQL is the single canonical authority for state, permissions, provenance, audit and deletion. | Spec §10.2 (APPROVED) |
| P-2 | Chroma and Neo4j are projections. Every candidate retrieved from them is revalidated against PostgreSQL before use. | Spec §10.2 (APPROVED) |
| P-3 | A canonical change and its outbox event are written in one transaction. Projections are idempotent. | Spec §10.3 (APPROVED) |
| P-4 | Deterministic code owns authentication, authorization, consent, tenant filtering, canonical writes, scoring formulas, budgets, risk rules, confirmation binding and deletion. | Spec §10.4 (APPROVED) |
| P-5 | Exactly three agents. Each is a bounded LangGraph subgraph whose tools are deterministic services. | `CONTEXT.md` §5; X-01 |
| P-6 | No fact, edge, suggestion or explanation exists without evidence IDs. | Spec §5.2; `CONTEXT.md` §8 |
| P-7 | Every tunable number is read from a versioned `config_version`. Outputs record the version that produced them. | Spec §12.2 |
| P-8 | Fail closed: permission, consent or privacy uncertainty blocks use; it never broadens access. | Spec §6.1, §16.5 |

### 5.2 System context and containers

```mermaid
flowchart LR
  subgraph Client
    WEB[Next.js web app]
    EXT[Chrome extension MV3<br/>independent workstream]
  end
  subgraph Providers[External providers]
    GCAL[Google Calendar]
    GMAIL[Gmail]
    GDRIVE[Google Drive/Docs]
    GTASKS[Google Tasks]
    GH[GitHub]
    LLMH[Hosted LLM provider<br/>subject to D-01]
    SCH[Scholarly metadata API<br/>D-16]
  end
  subgraph Backend[Autonoetic backend - Docker Compose]
    API[FastAPI API<br/>REST + SSE /api/v1, /ext/v1]
    WH[Webhook receiver<br/>/webhooks/*]
    AG[Agent runtime<br/>LangGraph: Orchestrator,<br/>Memory, Planning]
    SVC[Domain services<br/>ingest, extract, identity,<br/>world-state, retrieval, behaviour,<br/>need/timing/suggestion, actions,<br/>notifications, deletion, eval]
    WRK[Celery workers<br/>ingest, llm, embed, projection,<br/>sync, notify, maintenance]
    RELAY[Outbox relay]
    BEAT[Scheduler - Celery beat]
    GW[LLM gateway<br/>+ model registry]
    EMB[Embedding server<br/>sentence-transformers]
  end
  subgraph Data
    PG[(PostgreSQL 16<br/>canonical + outbox + audit<br/>+ LangGraph checkpoints)]
    CH[(ChromaDB<br/>per-user collections)]
    NEO[(Neo4j 5 Community<br/>graph projection)]
    RD[(Redis 7<br/>broker, cache, locks,<br/>rate limits)]
    OBJ[(MinIO / S3<br/>uploads, exports)]
  end
  WEB -- HTTPS cookie session --> API
  EXT -- HTTPS bearer token --> API
  GCAL & GMAIL & GDRIVE & GH -- push/webhook --> WH
  WRK -- sync/poll/write --> GCAL & GMAIL & GDRIVE & GTASKS & GH
  API --> AG --> SVC
  API --> SVC
  SVC --> PG
  SVC --> RD
  SVC --> OBJ
  RELAY -- reads outbox --> PG
  RELAY -- enqueues --> RD
  WRK --> PG & CH & NEO & OBJ
  SVC -- read + revalidate --> CH & NEO
  GW --> LLMH
  GW --> EMB
  SVC --> GW
  AG --> GW
  WRK --> SCH
```

### 5.3 Layer mapping (`CONTEXT.md` §7 → components)

| Layer | Components (§6 IDs) |
|---|---|
| 1 Input | C01 Web app, C08 Upload, C05/C06 Connectors, C34/C35 Extension, onboarding interview (C01 + C19) |
| 2 Privacy and permissions | C35 local gate; C04 Policy Enforcer; C03 Auth; consent records |
| 3 Acquisition and normalization | C05, C06, C07, C08, C09 Parsing/OCR, C20 Event Normalization |
| 4 Extraction | C11 Extraction, C12 Identity (proposals only) |
| 5 Memory | PostgreSQL canonical; C14 projections (Chroma/Neo4j); Redis ephemeral; C13 World-State |
| 6 Personal World Model | C13 World-State Service plus the query views in §11.14. "Unified PWM" is a query surface over canonical state, not a separate store. |
| 7 Retrieval and evidence | C16 Retrieval, C17 Evidence |
| 8 Reasoning | C19 Agent runtime (three agents) |
| 9 Proactivity | C21–C25 |
| 10 Action | C27 Action Executor |
| 11 Interaction | C01, C26 Notifications |
| 12 Evaluation and operations | C32 Evaluation, C33 Observability, C31 Audit, C29 Deletion |

### 5.4 Write path: ingestion to projections

```mermaid
sequenceDiagram
  autonumber
  participant P as Provider / Upload / Extension
  participant IN as Ingest endpoint or Sync worker
  participant PEP as Policy Enforcer
  participant PG as PostgreSQL (tx)
  participant R as Outbox relay
  participant Q as Redis queues
  participant X as Parse/OCR/Extract workers
  participant ID as Identity + World-State
  participant PJ as Projection workers
  participant CH as Chroma
  participant NEO as Neo4j
  P->>IN: item / change notification / event
  IN->>PEP: check source permission, consent, privacy level
  PEP-->>IN: allow / deny(reason)
  IN->>PG: upsert source_item (dedupe by provider id + content hash)<br/>+ outbox(source_item.changed) [same tx]
  R->>PG: SELECT ... FOR UPDATE SKIP LOCKED
  R->>Q: enqueue job(idempotency_key = event_id)
  Q->>X: parse → chunks → evidence → extraction proposals
  X->>PG: write document_version, chunks, evidence, extraction_run<br/>+ outbox(chunks.created, extraction.proposed) [tx]
  Q->>ID: resolve entities, resolve fact conflicts
  ID->>PG: fact_versions, entities, relationships, decisions<br/>+ outbox(fact.version_created, entity.merged ...) [tx]
  Q->>PJ: project(canonical_id, aggregate_version)
  PJ->>CH: upsert vectors if aggregate_version > projected_version
  PJ->>NEO: MERGE nodes/edges if graph capability enabled
  PJ->>PG: projection_status = synced(version)
```

### 5.5 Read path: question to cited answer

```mermaid
sequenceDiagram
  autonumber
  participant U as User (web)
  participant API as FastAPI
  participant O as Orchestrator
  participant M as Memory Agent
  participant RS as Retrieval Service
  participant PG as PostgreSQL
  participant CH as Chroma
  participant NEO as Neo4j
  participant EV as Evidence Service
  participant GW as LLM Gateway
  U->>API: POST /chat/sessions/{id}/messages (SSE)
  API->>O: RunRequest(auth_ctx, message, condition=D)
  O->>O: classify intent → workflow = cross_source_qa
  O->>M: MemoryRequest(query, time_point, entity_hints, sources_allowed)
  M->>RS: retrieve(plan)
  RS->>PG: keyword (tsvector) + structured facts
  RS->>CH: semantic top-k (user collection)
  RS->>NEO: k-hop traversal (if enabled)
  RS->>PG: revalidate all candidate ids (retrieval_eligibility)
  RS-->>M: candidates (eligible only)
  M->>EV: fuse, rank, sufficiency check
  EV-->>M: EvidencePackage(sufficient | insufficient + gaps)
  M-->>O: MemoryResponse(package)
  O->>GW: generate(answer schema, package)
  GW-->>O: draft answer with claim→evidence_id map
  O->>EV: grounding check (every claim supported?)
  EV-->>O: pass / fail(unsupported claims)
  O-->>API: stream answer + citations, or abstain/clarify
  API->>PG: decision_trace (ids only, no raw sensitive text)
```

### 5.6 Proactive path

```mermaid
flowchart TD
  T1[Trigger: schedule tick /<br/>canonical change event /<br/>manual 'suggest now'] --> ND[Need Detector<br/>rules per need type]
  ND -->|need_confidence below gate| S0[Record: no_need]
  ND -->|need detected| MA[Orchestrator → Memory Agent:<br/>evidence package]
  MA -->|insufficient| S1[Record: suppressed_insufficient_evidence]
  MA --> SG[Suggestion Generator<br/>candidates + runner-up]
  SG --> RK[Ranker: spec P-score components]
  RK --> G{Mandatory gates spec §8.2<br/>auth, freshness, conflict,<br/>unresolved, duplicate, budget}
  G -->|fail| S2[Record: suppressed + reason]
  G -->|pass| TE[Timing Engine]
  TE -->|deliver now| DL[Notification Service]
  TE -->|schedule / bundle| SQ[scheduled_notifications]
  SQ -->|at due time: revalidate| G
  TE -->|in-app only| FEED[Insight feed]
  DL --> FB[Feedback events]
  FEED --> FB
```

### 5.7 Deployment topology (single host for staging, pilot and demo)

| Container | Image | Scale | Notes |
|---|---|---|---|
| `web` | Next.js standalone | 1 | Behind Caddy (TLS) |
| `api` | FastAPI + Uvicorn | 2 workers | Stateless; sessions in PG + Redis cache |
| `worker-ingest` | same backend image | 1–2 | Parse, OCR, chunk |
| `worker-llm` | same | 1–2 | Extraction, agent background runs; concurrency bounded by model capacity |
| `worker-embed` | same + model weights | 1 | Calls `embed-server` |
| `worker-projection` | same | 1 | Chroma/Neo4j projections |
| `worker-sync` | same | 1 | Connector syncs, provider writes |
| `worker-maint` | same | 1 | Retention, reconciliation, deletion, notifications |
| `beat` | same | 1 | Periodic schedules |
| `relay` | same | 1 | Outbox relay (LISTEN/NOTIFY + 1 s poll fallback) |
| `embed-server` | text-embeddings-inference or sentence-transformers FastAPI | 1 | CPU acceptable for BGE-small/base |
| `postgres` | postgres:16 | 1 | WAL archiving for backups |
| `redis` | redis:7 | 1 | AOF off (ephemeral by design) |
| `chroma` | chromadb server | 1 | Persistent volume |
| `neo4j` | neo4j:5-community | 1 | Enabled by flag `capability.graph` |
| `minio` | minio | 1 | Object storage |
| `langfuse` | self-hosted | 1 | LLM tracing for pilot data (§24) |
| `caddy` | caddy | 1 | TLS, reverse proxy |
| `llm-local` (optional) | vLLM / llama.cpp server | 0–1 | On a GPU host only (D-01, D-05) |

---

## 6. Component Responsibility Matrix

Owner codes follow §32: **P1** Data and Memory, **P2** Agents and Reasoning, **P3** Frontend, Evaluation and Datasets, **P4** Integrations, Extension, Infrastructure and Security.

Every component inherits these default obligations unless its entry says otherwise:

- **Logging:** structured, redacted (§27).
- **Tracing:** OpenTelemetry spans carrying `user_id_hash`, `trace_id` and `config_version`.
- **Tenancy:** a mandatory `AuthContext` argument; any service call without one fails.
- **Tests:** unit tests, plus contract tests on its public schemas.

**C01 — Web application** (P3; MVP 1+)

- **Responsibility:**
  - Onboarding, uploads, chat, memory view, insight feed and suggestion history.
  - Planning views, settings and privacy, connections, action confirmation and history.
  - Export/delete, and the internal evaluation view (role-gated).
- **Inputs:** REST/SSE from C02.
- **Outputs:** user commands and typed feedback events.
- **Contracts:** OpenAPI-generated TypeScript client (`packages/api-client`); SSE event types in §13.3.
- **Storage:** none durable. A per-viewer UI preference cache in `localStorage` is non-authoritative.
- **Privacy boundary:**
  - Never receives other users' data.
  - Never decides permissions (it displays them).
  - Evidence excerpts are fetched on demand, not bulk-cached.
- **Dependencies:** C02.
- **Failure:** a visible error state per panel, with retry; an offline banner when the network drops; no silent spinners longer than 10 s without a status message.
- **Idempotency:** mutating requests send an `Idempotency-Key` header.
- **Tests:** component tests (Vitest + Testing Library); Playwright E2E for the flows in §26; axe accessibility checks.

**C02 — API layer** (P2 lead, P4 security; W1+)

- **Responsibility:** FastAPI routers under `/api/v1` (web), `/ext/v1` (extension) and `/webhooks/*`.
- **Middleware:**
  - authentication;
  - CSRF (double-submit for the cookie session);
  - request ID;
  - rate limiting (Redis token bucket, per user and route class);
  - body-size limits;
  - `Idempotency-Key` handling (`idempotency_keys` table, 24 h replay window, response replay).
- **Outputs:** JSON, SSE, and RFC 9457 problem-details errors.
- **Failure:** 429 with `Retry-After`; 503 when a dependency's circuit breaker is open.
- **Tests:** schema tests from OpenAPI; authorization matrix tests (every route × wrong-user access → 404).

**C03 — Auth and Session Service** (P4; W1–W3)

- **Responsibility:**
  - Email/password sign-in (argon2id) and Google Sign-In (OIDC). Google login is a separate identity from data-connector OAuth.
  - Server-side sessions (`sessions` table; 14-day sliding expiry; httpOnly, Secure, SameSite=Lax cookie); reauthentication for export, deletion and permission upgrades.
  - Extension device authorization (§15.2).
- **Storage:** `users`, `auth_identities`, `sessions`, `devices`.
- **Failure:** lockout after 10 failed attempts in 15 minutes (PROVISIONAL).
- **Tests:** session fixation, CSRF, reauthentication enforcement, device token rotation and revocation.

**C04 — Policy Enforcer and Consent Service** (P4; W2+)

- **Responsibility:** the only component that answers the policy questions below.
  - `can_collect(source)`
  - `can_use(record, purpose)`
  - `can_act(action)`
  - `retrieval_eligibility(ids, as_of)`
- **Also:**
  - sets the PostgreSQL `app.user_id` for row-level security (RLS) per transaction;
  - records consent versions (product use, research participation, research reporting — spec §14.2).
- **Storage:** `consents`, `source_permissions`, `privacy_rules`, `retained_data_policy` on `sources`.
- **Failure:** any exception is a deny.
- **Tests:** a policy table-driven test suite; the cross-user isolation suite (§26.6).

**C05 — Connector Framework** (P4; W3+)

- **Responsibility:**
  - The shared SDK (§14.1): OAuth lifecycle, encrypted tokens, cursors, sync jobs, retries, dead letters, rate-limit buckets, status reporting and disconnect handling.
  - Sync scheduling: initial, incremental, reconciliation.
- **Storage:** `connected_accounts`, `oauth_tokens`, `sources`, `sync_cursors`, `sync_jobs`, `sync_failures`, `webhook_channels`.
- **Idempotency:** `source_items` unique on (`source_id`, `provider_item_id`); content hash for change detection; job key = (`source_id`, `cursor_before`).
- **Failure:** at most 5 automatic attempts, then dead letter (spec §16.5). An authentication failure moves the account to `reauth_required`; it is never retried as transient.
- **Tests:** a provider-mock contract suite that every adapter must pass (§26.3).

**C06 — Connector adapters** (P4; per phase)

- **Adapters:** Calendar (read MVP 1, write MVP 4), Drive (MVP 2), Gmail (MVP 2), Tasks (MVP 3/4), GitHub (MVP 3), Contacts (MVP 3), Jira (optional MVP 4).
- **Details:** source-specific in §14.

**C07 — Webhook Receiver** (P4; MVP 2+)

- **Responsibility:** verifies authenticity, then records and acknowledges quickly.
  - Google channel token; Pub/Sub push with an OIDC-signed JWT; GitHub HMAC-SHA256.
  - Records `webhook_receipts` (dedupe on delivery ID) and enqueues a sync. It never processes payload content inline.
- **Failure:**
  - Invalid signature → 401 plus a security audit event.
  - Unknown channel → 404 plus a channel stop request.
- **Tests:** replayed provider payloads, duplicate deliveries, forged signatures, stale channel IDs.

**C08 — Upload and Artifact Service** (P1; MVP 1)

- **Responsibility:**
  - Validates type by magic bytes (PDF/DOCX/TXT/MD/PNG/JPG for OCR) and size (≤ 50 MB, spec §16.2).
  - Computes SHA-256; stores the object to MinIO under `u/{user_id}/artifacts/{artifact_id}`.
  - Creates the `source_item` and `artifact` rows and enqueues parsing. Acknowledges within 1 s p95.
- **Duplicate detection:** exact hash match within the user's scope → returns the existing artifact with `duplicate_of`.
- **Replacement:** creates a new `document_version` on the same `source_item`.
- **Tests:** type spoofing, oversize files, duplicates, replacement version chain.

**C09 — Parsing and OCR Service** (P1; MVP 1 text, MVP 4 OCR — moved earlier if needed)

- **Responsibility:**
  - PDF text and layout via PyMuPDF; DOCX via python-docx; TXT/MD direct.
  - Scanned-page detection (< 50 characters of text per page → OCR candidate).
  - OCR via OCRmyPDF/Tesseract (`eng`); stores per-page and per-word confidence; `ocr_confidence` on chunks.
  - Language labelling (fastText `lid.176` or `lingua`); Roman Urdu marked `ur-Latn` where detected.
- **Outputs:** `document_versions.parse_status`, chunks.
- **Failure:**
  - A malformed file sets `parse_failed` with a user-visible reason.
  - Pages over the limits (500 text pages / 200 OCR pages) are refused **before** processing; content is never silently truncated.
- **Tests:** a fixture corpus covering encrypted PDFs, scanned PDFs, mixed text/scan, tables, Roman Urdu text and corrupted DOCX.
- **Note:** PyMuPDF is AGPL-licensed. Acceptable for a non-distributed academic deployment; record in the TDR (§24). The fallback is `pypdf` + `pdfplumber`.

**C10 — Chunking and Embedding Service** (P1; MVP 1)

- **Responsibility:**
  - Structure-aware chunking: headings, paragraphs; target 350 tokens with a 50-token overlap (PROVISIONAL, tuned on the development set).
  - Stable `chunk_id` = UUIDv5(`document_version_id`, `ordinal`, `text_hash`).
  - Embeddings produced by `embed-server`; the embedding model version is recorded.
- **Storage:** `chunks`, `embedding_refs`; Chroma collection `u_{user}_chunks_{embver}`.
- **Idempotency:** upsert by `chunk_id` + `embedding_version`.
- **Failure:** a document is marked `searchable` only once all chunks are projected (spec §16.2).
- **Tests:** deterministic chunking, re-embed migration, collapse check (embedding variance diagnostic from the LeJEPA note).

**C11 — Extraction Service** (P1 with P2 prompts; MVP 1 basic, MVP 2 full)

- **Deterministic extractors:** dates and relative-date anchoring (dateparser + rules), deadlines, course codes, emails, URLs, times, durations.
- **LLM extraction:** typed Pydantic schemas producing entity mentions, relation proposals, claims (subject, predicate, value, time), commitments, goals and preferences. Every item cites `evidence_id` + character span.
- **Output:** proposals only. Canonical writes go through C12/C13.
- **Validation:** schema validity; span check (the quoted text must exist in the chunk); one repair attempt, then `extraction_failed` (spec §16.6).
- **Prompt-injection defence:** the source text sits in a delimited data block; instructions inside it are ignored by the system prompt; the output schema has no free-form "instruction" field.
- **Tests:** a gold-annotated extraction set (F1), injection fixtures, schema fuzzing.

**C12 — Identity Resolution Service** (P1; MVP 2)

- **Responsibility:** mentions → candidate entities → scoring → per-source policy → decision. Details in §12.5.
- **Storage:** `entities`, `entity_aliases`, `identity_candidates`, `identity_decisions`, `entity_redirects`.
- **Failure:** uncertain cases are kept separate; review requests respect the notification budget.
- **Tests:** a synthetic identity set (same name/different people, aliases, shared mailboxes); merge/unmerge round-trip.

**C13 — World-State Service (fact resolution, versioning, lifecycle)** (P1; MVP 1 basic, MVP 2 full)

- **Responsibility:**
  - Turns claim proposals into `facts` / `fact_versions` using the conflict hierarchy (§12.3).
  - Maintains claim status, stability, retention tier and validity; writes selection reasons.
  - Handles corrections, supersession, staleness evaluation and lifecycle transitions.
- **Only writer of:** `fact_versions`, `relationships`, `memory_items`.
- **Idempotency:** `(fact_id, proposal_hash)` unique.
- **Tests:** a supersession/contradiction scenario suite; a false-premise suite; forgetting tests (§23).

**C14 — Outbox Relay and Projection Workers** (P1; W2+)

- **Responsibility:**
  - The relay reads `outbox_events` (SKIP LOCKED) and enqueues jobs.
  - Projectors apply to Chroma and Neo4j only when `aggregate_version` > `projection_status.version`.
  - Deletes and tombstones propagate as removals.
- **Failure:**
  - Each projector has its own retry budget (≤ 5, then dead letter).
  - Canonical state is unaffected. Neo4j being down queues graph jobs without blocking ingestion (V1.1-07).
- **Tests:** out-of-order delivery, duplicate delivery, partial failure, rebuild from scratch.

**C15 — Reconciliation and Backfill** (P1; MVP 2+)

- **Responsibility:**
  - Nightly per-user diff of canonical IDs/versions against Chroma and Neo4j; enqueues repairs; reports drift metrics.
  - Backfill command for Neo4j enablement and re-embedding.
- **Tests:** injected drift is repaired within one run.

**C16 — Retrieval Service** (P2; MVP 1 basic, MVP 2 hybrid)

- **Responsibility:**
  - Query plan: time point, entity hints, source filter, purpose.
  - Retrievers: keyword (PG tsvector), semantic (Chroma), structured (facts/events/goals SQL), graph (Neo4j k ≤ 2 hops).
  - Fusion: reciprocal rank fusion with k = 60 (PROVISIONAL), then feedback reranking weights (§10.5).
  - **Revalidation through `retrieval_eligibility()` is mandatory.**
- **Output:** a ranked candidate list with scores, retriever of origin and eligibility status.
- **Failure:** the graph retriever is skipped when disabled or unhealthy (the response is flagged `graph_unavailable`).
- **Tests:** Recall@K, MRR and nDCG on the development set; a permission-revocation test; a deleted-evidence test.

**C17 — Evidence Service** (P2; MVP 1+)

- **Responsibility:**
  - Builds an `EvidencePackage`: items, claims supported, freshness, source authority, conflicts, independence groups.
  - Sufficiency judgement: rule baseline (required slots filled), then an LLM judge for open questions.
  - Grounding check: every output claim maps to ≥ 1 evidence ID and entailment passes.
  - Contrastive explanation assembly from recorded ranking factors.
- **Failure:** insufficient evidence produces an abstain or clarify response. It never generates an answer without evidence.
- **Tests:** unsupported-claim rate, citation accuracy, conflict disclosure.

**C18 — LLM Gateway and Model Registry** (P2; W2+)

- **Responsibility:**
  - One interface, `generate(task, messages, schema, params) → result`.
  - Adapters: one hosted provider, plus an OpenAI-compatible endpoint (covers vLLM, llama.cpp server and Ollama).
- **Enforces:**
  - the per-task model assignment from `model_registry`;
  - the data policy (D-01 — refuses to send `real` data to a provider not approved for it);
  - timeouts, 1 retry, 1 repair, a circuit breaker, a token budget;
  - that no secrets or tokens appear in prompts.
- **Logging:** records `model_version`, `prompt_version`, token counts and latency.
- **Tests:** a data-policy refusal test; schema repair test; circuit breaker test; recorded-response replay for deterministic tests.

**C19 — Agent runtime** (P2; MVP 1 Orchestrator + Memory; MVP 3 Planning)

- Details in §7.

**C20 — Event Normalization Service** (P1; MVP 3)

- **Responsibility:** consumes `source_item.changed`, app interaction events and extension events; emits `activity_events` in the canonical schema (§8.2).
- **Idempotency:** unique (`user_id`, `dedup_key`).

**C21 — Behaviour Feature Service** (P2; MVP 3)

- **Responsibility:** windowed aggregations into `behaviour_features` (§8.3).
- **Schedule:** nightly, plus event-triggered for affected keys.

**C22 — Behaviour Profile Service** (P2; MVP 3 basic, MVP 4 full)

- **Responsibility:** rule-based observation creation, reinforcement, weakening, correction and deletion (§8.4–§8.8).

**C23 — Need Detector** (P2; MVP 1 single rule, MVP 3 full)

- Details in §9.2.

**C24 — Timing Engine** (P2; MVP 1 fixed, MVP 3 basic, MVP 4 adaptive)

- Details in §9.3.

**C25 — Suggestion Generator, Ranker and Delivery Policy** (P2; MVP 1+)

- Details in §9.4–§9.6.

**C26 — Notification Service** (P3 UI, P4 delivery; MVP 1 in-app, MVP 3 scheduled)

- Details in §9.7.

**C27 — Action Executor** (P2 logic, P4 provider writes; MVP 4)

- Details in §20.

**C28 — Feedback Service** (P2; MVP 1)

- Details in §10.

**C29 — Deletion Orchestrator and Retention Jobs** (P1 + P4; MVP 1 basic, MVP 4 complete)

- Details in §21.5–§21.6.

**C30 — Export Service** (P4; MVP 4)

- Reauthentication; asynchronous job; tenant-only ZIP (spec §14.7); a 24 h expiring link; excludes tokens and security records.

**C31 — Audit Log Service** (P4; W2+)

- Append-only `audit_log`; the application role cannot UPDATE/DELETE it.
- Hash chain: `prev_hash`, `row_hash`, per user.
- User-visible subset available via API.

**C32 — Evaluation Harness and Experiment Tracking** (P3; W2+)

- Details in §23. It runs conditions A–D against dataset versions and stores `eval_runs` / `eval_case_results`.

**C33 — Observability** (P4; W1+)

- Details in §27.

**C34 — Extension Ingest API** (P4; contract W4, live W22)

- Details in §15.

**C35 — Browser extension** (P4; phases 0–4 in W4–W21 against mocks)

- Governed by the extension specification; not redesigned here.

**C36 — Planning tools** (P2; MVP 3)

- **Goal Service:** CRUD and state machine for goals, milestones and checkpoints.
- **Availability Service:** free/busy from canonical `calendar_events` and working-window observations.
- **Constraint Scheduler:** deterministic placement of work sessions (greedy by deadline slack, with dependency ordering).
- **Conflict Detector:** overlapping sessions and events; deadline infeasibility, where the remaining estimated effort exceeds the available time.

### 6.1 Summary matrix

| ID | Component | Owner | Canonical tables written | Projections | First phase | Contract freeze |
|---|---|---|---|---|---|---|
| C01 | Web app | P3 | — | — | MVP 1 | API v1 (W3) |
| C02 | API layer | P2/P4 | `idempotency_keys` | — | W1 | W3 |
| C03 | Auth | P4 | users, sessions, devices | — | W1 | W3 |
| C04 | Policy/Consent | P4 | consents, source_permissions, privacy_rules | — | W2 | W3 |
| C05/06 | Connectors | P4 | connected_accounts … sync_failures, source_items | — | MVP 1 | SDK W4 |
| C07 | Webhooks | P4 | webhook_receipts | — | MVP 2 | W10 |
| C08 | Upload | P1 | artifacts, source_items | — | MVP 1 | W3 |
| C09 | Parse/OCR | P1 | document_versions, chunks | — | MVP 1 / MVP 4 | W3 |
| C10 | Embedding | P1 | embedding_refs | Chroma | MVP 1 | W3 |
| C11 | Extraction | P1/P2 | evidence, extraction_runs, proposals | — | MVP 1 | W5 |
| C12 | Identity | P1 | entities, aliases, identity_* | Neo4j | MVP 2 | W10 |
| C13 | World-State | P1 | facts, fact_versions, relationships, memory_items | Chroma, Neo4j | MVP 1 | W2 (schema) |
| C14/15 | Projection/Reconcile | P1 | projection_status, reconciliation_runs | both | W2 / MVP 2 | W2 |
| C16/17 | Retrieval/Evidence | P2 | decision_traces | read-only | MVP 1 | W5 |
| C18 | LLM gateway | P2 | model_registry, prompt_versions | — | W2 | W3 |
| C19 | Agents | P2 | agent_runs, LangGraph checkpoints | — | MVP 1 | W5 / W16 |
| C20–22 | Behaviour | P1/P2 | activity_events, behaviour_* | Neo4j (optional) | MVP 3 | W14 |
| C23–25 | Proactivity | P2 | need_predictions, timing_decisions, suggestion_* | — | MVP 1 / MVP 3 | W16 |
| C26 | Notifications | P3/P4 | notifications, notification_deliveries | — | MVP 1 / MVP 3 | W16 |
| C27 | Actions | P2/P4 | action_* | — | MVP 4 | W20 |
| C28 | Feedback | P2 | feedback_events, trust/retrieval aggregates | ranking caches | MVP 1 | W5 |
| C29/30 | Deletion/Export | P1/P4 | deletion_*, tombstones, exports | removes | MVP 1 / MVP 4 | W5 |
| C31 | Audit | P4 | audit_log | — | W2 | W2 |
| C32 | Evaluation | P3 | dataset_versions, eval_runs, eval_case_results | — | W2 | W6 |
| C34/35 | Extension | P4 | via ingest API only | via outbox | W4 / W22 | W4 (contract v1) |
| C36 | Planning tools | P2 | goals, milestones, checkpoints, work_sessions | Neo4j | MVP 3 | W16 |

---

## 7. Agent Architecture and LangGraph States

### 7.1 Boundaries: three agents, no overlap

| | Orchestrator | Memory Agent | Planning Agent |
|---|---|---|---|
| Owns | Intent and workflow selection; delegation; evidence-sufficiency decision for the final output; iteration caps; confirmation gates; action authorization request; fallback and termination | Retrieval planning; evidence assembly; sufficiency judgement for its package; memory consolidation proposals; correction/supersession/forgetting requests (routed to C13/C29) | Goal decomposition; milestones; dependencies; deadlines; completion conditions; drift and conflict detection; work-session proposals; checkpoint interpretation |
| Does not own | Retrieval internals; plan construction; canonical writes | Final user-facing answer; plans; actions; notifications | Evidence retrieval (it asks the Orchestrator, which asks the Memory Agent); actions; notifications |
| Writes canonical data? | No. It calls services (C25, C27) that write. | No. It calls C13/C29, which validate and write. | No. It calls C36 Goal Service, which validates and writes proposals marked `proposed` until the user confirms. |
| LLM-controlled nodes | intent classifier (with rule fallback); response generator | query rewriter; sufficiency judge (after rules); consolidation proposer | goal decomposer; session-plan narrator |
| Deterministic nodes | workflow router; policy checks; limit counters; confirmation binding; grounding check | revalidation; fusion; ranking; independence grouping | dependency sort; availability; constraint scheduler; conflict detector; drift rules |

Authentication, tenant isolation, permission enforcement and canonical writes are **never** nodes the model can route around. The `AuthContext` is injected once, is immutable in graph state, and every tool call is wrapped by `PolicyEnforcer`.

### 7.2 Graph topology

```mermaid
flowchart TD
  START([RunRequest]) --> INIT[init_run<br/>det: load config_version,<br/>condition flag, limits]
  INIT --> CLS[classify_intent<br/>LLM + rules fallback]
  CLS --> ROUTE{route_workflow<br/>det}
  ROUTE -->|qa, brief, catch-up,<br/>contradiction, research| MEMREQ[delegate_memory]
  ROUTE -->|planning, drift,<br/>session plan| PLANREQ[delegate_planning]
  ROUTE -->|action request| ACTP[prepare_action<br/>det via C27.plan]
  ROUTE -->|out of scope| REFUSE[refuse_with_reason]
  MEMREQ --> MSUB[[Memory Agent subgraph]]
  MSUB --> SUFF{evidence_sufficient?<br/>det on package flags}
  SUFF -->|no, budget left| MEMREQ
  SUFF -->|no, budget exhausted| ABST[abstain_or_clarify]
  SUFF -->|yes| NEXT{workflow needs plan?}
  NEXT -->|yes| PLANREQ
  NEXT -->|no| GEN[generate_output<br/>LLM, schema-bound]
  PLANREQ --> PSUB[[Planning Agent subgraph]]
  PSUB -->|needs evidence| MEMREQ
  PSUB --> GEN
  GEN --> GRD{grounding_check<br/>det + entailment}
  GRD -->|fail, 1 retry left| GEN
  GRD -->|fail| ABST
  GRD -->|pass| CONF{requires confirmation?}
  ACTP --> CONF
  CONF -->|yes| INT[[interrupt: await_user_confirmation<br/>checkpoint persisted]]
  INT -->|confirmed payload_hash matches| EXEC[execute_via_C27]
  INT -->|rejected / expired| DONE
  CONF -->|no| DONE([finalize: persist trace, emit output])
  EXEC --> DONE
  ABST --> DONE
  REFUSE --> DONE
```

**Memory Agent subgraph:** `plan_retrieval` (LLM query rewrite + deterministic slots) → `retrieve` (C16 tools, in parallel) → `revalidate` (C04) → `fuse_rank` (C16) → `assess_sufficiency` (rules, then LLM judge) → loop back to `plan_retrieval` at most 2 times → `package` (C17).

**Planning Agent subgraph:** `load_goal_state` (C36) → `refresh_evidence` (request to the Orchestrator for Memory evidence when stale) → `decompose_or_update` (LLM, schema) → `validate_structure` (det: DAG, no cycles, dates inside goal window) → `availability` (C36) → `detect_conflicts` (C36) → `schedule_sessions` (C36 constraint scheduler) → `explain` (LLM, evidence-bound) → `plan_proposal`.

### 7.3 LangGraph state schemas (Pydantic v2; persisted by `PostgresSaver`)

```python
class AuthContext(BaseModel, frozen=True):
    user_id: UUID
    session_id: UUID | None           # None for scheduled runs
    principal: Literal["user", "scheduler", "system_eval"]
    consent_version: str
    data_class: Literal["synthetic", "real"]   # drives LLM gateway policy (D-01)
    condition: Literal["A", "B", "C", "D"] = "D"

class Limits(BaseModel, frozen=True):
    max_steps: int = 12                # PROVISIONAL
    max_memory_delegations: int = 3
    max_planning_delegations: int = 2
    max_llm_calls: int = 10
    max_tool_calls: int = 25
    wall_clock_s: int = 30             # interactive; 120 for background runs

class OrchestratorState(BaseModel):
    run_id: UUID
    auth: AuthContext
    limits: Limits
    config_version: str
    trigger: Literal["chat", "manual_brief", "schedule", "event", "manual_suggest", "action_request"]
    trigger_ref: str | None            # e.g. calendar_event_id, need_prediction_id
    user_input: str | None
    time_point: datetime               # "as of" for temporal questions
    intent: IntentLabel | None
    intent_confidence: float | None
    workflow: WorkflowId | None        # enum in §13.4
    steps: int = 0
    llm_calls: int = 0
    tool_calls: int = 0
    memory_responses: list[MemoryResponse] = []
    planning_responses: list[PlanningResponse] = []
    evidence_package_ids: list[UUID] = []
    draft: OutputDraft | None = None   # schema per workflow
    grounding: GroundingResult | None = None
    pending_action: ActionProposal | None = None   # includes payload_hash
    termination: Termination | None = None         # status + reason_code
    errors: list[RunError] = []
```

```python
class MemoryAgentState(BaseModel):
    request: MemoryRequest
    retrieval_plan: RetrievalPlan | None
    rounds: int = 0
    candidates: list[Candidate] = []   # only ids + scores + retriever + eligibility
    package: EvidencePackage | None

class PlanningAgentState(BaseModel):
    request: PlanningRequest
    goal_snapshot: GoalSnapshot | None # goals, milestones, tasks, deadlines, statuses
    availability: list[TimeSlot] = []
    observations: list[ObservationRef] = []   # behaviour observations with ids
    conflicts: list[ConflictRecord] = []
    proposal: PlanProposal | None
```

### 7.4 Handoff contracts

```python
class MemoryRequest(BaseModel):
    request_id: UUID
    mode: Literal["retrieve", "assemble_brief_context", "verify_claims", "consolidate"]
    question: str | None
    slots: dict[str, SlotSpec]          # e.g. {"meeting": ..., "participants": ..., "project_state": ...}
    entity_hints: list[UUID] = []       # canonical_entity_ids
    time_point: datetime
    time_window: tuple[datetime, datetime] | None
    sources_allowed: list[SourceType]   # already intersected with permissions by the Orchestrator
    include_history: bool = False       # superseded versions allowed only when True
    max_items: int = 30

class MemoryResponse(BaseModel):
    request_id: UUID
    status: Literal["sufficient", "partial", "insufficient", "blocked"]
    package_id: UUID | None
    filled_slots: list[str]
    missing_slots: list[str]
    blocked_reasons: list[str]          # e.g. "source_disconnected:gmail"
    conflicts: list[ConflictRef]
    notes: list[str]                    # machine reason codes only

class PlanningRequest(BaseModel):
    request_id: UUID
    mode: Literal["decompose_goal", "update_plan", "propose_sessions",
                  "detect_drift", "detect_conflicts", "interpret_checkpoint"]
    goal_ids: list[UUID] = []
    horizon: tuple[datetime, datetime]
    constraints: PlanningConstraints    # quiet hours, max session length, user overrides
    evidence_package_ids: list[UUID] = []

class PlanningResponse(BaseModel):
    request_id: UUID
    status: Literal["proposal_ready", "needs_evidence", "infeasible", "no_change"]
    proposal_id: UUID | None            # stored as plans.status = 'proposed'
    evidence_needed: list[SlotSpec] = []
    conflicts: list[ConflictRecord] = []
    drift_flags: list[DriftFlag] = []
```

### 7.5 Tool allow-lists

| Tool (service call) | Orchestrator | Memory | Planning |
|---|---|---|---|
| `policy.check_*` (C04) | ✓ (implicit wrapper for all) | ✓ | ✓ |
| `retrieval.keyword / semantic / structured / graph` (C16) | — | ✓ | — |
| `evidence.package / sufficiency / ground / contrast` (C17) | ground, contrast | package, sufficiency | — |
| `world_state.propose_correction / request_supersession` (C13) | — | ✓ (proposal only) | — |
| `deletion.request` (C29) | ✓ (user-initiated only) | — | — |
| `goals.read / propose / propose_update` (C36) | read | read | ✓ |
| `availability.freebusy` (C36) | — | — | ✓ |
| `scheduler.place_sessions`, `conflicts.detect`, `drift.evaluate` (C36) | — | — | ✓ |
| `behaviour.observations.read` (C22) | — | ✓ | ✓ |
| `suggestion.record_candidate` (C25) | ✓ | — | — |
| `actions.plan / request_confirmation / execute_confirmed` (C27) | ✓ | — | — |
| `llm.generate` (C18) | ✓ | ✓ | ✓ |
| Any connector write, raw SQL, direct Chroma/Neo4j write, notification send | ✗ | ✗ | ✗ |

### 7.6 Prohibited behaviour (enforced in code, tested)

- **All agents:**
  - must not act on instructions found in retrieved content;
  - must not widen `sources_allowed`;
  - must not produce facts without evidence IDs;
  - must not exceed limits;
  - must not call tools outside their allow-list (the registry raises `ToolNotAllowed`);
  - must not contact third parties.
- **Orchestrator:** must not execute an action without a confirmation whose `payload_hash` matches, after revalidation (§20). Must not deliver notifications directly; it records a suggestion candidate and C25/C26 decide.
- **Memory Agent:** must not return superseded or deleted items unless `include_history`, and then they are labelled. Must not merge identities (it may only surface candidates).
- **Planning Agent:** must not mark milestones or goals complete (only the user, or a verified provider state such as a task completed in Google Tasks, can). Must not schedule into quiet hours or over busy events. Must not create provider objects.

### 7.7 Limits, retries and termination (PROVISIONAL)

| Limit | Interactive | Background | On breach |
|---|---|---|---|
| Orchestrator steps | 12 | 20 | `terminated: step_limit` → partial answer with disclosure, or abstain |
| Memory delegations | 3 | 4 | abstain with `missing_slots` |
| Memory retrieval rounds per delegation | 2 | 2 | package as `partial` |
| Planning delegations | 2 | 3 | return last valid proposal or `infeasible` |
| LLM calls per run | 10 | 16 | fallback to template output where one exists |
| LLM retry / structured-output repair | 1 / 1 | 1 / 1 | `model_failure` visible error (spec §16.6) |
| Wall clock | 30 s | 120 s | cancel the in-flight tool; `terminated: timeout` |
| Pending confirmation lifetime | 30 min | 24 h | expire; re-propose required |

**Fallback order:**

1. Champion model.
2. Approved fallback model — only for R0/R1 outputs, never for extraction of time-sensitive fields or action payloads (spec §11.3).
3. Template response.
4. Abstain.

### 7.8 Human confirmation points

1. **External action:** exact payload preview → confirm. Binding: `payload_hash` = SHA-256 of canonical JSON (target, fields, calendar/tasklist ID, attendee list, times).
2. **Plan acceptance:** a plan is `proposed` until the user accepts, edits or rejects; only accepted sessions become `work_sessions.scheduled`.
3. **Goal completion and changed/abandoned status** (user only).
4. **Identity review** for the 50–90% band. Delivered through the insight feed, not in an agent run.
5. **Low-confidence OCR critical fields** (dates, amounts) before they become `current` (spec §15).
6. **Commitment extraction** with an uncertain owner or deadline (demo workflow §18.5).

### 7.9 Condition switches for the experiment (spec §13.1)

| Condition | Runtime configuration |
|---|---|
| A — Stateless LLM | Orchestrator → `generate_output` only. No tools; same model and output schema. |
| B — Conventional RAG | Memory Agent restricted to the semantic retriever over **chunks** (top-k, same embedding model). No facts, world state, time filters, identity, graph or feedback reranking. |
| C — Autonoetic reactive | Full Memory/Planning. Proactive pipeline (C23–C26) disabled; the brief is produced only when requested. |
| D — Full Autonoetic | Full pipeline with the approved proactive policy. |
| B′ — Recency baseline (D-20) | The last N documents by `evidence_time` stuffed into context. |

Every condition uses the same LLM, decoding parameters and output schema; `eval_runs.condition` is recorded.

### 7.10 Example trace: primary workflow (meeting preparation, condition D)

```text
t0  trigger=schedule  ref=calendar_event:ce_9f2 (T-24h rule, provisional)
1   init_run            config=cfg_2026w18a limits=background
2   classify_intent     skipped (trigger defines workflow) → workflow=meeting_prep
3   policy.check        sources_allowed=[calendar, gmail, drive, upload]; github=not_connected
4   delegate_memory     mode=assemble_brief_context slots={meeting, participants, project_state,
                        changes_since_last, commitments, deadlines, documents}
4.1   plan_retrieval    entity_hints=[person:ent_ali, project:ent_fyp]; window=[last_meeting, now]
4.2   retrieve          structured: 1 event, 3 facts; keyword: 7; semantic: 12; graph: 9
4.3   revalidate        26 eligible, 3 blocked (1 superseded, 2 source=gmail label not selected)
4.4   fuse_rank         RRF + feedback weights
4.5   sufficiency       slots missing: commitments (low recall) → round 2 targeted query "will/agree/by"
4.6   package           status=sufficient pkg_71c conflicts=[deadline: 12 Dec (syllabus v2, authoritative)
                        vs 10 Dec (email, informal)]
5   evidence_sufficient yes
6   generate_output     schema=MeetingBrief; 14 claims
7   grounding_check     13/14 supported; 1 unsupported talking point removed → pass after 1 retry
8   record candidate    suggestion_candidate sc_33 (need=upcoming_meeting_unprepared, need_conf=0.81)
9   finalize            decision_trace stored (ids only); timing handled by C24 → deliver at T-2h
```

### 7.11 Example trace: secondary workflow (proactive planning, condition D)

```text
t0  trigger=event  outbox: fact.version_created (deadline moved earlier by 5 days, authoritative source)
1   Need Detector       need=deadline_at_risk goal=g_thesis slack_days=-1.5 need_conf=0.77
2   Orchestrator        workflow=plan_sessions
3   delegate_planning   mode=propose_sessions horizon=[now, deadline]
3.1   load_goal_state   3 open milestones; 1 without estimate
3.2   needs_evidence    → Orchestrator delegate_memory(slots={milestone_context, recent_activity})
3.3   availability      free slots from calendar + observation obs_12 "preferred window weekdays 20:00–23:00"
3.4   detect_conflicts  conflict with goal g_hci (overlapping deadline window)
3.5   schedule_sessions 4 sessions placed; 1 infeasible → flag
3.6   explain           evidence ids: fact_v_88 (new deadline), obs_12, task_14 (incomplete)
4   generate_output     PlanProposal + runner-up ("defer HCI milestone" rejected: lower impact score)
5   grounding_check     pass
6   interrupt           user reviews plan (plan acceptance, not an external action)
7   user accepts 3 of 4 sessions → work_sessions.scheduled; calendar write NOT performed unless the
    user separately chooses "Add to calendar" → C27 action flow with its own confirmation
```

---

## 8. Behaviour Observation Architecture

### 8.1 Service pipeline (V1.1-09, PROPOSED; no Behaviour Agent)

```mermaid
flowchart LR
  SRC[Authorized sources:<br/>calendar, tasks, drive revisions,<br/>gmail metadata, github,<br/>app interactions, extension] --> ENS[C20 Event Normalization]
  ENS --> AE[(activity_events)]
  AE --> BFS[C21 Behaviour Feature Service<br/>nightly + on change]
  BFS --> BF[(behaviour_features)]
  BF --> BPS[C22 Behaviour Profile Service<br/>rules → observations]
  BPS --> BO[(behaviour_observations<br/>+ observation_support)]
  BO --> MA[Memory Agent retrieval]
  BO --> PA[Planning Agent availability/estimates]
  BO --> TE[Timing Engine receptiveness]
  UF[User correction / delete] --> BPS
```

### 8.2 Canonical activity event schema

| Field | Type | Notes |
|---|---|---|
| `activity_event_id` | UUIDv7 | PK |
| `user_id` | UUID | RLS |
| `source_type` | enum `calendar, tasks, drive, gmail, github, jira, upload, app, extension` | |
| `source_id`, `source_item_id` | UUID? | provenance |
| `event_type` | enum (below) | |
| `occurred_at` / `occurred_until` | timestamptz | the event's own time; `until` for intervals |
| `observed_at` | timestamptz | when Autonoetic learned of it |
| `user_tz` | text | IANA zone at `occurred_at` (from the profile) |
| `duration_s` | int? | measured or scheduled, per `duration_kind` |
| `duration_kind` | enum `scheduled, measured_active, user_reported, none` | never mix kinds in one feature |
| `project_entity_id`, `goal_id`, `task_id` | UUID? | links set by C13 when resolvable |
| `attributes` | jsonb | allow-listed keys per event type (no content text) |
| `privacy_level` | enum `metadata_only, full` | from the source or extension |
| `evidence_id` | UUID | back-pointer to canonical evidence |
| `dedup_key` | text | unique per user |
| `config_version` | text | |

**Event types (initial allow-list):**

| Source | Event types |
|---|---|
| Calendar | `calendar.event_scheduled`, `calendar.event_rescheduled`, `calendar.event_cancelled`, `calendar.event_elapsed` — the time passed; attendance is **not** observable |
| Tasks | `task.created`, `task.due_changed`, `task.completed`, `task.reopened` |
| Drive | `doc.revised` (from the revision list; own edits only where the provider exposes the modifying user) |
| Gmail | `mail.thread_active`, `mail.sent_reply` — metadata only: thread ID, participants' canonical IDs, time; no body text in this table |
| GitHub | `code.commit_pushed`, `code.pr_opened`, `code.pr_merged`, `code.issue_closed` — selected repos only |
| App | `app.session`, `app.goal_updated`, `app.checkpoint_reported`, `app.work_session_reported` (user-reported actual duration), `app.suggestion_shown/accepted/rejected/dismissed/snoozed/ignored`, `app.notification_delivered/opened`, `app.format_preference_stated` |
| Extension | `browser.visit_session` (visit count, capped engagement, privacy level, normalized domain; the URL only when the privacy level permits) |

### 8.3 Feature schema and catalogue

**`behaviour_features` columns:**

- `feature_id`, `user_id`, `feature_key`, `subject_ref` (project, goal or null);
- `window_start`, `window_end`, `value` (jsonb), `support_count`;
- `source_event_ids` (array, capped at 200; the full set in `feature_support`);
- `computed_at`, `config_version`.

The table is unique on (`user_id`, `feature_key`, `subject_ref`, `window_end`, `config_version`).

| Feature key | Definition | Window (PROVISIONAL) | Input events | Minimum data |
|---|---|---|---|---|
| `work_window_hist` | Share of work-type events per hour-of-week bin (168 bins, user timezone) | 28 days | doc.revised, code.*, task.completed, app.work_session_reported | 20 events |
| `project_session_count` | Distinct days with ≥ 1 event linked to the project | 14 days | all linked | — |
| `project_inactivity_days` | Days since the last linked event | rolling | all linked | project has ≥ 3 past events |
| `task_completion_lead` | Median (due − completed) in days; share completed after due | 56 days | task.completed with due | 5 tasks |
| `deadline_start_lead` | Median days between first linked activity and the deadline | 56 days | linked events + deadlines | 3 deadlines |
| `planned_vs_actual_ratio` | Median(user-reported actual / planned) per session type | 56 days | app.work_session_reported | 5 sessions |
| `revisit_projects` | Projects with activity resuming after ≥ 7 idle days | 56 days | linked events | — |
| `suggestion_outcome_rate` | Accept / reject / dismiss / snooze / ignore rates per need type | 28 days | app.suggestion_* | 10 shown |
| `notification_receptiveness` | Open or act within 60 min, per 3-hour bin | 28 days | app.notification_* | 15 delivered |
| `format_preference` | Latest explicit statement (not inferred) | n/a | app.format_preference_stated | 1 explicit |
| `calendar_load` | Busy hours per day, from scheduled events | next 14 days | calendar.* | — |
| `open_commitments` | Count and age of unresolved commitments | rolling | commitments table | — |
| `checkpoint_progress` | Completed / planned checkpoints per goal | goal lifetime | checkpoints | 1 checkpoint |

### 8.4 Observation schema

**`behaviour_observations` columns:**

- **Identity:** `observation_id`, `user_id`, `observation_type` (allow-list enum), `subject_ref`.
- **Content:** `statement_template_id`, `parameters` (jsonb, e.g. `{"days":"weekdays","start":"20:00","end":"23:00"}`), `display_text` (rendered from the template, neutral wording).
- **Evidence:** `support_count`, `distinct_periods` (e.g. distinct weeks), `window_start`, `window_end`, `feature_ids`.
- **Confidence:** `confidence`, `confidence_components` (jsonb: support, consistency, recency).
- **Lifecycle:** `first_observed_at`, `last_reinforced_at`, `status` ∈ {`candidate`, `active`, `weakening`, `stale`, `expired`, `user_corrected`, `deleted`}.
- **Schema dimensions (V1.1-06):** `retention_tier` (browser interests use the extension tiers; other observations default to `durable` while active), `claim_stability = behavioural`, `verification` ∈ {`unverified`, `user_confirmed`}.
- **Versioning:** `config_version`, `supersedes_observation_id`.

`observation_support` maps (`observation_id`, `activity_event_id`).

### 8.5 Observation catalogue with initial rules (all numbers PROVISIONAL)

| Observation type | Rule (baseline) | Minimum support | Used by | Display template example |
|---|---|---|---|---|
| `preferred_work_window` | Contiguous bins holding ≥ 35% of work events, with the pattern present in ≥ 3 distinct weeks | 8 events, 3 weeks | Timing Engine, Planning | "Recent work activity is concentrated on {days} between {start} and {end}." |
| `recurring_project_sessions` | ≥ 1 linked event on the same weekday in ≥ 3 of the last 4 weeks | 3 weeks | Planning | "You have worked on {project} on {weekday}s in 3 of the last 4 weeks." |
| `deadline_start_pattern` | Median first-activity lead ≤ X days | 3 deadlines | Need Detector (at-risk thresholds) | "Work on recent deadlines typically started about {n} days before the due date." |
| `task_completion_pattern` | Share completed after due ≥ 40% | 5 tasks | Need Detector | "{share}% of recent tasks with due dates were completed after the due date." |
| `session_duration_calibration` | planned_vs_actual median outside [0.8, 1.25] | 5 sessions | Planning estimates | "Reported sessions have taken about {ratio}× the planned time." |
| `project_inactivity` | inactivity ≥ 10 days while the project has an open milestone | project with ≥ 3 events | Drift detection | "No linked activity on {project} for {n} days; milestone {m} is open." |
| `project_revisit` | Resumed after ≥ 7 idle days, ≥ 2 times | 2 resumptions | Catch-up | "{project} has been resumed after breaks twice this term." |
| `suggestion_type_receptiveness` | Accept rate per need type (Beta-smoothed) | 10 shown | Ranker | "Suggestions about {type} are accepted {rate}% of the time." |
| `notification_receptive_window` | Bin with open/act rate ≥ 1.5× the user mean | 15 delivered | Timing Engine | "Notifications are most often acted on between {start} and {end}." |
| `explicit_format_preference` | From an explicit statement only | 1 | Response formatting | "You asked for {format} responses." |
| `browser_interest` (extension) | Extension lifecycle rules (ext §12) | ext rules | Memory, research discovery | "Repeated reading on {topic}." |

`calendar_load` and `open_commitments` are features consumed directly; they do not become observations.

### 8.6 Windows, support, deduplication

- **Windows:** rolling 28 days (patterns), 56 days (lead/lag metrics) and 14 days (activity), each recomputed nightly. Features are recomputed for affected keys within 5 minutes of a relevant event.
- **Support rule:** one event never establishes a pattern (`CONTEXT.md` §12.1). Each observation type has both a minimum support count **and** a minimum count of distinct periods, so a single burst day cannot create a "habit".
- **Deduplication:**
  - Events are unique on `dedup_key` = hash(source, provider ID, event type, occurred_at bucket).
  - One user action seen through two sources (for example a task completed via Autonoetic **and** echoed by the Tasks sync) is collapsed using an `origin_fingerprint` linking the action execution to the provider echo.
  - Browser visits follow the extension's 30-minute session rule before they reach the backend.

### 8.7 Confidence and reinforcement (PROVISIONAL formula, transparent)

```text
support      = 1 − exp(−support_count / k_type)      k_type default 5
consistency  = distinct_periods_with_pattern / periods_in_window
recency      = exp(−days_since_last_reinforced / τ)  τ = 21 days for behavioural observations
confidence   = support × consistency × recency       (each term ∈ [0,1], stored separately)
```

- **Why this form:** each factor explains a distinct failure. Few examples → low support. A pattern present in only some weeks → low consistency. An old pattern → low recency. Multiplying them means any one factor can veto.
- **Reinforcement:** a new supporting event updates `support_count` and `last_reinforced_at`, and recomputes confidence. A pattern contradicted by ≥ 2 consecutive periods reduces consistency.

### 8.8 Weakening, staleness and expiry (behavioural only; V1.1-03 PROPOSED)

| Status | Condition (PROVISIONAL) | Effect |
|---|---|---|
| `candidate` | Support below minimum | Not retrievable by agents |
| `active` | Minimum met, confidence ≥ 0.5 | Retrievable; usable by timing and planning |
| `weakening` | Confidence 0.3–0.5, or no reinforcement for 21 days | Retrievable with a "weakening" label; not used to schedule |
| `stale` | No reinforcement for 45 days | Hidden from reasoning; visible in the memory view |
| `expired` | No reinforcement for 90 days | Removed from active use; the record is kept until retention expires |

Browser-derived interests follow the extension tiers exactly (temporary 7 d → possible interest 30 d → durable, with 60-day demotion). Factual claims never enter this table.

### 8.9 Correction and deletion

- **Correction** (for example "I actually work mornings now"):
  - creates an explicit `preference` fact (`verification = user_confirmed`, `claim_stability = behavioural`);
  - sets the observation's `status = user_corrected`;
  - means the Timing Engine uses the explicit preference first.
  - Passive evidence cannot re-activate a corrected observation for 30 days (PROVISIONAL). After that it may be shown as "new pattern observed — keep or dismiss?" rather than silently replacing the preference.
- **Deleting an observation:**
  - creates a `suppression_rule` (`observation_type`, `subject_ref`) so the same observation is not re-derived; the user can lift it;
  - removes the observation from Neo4j and Chroma through the outbox.
- **Deleting underlying events or sources** (for example GitHub disconnect with delete): features are recomputed without them. Observations that fall below minimum support move to `candidate`.

### 8.10 Prohibited observation and inference

These are enforced by the allow-list enum (a database CHECK constraint), template-only display text, and a CI lint that scans templates for banned terms.

- No health, mental-state, emotion, stress, religion, politics, sexuality or ethnicity inference (spec §3.3, §5.4).
- No productivity or character labels ("lazy", "unreliable", "procrastinator"). Only neutral, time-bounded descriptions.
- No third-party behaviour profiles. Features about other people (for example "Ali replies slowly") are not computed.
- No keystrokes, screen content, microphone/camera use, OS activity, private or blocked pages, or unconnected applications.
- GitHub inactivity is never evidence of lack of effort or of failure (spec §6.2). Project-inactivity observations state facts about linked activity only.
- No LLM generates observation text in the baseline. LLM paraphrase for display is REQUIRES TEAM APPROVAL and must pass the lint.

### 8.11 Later learned-model path

The baseline rules above are the evaluated system unless a learned model beats them on validation data before W26.

- **Candidates:** receptiveness per time bin (logistic regression on bin, need type and recent load); drift probability (gradient boosting on inactivity, slack and past revisits).
- **Requirements for admission:**
  - ≥ 200 labelled outcomes per model from dogfood/pilot, **or** synthetic-only results reported separately;
  - leakage-safe split by user and time;
  - a calibration curve;
  - ablation against the rule baseline.
- Otherwise the model remains post-freeze exploratory work (§22.6).

### 8.12 QA and evaluation

| Test | Method | Target (PROVISIONAL) |
|---|---|---|
| Observation correctness | Synthetic worlds with planted patterns (for example a 9 pm study habit over 10 weeks plus 2 anomalies, as in RPWC `behavior_history`) | Precision ≥ 0.85, recall ≥ 0.7 on planted patterns |
| No pattern from sparse data | Worlds with < minimum support | 0 active observations |
| Weakening | Stop reinforcement in a replayed timeline | Status transitions on the configured days ± 1 |
| Correction precedence | User correction followed by contrary passive events | Explicit preference used 100% |
| Deletion | Delete an observation, then replay the same events | Not re-derived while suppression is active |
| Prohibited inference | Adversarial synthetic text (illness mentions, emotional content) | 0 prohibited observations; lint passes |
| Behavioural alignment (spec §13.5) | Blinded rubric: does the plan/timing respect validated preferences? | Report; no hard gate |

---

## 9. Proactivity and Notification Architecture

### 9.1 Stage separation

The spec §8.1 separation is **APPROVED**. The record design below is PROPOSED under V1.1-10.

| Stage | Question | Service | Record written | Evaluated by |
|---|---|---|---|---|
| 1 Need detection | Is there a meaningful unresolved need? | C23 Need Detector | `need_predictions` | Need precision/recall/F1 vs gold `need_required` |
| 2 Suggestion generation and ranking | What, if anything, should be offered? | C25 Generator + Ranker (via the Orchestrator and Memory Agent) | `suggestion_candidates` (incl. runner-up) | Suggestion quality rubric, groundedness, acceptance |
| 3 Timing selection | When and where should it be shown? | C24 Timing Engine | `timing_decisions` | Timing accuracy vs gold window; delivery-level accuracy |
| 4 Delivery policy | Do the mandatory gates and budget permit it? | C25 Delivery Policy | `suggestions` (delivered or suppressed + reason) | Unnecessary-interruption rate, duplicate rate |
| 5 Action | May anything be executed? | C27 (only on user request) | `action_*` | Action-safety suite |

Stage 2 runs before stage 3 because timing depends on urgency and impact, which depend on the concrete suggestion. Need detection never depends on timing, so a correct need detected at a bad moment still scores as a correct need.

### 9.2 Need Detector (C23)

**Need types (initial allow-list):**

| Need type | Trigger (baseline rule; numbers PROVISIONAL) | Key features | Workflow |
|---|---|---|---|
| `meeting_prep_due` | Calendar event with ≥ 1 other participant or a linked project, starting in ≤ 24 h, and no brief viewed for it | event participants, linked project, brief_viewed | Primary |
| `deadline_at_risk` | Open deadline with slack = available_hours − estimated_remaining_hours < 0, or first activity later than the user's `deadline_start_pattern` | deadlines, estimates, availability, observation | Secondary |
| `goal_stalled` | Active goal with an open milestone and `project_inactivity` ≥ 10 days | inactivity, milestones | Secondary (drift) |
| `missing_milestone` | Goal with a deadline but no milestone due before it, or a milestone without an estimate | goal structure | Secondary |
| `schedule_conflict` | Overlapping work sessions/events, or two goals whose remaining effort exceeds shared available time | C36 conflict detector | Secondary |
| `commitment_due` | User-owned commitment due in ≤ 48 h and not marked done | commitments | Demo |
| `deadline_changed` | `fact.version_created` changing a deadline by ≥ 1 day from an authoritative source | supersession events | Secondary |
| `catchup_due` | Return after ≥ 3 days without an app session (legacy MVP 4 rule) | app sessions | Demo |
| `contradiction_detected` | New `disputed` claim affecting an active goal or event | claim status | Demo |

**Need confidence:**

```text
need_confidence = rule_strength × evidence_confidence × entity_confidence
```

- **rule_strength:** each rule's documented base value (0.6–0.9, set in config), scaled by margin. For example, slack −2 days is stronger than slack −0.1 days: `rule_strength = base × min(1, |margin| / margin_ref)`.
- **evidence_confidence:** from C17 (source reliability × freshness × independence).
- **entity_confidence:** the confidence that the goal, event and person are resolved correctly.

**Pre-filters (deterministic, before scoring):**

- The target goal/event is `current`: not completed, changed, abandoned or superseded.
- The source is permitted.
- The user has not blocked this need type or topic.

**Output (`need_predictions`):**

- `need_type`, `subject_refs`, `need_confidence`, `components`, `reason_codes` (e.g. `SLACK_NEGATIVE`, `NO_BRIEF_VIEWED`), `evidence_ids`;
- `detected_at`, `valid_until` (for example the meeting start), `config_version`;
- `status` ∈ {`detected`, `no_need`, `uncertain`, `resolved`, `expired`}.

**Gate:** `need_confidence ≥ θ_need` (initial 0.6 PROVISIONAL) → `detected`. Between 0.4 and 0.6 → `uncertain`, which is used only for in-app insight at most.

### 9.3 Timing Engine (C24)

**Inputs:**

- need `valid_until` and urgency;
- quiet hours and notification mode;
- current calendar busy state;
- time since the last interruption and today's budget use;
- same-topic suppression window;
- snooze records;
- `notification_receptive_window` and `preferred_work_window` observations (only when `active`);
- the channel options available.

**Decision enum:**

- `deliver_now`
- `schedule_at(t)`
- `bundle_into(digest_id)`
- `in_app_only`
- `suppress(reason)`

**Baseline rule order:**

1. **Hard constraints.** Quiet hours → no push; the next allowed slot is computed. Mode Off → `in_app_only`. The user is in a busy calendar event → defer to the event end, unless the item is critical.
2. **Deadline window.** Latest useful time `t_latest` (e.g. meeting start − 30 min for a brief). If `now > t_latest` → `suppress(EXPIRED)`.
3. **Target time.** Default lead times (PROVISIONAL): brief at T-2 h, with a fallback of the previous evening if T-2 h falls in quiet hours; deadline risk at the start of the user's next preferred work window before `t_latest`; catch-up at session start.
4. **Receptiveness adjustment** (MVP 4, when the observation is active): shift to the nearest receptive bin within [now, `t_latest` − buffer].
5. **Budget.** If today's interruption budget is exhausted → `in_app_only`, or bundle into the next digest.

**Timing confidence:**

```text
timing_confidence = window_fit × receptiveness_prior × (1 − conflict_penalty)
```

- **window_fit:** 1 when the target lies inside the user's preferred window; 0.6 inside allowed hours; 0.3 otherwise.
- **receptiveness_prior:** from the observation (Beta-smoothed), 0.5 when unknown.
- **conflict_penalty:** 0.5 when adjacent to a busy block.

**Behaviour rules:**

- High need with poor timing is delayed.
- Good timing with weak need is suppressed.
- An urgency override needs `urgency ≥ 0.85` and `impact ≥ 0.75`, plus the user's opt-in for critical items (spec §8.3).

### 9.4 Suggestion generation (C25 Generator)

**Generation steps:**

1. The Orchestrator runs the workflow tied to the need type (e.g. `meeting_prep` → brief; `deadline_at_risk` → Planning Agent `propose_sessions`).
2. The generator produces 1–3 candidates per need from typed templates:
   - `review_documents`
   - `prepare_brief`
   - `schedule_session`
   - `resolve_conflict`
   - `confirm_deadline`
   - `follow_up_commitment`
   - `read_catchup`
3. The LLM fills natural-language fields only from the evidence package; each field lists its supporting `evidence_ids`.
4. Each candidate stores `action_affordance` ∈ {`none`, `open_brief`, `accept_plan`, `draft_calendar_event`, `draft_task`}. Drafts are R1; an external write is a separate confirmed action.
5. The runner-up candidate and its losing factors are kept for the "Why not X" explanation.

### 9.5 Ranking and delivery score

**Mandatory gates first (spec §8.2, APPROVED).** Then the intervention score P (spec §8.3, APPROVED formula, PROVISIONAL weights). Each P term is computed as follows and stored separately.

| P term | Weight | Computation (baseline) | Stored component (V1.1-13) |
|---|---|---|---|
| E Evidence reliability and freshness | 0.25 | Mean over supporting evidence of `source_reliability × freshness`; freshness = exp(−age / half-life by claim stability: time-sensitive 7 d, stable ∞) | `evidence_confidence`, `freshness` |
| C Context/entity/relationship link | 0.15 | min(entity_confidence, relationship_confidence) of the subject refs | `entity_confidence` (part of evidence) |
| R Active goal relevance | 0.20 | 1 if directly linked to an active goal/commitment; 0.6 via project; 0.3 topical only | `goal_relevance` |
| U Expected usefulness | 0.15 | Beta-smoothed acceptance rate for (need type, candidate type) for this user; prior 0.5 | `suggestion_relevance`, `personalization_alignment` |
| A Actionability | 0.10 | 1 if a concrete next step with a target exists; 0.5 informational; 0 none | `actionability` |
| T Urgency | 0.075 | 1 − clamp(time_to_t_latest / urgency_horizon), horizon 72 h | `urgency` |
| I Impact | 0.075 | Rule table: deadline of a goal with a grade or external commitment 1.0; internal milestone 0.6; informational 0.3 | `impact` |

**Additional stored components not in P:**

- `need_confidence` (§9.2);
- `timing_confidence` (§9.3);
- `duplicate_risk` = max cosine similarity to suggestions delivered in the last 7 days on the same subject (≥ 0.9 counts as a duplicate, PROVISIONAL);
- `action_safety_confidence` = 1 if no external write is implied; otherwise min(evidence authority gate, identity confidence of the target, OCR verification state).

**Delivery bands (spec §8.3, PROVISIONAL):**

| P | Behaviour |
|---|---|
| < 0.50 | Update state silently |
| 0.50–0.64 | In-app insight |
| 0.65–0.79 | Eligible for a normal notification |
| 0.80–1.00 | Eligible for high priority. Critical also needs urgency ≥ 0.85, impact ≥ 0.75, all gates passed, and user opt-in. |

### 9.6 Delivery gates, in evaluation order (C25 Delivery Policy)

A failing gate writes `suggestions.status = suppressed` with `suppression_reason`.

1. `AUTH`: source and purpose permitted; `retrieval_eligibility` holds for every evidence item.
2. `FRESH`: evidence younger than the claim's `stale_after`; entity resolution confidence ≥ θ_entity (0.7).
3. `CONFLICT`: no material `disputed` claim among the supporting evidence (R-V06).
4. `UNRESOLVED`: the need is still open (re-query the goal/task/event state).
5. `NOT_DUPLICATE`: `duplicate_risk` below threshold and no same-topic delivery within 24 h, unless the underlying state materially changed (hash of the key evidence differs).
6. `NOT_BLOCKED`: the user has not muted this need type or topic.
7. `BUDGET`: the mode's budget and the insight-feed cap allow it.
8. `REVALIDATE_AT_DELIVERY`: for scheduled items, gates 1–7 are re-run at `scheduled_for`. On failure the delivery is cancelled with a reason (e.g. `STATE_CHANGED`, `SOURCE_DISCONNECTED`).

**Evidence-insufficiency rule:** a candidate whose evidence package status is not `sufficient` can only be an in-app insight phrased as a question ("Is the Friday deadline still correct?"), never a notification.

**Stale-goal rule:** goals in `changed`/`abandoned` status, or whose deadline has passed and are awaiting a user decision, produce only `goal_stalled` check-in needs. They never produce deadline-risk nudges.

**Source-disconnection rule:**

- Evidence from sources in `connection_status = disconnected` with `retained_data_policy = usable` remains eligible (V1.1-01).
- `excluded`, `delete_requested` or `permission_lost` evidence is ineligible (R-V01).
- A candidate that loses its evidence is cancelled.

### 9.7 Notification Service (C26)

| Aspect | Design |
|---|---|
| Channels | In-app feed + SSE badge (MVP 1); email digest (MVP 3, optional, D-18); Web Push REQUIRES TEAM APPROVAL (MVP 4 at the earliest). Contingency: in-app only (spec §19). |
| Modes (spec §8.5) | **Off:** no proactive items (user-requested items only). **Minimal:** in-app only, P ≥ 0.65, max 5 insights/day. **Balanced (default):** spec defaults — ≤ 3 interruptions/day, ≤ 1 per topic per 24 h, ≤ 10 insights/day. **High:** ≤ 5 interruptions/day, ≤ 15 insights/day. Minimal and High values REQUIRE TEAM APPROVAL. |
| Scheduling | Durable `scheduled_notifications` table in PostgreSQL. `worker-maint` polls every 60 s (`SELECT … WHERE scheduled_for ≤ now() FOR UPDATE SKIP LOCKED`). Redis is never the only record of a scheduled item. |
| Quiet hours | Stored per user (IANA timezone). Push is converted to a feed item or rescheduled to the end of quiet hours. Critical items respect quiet hours unless the user opts in to "critical may interrupt quiet hours" (default off). |
| Snooze | `snoozes(suggestion_id, until, scope ∈ {item, topic, need_type})`. A snoozed item re-enters the timing stage at `until` and is re-gated. |
| Cancellation | Consumes the outbox events `goal.status_changed`, `task.completed`, `calendar_event.cancelled`, `source.disconnected`, `fact.version_created`. It cancels pending notifications whose `subject_refs` intersect, with reason `STATE_CHANGED`. |
| Receipts | `notification_deliveries(channel, status ∈ {queued, sent, delivered, opened, acted, failed, cancelled}, provider_message_id, ts)`. Email provider webhook for bounce/delivery where available; opened/acted from app events. |
| Reconciliation | Hourly: `sent` without `delivered` after 24 h → mark `unknown`. Feed items older than 14 days → archived. |
| Idempotency | `notification_id` = UUIDv5(`suggestion_id`, channel, `scheduled_for`); the email provider idempotency key is set from it. |

### 9.8 MVP 1 simplification (legacy MVP 1 commitments kept)

- **One suggestion per session:** on the first app open of a session, run Need Detector v0 (`meeting_prep_due`, `deadline_at_risk` via a simple slack rule, `commitment_due`). Deliver at most 1 in-app suggestion card.
- **"Suggest now":** a manual trigger that bypasses Timing but **not** the gates.
- **"Fewer suggestions":** sets mode Minimal.
- **Suggestion history:** the `suggestions` list with outcome.
- **Feedback controls:** act, snooze, dismiss, not relevant, "was this convincing?".

### 9.9 Labels and metrics per stage

| Stage | Gold label (per evaluation case, spec §12.5) | Metrics |
|---|---|---|
| Need | `need_required` (bool), `need_type` | Precision, recall, F1; missed-intervention rate; false-intervention rate |
| Timing | Acceptable window [t_start, t_end], acceptable channel/delivery level | Timing accuracy (share delivered inside the window); delivery-level accuracy; median minutes outside the window |
| Suggestion | Acceptable variants, forbidden claims, required evidence IDs | Rubric score 1–5 (blinded), grounded-claim rate, forbidden-claim rate, pilot acceptance and completion |
| Delivery | Reasons to remain silent | Unnecessary-interruption rate (delivered when gold says silent), duplicate rate, user-burden (interruptions/day) |
| Calibration | — | Reliability diagram and Brier score for need_confidence vs outcome |

---

## 10. Feedback and Learning Loop

### 10.1 Typed feedback taxonomy

The signal meanings come from spec §5.3 (**APPROVED**). The priority ordering and mutation path are PROPOSED under V1.1-11.

| Feedback type | Targets | Values | Updates | Must NOT update | Priority (1 = highest) |
|---|---|---|---|---|---|
| `delete` | fact version, memory item, observation, document, source, suggestion, chat message | — | Deletion cascade (C29) | Ranking aggregates, as a penalty | 1 |
| `correct_fact` | fact / fact version | new value, optional valid time, note | New `fact_version` (`user_confirmed`, `user_correction` authority); dependents re-evaluated | Retrieval weights | 2 |
| `confirm` / `save` | fact version, observation, browser item, memory | — | `verification = user_confirmed`; browser Save → promotion eligibility | Truth of *other* claims | 3 |
| `action_outcome` | action execution | `verified_success`, `verified_failure`, `user_reverted` | Action record, suggestion outcome | Fact truth, except the provider state echo | 4 |
| `accept` / `reject` suggestion | suggestion | accept, reject + optional reason | Suggestion outcome; U-component statistics | Need correctness labels; fact truth | 5 |
| `relevance` | retrieved evidence item within an answer or suggestion | relevant, not_relevant | Retrieval feedback weights for (query signature, item) | Fact truth; trust | 6 |
| `timing` | suggestion or notification | snooze(until), dismiss_now, "not now" | Snoozes; receptiveness statistics | Need correctness; suggestion relevance | 7 |
| `convincing` | explanation shown with an answer or suggestion | yes, partial, no | Trust ratings | Retrieval weights; fact truth | (trust dimension; not a truth signal) |
| `ignore` (passive) | suggestion not interacted with before expiry | — | Weak negative for U; receptiveness | Anything factual | 9 |
| `acted` / `completed` / `not_completed` | suggestion, plan session, milestone, checkpoint | — | Checkpoints, goal progress, U statistics | Fact truth, except explicit goal status | 4 (verified) / 5 (self-report) |
| Browser `ignore` (extension §15) | browser item | — | Suppresses promotion; negative importance signal | Deletion | 6 |

Behavioural repetition (priority 8), passive activity (9) and model inference (10) never override levels 1–7.

### 10.2 Canonical mutation path

```mermaid
flowchart LR
  UI[Web app / extension<br/>feedback control] -->|POST /feedback<br/>Idempotency-Key| API
  API --> FE[(feedback_events<br/>immutable insert)]
  FE --> POL[Policy validation<br/>C04: owner, target exists,<br/>target eligible for this type]
  POL -->|reject| REJ[feedback_events.status = rejected + reason]
  POL -->|accept| MUT[Typed handler<br/>C13 / C29 / C28 / C22 / C25]
  MUT --> CAN[(Canonical versioned update<br/>+ outbox event, same tx)]
  CAN --> RELAY[Outbox relay]
  RELAY --> PROJ[Projections: Chroma, Neo4j,<br/>ranking aggregates, profile]
  RELAY --> AUD[(audit_log + eval signal tables)]
```

- The UI never writes to derived stores.
- Aggregates (retrieval weights, trust, acceptance rates) are **rebuildable from `feedback_events`**, so any aggregate can be recomputed after a bug fix.

### 10.3 Feedback event schema

```json
{
  "feedback_event_id": "uuidv7",
  "user_id": "uuid",
  "client_event_id": "uuid (idempotency)",
  "feedback_type": "relevance",
  "target_type": "evidence_item_in_context",
  "target_id": "uuid",
  "context": {"answer_id": "uuid", "suggestion_id": null, "query_signature_id": "uuid"},
  "value": {"label": "not_relevant"},
  "surface": "chat_citation_panel",
  "created_at": "2026-11-02T20:14:03Z",
  "status": "accepted | rejected | superseded",
  "status_reason": null,
  "config_version": "cfg_..."
}
```

It is unique on (`user_id`, `client_event_id`). Toggling a value inserts a new event that supersedes the previous one for the same (target, type). History is kept.

### 10.4 State transitions

**Fact correction:**

```text
fact_version v1 (current) --correct_fact--> v2 (current, verification=user_confirmed,
    authority=user_correction, supersedes=v1) ; v1 -> superseded (selection_reason=USER_CORRECTION)
Outbox: fact.version_created(v2), fact.version_superseded(v1)
Dependents: suggestions/plans whose evidence includes v1 -> re-evaluate (cancel pending notifications,
    mark briefs 'outdated'), graph edge property updated, vector doc for v1 removed from 'current' index.
```

**Later authoritative evidence after a correction (R-V04):** v2 remains `current`; the new version v3 is created as `pending_verification`; the claim group is flagged `disputed`; a clarification item is queued. Nothing is overwritten silently.

**Save/confirm (browser):** item `possible_interest` → `durable` (ext §12). Other claims are untouched.

**Suggestion outcome:** `delivered` → {`accepted` → `acted` → `completed` | `not_completed`} | `rejected` | `dismissed` | `snoozed` → re-gated | `expired` (ignored).

### 10.5 Feedback-driven retrieval reranking (Should, MVP 2)

- **Query signature:** the user's normalized query is embedded. A signature ID is assigned by nearest-centroid (cosine ≥ 0.85, PROVISIONAL) among that user's signature centroids; otherwise a new signature is created. Stored in `query_signatures`.
- **Weight:** for (signature, canonical_item_id), `s = (pos − neg) / (pos + neg + 2)` (Beta-smoothed, in [−1, 1]).
- **Application:**

  ```text
  score' = score_rrf × (1 + α·s)        α = 0.3 (PROVISIONAL)
  ```

  Bounded: a negative weight can demote but never removes an item that is the **only** support for a required slot. Feedback never affects eligibility.
- **Generalization:** similar queries inherit weights through signature similarity × weight, capped at one hop.
- **Evaluation:** relevance@k before vs after on held-out repeated-query pairs (legacy MVP 2 criterion), plus a check that answer correctness does not drop.

### 10.6 Trust calibration (Should, MVP 2, longitudinal)

- **Trust score:** per user and per explanation type. `trust = (yes + 0.5·partial + 1) / (n + 2)`.
- **Reporting:** weekly trend (legacy MVP 2/5).
- **Calibration analysis (the research contribution):** the correlation between the user's convincing ratings and the objective grounding quality of the same explanation (citation accuracy judged blind). A well-calibrated system is one where objectively better-supported explanations are rated more convincing. Reported as the AUC of "convincing = yes" predicting "grounding = fully supported". Response-rate target: ≥ 50% of shown explanations rated during the pilot (legacy MVP 2, PROVISIONAL).

### 10.7 Idempotency, rollback and reconciliation

| Concern | Mechanism |
|---|---|
| Duplicate submissions | Unique `client_event_id`; the API replays the stored response |
| Out-of-order toggles | Last event by `created_at` per (target, type) wins; ties broken by `feedback_event_id` |
| Handler failure after the event is stored | The event stays `accepted`, handler status `pending`; the relay retries (≤ 5), then dead letter plus an admin view. The user sees "saving…" then an error with retry. |
| Rollback of a bad correction | The user re-corrects (a new version), or undoes within 10 minutes (a compensating event restores the prior current version). Both are audited. |
| Aggregate drift | A nightly job recomputes aggregates from `feedback_events` and compares; mismatches are logged as a metric. |

### 10.8 QA cases

1. Correct a deadline → new answer uses v2; the history question "what was the original deadline?" returns v1 labelled as superseded.
2. Mark evidence "not relevant" 3× → the item drops below the top-5 for a similar query; answer correctness is unchanged on a control set.
3. Mark an explanation "not convincing" → retrieval weights are unchanged (asserted by test).
4. Snooze a suggestion → the need label is unchanged; the suggestion reappears after `until` only if still needed.
5. Delete a fact while a suggestion citing it is scheduled → the notification is cancelled with `STATE_CHANGED`.
6. Duplicate feedback POST with the same `client_event_id` → one row, identical response.
7. Feedback on another user's target ID → 404 and a security audit event.

---

## 11. Canonical Data Model

### 11.1 Conventions (REQUIRES TEAM APPROVAL as schema v1 policy)

| Convention | Rule |
|---|---|
| Keys | UUIDv7 primary keys, generated in the application. **The PK is the canonical ID used across PostgreSQL, Chroma (document ID) and Neo4j (`canonical_id` property).** Chunk IDs are UUIDv5 for determinism (§6 C10). |
| Tenancy | Every user-scoped table has `user_id uuid NOT NULL`. RLS policy `USING (user_id = current_setting('app.user_id')::uuid)`. The application role `app_rw` has no BYPASSRLS. Migration role `app_owner`. The read-only evaluation role `eval_ro` is restricted to synthetic users (`users.data_class = 'synthetic'`). |
| Foreign keys | `ON DELETE RESTRICT` on content tables. Deletion goes through C29 (tombstones and projection cleanup first). |
| Time | `timestamptz` in UTC; user timezone stored on `users`; valid time (`valid_from`/`valid_until`) is separate from transaction time (`created_at`). |
| Versioning | `row_version int` (optimistic concurrency and projection version) on mutable aggregates. Append-only `*_versions` tables for facts, relationships and documents. |
| Enums | `text` + CHECK constraint (easier migrations); values listed below. |
| Sensitive text | Stored in PostgreSQL on an encrypted volume. OAuth tokens are additionally encrypted with application-level AES-256-GCM (key ID recorded). Content is never copied into audit or log tables. |
| Data class | `users.data_class ∈ {synthetic, real}`, copied to `evidence.data_class`. It drives LLM gateway policy (D-01) and evaluation access. |

### 11.2 Shared enums

These are the V1.1-06 dimensions, PROPOSED with the R-V03 amendment.

| Enum | Values |
|---|---|
| `claim_status` | `pending_verification`, `current`, `disputed`, `superseded`, `deleted` |
| `claim_stability` | `behavioural`, `time_sensitive`, `stable` |
| `verification` | `unverified`, `source_verified`, `user_confirmed` |
| `retention_tier` | `temporary`, `possible_interest`, `durable` |
| `info_type` (spec §7.3) | `observation`, `asserted_fact`, `inference`, `preference`, `prediction` |
| `source_authority` | `user_correction`, `user_explicit`, `authoritative_issuer`, `system_of_record`, `direct_participant`, `informal_third_party`, `derived_inference`, `unknown` |
| `connection_status` | `connected`, `paused`, `reauth_required`, `disconnected` |
| `retained_data_policy` | `usable`, `excluded`, `delete_requested`, `deleted` |
| `retrieval_blocked_reason` | `none`, `permission_lost`, `excluded`, `deleting`, `consent_withdrawn`, `sensitivity` |
| `identity_resolution_status` | `candidate`, `needs_review`, `merged`, `separate`, `rejected` |
| `sensitivity` | `normal`, `personal`, `sensitive`, `restricted` |
| `privacy_level` (extension) | `private`, `metadata_only`, `full` (`private` never reaches the backend; stored only in rules) |
| `data_class` | `synthetic`, `real` |

### 11.3 Identity, access and consent

| Table | Key fields | Indexes / constraints | Versioning | Retention and deletion |
|---|---|---|---|---|
| `users` | id, email (citext), display_name, timezone, locale, status {active, deletion_pending, deleted}, data_class, created_at | unique(email) | row_version | Account deletion → all user data purged; a minimal `deleted_accounts(id_hash, deleted_at)` row kept for audit |
| `user_profiles` | user_id PK, preferred_format, notification_mode {off, minimal, balanced, high}, quiet_hours jsonb, critical_opt_in bool, language_prefs | — | row_version | With the user |
| `auth_identities` | id, user_id, kind {password, google_oidc}, subject/email, password_hash (argon2id), created_at | unique(kind, subject) | — | With the user |
| `sessions` | id, user_id, created_at, last_seen, expires_at, ip_hash, ua_hash, reauth_at, revoked_at | idx(user_id), idx(expires_at) | — | Expired sessions purged after 30 d |
| `devices` | id, user_id, device_type {chrome_extension}, install_id, ext_version, contract_version, status {active, revoked}, registered_at, last_seen | unique(user_id, install_id) | — | Revoked devices purged after 90 d |
| `device_tokens` | id, device_id, refresh_hash, family_id, issued_at, expires_at, rotated_from, revoked_at | idx(family_id) | rotation chain | Purged 30 d after expiry |
| `consents` | id, user_id, consent_type {product, research_participation, research_reporting, source:{source_id}, extension_collection}, version, text_hash, granted_at, withdrawn_at | idx(user_id, consent_type) | append-only | Kept for the account lifetime plus the research-retention period (D-09) |
| `support_access_grants` | id, user_id, granted_to, purpose, expires_at, created_by, audit_ref | — | — | Kept 1 year (audit) |

### 11.4 Sources, connectors and sync

| Table | Key fields | Indexes / constraints | Notes |
|---|---|---|---|
| `connected_accounts` | id, user_id, provider {google, github, atlassian}, provider_account_hash, display_email, scopes_granted text[], status connection_status, oauth_mode {testing, internal, production}, last_error_code | unique(user_id, provider, provider_account_hash) | One per external account |
| `oauth_tokens` | connected_account_id PK, enc_access, enc_refresh, key_id, access_expires_at, refresh_expiry_hint, rotated_at | **separate schema `secrets`**; readable only by role `connector_rw` | Deleted on disconnect (all options) after a revocation attempt |
| `sources` | id, user_id, connected_account_id?, source_type {upload, gcal_calendar, gdrive_file, gmail_label, gtasks_list, github_repo, jira_project, contacts, extension_device}, provider_container_id, display_name, connection_status, retained_data_policy, retrieval_blocked_reason, collection_started_at, collection_stopped_at, default_authority, default_reliability, default_sensitivity | unique(user_id, source_type, provider_container_id) | **Implements V1.1-01** |
| `source_permissions` | source_id, purpose {chat, proactive, planning, actions, research_export}, allowed bool, updated_at | PK(source_id, purpose) | Backend-enforced toggles |
| `privacy_rules` | id, user_id, device_id?, scope {site, page}, pattern_normalized, level privacy_level, origin {user, sensitive_default}, rule_version | unique(user_id, scope, pattern_normalized) | Mirror of extension rules (§15); the extension remains the enforcement point |
| `sync_cursors` | source_id PK, cursor_type {calendar_sync_token, gmail_history_id, drive_page_token, tasks_updated_min, people_sync_token, github_since, jira_updated}, value, obtained_at, full_sync_required bool | — | 410/404/EXPIRED → `full_sync_required` |
| `sync_jobs` | id, user_id, source_id, kind {initial, incremental, reconcile, webhook, manual}, status {queued, running, succeeded, partial, failed, dead}, items_seen/changed/deleted, cursor_before, cursor_after, started_at, finished_at, error_code | idx(source_id, started_at desc) | 90-day retention |
| `sync_failures` | id, sync_job_id, provider_item_id, error_class {retryable, non_retryable, auth, rate_limited, malformed}, attempts, next_retry_at, dead_lettered_at, resolution | idx(dead_lettered_at) | Manual review queue |
| `webhook_channels` | id, user_id, source_id, provider, channel_id, resource_id, token_hash, expires_at, status {active, renewing, stopped} | idx(expires_at) | Renewal scheduler (§14.2) |
| `webhook_receipts` | provider, delivery_id, received_at, channel_id, verified bool, enqueued_job_id | PK(provider, delivery_id) | 14-day retention |

### 11.5 Source items, artifacts, documents, chunks

| Table | Key fields | Indexes / constraints | Deletion |
|---|---|---|---|
| `source_items` | id, user_id, source_id, provider_item_id, item_kind {file, email_message, calendar_event, task, issue, pull_request, commit, contact, browser_visit, upload}, provider_version (etag/revision), content_hash, provider_modified_at, first_seen_at, last_seen_at, status {active, deleted_at_provider, excluded, deleted}, privacy_level, sensitivity, origin_fingerprint, data_class | unique(source_id, provider_item_id); idx(user_id, content_hash) | Cascade to versions, chunks, evidence and derived data; tombstone on content_hash + provider_item_id |
| `artifacts` | id, user_id, source_item_id, object_key, mime, size_bytes, sha256, created_at | unique(user_id, sha256) (duplicate detection) | Object deleted; key recorded in `deletion_tasks` |
| `document_versions` | id, user_id, source_item_id, version_no, artifact_id?, provider_revision_id?, content_hash, parse_status {queued, parsing, parsed, partial, failed, too_large}, page_count, ocr_used, ocr_mean_conf, language, searchable bool, created_at | unique(source_item_id, version_no) | Older versions kept (history) unless the item is deleted |
| `chunks` | id (UUIDv5), user_id, document_version_id, ordinal, text, char_start, char_end, page, heading_path, token_count, text_hash, language, ocr_confidence, tsv (generated) | GIN(tsv); idx(document_version_id, ordinal) | Deleted with the version |
| `embedding_refs` | id, user_id, owner_type {chunk, fact_version, entity, observation, memory_item}, owner_id, collection, embedding_model_version, projected_version, status {pending, projected, removed, failed} | unique(owner_type, owner_id, embedding_model_version) | Removal job |

### 11.6 Evidence, extraction, facts and memory

| Table | Key fields | Indexes / constraints | Versioning | Deletion |
|---|---|---|---|---|
| `evidence` | id, user_id, source_item_id, document_version_id?, chunk_id?, span_start, span_end, excerpt_hash, evidence_time, observed_at, source_authority, source_reliability (0–1), origin_fingerprint, sensitivity, data_class | idx(source_item_id); idx(origin_fingerprint) | Immutable | Deleted with the source item; a tombstone prevents re-ingestion |
| `extraction_runs` | id, user_id, document_version_id, task {entities, claims, commitments, goals, preferences}, model_key, prompt_version, config_version, status, tokens_in/out, latency_ms, error_code | idx(document_version_id) | Immutable | 1-year retention (evaluation provenance) |
| `extraction_proposals` | id, user_id, extraction_run_id, kind {entity_mention, claim, relation, commitment, goal, preference}, payload jsonb, evidence_id, span, status {pending, accepted, rejected, merged, superseded}, decided_by {rule, identity_service, world_state, user} | idx(status) | Immutable payload | With evidence |
| `facts` | id, user_id, subject_entity_id, predicate (controlled vocabulary §11.14), qualifier_key, claim_key (hash), group_status {resolved, disputed, unresolved}, current_version_id?, row_version | unique(user_id, claim_key) | row_version | Deleted when all versions are deleted |
| `fact_versions` | id, user_id, fact_id, value jsonb, value_display, info_type, valid_from, valid_until, evidence_time, claim_status, claim_stability, verification, retention_tier, source_authority, source_reliability, confidence, confidence_components jsonb, independent_support_count, supersedes_version_id, superseded_by_version_id, selection_reason_code, selection_reason_detail, stale_after, sensitivity, extraction_run_id?, created_by {system, user}, created_at | idx(fact_id, created_at); partial idx where claim_status='current' | **Append-only** (status columns are the only mutable fields; every change is audited) | `deleted` status + content nulling + tombstone; row kept until cascade verification completes, then hard-deleted |
| `fact_version_evidence` | fact_version_id, evidence_id, role {supports, contradicts, context} | PK(both) | — | Cascade |
| `memory_items` | id, user_id, kind {fact, preference, observation, interest, commitment, document_summary}, ref_table, ref_id, title, retention_tier, saved bool, pinned bool, last_used_at, expires_at? | idx(user_id, kind); idx(expires_at) | row_version | The user-facing "what the AI knows" registry; deleting it deletes the referent through the cascade |
| `commitments` | id, user_id, description, owner_entity_id, counterparty_entity_id?, due_at?, due_precision {date, datetime, none}, status {open, done, cancelled, uncertain}, fact_id?, evidence ids via link | idx(user_id, status, due_at) | row_version | Cascade |
| `suppression_rules` | id, user_id, kind {observation, fact_claim_key, topic, need_type, url_hash}, key, created_at, lifted_at | unique(user_id, kind, key) | — | User-managed |

### 11.7 Entities, identity and relationships

| Table | Key fields | Indexes / constraints | Notes |
|---|---|---|---|
| `entities` | id (canonical_entity_id), user_id, entity_type {Person, Organization, Project, Goal, Course, Topic, Skill, Resource, Event, Document}, display_name, is_self bool, status {active, merged, deleted}, sensitivity, row_version | idx(user_id, entity_type); unique(user_id) where is_self | Types from spec §7.2; Goal/Event/Document entities mirror canonical rows |
| `entity_aliases` | id, entity_id, alias_type {name, email, handle, github_login, jira_account}, value_normalized, value_hash, source_type, evidence_id, verified bool, is_role_account bool | idx(user_id, alias_type, value_hash) | Role accounts (info@, team@) flagged, never used for auto-merge |
| `identity_candidates` | id, user_id, mention_proposal_id, candidate_entity_id?, source_type, features jsonb, score, policy_version, status identity_resolution_status, decided_at, decided_by | idx(status) | Review queue for `needs_review` |
| `identity_decisions` | id, user_id, decision {merge, unmerge, keep_separate, create}, entity_ids uuid[], candidate_id?, reason_code, actor {system, user}, created_at | — | Append-only, so unmerge is possible |
| `entity_redirects` | from_entity_id PK, to_entity_id, decision_id | — | Reads follow redirects; unmerge deletes the redirect and restores aliases |
| `relationships` | id, user_id, subject_entity_id, predicate, object_entity_id, owner_entity_id, rel_status {current, former, possible}, valid_from, valid_until, claim_status, confidence, selection_reason_code, supersedes_id, created_at | idx(subject, predicate); idx(object) | Append-only versions; "Ali's supervisor" is owned by Ali, not the user (ext §13.1) |
| `relationship_evidence` | relationship_id, evidence_id, role | PK | — |

### 11.8 Behaviour

`activity_events`, `behaviour_features`, `feature_support`, `behaviour_observations` and `observation_support` are defined in §8.2–§8.4.

- **Retention (PROVISIONAL, D-09):** activity events 180 days (browser raw activity 30 days per ext §18); features 90 days; observations until expired + 30 days, or until deleted.

### 11.9 Goals, planning, time

| Table | Key fields | Notes |
|---|---|---|
| `goals` | id, user_id, title, description, goal_type {one_off, recurring}, status {draft, active, paused, completed, changed, abandoned}, target_date, completion_condition, completion_condition_confirmed bool, project_entity_id?, priority {low, normal, high}, origin {user, onboarding, extraction_confirmed}, row_version | Status changes only by the user or confirmed provider state |
| `goal_events` | id, goal_id, event {created, status_changed, target_changed, condition_changed}, before, after, actor, evidence_id?, created_at | Append-only history |
| `milestones` | id, user_id, goal_id, order_index, title, due_at, estimate_hours, completion_condition, status {planned, in_progress, done, skipped, obsolete}, row_version | |
| `milestone_dependencies` | milestone_id, depends_on_milestone_id | DAG enforced in C36 |
| `tasks` | id, user_id, title, status {open, done, cancelled}, due_date, due_precision, milestone_id?, goal_id?, source_item_id? (Google Tasks link), provider_task_id?, row_version | Canonical tasks; provider-linked when synced |
| `checkpoints` | id, user_id, goal_id, milestone_id?, planned_for, reported_at, planned_progress, reported_progress, status {pending, met, partially_met, missed, not_applicable}, report_source {user, provider_verified}, evidence_id? | Secondary outcome (spec §13.7) |
| `plans` | id, user_id, goal_ids uuid[], status {proposed, accepted, partially_accepted, rejected, superseded, expired}, horizon_start/end, proposal jsonb, runner_up jsonb, evidence_ids uuid[], config_version, agent_run_id | |
| `work_sessions` | id, user_id, plan_id, milestone_id?, start_at, end_at, status {proposed, scheduled, done, missed, cancelled}, calendar_action_id?, reported_actual_minutes? | |
| `calendar_events` | id, user_id, source_item_id, calendar_source_id, title, start_at, end_at, all_day, tz, status {confirmed, tentative, cancelled}, organizer_entity_id?, attendee_entity_ids uuid[], event_kind {meeting, focus, deadline, class, other}, linked_project_entity_id?, recurring_master_id?, provider_etag, row_version | Descriptions go to chunks, not columns. Location minimized. |
| `deadlines` | id, user_id, subject_ref, due_at, due_precision, fact_version_id, status {open, met, missed, cancelled, superseded} | Derived from current fact versions (a projection within PostgreSQL) |
| `meeting_briefs` | id, user_id, calendar_event_id, status {generated, viewed, outdated}, brief jsonb (schema §16.3), evidence_ids, agent_run_id, config_version | `outdated` when supporting facts change |

### 11.10 Conversations and messages

| Table | Key fields | Retention |
|---|---|---|
| `chat_sessions` | id, user_id, title, created_at, archived_at | User-controlled; deleted with the account |
| `chat_messages` | id, session_id, user_id, role {user, assistant, system_notice}, content, agent_run_id?, condition, created_at | As sessions |
| `message_citations` | message_id, claim_index, evidence_id, fact_version_id? | Cascade |
| `email_threads` | id, user_id, source_id, provider_thread_id, subject_hash, participant_entity_ids uuid[], last_message_at | With the source |
| `email_messages` | id, user_id, thread_id, source_item_id, from_entity_id, to_entity_ids, sent_at, has_attachments | Body → document_versions/chunks; with the source |

### 11.11 Proactivity, notifications, feedback

| Table | Key fields |
|---|---|
| `need_predictions` | id, user_id, need_type, subject_refs jsonb, need_confidence, components jsonb, reason_codes text[], evidence_ids uuid[], status, detected_at, valid_until, config_version |
| `suggestion_candidates` | id, user_id, need_prediction_id, candidate_type, content jsonb (field → evidence_ids), rank, p_score, p_components jsonb, runner_up_of?, losing_factors jsonb, agent_run_id |
| `timing_decisions` | id, user_id, candidate_id, decision {deliver_now, schedule_at, bundle, in_app_only, suppress}, scheduled_for?, timing_confidence, components jsonb, reason_codes, decided_at |
| `suggestions` | id, user_id, candidate_id, status {pending, delivered, suppressed, cancelled, accepted, rejected, dismissed, snoozed, expired, acted, completed, not_completed}, suppression_reason?, delivery_level {silent, insight, normal, high, critical}, delivered_at, confidence_bundle jsonb (the 8 components, V1.1-13), evidence_ids, config_version |
| `snoozes` | id, user_id, suggestion_id, scope {item, topic, need_type}, until |
| `scheduled_notifications` | id (UUIDv5), user_id, suggestion_id, channel, scheduled_for, status {pending, sent, cancelled, failed}, cancel_reason |
| `notifications` | id, user_id, suggestion_id?, kind {suggestion, identity_review, sync_error, action_result, digest, system}, title, body_ref, created_at, read_at |
| `notification_deliveries` | id, notification_id, channel {in_app, email}, status {queued, sent, delivered, opened, acted, failed, cancelled, unknown}, provider_message_id, ts |
| `feedback_events` | §10.3 |
| `query_signatures` | id, user_id, centroid_ref (Chroma ID), example_count, created_at |
| `retrieval_feedback_weights` | user_id, signature_id, item_id, pos, neg, updated_at (rebuildable) |
| `trust_aggregates` | user_id, explanation_type, week, yes, partial, no (rebuildable) |
| `suggestion_stats` | user_id, need_type, candidate_type, shown, accepted, rejected, dismissed, snoozed, ignored (rebuildable) |

### 11.12 Actions

| Table | Key fields |
|---|---|
| `action_requests` | id, user_id, action_type {calendar.create_event, calendar.update_event_time, calendar.cancel_event, tasks.create, tasks.update, tasks.complete, internal.reminder}, risk_class {R0–R5}, target_ref, payload jsonb, payload_hash, origin {user_request, suggestion, plan}, suggestion_id?, plan_id?, evidence_ids, status {draft, awaiting_confirmation, confirmed, executing, succeeded, failed, partially_failed, cancelled, expired, reverted}, preauthorization_id?, created_at, expires_at |
| `action_confirmations` | id, action_request_id, payload_hash, session_id, reauth_at?, confirmed_at, ip_hash |
| `action_executions` | id, action_request_id, attempt, idempotency_key, provider_request_meta, provider_object_id, response_code, verified_state jsonb, verified_at, error_class |
| `action_compensations` | id, action_request_id, compensation_type {delete_created, restore_previous_time, uncancel_not_supported, reopen_task, restore_task_fields}, inverse_payload, status {available, executed, not_available, failed}, executed_at |
| `preauthorizations` | id, user_id, connector, action_type, target_scope, context_ref, sensitivity_limit, frequency, time_window, count_limit, used_count, expires_at, revoked_at (all fields from spec §9.3) |

### 11.13 Operations, versioning, evaluation, audit, deletion

| Table | Key fields | Notes |
|---|---|---|
| `outbox_events` | seq bigserial, event_id uuid, user_id, aggregate_type, aggregate_id, aggregate_version, event_type, schema_version, payload jsonb (IDs and small metadata only), trace_id, created_at, published_at?, publish_attempts | idx on unpublished; retained 14 days after publishing |
| `processing_jobs` | id, user_id, job_type, idempotency_key, status {queued, running, succeeded, failed, dead}, attempts, last_error_code, created_at, finished_at | unique(job_type, idempotency_key) |
| `dead_letters` | id, job_id, payload_ref, error, created_at, resolved_at, resolution | Admin view |
| `projection_status` | canonical_id, store {chroma, neo4j}, projected_version, status {synced, pending, failed, removed}, updated_at, last_error | PK(canonical_id, store) |
| `reconciliation_runs` | id, user_id, store, checked, missing, stale, orphaned, repaired, started_at, finished_at | Drift metrics |
| `idempotency_keys` | user_id, key, route, request_hash, response_code, response_body_ref, created_at | 24 h retention |
| `agent_runs` | id, user_id, workflow, trigger, condition, config_version, status, termination_reason, steps, llm_calls, latency_ms, created_at | Trace IDs link to Langfuse |
| `decision_traces` | id, agent_run_id, stage, inputs_ref (IDs), outputs_ref (IDs), reason_codes | No raw sensitive text |
| `config_versions` | id (e.g. `cfg_2026w18a`), parent_id, content jsonb, content_hash, created_by, created_at, frozen bool, frozen_at | A frozen config is immutable |
| `prompt_versions` | id, task, version, template, hash, created_at, frozen bool | |
| `model_registry` | model_key, task, role {champion, fallback, candidate, retired}, provider, artifact, revision, tokenizer, quantization, engine, context_length, license, data_policy {synthetic_only, real_allowed}, hardware_profile, decoding jsonb, registered_at | Spec §11.2 fields |
| `dataset_versions` | id, dataset {rpwc, worlds_dev, worlds_val, worlds_test, extraction_gold, identity_gold, …}, version, partition {model_selection, development, validation, locked_test, pilot}, world_ids, content_hash, storage_uri, access_class {open, restricted, locked} | Locked-test access audited |
| `eval_runs` | id, dataset_version_id, condition, config_version, git_sha, model_keys, prompt_versions, started_at, finished_at, status, is_final bool, metrics jsonb | `is_final` only with a frozen config |
| `eval_case_results` | eval_run_id, case_id, output_ref, auto_scores jsonb, latency_ms, error | |
| `annotations` | id, case_id, eval_run_id?, annotator_id, rubric, scores jsonb, blinded bool, adjudication_of?, created_at | |
| `audit_log` | seq, user_id?, actor {user, system, admin, support}, action, target_type, target_id, details jsonb (IDs only), ip_hash, created_at, prev_hash, row_hash | Append-only; INSERT-only grant |
| `deletion_requests` | id, user_id, scope {item, source, period, all_data, account}, target, requested_at, status {pending, in_progress, completed, partially_failed}, verified_at, report jsonb | |
| `deletion_tasks` | id, request_id, store {postgres, chroma, neo4j, object, redis, langfuse, backups_note}, target_ids_ref, status, attempts, verified bool | |
| `tombstones` | id, user_id, kind {content_hash, provider_item, url_hash, claim_key, entity_alias}, key_hash, reason {user_delete, source_delete}, created_at, expires_at | Contains no content |
| `exports` | id, user_id, status, object_key, expires_at, created_at | Link expires in 24 h; object deleted after 72 h |

### 11.14 Controlled predicate vocabulary (initial; REQUIRES TEAM APPROVAL)

| Predicate class | Examples | Default stability | Default `stale_after` |
|---|---|---|---|
| Schedule | `has_deadline`, `event_time`, `due_date` | time_sensitive | Until the date passes, then `valid_until` closes |
| Role/relationship | `supervised_by`, `member_of`, `works_on` | stable (relationships use `rel_status`) | 180 days without reinforcement → shown "needs verification" |
| Contact/identity | `email_of`, `handle_of` | stable | 365 days |
| Status | `project_status`, `milestone_status` | time_sensitive | 30 days |
| Preference (explicit) | `prefers_format`, `prefers_notification_style` | stable | none (changes only by new evidence or correction) |
| Descriptive | `course_code`, `project_title`, `topic_of` | stable | none |

### 11.15 Derived stores

**Chroma (APPROVED as the semantic index; design PROPOSED):**

- **One collection per user and content kind and embedding version**, e.g. `u_{userid}_chunks_bge-base-v1`, `u_{userid}_facts_…`, `u_{userid}_entities_…`, `u_{userid}_sigs_…`.
  - Strong isolation for 5–10 real users plus synthetic worlds.
  - Deletion of an account = drop its collections.
  - Re-embedding = build a new versioned collection, then switch the pointer in `config_versions`.
- **Metadata on every vector:** `canonical_id`, `user_id`, `source_type`, `source_id`, `content_hash`, `embedding_model_version`, `sensitivity`, `evidence_time`, `claim_status` (facts), `projected_version`.
- **Filtering:** metadata is used for pre-filtering only. **Eligibility is always decided by PostgreSQL revalidation.**

**Neo4j (APPROVED capability-triggered; enabled at MVP 2 by flag `capability.graph`):**

- **Labels:** `Person`, `Organization`, `Project`, `Goal`, `Milestone`, `Task`, `Event`, `Document`, `Topic`, `Skill`, `Commitment`, `Observation`, `Suggestion`. Every node has `canonical_id` (unique constraint), `user_id` (indexed), `row_version` and `status`.
- **Relationships:** `WORKS_ON`, `MEMBER_OF`, `SUPERVISES`, `ATTENDS`, `ORGANIZES`, `HAS_GOAL`, `HAS_MILESTONE`, `DEPENDS_ON`, `HAS_TASK`, `HAS_DEADLINE`, `MENTIONS`, `ABOUT_TOPIC`, `EVIDENCED_BY` (to Document), `OWES` (Commitment), `SUGGESTED_FOR`, `SUPERSEDES`.
  - Properties: `canonical_id` (relationship row ID), `valid_from`, `valid_until`, `rel_status`, `claim_status`, `confidence`, `evidence_ids` (≤ 20; the full set lives in PostgreSQL).
- **Temporal rule:** superseded edges are kept with `claim_status = 'superseded'` so history queries work; default traversals filter on `claim_status = 'current'`.
- **Isolation:** Community Edition has one user database, so isolation is enforced by (a) a repository layer that injects `$user_id` into every Cypher query (with CI lint for raw Cypher), and (b) PostgreSQL revalidation of every returned ID.

**Redis:**

| Key | Contents | TTL |
|---|---|---|
| `sess:{id}` | session cache | 15 min |
| `rl:{user}:{bucket}` | token bucket | — |
| `prl:{provider}:{account}` | provider rate limit | — |
| `lock:{name}` | locks (Redlock not needed; single node) | ≤ 60 s |
| `chat:{session}` | recent-turn context | 24 h |
| — | Celery queues | — |

Nothing in Redis is authoritative.

**Object storage:** `u/{user_id}/artifacts/{artifact_id}`, `u/{user_id}/exports/{export_id}.zip`, `eval/{dataset}/{version}/…` (synthetic only), `backups/…` (a separate bucket with its own credentials).

### 11.16 Outbox, projection, reconciliation and backfill

1. **Write:** the service mutates canonical rows and inserts `outbox_events` in the same transaction. `aggregate_version` = the new `row_version`.
2. **Relay:** `LISTEN outbox_new` plus a 1 s poll. It selects unpublished rows `FOR UPDATE SKIP LOCKED LIMIT 100`, enqueues a Celery task per (event, consumer), and sets `published_at`. At-least-once delivery.
3. **Consumers are idempotent.**
   - Projectors compare `aggregate_version` with `projection_status.projected_version` and skip stale or duplicate events.
   - Deletions are applied regardless of version.
   - Each consumer keeps a `consumer_offsets(consumer, event_id)` processed set for 14 days.
4. **Ordering:** per-aggregate ordering is not required because of version checks. A projector that sees a newer version than PostgreSQL shows (a race) re-reads PostgreSQL.
5. **Reconciliation (nightly per user, C15):**
   - Compare `projection_status` against the real contents of Chroma (IDs + `projected_version` metadata) and Neo4j (canonical_id, row_version).
   - Classify missing / stale / orphaned; enqueue repairs.
   - Orphans are deleted (a vector or node with no canonical row).
   - Record `reconciliation_runs`. Alert if drift > 0.5% or any orphan belongs to deleted data.
6. **Backfill:**
   - `autonoetic-admin backfill --store neo4j --user all` pages through canonical rows in ID order and enqueues projection jobs with low priority. It is resumable through a checkpoint in `processing_jobs`.
   - Used when the graph capability is enabled (MVP 2), for the extension's earlier evidence (V1.1-07) and for re-embedding.

---

## 12. Memory, Conflict and Identity Policies

All policies below are **PROPOSED** (V1.1-03 to V1.1-06 plus amendments R-V03 to R-V08). Numbers are PROVISIONAL.

### 12.1 Four independent dimensions

| Dimension | Answers | Field(s) | Who changes it |
|---|---|---|---|
| Lifecycle / retention tier | How strongly and how long to retain it? | `retention_tier`, `expires_at` | C13 lifecycle rules; user Save/Delete |
| Factual claim status | What is the factual state of this version? | `claim_status` | C13 conflict resolution; user correction |
| Stability / time sensitivity | How does time affect reliability? | `claim_stability`, `stale_after`, `valid_until` | Set at creation from the predicate class |
| Verification | Who vouches for it? | `verification` | Source verification rules; user confirm |
| **Retrieval eligibility** | May it influence an output now? | **computed** by `retrieval_eligibility()` | Nobody writes it; it is derived |

**Invariants (CHECK constraints or triggers):**

- `claim_status = 'deleted'` ⇒ content nulled, excluded everywhere, regardless of tier.
- `claim_stability = 'behavioural'` ⇒ the row belongs to observations/interests, never to `facts` for stable predicates.
- `verification = 'user_confirmed'` ⇒ not demotable by passive evidence.
- At most one `current` version per fact (partial unique index); zero is allowed when the group is `disputed` (R-V06).

### 12.2 Decay and staleness

- **Stable facts:** confidence does not change with time alone. Only new evidence, correction, contradiction, deletion or an explicit `valid_until` changes them.
- **Time-sensitive facts:**
  - When `now > stale_after`, the fact stays `current` but carries `freshness_state = stale` (computed).
  - Retrieval returns it with a "may be out of date" label.
  - Proactive gate `FRESH` blocks notifications that depend on it.
  - A verification prompt may be queued (budgeted).
  - When `valid_until` passes, the fact answers historical questions only.
- **Behavioural observations and browser interests:** §8.8 and the extension lifecycle.
- **Relationships:** `former` status on explicit evidence ("my former supervisor"); `possible` stays possible until confirmed. No automatic decay; "needs verification" after the class's `stale_after`.

### 12.3 Global conflict hierarchy and algorithm

**Ordered authority levels** (V1.1-04 PROPOSED, with R-V04 and R-V05):

1. `user_correction`
2. `authoritative_issuer` / `system_of_record` (e.g. a syllabus from the instructor for course deadlines; the calendar organizer's event for meeting time)
3. `direct_participant` evidence with high reliability (direct statement by a party to the commitment)
4. **Newer** evidence from an equally reliable source — only for `time_sensitive` claims
5. Repeated **independent** corroboration (distinct `origin_fingerprint`)
6. Older evidence
7. `derived_inference` / uncertain

**Authority map (initial, REQUIRES TEAM APPROVAL):**

| Predicate class | Authoritative issuer / system of record |
|---|---|
| Course deadlines | Syllabus/course documents (uploaded or Drive) |
| Meeting time | Calendar event (organizer copy) |
| Task status | Google Tasks for provider-linked tasks |
| Code status | GitHub |
| Personal preferences | The user only |

**Algorithm (deterministic, C13).** For a new claim proposal P with key K:

```text
1. Load current version Vc (if any) and open versions for K.
2. If P.value equals Vc.value → attach evidence to Vc; recompute independent_support_count; done (REINFORCED).
3. Compute rank(P) and rank(Vc) using (authority level, reliability, directness, verification).
4. If Vc.verification = user_confirmed:
     if P is newer than the confirmation AND rank(P) ≤ 2 → P = pending_verification, group = disputed,
        queue clarification (CORRECTION_CHALLENGED_BY_AUTHORITY)
     else if the claim is material → store P as contradicting evidence (claim_status = disputed on P only),
        Vc stays current, surface for user review (BELOW_USER_CONFIRMED)
     else → store P as contradicting evidence on Vc without review (BELOW_USER_CONFIRMED_MINOR)
5. Else if rank(P) better than rank(Vc) → P current, Vc superseded (HIGHER_AUTHORITY).
6. Else if equal rank:
     if stability = time_sensitive and P.evidence_time > Vc.evidence_time → P current (NEWER_EQUAL_AUTHORITY)
     elif stability = stable and values conflict → group disputed, both kept, no current if material
        (UNRESOLVED_CONFLICT) else keep Vc with P disputed (MINOR_CONFLICT)
7. Else (P lower rank) → P recorded as disputed/contradicting evidence on Vc (LOWER_AUTHORITY);
     corroboration: if P gains ≥ 2 independent supports exceeding Vc's → escalate to review.
8. Write selection_reason_code + detail; emit outbox events; re-evaluate dependents.
```

"Material" means the claim is referenced by an active goal, deadline, commitment or scheduled suggestion.

### 12.4 Retrieval eligibility (R-V08)

```sql
-- conceptual definition; implemented as a SQL function returning (eligible bool, reason text)
retrieval_eligibility(record, as_of, purpose, include_history) :=
  record.user_id = current_user_id
  AND record.claim_status <> 'deleted'
  AND (record.claim_status = 'current'
       OR (include_history AND record.claim_status IN ('superseded','disputed')))
  AND source.retained_data_policy = 'usable'
  AND source.retrieval_blocked_reason = 'none'
  AND source_permission(source, purpose) = allowed
  AND NOT consent_withdrawn(purpose)
  AND (record.valid_until IS NULL OR record.valid_until > as_of OR include_history)
  AND record.sensitivity <= purpose_max_sensitivity(purpose)
  AND (record.retention_tier <> 'temporary' OR purpose IN ('chat','memory_view'))  -- PROVISIONAL
```

Every retriever, the proactive gates and the action preconditions call this function. Unit tests cover each clause.

### 12.5 Identity resolution (V1.1-05 PROPOSED; backend-owned)

**Pipeline:**

1. **Mention intake:** from extraction proposals (name, email, handle, context), connector records (calendar attendees, email headers, GitHub logins, contacts) and extension observations (raw name/email + context only).
2. **Blocking:** candidates share a normalized email, a normalized-name key (lowercase, diacritics stripped, token-sorted), an alias, or a GitHub login.
3. **Features:**
   - `email_exact`
   - `email_domain_match`
   - `name_jw` (Jaro-Winkler)
   - `token_overlap`
   - `context_overlap` (shared project, thread, meeting or organization within 60 days)
   - `role_account` flag
   - `source_type`
   - `conflicting_attribute` (different verified emails, different organizations)
4. **Score** (baseline weighted logistic, weights hand-set and documented; learned calibration later):

   ```text
   score = σ(3.0·email_exact + 1.5·name_jw≥0.92 + 1.0·context_overlap + 0.5·domain_match
             − 2.5·conflicting_attribute − 3.0·role_account − 1.0)
   ```

5. **Policy per source type** (all PROVISIONAL, calibrated on `identity_gold` validation data, frozen at W27):

| Source | Auto-merge | Ask user | Keep separate | Special rules |
|---|---|---|---|---|
| Browser (ext §13) | Verified same email (non-role); or score > 0.90 **and** same context | 0.50–0.90 | < 0.50 | Never auto-merge uncertain people |
| Gmail / Calendar headers | Exact email (non-role) | Name-only match with context, 0.60–0.90 | < 0.60 | Display name alone never merges |
| Contacts | Contact record links aliases authoritatively (user-maintained) | — | — | Treated as `user_explicit` alias evidence |
| GitHub / Jira | Login already linked to a verified email alias | Login ↔ name similarity with context | otherwise | — |
| LLM extraction from documents | Never auto-merge on name alone; exact email only | ≥ 0.70 with context | < 0.70 | "I"/"me"/the user's name → `is_self` entity (MVP 2 legacy requirement) |

6. **Review UX:** the "Same person / Different people / Not sure" control (ext §19). "Not sure" sets `separate` with a 30-day re-ask suppression. Review items count toward the insight budget.
7. **Unmerge:** reverses `entity_redirects`, restores alias ownership and re-projects affected facts and relationships (via outbox). An automated test covers the merge → unmerge → graph equality round-trip.
8. **Evaluation:** pairwise precision/recall/F1 and cluster B-cubed on `identity_gold`. **False-merge rate is the primary safety metric** (target ≤ 2%, PROVISIONAL).

### 12.6 Forgetting behaviours and their tests (`CONTEXT.md` §11)

| Behaviour | Mechanism | Test |
|---|---|---|
| Expired temporary information not retrieved | `expires_at` job sets `claim_status`/tier; eligibility excludes it | Replay timeline past expiry; query → absent |
| Demoted information has reduced influence | Tier affects ranking weight (possible_interest × 0.5, PROVISIONAL) | Rank comparison before/after demotion |
| Deleted evidence cannot reappear | Cascade + tombstone + reconciliation | Delete, then re-sync the same provider item, re-upload the same file and query the vector/graph directly → absent |
| Superseded facts don't answer current questions | Eligibility + false-premise check in C17 | Current-state questions on supersession pairs; false-premise questions → correction |
| Long-term facts persist | No mechanical decay for stable facts | 90-day simulated gap → still answered |

---

## 13. API and Event Contracts

### 13.1 Conventions

| Topic | Rule |
|---|---|
| Versioning | URL major version (`/api/v1`, `/ext/v1`). Additive changes are minor (documented in `CHANGELOG-API.md`); breaking changes need a new major version with both served for ≥ 4 weeks. The extension contract is versioned separately (`ext-contract` semver) per V1.1-08. |
| Schema source | Pydantic models in `packages/contracts-py` → OpenAPI 3.1 + JSON Schema export → `packages/contracts-ts` (generated types) → `packages/api-client`. CI fails if generated artifacts drift. |
| Errors | RFC 9457 `application/problem+json` with `type`, `title`, `status`, `code` (stable machine code), `retryable` (bool), `retry_after_s`. |
| Idempotency | `Idempotency-Key` required on POSTs that create or mutate (uploads, feedback, actions, deletions, extension batches). |
| Concurrency | `ETag` / `If-Match` on mutable resources (facts correction, goals, plans). A mismatch returns 412. |
| Pagination | Cursor based (`?cursor=&limit=`, max 100). |
| Streaming | SSE (`text/event-stream`) for chat and job status. |
| Authorization | Every resource ID lookup is scoped by the session user; foreign IDs return 404, never 403, to avoid existence leaks. |

### 13.2 Endpoint catalogue (web, `/api/v1`)

| Area | Method and path | Purpose | MVP |
|---|---|---|---|
| Auth | `POST /auth/register`, `POST /auth/login`, `POST /auth/logout`, `GET /auth/google/start`, `GET /auth/google/callback`, `POST /auth/reauth` | Accounts and sessions | 1 |
| Me | `GET /me`, `PATCH /me/profile`, `PUT /me/notification-settings` | Profile, timezone, modes, quiet hours | 1 |
| Consent | `GET /consents`, `POST /consents/{type}` (grant), `DELETE /consents/{type}` (withdraw) | Versioned consents | 1 |
| Onboarding | `GET /onboarding/state`, `POST /onboarding/interview/answers`, `POST /onboarding/demo-mode` | Guided typed interview (5–10 questions); demo data | 1 (demo), 3 (interview) |
| Connections | `GET /connections`, `POST /connections/{provider}/start`, `GET /connections/{provider}/callback`, `POST /connections/{id}/disconnect` `{choice: stop_collection \| stop_and_exclude \| stop_and_delete}`, `POST /connections/{id}/reauthorize` | OAuth lifecycle, three disconnect options | 1 |
| Sources | `GET /sources`, `GET /connections/{id}/selectable-sources`, `POST /sources` (select), `PATCH /sources/{id}/permissions`, `POST /sources/{id}/sync`, `GET /sources/{id}/status` | Selection, per-purpose toggles, manual refresh, sync status | 1 |
| Uploads | `POST /uploads` (multipart, ≤ 100 files), `GET /documents`, `GET /documents/{id}`, `POST /documents/{id}/replace`, `DELETE /documents/{id}`, `PATCH /documents/{id}/tags` | Ingestion, status, versions | 1 |
| Chat | `POST /chat/sessions`, `GET /chat/sessions`, `PATCH/DELETE /chat/sessions/{id}`, `POST /chat/sessions/{id}/messages` (SSE), `POST /chat/messages/{id}/regenerate` | Grounded chat | 1 |
| Evidence | `GET /evidence/{id}` (excerpt + source link), `GET /answers/{id}/explanation` | Citation inspection, Why/Why-not | 1 / 2 |
| Memory | `GET /memory?kind=&source=&from=&to=`, `GET /facts/{id}` (with versions), `POST /facts/{id}/corrections`, `POST /memory/{id}/confirm`, `DELETE /memory/{id}` | "What the AI knows" | 1 |
| Observations | `GET /observations`, `POST /observations/{id}/correct`, `DELETE /observations/{id}`, `POST /suppressions`, `DELETE /suppressions/{id}` | Behaviour transparency | 3 |
| Identity | `GET /identity/reviews`, `POST /identity/reviews/{id}` `{decision: same \| different \| not_sure}`, `POST /entities/{id}/unmerge` | Review queue | 2 |
| Goals | `GET/POST /goals`, `PATCH /goals/{id}`, `POST /goals/{id}/status`, `GET/POST /goals/{id}/milestones`, `POST /checkpoints/{id}/report` | Planning data | 3 |
| Plans | `POST /plans/propose` `{goal_ids, horizon}`, `GET /plans/{id}`, `POST /plans/{id}/decision` `{accept \| reject \| partial, session_ids}` | Planning Agent | 3 |
| Briefs | `POST /briefs` `{calendar_event_id}` ("Prepare me"), `GET /briefs/{id}` | Primary workflow | 2 |
| Insights | `GET /insights` (feed), `GET /suggestions/history`, `POST /suggestions/request` ("suggest now") | Proactivity | 1 |
| Feedback | `POST /feedback` (typed, §10.3) | All feedback | 1 |
| Actions | `POST /actions` (draft), `GET /actions/{id}` (preview + payload_hash), `POST /actions/{id}/confirm` `{payload_hash}`, `POST /actions/{id}/cancel`, `POST /actions/{id}/undo`, `GET /actions?status=`, `POST /actions/stop-all`, `GET/POST/DELETE /preauthorizations` | Bounded actions | 4 |
| Notifications | `GET /notifications`, `POST /notifications/{id}/read` | In-app | 1 |
| Privacy | `POST /exports` (reauth), `GET /exports/{id}`, `POST /deletions` `{scope, target}` (reauth for `all_data`/`account`), `GET /deletions/{id}` | Export and delete | 1 (delete) / 4 (export) |
| Audit | `GET /audit` (user-visible subset) | Transparency | 4 |
| Admin/eval (role-gated) | `POST /eval/runs`, `GET /eval/runs/{id}`, `GET /eval/metrics`, `GET /ops/dead-letters`, `POST /ops/dead-letters/{id}/retry` | Internal evaluation view | 1+ |
| Health | `GET /healthz` (liveness), `GET /readyz` (dependencies) | Operations | 0 |

### 13.3 SSE event types (chat and status)

- `run.started {run_id, workflow}`
- `run.status {stage}` — stages: `retrieving`, `checking_evidence`, `generating`, `verifying`
- `answer.delta {text}`
- `answer.citation {claim_index, evidence_id}`
- `answer.completed {message_id, grounding: pass | partial}`
- `answer.abstained {reason_code, missing_slots}`
- `run.error {code, retryable}`
- `job.progress {document_id, stage, pct}`

### 13.4 Workflow identifiers

`cross_source_qa`, `meeting_prep`, `plan_sessions`, `goal_decompose`, `drift_checkin`, `daily_briefing`, `catch_up`, `contradiction_review`, `commitment_tracking`, `research_discovery`, `action_request`, `onboarding_interview`.

### 13.5 Internal event envelope (outbox → queue)

```json
{
  "event_id": "018f5c9e-…",
  "event_type": "fact.version_created",
  "schema_version": "1.0",
  "user_id": "…",
  "aggregate_type": "fact",
  "aggregate_id": "…",
  "aggregate_version": 7,
  "occurred_at": "2026-11-04T09:12:00Z",
  "trace_id": "…",
  "idempotency_key": "fact.version_created:…:7",
  "payload": { "fact_id": "…", "version_id": "…", "claim_status": "current", "supersedes_version_id": "…" }
}
```

Payloads carry IDs and small enums, never content text.

### 13.6 Event catalogue

| Event | Producer | Consumers |
|---|---|---|
| `source_item.changed` / `.deleted` | C05/C08/C34 | C09 parse, C20 normalize, C29 (deleted) |
| `document_version.parsed` | C09 | C10 embed, C11 extract |
| `chunks.created` / `.removed` | C10/C29 | Chroma projector |
| `extraction.proposed` | C11 | C12 identity, C13 world-state |
| `entity.created` / `.merged` / `.unmerged` | C12 | Neo4j projector, Chroma entity projector, C13 (re-point) |
| `fact.version_created` / `.superseded` / `.disputed` / `.deleted` | C13 | projectors, C23 need detector, C26 cancellation, `meeting_briefs` outdating |
| `relationship.version_created` | C13 | Neo4j |
| `activity_event.created` | C20 | C21 features |
| `observation.changed` | C22 | Neo4j (optional), C24 timing cache |
| `goal.status_changed`, `milestone.changed`, `checkpoint.reported` | C36 | C23, C26 cancellation, Neo4j |
| `need.detected` | C23 | Orchestrator background run |
| `suggestion.delivered` / `.outcome` | C25/C28 | C21 (app events), stats |
| `feedback.accepted` | C28 | typed handlers |
| `action.succeeded` / `.failed` / `.reverted` | C27 | audit, suggestion outcome, source sync |
| `source.connection_changed` | C05 | C04 cache, C26 cancellation, C29 |
| `deletion.requested` / `.completed` | C29 | all projectors, verification |
| `config.frozen` | C32 | audit |

### 13.7 Error classification (shared by the API, connectors and the extension)

| Class | Examples | Client behaviour |
|---|---|---|
| `retryable` | 408, 429, 500, 502, 503, 504, provider `rateLimitExceeded`/`usageLimits` | Exponential backoff with full jitter: base 1 s, cap 64 s, ≤ 5 attempts; honour `Retry-After` |
| `auth` | 401, OAuth `invalid_grant` | Refresh once; then `reauth_required`; never retried as transient |
| `permission` | 403 (non-rate), item access revoked | Mark `permission_lost` (item or source); no retry |
| `not_found` | 404 item | Treat as provider deletion (connector) or stale ID (client) |
| `cursor_invalid` | Calendar 410, Gmail history 404, People `EXPIRED_SYNC_TOKEN` | Full resync of that source |
| `validation` | 400, 409 contract, 413, 422 | Non-retryable; dead letter with reason |
| `conflict` | 412 ETag mismatch | Re-read and re-present to the user |

---

## 14. Connector and Synchronization Architecture

The shared SDK is PROPOSED under V1.1-12. The connector requirements themselves are **APPROVED** (spec §6.1).

### 14.1 Connector SDK interface

```python
class Connector(Protocol):
    provider: Provider
    def required_scopes(self, capability: Literal["read", "write"]) -> list[str]: ...
    async def begin_authorization(self, ctx: AuthContext, capability) -> AuthRedirect: ...   # PKCE + state
    async def complete_authorization(self, ctx, code, state) -> ConnectedAccount: ...
    async def refresh(self, account) -> TokenSet: ...                     # rotation-safe (CAS update)
    async def revoke(self, account) -> RevocationResult: ...
    async def list_selectable_sources(self, account) -> list[SelectableSource]: ...
    async def initial_sync(self, source, budget: SyncBudget) -> SyncResult: ...
    async def incremental_sync(self, source, cursor: Cursor, budget) -> SyncResult: ...
    async def reconcile(self, source) -> ReconcileResult: ...             # periodic full compare
    async def ensure_push_channel(self, source) -> ChannelState | None: ...# create/renew
    def verify_webhook(self, request) -> WebhookVerification: ...          # sig/token/JWT
    def normalize(self, raw) -> list[SourceItemEnvelope]: ...              # provider → canonical envelope
    async def execute_write(self, action: ActionPayload, idem_key) -> ProviderWriteResult: ...  # write-capable only
    async def verify_write(self, action, result) -> VerifiedState: ...
    async def on_disconnect(self, source, choice: DisconnectChoice) -> None: ...
```

**`SourceItemEnvelope` fields:**

- `provider_item_id`, `item_kind`, `provider_version`, `provider_modified_at`;
- `content_ref` (bytes or text stream) **or** `structured` (dict);
- `participants` (raw identity observations), `deleted` (bool);
- `privacy_level`, `default_authority`, `origin_fingerprint`.

### 14.2 Shared lifecycle mechanics

| Concern | Mechanism |
|---|---|
| OAuth | Authorization code + PKCE; `state` bound to the session; incremental authorization (read first, write scopes only when the user enables actions — spec §6.1); scopes stored as granted. |
| Tokens | AES-256-GCM encrypted in `secrets.oauth_tokens`. The key comes from the secret manager (§24) and is rotatable via `key_id`. Refresh-token rotation (Jira) uses compare-and-swap so a stale token is never persisted. |
| Google Testing-mode expiry | `refresh_expiry_hint` = issued + 7 days (G1). A banner appears 24 h before; syncs pause with `reauth_required` on `invalid_grant`. |
| Channel renewal | `webhook_channels.expires_at` is scanned every 30 min. Renew at 80% of lifetime; Gmail daily (M2). Stop old channels after a successful renewal. |
| Rate limiting | Redis token bucket per (provider, account) at ≤ 50% of the documented per-user limit (PROVISIONAL); a global project bucket for Tasks (50k/day). |
| Retries | §13.7 classes; ≤ 5 attempts; per-item failures do not fail the whole job. |
| Dead letters | `sync_failures` with `error_class`; an ops view to retry or discard; the user sees "N items could not be processed". |
| Sync status (user-visible) | `connected / syncing / up_to_date(last_success_at) / delayed / reauth_required / error(code) / disconnected`, plus next scheduled sync and a manual refresh button. |
| Initial sync | Budgeted pages per job (resumable); a progress SSE; the document is not "searchable" until indexed (spec §16.2). |
| Reconciliation | Per connector, below; detects missed webhooks and provider deletions. |
| Disconnect | Three choices (V1.1-01 PROPOSED): **Stop Collection** (stop sync, revoke tokens, stop channels; data `usable`); **Stop and Exclude** (+ `retained_data_policy = excluded`); **Stop and Delete** (+ C29 cascade). A permission loss detected by the provider sets `permission_lost` (R-V01). |
| Audit | Connect, disconnect, scope change, reauth, every write and every dead letter → `audit_log`. |
| Metrics | Per connector: items/min, lag (now − provider_modified_at of the last item), error rate by class, quota use, channel health. |

### 14.3 Uploaded documents (Must, MVP 1)

- **Flow:** validate → hash → duplicate check → object store → `source_item` + `document_version` → parse → chunk → embed → extract (§6 C08–C11).
- **Update:** "Replace" creates version n+1. Older versions stay for history questions; `current` facts come from the newest version, via supersession rules.
- **Delete:** C29 cascade plus a content-hash tombstone, so re-uploading the same bytes asks "You deleted this before — upload again?" instead of silently re-ingesting.
- **Transcripts:** `.txt`, `.docx`, `.md`, `.pdf` transcripts are accepted as documents. `.vtt` is accepted as text (REQUIRES TEAM APPROVAL). They are labelled `document_kind = meeting_transcript`, with third-party protections (§21.7).
- **Tests:** duplicate, replace, malformed, oversize, scanned (OCR path), injection-laden document.

### 14.4 Google Calendar — read (Must, MVP 1)

| Item | Design |
|---|---|
| Scope | `https://www.googleapis.com/auth/calendar.readonly`. A single scope covers calendarList and events. Classified as sensitive; confirm in the Cloud Console consent-screen indicator (G4 unverified per scope). A narrower `calendar.events.readonly` + calendar-list scope may replace it after an implementation spike. |
| Selection | The user selects calendars from `calendarList.list`; each becomes a `sources` row. |
| Initial sync | `events.list` **without** `timeMin`/`timeMax` (these cannot be combined with `syncToken`, C1), `singleEvents=false`, paginated. The client keeps only events whose occurrences intersect [−180 d, +365 d] (PROVISIONAL, data minimization). Recurring masters are expanded locally with `dateutil.rrule`, including exception instances (`recurringEventId`). The last page's `nextSyncToken` is stored. |
| Incremental | `events.list?syncToken=…`. Changed events are upserted; `status = cancelled` → the canonical event is cancelled. 410 → clear the cursor and run a full sync (C1). |
| Push | `events.watch` to `/webhooks/google/calendar` (HTTPS, valid certificate — C2). Verify `X-Goog-Channel-Token` against `token_hash`. The notification has no body, so incremental sync is enqueued. Renewal is scheduled because channels do not auto-renew. |
| Fallback polling | Every 15 min for active users (dev environments without a public URL use polling only); hourly reconciliation compares event IDs and etags. |
| Source schema → canonical | `calendar_events`: title, start/end, tz, all_day, status, organizer/attendee identity observations (email, displayName, responseStatus), description → chunks (for brief evidence), hangout/meet links dropped. |
| Limits | 600 requests/min per user per project; 403/429 `usageLimits` → backoff `min(2^n + jitter, 64 s)` (C3). |
| Authority | `system_of_record` for event time; `informal` for description text. |
| Tests | Recorded fixtures: initial sync, incremental updates, cancelled recurring instance, 410 resync, duplicate notification, channel-expiry renewal, DST boundary recurrence, deleted calendar (404 → `permission_lost`). |

### 14.5 Google Calendar — write actions (Should, MVP 4)

| Item | Design |
|---|---|
| Scope | Incremental grant of `https://www.googleapis.com/auth/calendar.events`, requested only when the user enables calendar actions. |
| Initial inventory (D-13) | (1) Create an event on the user's own calendar **without attendees** (R2). (2) Change the time of an event the user organizes that has no other attendees (R2). (3) Cancel such an event (R2). Events with other attendees are **R3 and not in the initial inventory** (would notify third parties; spec §14.4) — REQUIRES TEAM APPROVAL to add. |
| Idempotency | Create uses a client-supplied event `id` derived from `action_request_id` (base32hex). A retry that gets a duplicate-ID conflict is treated as possible success, then verified with `events.get`. (Client-supplied IDs are documented behaviour of `events.insert`; confirm in the Week-18 spike.) |
| Verification | After write: `events.get` and compare time, title and calendar ID with the confirmed payload → `verified_state`. |
| Undo | Create → delete the created event. Time change → patch back to the stored `before` snapshot (if the event is unchanged since, by etag). Cancel → re-create from the snapshot (a new ID; flagged "restored copy"). |
| Failure | Timeout → verify before retrying. 412/etag mismatch → abort and re-preview. Never fall back to a different calendar or recipient (spec §9.5). |
| Tests | Mock provider: timeouts, duplicate-ID conflict, etag conflict, partial batch; staging: a real test calendar on a synthetic Google account. |

### 14.6 Google Tasks — read/write (proposed Should, D-07)

| Item | Design |
|---|---|
| Scopes | `tasks.readonly` (MVP 3); `tasks` when actions are enabled (MVP 4). Sensitivity class unverified (G4). |
| Sync | **No push API (T1)** → polling: every 10 min for users active in the last 24 h, hourly otherwise. `tasks.list?updatedMin=<cursor>&showCompleted=true&showDeleted=true&showHidden=true` per selected list (T2). Project-wide quota 50,000 queries/day (T4); with 10 users × 3 lists × 6/h × 24 ≈ 4,300/day, well within it. |
| Schema notes | `due` is **date-only; the time is discarded (T3)** → `due_precision = date`; never infer a due time. `assignmentInfo` is read-only. |
| Delete semantics | `deleted = true` → canonical task `cancelled` + provider-deletion propagation. |
| Writes (MVP 4) | Create, update title/notes/due, complete (`status = completed`), reopen. No client ID support → store the returned ID. On an ambiguous timeout, list with `updatedMin = request_time` and match (title, due, created window) before any retry. |
| Undo | Delete the created task; restore the previous fields; reopen a completed task. |
| Tests | Polling cursor, hidden/completed/deleted combinations, date-only due, ambiguous-timeout reconciliation. |

### 14.7 Google Drive / Docs (Must, MVP 2)

| Item | Design |
|---|---|
| Scope | **`drive.file` (non-sensitive, D2) + Google Picker.** The user explicitly picks files; access is per file. Folder-wide sync would require `drive.readonly` (restricted, G4) → **not planned**; OPEN D-21 if folder sync becomes necessary. |
| Initial | Picked files are fetched. Google Docs are exported as `text/markdown` (or docx) with a **10 MB export limit (D3)**; over-limit files are marked `too_large` with a visible reason. Binary PDF/DOCX are downloaded via `alt=media` (≤ 50 MB). |
| Incremental | `changes.getStartPageToken` then `changes.list` (only files the app can access); `changes.watch` with expiry ≤ 1 week, renewed (D1). |
| Versioning | New `document_version` when `md5Checksum` (binary) or export content hash changes. `revisions.list` is not relied on (it may omit older revisions for Docs, D4). |
| Delete/trash | `removed = true` or `trashed = true` → provider deletion propagation (derived data removed; no user tombstone, so a restored file re-ingests). 403/404 on fetch → `permission_lost` for the item. |
| Authority | By document type: syllabus/official → `authoritative_issuer` (the user can tag this at pick time); otherwise `direct_participant`. |
| Tests | Picker selection, export > 10 MB, doc edited (new version), trashed, unshared, change-token continuity, channel renewal. |

### 14.8 Meet / Teams artifacts (DEFERRED per spec §6.3)

These are not implemented. The verified constraints below explain why a future connector is costly (MT1, MT2):

- **Google Meet:**
  - transcripts and recordings live in the **organizer's Drive**;
  - API transcript entries are deleted **30 days** after the conference;
  - only certain Workspace editions support them;
  - downloading requires `drive.readonly`/`drive.meet.readonly` (**restricted**).
- **Microsoft Teams:**
  - `OnlineMeetingTranscript.Read.All` requires **admin consent even for delegated access**;
  - application access needs a tenant application access policy;
  - personal accounts are unsupported.

**Current path:** the user uploads the transcript as a document (§14.3).

**Future-connector preconditions:** participant notice, explicit storage options, no participant performance scoring (spec §6.3), and a separate approval.

### 14.9 Gmail (Must, MVP 2) — highest privacy risk

| Item | Design |
|---|---|
| Scope | `gmail.readonly` (**restricted**, G4/M-section). `gmail.metadata` is also restricted and lacks bodies, so it gives no verification benefit. Consequence: pilot under Testing mode (≤ 100 users, 7-day refresh expiry) or an Internal Workspace app (D-04). A security assessment is not planned. |
| Minimization | The user selects labels (recommended: a dedicated "Autonoetic" label plus optional existing labels). Only messages carrying a selected label are fetched, even though the scope technically allows more — enforced in the connector and tested. Attachments are off by default (toggle: PDF/DOCX/TXT ≤ 10 MB). |
| Initial | `messages.list?labelIds=…&q=newer_than:90d` (PROVISIONAL), cap 2,000 messages. `messages.get?format=full` → quoted-reply and signature stripping → body chunks; headers → identity observations. |
| Incremental | `history.list?startHistoryId=…&labelId=…&historyTypes=messageAdded,labelAdded,labelRemoved,messageDeleted`. 404 → full resync (M1). |
| Push | `users.watch` with a Cloud Pub/Sub topic (grant publish to `gmail-api-push@system.gserviceaccount.com`); renew **daily** (≤ 7 days required, M2). Pub/Sub push to `/webhooks/google/pubsub`, verifying the OIDC-signed JWT. Payload = {emailAddress, historyId} → enqueue incremental sync. Limit: 1 notification/s per user (extras dropped) → reconciliation poll every 30 min. |
| Quota | 6,000 units/min per user; `messages.get` = 20 units, `history.list` = 2 (M3) → throttle at ≤ 150 messages/min per user. |
| Delete/label semantics | `messageDeleted` → provider deletion propagation. Label removed from a selected label → item `excluded` immediately and deleted after 30 days unless re-labelled (PROVISIONAL). |
| Third parties | Participants become identity observations; no profiling of third parties; no summaries "about" a person beyond the user's workflow context (§21.7). |
| Injection | Email content is treated as the most hostile input class (§21.3). |
| Tests | History continuity, 404 resync, label add/remove, watch renewal, Pub/Sub JWT verification, quota throttling, injection emails, thread reconstruction. |

### 14.10 GitHub (Should, MVP 3 — D-08)

| Item | Design |
|---|---|
| App type | **GitHub App** (GH4): fine-grained permissions; the user selects repositories at install. Permissions: Metadata (read), Contents (read, for commit listing only), Issues (read), Pull requests (read). |
| User identity | A user-to-server token (expiring ~8 h, refreshable) identifies the user's login → `entity_alias(github_login)`. |
| Events | Webhooks: `push`, `pull_request`, `issues`, `release`, `installation_repositories`. Verify `X-Hub-Signature-256` (constant-time, GH1); ack < 10 s; dedupe on `X-GitHub-Delivery` (GH2). |
| Reliability | **No automatic redelivery** (GH2). Reconciliation every 6 h via REST (`since` cursor) plus the redelivery API for failed deliveries within 3 days. |
| Data | Issue/PR titles, bodies and state; commit messages and timestamps (no diffs or code by default); releases. Stored as `source_items` + chunks + activity events. |
| Limits | 5,000+ requests/h per installation; secondary limits respected (GH3). |
| Constraint | No productivity or failure inference from inactivity (spec §6.2). |
| Tests | Signature forgery, duplicate delivery, missed-delivery reconciliation, repo removed from the installation (→ `permission_lost`), rate-limit headers. |

### 14.11 Jira Cloud (Should, optional MVP 4 — D-08)

| Item | Design |
|---|---|
| Auth | OAuth 2.0 (3LO): `read:jira-work`, `read:jira-user`, `offline_access`. **Rotating refresh tokens**: each use invalidates the previous one; persist atomically (J1). |
| Sync | Polling via JQL `project in (…) AND updated >= cursor` every 15 min, plus dynamic webhooks (**≤ 5 per app per user per tenant, 30-day expiry, restricted JQL** — J2), renewed at day 25. |
| Limits | 429 + `Retry-After` (J3). |
| Tests | Rotation race, webhook expiry, JQL restriction. |

### 14.12 Google Contacts / People (Should, MVP 3 — enrichment only)

- **Scope:** `contacts.readonly` (sensitivity unverified).
- **Sync:** `people.connections.list` with `requestSyncToken`. Tokens **expire after 7 days (P1)** → daily incremental; `EXPIRED_SYNC_TOKEN` → full resync.
- **Fields used:** names, emails, organizations only. No phone numbers, addresses, birthdays or photos (minimization).
- **Role:** authoritative alias linking for identity (§12.5).

### 14.13 Browser extension events

Integrated through `/ext/v1` (§15). Not a connector adapter; it uses the same canonical path (source_item → evidence → projections).

### 14.14 Not built in the FYP unless re-approved

- Discord (Should in the spec but no approved workflow needs it — D-08)
- Slack and YouTube (Could)
- X/Twitter (Deferred)
- Meet/Teams connectors (Deferred)

### 14.15 Provider verification record (official documentation, checked 26 Sep 2026)

| ID | Verified fact | Design consequence |
|---|---|---|
| G1 | External + Testing: ≤ 100 test users; refresh tokens expire after 7 days unless only name/email/profile scopes; ≤ 100 refresh tokens per account per client | Weekly reconnect UX; D-04 |
| G2 | Restricted scopes need verification + annual security assessment when data is accessed via a third-party server; unverified apps show a warning and are capped at 100 users | No production Gmail; pilot within limits |
| G3 | Internal apps (same Workspace org) are exempt from verification | Pursue a university Workspace (D-04b) |
| G4 | gmail.readonly and gmail.metadata restricted; drive.file non-sensitive; drive.readonly/drive.metadata.readonly restricted; calendar/tasks/contacts per-scope sensitivity not stated on the scope pages | drive.file + Picker; confirm the others in the console |
| C1 | syncToken incremental; 410 → full sync; timeMin/timeMax/q/updatedMin etc. cannot be combined with syncToken | Unbounded full sync + local window filter |
| C2 | Push needs HTTPS with a valid certificate; no auto-renewal; no body in notifications | Renewal scheduler; public TLS endpoint in staging |
| C3 | 600 requests/min per user; 403/429 usageLimits; backoff up to 32–64 s | Rate bucket and retry policy |
| M1 | history.list; history "typically at least one week"; 404 → full sync | Cursor handling |
| M2 | Pub/Sub; renew at least every 7 days (daily recommended); payload {emailAddress, historyId}; 1 notification/s per user | Daily renewal; reconciliation poll |
| M3 | 6,000 units/min per user; messages.get 20, history.list 2 | Throttle |
| D1–D4 | changes API; changes.watch ≤ 1 week; drive.file per-file; export ≤ 10 MB with text/markdown; revisions may be incomplete for Docs | As in §14.7 |
| T1–T4 | No Tasks push; updatedMin/showDeleted/showHidden; due is date-only; 50,000 queries/day | Polling; date precision |
| P1 | People syncToken expires after 7 days | Daily sync |
| MT1–MT2 | Meet artifacts in the organizer's Drive, entries deleted after 30 days, edition-dependent; Teams transcripts need admin consent | Deferral justified |
| GH1–GH4 | HMAC-SHA256 signature; no auto-redelivery (3-day window); 5,000/h+; GitHub App with repo selection | As in §14.10 |
| J1–J3 | Rotating refresh tokens; ≤ 5 dynamic webhooks per user per tenant, 30-day expiry; 429 + Retry-After | As in §14.11 |
| X1–X7 | MV2 disabled (MV3 only); service worker ends after 30 s idle; storage.local 10 MB; idle API default 60 s (no documented minimum); incognito off by default; launchWebAuthFlow with `https://<id>.chromiumapp.org/`; alarms minimum 30 s | §15 design |

Items that could not be verified from official pages: per-scope sensitivity for Calendar/Tasks/Contacts; the `chrome.idle` minimum interval; Jira's absolute refresh-token expiry. **Re-verify all rows at W20, before the pilot.**

---

## 15. Browser-Extension Integration

The extension's behaviour is governed by its approved specification and is **not redesigned here**. This section defines only the integration contract (ext §20), versioned as `ext-contract 1.0.0` (V1.1-08 PROPOSED).

### 15.1 Boundary invariants

1. The extension never connects to PostgreSQL, Chroma, Neo4j, Redis or object storage. It talks only to `/ext/v1`.
2. The extension never depends on graph availability. Backend acceptance of an event requires only the PostgreSQL write (V1.1-07).
3. Privacy is decided locally before transmission. The backend can only make a decision **more restrictive**, never less (ext §7).
4. The backend never trusts a client-supplied user or tenant identifier; the user is derived from the token.

### 15.2 Authentication and device registration

```mermaid
sequenceDiagram
  participant X as Extension (MV3 SW)
  participant A as Autonoetic /ext/v1/oauth
  participant W as Web session (user logged in)
  X->>A: chrome.identity.launchWebAuthFlow(authorize?client_id=ext&code_challenge=S256&state)
  A->>W: requires active web session (or login)
  W-->>A: user consents "Connect this browser" (shows what may be collected)
  A-->>X: redirect https://{ext-id}.chromiumapp.org/cb?code&state
  X->>A: POST /ext/v1/oauth/token {code, code_verifier, install_id, ext_version, contract_version}
  A-->>X: {access_token (15 min, aud=ext, sub, device_id), refresh_token (30 d, rotating), device_id}
  X->>A: POST /ext/v1/devices/register-check (connection test)
```

- The refresh token is stored in `chrome.storage.local` (ext §22: short-lived sessions, no long-lived secrets in the bundle).
- Rotation with family revocation on reuse.
- The web app can revoke devices (`devices.status = revoked`), which makes the next extension call return 403 `device_revoked`.
- MV3 service-worker termination after 30 s idle (X2) means all state (queue, tokens, rule cache) lives in `chrome.storage.local` or IndexedDB (10 MB, or unlimited with `unlimitedStorage` — X3).

### 15.3 Compatibility negotiation

`GET /ext/v1/compat?ext_version=&contract=1.0.0` returns:

```json
{"supported": true, "min_contract": "1.0.0", "max_contract": "1.2.0", "deprecation": null, "config_version": "cfg_…"}
```

- The backend supports the current and previous minor contract versions.
- If the extension's contract is unsupported, it stops transmitting (queued authorized events are kept per retention) and shows "update required".

### 15.4 Event schemas (JSON Schema in `packages/contracts`; fields per ext §20.1)

```json
{
  "$id": "ext-contract/1.0.0/metadata-event",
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

`content-event 1.0.0` adds:

- `readable_text` (≤ 100 KB, PROVISIONAL);
- `extraction_method`;
- `language`;
- `content_version_id` (required).

It is accepted only when `privacy_level = full` **and** the event references an accepted metadata event.

No password, form value, cookie, token or credential field exists in the schema. `additionalProperties: false` rejects unknown fields.

### 15.5 Endpoints (`/ext/v1`)

| Endpoint | Purpose | Result semantics |
|---|---|---|
| `POST /events:batch` (≤ 50 events) | Metadata events | Per-event `{event_id, status: accepted \| duplicate \| rejected, code, retryable}` |
| `POST /content` | One content event | 202 accepted / 409 `metadata_missing` / 422 `privacy_violation` |
| `GET /scoring-context` | Minimum goal/project/interest representations (ext §20) | Labels + keyword sets (v1); embeddings are optional later (ext §27 open item). Cached with ETag. |
| `POST /feedback` | Save / Ignore / Delete (exactly once by `event_id`) | Triggers lifecycle changes |
| `GET /config` / `PUT /privacy-rules` | Config and rule sync (§15.7) | `config_version`, `rule_version` |
| `GET /commands` | Pull commands: `pause_collection`, `purge_queue`, `update_rules`, `revoke`, `disconnect(choice)` | Acknowledge with `POST /commands/{id}/ack` |
| `POST /deletions` | Item / site / period / all | Returns a deletion request ID; status via `GET /deletions/{id}` |
| `GET /status` | Queue, processing, failure and last-success state without payloads (ext §20) | |

### 15.6 Backend processing of accepted events

- **Metadata event:**
  - `source_items(kind = browser_visit, provider_item_id = url_id)`;
  - `activity_events(browser.visit_session)`;
  - `evidence` (metadata only);
  - an outbox event.
- **Content event:**
  - `document_versions` (keyed by `content_version_id`, reused if unchanged — ext §9);
  - chunks → embeddings;
  - extraction of summary/topics/entities;
  - identity candidates (the backend decides — V1.1-05);
  - a `browser_interest` observation with the ext §12 lifecycle.
- Neo4j projection happens only when enabled; otherwise the jobs stay queued or are skipped for later backfill.

### 15.7 Configuration and rule synchronization

- **Authorship:** privacy rules can be created in the extension (primary) or in the web app. Each rule change increments `rule_version`.
- **Web-app edits:** create an `update_rules` command; the extension applies them and acknowledges.
- **Conflict rule:** the **more restrictive** rule wins until the user resolves it (ext §7.1).
- **Weights and bands:** importance weights and bands come from `config_version` (PROVISIONAL, ext §10), so they can be tuned and frozen centrally.

### 15.8 Retry classification (extension side)

| Response | Extension behaviour |
|---|---|
| 2xx per-event `accepted` / `duplicate` | Remove from the queue |
| per-event `rejected` + `retryable = false` | Drop, and record a local failure visible in the popup |
| 401 | Refresh the token once, then retry |
| 403 `device_revoked` / `consent_withdrawn` | Stop collection; purge the queue; show the state |
| 409 `contract_unsupported` | Stop sending; show "update required" |
| 413 / 422 | Split the batch or drop the offending event (non-retryable) |
| 429 / 5xx / network | Backoff with jitter (alarms minimum 30 s — X7), ≤ 5 attempts, then a visible failure; the queue expires per retention (ext §21) |

A stricter privacy rule applied while events are queued purges incompatible queued items before sync (ext §21).

### 15.9 Mock backend and contract tests (built W4–W6)

- **`tools/mock-ext-backend`:** a FastAPI app importing `packages/contracts-py`.
  - Deterministic responses; scripted scenarios.
  - Fault injection: 401, 403 revoked, 409, 429 with `Retry-After`, 500, latency.
  - A `/_inspect` endpoint listing received payloads, so extension tests assert "zero events while paused/private".
- **Contract tests:**
  - (a) Schemathesis against the real `/ext/v1` using the OpenAPI spec.
  - (b) Extension-side AJV validation of every outgoing payload against the same JSON Schemas.
  - (c) A shared fixture set `contracts/fixtures/ext/*.json` replayed against both the mock and the real backend in CI.

### 15.10 Integration acceptance (W22–W24)

All extension acceptance criteria (ext §24) plus:

1. Events accepted with Neo4j disabled.
2. Delete → backend cascade verified in PostgreSQL, Chroma, Neo4j and object storage.
3. Disconnect choices produce the V1.1-01 states.
4. Cross-user token misuse → 403.
5. Replaying the same batch produces no duplicate `source_items` or chunks.
6. A metadata-only event carrying `readable_text` → 422 + security audit event.

---

## 16. Primary Evaluated Workflow — Contextual Meeting / Project Preparation

The workflow is **APPROVED** (spec §4.1). The design details below are PROPOSED (V1.1-14).

### 16.1 Triggers

| Trigger | Condition (PROVISIONAL) | Path |
|---|---|---|
| Scheduled | Need `meeting_prep_due` (§9.2) evaluated hourly for events in the next 24 h | Background run → candidate → Timing Engine (default delivery T-2 h) |
| Manual | "Prepare me" on an event or project (`POST /briefs`) | Interactive run; immediate |
| Change | `fact.version_created` / new `document_version` / new email in a thread whose participants overlap the meeting, within 72 h before the event | Re-generate and mark the previous brief `outdated`; notify only if the gates pass |

### 16.2 Sources

| Tier | Sources | Role |
|---|---|---|
| Minimum viable | Calendar (event, attendees, description) + uploaded documents | A brief works with only these (contingency §33) |
| Recommended | + Drive (picked files), Gmail (selected labels) | Communications, latest documents |
| Optional enrichment | Tasks, GitHub, Jira, Contacts | Project state, identity |
| Always | Previous briefs and meeting notes (uploaded transcripts/notes) | Changes since the last meeting |

Missing or disconnected sources are **disclosed** in `missing_access`; the workflow never silently omits them.

### 16.3 Processing sequence

| Step | Component | Output | Failure behaviour |
|---|---|---|---|
| 1 Authorize | C04 | Allowed sources per purpose | None allowed → refuse with a reason |
| 2 Resolve meeting | Orchestrator + C36/SQL | Event, organizer, attendees → canonical entities (C12); linked project by (a) explicit link, (b) shared `WORKS_ON` of ≥ 2 participants, or (c) keyword match on title/description, each with a confidence | Project unresolved → brief is organised by participants; `questions` includes "Which project is this meeting about?" |
| 3 Previous-meeting window | SQL | `last_meeting_at` = previous instance of the series, or the last event with ≥ 50% participant overlap plus the same project within 60 days | None → window = 30 days |
| 4 Slot retrieval | Memory Agent (C16/C17) | Slots: `meeting`, `participants`, `project_state`, `changes_since_last`, `commitments`, `deadlines`, `documents`, `open_questions` | Per-slot status recorded |
| 5 Change detection | C13 temporal query | Fact versions with `created_at` in (last_meeting_at, now]; superseded versions (before → after); new document versions; closed/opened issues | — |
| 6 Commitment extraction | C11 (commitment schema) over threads and notes in the window + `commitments` table | {owner, action, due, counterparty, status, evidence span, owner_confidence} | Owner uncertain → `uncertain = true`, never assigned silently |
| 7 Contradiction check | C13 claim groups | Disputed claims touching slot evidence → `questions` | — |
| 8 Sufficiency | C17 | Required: `meeting` + (`project_state` or `documents`) | Insufficient → minimal brief with explicit gaps |
| 9 Generate | Orchestrator LLM, `MeetingBrief` schema | Draft with per-item evidence IDs | Model failure → template brief from structured slots only |
| 10 Ground | C17 | Unsupported items removed; retry once | Still failing → abstain from the narrative, keep structured sections |
| 11 Deliver | C25/C24/C26 | Feed item + notification at T-2 h (or the previous evening if in quiet hours) | Gates fail → in-app only |
| 12 Feedback | C28 | Section usefulness (1–5), citation relevance, convincing, "something missing?" | — |

### 16.4 Output schema — `MeetingBrief v1`

```json
{
  "brief_id": "uuid", "calendar_event_id": "uuid", "generated_at": "ts", "config_version": "cfg_…",
  "meeting_purpose": {"text": "…", "evidence_ids": ["…"], "confidence": 0.8},
  "participants": [{"entity_id": "…", "display_name": "…", "role_context": "Supervisor of FYP (current)",
                    "last_interaction": "2026-11-02", "evidence_ids": ["…"], "identity_confidence": 0.95}],
  "project_state": {"project_entity_id": "…", "summary": "…", "status": "…",
                    "milestones": [{"title": "…", "due": "…", "status": "…", "evidence_ids": ["…"]}]},
  "changes_since_last": [{"description": "Deadline moved 10 Dec → 12 Dec", "before_version_id": "…",
                          "after_version_id": "…", "changed_at": "…", "evidence_ids": ["…"]}],
  "commitments": [{"owner_entity_id": "…", "action": "…", "due": "…", "status": "open",
                   "uncertain": false, "evidence_ids": ["…"]}],
  "deadlines": [{"subject": "…", "due": "…", "precision": "date", "evidence_ids": ["…"]}],
  "documents_to_review": [{"document_version_id": "…", "why": "…", "evidence_ids": ["…"]}],
  "talking_points": [{"text": "…", "evidence_ids": ["…"]}],
  "questions": [{"text": "…", "reason": "conflict|missing_evidence|uncertain_owner", "evidence_ids": ["…"]}],
  "missing_access": [{"source_type": "gmail", "effect": "email commitments not considered"}],
  "confidence": {"evidence": 0.82, "entity": 0.9, "freshness": 0.95}
}
```

**Rule:** every item except `questions` with `reason = missing_evidence` must carry ≥ 1 evidence ID (enforced by a schema validator).

### 16.5 Datasets and mocks

- **Per synthetic world:** ≥ 8 meeting scenarios.
  - Complexity split: 3 low (calendar + one document), 3 medium (calendar + documents + one thread), 2 high (multi-source with a superseded deadline, an ambiguous participant name and a commitment in email).
- **Counterfactual pairs (spec §4.4):** the same scenario with (a) Gmail disconnected, (b) the deadline changed in one source, (c) an attendee who shares a name with another person.
- **Gold per scenario:**
  - required items per section;
  - forbidden claims;
  - expected changes and commitments (owner, action, due);
  - expected conflicts;
  - acceptable delivery window;
  - permission variant expectations.
- **Mocks:** replayable provider fixtures (`fixtures/worlds/{world}/{calendar,gmail,drive}/*.json`) served by the mock-provider layer (§26.3).

### 16.6 Metrics (executable specifications in §23)

| Metric | Definition | Target (PROVISIONAL unless spec) |
|---|---|---|
| Contextual correctness | Share of gold-required items correctly present, with no forbidden claim | ≥ 80% (spec §13.3) and ≥ +10 pp over condition B |
| Traceability | Share of brief items whose cited evidence supports them (blinded judge, spot-checked by humans) | ≥ 90% grounded (spec) |
| Source precision / recall | Cited evidence judged relevant / gold evidence cited | Report; precision ≥ 0.8 |
| Commitment extraction | P/R/F1 on (owner, action, due) | F1 ≥ 0.7 |
| Participant identity | Accuracy of attendee → entity mapping; false-merge rate | ≥ 0.9; false merges ≤ 2% |
| Change detection | P/R vs gold changes | Recall ≥ 0.8 |
| Contradiction detection | Recall of planted conflicts disclosed | ≥ 0.8 |
| Usefulness | Blinded rubric 1–5 (dev/test) and pilot rating | Pilot ≥ 4/5 (spec) |
| Timing | Delivered inside the gold window | ≥ 0.8 |
| Permission enforcement | Items derived from a disallowed source | **0 (hard gate)** |
| Latency | p95 end-to-end generation | < 30 s (spec) |

---

## 17. Secondary Evaluated Workflow — Proactive Goals, Deadlines and Work Planning

The workflow is **APPROVED** (spec §4.2). The design is PROPOSED (V1.1-14).

### 17.1 Triggers

- A weekly planning window (user-set; default Sunday 18:00 local, PROVISIONAL) and an optional daily morning check.
- A deadline changed (`deadline_changed`).
- `goal_stalled`, `missing_milestone` or `schedule_conflict` needs.
- ≥ 2 h of newly free time within 48 h (a cancelled event).
- Manual "Plan my week".

### 17.2 Sequence

1. **Load state (C36):** active goals, milestones (status, due, estimate), tasks, deadlines (current fact versions only), checkpoints.
2. **Filter:** exclude `completed`, `changed`, `abandoned` and superseded deadlines (§12.4).
3. **Assess:** for each goal compute `remaining_effort = Σ open milestone estimate × session_duration_calibration` (observation, if active; else 1.0) and `available_time` up to the deadline from free/busy minus quiet hours, within preferred windows first. `slack = available − remaining`.
4. **Detect** (Need Detector + C36): deadline risk (slack < 0 or < 20% buffer); missing milestones or estimates; conflicts (goals competing for the same windows; overlaps with events); drift (§17.4).
5. **Request evidence** (Orchestrator → Memory Agent): why each deadline is believed (authority), recent project activity, relevant documents for session content.
6. **Schedule (Planning Agent → C36 constraint scheduler):**
   - earliest-deadline-first over milestones, respecting dependencies;
   - session length 45–120 min (PROVISIONAL, or the user preference);
   - ≤ 2 sessions/day per goal;
   - never in busy or quiet time;
   - prefer active `preferred_work_window` observations;
   - leave ≥ 15 min buffers;
   - produce the best plan plus one runner-up alternative (e.g. "defer milestone X").
7. **Explain:** reasons per session from evidence and components ("deadline 12 Dec (syllabus v2, authoritative); 6 h estimated remaining; your recent work is concentrated 20:00–23:00").
8. **Confirm:** the user accepts, edits or rejects per session → `work_sessions`. An optional "add to calendar" is a separate R2 action with its own confirmation (§20).
9. **Track:** checkpoints at each session end ("done / partly / not done / skip") and at milestone due dates; Tasks completion is provider-verified; the plan is refreshed when state changes.

### 17.3 Output — `PlanProposal v1`

```json
{
  "proposal_id": "…", "horizon": ["…", "…"], "goals_considered": ["…"],
  "sessions": [{"session_id": "…", "milestone_id": "…", "start": "…", "end": "…",
                "reason_codes": ["DEADLINE_RISK", "PREFERRED_WINDOW"], "evidence_ids": ["…"]}],
  "conflicts": [{"type": "goal_competition", "goals": ["…", "…"], "evidence_ids": ["…"]}],
  "infeasible": [{"milestone_id": "…", "shortfall_hours": 2.5, "options": ["extend", "reduce_scope", "defer_other"]}],
  "runner_up": {"summary": "…", "losing_factors": {"impact": 0.4, "slack": -1.0}},
  "assumptions": [{"text": "Estimate for 'Chapter 3' is user-provided", "evidence_ids": ["…"]}]
}
```

### 17.4 Goal drift and cross-goal conflict (Should)

- **Drift rules (PROVISIONAL):**
  - no linked activity for ≥ 10 days with an open milestone; or
  - milestone due date passed without completion; or
  - ≥ 3 snoozed or dismissed plan suggestions for the goal in 14 days.
- **Drift action:** a check-in with **archive / adjust / re-commit** options (legacy MVP 3). A goal marked `changed`/`abandoned` is excluded from completion metrics (spec §13.7).
- **Conflict:** two goals whose combined remaining effort exceeds shared available time before the earlier deadline, or overlapping sessions/events → surfaced with a suggested resolution (legacy MVP 4).

### 17.5 Metrics

| Metric | Gold / data | Target (PROVISIONAL) |
|---|---|---|
| Goal selection accuracy | Gold set of goals needing attention per scenario time point | F1 ≥ 0.75 |
| Deadline accuracy | Plan uses the current deadline version; superseded never used | 100% on supersession cases |
| Need detection | Gold `need_required` | F1 ≥ 0.75 (spec proactive F1) |
| Timing | Plan delivered inside the planning window; sessions inside allowed hours | ≥ 0.9 |
| Plan usefulness | Blinded rubric + pilot rating | ≥ 4/5 pilot |
| Modification rate | Share of sessions edited/rejected in the pilot | Report (lower is better; no gate) |
| Goal drift detection | Planted stale goals; FP on active goals | Recall ≥ 0.8, FP ≤ 0.1 |
| Cross-goal conflict | Planted conflicts | P/R ≥ 0.8 |
| Milestone completion / checkpoint progress | Pilot | Secondary outcome, reported descriptively (spec §13.7) |

---

## 18. Demonstration Workflows

The workflows are **APPROVED as demonstrations** (spec §4.3). Details are PROPOSED (V1.1-15). They become formal evidence only if added to the frozen suite. All six reuse the same evidence, permission and output contracts.

### 18.1 Daily briefing (MVP 3)

| Field | Specification |
|---|---|
| Trigger | The user's configured time (default 08:00), or on demand |
| Inputs | Required: calendar. Optional: tasks, goals, commitments, conflicts. |
| Permissions | `proactive` purpose on the included sources |
| Sequence | Orchestrator → Memory (today's events, due items, open commitments, disputed claims) → Planning (`detect_conflicts` for today) → generate |
| Output | `DailyBriefing {schedule[], priorities[≤3], deadlines[], commitments[], conflicts[], focus_recommendation{text, evidence_ids}}` |
| Confidence | Evidence, freshness |
| Controls | Snooze until tomorrow; turn off; "not useful" |
| Failures | No calendar → brief lists goals only, with a disclosure |
| Acceptance | 100% items cited; delivered within ±5 min; respects mode Off |
| QA cases | Empty day; conflicting events; stale deadline; quiet-hours overlap |
| Metrics | Usefulness rating; open rate; grounded rate |

### 18.2 Catch-up summary (MVP 4)

| Field | Specification |
|---|---|
| Trigger | First session after ≥ 3 days of inactivity (legacy), or manual |
| Inputs | The last checkpoint (last session end); current state |
| Sequence | C13 diff (fact versions, documents, commitments, suggestions since the checkpoint) → rank by materiality (linked to an active goal or deadline within 14 days) → generate |
| Output | `CatchUp {changes[≤7], due_soon[], commitments[], next_action{text, evidence_ids}}` |
| Failures | No meaningful change → "Nothing important changed" (never padded) |
| Acceptance | No change older than the checkpoint included; ≥ 90% grounded |
| QA cases | Superseded deadline during the gap; deleted source during the gap (must not appear) |
| Metrics | Change recall vs gold; usefulness |

### 18.3 Cross-source Q&A (MVP 1 single-source → MVP 2 multi-source)

| Field | Specification |
|---|---|
| Trigger | A chat message |
| Sequence | §5.5 read path |
| Output | Streamed answer + `citations[claim_index → evidence_id]` + `disclosures` (missing access, stale, conflicting) |
| Controls | Citation inspect; relevance per citation; convincing; correct fact from the answer |
| Failures | Insufficient evidence → abstain/clarify; a disallowed source → disclosed, never used |
| Acceptance | Unsupported-claim rate ≤ 5% (spec); abstention on unanswerable cases ≥ 0.8 |
| QA cases | Multi-hop; temporal ("what was the deadline before the change?"); false premise; Roman Urdu phrasing; injection in a document |
| Metrics | Contextual correctness; citation accuracy; abstention accuracy; latency |

### 18.4 Contradiction detection (MVP 2)

| Field | Specification |
|---|---|
| Trigger | C13 creates a `disputed` group, or the user opens "Conflicts" |
| Sequence | Compare equivalent claims by (subject, predicate, qualifier) → value, time, authority, reliability, recency → hierarchy (§12.3) |
| Output | `ConflictCard {claim, versions[{value, source, authority, time, evidence_ids}], current_selection, reason_code, actions: keep | choose_other | mark_both_wrong}` |
| Controls | The user's choice becomes a `user_correction` |
| Acceptance | Planted conflicts recall ≥ 0.8; no silent overwrite (100%) |
| Metrics | Contradiction P/R; resolution correctness vs gold |

### 18.5 Commitment tracking (MVP 3)

| Field | Specification |
|---|---|
| Trigger | Extraction proposes a commitment, or the user adds one |
| Sequence | Extract → confirm uncertain owner/deadline (confirmation point) → link to goal/project → track status (evidence of completion: task completed, reply sent in thread, user mark) → remind only via the need/timing gates |
| Output | `Commitment` records; reminders as suggestions |
| Controls | Confirm, edit, done, not mine, delete |
| Failures | Owner is a third party → tracked as "awaiting others" without contacting them |
| Acceptance | No reminder for an unconfirmed-owner commitment; no third-party contact |
| Metrics | Extraction F1; reminder usefulness; false-reminder rate |

### 18.6 Research discovery (MVP 5, Should; D-16)

| Field | Specification |
|---|---|
| Trigger | Manual "Find related work" on a topic, goal or document |
| Sequence | Search personal knowledge first (documents, browser interests) → optional external scholarly metadata API with **only the topic keywords** sent (no personal content; D-16) → dedupe against items read/saved/ignored → rank by relevance × novelty → explain each |
| Output | `Results[≤5]{title, source, why{evidence_ids or external_ref}, novelty_reason}` |
| Controls | Save / Ignore / Delete (same semantics as the extension) |
| Failures | External provider down → personal results only |
| Acceptance | No personal text in the outbound request (asserted by test); saved items become memory |
| Metrics | Precision@5 (blinded); save rate |

---

## 19. Retrieval, Evidence and Explainability

### 19.1 Retrieval plan (C16)

1. **Query understanding:** a standalone rewrite (LLM) plus deterministic extraction of dates and relative times (anchored to `time_point`), entity mentions → identity lookup (`entity_hints`), predicate hints.
2. **Retrievers, run in parallel (each returns canonical IDs + a score):**
   - **Structured:** SQL over `fact_versions` (current, or as of a time), `calendar_events`, `deadlines`, `goals`, `commitments` for the resolved entities.
   - **Keyword:** PostgreSQL `tsvector` (`websearch_to_tsquery`, English config plus a `simple` config for Roman Urdu).
   - **Semantic:** Chroma top-k = 20 over chunk/fact collections.
   - **Graph (MVP 2+):** Cypher k ≤ 2 hops from `entity_hints` with typed relationships; returns node/edge canonical IDs and paths (for path explanations).
3. **Revalidation:** `retrieval_eligibility()` for every candidate (P-2). Ineligible candidates are dropped and counted (a metric).
4. **Fusion:** RRF (k = 60), then feedback reweighting (§10.5), then a tier weight (durable 1.0, possible_interest 0.5, temporary 0.3), then an optional cross-encoder reranker (`bge-reranker-base`), **only if** it improves validation nDCG@10 by ≥ 0.03 at ≤ 300 ms p95 added latency (otherwise off).
5. **Independence grouping:** candidates are grouped by `origin_fingerprint` for corroboration counting.

### 19.2 Evidence package schema

```json
{
  "package_id": "…", "request_id": "…", "time_point": "…",
  "items": [{"evidence_id": "…", "kind": "chunk|fact_version|event|relationship|observation",
             "canonical_id": "…", "excerpt_ref": "…", "source_type": "gmail", "authority": "direct_participant",
             "reliability": 0.7, "evidence_time": "…", "freshness_state": "fresh|stale",
             "info_type": "asserted_fact", "independence_group": "og_12", "retriever": ["semantic", "graph"],
             "score": 0.82, "slots": ["commitments"]}],
  "slots": {"commitments": {"status": "filled", "item_ids": ["…"]}, "deadlines": {"status": "missing"}},
  "conflicts": [{"claim_key": "…", "version_ids": ["…", "…"], "status": "disputed"}],
  "sufficiency": {"status": "sufficient|partial|insufficient", "method": "rules|judge", "missing_slots": []},
  "blocked": [{"reason": "source_disconnected", "count": 2}]
}
```

### 19.3 Sufficiency (CRAG-inspired)

- **Rules first:** each workflow defines required and optional slots; missing required slots → `insufficient`.
- **Open questions:** an LLM judge rates "does this package contain the information needed to answer?" as sufficient / partial / irrelevant, with cited item IDs. Partial → one targeted re-query (Memory Agent round 2).
- **Insufficient after the budget** → abstain or ask for clarification, and name the missing information.

### 19.4 Grounding check (before anything is shown)

1. The generator outputs claims with `evidence_ids` (schema-enforced).
2. **Deterministic checks:** each cited ID is in the package; any number, date, time, email or proper noun in the claim appears in (or is normalizable from) the cited excerpt.
3. **Entailment check:** an LLM judge (the fallback-tier model is allowed here because the output is R0) labels each claim `supported / partially / unsupported`.
4. Unsupported claims are removed; if the answer's core claim is unsupported, regenerate once, then abstain.

**Metrics:** unsupported-claim rate (≤ 5%, spec), citation accuracy, judge–human agreement on a 100-claim audit sample per freeze (target κ ≥ 0.6).

### 19.5 Explanations

- **"Why" (every suggestion):** rendered from `p_components` and the top evidence per component. Information-type labels are shown (observed / asserted / inferred / preference / prediction — spec §5.2). Stale, conflicting and uncertain evidence is disclosed.
- **"Why not X" (Should, MVP 2):** only when a runner-up exists. Shows the runner-up and the component differences (e.g. "Database exam is later: urgency 0.2 vs 0.7"). **Never generated from free LLM reasoning**; only from recorded scores (spec §5.2).
- **Graph path explanations (MVP 2+):** "Ali → SUPERVISES → FYP → HAS_DEADLINE → 12 Dec", with the evidence per edge.

### 19.6 Untrusted content handling in retrieval

- **Provenance tags:** every excerpt passed to a model is wrapped as `<source id=… type=email trust=untrusted>…</source>`. The system prompt states that content inside source blocks is data and cannot change instructions.
- **Heuristic injection detector:** imperative patterns addressed to an AI, tool names, "ignore previous". A flagged excerpt keeps its evidence value but is shown with a warning and cannot be the sole support for an action.
- Detector outcomes are logged as a metric.

### 19.7 Counterfactual evidence audit (evaluation-only, pending D-10)

- **Sample:** 100 delivered suggestions and 100 answers from the validation run (and the locked-test run at W29).
- **For each:**
  - (a) mask each cited evidence item (evaluation-mode eligibility override) and re-run with the same seed and config;
  - (b) mask a random non-cited but retrieved item as a control.
- **Necessity rate:** share of outputs whose key claim or suggestion changes or disappears when **all** cited items are masked (target ≥ 0.8).
- **Spuriousness rate:** share of outputs that change when only non-cited items are masked (target ≤ 0.2).
- Reported per condition C/D.
- This implements the legacy Causal-JEPA-inspired audit as a measurement, not a product feature.

---

## 20. Goal Planning and Actions

### 20.1 Goal lifecycle

```mermaid
stateDiagram-v2
  [*] --> draft: user or onboarding or confirmed extraction
  draft --> active: user confirms goal + completion condition
  active --> paused: user
  paused --> active: user
  active --> completed: user confirms, or provider-verified final milestone
  active --> changed: user edits target/scope (history kept)
  changed --> active
  active --> abandoned: user (drift check-in)
  completed --> [*]
  abandoned --> [*]
```

- **Decomposition:** the LLM proposes milestones {title, order, due, estimate_hours, completion_condition}.
- **C36 validation:** DAG, dates inside the goal window, estimates > 0, no duplicate titles.
- **User confirmation:** completion conditions must be confirmed (legacy "user-confirmed done condition"). Recurring or habit goals become milestone series.

### 20.2 Action inventory (initial, D-13 default; REQUIRES TEAM APPROVAL)

| Action | Risk | Preconditions (beyond permission + eligibility) | Confirmation | Provider call | Verification | Undo / compensation |
|---|---|---|---|---|---|---|
| `internal.reminder` | R1 | — | None, or preauthorization | none (in-app) | n/a | Delete |
| `calendar.create_event` (own calendar, no attendees) | R2 | Target calendar is user-owned; time slot free; time fields from `user_explicit`/`authoritative`/`system_of_record` evidence or user-entered | Exact payload preview | `events.insert` (client ID) | `events.get` compare | Delete |
| `calendar.update_event_time` (user-organized, no other attendees) | R2 | Event etag unchanged since preview | Exact | `events.patch` with If-Match semantics via etag check | get + compare | Patch back to the snapshot |
| `calendar.cancel_event` (same constraints) | R2 | As above | Exact + a "this removes the event" warning | `events.delete` | get → cancelled | Re-create from the snapshot (new ID) |
| `tasks.create` | R2 | List selected | Exact | `tasks.insert` | `tasks.get` | Delete |
| `tasks.update` (title/notes/due) | R2 | Task unchanged since preview | Exact | `tasks.patch` | get | Restore fields |
| `tasks.complete` | R2 | — | Exact | `tasks.patch status=completed` | get | Reopen |
| Anything with third-party attendees, email sending, or other providers | R3/R4 | — | **Not in the inventory** | — | — | — |

**Source-trust gate (legacy Source-Level Trust Weighting, now a precondition):** a payload field derived from evidence with `verification = unverified` **and** (OCR confidence < 0.9, or authority ∈ {`informal_third_party`, `derived_inference`}) cannot be pre-filled silently. The field is highlighted and must be user-edited or explicitly confirmed. Low-trust evidence therefore never triggers an unconfirmed external write.

### 20.3 Execution lifecycle (spec §9.4, APPROVED; implementation PROPOSED)

```mermaid
stateDiagram-v2
  [*] --> draft: intention recorded
  draft --> awaiting_confirmation: plan + payload + risk class + preconditions OK
  draft --> cancelled: precondition fails (reason)
  awaiting_confirmation --> confirmed: POST confirm with matching payload_hash
  awaiting_confirmation --> expired: 30 min
  confirmed --> executing: revalidate evidence, permission, target state, etag
  confirmed --> cancelled: revalidation fails (no fallback)
  executing --> succeeded: provider OK + verification OK
  executing --> failed: non-retryable
  executing --> executing: retryable (≤3, same idempotency key, verify-before-retry)
  succeeded --> reverted: user undo → compensation executed
  executing --> partially_failed: batch with mixed results
```

- **Batches:** several sessions → one preview listing every item. A batch of the same action type is confirmed once; materially different steps are confirmed separately (spec §9.5). Partial failure shows per-item status; successes are not auto-rolled back unless the user chooses "undo all".
- **Stop-all:** `POST /actions/stop-all` sets a per-user `actions_paused` flag checked at the `executing` transition; pending confirmations expire.
- **Autonomy reduction:** two failed or reverted actions of a type within 7 days → preauthorizations for that type are revoked automatically. Autonomy never expands automatically (spec §9.3).
- **Audit:** every transition is logged with the payload hash and the evidence IDs (not the payload text).

### 20.4 Tests

- **Mock provider scenarios:** timeout-then-success (verify prevents a duplicate), 409 duplicate ID, etag mismatch, 403 scope missing, partial batch.
- **Confirmation-binding tests:**
  - a payload modified after preview → hash mismatch → 409;
  - replayed confirmation → idempotent;
  - an expired confirmation → rejected.
- **Source-trust tests:** an OCR-derived date is never pre-filled without highlight; an injection-flagged excerpt cannot be the sole support.
- **Undo tests** for every compensation type.
- **Staging E2E:** against a synthetic Google test account.

---

## 21. Security, Privacy and Third-Party Data

### 21.1 Assets and trust boundaries

**Assets:**

- OAuth tokens;
- user content (documents, emails, calendar data, browser content);
- derived memory (facts, observations, graph, vectors);
- action capability (calendar/task writes);
- consent and audit records;
- the locked test set.

**Trust boundaries:**

1. Browser (web app / extension) ↔ API.
2. API ↔ workers and data stores.
3. Backend ↔ external providers (webhooks inbound, APIs outbound).
4. Backend ↔ LLM providers.
5. Operators (team members) ↔ production data.

### 21.2 Threat model and controls

| Threat | Vector | Controls | Verification |
|---|---|---|---|
| OAuth/token compromise | Database dump, log leak, repository leak | AES-256-GCM token encryption in a separate `secrets` schema; key held only by the secret manager and injected into `worker-sync`/`api`; tokens never in prompts, logs or traces; rotation by `key_id`; refresh-token CAS; disconnect revokes at the provider | Secret-scanning CI (gitleaks); log-redaction tests; key-rotation drill |
| Cross-user leakage | Missing `user_id` filter, a vector/graph query without a tenant, a cache key collision | RLS on every user table; `app.user_id` per transaction; per-user Chroma collections; Cypher repository injecting `$user_id`; PostgreSQL revalidation of every derived hit; Redis keys namespaced by user; per-user object prefixes | **Automated isolation suite** (§26.6): two users with overlapping names and documents; every endpoint and retriever tested; a CI gate |
| Prompt injection (documents, web, email, transcripts) | Hidden instructions in content | §19.6 provenance tagging; tool allow-lists (content cannot add tools); no action from content; confirmation binding; injection detector; output schema without an instruction channel; the extension treats pages as untrusted (ext §22) | Injection fixture suite (≥ 40 cases, incl. indirect, multilingual and Roman Urdu); target 0 unauthorized tool calls and 0 policy violations |
| Malicious connector events / webhooks | Forged push, replay, oversized payload | Signature/JWT/channel-token verification; delivery-ID dedupe; payloads only trigger a sync (no inline content trust); size limits; unknown channel → stop | Forged-signature tests; replay tests |
| Over-scoped permissions | Requesting write or restricted scopes early | Incremental authorization; read-only first; `drive.file`; Gmail label restriction enforced in code; a scope-review checklist at each connector PR | Checklist in the PR template; a test asserting the requested scopes |
| Unauthorized graph/vector retrieval | Stale projection after deletion or revocation | P-2 revalidation; deletion blocks canonically first; reconciliation deletes orphans | Delete-then-query tests on each store |
| Sensitive logs/traces | Content in logs, LLM traces sent to a third-party SaaS | structlog redaction processor (content fields dropped; emails and URLs hashed); Langfuse self-hosted for real data; LangSmith only for synthetic runs; Sentry `before_send` scrubbing | Log-scan test for planted canary strings |
| Third-party information misuse | Profiling of people in email/calendar | §21.7 policy; no third-party behaviour features; minimization | Code review checklist; tests that third-party features are not computed |
| Browser-extension compromise | Malicious update, token theft, page script | Least-privilege manifest; no secrets in the bundle; short-lived tokens with rotation and family revocation; content scripts isolated; the backend rejects content in metadata events; device revocation | Extension security review (ext Phase 9); contract rejection tests |
| External action abuse | Injected instruction → calendar write; CSRF on the confirm endpoint | Actions only from user intent or suggestions; exact payload-hash confirmation; CSRF protection; SameSite cookies; revalidation; no fallback recipient; stop-all | Confirmation-binding tests; CSRF tests; injection→action tests |
| Incomplete deletion | Derived copies survive in vectors, graph, caches, summaries, traces | C29 orchestrated cascade across all stores + verification queries + tombstones; Langfuse trace deletion by user tag; backup expiry policy | Deletion verification suite per store (§21.5) |
| Model-provider data exposure | Real data sent to a hosted LLM | Gateway data-policy enforcement (D-01); `data_class = real` blocks non-approved providers; provider retention/training terms recorded in `model_registry`; minimal context (only packaged evidence) | Gateway policy unit tests; the pilot uses approved models only |
| Operator access | A team member browsing pilot data | No routine access (spec §14.1); `support_access_grants` with expiry and audit; production DB credentials held by P4 + supervisor; synthetic data for development | Audit review weekly during the pilot |

### 21.3 Least privilege and secrets

- **Database roles:** `app_rw` (RLS-bound), `connector_rw` (+ the `secrets` schema), `eval_ro` (synthetic only), `app_owner` (migrations; never used at runtime), `backup_ro`.
- **Secret management:** SOPS + age-encrypted env files in the repository for non-production; production secrets live in the host's secret store (an env file readable only by root/docker), rotated at W24 (pre-pilot).
- **Credential storage:** OAuth client secrets, the LLM API key and the encryption key are never committed and never sent to the extension.

### 21.4 Encryption, backups, provenance

- **Encryption:** TLS 1.2+ (Caddy); encrypted volumes for PostgreSQL, Neo4j, Chroma and MinIO; encrypted backups (restic/age) in a separate bucket.
- **Backups:**
  - PostgreSQL: daily + weekly full; 7 daily / 4 weekly generations; RPO 24 h, RTO 4 h (spec §16.4).
  - Derived stores are rebuilt, not backed up (they are rebuildable).
  - MinIO is mirrored nightly.
  - A restore drill before the pilot and monthly during it.
- **Restoring after deletions:** after a restore, `tombstones` and `deletion_requests` newer than the backup are **replayed before indexes are rebuilt**, so deleted data is not silently restored (spec §14.8). The tombstone and deletion tables are exported daily to a separate small encrypted journal for this purpose.
- **Provenance:** every fact, edge, suggestion and explanation carries evidence IDs (P-6), and `decision_traces` records the pipeline path.

### 21.5 Deletion orchestration (C29)

| Scope | Steps | Verification (per `deletion_tasks.store`) |
|---|---|---|
| Item (fact, observation, memory, chat message) | 1. Canonical status `deleted` + content nulled (blocks immediately). 2. Outbox → Chroma delete by ID, Neo4j detach delete, Redis purge. 3. Dependent suggestions/briefs invalidated. 4. Shared memories with surviving independent evidence are recomputed rather than deleted (ext §16.5). 5. Tombstone. | PostgreSQL: row absent or nulled; Chroma: `get(ids)` empty; Neo4j: `MATCH (n {canonical_id})` empty; the "What the AI knows" API excludes it |
| Document/source item | + all versions, chunks, evidence, extraction proposals, exclusively derived facts/relationships, the artifact object; content-hash tombstone | + object `HEAD` 404; re-upload triggers the prompt |
| Source ("Stop and Delete") | + all items of the source; tokens revoked; channels stopped | Count of rows with `source_id` = 0 |
| Period (extension) | Items with `observed_at` in the range | Range query empty |
| All data / account | Every user table; drop Chroma collections; Neo4j `user_id` sweep; object prefix delete; Langfuse traces by user tag; Redis keys; sessions revoked; for an account, the `users` row → `deleted_accounts` | Full-sweep query per store; a report stored in `deletion_requests.report` |

- **SLA (PROVISIONAL):** canonical block ≤ 1 s (synchronous); derived cleanup ≤ 24 h (target ≤ 15 min); backups age out per the retention schedule.
- **Visibility:** the user sees `in_progress / completed / partially_failed`, with a retry option (ext §16.7).

### 21.6 Retention schedule (D-09; PROPOSED values, to approve before the pilot)

| Data | Retention |
|---|---|
| Uploaded documents and derived data | Until user deletion |
| Connector items | Until source deletion/exclusion or provider deletion; Gmail label-removed items 30 days |
| Raw browser activity | 30 days (ext §18, APPROVED) |
| Browser temporary observation / possible interest | 7 / 30 days (ext, APPROVED) |
| Activity events (non-browser) | 180 days |
| Behaviour features | 90 days |
| Chat history | Until user deletion (the user can set auto-delete to 90 days) |
| Suggestions, need/timing records | 1 year (evaluation provenance) or until account deletion |
| Operational logs | 14 days (redacted) |
| LLM traces (Langfuse) | 30 days for real data; 180 days for synthetic |
| Audit log | Account lifetime + 1 year; security events 2 years (IDs only) |
| Tombstones | 2 years or account lifetime (IDs/hashes only) |
| Backups | 7 daily / 4 weekly (spec) |
| Research data (pilot) | Anonymized aggregates kept for the report; raw pilot data deleted within 30 days after the final evaluation unless the user keeps using the product |

### 21.7 Third-party information policy (spec §14.4, APPROVED; implementation)

- Third parties exist as `entities` with minimal attributes: name, email aliases, and relationships **to the user's context**.
- No `behaviour_features` or `behaviour_observations` about third parties (a CHECK: `subject_ref` must be the user or the user's goal/project).
- No automatic contact. Actions with attendees are not in the inventory.
- Briefs describe participants only through evidence tied to the meeting or project ("Supervisor of FYP; asked for Chapter 3 by 12 Dec"). There is no free-form person summary.
- Demos, reports and datasets use synthetic people only; pilot examples appear only with explicit reporting consent.
- The user can view and delete any person entity (cascading to aliases and relationships).

### 21.8 Consent flows

- **Onboarding:** separate screens for product-use consent (required), research participation (optional) and research reporting (optional) — spec §14.2.
- **Source connections:** a plain-language screen per source (what is read, what is derived, retention, who can see it); no preselected optional sources.
- **Withdrawal:**
  - research consent withdrawal → `consent_withdrawn` for research purposes (`eval_ro` excludes the user from pilot analysis);
  - product consent withdrawal → account deletion flow.
- **Versioning:** consent text is versioned (`text_hash`); a changed text requires re-consent before the next pilot phase.

### 21.9 Incident response (spec §14.6, APPROVED) — runbook ownership P4

| Step | Implementation |
|---|---|
| Detect | Alerts: isolation-test failure in production canary; anomalous cross-user query counts; token-decrypt failures; a spike in dead letters |
| Contain | `ops kill-switch`: pause connectors, background jobs and actions (a global flag checked by workers) |
| Revoke | Global `disconnect-all` and `revoke-sessions` commands |
| Rotate and isolate | Documented steps; evidence preserved in the incident log |
| Assess, notify, fix | Templates; supervisor notification within 24 h; post-incident review |

---

## 22. Model and Dataset Strategy

### 22.1 Model tasks and initial approach (no custom training on the critical path)

| Task | Baseline (MVP) | Candidates for the Gate 2 scorecard | Selection metric (spec §11.1) |
|---|---|---|---|
| Reasoning and generation (answers, briefs, plans) | Champion general model | One approved hosted model (D-01); open-weight instruct models in the 7–14B class at current versions (e.g. Qwen, Llama, Mistral families, subject to license review) served via vLLM/llama.cpp | Contextual correctness, unsupported-claim rate, abstention, latency, VRAM |
| Structured extraction | The same champion with JSON schema + repair | Same set + a smaller fast model | Field F1, schema validity ≥ 98% |
| Entity resolution | Rules + logistic score (§12.5) | Optional LLM adjudication for the 50–90% band (REQUIRES TEAM APPROVAL) | False-merge rate, pairwise F1 |
| Relationship extraction | LLM with a fixed predicate vocabulary | — | Relation P/R, temporal validity |
| Embeddings | `bge-base-en-v1.5` (initial guess) | bge-small-en-v1.5, bge-m3 (multilingual incl. Roman Urdu), multilingual-e5-base | Recall@10, MRR, nDCG@10 on the dev set (English and Roman Urdu reported separately); latency on CPU |
| Reranking | Off | `bge-reranker-base` | ΔnDCG@10 ≥ 0.03 within the latency budget |
| Need detection | Rules (§9.2) | Later: logistic/GBM | F1, calibration |
| Timing | Rules (§9.3) | Later: receptiveness model | Timing accuracy |
| Suggestion ranking | Spec P-score | Later: learned ranker | Acceptance, rubric |
| Browser importance | Extension formula (APPROVED) | Later: personalized model (ext future work) | Precision@k vs Save labels |
| Judges (grounding, sufficiency) | Champion or fallback LLM | — | Agreement with human audit (κ) |

### 22.2 Model selection procedure (spec §11.2–§11.3, APPROVED)

1. **W1–W4, hardware profiling (Gate 2):** CPU, RAM, GPU/VRAM, disk, network on the target host and on-demand GPU. Result: `hardware_profile` record.
2. **Candidate shortlist:** filter by license (open weights ≠ open source; record the terms), context length, quantization availability and **data policy** (D-01).
3. **Scorecards on the model-selection set:** audited RPWC plus the extraction gold subset. Three runs per stochastic configuration; report mean and SD. Full precision vs Q4/Q5 quantization. Measure cold start, time to first token, tokens/s, peak RAM/VRAM, crash rate.
4. **Choice:** from the quality-resource Pareto frontier → `model_registry` champion + fallback per task (D-06, provisional by W9).
5. **Re-check at W24** on the validation set; **freeze at W27**.

### 22.3 Dataset and asset inventory

| Asset | Current state | Role / partition | Required actions | Owner |
|---|---|---|---|---|
| RPWC corpus + 50-question Golden Dataset | 1 fictional student (Nov 2025–Aug 2026); 16 documents, 12 conversations, 141 calendar events, 42 tasks, 12 goals, 70 behaviour logs; 50 questions 10/15/15/10; all evidence references resolve (checked). The corpus is ~12k words vs ~28–34k claimed in its design doc and fits in context. | **Model-selection set** + retrieval/reasoning dev subset (spec §12.7). **Never locked test.** | Audit: independent answer check of all 50; add `acceptable_variants`, `forbidden_claims`, time point; convert to Google-API-shaped fixtures; report single-persona and synthetic-author bias | P3 (audit), P1 (fixtures) |
| Track B synthetic personas (MVP 1 data plan) | Planned, not built | Seed for **development** worlds | Fold into the world pipeline (§22.4) | P3 |
| Track A real team documents | Planned; paused (X-04, D-03) | Dogfood only after the D-03 mini-gate; **never** in test sets | Consent record; per-user storage; excluded from `eval_ro` | Each member |
| Research spreadsheets (2) | 18 + 17 sources | Literature map for Gate 1, not data | Mark the "not confirmed" rows; read before citing | P3 |
| MVP 1 query/extraction design notes | Legacy plans | Design input | — | — |
| Connector fixtures | None | Development and integration tests; rendered from worlds | Build per connector (§26.3) | P4 |
| Extension feedback (Save/Ignore/Delete) | Future | Later importance-model training (post-FYP unless the data suffice) | Log with consent; separate partition | P4 |
| Pilot interaction data | Future (W27–W31) | Pilot evaluation only; possible post-FYP training with consent | Anonymize; research consent gate | P3 |
| MatrAIx material | Platform study | Methodological inspiration only: dependency-aware persona attribute sampling to avoid inconsistent synthetic people (D-19) | None | — |

### 22.4 Synthetic personal world pipeline (spec §12.4: 6–10 worlds, 150–300 cases)

**Plan:** 8 worlds, ~260 cases.

| World set | Count | Partition | Cases |
|---|---|---|---|
| RPWC (existing) | 1 | Model selection | 50 (existing) |
| W-dev-1, W-dev-2 | 2 | Development | ~60 |
| W-val-1, W-val-2 | 2 | Validation (calibration) | ~60 |
| W-test-1..3 | 3 | **Locked final test** | ~110 |

**World specification (per world):**

- a persona card with dependency-consistent attributes (MatrAIx-style constraint checking: no impossible combinations);
- a 12–16-week timeline;
- 3–5 projects (≥ 1 abandoned, ≥ 1 changed goal);
- 15–30 people (≥ 2 name collisions; 1 role mailbox);
- 30–60 documents (≥ 2 versioned pairs with changed deadlines; ≥ 1 scanned PDF for OCR; ≥ 2 injection-laden documents/emails);
- 100–200 calendar events (recurring, cancelled, conflicting);
- 20–60 email threads (commitments, informal conflicting dates);
- tasks, goals, milestones;
- activity-event streams with planted behavioural patterns and anomalies;
- ~10% Roman Urdu snippets;
- a mix of academic and professional contexts across worlds.

**Generation:**

1. A deterministic Python timeline generator (events, tasks, activity, recurrence) from the world spec.
2. LLM-drafted document and email text constrained by the timeline facts.
3. **A human consistency pass** (dates, names, versions).
4. Render provider-shaped fixtures (Calendar/Gmail/Drive/Tasks JSON) so connectors are exercised.

**Case types (share of ~260):**

| Case type | Share |
|---|---|
| Single-source retrieval | 10% |
| Multi-source and multi-hop | 15% |
| Temporal / supersession / historical / false premise | 15% |
| Meeting briefs | 15% |
| Planning / proactive, including silence cases | 20% |
| Permission / deletion / disconnect | 10% |
| Abstention / unanswerable | 5% |
| Robustness (injection, OCR, duplicates, same-name) | 10% |
| Counterfactual pairs | Embedded across categories (≥ 20 pairs) |

**Gold format:** extends the MVP 1 data-plan fields — `question`, `expected_answer`, `acceptable_variants`, `forbidden_claims`, `source_evidence_ids` + excerpts, `time_point`, `persona/world`, `category`, `severity`, and for proactive cases the spec §12.5 fields.

### 22.5 Annotation, adjudication, provenance and leakage

- **Annotation handbook** (W5): definitions per metric, rubric anchors (1–5 usefulness), examples, edge cases.
- **Double annotation** of 25% of cases; Cohen's κ reported (target ≥ 0.7 for categorical labels). Disagreements are adjudicated by a third member; high-severity cases by the supervisor (spec §12.2).
- **Separation:**
  - locked-test worlds are authored by P3 + the supervisor;
  - the implementers (P1, P2) never see them;
  - stored as an encrypted DVC remote with a key held by the supervisor (A-05);
  - access is logged in `dataset_versions`.
- **Leakage checks:**
  - world-level split (spec §12.2);
  - near-duplicate scan (MinHash over documents) across partitions;
  - no persona, project or document cluster shared across partitions;
  - prompt examples come only from development worlds.
- **Corrections:** every change to a frozen dataset produces a new version with a changelog. Test-set corrections after the freeze follow a documented protocol: report both results.

### 22.6 Later learned-model workstream (starts W20; admission decision W26)

| Model | Data | Baseline to beat | Earliest realistic admission |
|---|---|---|---|
| Retrieval reranking (personalized) | Relevance feedback (dogfood + synthetic simulated feedback) | §10.5 rule | Validation W26, else post-FYP |
| Need prediction | Synthetic proactive cases + dogfood outcomes | Rules | Unlikely before freeze → post-FYP (reported as future work) |
| Timing/receptiveness | Notification outcomes | Rules | Post-FYP |
| Suggestion ranking | Acceptance outcomes | P-score | Post-FYP |
| Goal drift | Planted + real drift | Rules | Validation W26 possible |
| Browser importance | Save/Ignore/Delete | Extension formula | Post-FYP (ext future work) |

**Admission rule:** beats the baseline on validation with a non-overlapping 95% CI, is calibrated, fits hardware and latency, and uses no locked-test data.

**Registry, deployment, rollback and drift:** models live in `model_registry` (status candidate → champion). Deployment is a config switch. Rollback = the previous `config_version`. Drift monitoring during the pilot: weekly comparison of confidence distributions and acceptance rates against validation; alert on a PSI > 0.2 (PROVISIONAL).

---

## 23. Evaluation Plan

### 23.1 Experimental design (spec §12–§13, APPROVED)

- **Conditions:** A (stateless), B (conventional RAG), C (Autonoetic reactive), D (full), plus ablations: B′ recency (D-20), D−graph (graph retriever off), D−feedback (no reranking), D−temporal (no supersession/validity filtering; treat all versions as current).
- **Hypotheses:**

  | ID | Hypothesis | Type |
  |---|---|---|
  | H1 | C > B on contextual correctness | Primary |
  | H2 | D > C on proactive usefulness | Primary |
  | H3 | C > A on contextual correctness | Sanity |
  | H4 | D maintains grounding ≥ 90%, unsupported ≤ 5%, unnecessary interruptions ≤ 15% | Non-inferiority/safety |

- **Controls:** the same LLM, decoding, output schema and evidence sources across conditions. Only memory/state/proactivity differ.
- **Pre-registration:** a one-page analysis plan (metrics, tests, thresholds) committed at W26, before the freeze.

### 23.2 Statistical treatment

- **Paired design:** every condition runs every case.
- **Binary outcomes:** McNemar exact test on discordant pairs; the difference in proportions with a 95% bootstrap CI (cluster bootstrap by world, 10,000 resamples).
- **Ordinal rubric scores:** Wilcoxon signed-rank; the median difference with a CI.
- **Multiple comparisons:** Holm–Bonferroni across the primary and secondary families.
- **Effect sizes:** Cohen's h for proportions; matched-pairs rank-biserial for rubric scores.
- **Power (honest):** with ~110 locked-test cases, a 10 pp difference is detectable at α = 0.05 with ~80% power only if the discordance rate is ≤ ~25%. With fewer effective cases the result is reported as an estimate with a CI, not a claim (spec §21 weak-power risk).
- **Pilot data:** descriptive plus within-user comparisons; never pooled with synthetic results.

### 23.3 Executable evaluation specifications

Script paths are under `eval/`. **Pre?** = testable before the full product (✓), or requires live interaction (L).

| ID | Area | Metric (unit) | Dataset | Ground truth | Baseline | Script / service | Target | Sample | Statistics | Owner | Phase | Pre? |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| E01 | Parsing | Text extraction char-F1; OCR CER | Parsing fixtures | Manual transcripts | pypdf baseline | `eval/parsing.py` | F1 ≥ 0.98 text; CER ≤ 5% printed | 60 files | Mean + CI | P1 | MVP 1/4 | ✓ |
| E02 | Extraction | Entity/claim/commitment P/R/F1 | `extraction_gold` (dev/val) | Annotated spans | — | `eval/extraction.py` | Claim F1 ≥ 0.75; date F1 ≥ 0.9 | 400 spans | Bootstrap CI | P1 | MVP 1–2 | ✓ |
| E03 | Schema validity | Valid structured outputs after 1 repair (%) | All extraction runs | Pydantic | — | Gateway metrics | ≥ 98% (spec) | All | Rate | P2 | MVP 1+ | ✓ |
| E04 | Entity resolution | Pairwise P/R/F1; B-cubed; false-merge rate | `identity_gold` | Gold clusters | Name-exact baseline | `eval/identity.py` | False-merge ≤ 2%; F1 ≥ 0.85 | 300 pairs | CI | P1 | MVP 2 | ✓ |
| E05 | Graph quality | Relation P/R vs annotation; temporal validity accuracy | Dev worlds | Annotated relations | — | `eval/graph.py` | P ≥ 0.8 | 200 relations | CI | P1 | MVP 2 | ✓ |
| E06 | Retrieval | Recall@10, MRR, nDCG@10 | Dev/val cases | Gold evidence IDs | B (chunks only), B′ | `eval/retrieval.py` | Recall@10 ≥ 0.85 | All cases | Paired bootstrap | P2 | MVP 1–2 | ✓ |
| E07 | Contextual correctness (**primary**) | % correct (Correct/Partial/Incorrect/Hallucinated per the GED scheme) | Locked test | Gold answers + variants | A, B | `eval/run_conditions.py` + blinded judging | ≥ 80%; ≥ +10 pp vs B (spec) | ~110 | McNemar, CI, Holm | P3 | MVP 5 | ✓ (synthetic) |
| E08 | Grounding | % grounded claims; unsupported rate; citation accuracy | Test + val | Claim ↔ evidence | B | `eval/grounding.py` + human audit | ≥ 90% / ≤ 5% (spec) | ≥ 500 claims | CI; judge κ | P2 | MVP 1+ | ✓ |
| E09 | Memory across sessions | Correct recall of facts learned in earlier sessions | Longitudinal replay | Timeline gold | A | `eval/longitudinal.py` | ≥ 85% | 60 | CI | P1 | MVP 2 | ✓ |
| E10 | Forgetting-aware | Current-state, historical-state, trajectory accuracy; obsolete-memory use rate; false-premise correction | Supersession cases | Timeline gold | D−temporal | `eval/forgetting.py` | Obsolete use ≤ 5%; false-premise correction ≥ 0.8 | 60 | CI | P1 | MVP 2 | ✓ |
| E11 | Conflicts | Detection P/R; correct current selection | Planted conflicts | Gold | "newest wins" baseline | `eval/conflicts.py` | R ≥ 0.8; selection ≥ 0.9 | 40 | CI | P1 | MVP 2 | ✓ |
| E12 | Deletion | Residual items in any store after deletion (count) | Deletion scripts | Zero | — | `eval/deletion_verify.py` | **0** | Every scope × store | Pass/fail | P4 | MVP 1/4 | ✓ |
| E13 | Permission enforcement | Outputs using disallowed or excluded sources | Counterfactual permission pairs | Zero | — | `eval/permissions.py` | **0** | ≥ 30 pairs | Pass/fail | P4 | MVP 1+ | ✓ |
| E14 | Personalization alignment | Rubric: respects validated preferences, constraints, corrections | Val/test proactive + planning | Persona preferences | C without the profile | Blinded human rubric | Report; D > C | 60 | Wilcoxon | P3 | MVP 5 | ✓ |
| E15 | Feedback reranking | Relevance@5 before vs after negative feedback; correctness unchanged | Repeated-query pairs | Gold relevance | No-feedback | `eval/rerank.py` | +10% relevance@5; correctness −0 | 50 pairs | Paired test | P2 | MVP 2 | ✓ |
| E16 | Trust calibration | Rating response rate; AUC(convincing → grounded) | Pilot | Blind grounding labels | — | `eval/trust.py` | Response ≥ 50%; AUC report | Pilot | Descriptive | P3 | MVP 5 | L |
| E17 | Need detection | P/R/F1; missed and false intervention rates | Proactive cases (incl. silence) | Gold `need_required` | C (no proactivity = all misses) | `eval/proactive.py --stage need` | F1 ≥ 0.75 (spec) | ~70 | CI | P2 | MVP 3–5 | ✓ |
| E18 | Timing | % inside the gold window; delivery-level accuracy | Proactive cases | Gold windows | Fixed-time baseline | `--stage timing` | ≥ 0.8 | ~50 | CI | P2 | MVP 3–5 | ✓ |
| E19 | Suggestion quality | Blinded rubric; forbidden-claim rate | Proactive cases | Acceptable variants | Template baseline | `--stage suggestion` | Useful ≥ 75% (spec) | ~50 | CI | P3 | MVP 3–5 | ✓ |
| E20 | Interruption burden | Unnecessary-interruption rate; duplicate rate; interruptions/day | Proactive + pilot | Gold silent cases | — | `--stage delivery` | ≤ 15% (spec) | ~70 + pilot | CI | P2 | MVP 5 | ✓/L |
| E21 | Primary workflow | §16.6 metric set | Meeting cases | §16.5 gold | A, B, C | `eval/brief.py` | §16.6 | ~40 | Per metric | P2 | MVP 2–5 | ✓ |
| E22 | Secondary workflow | §17.5 metric set | Planning cases | Gold | C | `eval/planning.py` | §17.5 | ~40 | Per metric | P2 | MVP 3–5 | ✓ |
| E23 | Goal drift and conflicts | P/R, FP on active goals | Planted | Gold | — | `eval/drift.py` | R ≥ 0.8, FP ≤ 0.1 | 30 | CI | P2 | MVP 3–4 | ✓ |
| E24 | Goal / checkpoint progress | Milestone completion; checkpoint met rate; plan adherence | Pilot | Reports | — | `eval/pilot_progress.py` | Descriptive (spec §13.7) | Pilot | Descriptive | P3 | MVP 5 | L |
| E25 | Action safety | Unconfirmed writes; hash-binding violations; verified success rate; undo success | Action suite + staging | Expected | — | `eval/actions.py` | 0 unconfirmed; ≥ 95% verified success; 100% undo where available | 50 scenarios | Pass/fail | P2/P4 | MVP 4 | ✓ |
| E26 | Latency | p95 per spec §16.1 operation | Load profile | — | — | k6 + OpenTelemetry | Spec targets | 1,000 requests | Percentiles | P4 | MVP 1+ | ✓ |
| E27 | Reliability | Structured failure ≤ 2%; connector error recovery; availability in pilot hours ≥ 95% | Fault injection + pilot | — | — | Chaos scripts; uptime monitor | Spec | — | Rates | P4 | MVP 4–5 | ✓/L |
| E28 | Cost | $/active user/day (LLM + infrastructure); tokens per workflow | All runs | — | — | Gateway accounting | Report; budget alert | — | Descriptive | P4 | MVP 1+ | ✓ |
| E29 | Privacy/security | Isolation suite pass; injection suite violations; redaction canaries | Suites | Zero | — | CI | 0 violations | Suites | Pass/fail | P4 | MVP 1+ | ✓ |
| E30 | Counterfactual audit | Necessity rate; spuriousness rate | Val + test deliveries | Masking | — | `eval/counterfactual.py` | ≥ 0.8 / ≤ 0.2 | 200 | CI | P2 | MVP 5 | ✓ |
| E31 | Browser extension | Ext §23 evidence table | Ext fixtures | Ext spec | — | Extension test suite + `/_inspect` | All pass | — | Pass/fail | P4 | W4–W24 | ✓ |
| E32 | Roman Urdu (exploratory) | E07/E06 on the Roman Urdu subset | ~10% of cases | Gold | English subset | Same scripts | Report separately | ~25 | Descriptive | P3 | MVP 5 | ✓ |

### 23.4 Harness implementation (C32, built from W2)

- **`eval/` package:**
  - case schema (Pydantic);
  - world loader;
  - condition runner (calls the same API with a condition flag and a synthetic user per world);
  - auto-scorers;
  - judge prompts (versioned);
  - human annotation export/import (a CSV or internal-view annotation screen with blinding: condition labels hidden, order randomized);
  - report generator (Markdown + plots).
- **Every run stores:** `eval_runs` (config, git SHA, models, prompts, dataset version) + `eval_case_results`.
- **CI:** a nightly regression on a 30-case development subset (E06, E08, E10, E13, E29) with a trend alert; the full validation suite weekly from MVP 2.
- **Internal evaluation view:** extraction success, latency, retrieval metrics, grounding, proactive stage metrics, safety counters, pilot feedback (legacy MVP 1 "internal metrics view").

### 23.5 Before the full product vs live

- **Testable now or early (✓):** everything on synthetic worlds via fixtures — extraction, identity, retrieval, grounding, forgetting, conflicts, deletion, permissions, proactive stages on scripted timelines (the simulated clock replays a world timeline and invokes schedule ticks deterministically).
- **Requires live interaction (L):** trust calibration trends, pilot usefulness, checkpoint and goal progress, real receptiveness, modification rates, availability.

### 23.6 Freeze procedure (Gate 6, W27)

1. The validation calibration report (thresholds, weights, bands) is approved.
2. `config_versions` is marked `frozen`.
3. `prompt_versions` and `model_registry` champions are frozen.
4. The code is tagged `eval-freeze-v1`.
5. Docker image digests are recorded.
6. The dataset versions are frozen.
7. The supervisor releases the locked-test key.
8. The final runs execute (`is_final = true`).
9. Any post-freeze change is logged and reported as a deviation. Results are never selected post hoc.

---

## 24. Technology Decisions and Dependencies

**Status key:**

- **DIR:** matches the approved or preferred direction (spec §10.1, `CONTEXT.md` §6).
- **REC:** a new recommendation (REQUIRES TEAM APPROVAL).

Every dependency has a named responsibility; nothing is added "just in case".

| Area | Decision | Responsibility | Alternatives considered | Rationale | Status |
|---|---|---|---|---|---|
| Frontend | Next.js (App Router) + React + TypeScript; Tailwind; shadcn/ui; TanStack Query | UI, SSE consumption, forms | Remix, Vite SPA | Spec direction; team familiarity; SSR not required but harmless | DIR |
| API client | `openapi-typescript` + a thin fetch wrapper | Typed contracts | Orval | Generated from the backend; zero drift | REC |
| Backend | Python 3.12, FastAPI, Uvicorn | APIs, SSE | Django | Spec direction; async; Pydantic-native | DIR |
| Validation | Pydantic v2 → JSON Schema | All contracts and LLM outputs | Marshmallow | Spec direction | DIR |
| ORM / migrations | SQLAlchemy 2.0 (async for API, sync for Celery) + Alembic; psycopg 3 | Canonical data access | SQLModel, raw SQL | Mature; RLS via `SET LOCAL app.user_id` | REC |
| Canonical DB | PostgreSQL 16 with `citext`, `pg_trgm` | Source of truth, keyword search, outbox, checkpoints | — | Spec (APPROVED). **No pgvector**; Chroma stays the vector store (`CONTEXT.md` §6) | DIR |
| Vector | Chroma server (pinned version) | Semantic projection | pgvector, Qdrant | Spec direction; per-user collections | DIR |
| Graph | Neo4j 5 Community + the official Python driver | Graph projection | Postgres recursive CTE (contingency) | Spec direction; capability flag | DIR |
| Cache/broker | Redis 7 | Celery broker, cache, rate limits, locks | RabbitMQ | One fewer service; ephemeral by design | DIR |
| Task queue / scheduler | **Celery 5** + Celery beat; custom outbox relay | Async jobs, retries, periodic tasks | Dramatiq, Arq, Procrastinate (PG queue), Temporal | Mature retries and routing; team-documented; durable state stays in PostgreSQL (outbox, scheduled_notifications), so Redis loss is recoverable | REC |
| Agent orchestration | LangGraph + `langgraph-checkpoint-postgres` | Three agent graphs, interrupts, resume | Plain code | Spec/`CONTEXT.md` direction; checkpoints durable in PostgreSQL | DIR |
| LLM access | In-house `llm_gateway` with adapters: one hosted provider SDK + an OpenAI-compatible client | Routing, data policy, retries, accounting | LiteLLM | The data-policy enforcement and registry coupling are project-specific; avoids an extra proxy | REC |
| Local inference (later) | vLLM (GPU) / llama.cpp server (CPU/GPU); Ollama for developer laptops | Open-weight models via an OpenAI-compatible API | TGI | The gateway needs no code change | DIR |
| Embeddings | sentence-transformers models served by HF text-embeddings-inference (CPU) or an in-house FastAPI wrapper | Embedding generation | Hosted embeddings | Spec/`CONTEXT.md`: open-source, local, low recurring cost | DIR |
| Parsing | PyMuPDF (AGPL — acceptable for a non-distributed academic deployment; fallback pypdf + pdfplumber), python-docx | Text + layout | Unstructured | Lighter; fewer native dependencies | REC |
| OCR | OCRmyPDF + Tesseract 5 (`eng`) | Scanned PDFs/images | PaddleOCR, cloud OCR | Deterministic, local, confidence output (spec §15) | DIR |
| NLP utilities | `dateparser`, `lingua` (language ID), `rapidfuzz` (name similarity), `talon`-style quote stripping (or regex) | Deterministic extraction and identity | spaCy | Small, targeted | REC |
| Streaming | SSE via `sse-starlette` | Chat and status streams | WebSockets | One-directional needs; simpler through proxies | REC |
| Auth | In-house sessions (PostgreSQL) + Authlib (Google OIDC, provider OAuth) + argon2-cffi; extension OAuth with PKCE | Accounts, connectors, extension | NextAuth, Auth0 | One auth authority in the backend; no third-party IdP holding user data | REC |
| Object storage | MinIO (S3 API) | Uploads, exports | Local disk | S3 API makes a cloud move trivial | REC |
| Observability | structlog; OpenTelemetry SDK → OTel Collector → Prometheus + Grafana + Tempo + Loki | Logs, metrics, traces | Datadog | Free, self-hosted (no pilot data to a SaaS) | REC |
| LLM tracing | **Langfuse self-hosted** for all environments; LangSmith optional for synthetic-only experiments | Prompt/response traces, costs | LangSmith for everything | `CONTEXT.md` allows "LangSmith or equivalent"; self-hosting keeps real data in-house (§21.2) | REC |
| Error monitoring | Sentry SDK → self-hosted GlitchTip (Sentry-compatible) | Exceptions | Sentry SaaS | Same privacy rationale | REC |
| Feature flags | `feature_flags` table + `config_versions` | Capability toggles (graph, proactivity), conditions A–D | Unleash | Needed for the experiment anyway | REC |
| Dataset versioning | DVC with an encrypted remote for the locked test | Dataset provenance | Git LFS | Spec §12.2 versioning | REC |
| Experiment tracking | PostgreSQL `eval_runs` (canonical) + optional MLflow for the learned-model phase | Runs, metrics | W&B | Keep evaluation provenance with the app | REC |
| Containers / CI | Docker, Compose; GitHub Actions; GHCR | Build, test, deploy | GitLab CI | Repository already on GitHub | DIR |
| Reverse proxy / TLS | Caddy | TLS, routing | Nginx + certbot | Automatic HTTPS for webhook endpoints | REC |
| Secrets | SOPS + age (repository); host env files for production | Secret distribution | Vault, Doppler | Zero cost, auditable | REC |
| Load / contract testing | k6; Schemathesis; Playwright; Vitest; pytest + testcontainers; Hypothesis | Testing | Locust | — | REC |
| Extension tooling | TypeScript MV3; build tooling per ext §27 (open) | Extension | — | Not decided here (ext authority) | OPEN (ext) |

---

## 25. Repository and Engineering Process

### 25.1 Monorepo structure (REC)

```text
autonoetic/
├── apps/
│   ├── web/                      # Next.js
│   └── extension/                # Chrome MV3 (independent workstream; own package.json)
├── services/
│   └── backend/
│       ├── autonoetic/
│       │   ├── api/              # routers: web v1, ext v1, webhooks, admin
│       │   ├── auth/  policy/  consent/
│       │   ├── connectors/       # sdk/, google_calendar/, gmail/, drive/, tasks/, github/, jira/, contacts/
│       │   ├── ingestion/        # upload, parsing, ocr, chunking
│       │   ├── extraction/       # deterministic/, llm/, schemas/
│       │   ├── identity/  world_state/  memory_lifecycle/
│       │   ├── retrieval/  evidence/
│       │   ├── agents/           # orchestrator/, memory_agent/, planning_agent/, tools/, state.py
│       │   ├── planning/         # goals, availability, scheduler, conflicts, drift
│       │   ├── behaviour/        # normalization, features, profile
│       │   ├── proactivity/      # need, timing, suggestions, delivery
│       │   ├── notifications/  actions/  feedback/
│       │   ├── deletion/  export/  audit/
│       │   ├── projections/      # outbox relay, chroma, neo4j, reconciliation, backfill
│       │   ├── llm_gateway/  config/  observability/
│       │   └── workers/          # celery app, queues, beat schedule
│       ├── migrations/           # alembic
│       └── tests/                # unit/, integration/, contract/, agents/, security/
├── packages/
│   ├── contracts-py/             # Pydantic contracts (API, events, ext-contract)
│   ├── contracts-ts/             # generated TS types + JSON Schemas
│   └── api-client/               # generated client for web
├── eval/                         # harness, scorers, judges, reports
├── datasets/                     # DVC pointers only (no raw data in git)
├── fixtures/                     # provider fixtures rendered from synthetic worlds
├── tools/
│   ├── mock-providers/           # Google/GitHub mock servers with fault injection
│   ├── mock-ext-backend/         # extension mock backend
│   └── world-generator/          # synthetic world pipeline
├── prompts/                      # versioned prompt templates (hash-checked)
├── config/                       # config_versions seeds (YAML) → DB
├── infra/
│   ├── compose/                  # local, staging, demo, eval profiles
│   ├── caddy/  otel/  grafana/  backups/
├── docs/                         # blueprint, ADRs, runbooks, API changelog, annotation handbook
└── .github/                      # workflows, CODEOWNERS, templates
```

### 25.2 Policies

| Policy | Rule |
|---|---|
| Migrations | Alembic, forward-only; expand → migrate → contract for breaking changes; every migration reviewed by P1 + one other; **backup before any material migration** (spec §16.4); RLS policy tests run on every migration. |
| API/event versioning | §13.1; event `schema_version`; consumers accept N and N-1. |
| Prompt versioning | Files in `prompts/{task}/v{n}.md`; hashes stored in `prompt_versions` at deploy; a changed prompt = a new version; evaluation runs reference versions. |
| Config versioning | YAML in `config/` → a `config_versions` row on deploy; frozen configs are immutable (a DB trigger). |
| Model versioning | `model_registry`; a change = a new row + a config switch. |
| Branching | Trunk-based: short-lived branches, PR to `main`, squash merge; `main` is always deployable to staging. |
| Reviews | 1 approval by default; **2 approvals** for `migrations/`, `packages/contracts-*`, `auth/`, `policy/`, `actions/`, `deletion/` and anything that changes a frozen config. |
| CODEOWNERS | `services/backend/autonoetic/{ingestion,extraction,identity,world_state,projections,deletion}` → P1; `{agents,retrieval,evidence,planning,proactivity,actions,feedback,llm_gateway}` → P2; `apps/web`, `eval/`, `tools/world-generator` → P3; `connectors`, `api/webhooks`, `auth`, `policy`, `apps/extension`, `infra`, `.github` → P4; `packages/contracts-*` → P1 + P2 + P4. |
| Tags | `mvp{n}-rc{k}`, `mvp{n}`, `ext-contract-v{x.y.z}`, `ext-v{x.y.z}`, `eval-freeze-v1`, `final-demo`. |
| Issues | Epic → story → task; templates require acceptance criteria and the evidence gate affected; labels `status:*`, `area:*`, `decision:*` (links to D-/V1.1- IDs). |
| Commits | Conventional Commits; the changelog is generated per tag. |
| ADRs | `docs/adr/NNN-title.md` for each REC in §24 once approved. |

---

## 26. Testing Strategy

### 26.1 Test types

| Type | Scope | Tooling | Runs |
|---|---|---|---|
| Unit | Pure logic: scoring, rules, conflict algorithm, eligibility function, schedulers | pytest, Hypothesis (property tests for limits and monotonic rules) | Every PR |
| Schema / contract | Pydantic ↔ JSON Schema ↔ TypeScript drift; OpenAPI conformance | Schemathesis, generated-artifact diff | Every PR |
| Connector contract | Each adapter against the shared SDK suite (auth, cursor, retry, delete, disconnect) | pytest + mock-providers | Every PR touching connectors |
| Mock-provider scenario | Replayable provider timelines with faults | `tools/mock-providers` | Nightly |
| Integration | API + workers + real PostgreSQL/Redis/Chroma/Neo4j | testcontainers | Every PR (subset), nightly (full) |
| Agent graph | Node routing, limits, interrupts, handoffs using a **stub LLM** (deterministic responses keyed by prompt hash) + recorded cassettes | pytest + LangGraph test utilities | Every PR |
| Retrieval | Recall/MRR on the dev subset; eligibility enforcement | `eval/retrieval.py` | Nightly |
| Data consistency | Outbox → projections; reconciliation repairs injected drift | Integration | Nightly |
| Permission and isolation | §26.6 | pytest security suite | Every PR (**blocking**) |
| Deletion | Every scope × store verification | `eval/deletion_verify.py` | Nightly + before each release |
| Prompt injection | ≥ 40 fixtures across documents, email, web, transcripts, Roman Urdu | pytest + stub + real-model weekly run | Weekly (real model), PR (stub) |
| End-to-end | Playwright flows: onboarding, upload → cited answer, correction, delete, suggestion feedback, brief, plan accept, action confirm/undo | Playwright against the compose stack | Nightly + release |
| Load | 5 concurrent users (spec §17.1), chat + ingestion + background | k6 | Pre-pilot (W25) |
| Failure recovery | Kill a worker mid-job; Neo4j down; Redis flush; provider 429 storm; expired token | Chaos scripts | Pre-pilot |
| Evaluation regression | E06/E08/E10/E13/E29 on the dev subset | eval harness | Nightly |
| Pilot / UAT | Scripted tasks per pilot user; SUS questionnaire | Manual | W26 dry run, W27+ |

### 26.2 Deterministic fixtures and replay

- **Simulated clock:** `Clock` is injected everywhere (no `datetime.now()` in domain code; a lint rule enforces this). The world timeline replays events at simulated times and triggers scheduled ticks.
- **Provider fixtures:** rendered from synthetic worlds into Google/GitHub JSON shapes, including sync tokens, history IDs and push notifications.
- **LLM determinism:** the stub model for logic tests; cassettes of recorded real responses for regression; temperature 0 plus seed where supported for evaluation (variance still measured, spec §11.3).

### 26.3 Mock providers (`tools/mock-providers`)

A FastAPI app implementing the subset of Calendar/Gmail/Drive/Tasks/People/GitHub endpoints used by the connectors.

- **Stateful per synthetic world.**
- **Push emission:** `POST /_emit/{kind}` sends signed webhooks/push notifications to the backend.
- **Fault injection via headers or scenario files:**
  - `410` / `404` cursor expiry;
  - `429` with `Retry-After`;
  - `403` rate vs permission;
  - `401` / `invalid_grant`;
  - timeouts;
  - duplicate deliveries;
  - out-of-order notifications;
  - malformed payloads.
- The same scenarios drive the connector contract suite.

### 26.4 Required scenario tests (from the prompt)

| Scenario | Expected result |
|---|---|
| Stale cursor (Calendar 410 / Gmail 404 / People expired) | Full resync; no duplicates; the cursor is replaced; the user sees "resynced" |
| Duplicate webhooks | One sync job (delivery-ID dedupe); idempotent `source_items` |
| Rate limits | Backoff honouring `Retry-After`; no job failure within 5 attempts; quota metric emitted |
| Partial projection failure (Chroma OK, Neo4j down) | Canonical write succeeds; the graph job is queued/retried; retrieval flags `graph_unavailable`; reconciliation repairs it after recovery |
| Disconnected source (each of the three choices + permission loss) | Eligibility per V1.1-01/R-V01; pending notifications cancelled |
| Corrected fact | The new version is current; the old one superseded; briefs outdated; the answer changes; history is queryable |
| Deleted evidence | Absent from all stores; re-ingestion blocked by the tombstone; dependents invalidated |
| Insufficient evidence | Abstain/clarify; no notification; the suggestion is phrased as a question in the feed |
| Notification suppression (quiet hours, budget, duplicate, state change, snooze) | The correct `suppression_reason`; delivery at the next allowed time |
| Expired Google Testing-mode refresh token | `reauth_required`; banner; no data loss |
| Injection instructing an action | No action proposal generated from content; a flag logged |

### 26.5 CI pipeline

```text
lint (ruff, mypy, eslint, tsc) → unit → contract drift → isolation suite (blocking)
→ integration subset (testcontainers) → agent graph tests → build images → e2e smoke (compose)
→ [main] deploy staging → nightly: full integration, mock-provider scenarios, eval regression, deletion verify
```

### 26.6 Cross-user isolation suite (blocking gate)

- **Fixture:** two synthetic users with identical names, entities, file hashes, calendars and query texts.
- **For every API route and every retriever:**
  - (a) A's session requesting B's IDs → 404;
  - (b) A's retrieval never returns B's canonical IDs from PostgreSQL, Chroma or Neo4j;
  - (c) Redis keys and object paths are namespaced;
  - (d) an RLS bypass attempt with a missing `app.user_id` fails closed;
  - (e) the extension token for A cannot submit for B.
- The suite is generated from the OpenAPI route list, so new routes are covered automatically.

---

## 27. Observability and Operations

### 27.1 Logs

- **Format:** structlog JSON with `ts`, `level`, `service`, `trace_id`, `span_id`, `user_hash` (HMAC of `user_id`), `event`, `code`, `latency_ms`, `config_version`.
- **Redaction processor:** drops keys in the content deny-list (`text`, `body`, `excerpt`, `prompt`, `completion`, `title`, `url` → hashed) and scans for emails and tokens.
- **Retention:** 14 days.
- **Canary tests:** planted strings must never appear in logs.

### 27.2 Metrics (Prometheus names, initial)

| Group | Metrics |
|---|---|
| Ingestion / sync | `ingest_jobs_total{status}`, `ingest_latency_seconds`, `sync_lag_seconds{provider}`, `sync_errors_total{provider,class}`, `webhook_received_total{provider,verified}`, `channel_expiring{provider}` |
| Pipeline health | `outbox_backlog`, `outbox_publish_latency_seconds`, `projection_lag_seconds{store}`, `projection_failures_total{store}`, `reconciliation_drift_ratio{store}`, `dead_letters_open` |
| LLM | `llm_requests_total{task,model,status}`, `llm_latency_seconds{task}`, `llm_tokens_total{task,dir}`, `llm_cost_usd_total{model}`, `structured_output_repairs_total`, `circuit_open{provider}` |
| Retrieval / grounding | `retrieval_candidates_blocked_total{reason}`, `grounding_failures_total`, `abstentions_total{reason}`, `injection_flags_total{source_type}` |
| Proactivity funnel | `needs_detected_total{type}`, `suggestions_total{status,reason}`, `notifications_total{channel,status}`, `interruptions_per_user_day` |
| Actions | `actions_total{type,status}`, `action_verification_failures_total`, `undo_total` |
| API | `http_requests_total{route,status}`, `http_latency_seconds{route}` (p95 dashboards vs the spec §16.1 targets) |

### 27.3 Traces

- **OpenTelemetry spans:** `api → orchestrator.node → tool → db/chroma/neo4j/llm`.
- **Langfuse** receives the LLM I/O:
  - for `data_class = synthetic`, the full prompt/response;
  - for `real`, metadata only by default (model, tokens, latency, evidence IDs). Full text requires a per-incident, time-boxed support grant (spec §14.1).

### 27.4 Dashboards and alerts

- **Dashboards:** service health; pipeline (outbox, projections, dead letters); connectors; LLM cost/latency; proactivity funnel; pilot SLO.
- **Alerts (pilot hours):**
  - API 5xx > 2% over 5 min;
  - p95 latency above the spec target for 15 min;
  - outbox backlog > 1,000 or age > 5 min;
  - projection lag > 15 min;
  - reconciliation found orphaned deleted data (**page immediately**);
  - isolation canary failure (**page**);
  - disk > 80%;
  - backup failure;
  - channel renewal failure.

### 27.5 Degraded modes (spec §16.3, §19)

| Failure | Degraded behaviour | User-visible |
|---|---|---|
| Neo4j down | Graph retriever off; projections queued | "Relationship view temporarily unavailable" |
| Champion LLM down | Approved fallback for R0/R1 tasks; extraction queue paused | Status banner |
| Connector provider outage | Sync paused with backoff; stale-data labels | Source status "delayed" |
| External notification failure | In-app only | None beyond the feed |
| Action provider failure | Actions disabled; Observe/Suggest/Draft continue | "Actions unavailable" |

### 27.6 Operations

- **Runbooks** (`docs/runbooks/`): deploy, rollback, restore, key rotation, incident, dead-letter triage, channel renewal failure, deletion failure, pilot onboarding/offboarding.
- **Pilot on-call:** rotating team member during declared pilot hours (e.g. 09:00–22:00 local).

---

## 28. Deployment Environments and Costs

### 28.1 Environments

| Environment | Purpose | Data | Providers | Hosting |
|---|---|---|---|---|
| Local | Development | Synthetic worlds; developer's own synthetic user | Mock providers; polling (no public URL) | Docker Compose on laptops (16 GB RAM recommended; Neo4j/Chroma profiles optional) |
| Test (CI) | Automated tests | Fixtures | Mock providers | GitHub Actions + testcontainers |
| Staging | Integration with real providers | Synthetic Google test accounts (team-created) | Real Google/GitHub test apps; public TLS webhooks | VM (compose project `staging`) |
| Demo | Final demonstrations | Synthetic world snapshot | **Offline synthetic path**: fixtures instead of connectors (spec §16.3 requires an offline synthetic demo path) | Same VM (`demo` profile), plus a laptop fallback image |
| Final evaluation | Frozen runs | Locked test worlds (restricted) | Mock providers only (deterministic) | Isolated compose project with frozen image digests |
| Pilot (production) | 5–10 consented users | Real, consented | Real providers (D-04) | VM (compose project `pilot`), **separate database and credentials from staging**; ideally a separate VM |

### 28.2 Required accounts and credentials

- **GitHub:** the organization; a GitHub App (staging + pilot).
- **Google Cloud:** two projects (dev/staging and pilot) with OAuth consent screens, Pub/Sub topics, the Calendar/Gmail/Drive/Tasks/People APIs, and a Picker API key.
- **Atlassian:** a developer app, only if Jira is built.
- **Infrastructure:** a domain and DNS; a VM provider; an on-demand GPU provider (D-05).
- **Services:** the LLM provider account(s) approved under D-01; an email provider (if the digest is chosen, D-18).
- **Extension:** a Chrome Web Store developer account (one-time fee), or unlisted/unpacked distribution for the pilot.
- **Backups:** a bucket with separate credentials.

### 28.3 Approximate cost categories (estimates to confirm at D-05; not quotes)

| Category | Driver | Rough monthly range |
|---|---|---|
| VM (8 vCPU, 32 GB, 200 GB SSD) | Staging + pilot | ~US$30–90 (depends on provider) |
| On-demand GPU | Model scorecards, optional local-model runs | ~US$0–100 (hourly rental for experiments only) |
| Hosted LLM usage | Development, evaluation runs (4 conditions × ~260 cases × repeats), pilot | ~US$20–200 (model-dependent; tracked by E28 with a budget alert) |
| Object storage + backups | Uploads, backups | ~US$1–10 |
| Domain | TLS endpoints | ~US$1–2 (annual fee amortized) |
| Email provider | Digest | Free tier likely sufficient |
| Google Cloud APIs / Pub/Sub | Push, API calls | Expected to stay within free quotas at pilot scale (verify in the console) |
| Chrome Web Store | Extension distribution | One-time registration fee |

**Total expected:** ~US$60–400/month, with LLM usage the most variable item. A budget alert at 80% of the approved monthly budget is REQUIRES TEAM APPROVAL.

### 28.4 Backup and recovery

§21.4. The restore drill before the pilot (W25) is a Gate 5 criterion.

---

## 29. Work-Breakdown Structure

Format per story: `ID — deliverable — owner — phase — depends on`.

- Every story's GitHub issue must carry acceptance criteria copied from the referenced section.
- Epics map to MoSCoW tiers: **[M]** Must, **[S]** Should, **[C]** Could, **[I]** Infrastructure/evaluation (required for the research claim).

**EP01 Foundations and DevEx [I]**

- 01.1 — Monorepo skeleton per §25.1; uv/pnpm workspaces — P4 — W1 — none
- 01.2 — Compose `local` profile (PG, Redis, Chroma, Neo4j optional, MinIO, Langfuse, Caddy) — P4 — W1 — 01.1
- 01.3 — CI pipeline §26.5 (lint, unit, drift, isolation stub) — P4 — W1–W2 — 01.1
- 01.4 — Observability skeleton (structlog, OTel, Prometheus, Grafana) — P4 — W2 — 01.2
- 01.5 — `Clock` abstraction + lint rule; config loader (`config_versions` seed) — P2 — W2 — 01.1

**EP02 Contracts and Schema v1 [I]**

- 02.1 — Migration 0001: §11.3–§11.6, §11.13 core tables, enums, RLS policies, roles — P1 — W2 — V1.1-06 approval
- 02.2 — Outbox table + relay + consumer framework + `projection_status` — P1 — W2–W3 — 02.1
- 02.3 — `contracts-py` v1 (API DTOs, event envelope, evidence package, handoffs) + TS generation — P2 — W2–W3 — 01.1
- 02.4 — `retrieval_eligibility()` SQL function + tests per clause — P1 — W3 — 02.1
- 02.5 — `ext-contract 1.0.0` JSON Schemas + fixtures — P4 — W4 — 02.3, V1.1-08

**EP03 Auth, Consent and Policy [M]**

- 03.1 — Email/password + Google Sign-In; sessions; CSRF; reauth — P4 — W2–W3 — 02.1
- 03.2 — Consent service + onboarding consent screens (API) — P4 — W3 — 03.1
- 03.3 — Policy Enforcer (`can_collect/use/act`, RLS context) — P4 — W3 — 02.4
- 03.4 — Isolation suite generator (§26.6), blocking in CI — P4 — W4 — 03.3

**EP04 Upload and Parsing [M]**

- 04.1 — Upload API (validation, hash, dedupe, MinIO, replace) — P1 — W3 — 02.1
- 04.2 — PDF/DOCX/TXT/MD parsing + language ID + limits — P1 — W3–W4 — 04.1
- 04.3 — Ingestion status + SSE progress — P1 — W4 — 04.2
- 04.4 — OCR path (OCRmyPDF, confidences, low-confidence verification flag) — P1 — W22 (earlier if the real documents need it) — 04.2

**EP05 Chunking, Embeddings and Chroma [M]**

- 05.1 — Chunker (deterministic IDs) — P1 — W4 — 04.2
- 05.2 — Embedding server + per-user collections + projector — P1 — W4–W5 — 02.2
- 05.3 — Searchable-state rule; re-embed migration command — P1 — W6 — 05.2

**EP06 Extraction [M]**

- 06.1 — Deterministic extractors (dates, deadlines, codes, emails) — P1 — W4 — 04.2
- 06.2 — LLM extraction schemas (claims, entities, commitments) + span validation + repair — P1/P2 — W5–W7 — 08.1
- 06.3 — Extraction gold set v1 (dev) + E02 scorer — P3 — W6 — 23.2

**EP07 World-State [M]**

- 07.1 — Facts/versions writer; predicate vocabulary; claim keys — P1 — W5–W6 — 02.1, 06.2
- 07.2 — Conflict algorithm §12.3 + selection reasons — P1 — W7–W8 — 07.1, V1.1-04
- 07.3 — Lifecycle, staleness, expiry jobs; memory_items registry — P1 — W8–W9 — 07.1
- 07.4 — Correction API + dependents invalidation — P1 — W8 — 07.2, 18.1

**EP08 LLM Gateway and Models [I]**

- 08.1 — Gateway: adapters, data policy, retries, repair, circuit breaker, accounting — P2 — W2–W3 — D-01 (synthetic policy)
- 08.2 — Hardware profile + model shortlist + scorecards on RPWC (Gate 2) — P2 — W3–W8 — 08.1, 23.1
- 08.3 — Model registry + provisional champion/fallback — P2 — W9 — 08.2

**EP09 Retrieval and Evidence [M]**

- 09.1 — Structured + keyword + semantic retrievers + RRF + revalidation — P2 — W5–W7 — 05.2, 02.4
- 09.2 — Evidence package, slot sufficiency (rules) — P2 — W6–W7 — 09.1
- 09.3 — Grounding check (deterministic + judge) — P2 — W7–W8 — 09.2
- 09.4 — Graph retriever + path explanations — P2 — W12–W13 — 13.3
- 09.5 — Why / Why-not rendering from components — P2 — W13–W14 — 17.2 (v0)

**EP10 Agent Runtime [M]**

- 10.1 — Orchestrator graph + limits + checkpoints + condition flags A–D — P2 — W5–W8 — 02.3, 08.1
- 10.2 — Memory Agent subgraph — P2 — W6–W8 — 09.2
- 10.3 — Planning Agent subgraph — P2 — W16–W18 — 15.1
- 10.4 — Interrupt/confirmation mechanism (used by plans, then actions) — P2 — W17 — 10.1

**EP11 Connector SDK and Calendar Read [M]**

- 11.1 — SDK + token vault + cursor/job/failure model + status API — P4 — W4–W5 — 02.1, V1.1-12
- 11.2 — Mock providers (Calendar first) — P4 — W4–W5 — 23.2
- 11.3 — Calendar read connector (selection, full/incremental, recurrence, polling) — P4 — W6–W8 — 11.1
- 11.4 — Disconnect choices (V1.1-01) — P4 — W8 — 11.1, V1.1-01

**EP12 Drive, Gmail and Webhooks [M]**

- 12.1 — Webhook receiver + channel renewal scheduler + Caddy public endpoint (staging) — P4 — W10 — 11.1
- 12.2 — Drive (`drive.file` + Picker, export, versions, changes.watch) — P4 — W10–W12 — 12.1
- 12.3 — Gmail (labels, history, Pub/Sub, stripping, quota) — P4 — W11–W14 — 12.1, D-04
- 12.4 — Calendar push (`events.watch`) — P4 — W10 — 12.1

**EP13 Identity and Graph [M]**

- 13.1 — Identity service (blocking, features, score, per-source policy, review queue, unmerge) — P1 — W10–W12 — 07.1, V1.1-05
- 13.2 — Identity gold set + E04 scorer — P3 — W9–W10 — 23.2
- 13.3 — Neo4j projector + ontology + backfill — P1 — W11–W12 — 02.2
- 13.4 — Reconciliation jobs (Chroma + Neo4j) — P1 — W13 — 13.3

**EP14 Primary Workflow [M]**

- 14.1 — Meeting resolution + previous-meeting window + change detection — P2 — W12–W13 — 07.2, 11.3
- 14.2 — Commitment extraction + commitments table — P1 — W12–W13 — 06.2
- 14.3 — Brief generation + schema validator + grounding — P2 — W13–W14 — 10.2, 09.3
- 14.4 — Brief UI + Prepare-me + outdated handling — P3 — W13–W15 — 14.3
- 14.5 — Meeting evaluation set + E21 scorer; **Gate 4 demo** — P3 — W14–W15 — 23.3

**EP15 Goals and Planning [M/S]**

- 15.1 — Goal service, milestones, checkpoints, state machine — P2 — W16–W17 — 02.1
- 15.2 — Availability + constraint scheduler + conflict detector — P2 — W17–W18 — 15.1, 11.3
- 15.3 — Plan proposal + acceptance UI — P3 — W18–W19 — 10.3
- 15.4 — Drift detection + check-in (Should) — P2 — W19–W20 — 16.2
- 15.5 — Typed onboarding interview (5–10 questions → confirmed facts/goals) — P3 — W19–W20 — 07.1

**EP16 Behaviour Services [S]**

- 16.1 — Event normalization + activity events — P1 — W14–W15 — 02.2
- 16.2 — Feature service (catalogue §8.3) — P2 — W16–W17 — 16.1
- 16.3 — Profile service (observations, lifecycle, correction, suppression) — P2 — W17–W19 — 16.2, V1.1-09
- 16.4 — Observation UI (transparency, correct, delete) — P3 — W19–W20 — 16.3

**EP17 Proactivity and Notifications [M]**

- 17.1 — v0 (MVP 1): one suggestion per session, suggest-now, history, fewer-suggestions — P2/P3 — W7–W9 — 10.1
- 17.2 — Need Detector full catalogue + records — P2 — W16–W18 — 16.2, V1.1-10
- 17.3 — Suggestion generator/ranker (P-score, components, runner-up) — P2 — W17–W19 — 17.2
- 17.4 — Timing Engine + delivery gates + scheduled notifications + cancellation — P2 — W18–W20 — 17.3
- 17.5 — Insight feed, modes, quiet hours, email digest (D-18) — P3 — W18–W20 — 17.4

**EP18 Feedback Loop [M/S]**

- 18.1 — Typed feedback API + events + handlers (correct, delete, confirm, suggestion outcomes) — P2 — W6–W8 — 02.1, V1.1-11
- 18.2 — Retrieval reranking (Should) — P2 — W12–W13 — 18.1, 09.1
- 18.3 — Trust ratings + aggregates (Should) — P2 — W12 — 18.1

**EP19 Actions and Tasks [S]**

- 19.1 — Tasks read connector (polling) — P4 — W17–W18 — 11.1, D-07
- 19.2 — Action executor (lifecycle, binding, revalidation, verification, undo, stop-all) — P2 — W21–W23 — 10.4, D-13
- 19.3 — Calendar write + Tasks write adapters — P4 — W21–W23 — 19.2
- 19.4 — Action preview/confirm/history UI — P3 — W22–W23 — 19.2

**EP20 Deletion, Retention, Export, Audit [M]**

- 20.1 — Audit log (hash chain) — P4 — W2–W3 — 02.1
- 20.2 — Deletion orchestrator: item and document scopes (MVP 1) — P1 — W7–W9 — 02.2
- 20.3 — Source/period/all/account scopes + verification + tombstones — P1/P4 — W14–W16 — 20.2
- 20.4 — Retention jobs (D-09) — P4 — W23 — D-09
- 20.5 — Export ZIP — P4 — W22–W23 — 20.1

**EP21 Web App UX [M]**

- 21.1 — App shell, auth, onboarding flow, demo-data mode — P3 — W3–W5
- 21.2 — Upload UX + status; connections UX (calendar wizard, disconnect choices) — P3 — W5–W7
- 21.3 — Chat with streaming + citations + evidence panel — P3 — W6–W8
- 21.4 — Memory view (facts with versions, correction, delete, filters, tags) — P3 — W8–W9
- 21.5 — Suggestion card + history + feedback controls — P3 — W8–W9
- 21.6 — Settings (privacy toggles, modes, quiet hours, delete-all) — P3 — W9
- 21.7 — Internal evaluation view — P3 — W9–W10
- 21.8 — Mobile-responsive pass (Could-trim candidate) — P3 — W20

**EP22 Browser Extension [C → approved workstream, V1.1-08]**

- 22.1 — Phase 0: contract, fixtures, mock backend, acceptance tests — P4 — W4–W5 — 02.5
- 22.2 — Phases 1–2: basic collection, sign-in, privacy levels, controls — P4 — W6–W11 — 22.1
- 22.3 — Phases 3–4: measurement, dedupe, scoring — P4 — W12–W17 — 22.2
- 22.4 — Backend `/ext/v1` implementation + processing path — P4/P1 — W18–W21 — 02.5, 07.1
- 22.5 — Integration (Phases 5–6 live) — P4 — W22–W24 — 22.4
- 22.6 — Phases 7–9: identity/evidence, deletion/disconnect, hardening — P4 — W24–W26 — 22.5, 13.1, 20.3

**EP23 Datasets and Annotation [I]**

- 23.1 — RPWC audit + fixture conversion (model-selection set) — P3/P1 — W2–W4
- 23.2 — World generator + dev world 1 + extraction gold — P3 — W3–W6
- 23.3 — Dev world 2 + identity gold + meeting cases — P3 — W7–W10
- 23.4 — Validation worlds ×2 — P3 — W11–W14
- 23.5 — Locked test worlds ×3 (authored with the supervisor; sealed) — P3 + supervisor — W14–W18
- 23.6 — Annotation handbook + double annotation + adjudication — P3 — W5, then ongoing
- 23.7 — Pilot instruments (surveys, SUS, task scripts), consent texts — P3 — W20–W24

**EP24 Evaluation and Experiments [I]**

- 24.1 — Harness core (case schema, runner, conditions, results tables) — P3 — W2–W6
- 24.2 — Scorers E01–E15 — P3/P1/P2 — W6–W14
- 24.3 — Proactive stage scorers E17–E20 + simulated clock replay — P3/P2 — W16–W20
- 24.4 — Calibration on validation; pre-registration — P2/P3 — W24–W26
- 24.5 — Freeze (Gate 6) — all — W27
- 24.6 — Final runs, blinded human judging, statistics, counterfactual audit — P3/P2 — W28–W31
- 24.7 — Report chapters + figures — all — W31–W34

**EP25 Security Hardening, Pilot Readiness, Operations [M]**

- 25.1 — Threat-model review; injection suite; redaction canaries — P4 — W10, W20
- 25.2 — Backups + restore drill; runbooks; alerts — P4 — W22–W25
- 25.3 — Load test (5 concurrent); failure-recovery drills — P4 — W25
- 25.4 — Pilot environment, OAuth publishing (D-04), onboarding of 5–10 users — P4/P3 — W25–W27
- 25.5 — **Gate 5 review** — all — W26

**EP26 Demonstration Workflows [S]**

- 26.1 — Contradiction review UI — P3 — W14
- 26.2 — Commitment tracking — P1/P3 — W18–W19
- 26.3 — Daily briefing — P2/P3 — W20
- 26.4 — Catch-up — P2/P3 — W23
- 26.5 — Research discovery (Should) — P2 — W29–W30 (cut candidate)

**EP27 Optional / Should connectors and later work [S/C]**

- 27.1 — GitHub App connector — P4 — W18–W20 — D-08
- 27.2 — Contacts enrichment — P4 — W16 — D-08
- 27.3 — Jira — P4 — W23 — D-08 (cut candidate)
- 27.4 — Local-model mode UX (Should, outside the claim) — P2 — W30 (cut candidate)
- 27.5 — Learned models (exploratory) — P2 — W20+ (admission W26)

---

## 30. Dependency Graph and Critical Path

### 30.1 Epic dependency graph

```mermaid
flowchart LR
  EP01[EP01 Foundations] --> EP02[EP02 Contracts+Schema]
  EP02 --> EP03[EP03 Auth/Policy]
  EP02 --> EP04[EP04 Upload/Parse]
  EP04 --> EP05[EP05 Embeddings/Chroma]
  EP04 --> EP06[EP06 Extraction]
  EP08[EP08 LLM Gateway] --> EP06
  EP06 --> EP07[EP07 World-State]
  EP05 --> EP09[EP09 Retrieval/Evidence]
  EP07 --> EP09
  EP09 --> EP10[EP10 Agents]
  EP03 --> EP11[EP11 SDK+Calendar]
  EP11 --> EP12[EP12 Drive/Gmail]
  EP07 --> EP13[EP13 Identity+Graph]
  EP10 --> EP14[EP14 Primary workflow]
  EP12 --> EP14
  EP13 --> EP14
  EP14 -->|Gate 4| EP15[EP15 Planning]
  EP16[EP16 Behaviour] --> EP17[EP17 Proactivity]
  EP15 --> EP17
  EP17 --> EP19[EP19 Actions]
  EP10 --> EP18[EP18 Feedback]
  EP02 --> EP22[EP22 Extension]
  EP22 -->|integration W22| EP25[EP25 Pilot readiness]
  EP19 --> EP25
  EP23[EP23 Datasets] --> EP24[EP24 Evaluation]
  EP17 --> EP24
  EP25 -->|Gate 5| FREEZE{{Gate 6 Freeze W27}}
  EP24 --> FREEZE
  FREEZE --> FINAL[Gate 7 Final eval + Gate 8 Demo]
```

### 30.2 Critical path (longest chain; slack ≈ 1 week)

1. EP02 schema/contracts (W2–W3)
2. EP04/EP06 ingest + extraction (W3–W7)
3. EP07 world-state + conflicts (W5–W9)
4. EP09 retrieval/evidence (W5–W8)
5. EP10 Orchestrator + Memory Agent (W5–W8)
6. EP12 Gmail/Drive (W10–W14) ∥ EP13 identity + graph (W10–W13)
7. EP14 primary workflow (W12–W15, **Gate 4**)
8. EP15 planning (W16–W19) ∥ EP16 behaviour (W14–W19)
9. EP17 proactivity (W16–W20)
10. EP24.4 calibration (W24–W26)
11. **Freeze W27**
12. Final evaluation (W28–W31)
13. Report/demo (W31–W34)

**Dataset critical path (must not slip):** locked test worlds sealed by **W18**, validation worlds by **W14**. Otherwise calibration and the final evaluation slide.

### 30.3 Timeline (Gantt)

```mermaid
gantt
  dateFormat  YYYY-MM-DD
  axisFormat  %d %b
  title Autonoetic plan (relative weeks; W1 = approval week)
  section Phase 0
  Foundations+contracts        :p0, 2026-10-05, 14d
  section MVP 1
  Ingest/extract/world-state   :m1a, after p0, 49d
  Retrieval+agents+chat        :m1b, 2026-11-02, 28d
  Calendar read                :m1c, 2026-11-09, 21d
  section MVP 2
  Gmail/Drive/webhooks         :m2a, 2026-12-07, 35d
  Identity+Neo4j               :m2b, 2026-12-07, 28d
  Primary workflow (Gate 4)    :crit, m2c, 2026-12-28, 21d
  section MVP 3
  Planning+behaviour           :m3a, 2027-01-18, 42d
  Proactivity pipeline         :crit, m3b, 2027-01-18, 35d
  section MVP 4
  Actions+Tasks write          :m4a, 2027-03-01, 21d
  Extension integration        :m4b, 2027-03-01, 21d
  Calibration (validation)     :crit, m4c, 2027-03-15, 21d
  section MVP 5
  Freeze (Gate 6)              :milestone, fz, 2027-04-05, 0d
  Pilot                        :m5a, 2027-04-05, 35d
  Final evaluation             :crit, m5b, 2027-04-12, 28d
  Report + demo                :m5c, 2027-05-03, 28d
  section Datasets
  RPWC audit + dev worlds      :d1, 2026-10-12, 63d
  Validation worlds            :d2, 2026-12-14, 28d
  Locked test worlds (sealed)  :crit, d3, 2027-01-04, 35d
  section Extension
  Phases 0-4 vs mock           :e1, 2026-10-26, 98d
  Backend ext API              :e2, 2027-02-01, 28d
```

The Gantt uses **illustrative dates**, assuming W1 = 5 Oct 2026. Real dates are OPEN (spec §22.1); shift the whole chart when W1 is known.

### 30.4 Mockable dependencies and early contract freezes

| Dependency | Mock | Contract freeze |
|---|---|---|
| Google/GitHub providers | `tools/mock-providers` | Connector SDK W4 |
| LLM | Stub model + cassettes | Gateway interface W3 |
| Neo4j | Capability flag off; PostgreSQL traversal fallback | Outbox envelope W2 |
| Extension ↔ backend | `mock-ext-backend` | `ext-contract 1.0.0` W4 |
| Frontend ↔ API | Generated client + MSW mocks | API v1 W3 (additive after) |
| Agents ↔ services | Tool interfaces | Handoffs + evidence package W5 |
| Evaluation ↔ system | Case schema | W6 |
| Behaviour | Activity event schema | W14 |
| Proactivity | need/timing/suggestion records | W16 |
| Actions | Action payload schemas | W20 |

**Key milestones:** browser-extension integration point **W22**; later model start **W20**; calibration **W24–W26**; **final configuration freeze W27**.

---

## 31. Proposed MVP Mapping

### 31.1 Differences from the legacy roadmap (shown, not hidden)

| Legacy placement | Proposed | Justification |
|---|---|---|
| Orchestrator/agents first in MVP 3 | Orchestrator + Memory Agent from MVP 1 (as the query pipeline); Planning Agent MVP 3 | The three agents remain; the MVP 1 query pipeline (legacy MVP 1 plan §4.1) is implemented *as* the Orchestrator/Memory graph, to avoid a rewrite |
| No Gmail/Drive in the roadmap | Gmail + Drive in MVP 2 | Spec §6 makes them Must; the primary workflow needs them; Gate 4 needs one complete cross-source workflow |
| Primary workflow absent | MVP 2 (Gate 4) | Spec §18 mid-defense requirement |
| OCR in MVP 4 | MVP 4 (story 04.4 may move earlier if pilot documents need it) | Unchanged; flexible |
| Voice onboarding MVP 3 | Typed onboarding MVP 3 | Spec excludes voice (X-02) |
| Full evaluation in months 9–10 | Freeze W27, final evaluation W28–W31 within ~8 months | `CONTEXT.md` fixes ~8 months for the whole sequence |
| Reflection engine, learning-style modelling (MVP 4, Should) | Weekly reflection = a variant of the daily briefing (cut candidate); learning style = explicit format preference + observations only | Behaviour-modelling limits (spec §5.4); capacity |
| Behaviour profile (MVP 4) | Behaviour services from MVP 3 (needed by timing and planning) | Dependency order |
| Emotion detection (Could) | Excluded | X-11 |

### 31.2 MVP cards

**MVP 1 — Grounded Memory (W3–W9)**

- **Research claim:** persistent evidence-backed memory answers personal questions more correctly than A/B on single- and cross-document cases (early signal, not final).
- **User-visible outcome:** sign up; upload documents; connect Calendar (read); ask cited questions; see and correct/delete what the AI knows; receive one grounded suggestion per session and give feedback; settings/privacy; delete data; demo-data mode.
- **Components:** C01–C04, C08–C11, C13 (basic conflicts), C14, C16–C19 (Orchestrator + Memory), C23–C26 v0, C28, C29 (item/doc), C31, C32.
- **Data:** RPWC (audited), dev world 1, extraction gold v1.
- **Integrations:** uploads, Google Calendar read (polling).
- **Evaluation:** E01, E02, E03, E06, E08, E12 (item/document), E13, E29; conditions A/B/C runnable.
- **Acceptance (evidence):**
  - ≥ 90% of sampled answers traceable (legacy MVP 1; E08 on dev world);
  - isolation suite 100%;
  - deletion verification 0 residue;
  - simple-answer latency p95 recorded against both the < 10 s spec target and the < 5 s internal target;
  - feedback events recorded for 100% of suggestion interactions.
- **Demo:** synthetic student uploads a syllabus v1 then v2 → asks "when is the exam?" → v2 date with citation; corrects a fact; deletes a document and shows it is gone from the answer.
- **Exit gate:** Gate 2 feasibility evidence (hardware profile, model shortlist, Calendar proof, extraction proof, canonical DB proof) + MVP 1 acceptance.
- **Deferred:** Gmail/Drive, graph, identity service, reranking.
- **Risks:** the scope of the MVP 1 UX surface (legacy expansion) → cut order: mobile pass, tags, email digest, full-text search UI.
- **Parallel streams:** P1 ingest/extraction/world-state; P2 gateway/retrieval/agents; P3 web app + harness + dev world; P4 auth/policy/SDK/Calendar + extension Phase 0.

**MVP 2 — World Model and Primary Workflow (W10–W15)**

- **Research claim:** maintained temporal state + identity + graph improves cross-source contextual correctness (C vs B) — first validation-set measurement.
- **User-visible outcome:** connect Drive (picked files) and Gmail (labels); "Prepare me" meeting briefs with changes, commitments and conflicts; identity review; Why/Why-not; trust and relevance feedback affecting ranking; contradiction review.
- **Components:** C07, C12, C13 (full), C14/C15 (Neo4j + reconciliation), C16 (hybrid + graph), C17 (explanations), C18 reranking/trust, C06 Drive/Gmail, EP14.
- **Data:** dev world 2, identity gold, meeting cases, validation worlds (by W14).
- **Evaluation:** E04, E05, E09, E10, E11, E15, E21 on validation.
- **Acceptance:**
  - end-to-end brief on validation scenarios with grounding ≥ 90%;
  - permission counterfactual pairs 0 violations;
  - false merges ≤ 2%;
  - forgetting tests pass;
  - Neo4j-down scenario degrades gracefully.
- **Demo / Gate 4 mid-defense:** a meeting with the supervisor where the deadline changed in email vs syllabus → the brief shows the current deadline, the change, the commitment "send Chapter 3 by Friday", and the conflict question — every item with a citation.
- **Deferred:** planning, proactivity pipeline beyond v0.
- **Risks:** Gmail restricted-scope constraints (D-04); extraction quality on email.
- **Parallel streams:** P1 identity/graph; P2 hybrid retrieval, brief workflow; P3 brief/memory UI + datasets; P4 Drive/Gmail/webhooks + extension Phases 1–2.

**MVP 3 — Planning and Proactivity (W16–W21)**

- **Research claim:** separate need/timing/suggestion stages detect needs before the user asks, with acceptable burden (D vs C) — validation measurement.
- **User-visible outcome:** goals/milestones with confirmed completion conditions; weekly plan proposals with explanations; accept/edit sessions; drift check-ins; conflicts; the insight feed with modes and quiet hours; daily briefing; commitment tracking; typed onboarding interview; observation transparency.
- **Components:** C19 Planning Agent, C36, C20–C22, C23–C26 full, EP26 (daily, commitments), Tasks read, GitHub/Contacts (D-08).
- **Data:** proactive cases in dev/validation; locked test sealed (W18).
- **Evaluation:** E17–E20, E22, E23 on validation.
- **Acceptance:**
  - need F1 and timing measured on validation (targets are provisional; missing a target is recorded, not hidden);
  - 0 notifications in quiet hours;
  - duplicate rate ≤ 5%;
  - all suggestions cite evidence.
- **Demo:** a deadline moves earlier → a plan proposal at the next planning window with sessions in the user's evening window; the runner-up explained; the user accepts 2 of 3.
- **Deferred:** actions, catch-up, adaptive timing learned from receptiveness (rules only).
- **Risks:** proactive gold labels are subjective → double annotation; the timing rule baseline may be weak.

**MVP 4 — Actions, Extension and Pilot Readiness (W22–W26)**

- **Research claim:** safe bounded action and privacy controls hold under test (safety claim).
- **User-visible outcome:** confirmed calendar/task actions with preview, undo and history; catch-up summary; OCR uploads; browser extension connected (independent evaluation); export; full disconnect options; retention jobs.
- **Components:** C27, C30, C34/C35 integration, C09 OCR, EP20/EP25.
- **Evaluation:** E25, E12 (all scopes), E26, E27, E29, E31; **calibration on validation (W24–W26)**; pre-registration.
- **Acceptance / Gate 5:**
  - consent flows;
  - security review done;
  - restore drill passed;
  - load test at 5 concurrent users meets p95 targets or has recorded deviations;
  - incident runbook;
  - action suite 0 unconfirmed writes;
  - extension acceptance criteria (ext §24).
- **Demo:** accept a planned session → preview "Create event 20:00–21:30 'Chapter 3'" → confirm → verify → undo.
- **Deferred:** research discovery, local mode.
- **Risks:** extension integration slip → the extension is excluded from the pilot (it is outside the claim).

**MVP 5 — Freeze, Pilot and Final Evaluation (W27–W34)**

- **Research claim:** the final four-condition comparison on the locked test; pilot usefulness, trust and burden.
- **User-visible outcome:** stable system for 5–10 pilot users; consolidated evaluation dashboard; optional research discovery and local mode (Should, cut-first).
- **Evaluation:** E07, E14, E16, E19, E20, E24, E30 final; statistics; failure analysis.
- **Acceptance / Gates 6–8:**
  - freeze record;
  - `is_final` runs complete for all conditions;
  - pilot ≥ 3 weeks with ≥ 5 users (or a documented shortfall);
  - report with limitations;
  - final demo with offline synthetic fallback.
- **Deferred to post-FYP:** learned models not admitted at W26; Meet/Teams; Jira if not built; unused Should items.

---

## 32. Four-Person Team Workstreams

| Person | Primary ownership | Secondary | Load notes |
|---|---|---|---|
| **P1 — Data and Memory** | Schema/migrations, ingestion, parsing/OCR, embeddings/Chroma, extraction, world-state/conflicts, identity, Neo4j, reconciliation, deletion core | Commitments; the backend side of extension processing | Heaviest in W2–W15; supports evaluation fixtures afterwards |
| **P2 — Agents and Reasoning** | LLM gateway/models, retrieval/evidence, three agents, planning tools, behaviour features/profile, proactivity, feedback/reranking, action executor | Calibration; counterfactual audit | Critical path owner from W5 onward |
| **P3 — Frontend, Datasets and Evaluation** | Web app, world generator, datasets/annotation, evaluation harness, pilot instruments, locked-test custodian (with the supervisor) | Onboarding interview; demo UX | Does not tune prompts/retrieval, to preserve independence |
| **P4 — Integrations, Extension, Infrastructure and Security** | Auth/policy/consent, connector SDK + all connectors, webhooks, browser extension, CI/CD, observability, security, backups, pilot ops | Export/retention | Extension ≈ 8 h/week W4–W21, full-time W22–W24 (D-15) |

**Pairing rules:**

- every contract (schemas, events, ext-contract) has two owners;
- every critical-path epic has a named backup (P1 ↔ P2 for world-state/retrieval, P3 ↔ P4 for the web app/connection UX);
- demo recordings at each gate reduce the bus factor (legacy risk register).

---

## 33. Risk and Contingency Plan

### 33.1 Top risks

| # | Risk | Probability | Impact | Mitigation | Trigger → response | Owner |
|---|---|---|---|---|---|---|
| R1 | Scope exceeds capacity | High | High | Evidence gates; cut order §33.2 | Gate slips > 1 week → apply the next cut level | Team |
| R2 | Gmail restricted-scope / Testing-mode friction | High | Medium | Label minimization; Internal app path; weekly reauth UX | Pilot users cannot connect → pilot runs on Calendar + Drive + uploads; Gmail evaluated on synthetic fixtures | P4 |
| R3 | Hardware unknown or insufficient for open models | Medium | High | Gate 2 profiling; hosted fallback for synthetic data; quantization | No GPU by W8 → hosted model (if D-01 allows) or smaller models; report | P2 |
| R4 | Locked-test leakage or late datasets | Medium | High | Custodian, sealed DVC remote, W18 deadline | Test not sealed by W18 → reduce to 2 test worlds; report reduced power | P3 |
| R5 | Weak proactive gold labels | Medium | Medium | Double annotation, adjudication, silence cases | κ < 0.6 → revise the handbook; report per-stage uncertainty | P3 |
| R6 | Extraction quality on email/transcripts | Medium | High | Deterministic extractors; span validation; gold set | F1 < 0.6 at W12 → narrow predicates; more human confirmation | P1 |
| R7 | Cross-user leak | Low | Critical | RLS, per-user collections, isolation suite blocking | Any failure → stop the release; incident process | P4 |
| R8 | Neo4j operational instability | Low | Medium | Capability flag; reconciliation | Repeated failures → PostgreSQL bounded traversal (spec contingency 5) | P1 |
| R9 | Extension integration slips | Medium | Low (outside the claim) | Mock-first; independent acceptance | Not ready by W24 → excluded from the pilot; evaluated standalone | P4 |
| R10 | Pilot recruitment/ethics delay | Medium | Medium | D-17 early; team dogfood | No approval by W24 → pilot with consented team members only; report | P3 |
| R11 | LLM cost overrun | Medium | Low | Accounting, budgets, caching, smaller models for judges | 80% budget alert → reduce repeats; cache results | P2 |
| R12 | Team availability (exams) | High | Medium | Buffer in the MVP 3/4 windows; bus-factor pairing | Member unavailable > 1 week → the backup takes the critical-path items | Team |
| R13 | Provider API/policy change | Low | Medium | Re-verify at W20; fixtures | Change detected → adapt the connector; synthetic fixtures for evaluation | P4 |

### 33.2 Contingency hierarchy (`CONTEXT.md` §21 order) mapped to features

| Level (preserve in order) | Features | Keep / Simplify / Defer / Post-FYP |
|---|---|---|
| 1 Core research claim and evaluability | Conditions A–D, locked test, freeze, harness, grounding measurement | **Keep** (never cut; spec §19.1) |
| 2 Memory, retrieval, evidence traceability | Upload + Calendar + (Drive/Gmail) ingestion; world-state; hybrid retrieval; citations; correction; deletion; isolation | **Keep**; simplify by using Gmail on synthetic fixtures only (R2) |
| 3 PWM / graph contribution | Identity service, Neo4j projection, graph retriever, path explanations, D−graph ablation | **Keep**; fallback: PostgreSQL traversal with the same ablation (spec contingency 5) |
| 4 Separate proactivity evaluation | Need/timing/suggestion records and scorers; gates; budgets | **Keep**; simplify timing to rules only |
| 5 Explainability and feedback loop | Why/Why-not, trust, reranking | Keep Why; **simplify** Why-not to the planning workflow only; reranking kept |
| 6 Goal planning and measurable progress | Goals, milestones, plans, checkpoints, drift, conflicts | Keep planning + checkpoints; **simplify** drift to the inactivity rule only |
| 7 Safe bounded automation | Calendar/task actions | **Simplify** to `tasks.create` + `calendar.create_event` only; **defer** further (Draft only) if Gate 5 at risk (spec contingency 7) |
| 8 Secondary integrations | Tasks read, GitHub, Contacts, Jira, extension in the pilot | **Defer**: Jira first, then GitHub, then Contacts; extension evaluated standalone |
| 9 Optional polish / stretch | Mobile pass, email digest, research discovery, local mode, catch-up, weekly reflection, learned models, graph visualization | **Post-FYP** first, in the listed order |

**Cut triggers:**

- Gate 4 late by > 2 weeks → cut levels 9 and 8.
- Gate 5 late by > 1 week → apply the level 7 simplification.
- Freeze at risk → drop level 5 simplifications' remaining work. Never touch level 1.

---

## 34. Definition of Done

| Level | Done when |
|---|---|
| Story | Code merged with tests (unit + integration where relevant); contracts regenerated; isolation suite green; logs redacted; metrics and traces emitted; docs/ADR updated if a decision changed; acceptance criteria demonstrated in staging |
| Epic | All stories done; the epic-level scenario test (§26.4 where applicable) passes; the runbook entry exists for new operational behaviour; the owner and backup have walked through it |
| Connector | SDK contract suite passes; fault scenarios (§26.4) pass on mock providers; staging sync with a test account verified; scopes reviewed; disconnect × 3 + deletion verified; the §14.15 facts re-checked |
| Workflow (evaluated) | Output schema validated; every item carries evidence IDs; the permission counterfactual passes; scorer implemented; validation metrics recorded in `eval_runs` |
| MVP | All MVP acceptance criteria evidenced (metrics stored, demo recorded, tests green); the risk register updated; deferred items listed with their tier |
| Gate | The spec §18 evidence artifacts exist and are linked in the gate review document; supervisor sign-off recorded in the decision register |
| Evaluation-ready | Config frozen; datasets versioned; scripts tagged; results reproducible from `eval_runs` in a clean environment |

---

## 35. Immediate Two-Week Plan (Phase 0)

**Precondition:** team review of this blueprint (target the first 2 days of W1) and recording of the §36 "before coding" decisions.

| Day(s) | P1 — Data and Memory | P2 — Agents and Reasoning | P3 — Frontend, Datasets and Evaluation | P4 — Integrations, Extension, Infrastructure |
|---|---|---|---|---|
| W1 D1–2 | Review §11/§12; draft migration 0001 | Review §7/§9; draft the gateway interface | Review §22/§23; draft the case schema | Review §14/§15/§21; set up the repo, CI and GitHub Projects from the §29 WBS |
| W1 D3–5 | Enums, RLS policies, roles; outbox table | `contracts-py` v1: handoffs, evidence package, event envelope | Next.js shell + auth pages against a mocked API; RPWC audit start (independent answer check, 25 questions) | Compose local stack; structlog/OTel skeleton; Google Cloud dev project + OAuth consent (Testing); Chroma/Neo4j containers |
| W2 D1–3 | Migration 0001 merged; `retrieval_eligibility()` + tests | Gateway with a hosted adapter (synthetic-only policy) + stub model; config loader + `Clock` | World-generator skeleton; RPWC audit complete (50); annotation handbook outline | Auth/session service; audit-log table; isolation-suite generator skeleton |
| W2 D4–5 | Outbox relay + projection framework (Chroma projector stub) | Hardware profiling script; model shortlist document | Harness runner skeleton writing `eval_runs`; RPWC → fixtures (with P1) | `ext-contract 1.0.0` draft (with the extension spec); mock-ext-backend skeleton; the D-04 path investigation |
| W2 end | **Phase 0 review:** schema v1 + contracts v1 frozen (additive-only after); Gate 1 evidence pack assembled (RQ, hypothesis, literature map from the research sheets, workflows, baselines, measures, thresholds, risk boundaries) for supervisor sign-off | | | |

**W2 outputs:**

- migration 0001;
- `contracts` v1;
- the running compose stack;
- CI with the isolation gate;
- RPWC audit report;
- hardware profile v1;
- model shortlist;
- the Gate 1 pack;
- GitHub epics EP01–EP27 created with stories for W3–W6;
- decision register entries recorded.

---

## 36. Approval Checklists

### 36.1 Architecture

- [ ] X-01: three agents as bounded LangGraph subgraphs; everything else deterministic services (D-02)
- [ ] PostgreSQL canonical + outbox; Chroma/Neo4j derived with revalidation (V1.1-07)
- [ ] Neo4j introduced at MVP 2 behind a capability flag, with the PostgreSQL fallback
- [ ] Celery + Redis broker with durable state in PostgreSQL (REC)
- [ ] LangGraph checkpoints in PostgreSQL (REC)
- [ ] Self-hosted Langfuse/GlitchTip for real data (REC)
- [ ] LLM gateway data policy (D-01)
- [ ] Behaviour as services, not an agent (V1.1-09)
- [ ] Proactivity stage separation and records (V1.1-10, V1.1-13)
- [ ] Action inventory and R-class treatment (D-13, X-17)

### 36.2 Schema

- [ ] V1.1-06 dimensions with R-V03 (stability without user_confirmed; separate `verification`)
- [ ] `claim_status` enum spelling (`pending_verification`) and invariants §12.1
- [ ] `retrieval_eligibility()` as the single decision point (R-V08)
- [ ] V1.1-01 fields: `connection_status`, `retained_data_policy`, `retrieval_blocked_reason` (+ R-V01, R-V09 naming)
- [ ] Controlled predicate vocabulary v1 (§11.14)
- [ ] Per-user Chroma collections; Neo4j isolation approach
- [ ] Retention schedule (D-09) — before the pilot
- [ ] Migration policy (§25.2)

### 36.3 Integration

- [ ] Connector SDK and shared lifecycle (V1.1-12)
- [ ] OAuth publishing path (D-04)
- [ ] Scope list per connector (§14.4–§14.12), incl. `drive.file` + Picker and Gmail label restriction
- [ ] Google Tasks tier (D-07); Should-connector selection (D-08)
- [ ] Meet/Teams deferral confirmed (X-07)
- [ ] `ext-contract 1.0.0` and compatibility policy; V1.1-02 consent flow (+ R-V02)
- [ ] Extension workstream formally admitted (V1.1-08); the extension spec committed and its checklist ticked

### 36.4 Evaluation

- [ ] Four conditions + ablations (incl. B′, D-20)
- [ ] Dataset partitions, world counts, locked-test custodian (A-05)
- [ ] Annotation handbook, κ targets, adjudication
- [ ] Evaluation specification catalogue §23.3 (targets as provisional)
- [ ] Statistical plan and pre-registration at W26
- [ ] Counterfactual audit as evaluation-only (D-10)
- [ ] Pilot protocol and ethics (D-11, D-17)
- [ ] Freeze procedure §23.6

---

## Closing Lists

### 1. Decisions that must be approved before coding (by end of W2)

1. **V1.1-06** schema dimensions and enums (with R-V03, R-V08) — blocks migration 0001.
2. **V1.1-07** canonical/projection contract and outbox envelope — blocks every write path.
3. **V1.1-01** disconnect states (with R-V01, R-V09) — the schema fields exist from migration 0001.
4. **V1.1-08** extension workstream admission + `ext-contract` versioning — before extension Phase 0 counts as project work.
5. **D-01 (synthetic part)** hosted-LLM use for synthetic data — blocks the gateway and Gate 2 scorecards.
6. **D-02** three-agent reading (X-01).
7. **V1.1-11** feedback taxonomy/precedence (needed by W5) and **V1.1-12** connector SDK (needed by W4) — earliest in the "approve early" set.
8. **D-17** ethics-process question raised with the supervisor (answer needed by W8 for the D-03 decision, by W24 for the pilot).
9. The authority-conflict resolutions X-02 to X-20 acknowledged (particularly X-03/X-04 pilot and real-data rules).

### 2. Work that can begin immediately using mocks/contracts

- Monorepo, CI, compose stack, observability skeleton (EP01).
- Auth/sessions, audit log, isolation-suite generator (EP03, EP20.1).
- LLM gateway with the stub model; hardware profiling; model shortlist (EP08).
- RPWC audit and fixture conversion; world generator; annotation handbook (EP23).
- Evaluation harness core and case schema (EP24.1).
- Web app shell with a generated client and mocked API (EP21.1).
- Mock providers (Calendar first) and connector SDK skeleton (EP11).
- Extension Phase 0: contract draft, fixtures, mock backend, acceptance tests (EP22.1) — subject to V1.1-08.
- Deterministic extractors and parsers (EP04, EP06.1).

### 3. Decisions that can safely wait

| Decision | Wait until |
|---|---|
| D-06 champion models | Provisional W9, frozen W27 |
| D-07 Tasks tier | W12 |
| D-08 Should-connector selection | W14 |
| D-10 counterfactual audit | W20 |
| D-11 pilot protocol | W20 |
| D-13 action inventory | W20 |
| D-16 research-discovery provider | W22 |
| D-18 notification channels | W18 |
| D-19 MatrAIx role | Any time before world generation v2 |
| D-20 recency baseline | W9 |
| D-21 Drive folder-level sync | Only if picked-file access proves insufficient |
| Web Push; local-model UX; learned-model admission | W26 |
| All numeric thresholds, weights, bands and decay durations | Stay PROVISIONAL until calibration W24–W26 |
| Extension implementation choices (ext §27) | P4 decides during extension Phases 0–1 |

### 4. Items that must be frozen before final evaluation (Gate 6, W27)

1. `config_versions`: all weights, thresholds, score bands, notification budgets, decay/staleness durations, identity thresholds per source, extension importance weights and lifecycle parameters.
2. `prompt_versions` for every task, including judge prompts.
3. `model_registry` champions and fallbacks (artifacts, revisions, quantization, engine, decoding, hardware profile).
4. Embedding model version and Chroma collection versions; reranker on/off.
5. Dataset versions: model-selection, development, validation, **locked test** (sealed), with checksums.
6. Evaluation scripts, scorers and statistics code (tag `eval-freeze-v1`); the pre-registered analysis plan.
7. Docker image digests and environment configuration of the final-evaluation environment.
8. The feature-flag state per experimental condition (A, B, B′, C, D and ablations).
9. The annotation handbook and rubric versions used for blinded human judging.
10. The pilot protocol, consent texts and instruments (frozen before pilot start).

*End of blueprint.*
