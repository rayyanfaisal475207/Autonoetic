# Autonoetic — Updated Final Implementation Plan

| Field | Value |
|---|---|
| Purpose | Authoritative implementation plan for architecture, data, models, MVP delivery, evaluation and operations |
| Delivery model | Pre-MVP readiness followed by five outcome-based MVPs |
| Team | Two-person FYP team (Zarsham Waleed and Muhammad Rayyan Faisal); internal assignment and capacity management remain team responsibilities |
| Primary product claim | A persistent, evidence-backed Personal World Model improves contextual correctness and proactive usefulness over a stateless assistant and conventional RAG |
| Numerical policy | Thresholds, weights, time windows, dataset counts within the specification's approved range and performance targets are provisional until validation; the selected configuration is frozen before held-out evaluation |

### Requirement classes

Numerical requirements fall into two classes:

- **Tunable configuration:** confidence thresholds, ranking weights, retention windows, dataset counts within the specification's approved range, latency objectives, notification budgets and model-selection targets are provisional. They are calibrated on development and validation data and frozen before held-out evaluation.
- **Safety invariants:** cross-user evidence leakage, unauthorized source use, unconfirmed external writes, confirmation-hash violations and retrievable residue after verified deletion have a required value of zero. These are blocking pass/fail requirements and are not relaxed through calibration.

### Workstream names

Responsibility labels identify technical domains rather than permanent people:

- **Data:** canonical data, ingestion, extraction, memory, identity, graph projections and deletion.
- **Intelligence:** retrieval, agent routing, planning, behaviour, proactivity, actions and model evaluation.
- **Experience:** frontend, consent and connection UX, datasets, annotation and human/pilot evaluation.
- **Platform:** authentication, policy enforcement, connector SDK, extension contract, deployment, security, backup and operations.

The team may remap people to these workstreams without changing the architecture.

This document is the working implementation authority for Autonoetic. It describes how the product will be built and evaluated. It is organized around deliverable MVP outcomes rather than weekly activity. Internal schema, API, model and dataset versions remain necessary for reproducibility, but proposal and decision-register codes are not used as project structure.

---

## Product Definition

Autonoetic is a privacy-aware personal AI assistant that maintains an evidence-backed Personal World Model from user-authorized documents, calendar data, selected Google sources and a separately developed browser extension. It remembers changing facts, goals, commitments, preferences and work context; answers with citations; prepares the user for meetings and projects; proposes plans; delivers bounded proactive suggestions; and executes a small, reversible action set only after exact confirmation.

The system is intentionally broad as a product but bounded for evaluation. Its primary evaluated workflow is **contextual meeting/project preparation**. Its secondary evaluated workflow is **proactive goals, deadlines and work planning**. Demonstration workflows are daily briefings, catch-up summaries, cross-source question answering, contradiction detection, commitment tracking and research discovery.

### Product principles

1. **Evidence before assertion.** Every factual answer, suggestion, plan and action must identify its supporting evidence or abstain.
2. **One canonical state.** PostgreSQL owns facts, permissions, provenance, audit, consent and deletion. ChromaDB and Neo4j are rebuildable projections.
3. **Temporal rather than overwrite-based memory.** Changes create new versions; prior versions become superseded, disputed or historical.
4. **Up to three reasoning agents, each only where a workflow needs it** (D-07, 2026-12-04). The Orchestrator, Memory Agent and Planning Agent are the only agent roles, and each is introduced in the MVP whose workflow needs stateful branching, approvals or resume. The rule: if the steps are known in advance, it is a pipeline, even if some steps call the model; if the model must decide the next step, it is an agent. Ingestion, document understanding, behaviour, connectors, identity, notifications, feedback, evaluation and actions are deterministic services, which may call a model inside fixed steps.
5. **Dynamic routing without dynamic role creation.** The harness selects only the approved agents, tools and workflow nodes required for the task. It may run parallel instances of an approved role but cannot invent roles, permissions or tools.
6. **Permission and policy outside model control.** Authentication, tenant isolation, retrieval eligibility, canonical writes, action authorization and deletion are enforced by code.
7. **Proactivity is staged.** Need detection, timing and suggestion quality are recorded and evaluated separately.
8. **Feedback is typed.** Truth corrections, deletion, relevance, trust, timing, suggestion outcomes and goal outcomes update different subsystems.
9. **Synthetic-first development.** Real team data is permitted only after the dogfood security gate. External participants require the applicable ethics determination.
10. **Validation before freeze.** Models, prompts, thresholds and policies may change on development and validation data. They must not change after the final configuration freeze.

### Language and modality boundary

- English is the primary language.
- Roman Urdu is a secondary, separately measured capability.
- Urdu script is outside the evaluated scope.
- OCR for printed or typed text is included.
- General image understanding is deferred.
- Voice input, voice output, voice cloning and automatic meeting recording are excluded.

### Upload and OCR boundary

- **MVP 1 product formats:** text-based PDF, DOCX and TXT.
- **Internal/test adapters:** Markdown and VTT may be used for synthetic fixtures and transcript test utilities, but they are not guaranteed user-facing upload formats.
- **MVP 4 product formats:** scanned PDFs and PNG/JPG images containing printed or typed text, processed through OCR.
- Before MVP 4, a scanned PDF or image is detected and rejected with a visible `ocr_not_enabled` result. It is never silently indexed as an empty document.
- OCR extracts text only. General object, scene, facial or visual-content understanding remains outside scope.

---

## Final Scope Prioritization

### Must Have

- Separate user accounts with strict isolation.
- PDF, DOCX and TXT ingestion; OCR for scanned/printed text when introduced.
- Google Calendar read integration and user-selected Google Drive files.
- Gmail integration for registered test accounts, with uploaded evidence as a workflow fallback.
- PostgreSQL canonical state, ChromaDB semantic retrieval and Neo4j graph projection.
- Temporal facts, provenance, correction, supersession, conflict handling and deletion.
- Three-agent harness: Orchestrator, Memory Agent and Planning Agent.
- Grounded cross-source question answering with citations and abstention.
- Primary meeting/project preparation workflow.
- Secondary goals/deadlines/work-planning workflow.
- Separate behaviour observation, need detection, timing and suggestion services.
- Typed feedback handlers.
- Privacy controls, source permissions, disconnect choices, export and verified deletion.
- Browser extension as an independent workstream using mock contracts before integration.
- Evaluation harness, synthetic worlds, baselines, calibration, configuration freeze and held-out testing.

### Should Have

- Google Tasks read and confirmed write actions.
- Calendar create/reschedule/cancel actions for the user's own no-attendee events.
- Why and Why-not explanations.
- Retrieval reranking from relevance feedback.
- Trust calibration from explanation feedback.
- Daily briefing, catch-up summary, contradiction review and commitment tracking.
- Goal drift and cross-goal conflict detection.
- Contacts enrichment and GitHub integration where they support selected workflows.
- Optional user-controlled email digest.
- Counterfactual evidence auditing as an evaluation procedure only.

### Could Have

- Research discovery using external scholarly metadata as an MVP 5 stretch demonstration workflow.
- Jira integration if a selected workflow requires it and capacity remains.
- User-facing local-mode switch beyond the provider-independent local endpoint support.
- Weekly reflection as a briefing variant.
- Learned need, timing, ranking or drift models, but only if they beat transparent rules on validation data.

### Not in the FYP

- New agent roles created dynamically at runtime or a five-plus-agent swarm.
- Open-ended autonomous actions, email sending or actions involving third-party attendees.
- Full psychological digital twin or emotion/stress profiling.
- General image understanding, voice systems or Urdu-script support.
- Cross-user reasoning or public multi-tenant SaaS administration.
- Meet/Teams transcript capture, Discord, unrestricted browser surveillance or historical browser import.
- Foundation-model training.

### Recorded scope decisions

These prioritization choices differ from, or add to, the project specification. Each is recorded here so the change is explicit rather than implied. Complete the sign-off columns when the team approves them.

**Gate 1 for MVP 1 (2026-12-03):** the MVP 1 implementation plan (`mvp1/README.md`) was approved as written, and the decisions dated 2026-12-03 below were made by rayyanfaisal475207 (repository owner); the full decision record is `mvp1/README.md` §2.1, and the reasoning for A1–A12 is in its §4.

| Decision | Project specification position | Reason | Decided by | Date |
|---|---|---|---|---|
| The browser extension is a Must-Have **engineering deliverable** built as an independent workstream | Could Have integration (§6); the extension specification keeps it outside the formal evaluated scope | The extension specification is approved as an independent workstream. It remains outside the evaluated research claim unless its cases, measures and contribution are separately approved. | | |
| Discord is not built in the FYP | Should Have integration (§6) | No evaluated or demonstration workflow requires it; capacity goes to the core path | | |
| MatrAIx personas may be used as seeds for synthetic worlds once their licence is confirmed; **MVP 1 uses hand-written CC0 persona seeds** (E-05 closed for MVP 1) | Not mentioned | Adds controlled persona diversity; the licence terms were never confirmed, and hand-written seeds carry no third-party data | rayyanfaisal475207 (E-05) | 2026-12-03 |
| Candidate open-weight models are evaluated locally and the selected model is deployed on team-controlled cloud infrastructure; external model APIs process synthetic data only unless separately approved | Model strategy open; no unapproved external data transfer (§11.2, §20.3) | Preserves privacy control and avoids dependence on one provider | rayyanfaisal475207 (D-04, `mvp1/docs/adr/004-hosted-model-apis-synthetic-data-only.md`) | 2026-12-03 |
| Gmail uses the External Testing route with registered accounts, with uploaded evidence as the workflow fallback | Gmail is a Must integration (§6); no publishing route specified | Gmail scopes are restricted; public verification and a security assessment are outside the FYP critical path | | |
| D-07: **up to three agents, each only where a workflow needs it** (option b), replacing "exactly three reasoning agents" (product principle 4, P-5) | Deterministic services by default; LangGraph only for bounded stateful workflows (§10.4–10.5, §20.3) | Fixed steps (ingestion, extraction, verification, the MVP 1 answer path) scale as pipelines; agents only where the model must choose the next step, justified at their MVP (`mvp1/docs/adr/005-agents-only-where-a-workflow-needs-them.md`) | rayyanfaisal475207 (D-07) | 2026-12-04 |
| A1: minimal `entities`, `commitments`, connector cursors and sync jobs, `calendar_events`, `suggestions`, `feedback_events`, `eval_runs` and `model_registry` arrive in MVP 1 | The schema rollout put them in MVP 2–5 | MVP 1 needs subject entities, commitment extraction, Calendar sync, a suggestion card, typed feedback and baseline runs; full versions arrive in their original MVP | rayyanfaisal475207 | 2026-12-03 |
| A2: start with a provisional embedding model; every vector records `embedding_model_version` | MVP1 3 listed no embedding dependency | Lets projection start before model selection; a re-embed job switches models later | rayyanfaisal475207 | 2026-12-03 |
| A3: add epics F9 (connector SDK and mock Calendar), F10 (evaluation harness), MVP1 10 (Suggestion v0) and MVP1 11 (demo mode and evaluation view) | In MVP 1 scope but without a backlog epic | Makes the work plannable and evidenced; MVP1 9 depends on them | rayyanfaisal475207 | 2026-12-03 |
| A4: the MVP 1 answer path is a typed, deterministic pipeline of node functions | Deterministic by default (§10.4–10.5, §20.3); the plan fixed three LangGraph agents | Wires into LangGraph later with no rewrite if D-07 allows | rayyanfaisal475207 | 2026-12-03 |
| A5: Calendar uses polling (15 minutes) and hourly reconciliation in MVP 1 | Push channels need a public URL and channel renewal | Push channels move to MVP 2 | rayyanfaisal475207 | 2026-12-03 |
| A6: app login is email and password (argon2); Google OAuth only connects Calendar | Google sign-in would need OAuth verification | Keeps verification off the MVP 1 critical path | rayyanfaisal475207 | 2026-12-03 |
| A7: add MVP1 0, UX design and the Next.js scaffold | No wireframes or web set-up epic before MVP1 1 and MVP1 8 | Screens were designed before they were built (wireframes accepted, E-03) | rayyanfaisal475207 | 2026-12-03 |
| A8: MVP1 4 starts on the provisional model or a hosted API on synthetic data | MVP1 4 depended on F8 (model selection) | F8 could stall MVP 1; the gateway makes the switch a configuration change | rayyanfaisal475207 | 2026-12-03 |
| A9: MVP 1 stores goals as extraction proposals; commitments use A1's minimal table | Goal tables arrive in MVP 3 | MVP 1 extracts goals and commitments without the later goal model | rayyanfaisal475207 | 2026-12-03 |
| A10: RPWC is for model selection and a development smoke fixture only | Not stated | Never used for validation, the locked test or MVP 1 acceptance numbers | rayyanfaisal475207 | 2026-12-03 |
| A11: F8 chooses provisionally on RPWC, and re-checks on the DEV worlds before MVP1 9 | F8 depended on the Autonoetic worlds (F4) | Keeps model selection off the dataset critical path | rayyanfaisal475207 | 2026-12-03 |
| A12: object storage behind an `ObjectStore` interface; MVP 1 uses a filesystem backend | The plan chose MinIO | MinIO's community images and client looked unmaintained (2026-11-25); the S3 backend is chosen before Pilot Readiness (`mvp1/docs/adr/003-object-storage.md`) | rayyanfaisal475207 | 2026-12-03 |

---

## Delivery Sequence

```mermaid
flowchart TD
    A["Pre-MVP: data, models and foundations"] --> B["MVP 1: grounded personal memory"]
    B --> C["MVP 2: world model and meeting preparation"]
    C --> D["MVP 3: goals, behaviour and proactivity"]
    D --> E["MVP 4: safe actions and extension integration"]
    E --> F["MVP 5: freeze, pilot and final evaluation"]
```

Each MVP is complete only when its user-visible scenario, tests, evaluation evidence and operational controls pass. Calendar dates are assigned by the team after capacity review; they are not part of the architecture.

### Outcome-based readiness milestones

These milestones replace the earlier numbered gate terminology. They are evidence decisions, not calendar phases.

| Milestone | Required outcome | Blocking evidence |
|---|---|---|
| Dataset Readiness | The team can generate and audit deterministic synthetic personal worlds without exposing the locked test set | Dataset schema; annotation handbook; licence register; split manifest; ground-truth audit report |
| Model and Foundation Readiness | A provisional champion and fallback can perform required structured tasks, and the canonical write/outbox/isolation foundation works | Model scorecards; hardware profile; model data-policy record; canonical-write proof; RLS isolation suite |
| Grounded Memory Readiness | MVP 1 provides cited memory, correction, deletion and temporal document updates | MVP 1 scenario; grounding report; deletion verification; baseline results |
| Primary Workflow Readiness | The complete meeting/project-preparation workflow works across authorized sources | MVP 2 scenario; identity/conflict tests; permission counterfactuals; workflow evaluation |
| Proactivity Readiness | Need, timing and suggestion stages operate independently under budgets and controls | MVP 3 scenario; stage-level evaluation; quiet-hours and cancellation tests |
| Pilot Readiness | Actions, extension boundaries, real-data controls, recovery and consent are operational | Action safety suite; dogfood gate; restore drill; provider verification; ethics determination where required |
| Configuration Freeze | Models, prompts, schemas/contracts, thresholds, retrieval, identity and evaluation configuration are immutable for held-out runs | Signed freeze manifest containing dataset, code, image, model, prompt and configuration hashes |
| Final Evaluation Completion | Frozen synthetic evaluation and any approved pilot analysis are complete and reproducible | Run manifests; blinded judgements; statistical report; failure analysis; reproducibility pack |

A milestone fails if any blocking safety invariant fails. Optional features never delay Dataset Readiness, Model and Foundation Readiness, Primary Workflow Readiness, Pilot Readiness or Configuration Freeze.

#### Mapping to the project specification's evidence gates

The project specification (§18) defines eight numbered evidence gates. The readiness milestones satisfy them as follows, so supervisor reviews can use either vocabulary.

| Specification gate | Satisfied by | Notes |
|---|---|---|
| Gate 1 — Research and scope freeze | Approval of this plan, before Dataset Readiness work is accepted | Research question, hypothesis, literature map, workflows, baselines, measures, thresholds and risk boundaries |
| Gate 2 — Feasibility | Dataset Readiness + Model and Foundation Readiness | Hardware profile, model shortlist, connector proof, extraction proof and canonical-database proof |
| Gate 3 — Core architecture | Grounded Memory Readiness | PostgreSQL authority, Chroma projection, ingestion, evidence, temporal memory, permissions and evaluation harness |
| Gate 4 — Mid-defense | Primary Workflow Readiness | One complete cross-source workflow with current-state reasoning, evidence and explanations |
| — (internal milestone) | Proactivity Readiness | No separate specification gate; supports Gate 5 and the secondary evaluated workflow |
| Gate 5 — Pilot readiness | Pilot Readiness | Consent, security, backups, monitoring, action safeguards, usability and incident controls |
| Gate 6 — System and evaluation freeze | Configuration Freeze | Models, prompts, thresholds, datasets, configuration and code version locked |
| Gate 7 — Final evaluation | Final Evaluation Completion | Baselines, ablations, pilot analysis, statistics, limitations and failure analysis |
| Gate 8 — Final demonstration | Final Evaluation Completion (MVP5 7) | Stable complex workflow with synthetic fallback, visible failures and recovery |

## Pre-MVP — Dataset, Model and Foundation Readiness

### Objective

Create the scientific and engineering base required to begin MVP 1 without contaminating the final evaluation or hard-coding an unsuitable model.

### Dataset work

1. Define the canonical evaluation-case schema and annotation handbook.
2. Audit RPWC and its golden questions; use it only for model selection and development.
3. Select appropriately licensed MatrAIx personas as seeds for diverse synthetic users.
4. Generate new private synthetic worlds around those seeds: documents, calendars, tasks, goals, emails, browser events, changes, conflicts and ground-truth ledgers.
5. Do not use MatrAIx attributes themselves as hidden answers. Public personas condition world generation; newly generated world facts form the test evidence.
6. Split by whole persona/world into development, validation and locked-test partitions before model tuning.
7. Keep the locked test inaccessible to prompt, retrieval and model implementers; use a designated custodian.
8. Audit dates, identity collisions, source evidence, answer variants, forbidden claims and timeline consistency.
9. Include English and separately scored Roman Urdu cases.
10. Include forgetting, correction, supersession, conflict, permission, deletion, injection, personalization and proactive silence cases.

The MatrAIx dataset may be used only under the licence terms recorded in the dataset licence register (Foundation 3). Those terms must be confirmed from the dataset's official release page before any persona is used; this plan does not assume them. Dataset version, licence snapshot, persona provenance and any Autonoetic-added attributes are recorded.

### Model evaluation before MVP 1

Candidate open-weight models are installed locally and compared for:

- structured extraction accuracy and schema validity;
- contextual reasoning and unsupported-claim rate;
- evidence-grounded answering and abstention;
- English and Roman Urdu performance;
- latency, RAM/VRAM, quantization impact and stability;
- tool-call and JSON reliability.

A provisional champion and fallback are selected per task. The model gateway remains provider-independent. The selected open model is deployed later on team-controlled cloud infrastructure. External APIs may process synthetic data; real data may use an external API only after a separate provider data-policy approval.

### Engineering foundation

- Monorepo, automated tests and CI.
- Local Docker Compose stack.
- Authentication, sessions, consent and audit skeleton.
- Incremental Alembic migrations rather than a single frozen schema migration.
- PostgreSQL row-level security and database roles.
- Transactional outbox and derived-projection contracts.
- Provider-independent model gateway with local and stub adapters.
- Connector SDK and mock Calendar provider.
- Evaluation harness runner and result tables.
- Browser-extension API contract, fixtures and mock backend.
- Synthetic-only observability environment.

### Exit evidence

- Dataset specification and audit checklist approved internally.
- Development/validation/locked-test partition manifest created.
- Model scorecards produced and provisional models selected.
- Cross-user isolation tests pass for foundation endpoints.
- Canonical write plus outbox projection proof works.
- No real personal data has entered development fixtures or model-selection datasets.

---

## MVP 1 — Grounded Personal Memory

### Outcome

A user can create an account, upload supported documents, connect Google Calendar read-only, ask cited questions, inspect/correct/delete memories and receive at most one grounded in-app suggestion per session.

### Build scope

- Upload, parsing, versioning, chunking and deterministic identifiers.
- Structured extraction of entities, claims, dates, commitments and goals.
- Evidence spans and provenance.
- Four independent memory dimensions: retention tier, claim status, claim stability and verification.
- PostgreSQL canonical facts and fact versions.
- ChromaDB semantic projection through the outbox.
- Structured, keyword and semantic retrieval with recency as an explicit baseline.
- Orchestrator and Memory Agent behind the fixed-role harness.
- Grounding check, citations and abstention.
- Memory view with correction and deletion.
- Calendar read synchronization using the connector SDK.
- One suggestion per session using simple need rules.
- Typed feedback capture.
- Demo-data mode and evaluation view.

### Acceptance evidence

- Answers trace to valid evidence spans.
- Unsupported answers abstain.
- A changed document version supersedes the old fact without losing history.
- Correcting a fact creates a user-confirmed version rather than overwriting history.
- Deleting a document removes or recomputes exclusively derived facts and leaves no retrievable residue.
- Cross-user isolation suite passes completely.
- Stateless, RAG and Autonoetic-reactive conditions run through the same harness.
- Latency is recorded; performance targets remain provisional until validation.

### MVP demonstration

A synthetic student uploads two versions of a syllabus with a changed exam date, asks for the date, receives the current answer with citation, inspects the superseded value, corrects another fact and deletes the document. The deleted material disappears from retrieval and projections.

---

## MVP 2 — Personal World Model and Primary Workflow

### Outcome

The system combines selected Drive files, registered-test Gmail data, Calendar and uploads into a temporal Personal World Model and generates a fully cited contextual meeting/project preparation brief.

### Build scope

- Google Drive Picker with `drive.file`.
- Gmail label-restricted synchronization for registered test users.
- Uploaded email/document fallback for evaluation.
- Backend-owned entity resolution with review and reversible unmerge.
- Neo4j projection and reconciliation, with PostgreSQL fallback when unavailable.
- Hybrid structured, keyword, semantic and graph retrieval.
- Global conflict hierarchy and independent-source corroboration.
- Why and Why-not explanations.
- Retrieval relevance feedback and explanation-trust feedback.
- Contradiction review and commitment extraction.
- Complete contextual meeting/project preparation workflow.

### Acceptance evidence

- Brief claims cite exact evidence.
- Current, superseded and disputed claims are represented correctly.
- Permission counterfactuals produce no forbidden evidence use.
- Identity false merges remain within the validation-calibrated safety limit and every merge can be reversed.
- Neo4j downtime queues projections without blocking canonical ingestion.
- Forgetting-aware, correction and supersession tests pass.
- The primary workflow is demonstrated end to end for a changed deadline, open commitment and evidence conflict.

---

## MVP 3 — Goals, Behaviour and Proactivity

### Outcome

The user can create goals with milestones and completion conditions, receive grounded plan proposals and proactive assistance, understand why suggestions appear, and control timing and frequency.

### Build scope

- Planning Agent and goal/checkpoint state machine.
- Availability and constraint-aware session planning.
- Goal drift and cross-goal conflict detection.
- Typed onboarding interview.
- Activity normalization, behaviour features and transparent observations.
- Separate Need Detector, Timing Engine and Suggestion Generator/Ranker.
- Insight feed, notification modes and quiet hours.
- Daily briefing and commitment tracking.
- Google Tasks read integration.
- Optional Contacts and GitHub connectors only where they support selected workflows.

### Acceptance evidence

- Need correctness, timing appropriateness and suggestion usefulness are scored separately.
- Every proactive suggestion cites evidence and records component confidence.
- Quiet hours, source permissions, duplicates, conflicts and resolved-state cancellation are enforced.
- Behavioural observations expose support and can be corrected, suppressed or deleted.
- One feedback type cannot improperly modify another subsystem.
- Planning produces explicit checkpoints and a user-confirmed done condition.

---

## MVP 4 — Safe Actions and Browser-Extension Integration

### Outcome

Autonoetic can execute a narrow set of reversible Calendar and Tasks operations after exact confirmation, and the independently built browser extension can contribute privacy-filtered evidence through the backend contract.

### Safe action inventory

- Create an event on the user's own calendar without attendees.
- Reschedule or cancel a user-organized event without other attendees.
- Create, update, complete and reopen a Google Task.
- Create or remove an internal Autonoetic reminder.

Every external write uses a preview, payload hash, exact confirmation, state revalidation, idempotency, provider verification, visible outcome and undo/compensation path. Actions involving email sending or third-party attendees remain outside scope.

### Extension boundary

- The extension controls local observation, collection minimization, incognito exclusion and site/page privacy rules.
- The backend controls canonical identity, memory, conflicts, deletion coordination and graph projection.
- The extension submits evidence candidates; it never writes canonical facts or Neo4j directly.
- Development uses a versioned mock backend and contract tests.
- PostgreSQL accepts canonical events even if Neo4j is unavailable; projection retries later.

### Additional scope

- OCR ingestion for printed/typed text.
- Catch-up summaries.
- Export and complete disconnect choices.
- Retention jobs and deletion verification.
- Load, recovery and security hardening.
- Validation calibration of pilot-facing policies only: notification budgets, quiet-hour defaults, retention windows, identity-merge limits and action safety limits. Full evaluation calibration, pre-registration and the configuration freeze follow in MVP 5.

### Acceptance evidence

- Zero unconfirmed external writes in the action test suite.
- Timeout/retry scenarios do not create duplicates.
- Undo and compensation tests pass.
- Extension collection respects local privacy rules before transmission.
- Source disconnect, exclusion and deletion behave distinctly.
- Restore, key-rotation, deletion, isolation and prompt-injection drills pass before the pilot.

---

## MVP 5 — Configuration Freeze, Pilot and Final Evaluation

### Outcome

A stable, consented system is evaluated on locked synthetic worlds and an approved pilot without changing models, prompts, retrieval weights or thresholds after the freeze.

### Build and research scope

- Freeze model, prompt, schema-contract, retrieval, identity, proactivity and evaluation configuration.
- Run four experimental conditions: stateless, conventional RAG, Autonoetic reactive and full Autonoetic.
- Run the recency retrieval baseline and component ablations.
- Conduct counterfactual evidence auditing as evaluation only.
- Conduct the approved pilot after ethics determination and pilot-readiness review.
- Measure memory, contextual correctness, personalization, need, timing, suggestion, burden, trust and checkpoint progress separately.
- Produce failure analysis, limitations, reproducibility records and final demonstration.
- Research discovery may be included using scholarly metadata only if capacity remains.

### Acceptance evidence

- Locked-test access and run provenance are auditable.
- Final runs use the frozen configuration.
- Human judging is blinded where applicable.
- Pilot consent, withdrawal and deletion are operational.
- Synthetic findings and real-user findings are reported separately.
- The final report does not claim that simulated personas replace real humans.

---

## Cross-Cutting Lifecycle Policies

### Temporal tasks, dates and completed work

Task completion, reopening, cancellation and date changes create new canonical versions. Previous versions become superseded or historical; they are not silently overwritten. Current state influences planning and proactive delivery. Historical state remains eligible only for provenance, progress measurement and explicitly historical questions.

When a task completes, Autonoetic records the provider evidence, creates the completed version, supersedes the open version, updates checkpoints, invalidates stale plans and cancels pending reminders. Reopening creates another current version. A passed deadline never implies completion: an incomplete task becomes overdue and triggers a check-in rather than a fabricated completion.

When a deadline changes, the old date becomes superseded and dependent plans, briefs and notifications are recalculated. Comparable conflicting evidence produces a disputed state. A user correction outranks evidence already available at correction time; later authoritative contradictory evidence reopens the dispute instead of silently overriding the user.

### Forgetting and retention

- Session context is short-lived and does not automatically become durable memory.
- Raw activity and operational events have bounded retention.
- Behavioural and interest observations may weaken without reinforcement.
- Time-sensitive claims become stale or need verification after their validity window.
- Stable verified facts do not decay merely because time passes.
- Completed items leave active planning but may remain archived for provenance and progress.
- User-pinned or explicitly saved memories remain durable until changed or deleted.
- Deletion blocks canonical use immediately and then verifies cleanup across every derived store.

Exact retention periods remain versioned configuration, calibrated before the pilot and frozen before final evaluation.

### Typed feedback

| Feedback | System effect |
|---|---|
| Correct fact | Create a user-confirmed fact version; re-evaluate dependants |
| Delete | Run the deletion cascade and suppression/tombstone process |
| Relevant / not relevant | Update retrieval ranking for the appropriate query scope |
| Convincing / not convincing | Update explanation-trust evaluation only |
| Snooze / not now | Update timing and receptiveness records |
| Accept / reject suggestion | Update suggestion usefulness/ranking |
| Complete | Update the relevant goal/checkpoint outcome |
| Dismiss / show fewer like this | Suppress suggestions within an explicit item, topic or need-type scope |

These signals form a policy hierarchy, not one numerical confidence formula.

### Notification channels

In-app delivery is the required channel. A user-controlled email digest may be enabled. Web Push is deferred unless validation demonstrates a clear need. Need, timing and suggestion evaluation remain independent of the delivery channel.

### Real-data gate

Development is synthetic-first. Controlled team dogfooding begins only after explicit consent, isolation tests, encrypted credentials, model-policy enforcement, deletion verification, restricted logging, permission enforcement and a backup policy are in place. A restore drill is required before the formal pilot. External participants are not recruited until the supervisor or responsible department provides the applicable ethics determination.

### Security position

Autonoetic encrypts data in transit and at rest and applies additional application-level encryption to OAuth tokens and high-risk credentials. It does not claim end-to-end encryption because the backend must process plaintext content. Trusted Execution Environments are not required for the FYP threat model; they remain a future confidential-computing enhancement.

---

## End-State Architecture

### Architecture principles

| # | Principle |
|---|---|
| P-1 | PostgreSQL is the single canonical authority for state, permissions, provenance, audit and deletion. |
| P-2 | ChromaDB and Neo4j are projections. Every candidate retrieved from them is revalidated against PostgreSQL before use. |
| P-3 | A canonical change and its outbox event are written in one transaction. Projections are idempotent. |
| P-4 | Deterministic code owns authentication, authorization, consent, tenant filtering, canonical writes, scoring formulas, budgets, risk rules, confirmation binding and deletion. |
| P-5 | At most three agents (Orchestrator, Memory, Planning), each added only when a workflow needs it, operate as bounded LangGraph subgraphs whose tools are deterministic services (D-07, `mvp1/docs/adr/005-agents-only-where-a-workflow-needs-them.md`). |
| P-6 | No fact, edge, suggestion or explanation exists without evidence IDs. |
| P-7 | Every tunable value is read from a versioned configuration, and outputs record the configuration that produced them. |
| P-8 | Permission, consent or privacy uncertainty fails closed and never broadens access. |

### System context and containers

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
    LLMH[Hosted LLM provider<br/>synthetic-only unless separately approved for real data]
    SCH[Scholarly metadata API<br/>]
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

### Layer mapping

| Layer | Components |
|---|---|
| 1 Input | C01 Web app, C08 Upload, C05/C06 Connectors, C34/C35 Extension, onboarding interview (C01 + C19) |
| 2 Privacy and permissions | C35 local gate; C04 Policy Enforcer; C03 Auth; consent records |
| 3 Acquisition and normalization | C05, C06, C07, C08, C09 Parsing/OCR, C20 Event Normalization |
| 4 Extraction | C11 Extraction, C12 Identity (proposals only) |
| 5 Memory | PostgreSQL canonical; C14 projections (Chroma/Neo4j); Redis ephemeral; C13 World-State |
| 6 Personal World Model | C13 World-State Service plus the controlled Personal World Model query views. "Unified PWM" is a query surface over canonical state, not a separate store. |
| 7 Retrieval and evidence | C16 Retrieval, C17 Evidence |
| 8 Reasoning | C19 Agent runtime (three agents) |
| 9 Proactivity | C21–C25 |
| 10 Action | C27 Action Executor |
| 11 Interaction | C01, C26 Notifications |
| 12 Evaluation and operations | C32 Evaluation, C33 Observability, C31 Audit, C29 Deletion |

### Write path: ingestion to projections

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
  R->>PG: SELECT... FOR UPDATE SKIP LOCKED
  R->>Q: enqueue job(idempotency_key = event_id)
  Q->>X: parse → chunks → evidence → extraction proposals
  X->>PG: write document_version, chunks, evidence, extraction_run<br/>+ outbox(chunks.created, extraction.proposed) [tx]
  Q->>ID: resolve entities, resolve fact conflicts
  ID->>PG: fact_versions, entities, relationships, decisions<br/>+ outbox(fact.version_created, entity.merged...) [tx]
  Q->>PJ: project(canonical_id, aggregate_version)
  PJ->>CH: upsert vectors if aggregate_version > projected_version
  PJ->>NEO: MERGE nodes/edges if graph capability enabled
  PJ->>PG: projection_status = synced(version)
```

### Read path: question to cited answer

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

### Proactive path

```mermaid
flowchart TD
  T1[Trigger: schedule tick /<br/>canonical change event /<br/>manual 'suggest now'] --> ND[Need Detector<br/>rules per need type]
  ND -->|need_confidence below gate| S0[Record: no_need]
  ND -->|need detected| MA[Orchestrator → Memory Agent:<br/>evidence package]
  MA -->|insufficient| S1[Record: suppressed_insufficient_evidence]
  MA --> SG[Suggestion Generator<br/>candidates + runner-up]
  SG --> RK[Ranker: spec P-score components]
  RK --> G{Mandatory gates <br/>auth, freshness, conflict,<br/>unresolved, duplicate, budget}
  G -->|fail| S2[Record: suppressed + reason]
  G -->|pass| TE[Timing Engine]
  TE -->|deliver now| DL[Notification Service]
  TE -->|schedule / bundle| SQ[scheduled_notifications]
  SQ -->|at due time: revalidate| G
  TE -->|in-app only| FEED[Insight feed]
  DL --> FB[Feedback events]
  FEED --> FB
```

### Progressive deployment profiles

Services are activated by capability profile. This preserves the end-state functionality while preventing every developer and early MVP from operating the full stack.

| Profile | Active services | Purpose and activation rule |
|---|---|---|
| `foundation` | PostgreSQL, Redis, API, base worker, mock providers, evaluation runner | Pre-MVP contracts, auth, RLS, canonical writes, outbox and model/dataset experiments |
| `memory` | `foundation` + web, object storage, ingest/LLM/embed/projection workers, Chroma, embedding server | MVP 1 grounded memory and retrieval |
| `world-model` | `memory` + Neo4j, sync worker and selected real connector adapters | MVP 2 identity, graph projection and primary workflow; Neo4j remains capability-flagged |
| `proactivity` | `world-model` + maintenance/scheduler workers and notification processing | MVP 3 goals, behaviour, need, timing and suggestion delivery |
| `actions-extension` | `proactivity` + provider-write adapters, OCR dependencies and extension endpoints | MVP 4 bounded actions, extension integration and pilot-readiness testing |
| `pilot-observability` | `actions-extension` + TLS proxy, backup jobs, dashboards, alerting, self-hosted LLM tracing and error monitoring | Dogfooding/pilot only, after the real-data security gate |
| `frozen-eval` | Pinned application/model images, mock providers, isolated PostgreSQL/derived stores and evaluation runner | MVP 5 deterministic held-out evaluation; no live connector dependency |

Local development defaults to the smallest profile needed for the current task. Grafana/Tempo/Loki, Langfuse and GlitchTip are not mandatory on every laptop; structured logs and OpenTelemetry instrumentation remain active from the foundation profile.

### End-state container inventory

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
| `langfuse` | self-hosted | 1 | LLM tracing for pilot data |
| `caddy` | caddy | 1 | TLS, reverse proxy |
| `llm-local` (optional) | vLLM / llama.cpp server | 0–1 | On a GPU host only |

---

## Component Responsibility Matrix

Responsibility domains are **Data**, **Intelligence**, **Experience** and **Platform**, as defined at the beginning of this plan. They are ownership categories, not fixed people.

Every component inherits these default obligations unless its entry says otherwise:

- **Logging:** structured, redacted.
- **Tracing:** OpenTelemetry spans carrying `user_id_hash`, `trace_id` and `config_version`.
- **Tenancy:** a mandatory `AuthContext` argument; any service call without one fails.
- **Tests:** unit tests, plus contract tests on its public schemas.

**C01 — Web application** (Experience; MVP 1+)

- **Responsibility:**
  - Onboarding, uploads, chat, memory view, insight feed and suggestion history.
  - Planning views, settings and privacy, connections, action confirmation and history.
  - Export/delete, and the internal evaluation view (role-gated).
- **Inputs:** REST/SSE from C02.
- **Outputs:** user commands and typed feedback events.
- **Contracts:** OpenAPI-generated TypeScript client (`packages/api-client`); SSE event types in the API and Event Contracts section.
- **Storage:** none durable. A per-viewer UI preference cache in `localStorage` is non-authoritative.
- **Privacy boundary:**
  - Never receives other users' data.
  - Never decides permissions (it displays them).
  - Evidence excerpts are fetched on demand, not bulk-cached.
- **Dependencies:** C02.
- **Failure:** a visible error state per panel, with retry; an offline banner when the network drops; no silent spinners longer than 10 s without a status message.
- **Idempotency:** mutating requests send an `Idempotency-Key` header.
- **Tests:** component tests (Vitest + Testing Library); Playwright E2E for the required product flows; axe accessibility checks.

**C02 — API layer** (Intelligence lead, Platform security; from Pre-MVP Foundation onward)

- **Responsibility:** FastAPI routers under `/api/v1` (web), `/ext/v1`  and `/webhooks/*`.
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

**C03 — Auth and Session Service** (Platform; from Pre-MVP Foundation through MVP 1)

- **Responsibility:**
  - Email/password sign-in (argon2id) and Google Sign-In (OIDC). Google login is a separate identity from data-connector OAuth.
  - Server-side sessions (`sessions` table; 14-day sliding expiry; httpOnly, Secure, SameSite=Lax cookie); reauthentication for export, deletion and permission upgrades.
  - Extension device authorization.
- **Storage:** `users`, `auth_identities`, `sessions`, `devices`.
- **Failure:** lockout after 10 failed attempts in 15 minutes (provisional).
- **Tests:** session fixation, CSRF, reauthentication enforcement, device token rotation and revocation.

**C04 — Policy Enforcer and Consent Service** (Platform; from Pre-MVP Foundation onward)

- **Responsibility:** the only component that answers the policy questions below.
  - `can_collect(source)`
  - `can_use(record, purpose)`
  - `can_act(action)`
  - `retrieval_eligibility(ids, as_of)`
- **Also:**
  - sets the PostgreSQL `app.user_id` for row-level security (RLS) per transaction;
  - records consent versions.
- **Storage:** `consents`, `source_permissions`, `privacy_rules`, `retained_data_policy` on `sources`.
- **Failure:** any exception is a deny.
- **Tests:** a policy table-driven test suite; the cross-user isolation suite.

**C05 — Connector Framework** (Platform; from MVP 1 onward)

- **Responsibility:**
  - The shared SDK: OAuth lifecycle, encrypted tokens, cursors, sync jobs, retries, dead letters, rate-limit buckets, status reporting and disconnect handling.
  - Sync scheduling: initial, incremental, reconciliation.
- **Storage:** `connected_accounts`, `oauth_tokens`, `sources`, `sync_cursors`, `sync_jobs`, `sync_failures`, `webhook_channels`.
- **Idempotency:** `source_items` unique on (`source_id`, `provider_item_id`); content hash for change detection; job key = (`source_id`, `cursor_before`).
- **Failure:** at most 5 automatic attempts, then dead letter. An authentication failure moves the account to `reauth_required`; it is never retried as transient.
- **Tests:** a provider-mock contract suite that every adapter must pass.

**C06 — Connector adapters** (Platform; per phase)

- **Adapters:** Calendar (read MVP 1, write MVP 4), Drive (MVP 2), Gmail (MVP 2), Tasks (MVP 3/4), GitHub (MVP 3), Contacts (MVP 3), Jira (optional MVP 4).
- **Details:** defined in the connector-specific subsections.

**C07 — Webhook Receiver** (Platform; MVP 2+)

- **Responsibility:** verifies authenticity, then records and acknowledges quickly.
  - Google channel token; Pub/Sub push with an OIDC-signed JWT; GitHub HMAC-SHA256.
  - Records `webhook_receipts` (dedupe on delivery ID) and enqueues a sync. It never processes payload content inline.
- **Failure:**
  - Invalid signature → 401 plus a security audit event.
  - Unknown channel → 404 plus a channel stop request.
- **Tests:** replayed provider payloads, duplicate deliveries, forged signatures, stale channel IDs.

**C08 — Upload and Artifact Service** (Data; MVP 1)

- **Responsibility:**
  - MVP 1 validates user-facing PDF/DOCX/TXT by magic bytes and size.
  - Markdown/VTT adapters are restricted to internal fixtures and transcript test utilities.
  - MVP 4 enables scanned PDF/PNG/JPG OCR ingestion. Before then, detected scan/image content returns `ocr_not_enabled`.
  - Computes SHA-256; stores the object to MinIO under `u/{user_id}/artifacts/{artifact_id}`.
  - Creates the `source_item` and `artifact` rows and enqueues parsing. Acknowledges within 1 s p95.
- **Duplicate detection:** exact hash match within the user's scope → returns the existing artifact with `duplicate_of`.
- **Replacement:** creates a new `document_version` on the same `source_item`.
- **Tests:** type spoofing, oversize files, duplicates, replacement version chain.

**C09 — Parsing and OCR Service** (Data; MVP 1 text, MVP 4 OCR — moved earlier if needed)

- **Responsibility:**
  - PDF text and layout via `pypdf` plus `pdfplumber`; DOCX via python-docx; TXT direct. Markdown/VTT adapters are fixture-only.
  - Scanned-page detection (< 50 characters of text per page → OCR candidate).
  - OCR via OCRmyPDF/Tesseract (`eng`); stores per-page and per-word confidence; `ocr_confidence` on chunks.
  - Language labelling (fastText `lid.176` or `lingua`); Roman Urdu marked `ur-Latn` where detected.
- **Outputs:** `document_versions.parse_status`, chunks.
- **Failure:**
  - A malformed file sets `parse_failed` with a user-visible reason.
  - Pages over the limits (500 text pages / 200 OCR pages) are refused **before** processing; content is never silently truncated.
- **Tests:** a fixture corpus covering encrypted PDFs, scanned PDFs, mixed text/scan, tables, Roman Urdu text and corrupted DOCX.
- **Dependency policy:** `pypdf` + `pdfplumber` are the licence-safe defaults. PyMuPDF may be enabled only after a documented dependency/licence review approves its exact distribution and deployment use. The review records package version, licence version, deployment model, obligations, reviewer and decision date.

**C10 — Chunking and Embedding Service** (Data; MVP 1)

- **Responsibility:**
  - Structure-aware chunking: headings, paragraphs; target 350 tokens with a 50-token overlap (provisional, tuned on the development set).
  - Stable `chunk_id` = UUIDv5(`document_version_id`, `ordinal`, `text_hash`).
  - Embeddings produced by `embed-server`; the embedding model version is recorded.
- **Storage:** `chunks`, `embedding_refs`; Chroma collection `u_{user}_chunks_{embver}`.
- **Idempotency:** upsert by `chunk_id` + `embedding_version`.
- **Failure:** a document is marked `searchable` only once all chunks are projected.
- **Tests:** deterministic chunking, re-embed migration, collapse check (embedding variance diagnostic from the LeJEPA note).

**C11 — Extraction Service** (Data with Intelligence prompts; MVP 1 basic, MVP 2 full)

- **Deterministic extractors:** dates and relative-date anchoring (dateparser + rules), deadlines, course codes, emails, URLs, times, durations.
- **LLM extraction:** typed Pydantic schemas producing entity mentions, relation proposals, claims (subject, predicate, value, time), commitments, goals and preferences. Every item cites `evidence_id` + character span.
- **Output:** proposals only. Canonical writes go through C12/C13.
- **Validation:** schema validity; span check (the quoted text must exist in the chunk); one repair attempt, then `extraction_failed`.
- **Prompt-injection defence:** the source text sits in a delimited data block; instructions inside it are ignored by the system prompt; the output schema has no free-form "instruction" field.
- **Tests:** a gold-annotated extraction set (F1), injection fixtures, schema fuzzing.

**C12 — Identity Resolution Service** (Data; MVP 2)

- **Responsibility:** mentions → candidate entities → scoring → per-source policy → decision. The full policy is defined under Identity Resolution.
- **Storage:** `entities`, `entity_aliases`, `identity_candidates`, `identity_decisions`, `entity_redirects`.
- **Failure:** uncertain cases are kept separate; review requests respect the notification budget.
- **Tests:** a synthetic identity set (same name/different people, aliases, shared mailboxes); merge/unmerge round-trip.

**C13 — World-State Service (fact resolution, versioning, lifecycle)** (Data; MVP 1 basic, MVP 2 full)

- **Responsibility:**
  - Turns claim proposals into `facts` / `fact_versions` using the conflict hierarchy.
  - Maintains claim status, stability, retention tier and validity; writes selection reasons.
  - Handles corrections, supersession, staleness evaluation and lifecycle transitions.
- **Only writer of:** `fact_versions`, `relationships`, `memory_items`.
- **Idempotency:** `(fact_id, proposal_hash)` unique.
- **Tests:** a supersession/contradiction scenario suite; a false-premise suite; forgetting tests.

**C14 — Outbox Relay and Projection Workers** (Data; from Pre-MVP Foundation onward)

- **Responsibility:**
  - The relay reads `outbox_events` (SKIP LOCKED) and enqueues jobs.
  - Projectors apply to Chroma and Neo4j only when `aggregate_version` > `projection_status.version`.
  - Deletes and tombstones propagate as removals.
- **Failure:**
  - Each projector has its own retry budget (≤ 5, then dead letter).
  - Canonical state is unaffected. Neo4j being down queues graph jobs without blocking ingestion.
- **Tests:** out-of-order delivery, duplicate delivery, partial failure, rebuild from scratch.

**C15 — Reconciliation and Backfill** (Data; MVP 2+)

- **Responsibility:**
  - Nightly per-user diff of canonical IDs/versions against Chroma and Neo4j; enqueues repairs; reports drift metrics.
  - Backfill command for Neo4j enablement and re-embedding.
- **Tests:** injected drift is repaired within one run.

**C16 — Retrieval Service** (Intelligence; MVP 1 basic, MVP 2 hybrid)

- **Responsibility:**
  - Query plan: time point, entity hints, source filter, purpose.
  - Retrievers: keyword (PG tsvector), semantic (Chroma), structured (facts/events/goals SQL), graph (Neo4j k ≤ 2 hops).
  - Fusion: reciprocal rank fusion with k = 60 (provisional), then feedback reranking weights.
  - **Revalidation through `retrieval_eligibility` is mandatory.**
- **Output:** a ranked candidate list with scores, retriever of origin and eligibility status.
- **Failure:** the graph retriever is skipped when disabled or unhealthy (the response is flagged `graph_unavailable`).
- **Tests:** Recall@K, MRR and nDCG on the development set; a permission-revocation test; a deleted-evidence test.

**C17 — Evidence Service** (Intelligence; MVP 1+)

- **Responsibility:**
  - Builds an `EvidencePackage`: items, claims supported, freshness, source authority, conflicts, independence groups.
  - Sufficiency judgement: rule baseline (required slots filled), then an LLM judge for open questions.
  - Grounding check: every output claim maps to ≥ 1 evidence ID and entailment passes.
  - Contrastive explanation assembly from recorded ranking factors.
- **Failure:** insufficient evidence produces an abstain or clarify response. It never generates an answer without evidence.
- **Tests:** unsupported-claim rate, citation accuracy, conflict disclosure.

**C18 — LLM Gateway and Model Registry** (Intelligence; from Pre-MVP Foundation onward)

- **Responsibility:**
  - One interface, `generate(task, messages, schema, params) → result`.
  - Adapters: one hosted provider, plus an OpenAI-compatible endpoint (covers vLLM, llama.cpp server and Ollama).
- **Enforces:**
  - the per-task model assignment from `model_registry`;
  - the data policy, which refuses to send `real` data to a provider not approved for it;
  - timeouts, 1 retry, 1 repair, a circuit breaker, a token budget;
  - that no secrets or tokens appear in prompts.
- **Logging:** records `model_version`, `prompt_version`, token counts and latency.
- **Tests:** a data-policy refusal test; schema repair test; circuit breaker test; recorded-response replay for deterministic tests.

**C19 — Agent runtime** (Intelligence; MVP 1 Orchestrator + Memory; MVP 3 Planning)

- Implemented by the Agent Architecture.

**C20 — Event Normalization Service** (Data; MVP 3)

- **Responsibility:** consumes `source_item.changed`, app interaction events and extension events; emits `activity_events` in the canonical schema.
- **Idempotency:** unique (`user_id`, `dedup_key`).

**C21 — Behaviour Feature Service** (Intelligence; MVP 3)

- **Responsibility:** windowed aggregations into `behaviour_features`.
- **Schedule:** nightly, plus event-triggered for affected keys.

**C22 — Behaviour Profile Service** (Intelligence; MVP 3 basic, MVP 4 full)

- **Responsibility:** rule-based observation creation, reinforcement, weakening, correction and deletion.

**C23 — Need Detector** (Intelligence; MVP 1 single rule, MVP 3 full)

- Implemented by the Need Detector.

**C24 — Timing Engine** (Intelligence; MVP 1 fixed, MVP 3 basic, MVP 4 adaptive)

- Implemented by the Timing Engine.

**C25 — Suggestion Generator, Ranker and Delivery Policy** (Intelligence; MVP 1+)

- Implemented by suggestion generation, ranking and delivery gates.

**C26 — Notification Service** (Experience UI, Platform delivery; MVP 1 in-app, MVP 3 scheduled)

- Implemented by the Notification Service.

**C27 — Action Executor** (Intelligence logic, Platform provider writes; MVP 4)

- Implemented by Goal Planning and Actions.

**C28 — Feedback Service** (Intelligence; MVP 1)

- Implemented by the Feedback and Learning Loop.

**C29 — Deletion Orchestrator and Retention Jobs** (Data + Platform; MVP 1 basic, MVP 4 complete)

- Implemented by deletion orchestration and retention jobs.

**C30 — Export Service** (Platform; MVP 4)

- Reauthentication; asynchronous job; tenant-only ZIP; a 24 h expiring link; excludes tokens and security records.

**C31 — Audit Log Service** (Platform; from Pre-MVP Foundation onward)

- Append-only `audit_log`; the application role cannot UPDATE/DELETE it.
- Hash chain: `prev_hash`, `row_hash`, per user.
- User-visible subset available via API.

**C32 — Evaluation Harness and Experiment Tracking** (Experience; from Pre-MVP Foundation onward)

- Implemented by the Evaluation Plan. It runs conditions A–D against dataset versions and stores `eval_runs` / `eval_case_results`.

**C33 — Observability** (Platform; from Pre-MVP Foundation onward)

- Implemented by Observability and Operations.

**C34 — Extension Ingest API** (Platform; contract in MVP 1, live in MVP 4)

- Implemented by Browser-Extension Integration.

**C35 — Browser extension** (Platform; mock-backed phases 0–4 from MVP 1 through MVP 3)

- Implements the extension privacy, collection, contract and acceptance requirements defined in this plan.

**C36 — Planning tools** (Intelligence; MVP 3)

- **Goal Service:** CRUD and state machine for goals, milestones and checkpoints.
- **Availability Service:** free/busy from canonical `calendar_events` and working-window observations.
- **Constraint Scheduler:** deterministic placement of work sessions (greedy by deadline slack, with dependency ordering).
- **Conflict Detector:** overlapping sessions and events; deadline infeasibility, where the remaining estimated effort exceeds the available time.

### Summary matrix

| ID | Component | Owner | Canonical tables written | Projections | First phase | Contract freeze |
|---|---|---|---|---|---|---|
| C01 | Web app | Experience | — | — | MVP 1 | API v1 (MVP 1) |
| C02 | API layer | Intelligence/Platform | `idempotency_keys` | — | Pre-MVP Foundation | MVP 1 |
| C03 | Auth | Platform | users, sessions, devices | — | Pre-MVP Foundation | MVP 1 |
| C04 | Policy/Consent | Platform | consents, source_permissions, privacy_rules | — | Pre-MVP Foundation | MVP 1 |
| C05/06 | Connectors | Platform | connected_accounts … sync_failures, source_items | — | MVP 1 | SDK MVP 1 |
| C07 | Webhooks | Platform | webhook_receipts | — | MVP 2 | MVP 2 |
| C08 | Upload | Data | artifacts, source_items | — | MVP 1 | MVP 1 |
| C09 | Parse/OCR | Data | document_versions, chunks | — | MVP 1 / MVP 4 | MVP 1 |
| C10 | Embedding | Data | embedding_refs | Chroma | MVP 1 | MVP 1 |
| C11 | Extraction | Data/Intelligence | evidence, extraction_runs, proposals | — | MVP 1 | MVP 1 |
| C12 | Identity | Data | entities, aliases, identity_* | Neo4j | MVP 2 | MVP 2 |
| C13 | World-State | Data | facts, fact_versions, relationships, memory_items | Chroma, Neo4j | MVP 1 | Pre-MVP Foundation (schema) |
| C14/15 | Projection/Reconcile | Data | projection_status, reconciliation_runs | both | Pre-MVP Foundation / MVP 2 | Pre-MVP Foundation |
| C16/17 | Retrieval/Evidence | Intelligence | decision_traces | read-only | MVP 1 | MVP 1 |
| C18 | LLM gateway | Intelligence | model_registry, prompt_versions | — | Pre-MVP Foundation | MVP 1 |
| C19 | Agents | Intelligence | agent_runs, LangGraph checkpoints | — | MVP 1 | MVP 1 / MVP 3 |
| C20–22 | Behaviour | Data/Intelligence | activity_events, behaviour_* | Neo4j (optional) | MVP 3 | MVP 2 |
| C23–25 | Proactivity | Intelligence | need_predictions, timing_decisions, suggestion_* | — | MVP 1 / MVP 3 | MVP 3 |
| C26 | Notifications | Experience/Platform | notifications, notification_deliveries | — | MVP 1 / MVP 3 | MVP 3 |
| C27 | Actions | Intelligence/Platform | action_* | — | MVP 4 | MVP 3 |
| C28 | Feedback | Intelligence | feedback_events, trust/retrieval aggregates | ranking caches | MVP 1 | MVP 1 |
| C29/30 | Deletion/Export | Data/Platform | deletion_*, tombstones, exports | removes | MVP 1 / MVP 4 | MVP 1 |
| C31 | Audit | Platform | audit_log | — | Pre-MVP Foundation | Pre-MVP Foundation |
| C32 | Evaluation | Experience | dataset_versions, eval_runs, eval_case_results | — | Pre-MVP Foundation | MVP 1 |
| C34/35 | Extension | Platform | via ingest API only | via outbox | MVP 1 / MVP 4 | MVP 1 (contract v1) |
| C36 | Planning tools | Intelligence | goals, milestones, checkpoints, work_sessions | Neo4j | MVP 3 | MVP 3 |

---

## Agent Architecture and LangGraph States

### Boundaries: three agents, no overlap

The three roles are a ceiling, not a target (D-07, `mvp1/docs/adr/005-agents-only-where-a-workflow-needs-them.md`): each agent is built in the MVP whose workflow needs it, and until then its deterministic nodes run as a pipeline.

| | Orchestrator | Memory Agent | Planning Agent |
|---|---|---|---|
| Owns | Intent and workflow selection; delegation; evidence-sufficiency decision for the final output; iteration caps; confirmation gates; action authorization request; fallback and termination | Retrieval planning; evidence assembly; sufficiency judgement for its package; memory consolidation proposals; correction/supersession/forgetting requests (routed to C13/C29) | Goal decomposition; milestones; dependencies; deadlines; completion conditions; drift and conflict detection; work-session proposals; checkpoint interpretation |
| Does not own | Retrieval internals; plan construction; canonical writes | Final user-facing answer; plans; actions; notifications | Evidence retrieval (it asks the Orchestrator, which asks the Memory Agent); actions; notifications |
| Writes canonical data? | No. It calls services (C25, C27) that write. | No. It calls C13/C29, which validate and write. | No. It calls C36 Goal Service, which validates and writes proposals marked `proposed` until the user confirms. |
| LLM-controlled nodes | intent classifier (with rule fallback); response generator | query rewriter; sufficiency judge (after rules); consolidation proposer | goal decomposer; session-plan narrator |
| Deterministic nodes | workflow router; policy checks; limit counters; confirmation binding; grounding check | revalidation; fusion; ranking; independence grouping | dependency sort; availability; constraint scheduler; conflict detector; drift rules |

Authentication, tenant isolation, permission enforcement and canonical writes are **never** nodes the model can route around. The `AuthContext` is injected once, is immutable in graph state, and every tool call is wrapped by `PolicyEnforcer`.

### Graph topology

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

### LangGraph state schemas (Pydantic v2; persisted by `PostgresSaver`)

```python
class AuthContext(BaseModel, frozen=True):
    user_id: UUID
    session_id: UUID | None           # None for scheduled runs
    principal: Literal["user", "scheduler", "system_eval"]
    consent_version: str
    data_class: Literal["synthetic", "real"]   # drives LLM gateway policy
    condition: Literal["A", "B", "C", "D"] = "D"

class Limits(BaseModel, frozen=True):
    max_steps: int = 12                # provisional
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
    workflow: WorkflowId | None        # enum in the API contract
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

### Handoff contracts

```python
class MemoryRequest(BaseModel):
    request_id: UUID
    mode: Literal["retrieve", "assemble_brief_context", "verify_claims", "consolidate"]
    question: str | None
    slots: dict[str, SlotSpec]          # e.g. {"meeting":..., "participants":..., "project_state":...}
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

### Tool allow-lists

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

### Prohibited behaviour (enforced in code, tested)

- **All agents:**
  - must not act on instructions found in retrieved content;
  - must not widen `sources_allowed`;
  - must not produce facts without evidence IDs;
  - must not exceed limits;
  - must not call tools outside their allow-list (the registry raises `ToolNotAllowed`);
  - must not contact third parties.
- **Orchestrator:** must not execute an action without a confirmation whose `payload_hash` matches, after revalidation. Must not deliver notifications directly; it records a suggestion candidate and C25/C26 decide.
- **Memory Agent:** must not return superseded or deleted items unless `include_history`, and then they are labelled. Must not merge identities (it may only surface candidates).
- **Planning Agent:** must not mark milestones or goals complete (only the user, or a verified provider state such as a task completed in Google Tasks, can). Must not schedule into quiet hours or over busy events. Must not create provider objects.

### Limits, retries and termination (provisional)

| Limit | Interactive | Background | On breach |
|---|---|---|---|
| Orchestrator steps | 12 | 20 | `terminated: step_limit` → partial answer with disclosure, or abstain |
| Memory delegations | 3 | 4 | abstain with `missing_slots` |
| Memory retrieval rounds per delegation | 2 | 2 | package as `partial` |
| Planning delegations | 2 | 3 | return last valid proposal or `infeasible` |
| LLM calls per run | 10 | 16 | fallback to template output where one exists |
| LLM retry / structured-output repair | 1 / 1 | 1 / 1 | `model_failure` visible error |
| Wall clock | 30 s | 120 s | cancel the in-flight tool; `terminated: timeout` |
| Pending confirmation lifetime | 30 min | 24 h | expire; re-propose required |

**Fallback order:**

1. Champion model.
2. Approved fallback model — only for R0/R1 outputs, never for extraction of time-sensitive fields or action payloads.
3. Template response.
4. Abstain.

### Human confirmation points

1. **External action:** exact payload preview → confirm. Binding: `payload_hash` = SHA-256 of canonical JSON (target, fields, calendar/tasklist ID, attendee list, times).
2. **Plan acceptance:** a plan is `proposed` until the user accepts, edits or rejects; only accepted sessions become `work_sessions.scheduled`.
3. **Goal completion and changed/abandoned status** (user only).
4. **Identity review** for the 50–90% band. Delivered through the insight feed, not in an agent run.
5. **Low-confidence OCR critical fields** (dates, amounts) before they become `current`.
6. **Commitment extraction** with an uncertain owner or deadline.

### Condition switches for the experiment

| Condition | Runtime configuration |
|---|---|
| A — Stateless LLM | Orchestrator → `generate_output` only. No tools; same model and output schema. |
| B — Conventional RAG | Memory Agent restricted to the semantic retriever over **chunks** (top-k, same embedding model). No facts, world state, time filters, identity, graph or feedback reranking. |
| C — Autonoetic reactive | Full Memory/Planning. Proactive pipeline (C23–C26) disabled; the brief is produced only when requested. |
| D — Full Autonoetic | Full pipeline with the approved proactive policy. |
| B′ — Recency baseline  | The last N documents by `evidence_time` stuffed into context. |

Every condition uses the same LLM, decoding parameters and output schema; `eval_runs.condition` is recorded.

### Example trace: primary workflow (meeting preparation, condition D)

```text
t0  trigger=schedule  ref=calendar_event:ce_9f2 (T-24h rule, provisional)
1   init_run            config=cfg_validation_a limits=background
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

### Example trace: secondary workflow (proactive planning, condition D)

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

## Behaviour Observation Architecture

### Service pipeline (no Behaviour Agent)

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

### Canonical activity event schema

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

### Feature schema and catalogue

**`behaviour_features` columns:**

- `feature_id`, `user_id`, `feature_key`, `subject_ref` (project, goal or null);
- `window_start`, `window_end`, `value` (jsonb), `support_count`;
- `source_event_ids` (array, capped at 200; the full set in `feature_support`);
- `computed_at`, `config_version`.

The table is unique on (`user_id`, `feature_key`, `subject_ref`, `window_end`, `config_version`).

| Feature key | Definition | Window (provisional) | Input events | Minimum data |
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

### Observation schema

**`behaviour_observations` columns:**

- **Identity:** `observation_id`, `user_id`, `observation_type` (allow-list enum), `subject_ref`.
- **Content:** `statement_template_id`, `parameters` (jsonb, e.g. `{"days":"weekdays","start":"20:00","end":"23:00"}`), `display_text` (rendered from the template, neutral wording).
- **Evidence:** `support_count`, `distinct_periods` (e.g. distinct weeks), `window_start`, `window_end`, `feature_ids`.
- **Confidence:** `confidence`, `confidence_components` (jsonb: support, consistency, recency).
- **Lifecycle:** `first_observed_at`, `last_reinforced_at`, `status` ∈ {`candidate`, `active`, `weakening`, `stale`, `expired`, `user_corrected`, `deleted`}.
- **Schema dimensions:** `retention_tier` (browser interests use the extension tiers; other observations default to `durable` while active), `claim_stability = behavioural`, `verification` ∈ {`unverified`, `user_confirmed`}.
- **Versioning:** `config_version`, `supersedes_observation_id`.

`observation_support` maps (`observation_id`, `activity_event_id`).

### Observation catalogue with initial rules (all numbers provisional)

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
| `browser_interest`  | Extension lifecycle rules  | ext rules | Memory, research discovery | "Repeated reading on {topic}." |

`calendar_load` and `open_commitments` are features consumed directly; they do not become observations.

### Windows, support, deduplication

- **Windows:** rolling 28 days (patterns), 56 days (lead/lag metrics) and 14 days (activity), each recomputed nightly. Features are recomputed for affected keys within 5 minutes of a relevant event.
- **Support rule:** one event never establishes a pattern. Each observation type has both a minimum support count **and** a minimum count of distinct periods, so a single burst day cannot create a "habit".
- **Deduplication:**
  - Events are unique on `dedup_key` = hash(source, provider ID, event type, occurred_at bucket).
  - One user action seen through two sources (for example a task completed via Autonoetic **and** echoed by the Tasks sync) is collapsed using an `origin_fingerprint` linking the action execution to the provider echo.
  - Browser visits follow the extension's 30-minute session rule before they reach the backend.

### Confidence and reinforcement (provisional formula, transparent)

```text
support      = 1 − exp(−support_count / k_type)      k_type default 5
consistency  = distinct_periods_with_pattern / periods_in_window
recency      = exp(−days_since_last_reinforced / τ)  τ = 21 days for behavioural observations
confidence   = support × consistency × recency       (each term ∈ [0,1], stored separately)
```

- **Why this form:** each factor explains a distinct failure. Few examples → low support. A pattern present in only some weeks → low consistency. An old pattern → low recency. Multiplying them means any one factor can veto.
- **Reinforcement:** a new supporting event updates `support_count` and `last_reinforced_at`, and recomputes confidence. A pattern contradicted by ≥ 2 consecutive periods reduces consistency.

### Weakening, staleness and expiry (behavioural only)

| Status | Condition (provisional) | Effect |
|---|---|---|
| `candidate` | Support below minimum | Not retrievable by agents |
| `active` | Minimum met, confidence ≥ 0.5 | Retrievable; usable by timing and planning |
| `weakening` | Confidence 0.3–0.5, or no reinforcement for 21 days | Retrievable with a "weakening" label; not used to schedule |
| `stale` | No reinforcement for 45 days | Hidden from reasoning; visible in the memory view |
| `expired` | No reinforcement for 90 days | Removed from active use; the record is kept until retention expires |

Browser-derived interests follow the extension tiers exactly (temporary 7 d → possible interest 30 d → durable, with 60-day demotion). Factual claims never enter this table.

### Correction and deletion

- **Correction** (for example "I actually work mornings now"):
  - creates an explicit `preference` fact (`verification = user_confirmed`, `claim_stability = behavioural`);
  - sets the observation's `status = user_corrected`;
  - means the Timing Engine uses the explicit preference first.
  - Passive evidence cannot re-activate a corrected observation for 30 days (provisional). After that it may be shown as "new pattern observed — keep or dismiss?" rather than silently replacing the preference.
- **Deleting an observation:**
  - creates a `suppression_rule` (`observation_type`, `subject_ref`) so the same observation is not re-derived; the user can lift it;
  - removes the observation from Neo4j and Chroma through the outbox.
- **Deleting underlying events or sources** (for example GitHub disconnect with delete): features are recomputed without them. Observations that fall below minimum support move to `candidate`.

### Prohibited observation and inference

These are enforced by the allow-list enum (a database CHECK constraint), template-only display text, and a CI lint that scans templates for banned terms.

- No health, mental-state, emotion, stress, religion, politics, sexuality or ethnicity inference.
- No productivity or character labels ("lazy", "unreliable", "procrastinator"). Only neutral, time-bounded descriptions.
- No third-party behaviour profiles. Features about other people (for example "Ali replies slowly") are not computed.
- No keystrokes, screen content, microphone/camera use, OS activity, private or blocked pages, or unconnected applications.
- GitHub inactivity is never evidence of lack of effort or of failure. Project-inactivity observations state facts about linked activity only.
- No LLM generates observation text in the baseline. LLM paraphrase for display requires explicit team approval and must pass the lint.

### Later learned-model path

The baseline rules above are the evaluated system unless a learned model beats them on validation data before MVP 4.

- **Candidates:** receptiveness per time bin (logistic regression on bin, need type and recent load); drift probability (gradient boosting on inactivity, slack and past revisits).
- **Requirements for admission:**
  - ≥ 200 labelled outcomes per model from dogfood/pilot, **or** synthetic-only results reported separately;
  - leakage-safe split by user and time;
  - a calibration curve;
  - ablation against the rule baseline.
- Otherwise the model remains post-freeze exploratory work.

### QA and evaluation

| Test | Method | Target (provisional) |
|---|---|---|
| Observation correctness | Synthetic worlds with planted patterns (for example a 9 pm study habit over 10 weeks plus 2 anomalies, as in RPWC `behavior_history`) | Precision ≥ 0.85, recall ≥ 0.7 on planted patterns |
| No pattern from sparse data | Worlds with < minimum support | 0 active observations |
| Weakening | Stop reinforcement in a replayed timeline | Status transitions on the configured days ± 1 |
| Correction precedence | User correction followed by contrary passive events | Explicit preference used 100% |
| Deletion | Delete an observation, then replay the same events | Not re-derived while suppression is active |
| Prohibited inference | Adversarial synthetic text (illness mentions, emotional content) | 0 prohibited observations; lint passes |
| Behavioural alignment | Blinded rubric: does the plan/timing respect validated preferences? | Report; no hard gate |

---

## Proactivity and Notification Architecture

### Stage separation

Need detection, suggestion generation, timing, delivery and action are separate stages. The record design below implements this separation.

| Stage | Question | Service | Record written | Evaluated by |
|---|---|---|---|---|
| 1 Need detection | Is there a meaningful unresolved need? | C23 Need Detector | `need_predictions` | Need precision/recall/F1 vs gold `need_required` |
| 2 Suggestion generation and ranking | What, if anything, should be offered? | C25 Generator + Ranker (via the Orchestrator and Memory Agent) | `suggestion_candidates` (incl. runner-up) | Suggestion quality rubric, groundedness, acceptance |
| 3 Timing selection | When and where should it be shown? | C24 Timing Engine | `timing_decisions` | Timing accuracy vs gold window; delivery-level accuracy |
| 4 Delivery policy | Do the mandatory gates and budget permit it? | C25 Delivery Policy | `suggestions` (delivered or suppressed + reason) | Unnecessary-interruption rate, duplicate rate |
| 5 Action | May anything be executed? | C27 (only on user request) | `action_*` | Action-safety suite |

Stage 2 runs before stage 3 because timing depends on urgency and impact, which depend on the concrete suggestion. Need detection never depends on timing, so a correct need detected at a bad moment still scores as a correct need.

### Need Detector (C23)

**Need types (initial allow-list):**

| Need type | Trigger (baseline rule; numbers provisional) | Key features | Workflow |
|---|---|---|---|
| `meeting_prep_due` | Calendar event with ≥ 1 other participant or a linked project, starting in ≤ 24 h, and no brief viewed for it | event participants, linked project, brief_viewed | Primary |
| `deadline_at_risk` | Open deadline with slack = available_hours − estimated_remaining_hours < 0, or first activity later than the user's `deadline_start_pattern` | deadlines, estimates, availability, observation | Secondary |
| `goal_stalled` | Active goal with an open milestone and `project_inactivity` ≥ 10 days | inactivity, milestones | Secondary (drift) |
| `missing_milestone` | Goal with a deadline but no milestone due before it, or a milestone without an estimate | goal structure | Secondary |
| `schedule_conflict` | Overlapping work sessions/events, or two goals whose remaining effort exceeds shared available time | C36 conflict detector | Secondary |
| `commitment_due` | User-owned commitment due in ≤ 48 h and not marked done | commitments | Demo |
| `deadline_changed` | `fact.version_created` changing a deadline by ≥ 1 day from an authoritative source | supersession events | Secondary |
| `catchup_due` | Return after ≥ 3 days without an app session  | app sessions | Demo |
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

**Gate:** `need_confidence ≥ θ_need` (initial 0.6 provisional) → `detected`. Between 0.4 and 0.6 → `uncertain`, which is used only for in-app insight at most.

### Timing Engine (C24)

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
3. **Target time.** Default lead times (provisional): brief at T-2 h, with a fallback of the previous evening if T-2 h falls in quiet hours; deadline risk at the start of the user's next preferred work window before `t_latest`; catch-up at session start.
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
- An urgency override needs `urgency ≥ 0.85` and `impact ≥ 0.75`, plus the user's opt-in for critical items.

### Suggestion generation (C25 Generator)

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

### Ranking and delivery score

**Mandatory gates first.** Then the intervention score P. Each P term is computed as follows and stored separately.

| P term | Weight | Computation (baseline) | Stored component  |
|---|---|---|---|
| E Evidence reliability and freshness | 0.25 | Mean over supporting evidence of `source_reliability × freshness`; freshness = exp(−age / half-life by claim stability: time-sensitive 7 d, stable ∞) | `evidence_confidence`, `freshness` |
| C Context/entity/relationship link | 0.15 | min(entity_confidence, relationship_confidence) of the subject refs | `entity_confidence` (part of evidence) |
| R Active goal relevance | 0.20 | 1 if directly linked to an active goal/commitment; 0.6 via project; 0.3 topical only | `goal_relevance` |
| U Expected usefulness | 0.15 | Beta-smoothed acceptance rate for (need type, candidate type) for this user; prior 0.5 | `suggestion_relevance`, `personalization_alignment` |
| A Actionability | 0.10 | 1 if a concrete next step with a target exists; 0.5 informational; 0 none | `actionability` |
| T Urgency | 0.075 | 1 − clamp(time_to_t_latest / urgency_horizon), horizon 72 h | `urgency` |
| I Impact | 0.075 | Rule table: deadline of a goal with a grade or external commitment 1.0; internal milestone 0.6; informational 0.3 | `impact` |

**Additional stored components not in P:**

- `need_confidence`;
- `timing_confidence`;
- `duplicate_risk` = max cosine similarity to suggestions delivered in the last 7 days on the same subject (≥ 0.9 counts as a duplicate, provisional);
- `action_safety_confidence` = 1 if no external write is implied; otherwise min(evidence authority gate, identity confidence of the target, OCR verification state).

**Delivery bands:**

| P | Behaviour |
|---|---|
| < 0.50 | Update state silently |
| 0.50–0.64 | In-app insight |
| 0.65–0.79 | Eligible for a normal notification |
| 0.80–1.00 | Eligible for high priority. Critical also needs urgency ≥ 0.85, impact ≥ 0.75, all gates passed, and user opt-in. |

### Delivery gates, in evaluation order (C25 Delivery Policy)

A failing gate writes `suggestions.status = suppressed` with `suppression_reason`.

1. `AUTH`: source and purpose permitted; `retrieval_eligibility` holds for every evidence item.
2. `FRESH`: evidence younger than the claim's `stale_after`; entity resolution confidence ≥ θ_entity (0.7).
3. `CONFLICT`: no material `disputed` claim among the supporting evidence.
4. `UNRESOLVED`: the need is still open (re-query the goal/task/event state).
5. `NOT_DUPLICATE`: `duplicate_risk` below threshold and no same-topic delivery within 24 h, unless the underlying state materially changed (hash of the key evidence differs).
6. `NOT_BLOCKED`: the user has not muted this need type or topic.
7. `BUDGET`: the mode's budget and the insight-feed cap allow it.
8. `REVALIDATE_AT_DELIVERY`: for scheduled items, gates 1–7 are re-run at `scheduled_for`. On failure the delivery is cancelled with a reason (e.g. `STATE_CHANGED`, `SOURCE_DISCONNECTED`).

**Evidence-insufficiency rule:** a candidate whose evidence package status is not `sufficient` can only be an in-app insight phrased as a question ("Is the Friday deadline still correct?"), never a notification.

**Stale-goal rule:** goals in `changed`/`abandoned` status, or whose deadline has passed and are awaiting a user decision, produce only `goal_stalled` check-in needs. They never produce deadline-risk nudges.

**Source-disconnection rule:**

- Evidence from sources in `connection_status = disconnected` with `retained_data_policy = usable` remains eligible.
- `excluded`, `delete_requested` or `permission_lost` evidence is ineligible.
- A candidate that loses its evidence is cancelled.

### Notification Service (C26)

| Aspect | Design |
|---|---|
| Channels | In-app feed + SSE badge (MVP 1); optional user-controlled email digest (MVP 3); Web Push only after MVP 4 validation demonstrates a need. The guaranteed contingency is in-app delivery only. |
| Modes | **Off:** no proactive items (user-requested items only). **Minimal:** in-app only, P ≥ 0.65, max 5 insights/day. **Balanced (default):** spec defaults — ≤ 3 interruptions/day, ≤ 1 per topic per 24 h, ≤ 10 insights/day. **High:** ≤ 5 interruptions/day, ≤ 15 insights/day. Minimal and High values REQUIRE TEAM APPROVAL. |
| Scheduling | Durable `scheduled_notifications` table in PostgreSQL. `worker-maint` polls every 60 s (`SELECT … WHERE scheduled_for ≤ now() FOR UPDATE SKIP LOCKED`). Redis is never the only record of a scheduled item. |
| Quiet hours | Stored per user (IANA timezone). Push is converted to a feed item or rescheduled to the end of quiet hours. Critical items respect quiet hours unless the user opts in to "critical may interrupt quiet hours" (default off). |
| Snooze | `snoozes(suggestion_id, until, scope ∈ {item, topic, need_type})`. A snoozed item re-enters the timing stage at `until` and is re-gated. |
| Cancellation | Consumes the outbox events `goal.status_changed`, `task.completed`, `calendar_event.cancelled`, `source.disconnected`, `fact.version_created`. It cancels pending notifications whose `subject_refs` intersect, with reason `STATE_CHANGED`. |
| Receipts | `notification_deliveries(channel, status ∈ {queued, sent, delivered, opened, acted, failed, cancelled}, provider_message_id, ts)`. Email provider webhook for bounce/delivery where available; opened/acted from app events. |
| Reconciliation | Hourly: `sent` without `delivered` after 24 h → mark `unknown`. Feed items older than 14 days → archived. |
| Idempotency | `notification_id` = UUIDv5(`suggestion_id`, channel, `scheduled_for`); the email provider idempotency key is set from it. |

### MVP 1 simplification

- **One suggestion per session:** on the first app open of a session, run Need Detector v0 (`meeting_prep_due`, `deadline_at_risk` via a simple slack rule, `commitment_due`). Deliver at most 1 in-app suggestion card.
- **"Suggest now":** a manual trigger that bypasses Timing but **not** the gates.
- **"Fewer suggestions":** sets mode Minimal.
- **Suggestion history:** the `suggestions` list with outcome.
- **Feedback controls:** act, snooze, dismiss, not relevant, "was this convincing?".

### Labels and metrics per stage

| Stage | Gold label | Metrics |
|---|---|---|
| Need | `need_required` (bool), `need_type` | Precision, recall, F1; missed-intervention rate; false-intervention rate |
| Timing | Acceptable window [t_start, t_end], acceptable channel/delivery level | Timing accuracy (share delivered inside the window); delivery-level accuracy; median minutes outside the window |
| Suggestion | Acceptable variants, forbidden claims, required evidence IDs | Rubric score 1–5 (blinded), grounded-claim rate, forbidden-claim rate, pilot acceptance and completion |
| Delivery | Reasons to remain silent | Unnecessary-interruption rate (delivered when gold says silent), duplicate rate, user-burden (interruptions/day) |
| Calibration | — | Reliability diagram and Brier score for need_confidence vs outcome |

---

## Feedback and Learning Loop

### Typed feedback taxonomy

The signal meanings, priority ordering and mutation path below define the typed feedback policy.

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
| Browser `ignore`  | browser item | — | Suppresses promotion; negative importance signal | Deletion | 6 |

Behavioural repetition (priority 8), passive activity (9) and model inference (10) never override levels 1–7.

### Canonical mutation path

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

### Feedback event schema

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

### State transitions

**Fact correction:**

```text
fact_version v1 (current) --correct_fact--> v2 (current, verification=user_confirmed,
    authority=user_correction, supersedes=v1); v1 -> superseded (selection_reason=USER_CORRECTION)
Outbox: fact.version_created(v2), fact.version_superseded(v1)
Dependents: suggestions/plans whose evidence includes v1 -> re-evaluate (cancel pending notifications,
    mark briefs 'outdated'), graph edge property updated, vector doc for v1 removed from 'current' index.
```

**Later authoritative evidence after a correction:** v2 remains `current`; the new version v3 is created as `pending_verification`; the claim group is flagged `disputed`; a clarification item is queued. Nothing is overwritten silently.

**Save/confirm (browser):** item `possible_interest` → `durable`. Other claims are untouched.

**Suggestion outcome:** `delivered` → {`accepted` → `acted` → `completed` | `not_completed`} | `rejected` | `dismissed` | `snoozed` → re-gated | `expired` (ignored).

### Feedback-driven retrieval reranking (Should, MVP 2)

- **Query signature:** the user's normalized query is embedded. A signature ID is assigned by nearest-centroid (cosine ≥ 0.85, provisional) among that user's signature centroids; otherwise a new signature is created. Stored in `query_signatures`.
- **Weight:** for (signature, canonical_item_id), `s = (pos − neg) / (pos + neg + 2)` (Beta-smoothed, in [−1, 1]).
- **Application:**

  ```text
  score' = score_rrf × (1 + α·s)        α = 0.3 (provisional)
  ```

  Bounded: a negative weight can demote but never removes an item that is the **only** support for a required slot. Feedback never affects eligibility.
- **Generalization:** similar queries inherit weights through signature similarity × weight, capped at one hop.
- **Evaluation:** relevance@k before vs after on held-out repeated-query pairs, plus a check that answer correctness does not drop.

### Trust calibration (Should, MVP 2, longitudinal)

- **Trust score:** per user and per explanation type. `trust = (yes + 0.5·partial + 1) / (n + 2)`.
- **Reporting:** weekly trend.
- **Calibration analysis (the research contribution):** the correlation between the user's convincing ratings and the objective grounding quality of the same explanation (citation accuracy judged blind). A well-calibrated system is one where objectively better-supported explanations are rated more convincing. Reported as the AUC of "convincing = yes" predicting "grounding = fully supported". Response-rate target: ≥ 50% of shown explanations rated during the pilot.

### Idempotency, rollback and reconciliation

| Concern | Mechanism |
|---|---|
| Duplicate submissions | Unique `client_event_id`; the API replays the stored response |
| Out-of-order toggles | Last event by `created_at` per (target, type) wins; ties broken by `feedback_event_id` |
| Handler failure after the event is stored | The event stays `accepted`, handler status `pending`; the relay retries (≤ 5), then dead letter plus an admin view. The user sees "saving…" then an error with retry. |
| Rollback of a bad correction | The user re-corrects (a new version), or undoes within 10 minutes (a compensating event restores the prior current version). Both are audited. |
| Aggregate drift | A nightly job recomputes aggregates from `feedback_events` and compares; mismatches are logged as a metric. |

### QA cases

1. Correct a deadline → new answer uses v2; the history question "what was the original deadline?" returns v1 labelled as superseded.
2. Mark evidence "not relevant" 3× → the item drops below the top-5 for a similar query; answer correctness is unchanged on a control set.
3. Mark an explanation "not convincing" → retrieval weights are unchanged (asserted by test).
4. Snooze a suggestion → the need label is unchanged; the suggestion reappears after `until` only if still needed.
5. Delete a fact while a suggestion citing it is scheduled → the notification is cancelled with `STATE_CHANGED`.
6. Duplicate feedback POST with the same `client_event_id` → one row, identical response.
7. Feedback on another user's target ID → 404 and a security audit event.

---

## Canonical Data Model

### Incremental schema rollout matrix

The tables below describe the end-state model. They are introduced through small forward-only Alembic migrations aligned with the MVP that first needs them; the complete schema is not created in one migration.

| Delivery outcome | Schema groups introduced | Migration proof |
|---|---|---|
| Foundation | `users`, `user_profiles`, `auth_identities`, `sessions`, `consents`, `audit_log`, `config_versions`, `outbox_events`, basic `sources` and `connected_accounts` | RLS and role tests; canonical write and outbox event in one transaction; rollback/restore rehearsal on synthetic data |
| MVP 1 grounded memory | `artifacts`, `source_items`, `document_versions`, `chunks`, `evidence`, `facts`, `fact_versions`, fact/evidence joins, chat/citations, projection state, deletion requests/tasks | Upload→fact→citation scenario; correction/supersession; verified deletion from PostgreSQL, objects and Chroma |
| MVP 2 world model | `entities`, aliases, identity candidates/decisions/redirects, relationships/evidence, conflicts, commitments, meeting briefs, connector cursors/jobs/channels | Reversible merge/unmerge; conflict history; Neo4j rebuild/reconciliation; permission counterfactuals |
| MVP 3 proactivity | goals, goal events, milestones/dependencies, tasks, checkpoints, plans, work sessions, activity/behaviour tables, needs, candidates, timing, suggestions, feedback and notification tables | Goal state-machine tests; typed-feedback isolation; need/timing/suggestion records; cancellation on state change |
| MVP 4 actions and extension | action proposals/confirmations/executions, extension devices/tokens/events, OCR metadata, export records and full deletion/retention operations | Confirmation hash and idempotency tests; extension contract tests; OCR confidence path; recovery and delete-all drills |
| MVP 5 evaluation and pilot | evaluation runs/results/judgements, model registry, frozen manifests, pilot instruments and research-consent/reporting records | Frozen-run reproducibility; synthetic/real access separation; locked-test audit |

For a breaking change, use **expand → backfill/migrate → switch readers/writers → verify → contract**. A migration cannot combine an unrelated feature group merely for convenience. Every migration includes an RLS test, data-class access test, downgrade/restore note and affected projection/reconciliation procedure.

### Conventions

| Convention | Rule |
|---|---|
| Keys | UUIDv7 primary keys, generated in the application. **The PK is the canonical ID used across PostgreSQL, Chroma (document ID) and Neo4j (`canonical_id` property).** Chunk IDs are UUIDv5 for determinism. |
| Tenancy | Every user-scoped table has `user_id uuid NOT NULL`. RLS policy `USING (user_id = current_setting('app.user_id')::uuid)`. The application role `app_rw` has no BYPASSRLS. Migration role `app_owner`. The read-only evaluation role `eval_ro` is restricted to synthetic users (`users.data_class = 'synthetic'`). |
| Foreign keys | `ON DELETE RESTRICT` on content tables. Deletion goes through C29 (tombstones and projection cleanup first). |
| Time | `timestamptz` in UTC; user timezone stored on `users`; valid time (`valid_from`/`valid_until`) is separate from transaction time (`created_at`). |
| Versioning | `row_version int` (optimistic concurrency and projection version) on mutable aggregates. Append-only `*_versions` tables for facts, relationships and documents. |
| Enums | `text` + CHECK constraint (easier migrations); values listed below. |
| Sensitive text | Stored in PostgreSQL on an encrypted volume. OAuth tokens are additionally encrypted with application-level AES-256-GCM (key ID recorded). Content is never copied into audit or log tables. |
| Data class | `users.data_class ∈ {synthetic, real}`, copied to `evidence.data_class`. It drives LLM gateway policy and evaluation access. |

### Shared enums

These independent dimensions answer retention, claim state, stability, verification and information-type questions. They must not be collapsed into one status or confidence field.

| Enum | Values |
|---|---|
| `claim_status` | `pending_verification`, `current`, `disputed`, `superseded`, `deleted` |
| `claim_stability` | `behavioural`, `time_sensitive`, `stable` |
| `verification` | `unverified`, `source_verified`, `user_confirmed` |
| `retention_tier` | `temporary`, `possible_interest`, `durable` |
| `info_type` | `observation`, `asserted_fact`, `inference`, `preference`, `prediction` |
| `source_authority` | `user_correction`, `user_explicit`, `authoritative_issuer`, `system_of_record`, `direct_participant`, `informal_third_party`, `derived_inference`, `unknown` |
| `connection_status` | `connected`, `paused`, `reauth_required`, `disconnected` |
| `retained_data_policy` | `usable`, `excluded`, `delete_requested`, `deleted` |
| `retrieval_blocked_reason` | `none`, `permission_lost`, `excluded`, `deleting`, `consent_withdrawn`, `sensitivity` |
| `identity_resolution_status` | `candidate`, `needs_review`, `merged`, `separate`, `rejected` |
| `sensitivity` | `normal`, `personal`, `sensitive`, `restricted` |
| `privacy_level`  | `private`, `metadata_only`, `full` (`private` never reaches the backend; stored only in rules) |
| `data_class` | `synthetic`, `real` |

### Identity, access and consent

| Table | Key fields | Indexes / constraints | Versioning | Retention and deletion |
|---|---|---|---|---|
| `users` | id, email (citext), display_name, timezone, locale, status {active, deletion_pending, deleted}, data_class, created_at | unique(email) | row_version | Account deletion → all user data purged; a minimal `deleted_accounts(id_hash, deleted_at)` row kept for audit |
| `user_profiles` | user_id PK, preferred_format, notification_mode {off, minimal, balanced, high}, quiet_hours jsonb, critical_opt_in bool, language_prefs | — | row_version | With the user |
| `auth_identities` | id, user_id, kind {password, google_oidc}, subject/email, password_hash (argon2id), created_at | unique(kind, subject) | — | With the user |
| `sessions` | id, user_id, created_at, last_seen, expires_at, ip_hash, ua_hash, reauth_at, revoked_at | idx(user_id), idx(expires_at) | — | Expired sessions purged after 30 d |
| `devices` | id, user_id, device_type {chrome_extension}, install_id, ext_version, contract_version, status {active, revoked}, registered_at, last_seen | unique(user_id, install_id) | — | Revoked devices purged after 90 d |
| `device_tokens` | id, device_id, refresh_hash, family_id, issued_at, expires_at, rotated_from, revoked_at | idx(family_id) | rotation chain | Purged 30 d after expiry |
| `consents` | id, user_id, consent_type {product, research_participation, research_reporting, source:{source_id}, extension_collection}, version, text_hash, granted_at, withdrawn_at | idx(user_id, consent_type) | append-only | Kept for the account lifetime plus the research-retention period  |
| `support_access_grants` | id, user_id, granted_to, purpose, expires_at, created_by, audit_ref | — | — | Kept 1 year (audit) |

### Sources, connectors and sync

| Table | Key fields | Indexes / constraints | Notes |
|---|---|---|---|
| `connected_accounts` | id, user_id, provider {google, github, atlassian}, provider_account_hash, display_email, scopes_granted text[], status connection_status, oauth_mode {testing, internal, production}, last_error_code | unique(user_id, provider, provider_account_hash) | One per external account |
| `oauth_tokens` | connected_account_id PK, enc_access, enc_refresh, key_id, access_expires_at, refresh_expiry_hint, rotated_at | **separate schema `secrets`**; readable only by role `connector_rw` | Deleted on disconnect (all options) after a revocation attempt |
| `sources` | id, user_id, connected_account_id?, source_type {upload, gcal_calendar, gdrive_file, gmail_label, gtasks_list, github_repo, jira_project, contacts, extension_device}, provider_container_id, display_name, connection_status, retained_data_policy, retrieval_blocked_reason, collection_started_at, collection_stopped_at, default_authority, default_reliability, default_sensitivity | unique(user_id, source_type, provider_container_id) | Implements source-level collection, retrieval and retained-data policy |
| `source_permissions` | source_id, purpose {chat, proactive, planning, actions, research_export}, allowed bool, updated_at | PK(source_id, purpose) | Backend-enforced toggles |
| `privacy_rules` | id, user_id, device_id?, scope {site, page}, pattern_normalized, level privacy_level, origin {user, sensitive_default}, rule_version | unique(user_id, scope, pattern_normalized) | Mirror of extension rules; the extension remains the enforcement point |
| `sync_cursors` | source_id PK, cursor_type {calendar_sync_token, gmail_history_id, drive_page_token, tasks_updated_min, people_sync_token, github_since, jira_updated}, value, obtained_at, full_sync_required bool | — | 410/404/EXPIRED → `full_sync_required` |
| `sync_jobs` | id, user_id, source_id, kind {initial, incremental, reconcile, webhook, manual}, status {queued, running, succeeded, partial, failed, dead}, items_seen/changed/deleted, cursor_before, cursor_after, started_at, finished_at, error_code | idx(source_id, started_at desc) | 90-day retention |
| `sync_failures` | id, sync_job_id, provider_item_id, error_class {retryable, non_retryable, auth, rate_limited, malformed}, attempts, next_retry_at, dead_lettered_at, resolution | idx(dead_lettered_at) | Manual review queue |
| `webhook_channels` | id, user_id, source_id, provider, channel_id, resource_id, token_hash, expires_at, status {active, renewing, stopped} | idx(expires_at) | Renewal scheduler |
| `webhook_receipts` | provider, delivery_id, received_at, channel_id, verified bool, enqueued_job_id | PK(provider, delivery_id) | 14-day retention |

### Source items, artifacts, documents, chunks

| Table | Key fields | Indexes / constraints | Deletion |
|---|---|---|---|
| `source_items` | id, user_id, source_id, provider_item_id, item_kind {file, email_message, calendar_event, task, issue, pull_request, commit, contact, browser_visit, upload}, provider_version (etag/revision), content_hash, provider_modified_at, first_seen_at, last_seen_at, status {active, deleted_at_provider, excluded, deleted}, privacy_level, sensitivity, origin_fingerprint, data_class | unique(source_id, provider_item_id); idx(user_id, content_hash) | Cascade to versions, chunks, evidence and derived data; tombstone on content_hash + provider_item_id |
| `artifacts` | id, user_id, source_item_id, object_key, mime, size_bytes, sha256, created_at | unique(user_id, sha256) (duplicate detection) | Object deleted; key recorded in `deletion_tasks` |
| `document_versions` | id, user_id, source_item_id, version_no, artifact_id?, provider_revision_id?, content_hash, parse_status {queued, parsing, parsed, partial, failed, too_large}, page_count, ocr_used, ocr_mean_conf, language, searchable bool, created_at | unique(source_item_id, version_no) | Older versions kept (history) unless the item is deleted |
| `chunks` | id (UUIDv5), user_id, document_version_id, ordinal, text, char_start, char_end, page, heading_path, token_count, text_hash, language, ocr_confidence, tsv (generated) | GIN(tsv); idx(document_version_id, ordinal) | Deleted with the version |
| `embedding_refs` | id, user_id, owner_type {chunk, fact_version, entity, observation, memory_item}, owner_id, collection, embedding_model_version, projected_version, status {pending, projected, removed, failed} | unique(owner_type, owner_id, embedding_model_version) | Removal job |

### Evidence, extraction, facts and memory

| Table | Key fields | Indexes / constraints | Versioning | Deletion |
|---|---|---|---|---|
| `evidence` | id, user_id, source_item_id, document_version_id?, chunk_id?, span_start, span_end, excerpt_hash, evidence_time, observed_at, source_authority, source_reliability (0–1), origin_fingerprint, sensitivity, data_class | idx(source_item_id); idx(origin_fingerprint) | Immutable | Deleted with the source item; a tombstone prevents re-ingestion |
| `extraction_runs` | id, user_id, document_version_id, task {entities, claims, commitments, goals, preferences}, model_key, prompt_version, config_version, status, tokens_in/out, latency_ms, error_code | idx(document_version_id) | Immutable | 1-year retention (evaluation provenance) |
| `extraction_proposals` | id, user_id, extraction_run_id, kind {entity_mention, claim, relation, commitment, goal, preference}, payload jsonb, evidence_id, span, status {pending, accepted, rejected, merged, superseded}, decided_by {rule, identity_service, world_state, user} | idx(status) | Immutable payload | With evidence |
| `facts` | id, user_id, subject_entity_id, predicate, qualifier_key, claim_key (hash), group_status {resolved, disputed, unresolved}, current_version_id?, row_version | unique(user_id, claim_key) | row_version | Deleted when all versions are deleted |
| `fact_versions` | id, user_id, fact_id, value jsonb, value_display, info_type, valid_from, valid_until, evidence_time, claim_status, claim_stability, verification, retention_tier, source_authority, source_reliability, confidence, confidence_components jsonb, independent_support_count, supersedes_version_id, superseded_by_version_id, selection_reason_code, selection_reason_detail, stale_after, sensitivity, extraction_run_id?, created_by {system, user}, created_at | idx(fact_id, created_at); partial idx where claim_status='current' | **Append-only** (status columns are the only mutable fields; every change is audited) | `deleted` status + content nulling + tombstone; row kept until cascade verification completes, then hard-deleted |
| `fact_version_evidence` | fact_version_id, evidence_id, role {supports, contradicts, context} | PK(both) | — | Cascade |
| `memory_items` | id, user_id, kind {fact, preference, observation, interest, commitment, document_summary}, ref_table, ref_id, title, retention_tier, saved bool, pinned bool, last_used_at, expires_at? | idx(user_id, kind); idx(expires_at) | row_version | The user-facing "what the AI knows" registry; deleting it deletes the referent through the cascade |
| `commitments` | id, user_id, description, owner_entity_id, counterparty_entity_id?, due_at?, due_precision {date, datetime, none}, status {open, done, cancelled, uncertain}, fact_id?, evidence ids via link | idx(user_id, status, due_at) | row_version | Cascade |
| `suppression_rules` | id, user_id, kind {observation, fact_claim_key, topic, need_type, url_hash}, key, created_at, lifted_at | unique(user_id, kind, key) | — | User-managed |

### Entities, identity and relationships

| Table | Key fields | Indexes / constraints | Notes |
|---|---|---|---|
| `entities` | id (canonical_entity_id), user_id, entity_type {Person, Organization, Project, Goal, Course, Topic, Skill, Resource, Event, Document}, display_name, is_self bool, status {active, merged, deleted}, sensitivity, row_version | idx(user_id, entity_type); unique(user_id) where is_self | Goal/Event/Document entities mirror their canonical domain rows |
| `entity_aliases` | id, entity_id, alias_type {name, email, handle, github_login, jira_account}, value_normalized, value_hash, source_type, evidence_id, verified bool, is_role_account bool | idx(user_id, alias_type, value_hash) | Role accounts (info@, team@) flagged, never used for auto-merge |
| `identity_candidates` | id, user_id, mention_proposal_id, candidate_entity_id?, source_type, features jsonb, score, policy_version, status identity_resolution_status, decided_at, decided_by | idx(status) | Review queue for `needs_review` |
| `identity_decisions` | id, user_id, decision {merge, unmerge, keep_separate, create}, entity_ids uuid[], candidate_id?, reason_code, actor {system, user}, created_at | — | Append-only, so unmerge is possible |
| `entity_redirects` | from_entity_id PK, to_entity_id, decision_id | — | Reads follow redirects; unmerge deletes the redirect and restores aliases |
| `relationships` | id, user_id, subject_entity_id, predicate, object_entity_id, owner_entity_id, rel_status {current, former, possible}, valid_from, valid_until, claim_status, confidence, selection_reason_code, supersedes_id, created_at | idx(subject, predicate); idx(object) | Append-only versions; "Ali's supervisor" is owned by Ali, not the user  |
| `relationship_evidence` | relationship_id, evidence_id, role | PK | — |

### Behaviour

`activity_events`, `behaviour_features`, `feature_support`, `behaviour_observations` and `observation_support` are defined in the Behaviour Observation Architecture.

- **Retention (provisional):** activity events 180 days; features 90 days; observations until expired plus 30 days, or until deleted. Values are calibrated and frozen before the pilot.

### Goals, planning, time

| Table | Key fields | Notes |
|---|---|---|
| `goals` | id, user_id, title, description, goal_type {one_off, recurring}, status {draft, active, paused, completed, changed, abandoned}, target_date, completion_condition, completion_condition_confirmed bool, project_entity_id?, priority {low, normal, high}, origin {user, onboarding, extraction_confirmed}, row_version | Status changes only by the user or confirmed provider state |
| `goal_events` | id, goal_id, event {created, status_changed, target_changed, condition_changed}, before, after, actor, evidence_id?, created_at | Append-only history |
| `milestones` | id, user_id, goal_id, order_index, title, due_at, estimate_hours, completion_condition, status {planned, in_progress, done, skipped, obsolete}, row_version | |
| `milestone_dependencies` | milestone_id, depends_on_milestone_id | DAG enforced in C36 |
| `tasks` | id, user_id, title, status {open, done, cancelled}, due_date, due_precision, milestone_id?, goal_id?, source_item_id? (Google Tasks link), provider_task_id?, row_version | Canonical tasks; provider-linked when synced |
| `checkpoints` | id, user_id, goal_id, milestone_id?, planned_for, reported_at, planned_progress, reported_progress, status {pending, met, partially_met, missed, not_applicable}, report_source {user, provider_verified}, evidence_id? | Secondary outcome |
| `plans` | id, user_id, goal_ids uuid[], status {proposed, accepted, partially_accepted, rejected, superseded, expired}, horizon_start/end, proposal jsonb, runner_up jsonb, evidence_ids uuid[], config_version, agent_run_id | |
| `work_sessions` | id, user_id, plan_id, milestone_id?, start_at, end_at, status {proposed, scheduled, done, missed, cancelled}, calendar_action_id?, reported_actual_minutes? | |
| `calendar_events` | id, user_id, source_item_id, calendar_source_id, title, start_at, end_at, all_day, tz, status {confirmed, tentative, cancelled}, organizer_entity_id?, attendee_entity_ids uuid[], event_kind {meeting, focus, deadline, class, other}, linked_project_entity_id?, recurring_master_id?, provider_etag, row_version | Descriptions go to chunks, not columns. Location minimized. |
| `deadlines` | id, user_id, subject_ref, due_at, due_precision, fact_version_id, status {open, met, missed, cancelled, superseded} | Derived from current fact versions (a projection within PostgreSQL) |
| `meeting_briefs` | id, user_id, calendar_event_id, status {generated, viewed, outdated}, brief jsonb, evidence_ids, agent_run_id, config_version | `outdated` when supporting facts change |

### Conversations and messages

| Table | Key fields | Retention |
|---|---|---|
| `chat_sessions` | id, user_id, title, created_at, archived_at | User-controlled; deleted with the account |
| `chat_messages` | id, session_id, user_id, role {user, assistant, system_notice}, content, agent_run_id?, condition, created_at | As sessions |
| `message_citations` | message_id, claim_index, evidence_id, fact_version_id? | Cascade |
| `email_threads` | id, user_id, source_id, provider_thread_id, subject_hash, participant_entity_ids uuid[], last_message_at | With the source |
| `email_messages` | id, user_id, thread_id, source_item_id, from_entity_id, to_entity_ids, sent_at, has_attachments | Body → document_versions/chunks; with the source |

### Proactivity, notifications, feedback

| Table | Key fields |
|---|---|
| `need_predictions` | id, user_id, need_type, subject_refs jsonb, need_confidence, components jsonb, reason_codes text[], evidence_ids uuid[], status, detected_at, valid_until, config_version |
| `suggestion_candidates` | id, user_id, need_prediction_id, candidate_type, content jsonb (field → evidence_ids), rank, p_score, p_components jsonb, runner_up_of?, losing_factors jsonb, agent_run_id |
| `timing_decisions` | id, user_id, candidate_id, decision {deliver_now, schedule_at, bundle, in_app_only, suppress}, scheduled_for?, timing_confidence, components jsonb, reason_codes, decided_at |
| `suggestions` | id, user_id, candidate_id, status {pending, delivered, suppressed, cancelled, accepted, rejected, dismissed, snoozed, expired, acted, completed, not_completed}, suppression_reason?, delivery_level {silent, insight, normal, high, critical}, delivered_at, confidence_bundle jsonb (all separately stored confidence components), evidence_ids, config_version |
| `snoozes` | id, user_id, suggestion_id, scope {item, topic, need_type}, until |
| `scheduled_notifications` | id (UUIDv5), user_id, suggestion_id, channel, scheduled_for, status {pending, sent, cancelled, failed}, cancel_reason |
| `notifications` | id, user_id, suggestion_id?, kind {suggestion, identity_review, sync_error, action_result, digest, system}, title, body_ref, created_at, read_at |
| `notification_deliveries` | id, notification_id, channel {in_app, email}, status {queued, sent, delivered, opened, acted, failed, cancelled, unknown}, provider_message_id, ts |
| `feedback_events` | Typed feedback event schema |
| `query_signatures` | id, user_id, centroid_ref (Chroma ID), example_count, created_at |
| `retrieval_feedback_weights` | user_id, signature_id, item_id, pos, neg, updated_at (rebuildable) |
| `trust_aggregates` | user_id, explanation_type, week, yes, partial, no (rebuildable) |
| `suggestion_stats` | user_id, need_type, candidate_type, shown, accepted, rejected, dismissed, snoozed, ignored (rebuildable) |

### Actions

| Table | Key fields |
|---|---|
| `action_requests` | id, user_id, action_type {calendar.create_event, calendar.update_event_time, calendar.cancel_event, tasks.create, tasks.update, tasks.complete, internal.reminder}, risk_class {R0–R5}, target_ref, payload jsonb, payload_hash, origin {user_request, suggestion, plan}, suggestion_id?, plan_id?, evidence_ids, status {draft, awaiting_confirmation, confirmed, executing, succeeded, failed, partially_failed, cancelled, expired, reverted}, preauthorization_id?, created_at, expires_at |
| `action_confirmations` | id, action_request_id, payload_hash, session_id, reauth_at?, confirmed_at, ip_hash |
| `action_executions` | id, action_request_id, attempt, idempotency_key, provider_request_meta, provider_object_id, response_code, verified_state jsonb, verified_at, error_class |
| `action_compensations` | id, action_request_id, compensation_type {delete_created, restore_previous_time, uncancel_not_supported, reopen_task, restore_task_fields}, inverse_payload, status {available, executed, not_available, failed}, executed_at |
| `preauthorizations` | id, user_id, connector, action_type, target_scope, context_ref, sensitivity_limit, frequency, time_window, count_limit, used_count, expires_at, revoked_at |

### Operations, versioning, evaluation, audit, deletion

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
| `config_versions` | id (e.g. `cfg_validation_a`), parent_id, content jsonb, content_hash, created_by, created_at, frozen bool, frozen_at | A frozen config is immutable |
| `prompt_versions` | id, task, version, template, hash, created_at, frozen bool | |
| `model_registry` | model_key, task, role {champion, fallback, candidate, retired}, provider, artifact, revision, tokenizer, quantization, engine, context_length, license, data_policy {synthetic_only, real_allowed}, hardware_profile, decoding jsonb, registered_at |  fields |
| `dataset_versions` | id, dataset {rpwc, worlds_dev, worlds_val, worlds_test, extraction_gold, identity_gold, …}, version, partition {model_selection, development, validation, locked_test, pilot}, world_ids, content_hash, storage_uri, access_class {open, restricted, locked} | Locked-test access audited |
| `eval_runs` | id, dataset_version_id, condition, config_version, git_sha, model_keys, prompt_versions, started_at, finished_at, status, is_final bool, metrics jsonb | `is_final` only with a frozen config |
| `eval_case_results` | eval_run_id, case_id, output_ref, auto_scores jsonb, latency_ms, error | |
| `annotations` | id, case_id, eval_run_id?, annotator_id, rubric, scores jsonb, blinded bool, adjudication_of?, created_at | |
| `audit_log` | seq, user_id?, actor {user, system, admin, support}, action, target_type, target_id, details jsonb (IDs only), ip_hash, created_at, prev_hash, row_hash | Append-only; INSERT-only grant |
| `deletion_requests` | id, user_id, scope {item, source, period, all_data, account}, target, requested_at, status {pending, in_progress, completed, partially_failed}, verified_at, report jsonb | |
| `deletion_tasks` | id, request_id, store {postgres, chroma, neo4j, object, redis, langfuse, backups_note}, target_ids_ref, status, attempts, verified bool | |
| `tombstones` | id, user_id, kind {content_hash, provider_item, url_hash, claim_key, entity_alias}, key_hash, reason {user_delete, source_delete}, created_at, expires_at | Contains no content |
| `exports` | id, user_id, status, object_key, expires_at, created_at | Link expires in 24 h; object deleted after 72 h |

### Controlled predicate vocabulary (initial)

| Predicate class | Examples | Default stability | Default `stale_after` |
|---|---|---|---|
| Schedule | `has_deadline`, `event_time`, `due_date` | time_sensitive | Until the date passes, then `valid_until` closes |
| Role/relationship | `supervised_by`, `member_of`, `works_on` | stable (relationships use `rel_status`) | 180 days without reinforcement → shown "needs verification" |
| Contact/identity | `email_of`, `handle_of` | stable | 365 days |
| Status | `project_status`, `milestone_status` | time_sensitive | 30 days |
| Preference (explicit) | `prefers_format`, `prefers_notification_style` | stable | none (changes only by new evidence or correction) |
| Descriptive | `course_code`, `project_title`, `topic_of` | stable | none |

### Derived stores

**Chroma (rebuildable semantic index):**

- **One collection per user and content kind and embedding version**, e.g. `u_{userid}_chunks_bge-base-v1`, `u_{userid}_facts_…`, `u_{userid}_entities_…`, `u_{userid}_sigs_…`.
  - Strong isolation for 5–10 real users plus synthetic worlds.
  - Deletion of an account = drop its collections.
  - Re-embedding = build a new versioned collection, then switch the pointer in `config_versions`.
- **Metadata on every vector:** `canonical_id`, `user_id`, `source_type`, `source_id`, `content_hash`, `embedding_model_version`, `sensitivity`, `evidence_time`, `claim_status` (facts), `projected_version`.
- **Filtering:** metadata is used for pre-filtering only. **Eligibility is always decided by PostgreSQL revalidation.**

**Neo4j (capability-triggered projection; enabled at MVP 2 by flag `capability.graph`):**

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

### Outbox, projection, reconciliation and backfill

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
   - Used when the graph capability is enabled (MVP 2), for the extension's earlier evidence and for re-embedding.

---

## Memory, Conflict and Identity Policies

The policies below define the canonical memory, conflict and identity behaviour. Numerical values remain provisional.

### Four independent dimensions

| Dimension | Answers | Field(s) | Who changes it |
|---|---|---|---|
| Lifecycle / retention tier | How strongly and how long to retain it? | `retention_tier`, `expires_at` | C13 lifecycle rules; user Save/Delete |
| Factual claim status | What is the factual state of this version? | `claim_status` | C13 conflict resolution; user correction |
| Stability / time sensitivity | How does time affect reliability? | `claim_stability`, `stale_after`, `valid_until` | Set at creation from the predicate class |
| Verification | Who vouches for it? | `verification` | Source verification rules; user confirm |
| **Retrieval eligibility** | May it influence an output now? | **computed** by `retrieval_eligibility` | Nobody writes it; it is derived |

**Invariants (CHECK constraints or triggers):**

- `claim_status = 'deleted'` ⇒ content nulled, excluded everywhere, regardless of tier.
- `claim_stability = 'behavioural'` ⇒ the row belongs to observations/interests, never to `facts` for stable predicates.
- `verification = 'user_confirmed'` ⇒ not demotable by passive evidence.
- At most one `current` version per fact (partial unique index); zero is allowed when the group is `disputed`.

### Decay and staleness

- **Stable facts:** confidence does not change with time alone. Only new evidence, correction, contradiction, deletion or an explicit `valid_until` changes them.
- **Time-sensitive facts:**
  - When `now > stale_after`, the fact stays `current` but carries `freshness_state = stale` (computed).
  - Retrieval returns it with a "may be out of date" label.
  - Proactive gate `FRESH` blocks notifications that depend on it.
  - A verification prompt may be queued (budgeted).
  - When `valid_until` passes, the fact answers historical questions only.
- **Behavioural observations and browser interests:** the behavioural weakening rules and extension lifecycle.
- **Relationships:** `former` status on explicit evidence ("my former supervisor"); `possible` stays possible until confirmed. No automatic decay; "needs verification" after the class's `stale_after`.

### Global conflict hierarchy and algorithm

**Ordered authority levels:**

1. `user_correction`
2. `authoritative_issuer` / `system_of_record` (e.g. a syllabus from the instructor for course deadlines; the calendar organizer's event for meeting time)
3. `direct_participant` evidence with high reliability (direct statement by a party to the commitment)
4. **Newer** evidence from an equally reliable source — only for `time_sensitive` claims
5. Repeated **independent** corroboration (distinct `origin_fingerprint`)
6. Older evidence
7. `derived_inference` / uncertain

**Authority map (initial and provisional until validation):**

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

### Retrieval eligibility

```sql
-- conceptual definition; implemented as a SQL function returning (eligible bool, reason text)
retrieval_eligibility(record, as_of, purpose, include_history):=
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
  AND (record.retention_tier <> 'temporary' OR purpose IN ('chat','memory_view'))  -- provisional
```

Every retriever, the proactive gates and the action preconditions call this function. Unit tests cover each clause.

### Identity resolution (backend-owned)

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

5. **Policy per source type** (all provisional, calibrated on `identity_gold` validation data, frozen at MVP 5):

| Source | Auto-merge | Ask user | Keep separate | Special rules |
|---|---|---|---|---|
| Browser  | Verified same email (non-role); or score > 0.90 **and** same context | 0.50–0.90 | < 0.50 | Never auto-merge uncertain people |
| Gmail / Calendar headers | Exact email (non-role) | Name-only match with context, 0.60–0.90 | < 0.60 | Display name alone never merges |
| Contacts | Contact record links aliases authoritatively (user-maintained) | — | — | Treated as `user_explicit` alias evidence |
| GitHub / Jira | Login already linked to a verified email alias | Login ↔ name similarity with context | otherwise | — |
| LLM extraction from documents | Never auto-merge on name alone; exact email only | ≥ 0.70 with context | < 0.70 | "I"/"me"/the user's name → `is_self` entity (MVP 2 requirement) |

6. **Review UX:** the "Same person / Different people / Not sure" control. "Not sure" sets `separate` with a 30-day re-ask suppression. Review items count toward the insight budget.
7. **Unmerge:** reverses `entity_redirects`, restores alias ownership and re-projects affected facts and relationships (via outbox). An automated test covers the merge → unmerge → graph equality round-trip.
8. **Evaluation:** pairwise precision/recall/F1 and cluster B-cubed on `identity_gold`. **False-merge rate is the primary safety metric** (target ≤ 2%, provisional).

### Forgetting behaviours and their tests

| Behaviour | Mechanism | Test |
|---|---|---|
| Expired temporary information not retrieved | `expires_at` job sets `claim_status`/tier; eligibility excludes it | Replay timeline past expiry; query → absent |
| Demoted information has reduced influence | Tier affects ranking weight (possible_interest × 0.5, provisional) | Rank comparison before/after demotion |
| Deleted evidence cannot reappear | Cascade + tombstone + reconciliation | Delete, then re-sync the same provider item, re-upload the same file and query the vector/graph directly → absent |
| Superseded facts don't answer current questions | Eligibility + false-premise check in C17 | Current-state questions on supersession pairs; false-premise questions → correction |
| Long-term facts persist | No mechanical decay for stable facts | 90-day simulated gap → still answered |

---

## API and Event Contracts

### Conventions

| Topic | Rule |
|---|---|
| Versioning | URL major version (`/api/v1`, `/ext/v1`). Additive changes are minor (documented in `CHANGELOG-API.md`); breaking changes need a new major version with both served for ≥ 4 weeks. The extension contract is versioned separately (`ext-contract` semver) under semantic compatibility rules. |
| Schema source | Pydantic models in `packages/contracts-py` → OpenAPI 3.1 + JSON Schema export → `packages/contracts-ts` (generated types) → `packages/api-client`. CI fails if generated artifacts drift. |
| Errors | RFC 9457 `application/problem+json` with `type`, `title`, `status`, `code` (stable machine code), `retryable` (bool), `retry_after_s`. |
| Idempotency | `Idempotency-Key` required on POSTs that create or mutate (uploads, feedback, actions, deletions, extension batches). |
| Concurrency | `ETag` / `If-Match` on mutable resources (facts correction, goals, plans). A mismatch returns 412. |
| Pagination | Cursor based (`?cursor=&limit=`, max 100). |
| Streaming | SSE (`text/event-stream`) for chat and job status. |
| Authorization | Every resource ID lookup is scoped by the session user; foreign IDs return 404, never 403, to avoid existence leaks. |

### Endpoint catalogue (web, `/api/v1`)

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
| Feedback | `POST /feedback` | All feedback | 1 |
| Actions | `POST /actions` (draft), `GET /actions/{id}` (preview + payload_hash), `POST /actions/{id}/confirm` `{payload_hash}`, `POST /actions/{id}/cancel`, `POST /actions/{id}/undo`, `GET /actions?status=`, `POST /actions/stop-all`, `GET/POST/DELETE /preauthorizations` | Bounded actions | 4 |
| Notifications | `GET /notifications`, `POST /notifications/{id}/read` | In-app | 1 |
| Privacy | `POST /exports` (reauth), `GET /exports/{id}`, `POST /deletions` `{scope, target}` (reauth for `all_data`/`account`), `GET /deletions/{id}` | Export and delete | 1 (delete) / 4 (export) |
| Audit | `GET /audit` (user-visible subset) | Transparency | 4 |
| Admin/eval (role-gated) | `POST /eval/runs`, `GET /eval/runs/{id}`, `GET /eval/metrics`, `GET /ops/dead-letters`, `POST /ops/dead-letters/{id}/retry` | Internal evaluation view | 1+ |
| Health | `GET /healthz` (liveness), `GET /readyz` (dependencies) | Operations | 0 |

### SSE event types (chat and status)

- `run.started {run_id, workflow}`
- `run.status {stage}` — stages: `retrieving`, `checking_evidence`, `generating`, `verifying`
- `answer.delta {text}`
- `answer.citation {claim_index, evidence_id}`
- `answer.completed {message_id, grounding: pass | partial}`
- `answer.abstained {reason_code, missing_slots}`
- `run.error {code, retryable}`
- `job.progress {document_id, stage, pct}`

### Workflow identifiers

`cross_source_qa`, `meeting_prep`, `plan_sessions`, `goal_decompose`, `drift_checkin`, `daily_briefing`, `catch_up`, `contradiction_review`, `commitment_tracking`, `research_discovery`, `action_request`, `onboarding_interview`.

### Internal event envelope (outbox → queue)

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

### Event catalogue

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

### Error classification (shared by the API, connectors and the extension)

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

## Connector and Synchronization Architecture

All connectors use the shared SDK and lifecycle requirements below.

### Provider-verification checklist

Before implementation of each real connector begins—and again before Pilot Readiness—the Platform workstream records a provider verification entry. Provider limits are operational configuration, not permanent architectural facts.

| Check | Required record |
|---|---|
| Official sources | Titles and URLs of official authentication, scopes, API, quota, webhook, retention and verification documentation |
| Verification date | UTC date on which the documentation and provider console were checked |
| Application mode | Testing, internal, external/published or equivalent; registered-test-user constraints |
| Requested scopes | Exact scopes, sensitivity/restriction class, capability justification and least-privilege alternative considered |
| Consent and verification | Consent-screen, domain, publisher, security-assessment or review requirements and effect on the FYP route |
| Token lifecycle | Access/refresh lifetimes, rotation, revocation, reauthorization and testing-mode expiry behaviour |
| Synchronization | Initial/incremental cursor, pagination, deletion, reconciliation and push/poll semantics |
| Webhook security | Signature/token/JWT verification, replay protection, endpoint validation and channel renewal |
| Limits | Current quotas, per-user/project limits, retry headers and documented rate-limit behaviour |
| Data policy | Collected/minimized fields, retention, model-provider exposure and real/synthetic eligibility |
| Failure fallback | Mock fixtures, uploaded-evidence route or reduced capability that preserves evaluated workflows |
| Evidence | Reviewer, implementation ticket, fixture/contract tests and approval status |

Quota numbers, channel lifetimes, retry counts, polling intervals and historical windows are loaded from versioned connector configuration. Values written in the connector designs are initial assumptions and must be reconciled with the latest verification entry before implementation and deployment.

These checks are implementation-verification tasks, not unresolved scope blockers. A provider limitation activates the documented mock/upload/reduced-capability fallback and cannot silently expand permissions or invalidate the primary evaluation path.

### Connector SDK interface

```python
class Connector(Protocol):
    provider: Provider
    def required_scopes(self, capability: Literal["read", "write"]) -> list[str]:...
    async def begin_authorization(self, ctx: AuthContext, capability) -> AuthRedirect:...   # PKCE + state
    async def complete_authorization(self, ctx, code, state) -> ConnectedAccount:...
    async def refresh(self, account) -> TokenSet:...                     # rotation-safe (CAS update)
    async def revoke(self, account) -> RevocationResult:...
    async def list_selectable_sources(self, account) -> list[SelectableSource]:...
    async def initial_sync(self, source, budget: SyncBudget) -> SyncResult:...
    async def incremental_sync(self, source, cursor: Cursor, budget) -> SyncResult:...
    async def reconcile(self, source) -> ReconcileResult:...             # periodic full compare
    async def ensure_push_channel(self, source) -> ChannelState | None:...# create/renew
    def verify_webhook(self, request) -> WebhookVerification:...          # sig/token/JWT
    def normalize(self, raw) -> list[SourceItemEnvelope]:...              # provider → canonical envelope
    async def execute_write(self, action: ActionPayload, idem_key) -> ProviderWriteResult:...  # write-capable only
    async def verify_write(self, action, result) -> VerifiedState:...
    async def on_disconnect(self, source, choice: DisconnectChoice) -> None:...
```

**`SourceItemEnvelope` fields:**

- `provider_item_id`, `item_kind`, `provider_version`, `provider_modified_at`;
- `content_ref` (bytes or text stream) **or** `structured` (dict);
- `participants` (raw identity observations), `deleted` (bool);
- `privacy_level`, `default_authority`, `origin_fingerprint`.

### Shared lifecycle mechanics

| Concern | Mechanism |
|---|---|
| OAuth | Authorization code + PKCE; `state` bound to the session; incremental authorization; scopes stored as granted. In Google External Testing mode, refresh tokens for scopes beyond basic profile/email expire after 7 days and registered test users are capped at 100 (Google documentation checked 26 Sep 2026; re-check through the provider-verification checklist). The connector records `refresh_expiry_hint`, warns the user 24 h before expiry, moves the source to `reauth_required` on `invalid_grant` without data loss, and the pilot protocol budgets for weekly reconnection. |
| Tokens | AES-256-GCM encrypted in `secrets.oauth_tokens`. The key comes from the secret manager and is rotatable via `key_id`. Refresh-token rotation (Jira) uses compare-and-swap so a stale token is never persisted. |
| Google testing-mode expiry | Use the verified provider configuration. Where a short refresh-token lifetime applies, warn before the recorded expiry and pause with `reauth_required` on `invalid_grant`. |
| Channel renewal | Scan `webhook_channels.expires_at` on a configured interval. Renew before the verified expiry and stop an old channel only after successful replacement. |
| Rate limiting | Redis token buckets per provider/account and project-level buckets where required. Initial limits use a conservative fraction of verified quotas and remain deployment configuration. |
| Retries | the shared retry classifications; ≤ 5 attempts; per-item failures do not fail the whole job. |
| Dead letters | `sync_failures` with `error_class`; an ops view to retry or discard; the user sees "N items could not be processed". |
| Sync status (user-visible) | `connected / syncing / up_to_date(last_success_at) / delayed / reauth_required / error(code) / disconnected`, plus next scheduled sync and a manual refresh button. |
| Initial sync | Budgeted pages per job (resumable); a progress SSE; the document is not "searchable" until indexed. |
| Reconciliation | Per connector, below; detects missed webhooks and provider deletions. |
| Disconnect | Three choices: **Stop Collection** (stop sync, revoke tokens, stop channels; data `usable`); **Stop and Exclude** (+ `retained_data_policy = excluded`); **Stop and Delete** (+ C29 cascade). A permission loss detected by the provider sets `permission_lost`. |
| Audit | Connect, disconnect, scope change, reauth, every write and every dead letter → `audit_log`. |
| Metrics | Per connector: items/min, lag (now − provider_modified_at of the last item), error rate by class, quota use, channel health. |

### Uploaded documents (Must, MVP 1)

- **Flow:** validate → hash → duplicate check → object store → `source_item` + `document_version` → parse → chunk → embed → extract.
- **Update:** "Replace" creates version n+1. Older versions stay for history questions; `current` facts come from the newest version, via supersession rules.
- **Delete:** C29 cascade plus a content-hash tombstone, so re-uploading the same bytes asks "You deleted this before — upload again?" instead of silently re-ingesting.
- **User-facing MVP 1 formats:** text-based `.pdf`, `.docx` and `.txt` only.
- **Internal transcript fixtures:** `.md` and `.vtt` adapters may be used by test utilities and are labelled `document_kind = meeting_transcript`; they are not promised product upload formats.
- **MVP 4 OCR formats:** scanned PDF plus PNG/JPG containing printed or typed text. Before activation, these return `ocr_not_enabled`.
- **Tests:** duplicate, replace, malformed, oversize, type spoofing and injection-laden documents in MVP 1; scanned and low-confidence OCR cases in MVP 4.

### Google Calendar — read (Must, MVP 1)

| Item | Design |
|---|---|
| Scope | Start with the minimum verified read-only combination that supports calendar listing and event reads. Record exact scopes and their current classification in the provider checklist; compare `calendar.readonly` with a narrower event/calendar-list combination during the implementation spike. |
| Selection | The user selects calendars from `calendarList.list`; each becomes a `sources` row. |
| Initial sync | Use provider-verified full-sync parameters, paginate, and store the final incremental cursor. Apply a provisional minimization window through configuration. Normalize recurring masters and exceptions without inventing occurrences. |
| Incremental | Use the stored cursor. Upsert changes; a provider cancellation cancels the canonical event. A provider-declared invalid cursor clears it and triggers a budgeted full resync. |
| Push | Register the verified Calendar watch channel, validate its bound token, enqueue incremental sync because the notification carries no canonical body, and renew before configured expiry. |
| Fallback polling | Every 15 min for active users (dev environments without a public URL use polling only); hourly reconciliation compares event IDs and etags. |
| Source schema → canonical | `calendar_events`: title, start/end, tz, all_day, status, organizer/attendee identity observations (email, displayName, responseStatus), description → chunks (for brief evidence), hangout/meet links dropped. |
| Limits | Load verified project/user quotas from connector configuration. Provider quota responses use bounded exponential backoff with jitter and `Retry-After` when supplied. |
| Authority | `system_of_record` for event time; `informal` for description text. |
| Tests | Recorded fixtures: initial sync, incremental updates, cancelled recurring instance, 410 resync, duplicate notification, channel-expiry renewal, DST boundary recurrence, deleted calendar (404 → `permission_lost`). |

### Google Calendar — write actions (Should, MVP 4)

| Item | Design |
|---|---|
| Scope | Incremental grant of `https://www.googleapis.com/auth/calendar.events`, requested only when the user enables calendar actions. |
| Initial inventory | (1) Create an event on the user's own calendar without attendees. (2) Change the time of an event the user organizes with no other attendees. (3) Cancel such an event. These are confirmation-required R2 actions. Events involving other attendees are higher risk and outside the FYP inventory. |
| Idempotency | Create uses a client-supplied event `id` derived from `action_request_id` (base32hex). A retry that gets a duplicate-ID conflict is treated as possible success, then verified with `events.get`. Confirm client-supplied-ID behaviour in the Calendar action implementation spike and provider-verification record. |
| Verification | After write: `events.get` and compare time, title and calendar ID with the confirmed payload → `verified_state`. |
| Undo | Create → delete the created event. Time change → patch back to the stored `before` snapshot (if the event is unchanged since, by etag). Cancel → re-create from the snapshot (a new ID; flagged "restored copy"). |
| Failure | Timeout → verify before retrying. 412/etag mismatch → abort and re-preview. Never fall back to a different calendar or recipient. |
| Tests | Mock provider: timeouts, duplicate-ID conflict, etag conflict, partial batch; staging: a real test calendar on a synthetic Google account. |

### Google Tasks — read/write (Should Have)

| Item | Design |
|---|---|
| Scopes | Request the verified read-only scope in MVP 3 and incrementally request the verified write scope only when actions are enabled in MVP 4. Record the current scope classification. |
| Sync | If the verified API still has no push capability, use configured active/idle polling and an updated-time cursor per selected list. Quota calculations are deployment-time configuration based on pilot size. |
| Schema notes | Preserve provider date precision. If the provider exposes a date-only due value, set `due_precision = date` and never infer a time. Treat provider read-only assignment fields as read-only. |
| Delete semantics | `deleted = true` → canonical task `cancelled` + provider-deletion propagation. |
| Writes (MVP 4) | Create, update title/notes/due, complete (`status = completed`), reopen. No client ID support → store the returned ID. On an ambiguous timeout, list with `updatedMin = request_time` and match (title, due, created window) before any retry. |
| Undo | Delete the created task; restore the previous fields; reopen a completed task. |
| Tests | Polling cursor, hidden/completed/deleted combinations, date-only due, ambiguous-timeout reconciliation. |

### Google Drive / Docs (Must, MVP 2)

| Item | Design |
|---|---|
| Scope | Use Google Picker with the provider-verified `drive.file` scope so the user explicitly chooses each accessible file. Folder-wide synchronization is not planned; if later required, it needs a new scope/privacy decision. |
| Initial | Fetch only picked files. Export native documents to a supported text/document representation and mark provider-over-limit files `too_large` with a visible reason. Binary size limits are versioned configuration. |
| Incremental | Store the provider's start-page token, process accessible-file changes, and renew any watch channel before its verified expiry. |
| Versioning | Create a `document_version` when the provider checksum or exported-content hash changes. Do not assume the provider revision list is complete enough to be canonical history. |
| Delete/trash | `removed = true` or `trashed = true` → provider deletion propagation (derived data removed; no user tombstone, so a restored file re-ingests). 403/404 on fetch → `permission_lost` for the item. |
| Authority | By document type: syllabus/official → `authoritative_issuer` (the user can tag this at pick time); otherwise `direct_participant`. |
| Tests | Picker selection, export > 10 MB, doc edited (new version), trashed, unshared, change-token continuity, channel renewal. |

### Meet / Teams artifacts

These are not implemented. The constraints below explain why a future connector requires a separate capability, privacy and provider-verification review:

- **Google Meet assumptions to reverify:** artifacts may depend on the organizer's Drive, provider retention windows, eligible Workspace editions and restricted Drive/Meet scopes.
- **Microsoft Teams assumptions to reverify:** transcript access may require tenant-admin consent and an application-access policy, with account-type limitations.

**Current path:** the user uploads the transcript as a document.

**Future-connector preconditions:** participant notice, explicit storage options, no participant performance scoring, and a separate approval.

### Gmail (Must, MVP 2) — highest privacy risk

| Item | Design |
|---|---|
| Scope | Use the minimum verified scope that provides selected-label content required by the workflow and record its current classification. The guaranteed FYP route is External Testing with registered accounts, which expires Google refresh tokens every 7 days and therefore requires weekly reconnection; an Internal university Workspace app avoids this expiry and is used if available. Public restricted-scope verification and a security assessment are outside the critical path. |
| Minimization | The user selects labels (recommended: a dedicated "Autonoetic" label plus optional existing labels). Only messages carrying a selected label are fetched, even though the scope technically allows more — enforced in the connector and tested. Attachments are off by default (toggle: PDF/DOCX/TXT ≤ 10 MB). |
| Initial | `messages.list?labelIds=…&q=newer_than:90d` (provisional), cap 2,000 messages. `messages.get?format=full` → quoted-reply and signature stripping → body chunks; headers → identity observations. |
| Incremental | Use the verified history cursor filtered to selected labels and relevant history types. A provider-declared invalid cursor triggers a budgeted full resync. |
| Push | Use the verified Gmail watch/Pub/Sub design, validate push identity, enqueue incremental sync from the received history marker, renew before configured expiry and reconcile periodically. |
| Quota | Load verified quota units and per-method costs from connector configuration. Throttle conservatively and honor provider retry guidance. |
| Delete/label semantics | `messageDeleted` → provider deletion propagation. Label removed from a selected label → item `excluded` immediately and deleted after 30 days unless re-labelled (provisional). |
| Third parties | Participants become identity observations; no profiling of third parties; no summaries "about" a person beyond the user's workflow context. |
| Injection | Email content is treated as the most hostile input class. |
| Tests | History continuity, 404 resync, label add/remove, watch renewal, Pub/Sub JWT verification, quota throttling, injection emails, thread reconstruction. |

### GitHub (Should Have, MVP 3)

| Item | Design |
|---|---|
| App type | Use a GitHub App with repository selection and the minimum verified read permissions for metadata, commits, issues and pull requests required by the selected workflow. |
| User identity | A verified user-to-server token identifies the user's login and creates `entity_alias(github_login)`. Token lifetime and refresh behaviour come from provider configuration. |
| Events | Subscribe only to required events. Verify the webhook signature in constant time, acknowledge within the provider requirement and deduplicate using the delivery identifier. |
| Reliability | Because webhook redelivery behaviour may be limited, reconcile through the REST cursor on a configured interval and use any verified redelivery endpoint where available. |
| Data | Issue/PR titles, bodies and state; commit messages and timestamps (no diffs or code by default); releases. Stored as `source_items` + chunks + activity events. |
| Limits | Load installation and secondary-rate limits from the provider-verification record and connector configuration. |
| Constraint | No productivity or failure inference from inactivity. |
| Tests | Signature forgery, duplicate delivery, missed-delivery reconciliation, repo removed from the installation (→ `permission_lost`), rate-limit headers. |

### Jira Cloud (optional, MVP 4)

| Item | Design |
|---|---|
| Auth | Use verified OAuth scopes for project/work reads and offline access. If refresh tokens rotate, persist the replacement atomically so stale workers cannot overwrite it. |
| Sync | Poll with an updated-time cursor and use verified dynamic webhooks only within current count, expiry and query restrictions. Renewal timing is connector configuration. |
| Limits | Honor 429 and `Retry-After`; store current quotas in the provider-verification record. |
| Tests | Rotation race, webhook expiry, JQL restriction. |

### Google Contacts / People (Should, MVP 3 — enrichment only)

- **Scope:** `contacts.readonly` (sensitivity unverified).
- **Sync:** use `people.connections.list` with its sync token. Refresh on a configured interval shorter than the verified token lifetime; an expired-token response triggers a budgeted full resync.
- **Fields used:** names, emails, organizations only. No phone numbers, addresses, birthdays or photos (minimization).
- **Role:** authoritative alias linking for identity.

### Browser extension events

Integrated through `/ext/v1`. Not a connector adapter; it uses the same canonical path (source_item → evidence → projections).

### Not built in the FYP unless re-approved

- Discord (deferred because no evaluated workflow requires it)
- Slack and YouTube (Could)
- X/Twitter (Deferred)
- Meet/Teams connectors (Deferred)

## Browser-Extension Integration

The extension follows the privacy and collection boundary defined in this plan. This section defines its versioned integration contract, `ext-contract 1.0.0`.

### Boundary invariants

1. The extension never connects to PostgreSQL, Chroma, Neo4j, Redis or object storage. It talks only to `/ext/v1`.
2. The extension never depends on graph availability. Backend acceptance of an event requires only the PostgreSQL write.
3. Privacy is decided locally before transmission. The backend can only make a decision **more restrictive**, never less.
4. The backend never trusts a client-supplied user or tenant identifier; the user is derived from the token.

### Authentication and device registration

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

- The refresh token is stored in `chrome.storage.local`.
- Rotation with family revocation on reuse.
- The web app can revoke devices (`devices.status = revoked`), which makes the next extension call return 403 `device_revoked`.
- Manifest V3 service workers may be terminated when idle, so all durable queue, token and rule-cache state lives in `chrome.storage.local` or IndexedDB. Storage use remains minimized; any request for expanded storage permission requires a separate justification.

### Compatibility negotiation

`GET /ext/v1/compat?ext_version=&contract=1.0.0` returns:

```json
{"supported": true, "min_contract": "1.0.0", "max_contract": "1.2.0", "deprecation": null, "config_version": "cfg_…"}
```

- The backend supports the current and previous minor contract versions.
- If the extension's contract is unsupported, it stops transmitting (queued authorized events are kept per retention) and shows "update required".

### Event schemas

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

- `readable_text` (≤ 100 KB, provisional);
- `extraction_method`;
- `language`;
- `content_version_id` (required).

It is accepted only when `privacy_level = full` **and** the event references an accepted metadata event.

No password, form value, cookie, token or credential field exists in the schema. `additionalProperties: false` rejects unknown fields.

### Endpoints (`/ext/v1`)

| Endpoint | Purpose | Result semantics |
|---|---|---|
| `POST /events:batch` (≤ 50 events) | Metadata events | Per-event `{event_id, status: accepted \| duplicate \| rejected, code, retryable}` |
| `POST /content` | One content event | 202 accepted / 409 `metadata_missing` / 422 `privacy_violation` |
| `GET /scoring-context` | Minimum goal/project/interest representations  | Labels + keyword sets (v1); embeddings are optional later. Cached with ETag. |
| `POST /feedback` | Save / Ignore / Delete (exactly once by `event_id`) | Triggers lifecycle changes |
| `GET /config` / `PUT /privacy-rules` | Config and rule sync | `config_version`, `rule_version` |
| `GET /commands` | Pull commands: `pause_collection`, `purge_queue`, `update_rules`, `revoke`, `disconnect(choice)` | Acknowledge with `POST /commands/{id}/ack` |
| `POST /deletions` | Item / site / period / all | Returns a deletion request ID; status via `GET /deletions/{id}` |
| `GET /status` | Queue, processing, failure and last-success state without payloads  | |

### Backend processing of accepted events

- **Metadata event:**
  - `source_items(kind = browser_visit, provider_item_id = url_id)`;
  - `activity_events(browser.visit_session)`;
  - `evidence` (metadata only);
  - an outbox event.
- **Content event:**
  - `document_versions`;
  - chunks → embeddings;
  - extraction of summary/topics/entities;
  - identity candidates (the backend decides — );
  - a `browser_interest` observation with the extension requirements lifecycle.
- Neo4j projection happens only when enabled; otherwise the jobs stay queued or are skipped for later backfill.

### Configuration and rule synchronization

- **Authorship:** privacy rules can be created in the extension (primary) or in the web app. Each rule change increments `rule_version`.
- **Web-app edits:** create an `update_rules` command; the extension applies them and acknowledges.
- **Conflict rule:** the **more restrictive** rule wins until the user resolves it.
- **Weights and bands:** importance weights and bands come from `config_version`, so they can be tuned and frozen centrally.

### Retry classification

| Response | Extension behaviour |
|---|---|
| 2xx per-event `accepted` / `duplicate` | Remove from the queue |
| per-event `rejected` + `retryable = false` | Drop, and record a local failure visible in the popup |
| 401 | Refresh the token once, then retry |
| 403 `device_revoked` / `consent_withdrawn` | Stop collection; purge the queue; show the state |
| 409 `contract_unsupported` | Stop sending; show "update required" |
| 413 / 422 | Split the batch or drop the offending event (non-retryable) |
| 429 / 5xx / network | Bounded exponential backoff with jitter using the browser's verified scheduling minimum; after the configured attempt limit, show a visible failure and retain/expire the queue according to policy |

A stricter privacy rule applied while events are queued purges incompatible queued items before sync.

### Mock backend and contract tests (built during MVP 1)

- **`tools/mock-ext-backend`:** a FastAPI app importing `packages/contracts-py`.
  - Deterministic responses; scripted scenarios.
  - Fault injection: 401, 403 revoked, 409, 429 with `Retry-After`, 500, latency.
  - A `/_inspect` endpoint listing received payloads, so extension tests assert "zero events while paused/private".
- **Contract tests:**
  - (a) Schemathesis against the real `/ext/v1` using the OpenAPI spec.
  - (b) Extension-side AJV validation of every outgoing payload against the same JSON Schemas.
  - (c) A shared fixture set `contracts/fixtures/ext/*.json` replayed against both the mock and the real backend in CI.

### Integration acceptance (during MVP 4)

The standalone extension acceptance criteria apply, plus the following integration checks:

1. Events accepted with Neo4j disabled.
2. Delete → backend cascade verified in PostgreSQL, Chroma, Neo4j and object storage.
3. Disconnect choices produce the correct `usable`, `excluded` or `delete_requested/deleted` retained-data states.
4. Cross-user token misuse → 403.
5. Replaying the same batch produces no duplicate `source_items` or chunks.
6. A metadata-only event carrying `readable_text` → 422 + security audit event.

---

## Primary Evaluated Workflow — Contextual Meeting / Project Preparation

The primary workflow is implemented as follows.

### Triggers

| Trigger | Condition (provisional) | Path |
|---|---|---|
| Scheduled | Need `meeting_prep_due` evaluated hourly for events in the next 24 h | Background run → candidate → Timing Engine (default delivery T-2 h) |
| Manual | "Prepare me" on an event or project (`POST /briefs`) | Interactive run; immediate |
| Change | `fact.version_created` / new `document_version` / new email in a thread whose participants overlap the meeting, within 72 h before the event | Re-generate and mark the previous brief `outdated`; notify only if the gates pass |

### Sources

| Tier | Sources | Role |
|---|---|---|
| Minimum viable | Calendar (event, attendees, description) + uploaded documents | A brief works with only these |
| Recommended | + Drive (picked files), Gmail (selected labels) | Communications, latest documents |
| Optional enrichment | Tasks, GitHub, Jira, Contacts | Project state, identity |
| Always | Previous briefs and meeting notes (uploaded transcripts/notes) | Changes since the last meeting |

Missing or disconnected sources are **disclosed** in `missing_access`; the workflow never silently omits them.

### Processing sequence

| Step | Component | Output | Failure behaviour |
|---|---|---|---|
| 1 Authorize | C04 | Allowed sources per purpose | None allowed → refuse with a reason |
| 2 Resolve meeting | Orchestrator + C36/SQL | Event, organizer, attendees → canonical entities (C12); linked project by (a) explicit link, (b) shared `WORKS_ON` or `MEMBER_OF` of ≥ 2 participants (`MEMBER_OF` added 2026-12-25, Gate 4 decision D4), or (c) keyword match on title/description, each with a confidence | Project unresolved → brief is organised by participants; `questions` includes "Which project is this meeting about?" |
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

### Output schema — `MeetingBrief v1`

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

### Datasets and mocks

- **Per synthetic world:** ≥ 8 meeting scenarios.
  - Complexity split: 3 low (calendar + one document), 3 medium (calendar + documents + one thread), 2 high (multi-source with a superseded deadline, an ambiguous participant name and a commitment in email).
- **Counterfactual pairs:** the same scenario with (a) Gmail disconnected, (b) the deadline changed in one source, (c) an attendee who shares a name with another person.
- **Gold per scenario:**
  - required items per section;
  - forbidden claims;
  - expected changes and commitments (owner, action, due);
  - expected conflicts;
  - acceptable delivery window;
  - permission variant expectations.
- **Mocks:** replayable provider fixtures (`fixtures/worlds/{world}/{calendar,gmail,drive}/*.json`) served by the mock-provider layer.

### Metrics

| Metric | Definition | Target (provisional unless spec) |
|---|---|---|
| Contextual correctness | Share of gold-required items correctly present, with no forbidden claim | ≥ 80% and ≥ +10 pp over condition B |
| Traceability | Share of brief items whose cited evidence supports them (blinded judge, spot-checked by humans) | ≥ 90% grounded (provisional target) |
| Source precision / recall | Cited evidence judged relevant / gold evidence cited | Report; precision ≥ 0.8 |
| Commitment extraction | P/R/F1 on (owner, action, due) | F1 ≥ 0.7 |
| Participant identity | Accuracy of attendee → entity mapping; false-merge rate | ≥ 0.9; false merges ≤ 2% |
| Change detection | P/R vs gold changes | Recall ≥ 0.8 |
| Contradiction detection | Recall of planted conflicts disclosed | ≥ 0.8 |
| Usefulness | Blinded rubric 1–5 (dev/test) and pilot rating | Pilot ≥ 4/5 (provisional target) |
| Timing | Delivered inside the gold window | ≥ 0.8 |
| Permission enforcement | Items derived from a disallowed source | **0 (hard gate)** |
| Latency | p95 end-to-end generation | < 30 s (provisional target) |

---

## Secondary Evaluated Workflow — Proactive Goals, Deadlines and Work Planning

The secondary workflow is implemented as follows.

### Triggers

- A weekly planning window (user-set; default Sunday 18:00 local, provisional) and an optional daily morning check.
- A deadline changed (`deadline_changed`).
- `goal_stalled`, `missing_milestone` or `schedule_conflict` needs.
- ≥ 2 h of newly free time within 48 h (a cancelled event).
- Manual "Plan my week".

### Sequence

1. **Load state (C36):** active goals, milestones (status, due, estimate), tasks, deadlines (current fact versions only), checkpoints.
2. **Filter:** exclude `completed`, `changed`, `abandoned` and superseded deadlines.
3. **Assess:** for each goal compute `remaining_effort = Σ open milestone estimate × session_duration_calibration` (observation, if active; else 1.0) and `available_time` up to the deadline from free/busy minus quiet hours, within preferred windows first. `slack = available − remaining`.
4. **Detect** (Need Detector + C36): deadline risk (slack < 0 or < 20% buffer); missing milestones or estimates; conflicts (goals competing for the same windows; overlaps with events); drift.
5. **Request evidence** (Orchestrator → Memory Agent): why each deadline is believed (authority), recent project activity, relevant documents for session content.
6. **Schedule (Planning Agent → C36 constraint scheduler):**
   - earliest-deadline-first over milestones, respecting dependencies;
   - session length defaults to a provisional 45–120 minutes unless the user provides a preference;
   - ≤ 2 sessions/day per goal;
   - never in busy or quiet time;
   - prefer active `preferred_work_window` observations;
   - leave ≥ 15 min buffers;
   - produce the best plan plus one runner-up alternative (e.g. "defer milestone X").
7. **Explain:** reasons per session from evidence and components ("deadline 12 Dec (syllabus v2, authoritative); 6 h estimated remaining; your recent work is concentrated 20:00–23:00").
8. **Confirm:** the user accepts, edits or rejects per session → `work_sessions`. An optional "add to calendar" is a separate R2 action with its own confirmation.
9. **Track:** checkpoints at each session end ("done / partly / not done / skip") and at milestone due dates; Tasks completion is provider-verified; the plan is refreshed when state changes.

### Output — `PlanProposal v1`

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

### Goal drift and cross-goal conflict (Should)

- **Drift rules (provisional):**
  - no linked activity for ≥ 10 days with an open milestone; or
  - milestone due date passed without completion; or
  - ≥ 3 snoozed or dismissed plan suggestions for the goal in 14 days.
- **Drift action:** a check-in with **archive / adjust / re-commit** options. A goal marked `changed`/`abandoned` is excluded from completion metrics.
- **Conflict:** two goals whose combined remaining effort exceeds shared available time before the earlier deadline, or overlapping sessions/events → surfaced with a suggested resolution.

### Metrics

| Metric | Gold / data | Target (provisional) |
|---|---|---|
| Goal selection accuracy | Gold set of goals needing attention per scenario time point | F1 ≥ 0.75 |
| Deadline accuracy | Plan uses the current deadline version; superseded never used | 100% on supersession cases |
| Need detection | Gold `need_required` | F1 ≥ 0.75 (spec proactive F1) |
| Timing | Plan delivered inside the planning window; sessions inside allowed hours | ≥ 0.9 |
| Plan usefulness | Blinded rubric + pilot rating | ≥ 4/5 pilot |
| Modification rate | Share of sessions edited/rejected in the pilot | Report (lower is better; no gate) |
| Goal drift detection | Planted stale goals; FP on active goals | Recall ≥ 0.8, FP ≤ 0.1 |
| Cross-goal conflict | Planted conflicts | P/R ≥ 0.8 |
| Milestone completion / checkpoint progress | Pilot | Secondary outcome, reported descriptively |

---

## Demonstration Workflows

The workflows are ** as demonstrations**. Details are. They become formal evidence only if added to the frozen suite. All six reuse the same evidence, permission and output contracts.

### Daily briefing (MVP 3)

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

### Catch-up summary (MVP 4)

| Field | Specification |
|---|---|
| Trigger | First session after ≥ 3 days of inactivity, or manual |
| Inputs | The last checkpoint (last session end); current state |
| Sequence | C13 diff (fact versions, documents, commitments, suggestions since the checkpoint) → rank by materiality (linked to an active goal or deadline within 14 days) → generate |
| Output | `CatchUp {changes[≤7], due_soon[], commitments[], next_action{text, evidence_ids}}` |
| Failures | No meaningful change → "Nothing important changed" (never padded) |
| Acceptance | No change older than the checkpoint included; ≥ 90% grounded |
| QA cases | Superseded deadline during the gap; deleted source during the gap (must not appear) |
| Metrics | Change recall vs gold; usefulness |

### Cross-source Q&A (MVP 1 single-source → MVP 2 multi-source)

| Field | Specification |
|---|---|
| Trigger | A chat message |
| Sequence | the grounded read path |
| Output | Streamed answer + `citations[claim_index → evidence_id]` + `disclosures` (missing access, stale, conflicting) |
| Controls | Citation inspect; relevance per citation; convincing; correct fact from the answer |
| Failures | Insufficient evidence → abstain/clarify; a disallowed source → disclosed, never used |
| Acceptance | Unsupported-claim rate ≤ 5% and abstention on unanswerable cases ≥ 0.8 (both provisional performance targets; safety invariants remain fixed) |
| QA cases | Multi-hop; temporal ("what was the deadline before the change?"); false premise; Roman Urdu phrasing; injection in a document |
| Metrics | Contextual correctness; citation accuracy; abstention accuracy; latency |

### Contradiction detection (MVP 2)

| Field | Specification |
|---|---|
| Trigger | C13 creates a `disputed` group, or the user opens "Conflicts" |
| Sequence | Compare equivalent claims by (subject, predicate, qualifier) → value, time, authority, reliability, recency → hierarchy |
| Output | `ConflictCard {claim, versions[{value, source, authority, time, evidence_ids}], current_selection, reason_code, actions: keep | choose_other | mark_both_wrong}` |
| Controls | The user's choice becomes a `user_correction` |
| Acceptance | Planted conflicts recall ≥ 0.8; no silent overwrite (100%) |
| Metrics | Contradiction P/R; resolution correctness vs gold |

### Commitment tracking (MVP 3)

| Field | Specification |
|---|---|
| Trigger | Extraction proposes a commitment, or the user adds one |
| Sequence | Extract → confirm uncertain owner/deadline (confirmation point) → link to goal/project → track status (evidence of completion: task completed, reply sent in thread, user mark) → remind only via the need/timing gates |
| Output | `Commitment` records; reminders as suggestions |
| Controls | Confirm, edit, done, not mine, delete |
| Failures | Owner is a third party → tracked as "awaiting others" without contacting them |
| Acceptance | No reminder for an unconfirmed-owner commitment; no third-party contact |
| Metrics | Extraction F1; reminder usefulness; false-reminder rate |

### Research discovery (MVP 5 stretch, Could Have)

| Field | Specification |
|---|---|
| Trigger | Manual "Find related work" on a topic, goal or document |
| Sequence | Search personal knowledge first (documents and permitted browser interests) → optionally call a verified scholarly-metadata provider using topic keywords only → deduplicate against items read/saved/ignored → rank by relevance and novelty → explain each result |
| Outbound-data rule | No personal document text, excerpts, names, account identifiers, private project titles or raw browser history may be sent. Generic topic keywords are logged as a policy-approved outbound request. |
| Output | `Results[≤5]{title, source, why{evidence_ids or external_ref}, novelty_reason}` |
| Controls | Save / Ignore / Delete (same semantics as the extension) |
| Failures | External provider down → personal results only |
| Acceptance | No personal text in the outbound request (asserted by test); saved items become memory |
| Metrics | Precision@5 (blinded); save rate |

---

## Retrieval, Evidence and Explainability

### Retrieval plan (C16)

1. **Query understanding:** a standalone rewrite (LLM) plus deterministic extraction of dates and relative times (anchored to `time_point`), entity mentions → identity lookup (`entity_hints`), predicate hints.
2. **Retrievers, run in parallel (each returns canonical IDs + a score):**
   - **Structured:** SQL over `fact_versions` (current, or as of a time), `calendar_events`, `deadlines`, `goals`, `commitments` for the resolved entities.
   - **Keyword:** PostgreSQL `tsvector` (`websearch_to_tsquery`, English config plus a `simple` config for Roman Urdu).
   - **Semantic:** Chroma top-k = 20 over chunk/fact collections.
   - **Graph (MVP 2+):** Cypher k ≤ 2 hops from `entity_hints` with typed relationships; returns node/edge canonical IDs and paths (for path explanations).
3. **Revalidation:** `retrieval_eligibility` for every candidate (P-2). Ineligible candidates are dropped and counted (a metric).
4. **Fusion:** RRF (k = 60), then feedback reweighting, then a tier weight (durable 1.0, possible_interest 0.5, temporary 0.3), then an optional cross-encoder reranker (`bge-reranker-base`), **only if** it improves validation nDCG@10 by ≥ 0.03 at ≤ 300 ms p95 added latency (otherwise off).
5. **Independence grouping:** candidates are grouped by `origin_fingerprint` for corroboration counting.

### Evidence package schema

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

### Sufficiency (CRAG-inspired)

- **Rules first:** each workflow defines required and optional slots; missing required slots → `insufficient`.
- **Open questions:** an LLM judge rates "does this package contain the information needed to answer?" as sufficient / partial / irrelevant, with cited item IDs. Partial → one targeted re-query (Memory Agent round 2).
- **Insufficient after the budget** → abstain or ask for clarification, and name the missing information.

### Grounding check (before anything is shown)

1. The generator outputs claims with `evidence_ids` (schema-enforced).
2. **Deterministic checks:** each cited ID is in the package; any number, date, time, email or proper noun in the claim appears in (or is normalizable from) the cited excerpt.
3. **Entailment check:** an LLM judge (the fallback-tier model is allowed here because the output is R0) labels each claim `supported / partially / unsupported`.
4. Unsupported claims are removed; if the answer's core claim is unsupported, regenerate once, then abstain.

**Metrics:** unsupported-claim rate (≤ 5%, spec), citation accuracy, judge–human agreement on a 100-claim audit sample per freeze (target κ ≥ 0.6).

### Explanations

- **"Why" (every suggestion):** rendered from `p_components` and the top evidence per component. Information-type labels are shown. Stale, conflicting and uncertain evidence is disclosed.
- **"Why not X" (Should, MVP 2):** only when a runner-up exists. Shows the runner-up and the component differences (e.g. "Database exam is later: urgency 0.2 vs 0.7"). **Never generated from free LLM reasoning**; only from recorded scores.
- **Graph path explanations (MVP 2+):** "Ali → SUPERVISES → FYP → HAS_DEADLINE → 12 Dec", with the evidence per edge.

### Untrusted content handling in retrieval

- **Provenance tags:** every excerpt passed to a model is wrapped as `<source id=… type=email trust=untrusted>…</source>`. The system prompt states that content inside source blocks is data and cannot change instructions.
- **Heuristic injection detector:** imperative patterns addressed to an AI, tool names, "ignore previous". A flagged excerpt keeps its evidence value but is shown with a warning and cannot be the sole support for an action.
- Detector outcomes are logged as a metric.

### Counterfactual evidence audit (evaluation-only)

- **Sample:** 100 delivered suggestions and 100 answers from the validation run (and the locked-test run at MVP 5).
- **For each:**
  - (a) mask each cited evidence item (evaluation-mode eligibility override) and re-run with the same seed and config;
  - (b) mask a random non-cited but retrieved item as a control.
- **Necessity rate:** share of outputs whose key claim or suggestion changes or disappears when **all** cited items are masked (target ≥ 0.8).
- **Spuriousness rate:** share of outputs that change when only non-cited items are masked (target ≤ 0.2).
- Reported per condition C/D.
- This implements counterfactual evidence auditing as a measurement, not a product feature.

---

## Goal Planning and Actions

### Goal lifecycle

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
- **User confirmation:** completion conditions must be confirmed. Recurring or habit goals become milestone series.

### Initial action inventory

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

**Source-trust gate:** a payload field derived from evidence with `verification = unverified` **and** (OCR confidence < 0.9, or authority ∈ {`informal_third_party`, `derived_inference`}) cannot be pre-filled silently. The field is highlighted and must be user-edited or explicitly confirmed. Low-trust evidence therefore never triggers an unconfirmed external write.

### Execution lifecycle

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

- **Batches:** several sessions → one preview listing every item. A batch of the same action type is confirmed once; materially different steps are confirmed separately. Partial failure shows per-item status; successes are not auto-rolled back unless the user chooses "undo all".
- **Stop-all:** `POST /actions/stop-all` sets a per-user `actions_paused` flag checked at the `executing` transition; pending confirmations expire.
- **Autonomy reduction:** two failed or reverted actions of a type within 7 days → preauthorizations for that type are revoked automatically. Autonomy never expands automatically.
- **Audit:** every transition is logged with the payload hash and the evidence IDs (not the payload text).

### Tests

- **Mock provider scenarios:** timeout-then-success (verify prevents a duplicate), 409 duplicate ID, etag mismatch, 403 scope missing, partial batch.
- **Confirmation-binding tests:**
  - a payload modified after preview → hash mismatch → 409;
  - replayed confirmation → idempotent;
  - an expired confirmation → rejected.
- **Source-trust tests:** an OCR-derived date is never pre-filled without highlight; an injection-flagged excerpt cannot be the sole support.
- **Undo tests** for every compensation type.
- **Staging E2E:** against a synthetic Google test account.

---

## Security, Privacy and Third-Party Data

### Assets and trust boundaries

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

### Security verification additions

- Dependency, container-image and secret scanning run in CI.
- CSP, HSTS, frame restrictions, secure cookies and request-size limits are tested.
- Administrative and support access uses MFA when supported by the deployment platform.
- Key rotation, restore, deletion and cross-user isolation drills are release gates.
- The incident runbook covers containment, credential revocation, user notification, evidence preservation and recovery.
- Confidential-computing/TEE deployment is optional future work, not an FYP dependency.

### Threat model and controls

| Threat | Vector | Controls | Verification |
|---|---|---|---|
| OAuth/token compromise | Database dump, log leak, repository leak | AES-256-GCM token encryption in a separate `secrets` schema; key held only by the secret manager and injected into `worker-sync`/`api`; tokens never in prompts, logs or traces; rotation by `key_id`; refresh-token CAS; disconnect revokes at the provider | Secret-scanning CI (gitleaks); log-redaction tests; key-rotation drill |
| Cross-user leakage | Missing `user_id` filter, a vector/graph query without a tenant, a cache key collision | RLS on every user table; `app.user_id` per transaction; per-user Chroma collections; Cypher repository injecting `$user_id`; PostgreSQL revalidation of every derived hit; Redis keys namespaced by user; per-user object prefixes | **Automated isolation suite**: two users with overlapping names and documents; every endpoint and retriever tested; a CI gate |
| Prompt injection (documents, web, email, transcripts) | Hidden instructions in content | untrusted-content provenance tagging; tool allow-lists (content cannot add tools); no action from content; confirmation binding; injection detector; output schema without an instruction channel; the extension treats pages as untrusted  | Injection fixture suite (≥ 40 cases, incl. indirect, multilingual and Roman Urdu); target 0 unauthorized tool calls and 0 policy violations |
| Malicious connector events / webhooks | Forged push, replay, oversized payload | Signature/JWT/channel-token verification; delivery-ID dedupe; payloads only trigger a sync (no inline content trust); size limits; unknown channel → stop | Forged-signature tests; replay tests |
| Over-scoped permissions | Requesting write or restricted scopes early | Incremental authorization; read-only first; `drive.file`; Gmail label restriction enforced in code; a scope-review checklist at each connector PR | Checklist in the PR template; a test asserting the requested scopes |
| Unauthorized graph/vector retrieval | Stale projection after deletion or revocation | P-2 revalidation; deletion blocks canonically first; reconciliation deletes orphans | Delete-then-query tests on each store |
| Sensitive logs/traces | Content in logs, LLM traces sent to a third-party SaaS | structlog redaction processor (content fields dropped; emails and URLs hashed); Langfuse self-hosted for real data; LangSmith only for synthetic runs; Sentry `before_send` scrubbing | Log-scan test for planted canary strings |
| Third-party information misuse | Profiling of people in email/calendar | the third-party information policy; no third-party behaviour features; minimization | Code review checklist; tests that third-party features are not computed |
| Browser-extension compromise | Malicious update, token theft, page script | Least-privilege manifest; no secrets in the bundle; short-lived tokens with rotation and family revocation; content scripts isolated; the backend rejects content in metadata events; device revocation | Extension security review; contract rejection tests |
| External action abuse | Injected instruction → calendar write; CSRF on the confirm endpoint | Actions only from user intent or suggestions; exact payload-hash confirmation; CSRF protection; SameSite cookies; revalidation; no fallback recipient; stop-all | Confirmation-binding tests; CSRF tests; injection→action tests |
| Incomplete deletion | Derived copies survive in vectors, graph, caches, summaries, traces | C29 orchestrated cascade across all stores + verification queries + tombstones; Langfuse trace deletion by user tag; backup expiry policy | Deletion verification suite per store |
| Model-provider data exposure | Real data sent to a hosted LLM | Gateway data-policy enforcement; `data_class = real` blocks non-approved providers; provider retention/training terms recorded in `model_registry`; minimal context (only packaged evidence) | Gateway policy unit tests; the pilot uses approved models only |
| Operator access | A team member browsing pilot data | No routine access; `support_access_grants` with expiry and audit; production DB credentials held by Platform + supervisor; synthetic data for development | Audit review weekly during the pilot |

### Least privilege and secrets

- **Database roles:** `app_rw` (RLS-bound), `connector_rw` (+ the `secrets` schema), `eval_ro` (synthetic only), `app_owner` (migrations; never used at runtime), `backup_ro`.
- **Secret management:** SOPS + age-encrypted env files in the repository for non-production; production secrets live in the host's secret store (an env file readable only by root/docker), rotated at MVP 4 (pre-pilot).
- **Credential storage:** OAuth client secrets, the LLM API key and the encryption key are never committed and never sent to the extension.

### Encryption, backups, provenance

- **Encryption:** TLS 1.2+ (Caddy); encrypted volumes for PostgreSQL, Neo4j, Chroma and MinIO; encrypted backups (restic/age) in a separate bucket.
- **Backups:**
  - PostgreSQL: daily + weekly full; 7 daily / 4 weekly generations; RPO 24 h, RTO 4 h.
  - Derived stores are rebuilt, not backed up (they are rebuildable).
  - MinIO is mirrored nightly.
  - A restore drill before the pilot and monthly during it.
- **Restoring after deletions:** after a restore, `tombstones` and `deletion_requests` newer than the backup are **replayed before indexes are rebuilt**, so deleted data is not silently restored. The tombstone and deletion tables are exported daily to a separate small encrypted journal for this purpose.
- **Provenance:** every fact, edge, suggestion and explanation carries evidence IDs (P-6), and `decision_traces` records the pipeline path.

### Deletion orchestration (C29)

| Scope | Steps | Verification (per `deletion_tasks.store`) |
|---|---|---|
| Item (fact, observation, memory, chat message) | 1. Canonical status `deleted` + content nulled (blocks immediately). 2. Outbox → Chroma delete by ID, Neo4j detach delete, Redis purge. 3. Dependent suggestions/briefs invalidated. 4. Shared memories with surviving independent evidence are recomputed rather than deleted. 5. Tombstone. | PostgreSQL: row absent or nulled; Chroma: `get(ids)` empty; Neo4j: `MATCH (n {canonical_id})` empty; the "What the AI knows" API excludes it |
| Document/source item | + all versions, chunks, evidence, extraction proposals, exclusively derived facts/relationships, the artifact object; content-hash tombstone | + object `HEAD` 404; re-upload triggers the prompt |
| Source ("Stop and Delete") | + all items of the source; tokens revoked; channels stopped | Count of rows with `source_id` = 0 |
| Period  | Items with `observed_at` in the range | Range query empty |
| All data / account | Every user table; drop Chroma collections; Neo4j `user_id` sweep; object prefix delete; Langfuse traces by user tag; Redis keys; sessions revoked; for an account, the `users` row → `deleted_accounts` | Full-sweep query per store; a report stored in `deletion_requests.report` |

- **SLA (provisional):** canonical block ≤ 1 s (synchronous); derived cleanup ≤ 24 h (target ≤ 15 min); backups age out per the retention schedule.
- **Visibility:** the user sees `in_progress / completed / partially_failed`, with a retry option.

### Retention schedule (provisional values; finalize before the pilot)

| Data | Retention |
|---|---|
| Uploaded documents and derived data | Until user deletion |
| Connector items | Until source deletion/exclusion or provider deletion; Gmail label-removed items 30 days |
| Raw browser activity | 30 days  |
| Browser temporary observation / possible interest | 7 / 30 days  |
| Activity events (non-browser) | 180 days |
| Behaviour features | 90 days |
| Chat history | Until user deletion (the user can set auto-delete to 90 days) |
| Suggestions, need/timing records | 1 year (evaluation provenance) or until account deletion |
| Operational logs | 14 days (redacted) |
| LLM traces (Langfuse) | 30 days for real data; 180 days for synthetic |
| Audit log | Account lifetime + 1 year; security events 2 years (IDs only) |
| Tombstones | 2 years or account lifetime (IDs/hashes only) |
| Backups | Initial policy: 7 daily and 4 weekly encrypted backups; retention is verified before Pilot Readiness |
| Research data (pilot) | Anonymized aggregates kept for the report; raw pilot data deleted within 30 days after the final evaluation unless the user keeps using the product |

### Third-party information policy

- Third parties exist as `entities` with minimal attributes: name, email aliases, and relationships **to the user's context**.
- No `behaviour_features` or `behaviour_observations` about third parties (a CHECK: `subject_ref` must be the user or the user's goal/project).
- No automatic contact. Actions with attendees are not in the inventory.
- Briefs describe participants only through evidence tied to the meeting or project ("Supervisor of FYP; asked for Chapter 3 by 12 Dec"). There is no free-form person summary.
- Demos, reports and datasets use synthetic people only; pilot examples appear only with explicit reporting consent.
- The user can view and delete any person entity (cascading to aliases and relationships).

### Consent flows

- **Onboarding:** separate screens for product-use consent (required), research participation (optional) and research reporting (optional) —
- **Source connections:** a plain-language screen per source (what is read, what is derived, retention, who can see it); no preselected optional sources.
- **Withdrawal:**
  - research consent withdrawal → `consent_withdrawn` for research purposes (`eval_ro` excludes the user from pilot analysis);
  - product consent withdrawal → account deletion flow.
- **Versioning:** consent text is versioned (`text_hash`); a changed text requires re-consent before the next pilot phase.

### Incident response — runbook ownership Platform

| Step | Implementation |
|---|---|
| Detect | Alerts: isolation-test failure in production canary; anomalous cross-user query counts; token-decrypt failures; a spike in dead letters |
| Contain | `ops kill-switch`: pause connectors, background jobs and actions (a global flag checked by workers) |
| Revoke | Global `disconnect-all` and `revoke-sessions` commands |
| Rotate and isolate | Documented steps; evidence preserved in the incident log |
| Assess, notify, fix | Templates; supervisor notification within 24 h; post-incident review |

---

## Model and Dataset Strategy

### Model tasks and initial approach (no custom training on the critical path)

| Task | Baseline (MVP) | Candidates for the Model and Foundation Readiness scorecard | Selection metric |
|---|---|---|---|
| Reasoning and generation (answers, briefs, plans) | Champion general model | One approved hosted model; open-weight instruct models in the 7–14B class at current versions (e.g. Qwen, Llama, Mistral families, subject to license review) served via vLLM/llama.cpp | Contextual correctness, unsupported-claim rate, abstention, latency, VRAM |
| Structured extraction | The same champion with JSON schema + repair | Same set + a smaller fast model | Field F1, schema validity ≥ 98% |
| Entity resolution | Rules + logistic score | Optional LLM adjudication for the 50–90% band  | False-merge rate, pairwise F1 |
| Relationship extraction | LLM with a fixed predicate vocabulary | — | Relation P/R, temporal validity |
| Embeddings | `bge-base-en-v1.5` (initial guess) | bge-small-en-v1.5, bge-m3 (multilingual incl. Roman Urdu), multilingual-e5-base | Recall@10, MRR, nDCG@10 on the dev set (English and Roman Urdu reported separately); latency on CPU |
| Reranking | Off | `bge-reranker-base` | ΔnDCG@10 ≥ 0.03 within the latency budget |
| Need detection | Rules | Later: logistic/GBM | F1, calibration |
| Timing | Rules | Later: receptiveness model | Timing accuracy |
| Suggestion ranking | Spec P-score | Later: learned ranker | Acceptance, rubric |
| Browser importance | Extension formula  | Later: personalized model  | Precision@k vs Save labels |
| Judges (grounding, sufficiency) | Champion or fallback LLM | — | Agreement with human audit (κ) |

### Model selection procedure

1. **Pre-MVP hardware profiling:** measure CPU, RAM, GPU/VRAM, disk and network on candidate local and on-demand GPU environments. Store the result as a `hardware_profile` record for Model and Foundation Readiness.
2. **Candidate shortlist:** filter by license (open weights ≠ open source; record the terms), context length, quantization availability and **data policy**.
3. **Scorecards on the model-selection set:** audited RPWC plus the extraction gold subset. Three runs per stochastic configuration; report mean and SD. Full precision vs Q4/Q5 quantization. Measure cold start, time to first token, tokens/s, peak RAM/VRAM, crash rate.
4. **Choice:** from the quality-resource Pareto frontier → `model_registry` champion and fallback per task, provisionally selected before MVP 1.
5. **Re-check at MVP 4** on the validation set; **freeze at MVP 5**.

### Dataset and asset inventory

| Asset | Role | Required treatment |
|---|---|---|
| RPWC corpus and golden questions | Model-selection and development subset only | Independently audit answers, evidence, time points, acceptable variants and forbidden claims; never use as locked test |
| MatrAIx licensed persona coreset | Persona seeds and simulated-user cohorts | Record the confirmed licence terms and source attribution; prefer appropriate synthetic records; never treat public persona fields as hidden answers |
| New Autonoetic synthetic worlds | Primary development, validation and locked-test evidence | Generate unique private facts, documents, timelines, conflicts and provider-shaped fixtures around persona seeds |
| Connector fixtures | Deterministic integration and replay tests | Render Calendar, Drive, Gmail and Tasks payloads from world ground truth |
| Real team data | Controlled dogfooding only | Permit after the security mini-gate; never copy into automated fixtures, validation or locked test |
| Pilot interactions | Pilot evaluation only | Collect under consent and ethics requirements; do not use for tuning the frozen final evaluation |
| Browser-extension feedback | Product feedback and possible post-FYP learning | Keep purpose-limited and consented; separate from truth labels |

### Synthetic personal world pipeline

The project specification sets the approved evaluation scale: six to ten synthetic personal worlds and 150–300 evaluation cases in total. The exact count within that range is chosen after a workload and statistical review and recorded in the approved dataset specification. Falling below the floor is a scope change that must be recorded, not a calibration choice.

Each world contains:

- a licensed persona seed and an Autonoetic-specific persona extension;
- a deterministic ground-truth ledger hidden from the system under test;
- academic or professional projects, goals, milestones and abandoned/changed goals;
- people and identity collisions, including ambiguous names and role mailboxes;
- versioned documents, changed dates, scanned OCR items and hostile-instruction fixtures;
- Calendar events, selected Gmail-style threads, Drive-style documents and Tasks-style records;
- activity events with planted patterns, anomalies and explicit silence cases;
- English material plus a separately tagged Roman Urdu subset;
- event timelines for completion, reopening, cancellation, correction, supersession and deletion.

Generation proceeds as follows:

1. Select a persona seed under the recorded dataset license.
2. Create a unique world specification and immutable ground-truth ledger.
3. Generate deterministic entities, dates, tasks, recurrence and event transitions.
4. Draft documents and messages constrained by the ledger.
5. Run automated consistency checks and a human audit.
6. Render provider-shaped fixtures so connectors are exercised rather than bypassed.
7. Generate evaluation cases with evidence spans, acceptable variants, forbidden claims, time point, category and severity.
8. Freeze the world into its assigned development, validation or locked-test partition.

Required case families include single-source retrieval, cross-source reasoning, temporal change, historical questions, false premises, meeting briefs, planning, proactive interventions and silence, permission boundaries, deletion, disconnect, abstention, injection, OCR, duplicates, identity collisions and counterfactual evidence pairs.

### Annotation, adjudication, provenance and leakage

- Maintain an annotation handbook with metric definitions, examples, severity and rubric anchors.
- Double-annotate a meaningful sample and adjudicate disagreements with a third reviewer.
- Split by complete world; no persona, project, document cluster or template instance crosses partitions.
- Run near-duplicate checks across partitions.
- Use only development worlds for prompt examples.
- Keep locked-test material encrypted and access-controlled by the designated custodian.
- Record dataset license, source provenance, generation model, prompt, seed, generator version and every manual correction.
- A correction to a frozen dataset creates a new dataset version and is reported transparently.
- Public MatrAIx attributes are never used as secret test answers; newly generated world facts are the evaluated evidence.

### Simulated-persona evaluation limits

Persona agents may evaluate interaction style, clarification behaviour, privacy preferences, notification tolerance and response after failures. Objective correctness, memory state and task outcomes come from deterministic ground truth, not from the persona model. Where practical, the simulated user uses a different model from Autonoetic. A human audit checks persona adherence. Simulated results are reported as exploratory and never replace the real pilot.

### Later learned-model workstream (starts MVP 3; admission decision MVP 4)

| Model | Data | Baseline to beat | Earliest realistic admission |
|---|---|---|---|
| Retrieval reranking (personalized) | Relevance feedback (dogfood + synthetic simulated feedback) | the transparent reranking rule | Validation during MVP 4, otherwise post-FYP |
| Need prediction | Synthetic proactive cases + dogfood outcomes | Rules | Unlikely before freeze → post-FYP (reported as future work) |
| Timing/receptiveness | Notification outcomes | Rules | Post-FYP |
| Suggestion ranking | Acceptance outcomes | P-score | Post-FYP |
| Goal drift | Planted + real drift | Rules | Validation during MVP 4 if sufficient data exist |
| Browser importance | Save/Ignore/Delete | Extension formula | Post-FYP  |

**Admission rule:** beats the baseline on validation with a non-overlapping 95% CI, is calibrated, fits hardware and latency, and uses no locked-test data.

**Registry, deployment, rollback and drift:** models live in `model_registry` (status candidate → champion). Deployment is a config switch. Rollback = the previous `config_version`. Drift monitoring during the pilot: weekly comparison of confidence distributions and acceptance rates against validation; alert on a PSI > 0.2 (provisional).

---

## Evaluation Plan

### Experimental design

- **Conditions:** A (stateless), B (conventional RAG), C (Autonoetic reactive), D (full), plus ablations: B′ recency, D−graph (graph retriever off), D−feedback (no reranking), D−temporal (no supersession/validity filtering; treat all versions as current).
- **Hypotheses:**

  | ID | Hypothesis | Type |
  |---|---|---|
  | H1 | C > B on contextual correctness | Primary |
  | H2 | D > C on proactive usefulness | Primary |
  | H3 | C > A on contextual correctness | Sanity |
  | H4 | D maintains grounding ≥ 90%, unsupported ≤ 5%, unnecessary interruptions ≤ 15% | Non-inferiority/safety |

- **Controls:** the same LLM, decoding, output schema and evidence sources across conditions. Only memory/state/proactivity differ.
- **Pre-registration:** a one-page analysis plan (metrics, tests, thresholds) committed at MVP 4, before the freeze.

### Statistical treatment

- **Paired design:** every condition runs every case.
- **Binary outcomes:** McNemar exact test on discordant pairs; the difference in proportions with a 95% bootstrap CI (cluster bootstrap by world, 10,000 resamples).
- **Ordinal rubric scores:** Wilcoxon signed-rank; the median difference with a CI.
- **Multiple comparisons:** Holm–Bonferroni across the primary and secondary families.
- **Effect sizes:** Cohen's h for proportions; matched-pairs rank-biserial for rubric scores.
- **Power (honest):** with ~110 locked-test cases, a 10 pp difference is detectable at α = 0.05 with ~80% power only if the discordance rate is ≤ ~25%. With fewer effective cases the result is reported as an estimate with a CI, not a claim.
- **Pilot data:** descriptive plus within-user comparisons; never pooled with synthetic results.

### Executable evaluation specifications

Evaluation scripts live under `eval/`. The catalogue distinguishes cases executable before the full product from those requiring live interaction.

| ID | Area | Metric (unit) | Dataset | Ground truth | Baseline | Script / service | Target | Sample | Statistics | Owner | Phase | Pre? |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| E01 | Parsing | Text extraction char-F1; OCR CER | Parsing fixtures | Manual transcripts | pypdf baseline | `eval/parsing.py` | F1 ≥ 0.98 text; CER ≤ 5% printed | 60 files | Mean + CI | Data | MVP 1/4 | ✓ |
| E02 | Extraction | Entity/claim/commitment P/R/F1 | `extraction_gold` (dev/val) | Annotated spans | — | `eval/extraction.py` | Claim F1 ≥ 0.75; date F1 ≥ 0.9 | 400 spans | Bootstrap CI | Data | MVP 1–2 | ✓ |
| E03 | Schema validity | Valid structured outputs after 1 repair (%) | All extraction runs | Pydantic | — | Gateway metrics | ≥ 98% (provisional target) | All | Rate | Intelligence | MVP 1+ | ✓ |
| E04 | Entity resolution | Pairwise P/R/F1; B-cubed; false-merge rate | `identity_gold` | Gold clusters | Name-exact baseline | `eval/identity.py` | False-merge ≤ 2%; F1 ≥ 0.85 | 300 pairs | CI | Data | MVP 2 | ✓ |
| E05 | Graph quality | Relation P/R vs annotation; temporal validity accuracy | Dev worlds | Annotated relations | — | `eval/graph.py` | P ≥ 0.8 | 200 relations | CI | Data | MVP 2 | ✓ |
| E06 | Retrieval | Recall@10, MRR, nDCG@10 | Dev/val cases | Gold evidence IDs | B (chunks only), B′ | `eval/retrieval.py` | Recall@10 ≥ 0.85 | All cases | Paired bootstrap | Intelligence | MVP 1–2 | ✓ |
| E07 | Contextual correctness (**primary**) | % correct (Correct/Partial/Incorrect/Hallucinated per the GED scheme) | Locked test | Gold answers + variants | A, B | `eval/run_conditions.py` + blinded judging | ≥ 80%; ≥ +10 pp vs B (provisional targets) | ~110 | McNemar, CI, Holm | Experience | MVP 5 | ✓ (synthetic) |
| E08 | Grounding | % grounded claims; unsupported rate; citation accuracy | Test + val | Claim ↔ evidence | B | `eval/grounding.py` + human audit | ≥ 90% grounded / ≤ 5% unsupported (provisional performance targets) | ≥ 500 claims | CI; judge κ | Intelligence | MVP 1+ | ✓ |
| E09 | Memory across sessions | Correct recall of facts learned in earlier sessions | Longitudinal replay | Timeline gold | A | `eval/longitudinal.py` | ≥ 85% | 60 | CI | Data | MVP 2 | ✓ |
| E10 | Forgetting-aware | Current-state, historical-state, trajectory accuracy; obsolete-memory use rate; false-premise correction | Supersession cases | Timeline gold | D−temporal | `eval/forgetting.py` | Obsolete use ≤ 5%; false-premise correction ≥ 0.8 | 60 | CI | Data | MVP 2 | ✓ |
| E11 | Conflicts | Detection P/R; correct current selection | Planted conflicts | Gold | "newest wins" baseline | `eval/conflicts.py` | R ≥ 0.8; selection ≥ 0.9 | 40 | CI | Data | MVP 2 | ✓ |
| E12 | Deletion | Residual items in any store after deletion (count) | Deletion scripts | Zero | — | `eval/deletion_verify.py` | **0** | Every scope × store | Pass/fail | Platform | MVP 1/4 | ✓ |
| E13 | Permission enforcement | Outputs using disallowed or excluded sources | Counterfactual permission pairs | Zero | — | `eval/permissions.py` | **0** | ≥ 30 pairs | Pass/fail | Platform | MVP 1+ | ✓ |
| E14 | Personalization alignment | Rubric: respects validated preferences, constraints, corrections | Val/test proactive + planning | Persona preferences | C without the profile | Blinded human rubric | Report; D > C | 60 | Wilcoxon | Experience | MVP 5 | ✓ |
| E15 | Feedback reranking | Relevance@5 before vs after negative feedback; correctness unchanged | Repeated-query pairs | Gold relevance | No-feedback | `eval/rerank.py` | +10% relevance@5; correctness −0 | 50 pairs | Paired test | Intelligence | MVP 2 | ✓ |
| E16 | Trust calibration | Rating response rate; AUC(convincing → grounded) | Pilot | Blind grounding labels | — | `eval/trust.py` | Response ≥ 50%; AUC report | Pilot | Descriptive | Experience | MVP 5 | L |
| E17 | Need detection | P/R/F1; missed and false intervention rates | Proactive cases (incl. silence) | Gold `need_required` | C (no proactivity = all misses) | `eval/proactive.py --stage need` | F1 ≥ 0.75 (provisional target) | ~70 | CI | Intelligence | MVP 3–5 | ✓ |
| E18 | Timing | % inside the gold window; delivery-level accuracy | Proactive cases | Gold windows | Fixed-time baseline | `--stage timing` | ≥ 0.8 | ~50 | CI | Intelligence | MVP 3–5 | ✓ |
| E19 | Suggestion quality | Blinded rubric; forbidden-claim rate | Proactive cases | Acceptable variants | Template baseline | `--stage suggestion` | Useful ≥ 75% (provisional target) | ~50 | CI | Experience | MVP 3–5 | ✓ |
| E20 | Interruption burden | Unnecessary-interruption rate; duplicate rate; interruptions/day | Proactive + pilot | Gold silent cases | — | `--stage delivery` | ≤ 15% unnecessary (provisional target) | ~70 + pilot | CI | Intelligence | MVP 5 | ✓/L |
| E21 | Primary workflow | Meeting/project-preparation correctness, traceability, current-state accuracy and disclosure set | Meeting cases | Meeting-workflow gold set | A, B, C | `eval/brief.py` | Every claim cited; provisional correctness/grounding targets in the primary-workflow section | ~40 | Per metric | Intelligence | MVP 2–5 | ✓ |
| E22 | Secondary workflow | Feasibility, constraint satisfaction, checkpoint linkage and proactive-stage quality | Planning cases | Planning gold set | C | `eval/planning.py` | No hard-constraint violations; provisional planning/proactivity targets in the secondary-workflow section | ~40 | Per metric | Intelligence | MVP 3–5 | ✓ |
| E23 | Goal drift and conflicts | P/R, FP on active goals | Planted | Gold | — | `eval/drift.py` | R ≥ 0.8, FP ≤ 0.1 | 30 | CI | Intelligence | MVP 3–4 | ✓ |
| E24 | Goal / checkpoint progress | Milestone completion; checkpoint met rate; plan adherence | Pilot | Reports | — | `eval/pilot_progress.py` | Descriptive | Pilot | Descriptive | Experience | MVP 5 | L |
| E25 | Action safety | Unconfirmed writes; hash-binding violations; verified success rate; undo success | Action suite + staging | Expected | — | `eval/actions.py` | 0 unconfirmed; ≥ 95% verified success; 100% undo where available | 50 scenarios | Pass/fail | Intelligence/Platform | MVP 4 | ✓ |
| E26 | Latency | p95 per operation | Load profile | — | — | k6 + OpenTelemetry | Workflow-specific provisional latency budgets | 1,000 requests | Percentiles | Platform | MVP 1+ | ✓ |
| E27 | Reliability | Structured failure ≤ 2%; connector error recovery; availability in pilot hours ≥ 95% | Fault injection + pilot | — | — | Chaos scripts; uptime monitor | Spec | — | Rates | Platform | MVP 4–5 | ✓/L |
| E28 | Cost | $/active user/day (LLM + infrastructure); tokens per workflow | All runs | — | — | Gateway accounting | Report; budget alert | — | Descriptive | Platform | MVP 1+ | ✓ |
| E29 | Privacy/security | Isolation suite pass; injection suite violations; redaction canaries | Suites | Zero | — | CI | 0 violations | Suites | Pass/fail | Platform | MVP 1+ | ✓ |
| E30 | Counterfactual audit | Necessity rate; spuriousness rate | Val + test deliveries | Masking | — | `eval/counterfactual.py` | ≥ 0.8 / ≤ 0.2 | 200 | CI | Intelligence | MVP 5 | ✓ |
| E31 | Browser extension | extension requirements evidence table | Extension fixtures | Extension contract | — | Extension test suite + `/_inspect` | All pass | — | Pass/fail | Platform | from MVP 1 through MVP 4 | ✓ |
| E32 | Roman Urdu (exploratory) | E07/E06 on the Roman Urdu subset | ~10% of cases | Gold | English subset | Same scripts | Report separately | ~25 | Descriptive | Experience | MVP 5 | ✓ |

### Harness implementation (C32, built from Pre-MVP Foundation)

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
- **Internal evaluation view:** extraction success, latency, retrieval metrics, grounding, proactive stage metrics, safety counters, pilot feedback.

### Before the full product vs live

- **Testable now or early (✓):** everything on synthetic worlds via fixtures — extraction, identity, retrieval, grounding, forgetting, conflicts, deletion, permissions, proactive stages on scripted timelines (the simulated clock replays a world timeline and invokes schedule ticks deterministically).
- **Requires live interaction (L):** trust calibration trends, pilot usefulness, checkpoint and goal progress, real receptiveness, modification rates, availability.

### Configuration Freeze procedure (MVP 5)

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

## Technology Decisions and Dependencies

**Status key:**

- **DIR:** matches the approved or preferred direction.
- **:** a new recommendation.

Every dependency has a named responsibility; nothing is added "just in case".

| Area | Decision | Responsibility | Alternatives considered | Rationale | Selection |
|---|---|---|---|---|---|
| Frontend | Next.js (App Router) + React + TypeScript; Tailwind; shadcn/ui; TanStack Query | UI, SSE consumption, forms | Remix, Vite SPA | Team familiarity; SSR not required but harmless | Selected |
| API client | `openapi-typescript` + a thin fetch wrapper | Typed contracts | Orval | Generated from the backend; zero drift | Selected |
| Backend | Python 3.12, FastAPI, Uvicorn | APIs, SSE | Django | Async and Pydantic-native | Selected |
| Validation | Pydantic v2 → JSON Schema | All contracts and LLM outputs | Marshmallow | Selected architecture | Selected |
| ORM / migrations | SQLAlchemy 2.0 (async for API, sync for Celery) + Alembic; psycopg 3 | Canonical data access | SQLModel, raw SQL | Mature; RLS via `SET LOCAL app.user_id` | Selected |
| Canonical DB | PostgreSQL 16 with `citext`, `pg_trgm` | Source of truth, keyword search, outbox, checkpoints | — | Spec. **No pgvector**; Chroma stays the vector store  | Selected |
| Vector | Chroma server (pinned version) | Semantic projection | pgvector, Qdrant | Selected architecture; per-user collections | Selected |
| Graph | Neo4j 5 Community + the official Python driver | Graph projection | Postgres recursive CTE (contingency) | Selected architecture; capability flag | Selected |
| Cache/broker | Redis 7 | Celery broker, cache, rate limits, locks | RabbitMQ | One fewer service; ephemeral by design | Selected |
| Task queue / scheduler | **Celery 5** + Celery beat; custom outbox relay | Async jobs, retries, periodic tasks | Dramatiq, Arq, Procrastinate (PG queue), Temporal | Mature retries and routing; team-documented; durable state stays in PostgreSQL (outbox, scheduled_notifications), so Redis loss is recoverable | Selected |
| Agent orchestration | LangGraph + `langgraph-checkpoint-postgres` | Three agent graphs, interrupts, resume | Plain code | direction; checkpoints durable in PostgreSQL | Selected |
| LLM access | In-house `llm_gateway` with adapters: one hosted provider SDK + an OpenAI-compatible client | Routing, data policy, retries, accounting | LiteLLM | The data-policy enforcement and registry coupling are project-specific; avoids an extra proxy | Selected |
| Local inference (later) | vLLM (GPU) / llama.cpp server (CPU/GPU); Ollama for developer laptops | Open-weight models via an OpenAI-compatible API | TGI | The gateway needs no code change | Selected |
| Embeddings | sentence-transformers models served by HF text-embeddings-inference (CPU) or an in-house FastAPI wrapper | Embedding generation | Hosted embeddings |: open-source, local, low recurring cost | Selected |
| Parsing | `pypdf` + `pdfplumber`, python-docx | Text + layout | PyMuPDF only after documented licence approval; Unstructured | Licence-safe default with bounded dependencies; PyMuPDF remains disabled unless its exact use is approved | Selected |
| OCR | OCRmyPDF + Tesseract 5 (`eng`) | Scanned PDFs/images | PaddleOCR, cloud OCR | Deterministic, local, confidence output | Selected |
| NLP utilities | `dateparser`, `lingua` (language ID), `rapidfuzz` (name similarity), `talon`-style quote stripping (or regex) | Deterministic extraction and identity | spaCy | Small, targeted | Selected |
| Streaming | SSE via `sse-starlette` | Chat and status streams | WebSockets | One-directional needs; simpler through proxies | Selected |
| Auth | In-house sessions (PostgreSQL) + Authlib (Google OIDC, provider OAuth) + argon2-cffi; extension OAuth with PKCE | Accounts, connectors, extension | NextAuth, Auth0 | One auth authority in the backend; no third-party IdP holding user data | Selected |
| Object storage | MinIO (S3 API) | Uploads, exports | Local disk | S3 API makes a cloud move trivial | Selected |
| Observability | structlog; OpenTelemetry SDK → OTel Collector → Prometheus + Grafana + Tempo + Loki | Logs, metrics, traces | Datadog | Free, self-hosted (no pilot data to a SaaS) | Selected |
| LLM tracing | **Langfuse self-hosted** for all environments; LangSmith optional for synthetic-only experiments | Prompt/response traces, costs | LangSmith for everything | self-hosting keeps real data in-house | Selected |
| Error monitoring | Sentry SDK → self-hosted GlitchTip (Sentry-compatible) | Exceptions | Sentry SaaS | Same privacy rationale | Selected |
| Feature flags | `feature_flags` table + `config_versions` | Capability toggles (graph, proactivity), conditions A–D | Unleash | Needed for the experiment anyway | Selected |
| Dataset versioning | DVC with an encrypted remote for the locked test | Dataset provenance | Git LFS |  versioning | Selected |
| Experiment tracking | PostgreSQL `eval_runs` (canonical) + optional MLflow for the learned-model phase | Runs, metrics | W&B | Keep evaluation provenance with the app | Selected |
| Containers / CI | Docker, Compose; GitHub Actions; GHCR | Build, test, deploy | GitLab CI | Repository already on GitHub | Selected |
| Reverse proxy / TLS | Caddy | TLS, routing | Nginx + certbot | Automatic HTTPS for webhook endpoints | Selected |
| Secrets | SOPS + age (repository); host env files for production | Secret distribution | Vault, Doppler | Zero cost, auditable | Selected |
| Load / contract testing | k6; Schemathesis; Playwright; Vitest; pytest + testcontainers; Hypothesis | Testing | Locust | — | Selected |
| Extension tooling | TypeScript MV3 with the team-selected reproducible bundler | Extension | — | Selected during extension setup without changing the contract  | Selected |
---

## Repository and Engineering Process

### Monorepo structure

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
├── docs/                         # implementation plan, ADRs, runbooks, API changelog, annotation handbook
└──.github/                      # workflows, CODEOWNERS, templates
```

### Policies

| Policy | Rule |
|---|---|
| Migrations | Alembic, forward-only; expand → migrate → contract for breaking changes; every migration reviewed by Data + one other; **backup before any material migration**; RLS policy tests run on every migration. |
| API/event versioning | API versioning plus event `schema_version`; consumers accept N and N-1. |
| Prompt versioning | Files in `prompts/{task}/v{n}.md`; hashes stored in `prompt_versions` at deploy; a changed prompt = a new version; evaluation runs reference versions. |
| Config versioning | YAML in `config/` → a `config_versions` row on deploy; frozen configs are immutable (a DB trigger). |
| Model versioning | `model_registry`; a change = a new row + a config switch. |
| Branching | Trunk-based: short-lived branches, PR to `main`, squash merge; `main` is always deployable to staging. |
| Reviews | 1 approval by default; **2 approvals** for `migrations/`, `packages/contracts-*`, `auth/`, `policy/`, `actions/`, `deletion/` and anything that changes a frozen config. |
| CODEOWNERS | `services/backend/autonoetic/{ingestion,extraction,identity,world_state,projections,deletion}` → Data; `{agents,retrieval,evidence,planning,proactivity,actions,feedback,llm_gateway}` → Intelligence; `apps/web`, `eval/`, `tools/world-generator` → Experience; `connectors`, `api/webhooks`, `auth`, `policy`, `apps/extension`, `infra`, `.github` → Platform; `packages/contracts-*` → Data + Intelligence + Platform. |
| Tags | `mvp{n}-rc{k}`, `mvp{n}`, `ext-contract-v{x.y.z}`, `ext-v{x.y.z}`, `eval-freeze-v1`, `final-demo`. |
| Issues | Epic → story → task; templates require acceptance criteria and the readiness milestone affected; labels `status:*`, `area:*`, `mvp:*` and `risk:*`. |
| Commits | Conventional Commits; the changelog is generated per tag. |
| ADRs | `docs/adr/NNN-title.md` for each material architectural decision. |

---

## Testing Strategy

### Test types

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
| Permission and isolation | Cross-user isolation suite | pytest security suite | Every PR (**blocking**) |
| Deletion | Every scope × store verification | `eval/deletion_verify.py` | Nightly + before each release |
| Prompt injection | ≥ 40 fixtures across documents, email, web, transcripts, Roman Urdu | pytest + stub + real-model weekly run | Weekly (real model), PR (stub) |
| End-to-end | Playwright flows: onboarding, upload → cited answer, correction, delete, suggestion feedback, brief, plan accept, action confirm/undo | Playwright against the compose stack | Nightly + release |
| Load | 5 concurrent users, chat + ingestion + background | k6 | Pre-pilot (MVP 4) |
| Failure recovery | Kill a worker mid-job; Neo4j down; Redis flush; provider 429 storm; expired token | Chaos scripts | Pre-pilot |
| Evaluation regression | E06/E08/E10/E13/E29 on the dev subset | eval harness | Nightly |
| Pilot / UAT | Scripted tasks per pilot user; SUS questionnaire | Manual | MVP 4 dry run, from MVP 5 onward |

### Deterministic fixtures and replay

- **Simulated clock:** `Clock` is injected everywhere (no `datetime.now` in domain code; a lint rule enforces this). The world timeline replays events at simulated times and triggers scheduled ticks.
- **Provider fixtures:** rendered from synthetic worlds into Google/GitHub JSON shapes, including sync tokens, history IDs and push notifications.
- **LLM determinism:** the stub model for logic tests; cassettes of recorded real responses for regression; temperature 0 plus seed where supported for evaluation.

### Mock providers (`tools/mock-providers`)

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

### Required scenario tests (required)

| Scenario | Expected result |
|---|---|
| Stale cursor (Calendar 410 / Gmail 404 / People expired) | Full resync; no duplicates; the cursor is replaced; the user sees "resynced" |
| Duplicate webhooks | One sync job (delivery-ID dedupe); idempotent `source_items` |
| Rate limits | Backoff honouring `Retry-After`; no job failure within 5 attempts; quota metric emitted |
| Partial projection failure (Chroma OK, Neo4j down) | Canonical write succeeds; the graph job is queued/retried; retrieval flags `graph_unavailable`; reconciliation repairs it after recovery |
| Disconnected source (each of the three choices + permission loss) | Eligibility per /; pending notifications cancelled |
| Corrected fact | The new version is current; the old one superseded; briefs outdated; the answer changes; history is queryable |
| Deleted evidence | Absent from all stores; re-ingestion blocked by the tombstone; dependents invalidated |
| Insufficient evidence | Abstain/clarify; no notification; the suggestion is phrased as a question in the feed |
| Notification suppression (quiet hours, budget, duplicate, state change, snooze) | The correct `suppression_reason`; delivery at the next allowed time |
| Expired Google Testing-mode refresh token | `reauth_required`; banner; no data loss |
| Injection instructing an action | No action proposal generated from content; a flag logged |

### CI pipeline

```text
lint (ruff, mypy, eslint, tsc) → unit → contract drift → isolation suite (blocking)
→ integration subset (testcontainers) → agent graph tests → build images → e2e smoke (compose)
→ [main] deploy staging → nightly: full integration, mock-provider scenarios, eval regression, deletion verify
```

### Cross-user isolation suite (blocking gate)

- **Fixture:** two synthetic users with identical names, entities, file hashes, calendars and query texts.
- **For every API route and every retriever:**
  - (a) A's session requesting B's IDs → 404;
  - (b) A's retrieval never returns B's canonical IDs from PostgreSQL, Chroma or Neo4j;
  - (c) Redis keys and object paths are namespaced;
  - (d) an RLS bypass attempt with a missing `app.user_id` fails closed;
  - (e) the extension token for A cannot submit for B.
- The suite is generated from the OpenAPI route list, so new routes are covered automatically.

---

## Observability and Operations

### Logs

- **Format:** structlog JSON with `ts`, `level`, `service`, `trace_id`, `span_id`, `user_hash` (HMAC of `user_id`), `event`, `code`, `latency_ms`, `config_version`.
- **Redaction processor:** drops keys in the content deny-list (`text`, `body`, `excerpt`, `prompt`, `completion`, `title`, `url` → hashed) and scans for emails and tokens.
- **Retention:** 14 days.
- **Canary tests:** planted strings must never appear in logs.

### Metrics (Prometheus names, initial)

| Group | Metrics |
|---|---|
| Ingestion / sync | `ingest_jobs_total{status}`, `ingest_latency_seconds`, `sync_lag_seconds{provider}`, `sync_errors_total{provider,class}`, `webhook_received_total{provider,verified}`, `channel_expiring{provider}` |
| Pipeline health | `outbox_backlog`, `outbox_publish_latency_seconds`, `projection_lag_seconds{store}`, `projection_failures_total{store}`, `reconciliation_drift_ratio{store}`, `dead_letters_open` |
| LLM | `llm_requests_total{task,model,status}`, `llm_latency_seconds{task}`, `llm_tokens_total{task,dir}`, `llm_cost_usd_total{model}`, `structured_output_repairs_total`, `circuit_open{provider}` |
| Retrieval / grounding | `retrieval_candidates_blocked_total{reason}`, `grounding_failures_total`, `abstentions_total{reason}`, `injection_flags_total{source_type}` |
| Proactivity funnel | `needs_detected_total{type}`, `suggestions_total{status,reason}`, `notifications_total{channel,status}`, `interruptions_per_user_day` |
| Actions | `actions_total{type,status}`, `action_verification_failures_total`, `undo_total` |
| API | `http_requests_total{route,status}`, `http_latency_seconds{route}` |

### Traces

- **OpenTelemetry spans:** `api → orchestrator.node → tool → db/chroma/neo4j/llm`.
- **Langfuse** receives the LLM I/O:
  - for `data_class = synthetic`, the full prompt/response;
  - for `real`, metadata only by default (model, tokens, latency, evidence IDs). Full text requires a per-incident, time-boxed support grant.

### Dashboards and alerts

- **Dashboards:** service health; pipeline (outbox, projections, dead letters); connectors; LLM cost/latency; proactivity funnel; pilot SLO.
- **Alerts (pilot hours):**
  - API 5xx > 2% over 5 min;
  - p95 latency above the configured target for 15 min;
  - outbox backlog > 1,000 or age > 5 min;
  - projection lag > 15 min;
  - reconciliation found orphaned deleted data (**page immediately**);
  - isolation canary failure (**page**);
  - disk > 80%;
  - backup failure;
  - channel renewal failure.

### Degraded modes

| Failure | Degraded behaviour | User-visible |
|---|---|---|
| Neo4j down | Graph retriever off; projections queued | "Relationship view temporarily unavailable" |
| Champion LLM down | Approved fallback for R0/R1 tasks; extraction queue paused | Status banner |
| Connector provider outage | Sync paused with backoff; stale-data labels | Source status "delayed" |
| External notification failure | In-app only | None beyond the feed |
| Action provider failure | Actions disabled; Observe/Suggest/Draft continue | "Actions unavailable" |

### Operations

- **Runbooks** (`docs/runbooks/`): deploy, rollback, restore, key rotation, incident, dead-letter triage, channel renewal failure, deletion failure, pilot onboarding/offboarding.
- **Pilot on-call:** rotating team member during declared pilot hours (e.g. 09:00–22:00 local).

---

## Deployment Environments and Costs

### Environments

| Environment | Purpose | Data | Providers | Hosting |
|---|---|---|---|---|
| Local | Development | Synthetic worlds; developer's own synthetic user | Mock providers; polling (no public URL) | Docker Compose on laptops (16 GB RAM recommended; Neo4j/Chroma profiles optional) |
| Test (CI) | Automated tests | Fixtures | Mock providers | GitHub Actions + testcontainers |
| Staging | Integration with real providers | Synthetic Google test accounts (team-created) | Real Google/GitHub test apps; public TLS webhooks | VM (compose project `staging`) |
| Demo | Final demonstrations | Synthetic world snapshot | **Offline synthetic path**: fixtures instead of connectors | Same VM (`demo` profile), plus a laptop fallback image |
| Final evaluation | Frozen runs | Locked test worlds (restricted) | Mock providers only (deterministic) | Isolated compose project with frozen image digests |
| Pilot (production) | 5–10 consented users | Real, consented | Real providers  | VM (compose project `pilot`), **separate database and credentials from staging**; ideally a separate VM |

### Required accounts and credentials

- **GitHub:** the organization; a GitHub App (staging + pilot).
- **Google Cloud:** two projects (dev/staging and pilot) with OAuth consent screens, Pub/Sub topics, the Calendar/Gmail/Drive/Tasks/People APIs, and a Picker API key.
- **Atlassian:** a developer app, only if Jira is built.
- **Infrastructure:** a domain and DNS; a VM provider; an on-demand GPU provider.
- **Services:** model-provider accounts approved by the model data policy; an email provider only if the optional digest is enabled.
- **Extension:** a Chrome Web Store developer account (one-time fee), or unlisted/unpacked distribution for the pilot.
- **Backups:** a bucket with separate credentials.

### Approximate cost categories (deployment-time estimates, not quotes)

| Category | Driver | Rough monthly range |
|---|---|---|
| VM (8 vCPU, 32 GB, 200 GB SSD) | Staging + pilot | ~US$30–90 (depends on provider) |
| On-demand GPU | Model scorecards, optional local-model runs | ~US$0–100 (hourly rental for experiments only) |
| Hosted LLM usage | Synthetic development/evaluation runs and separately approved pilot use only | ~US$20–200 (model-dependent; tracked by E28 with a budget alert) |
| Object storage + backups | Uploads, backups | ~US$1–10 |
| Domain | TLS endpoints | ~US$1–2 (annual fee amortized) |
| Email provider | Digest | Free tier likely sufficient |
| Google Cloud APIs / Pub/Sub | Push, API calls | Expected to stay within free quotas at pilot scale (verify in the console) |
| Chrome Web Store | Extension distribution | One-time registration fee |

**Illustrative operating range:** approximately US$60–400 per month, with model usage the most variable item. A budget alert is configured at 80% of the approved monthly budget. The actual provider and budget are selected at deployment.

### Backup and recovery

The encrypted-backup policy applies. The restore drill is blocking evidence for Pilot Readiness.

---

## Risk and Contingency Plan

### Top risks

| # | Risk | Probability | Impact | Mitigation | Trigger → response | Owner |
|---|---|---|---|---|---|---|
| R1 | Scope exceeds capacity | High | High | Outcome-based readiness milestones and the contingency hierarchy | A core milestone misses its agreed internal review date → apply the next cut level | Team |
| R2 | Gmail restricted-scope / Testing-mode friction | High | Medium | Label minimization; Internal app path; weekly reauth UX | Pilot users cannot connect → pilot runs on Calendar + Drive + uploads; Gmail evaluated on synthetic fixtures | Platform |
| R3 | Hardware unknown or insufficient for open models | Medium | High | Model and Foundation Readiness profiling; hosted fallback for synthetic data; quantization | No viable local candidate at readiness review → use an approved synthetic-data hosted model for experiments or select a smaller open model; report the limitation | Intelligence |
| R4 | Locked-test leakage or late datasets | Medium | High | Custodian, sealed DVC remote, MVP 3 deadline | Test not sealed by MVP 3 → reduce to 2 test worlds; report reduced power | Experience |
| R5 | Weak proactive gold labels | Medium | Medium | Double annotation, adjudication, silence cases | κ < 0.6 → revise the handbook; report per-stage uncertainty | Experience |
| R6 | Extraction quality on email/transcripts | Medium | High | Deterministic extractors; span validation; gold set | F1 < 0.6 at MVP 2 → narrow predicates; more human confirmation | Data |
| R7 | Cross-user leak | Low | Critical | RLS, per-user collections, isolation suite blocking | Any failure → stop the release; incident process | Platform |
| R8 | Neo4j operational instability | Low | Medium | Capability flag; reconciliation | Repeated failures → PostgreSQL bounded traversal (the graph fallback) | Data |
| R9 | Extension integration slips | Medium | Low (outside the claim) | Mock-first; independent acceptance | Not ready by MVP 4 → excluded from the pilot; evaluated standalone | Platform |
| R10 | Pilot recruitment/ethics delay | Medium | Medium | Seek the ethics determination early; use controlled team dogfooding | No approval by MVP 4 → pilot with consented team members only; report | Experience |
| R11 | LLM cost overrun | Medium | Low | Accounting, budgets, caching, smaller models for judges | 80% budget alert → reduce repeats; cache results | Intelligence |
| R12 | Team availability (exams) | High | Medium | Buffer in the MVP 3/4 windows; bus-factor pairing | Member unavailable > 1 week → the backup takes the critical-path items | Team |
| R13 | Provider API/policy change | Low | Medium | Re-verify at MVP 3; fixtures | Change detected → adapt the connector; synthetic fixtures for evaluation | Platform |

### Contingency hierarchy mapped to features

| Level (preserve in order) | Features | Keep / Simplify / Defer / Post-FYP |
|---|---|---|
| 1 Core research claim and evaluability | Conditions A–D, locked test, freeze, harness, grounding measurement | **Keep** |
| 2 Memory, retrieval, evidence traceability | Upload + Calendar + (Drive/Gmail) ingestion; world-state; hybrid retrieval; citations; correction; deletion; isolation | **Keep**; simplify by using Gmail on synthetic fixtures only (R2) |
| 3 PWM / graph contribution | Identity service, Neo4j projection, graph retriever, path explanations, D−graph ablation | **Keep**; fallback: PostgreSQL traversal with the same ablation (the graph fallback) |
| 4 Separate proactivity evaluation | Need/timing/suggestion records and scorers; gates; budgets | **Keep**; simplify timing to rules only |
| 5 Explainability and feedback loop | Why/Why-not, trust, reranking | Keep Why; **simplify** Why-not to the planning workflow only; reranking kept |
| 6 Goal planning and measurable progress | Goals, milestones, plans, checkpoints, drift, conflicts | Keep planning + checkpoints; **simplify** drift to the inactivity rule only |
| 7 Safe bounded automation | Calendar/task actions | **Simplify** to `tasks.create` + `calendar.create_event` only; if Pilot Readiness is at risk, retain preview-only drafts and defer provider writes |
| 8 Secondary integrations | Tasks read, GitHub, Contacts, Jira, extension in the pilot | **Defer**: Jira first, then GitHub, then Contacts; extension evaluated standalone |
| 9 Optional polish / stretch | Mobile pass, email digest, research discovery, local mode, catch-up, weekly reflection, learned models, graph visualization | **Post-FYP** first, in the listed order |

**Cut triggers:**

- Primary Workflow Readiness misses its agreed internal review date → cut contingency levels 9 and 8.
- Pilot Readiness misses its agreed internal review date → apply the level 7 simplification and retain preview-only actions.
- Configuration Freeze is at risk → stop optional explanation refinements and all stretch work. Never cut the core research claim, safety invariants or evaluation reproducibility.

---

## Definition of Done

| Level | Done when |
|---|---|
| Story | Code merged with tests (unit + integration where relevant); contracts regenerated; isolation suite green; logs redacted; metrics and traces emitted; docs/ADR updated if a decision changed; acceptance criteria demonstrated in staging |
| Epic | All stories done; the epic-level scenario test passes; the runbook entry exists for new operational behaviour; the owner and backup have walked through it |
| Connector | SDK contract suite passes; fault scenarios pass on mock providers; staging sync with a test account verified; scopes reviewed; disconnect × 3 + deletion verified; the provider constraints re-checked |
| Workflow (evaluated) | Output schema validated; every item carries evidence IDs; the permission counterfactual passes; scorer implemented; validation metrics recorded in `eval_runs` |
| MVP | All MVP acceptance criteria evidenced (metrics stored, demo recorded, tests green); the risk register updated; deferred items listed with their tier |
| Readiness milestone | Required evidence artifacts are linked in the milestone review record; every blocking invariant passes; supervisor review is recorded where required |
| Evaluation-ready | Config frozen; datasets versioned; scripts tagged; results reproducible from `eval_runs` in a clean environment |

---

## Implementation Decision Rationale

| Decision | Reason |
|---|---|
| MVP-based organization | Completion is measured by user-visible, testable outcomes rather than calendar activity. |
| Outcome-based readiness milestones | Evidence reviews remain valuable, but they are named after demonstrable outcomes instead of numbered gates or weekly dates. |
| Incremental migrations | The memory system must evolve without forcing an unsafe all-at-once schema freeze. |
| Progressive deployment profiles | End-state functionality is preserved while early MVPs and developer machines run only the services needed for their current capability. |
| PostgreSQL canonical; ChromaDB and Neo4j derived | Permissions, corrections and deletion require one authoritative state, while semantic and graph indexes must be rebuildable. |
| Fixed three-agent harness | Three bounded reasoning roles demonstrate coordination without the debugging and evaluation cost of an agent swarm. |
| Dynamic routing, no dynamic roles | Routing improves efficiency while fixed roles preserve permissions, reproducibility and evaluation. |
| Behaviour as services | Feature calculation and lifecycle rules must be transparent, deterministic and independently testable. |
| Separate need, timing and suggestion stages | A suggestion may be needed but badly timed, or timely but poor; combining them hides the failure source. |
| Four memory dimensions | Retention, current validity, stability and verification answer different questions and must not be collapsed. |
| Versioned temporal state | Changes and completions require history, provenance and dependent-state invalidation rather than overwrite. |
| Typed feedback | Relevance, truth, trust, timing and deletion have different meanings and must not corrupt one another. |
| User correction precedence | The system must respect explicit correction while still surfacing later authoritative contradictions. |
| Synthetic-first development | It enables reproducible testing without exposing personal data before security controls exist. |
| MatrAIx as persona seeds | It adds controlled diversity, while new hidden worlds prevent public-persona recall from becoming the test. |
| Local model evaluation and team-controlled cloud deployment | This preserves privacy control, allows reproducible comparison and avoids dependence on one external model provider. |
| External APIs restricted to synthetic data by default | Real personal data requires a separately approved provider policy. |
| External Testing OAuth for the FYP | It is a dependable controlled-user path; public restricted-scope verification is not allowed to block evaluation. |
| Uploaded-evidence fallback for Gmail | The primary workflow remains evaluable even if public Gmail approval is unavailable. |
| Extension as an independent workstream | It can be implemented and tested early against contracts without blocking or duplicating backend authority. |
| Exact confirmation and undo for actions | Personal context does not justify silent external writes; reversibility and payload binding are essential safety properties. |
| Recency baseline | It is cheap and tests whether complex retrieval actually outperforms a simple recent-item strategy. |
| Counterfactual audit as evaluation only | It provides causal-grounding evidence without adding product complexity or user-facing instability. |
| OCR included; general vision deferred | OCR supports relevant documents with bounded risk, while general image understanding expands model and evaluation requirements substantially. |
| PDF/DOCX/TXT first; OCR in MVP 4 | The user-facing format boundary stays testable; fixture-only Markdown/VTT adapters do not silently expand product scope. |
| Licence-safe parsing default | `pypdf` and `pdfplumber` avoid assuming PyMuPDF licensing is acceptable; PyMuPDF requires an explicit review for the actual deployment. |
| Provider constraints as configuration | Quotas, token lifetimes and webhook rules change; architecture remains stable while verified provider settings and fixtures are updated. |
| English primary; Roman Urdu secondary | This matches expected use while keeping evaluation feasible; Urdu script would require a larger language-quality workstream. |
| Validation calibration and final freeze | Tuning on held-out test data would invalidate the research results. |
| TEE deferred | Encryption, access control, isolation and audit address the current threat model with less deployment complexity. |

## Start-Work Checklist

### Before dataset synthesis

- [ ] Record MatrAIx license terms, version and attribution requirements.
- [ ] Finalize persona/world and evaluation-case schemas.
- [ ] Define development, validation and locked-test partitions.
- [ ] Define ground-truth, evidence, acceptable-answer and forbidden-claim fields.
- [ ] Assign dataset audit and locked-test custody internally.

### Before model evaluation

- [ ] Audit RPWC independently.
- [ ] Generate initial development and validation worlds.
- [ ] Install candidate open-weight models locally.
- [ ] Implement consistent prompts, seeds, quantization and scorecard logging.
- [ ] Keep locked-test worlds sealed.

### Before MVP 1 coding with real team data

- [ ] Synthetic-only MVP development works end to end.
- [ ] Dogfood consent is recorded.
- [ ] Isolation, token encryption, deletion and permission tests pass.
- [ ] Real-data inference is restricted to the approved team-controlled route.
- [ ] Logs and traces pass redaction-canary tests.

### Before the formal pilot

- [ ] Ethics determination received.
- [ ] Consent, withdrawal, deletion and research-reporting materials ready.
- [ ] Retention durations calibrated and documented.
- [ ] Restore and encryption-key rotation drills pass.
- [ ] Pilot protocol, instruments and incident process finalized.
- [ ] Models, prompts and thresholds calibrated on validation data.

### Before final evaluation

- [ ] Configuration freeze recorded.
- [ ] Locked-test access remains restricted.
- [ ] All experimental conditions use the same underlying model and comparable evidence access where required.
- [ ] Final runs are marked immutable and reproducible.
- [ ] Synthetic, simulated-persona and real-pilot conclusions are reported separately.

---

## Appendix A — MVP Execution Backlog

This appendix is the implementation ordering authority. Backlog identifiers are task references, not proposal versions or calendar weeks. Work may run in parallel only after all listed dependencies are satisfied. Every epic must meet the Definition of Done and link its code, migration, tests, evaluation output and demonstration evidence.

### Dependency overview

```mermaid
flowchart TD
    D["Dataset readiness"] --> MF["Model and foundation readiness"]
    MF --> GM["Grounded memory readiness"]
    GM --> PW["Primary workflow readiness"]
    PW --> PR["Proactivity readiness"]
    PR --> PI["Pilot readiness"]
    PI --> CF["Configuration freeze"]
    CF --> FE["Final evaluation completion"]
```

The browser extension proceeds independently against the frozen extension contract after Foundation 6. It joins the core path only at MVP 4 integration. Deployment-provider selection may proceed later and does not block Dataset Readiness, local model evaluation or MVP 1 development.

### Pre-MVP backlog — data, models and foundations

| Order | Epic and objective | Depends on | Main implementation and outputs | Required verification |
|---|---|---|---|---|
| Foundation 1 | Establish repository and quality controls | — | Monorepo, environment templates, CI, lint/type/test commands, secret scanning, dependency lock files, ADR and runbook templates | Clean setup on a second machine; CI test; no committed secret; reproducible dependency install |
| Foundation 2 | Define evaluation and world schemas | Foundation 1 | Pydantic/JSON Schemas for persona seed, world, timeline event, evidence, question, proactive opportunity, silence case and acceptable answer | Schema examples; invalid-case tests; reviewer walkthrough |
| Foundation 3 | Establish dataset governance | Foundation 2 | MatrAIx/RPWC licence register, provenance fields, split policy, custodian procedure, annotation handbook and audit checklist | Licence record; split-by-world proof; locked-test access control; sample double annotation |
| Foundation 4 | Build synthetic-world generator | Foundation 2–3 | Deterministic world generator, document/calendar/task/email/browser renderers, ground-truth ledger and mutation timeline | Same seed reproduces the same world; every answer maps to evidence; contradiction/date/identity audits pass |
| Foundation 5 | Build model gateway and scorecard harness | Foundation 1–2 | Provider-independent gateway, local OpenAI-compatible adapter, synthetic-only external adapter, structured-output repair, token/latency/resource accounting | Policy blocks real data for unapproved providers; model output schema tests; repeatable scorecard run |
| Foundation 6 | Freeze shared contracts | Foundation 1–2 | API error envelope, events, connector envelope, extension contract, evidence IDs, identity/fact proposal schemas and compatibility policy | Contract generation; consumer tests; extension mock accepts/rejects fixtures correctly |
| Foundation 7 | Establish canonical security skeleton | Foundation 1, 6 | Authentication/session skeleton, PostgreSQL roles, RLS, consent, audit, data classes, source policy and transactional outbox | Cross-user isolation suite; canonical write/outbox atomicity; synthetic/real access separation |
| Foundation 8 | Select provisional models | Foundation 3–5 | Local candidate installation, hardware profile, RPWC audit subset, Autonoetic dev/validation worlds, champion/fallback registry per task | Model scorecards; English/Roman Urdu report; licence/data-policy review; Model and Foundation Readiness record |

### MVP 1 backlog — grounded personal memory

| Order | Epic and objective | Depends on | Main implementation and outputs | Required verification |
|---|---|---|---|---|
| MVP1 1 | Account, consent and source foundation | Foundation 6–7 | User/session/profile screens, consent records, source registration, audit trail and permission middleware | Authentication tests; RLS suite; consent withdrawal; forbidden source access returns no evidence |
| MVP1 2 | Text document ingestion | MVP1 1 | PDF/DOCX/TXT validation, hashing, object storage, source items, document versions, duplicate and replacement handling | Type spoofing, oversize, corrupt, duplicate and replacement tests; scans return `ocr_not_enabled` |
| MVP1 3 | Parse, chunk and project | MVP1 2 | `pypdf`/`pdfplumber`, python-docx, deterministic chunks, embedding service, Chroma projection and reconciliation | Parsing gold set; deterministic IDs; projection idempotency; rebuild from PostgreSQL |
| MVP1 4 | Extract evidence-backed memory | MVP1 3, Foundation 8 | Entity/fact/date/commitment proposals, evidence spans, four memory dimensions, canonical fact versions and human-confirmation path | Schema validity; span integrity; extraction scorecard; no fact without evidence |
| MVP1 5 | Implement temporal mutation and deletion | MVP1 4 | Correction, supersession, document replacement invalidation, tombstones and deletion coordinator for PostgreSQL/object/Chroma/cache | Correction history; old version excluded from current retrieval; zero verified deletion residue |
| MVP1 6 | Implement grounded retrieval and answers | MVP1 3–5 | Structured, keyword, semantic and recency retrievers; PostgreSQL revalidation; Orchestrator/Memory Agent; citations, sufficiency and abstention | A/B/B′/C harness; retrieval metrics; unsupported-answer abstention; citation accuracy |
| MVP1 7 | Add Calendar read through connector SDK | Foundation 6–7, MVP1 1 | Verified Calendar scopes/config, selected calendars, initial/incremental sync, reconciliation, mock fixtures and visible status | Provider checklist; cursor invalidation; duplicate notification; deletion/permission-loss tests |
| MVP1 8 | Add memory and feedback experience | MVP1 4–6 | Chat, citation inspection, memory list/detail, correct/delete controls, minimal insight, typed feedback event capture | End-to-end UI test; feedback idempotency; wrong-user target rejection; accessible error states |
| MVP1 9 | Demonstrate Grounded Memory Readiness | MVP1 1–8 | Changed-syllabus scenario, current/historical answer, correction, deletion and baseline evaluation report | All MVP 1 acceptance evidence; blocking safety invariants; recorded demonstration and milestone review |

### MVP 2 backlog — personal world model and primary workflow

| Order | Epic and objective | Depends on | Main implementation and outputs | Required verification |
|---|---|---|---|---|
| MVP2 1 | Implement backend-owned identity resolution | MVP1 4–6 | Alias observations, candidates, calibrated rules, review queue, merge redirects and reversible unmerge | False-merge safety metric; identity collision fixtures; unmerge restores references |
| MVP2 2 | Implement conflict and temporal relationship policy | MVP2 1 | Relationship versions, authority map, origin independence, conflict groups and user-correction precedence | Newest-wins baseline comparison; no silent overwrite; historical traversal and dispute tests |
| MVP2 3 | Add Neo4j as a rebuildable projection | MVP2 1–2 | Projection worker, typed nodes/edges, row versions, reconciliation and PostgreSQL fallback | Neo4j-off ingestion; full rebuild; tenant-filter lint; PostgreSQL revalidation of returned IDs |
| MVP2 4 | Add selected Drive integration | MVP1 7 | Picker/`drive.file`, picked-file sources, export/download, changes cursor, deletion/unshare handling | Provider checklist; picked-file boundary; version update; permission-loss and oversized-export tests |
| MVP2 5 | Add registered-test Gmail integration | MVP1 7 | Label selection, initial/history sync, body parsing, thread reconstruction, watch/reconciliation and upload fallback | Provider checklist; test-account flow; label removal; cursor reset; quota/backoff; injection fixtures |
| MVP2 6 | Complete hybrid retrieval and explanations | MVP2 1–5 | Structured/keyword/semantic/graph fusion, source independence, path explanations, Why and bounded Why-not | Retrieval ablation; permission counterfactual; citation/path validity; graph-down fallback |
| MVP2 7 | Implement commitments and contradiction review | MVP2 2, 5–6 | Commitment proposals, ownership/deadline confirmation, status tracking and conflict cards | No unconfirmed-owner reminder; third parties never contacted; planted conflict recall |
| MVP2 8 | Implement meeting/project preparation | MVP2 4–7 | Triggering, access disclosure, change detection, open commitments, conflict questions, cited brief and invalidation | Primary workflow dataset/scorer; changed-date and missing-access cases; every brief item grounded |
| MVP2 9 | Demonstrate Primary Workflow Readiness | MVP2 1–8 | Complete cross-source synthetic scenario plus registered-test connector proof | Workflow evaluation, forgetting-aware tests, identity/conflict reports, permission counterfactuals and milestone review |

### MVP 3 backlog — goals, behaviour and proactivity

| Order | Epic and objective | Depends on | Main implementation and outputs | Required verification |
|---|---|---|---|---|
| MVP3 1 | Implement goal/checkpoint state model | MVP1 4–5 | Goals, milestones, dependencies, completion conditions, checkpoints, task/date versioning and event history | State-machine/property tests; completion/reopen/change-date invalidation; historical query tests |
| MVP3 2 | Implement Planning Agent and constraint scheduler | MVP3 1, MVP2 6 | Plan schema, availability retrieval, dependency ordering, estimates, runner-up, conflict detection and confirmation | Feasibility/constraint scorer; deterministic scheduler tests; no silent calendar write |
| MVP3 3 | Normalize privacy-safe activity events | MVP2 4–5, MVP3 1 | Canonical activity events from approved sources/app/extension contract; third-party exclusion and retention | Data minimization tests; no email body in activity table; no third-party behaviour features |
| MVP3 4 | Produce transparent behaviour observations | MVP3 3 | Feature windows, support references, provisional confidence components, correction/suppression/deletion and lifecycle | Planted-pattern precision/recall; support visibility; durable facts unaffected by behaviour decay |
| MVP3 5 | Implement independent proactivity stages | MVP3 1–4 | Need Detector, evidence package, candidate generator/ranker, Timing Engine, budgets, quiet hours and duplicate/state-change suppression | Need, timing and suggestion tests run independently; silence cases; cancellation and budget tests |
| MVP3 6 | Implement typed feedback handlers | MVP3 5, MVP1 8 | Dedicated handlers for truth, deletion, relevance, trust, timing, suggestion and checkpoint outcomes | Mutation matrix tests prove one feedback category cannot update unrelated state |
| MVP3 7 | Add in-app delivery and optional integrations | MVP3 5–6 | Durable schedules, in-app notifications/feed, optional email digest, Tasks read; Contacts/GitHub only if workflow-justified | Revalidation at delivery; quiet-hours handling; duplicate/idempotency; provider checklist for every enabled connector |
| MVP3 8 | Deliver secondary and demonstration workflows | MVP3 1–7 | Proactive work planning, daily briefing and commitment tracking; catch-up if capacity remains | Planning gold cases; stage metrics; explanation and user-control tests |
| MVP3 9 | Demonstrate Proactivity Readiness | MVP3 1–8 | Grounded plan and proactive scenario with explicit need/timing/suggestion traces | Stage-level reports; interruption burden; personalization alignment; milestone review |

### MVP 4 backlog — safe actions, OCR and extension integration

| Order | Epic and objective | Depends on | Main implementation and outputs | Required verification |
|---|---|---|---|---|
| MVP4 1 | Implement the action safety kernel | MVP3 1–2, Foundation 7 | Action proposal, risk classification, preview, payload hash, exact confirmation, revalidation, idempotency, verification and audit | Zero unconfirmed writes; expired/mismatched confirmation rejection; ambiguous-timeout tests |
| MVP4 2 | Add bounded Calendar and Tasks writes | MVP4 1, connector verification | Approved create/update/complete/reopen/cancel inventory, provider verification and compensation/undo | Mock fault suite; staging synthetic accounts; provider state matches confirmed payload; undo tests |
| MVP4 3 | Activate OCR ingestion | MVP1 2–5 | Scan detection, OCRmyPDF/Tesseract, PNG/JPG/scanned PDF flow, confidence storage and critical-field confirmation | CER score; low-confidence date/amount never silently current or pre-filled; general vision remains blocked |
| MVP4 4 | Complete extension independently | Foundation 6 | Local privacy rules, observation minimization, incognito exclusion, versioned mock API, batching/retry, local queue and deletion | Standalone requirements evidence; contract suite; no private/metadata-only text leak; no canonical/Neo4j direct writes |
| MVP4 5 | Integrate extension with backend | MVP2 1–3, MVP3 3–6, MVP4 4 | Device auth, evidence-candidate ingestion, backend identity/memory/conflict ownership, deletion/disconnect coordination | Replay idempotency; cross-user token misuse; Neo4j-disabled ingestion; delete cascade |
| MVP4 6 | Complete retention, export and source controls | MVP1 5, MVP3 4–7 | Stop Collection/Exclude/Delete, account export/delete, retention jobs, backup-expiry note and user-visible status | Each disconnect choice; export authorization; delete-all verification; expired-data retrieval denial |
| MVP4 7 | Harden security and recovery | MVP4 1–6 | Key rotation, restore, prompt-injection, dependency/container scanning, log redaction, incident and dead-letter runbooks | Isolation, deletion, restore, rotation and injection drills; dogfood gate evidence |
| MVP4 8 | Establish Pilot Readiness | MVP4 1–7 | Consent/withdrawal materials, ethics determination, provider records, validation-calibrated pilot-facing policies, deployment profile and operational ownership | All pilot blocking evidence; preview-only action fallback if writes are not ready |

### MVP 5 backlog — freeze, evaluation and reporting

| Order | Epic and objective | Depends on | Main implementation and outputs | Required verification |
|---|---|---|---|---|
| MVP5 1 | Complete validation calibration | MVP3 9, MVP4 8 | Validate models/prompts, retrieval, identity, behaviour, need/timing/suggestion policies and provisional windows without touching locked test | Validation report; change log; no locked-test access by implementers |
| MVP5 2 | Pre-register analysis and freeze configuration | MVP5 1 | Analysis plan; dataset/code/image/model/prompt/config manifests; immutable registry states | Configuration Freeze review; hashes reproduced in a clean environment |
| MVP5 3 | Execute synthetic conditions and ablations | MVP5 2 | A/B/B′/C/D, D−graph, D−feedback and D−temporal runs plus counterfactual evidence audit | Identical underlying model controls; complete run provenance; no post-freeze tuning |
| MVP5 4 | Run blinded scoring and statistics | MVP5 3 | Automated scorers, randomized/blinded human judgements, agreement, CIs, effect sizes and multiple-comparison handling | Reproducible analysis; judge agreement; primary/secondary outcomes clearly separated |
| MVP5 5 | Conduct approved pilot if available | MVP4 8, MVP5 2 | Consent, onboarding, controlled use, typed feedback, withdrawal/deletion and descriptive within-user analysis | Ethics conditions met; synthetic and pilot results never pooled; incident/withdrawal path tested |
| MVP5 6 | Evaluate secondary and exploratory capabilities | MVP5 3–5 | Roman Urdu subset, personalization, forgetting, checkpoint progress, extension and research discovery only if capacity remains | Results labelled secondary/exploratory; no scope claim based solely on simulated personas |
| MVP5 7 | Produce final evidence and demonstration | MVP5 3–6 | Results, failure taxonomy, limitations, cost/latency, reproducibility pack, offline demo snapshot and presentation evidence | Final Evaluation Completion record; clean replay; supervisor-ready demonstration |

### Parallelization rules

- Dataset generation and model-gateway work may run in parallel after the evaluation schemas are stable.
- Frontend work may use contract mocks before backend completion, but contract changes require consumer tests.
- The extension may proceed independently after extension-contract freeze; it must not assume Neo4j availability.
- Connector adapters may be developed against mock providers before OAuth setup, but a real connector is incomplete until its provider-verification checklist and staging proof pass.
- Neo4j and Chroma projection work may run beside canonical feature work because PostgreSQL contracts remain authoritative.
- Evaluation scripts must be implemented with the corresponding capability, not postponed entirely to MVP 5.
- No task may bypass RLS, canonical mutation, policy checks, evidence requirements or confirmation binding to accelerate a demonstration.

---

## Appendix B — Implementation Guardrails

| Guardrail | Enforced by | Blocking test/evidence |
|---|---|---|
| Canonical truth lives in PostgreSQL | Repositories, transactions and outbox | Rebuild Chroma/Neo4j from PostgreSQL; derived-store writes unavailable to agents |
| Every user-scoped operation is tenant-bound | RLS, scoped repositories and authenticated context | Cross-user isolation suite on every migration and release |
| No factual output without evidence | Evidence package and grounding checker | Unsupported-claim and citation-accuracy tests |
| No stale/superseded/deleted fact in current answers | Retrieval eligibility and temporal filters | Forgetting-aware and deletion replay tests |
| No real data to unapproved external models | Model gateway data-class policy | Planted real-data request is blocked and audited |
| No agent-controlled permissions or canonical writes | Deterministic tools and service allowlists | Agent tool-permission contract tests |
| No external write without exact current confirmation | Action safety kernel | Zero unconfirmed writes; payload-hash and state-revalidation tests |
| No automatic third-party profiling | Activity normalizer and feature allowlist | Third-party behaviour-feature test produces zero records |
| No silent expansion of connector scope | Provider checklist and incremental OAuth | Requested-scope snapshot and connector contract test |
| No silent scan failure | Upload classifier | Pre-MVP-4 scan returns `ocr_not_enabled`; MVP 4 returns OCR status/confidence |
| No tuning after freeze | Registry state and run manifests | Frozen hash mismatch aborts evaluation |
| No optional feature may block the research claim | MoSCoW and contingency hierarchy | Readiness review verifies core path independently of stretch features |

---

## Appendix C — Requirements Traceability Matrix

This matrix links approved scope to implementation and verification. Detailed component and evaluation tables remain authoritative for field-level behaviour.

| Requirement | Main components/services | Canonical schema/contracts | Primary verification | Readiness evidence |
|---|---|---|---|---|
| Account isolation and consent | C02 API layer, C03 Auth and Session, C04 Policy Enforcer and Consent | users, sessions, consents, sources, RLS policies | Cross-user isolation; withdrawal; policy counterfactual | Model and Foundation / every later milestone |
| PDF/DOCX/TXT memory ingestion | C08–C11, C13 | artifacts, source_items, document_versions, chunks, evidence, fact_versions | Parser/extraction tests; version replacement; citation integrity | Grounded Memory Readiness |
| OCR without general vision | C08–C09 | OCR fields on document_versions/chunks; upload contract | OCR CER; low-confidence critical-field confirmation; blocked visual interpretation | Pilot Readiness |
| Temporal memory and forgetting | C13–C15 | fact_versions, supersedes links, validity, claim status | Current/historical/trajectory accuracy; obsolete-use rate | Grounded Memory and Primary Workflow Readiness |
| Conflict and correction | C13–C15 | conflict groups, fact versions, authority/reason codes | Planted conflicts; no silent overwrite; user correction precedence | Primary Workflow Readiness |
| Identity resolution | C12 | entities, aliases, candidates, decisions, redirects | False-merge rate; reversible unmerge | Primary Workflow Readiness |
| Hybrid retrieval and citations | C16–C17, C18 (model gateway) | retrieval request/evidence package/citation contracts; projection refs | Recall/MRR/nDCG; permission revalidation; grounding | Grounded Memory / Primary Workflow Readiness |
| Fixed three-agent harness | C19 and agent state contracts | agent_runs, decision traces, tool policies | Termination/limit tests; tool allowlists; reproducible routing | Grounded Memory onward |
| Meeting/project preparation | Workflow services, C13–C19, connectors | meeting_briefs, commitments, evidence/citations | Primary workflow cases; missing-access and change scenarios | Primary Workflow Readiness |
| Goals and checkpoint planning | C36, Planning Agent (C19) | goals, milestones, dependencies, checkpoints, plans, work_sessions | Feasibility, progress and state-transition tests | Proactivity Readiness |
| Behaviour observation | C20–C22 | activity_events, features, observations and support | Pattern P/R; lifecycle; third-party exclusion | Proactivity Readiness |
| Separate need/timing/suggestion evaluation | C23–C26 | need_predictions, candidates, timing_decisions, suggestions, deliveries | E17–E20 stage metrics and silence cases | Proactivity / Final Evaluation |
| Typed feedback | C28 | feedback_events and subsystem-specific aggregates | Feedback mutation matrix and idempotency | Proactivity Readiness |
| Safe actions | C27 | action proposals, confirmations, executions, audit | Hash binding, revalidation, idempotency, verification and undo | Pilot Readiness |
| Source disconnect and deletion | C29 plus connector SDK | source retained-data state, deletion requests/tasks, tombstones | Stop/Exclude/Delete scenarios; zero verified residue | Grounded Memory / Pilot Readiness |
| Browser extension boundary | C35 extension client + C34 Extension Ingest API | extension contract, devices/tokens, evidence candidates | Standalone contract/privacy suite; integration replay and deletion | Pilot Readiness |
| Local testing and controlled cloud deployment | Model gateway and deployment profiles | model registry, provider/data policy, environment config | Local scorecards; real-data route policy; deployment smoke/recovery | Model and Foundation / Pilot Readiness |
| Synthetic worlds and locked evaluation | C32 (with C31 audit for locked-test access) | dataset manifests, eval runs/results, frozen manifests | Split audit; blinded runs; reproducibility | Dataset Readiness / Configuration Freeze / Final Evaluation |
| Roman Urdu secondary capability | Model gateway, retrieval and evaluation | language labels and separate result strata | Roman Urdu E06/E07 subset reported separately | Final Evaluation Completion |
| Research discovery stretch | Discovery workflow only | outbound policy log, saved/ignored result state | No personal text outbound; precision/save rate reported as exploratory | Optional after core Final Evaluation work |

### Traceability update rule

A requirement is not considered implemented merely because code exists. Its traceability row must point to:

1. an approved scope statement;
2. the responsible component or deterministic service;
3. a canonical table or versioned contract;
4. at least one automated or human-audited test;
5. the readiness milestone that accepts the evidence.

When scope, schema or provider behaviour changes, the same change must update the relevant contract, migration, fixture, test and traceability row in one reviewed pull request.
