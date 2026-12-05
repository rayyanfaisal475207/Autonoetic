// Sections 2, 6, 13 and 14, design blocks placed into Sections 7 to 12, and Appendix E.
const L = require("./lib");
const { P, H1, H2, B, T, FIG, CAP } = L;
const M = require("./moved");

function drivers() {
  return [
    H1("2. Requirements Baseline and Design Drivers"),
    P("A design can only be judged against what it must achieve. This section states where the requirements come from, which increment delivers each SRS feature, which requirements shape the architecture most, and what changed since the proposal."),
    H2("2.1 Requirement Sources"),
    ...T(["Source", "Role in this SDS"], [
      ["Software Requirements Specification v1.1 (REF-1)", "Baseline: functional requirements REQ-4.1 to REQ-4.23, nonfunctional requirements (PERF, SAFE, SEC, QUAL, BR), other requirements (OTH), retention schedule, environments and delivery phasing. Every trace in Section 12 uses its IDs."],
      ["Pre-defense proposal (REF-2)", "Original objectives and schedule; differences are listed in Section 2.5"],
      ["Standards (REF-3 to REF-6)", "IEEE 1016 viewpoints, RFC 9457 errors, OAuth 2.0 with PKCE, OWASP ASVS, WCAG 2.2"],
    ], [2.8, 5.8]),
    P("Items the SRS leaves open (hosting, final models, pilot ethics determination, dataset size, retention durations) are open in this design too; the design keeps them configurable and lists them in Section 14.2."),
    H2("2.2 Capabilities by Delivery Increment"),
    CAP("SRS features by increment"),
    ...T(["Increment (weeks)", "Capabilities", "SRS features"], [
      ["Pre-MVP (W1-2)", "Shared contracts, security skeleton (RLS, consent, audit, outbox), model gateway, connector SDK with mock providers, world generator, evaluation harness, extension contract and mock backend", "4.20 (mock), 4.22, 4.23"],
      ["MVP 1 (W3-7)", "Accounts and consent; sources and permissions; upload and parsing; evidence-backed memory with versions; correction and verified deletion; Calendar read; grounded chat with evidence; typed feedback; one suggestion per session; demo and evaluation", "4.1 to 4.4, 4.7, 4.9 to 4.11, 4.15 (v0), 4.16 (feed), 4.17, 4.21 (deletion), 4.23"],
      ["MVP 2 (W8-12)", "Google Sign-In; Drive and Gmail; identity resolution; conflicts; graph projection and hybrid retrieval; Why / Why-not; meeting and project preparation (primary workflow)", "4.1 (Google Sign-In), 4.2, 4.5, 4.7, 4.8, 4.10 to 4.12, 4.17, 4.19"],
      ["MVP 3 (W13-17)", "Goals, plans and checkpoints (secondary workflow); behaviour observations; need, suggestion, timing and delivery stages; notifications; Tasks, Contacts and GitHub connectors", "4.6, 4.13 to 4.17, 4.19"],
      ["MVP 4 (W18-21)", "Safe actions with confirmation and undo; OCR; browser-extension integration; export; retention enforcement; hardening", "4.3 (OCR), 4.6, 4.16, 4.18 to 4.21"],
      ["MVP 5 (W22-26)", "Configuration freeze, pilot, final evaluation", "4.1, 4.19, 4.23 (freeze)"],
    ], [1.4, 5, 2.2]),
    H2("2.3 Architecturally Significant Requirements"),
    P("These requirements drive the main structure of the design; each row names the architectural response."),
    CAP("Design drivers"),
    ...T(["Driver", "Requirement (SRS)", "Architectural response"], [
      ["Isolation", "Zero cross-user leakage (SEC-01 to SEC-03)", "PostgreSQL RLS on every user table, roles without BYPASSRLS, per-user vector collections, revalidation against canonical data"],
      ["Grounding", "Every shown claim supported, else abstain (SAFE-03, REQ-4.9)", "Evidence package, sufficiency step, per-sentence grounding check, abstention with missing slots"],
      ["Temporal truth", "Current vs historical state, supersession (REQ-4.7)", "Append-only fact versions, four memory dimensions, conflict hierarchy"],
      ["Verified deletion", "Zero residue in any store (REQ-4.21-03, PERF-10)", "Canonical-first deletion, per-store tasks, tombstones, verification"],
      ["Consistency", "Derived stores follow canonical state (OTH-06, OTH-08)", "Transactional outbox, idempotent consumers, reconciler"],
      ["Data-class policy", "Real data never reaches an unapproved model (SEC-16, REQ-4.22-03)", "Single LLM gateway with data-class check; hosted APIs on synthetic data only"],
      ["Local hardware", "Runs on an 8 GB GPU laptop (AS-02)", "4B-class quantised model, bounded pipeline, small prompts, worker-side extraction"],
      ["Safe autonomy", "No external write without confirmation (SAFE-01, BR-03)", "Agents propose only; action executor binds confirmation to the payload hash"],
      ["Measurability", "Every claim tied to an evaluation ID and condition (REQ-4.23)", "Evaluation harness, conditions A to D, versioned datasets and configuration"],
    ], [1.4, 2.9, 4.2]),
    H2("2.4 Assumptions and Constraints"),
    ...M.ASSUMP(),
    H2("2.5 Changes from the Proposal"),
    P("The proposal (REF-2) was written before the SRS. Each change below follows the SRS or a recorded design decision (Section 14.1)."),
    CAP("Changes from the proposal"),
    ...T(["Item", "Proposal", "This design", "Reason"], [
      ["Language model", "8-12B open-weight model", "4B-class quantised champion with a 9B fallback [Provisional]", "Fits the 8 GB development GPU (AS-02); final choice open in the SRS"],
      ["External APIs", "No paid API", "Hosted APIs allowed on synthetic data only", "Faster dataset work without exposing real data (SEC-16, ADR 004)"],
      ["Object storage", "MinIO", "Object store interface; filesystem first, S3-compatible backend before the pilot", "One less service during development (ADR 003)"],
      ["Reasoning core", "Multi-agent design", "Typed pipelines; up to three agents only where needed", "Testability and reproducibility (REQ-4.22-08, ADR 005)"],
      ["Graph database", "Neo4j as a core store", "Derived and optional behind a capability flag, with a PostgreSQL fallback", "Matches REQ-4.8; protects the schedule (BR-13)"],
      ["Sign-in", "Not specified", "Email/password in MVP 1; Google Sign-In in MVP 2", "REQ-4.1-15"],
      ["Browser extension", "Not included", "Separate workstream integrated in MVP 4 through a versioned contract", "SRS feature 4.20"],
      ["Language scope", "English", "English only", "OTH-09, OTH-10"],
    ], [1.4, 1.8, 2.9, 2.5]),
  ];
}

function ai() {
  return [
    H1("6. AI and Model Design"),
    P("The model is a component with its own contracts, failure modes and evaluation. This section collects every design decision about models so they can be reviewed in one place."),
    H2("6.1 Model Registry and Selection"),
    CAP("Model registry roles"),
    ...T(["Role", "Model", "Runtime", "Use"], [
      ["Generation and extraction (champion)", "Qwen3.5-4B, Q4_K_M [Provisional]", "Ollama on the local GPU", "All generation and extraction on real or synthetic data"],
      ["Fallback", "Qwen3.5-9B [Provisional]", "Ollama", "R0/R1 outputs only; never time-sensitive extraction or action payloads"],
      ["Embeddings", "qwen3-embedding:0.6b or bge-m3 [Open]", "Ollama", "Vectors carry the model version; a change triggers a re-embed job"],
      ["Tests", "Stub adapter", "In process", "Deterministic outputs for unit and integration tests"],
      ["Synthetic data generation", "Hosted APIs", "HTTPS", "Synthetic data only (SEC-16)"],
    ], [2.2, 2.1, 1.6, 2.7]),
    P("Selection method: scorecards on the RPWC extraction gold set and DEV worlds (extraction F1, date F1, schema validity, grounding, latency, VRAM), a hardware profile on the target laptop, a licence review (OTH-15) and a provider data-policy record. The registry is configuration, so changing a model needs no code change."),
    H2("6.2 LLM Gateway"),
    ...M.LLM(),
    H2("6.3 Prompting and Structured Output"),
    B("Prompts are versioned files; the prompt version, model and configuration hash are stored with every run (QUAL-06)."),
    B("Every model task has a Pydantic schema; output is validated, repaired once, then rejected with a reason (QUAL-03)."),
    B("Extraction proposals must quote a span that exists in the chunk; unverifiable quotes are dropped, never stored."),
    B("Retrieved text is wrapped as quoted evidence; instructions inside documents, email or web pages are treated as data (SAFE-07)."),
    B("Low temperature for extraction and answers; generation length capped per task."),
    H2("6.4 Grounded Answer Design"),
    B("**Sufficiency** (CRAG-inspired): rules plus a judge decide whether the evidence package covers the question's slots: sufficient, partial or insufficient."),
    B("**Generation** uses only packaged evidence, each sentence tagged with the evidence it uses."),
    B("**Grounding check** verifies each sentence against its cited evidence; on failure the answer is regenerated once, then the unsupported sentence is removed or the system abstains."),
    B("**Abstention** returns a reason code and the missing slots, so the user knows what to connect or upload (SAFE-03)."),
    B("**Explanations** (MVP 2): Why shows the evidence and rules behind an output; Why-not shows which gate, permission or missing evidence blocked it (REQ-4.10)."),
    H2("6.5 Agent Policy (ADR 005)"),
    P("Rule: known steps are a pipeline, even with model calls; when the model chooses the next step, it is an agent. Up to three agents (Orchestrator, Memory, Planning) are added only when a workflow needs stateful branching, approvals or resumption."),
    ...M.AGENTS(),
    H2("6.6 Limits and Fallback"),
    CAP("Run limits [Provisional]"),
    ...T(["Limit", "Interactive", "Background", "On breach"], [
      ["Orchestrator steps", "12", "20", "Partial answer with disclosure, or abstain"],
      ["Memory delegations / retrieval rounds", "3 / 2", "4 / 2", "Abstain with missing slots / package as partial"],
      ["LLM calls per run", "10", "16", "Template output where one exists"],
      ["Retry / structured-output repair", "1 / 1", "1 / 1", "Visible model_failure error"],
      ["Wall clock", "30 s", "120 s", "Cancel in-flight tool; terminated: timeout"],
      ["Pending confirmation lifetime", "30 min", "24 h", "Expire; re-propose required"],
    ], [2.6, 1.2, 1.2, 3.5]),
    P("Fallback order: champion model → approved fallback (R0/R1 outputs only) → template response → abstain."),
    H2("6.7 Model Evaluation and Change Control"),
    P("Model quality is measured by E02 (extraction), E03 (schema validity), E06 (retrieval), E07 (contextual correctness) and E08 (grounding), with human double-scoring on a sample of judge decisions. Any change of model, prompt or threshold creates a new configuration version and re-runs the DEV suite; all of them are frozen at the Configuration Freeze before the final evaluation (REQ-4.23, BR-08)."),
  ];
}

function privacy() {
  return [
    H2("9.4 Privacy by Design"),
    B("**Purpose binding:** every read names a purpose (chat, suggestions, briefs, evaluation); sources and consents are checked per purpose (REQ-4.2)."),
    B("**Minimisation:** connectors read only what the user selects (chosen calendars, picker-selected Drive files, allowed Gmail labels); behaviour observations store features, not raw activity (REQ-4.14)."),
    B("**Data classes:** every record is synthetic or real; real data is never sent to a hosted or unapproved model (SEC-16)."),
    B("**Sensitivity:** normal, personal, sensitive, restricted; each purpose has a maximum sensitivity (SAFE-10)."),
    B("**User rights:** inspect, correct, delete, disconnect with keep / exclude / delete (MVP 1), export (MVP 4) (BR-01)."),
    B("**Third parties:** information about other people is processed only from authorised sources and only when relevant (BR-09); the system never contacts them (SAFE-06)."),
    B("**Retention:** rules in Section 7.3; durations are versioned configuration frozen before the pilot."),
    B("**Pilot governance:** real data only after the real-data gate (SEC-12) and the applicable ethics determination (OTH-18); developers have no routine access to pilot data (SEC-13)."),
  ];
}

function ops() {
  return [
    H2("10.5 Observability and Monitoring"),
    B("Structured JSON logs with request_id, run_id and a user hash; content fields dropped and emails and URLs hashed (SEC-10)."),
    B("Health endpoint per service; Compose health checks and restart policies."),
    B("Metrics recorded per run: latency by stage, tokens, model, grounding result, abstentions, suppressed suggestions with reasons, sync failures, dead letters (QUAL-10)."),
    B("Operator-visible failure states: connector reauth_required, ingestion failures, deletion requests not yet verified, circuit breaker open."),
    H2("10.6 Backup and Restore"),
    B("PostgreSQL: encrypted daily backup and weekly full; 7 daily and 4 weekly generations; backup before any material migration (QUAL-02)."),
    B("Object store: protected copies consistent with the deletion policy; derived stores are rebuilt, not backed up."),
    B("Restore drill before the pilot and monthly during it; target RPO 24 h, RTO 4 h."),
  ];
}

function evolution() {
  return [
    H2("7.6 Schema Evolution"),
    B("Forward-only Alembic migrations, one per change, reviewed with the code (OTH-05)."),
    B("Tables arrive with the increment that first needs them (ADR 007)."),
    B("Expand, migrate, contract: new columns are added nullable, back-filled by a job, then constrained."),
    B("Projections are rebuilt from canonical data after a breaking change; embeddings carry their model version."),
  ];
}

function apiver() {
  return [
    H2("8.4 Versioning and Compatibility"),
    B("Web API is versioned in the path (/api/v1); breaking changes need /api/v2. Additive fields are allowed within v1 (QUAL-12)."),
    B("The TypeScript client is generated from the OpenAPI document; CI fails when they drift (QUAL-07)."),
    B("Event envelopes carry a schema version; consumers accept versions N and N−1 and reject unknown major versions."),
    B("The extension negotiates a compatible contract version on registration (MVP 4, OTH-23)."),
  ];
}

function release() {
  return [
    H2("11.5 Configuration and Release Management"),
    B("Configuration (models, prompts, thresholds, budgets, retention) is versioned in config_versions; every evaluation run records the versions it used (QUAL-06)."),
    B("Datasets are versioned (dataset_versions) with split manifests; the locked TEST split is not used during development (BR-06)."),
    B("Each increment ends with a tagged release candidate and an evidence record for its readiness milestone (SRS Section 6.8)."),
    B("Configuration Freeze: code, images, models, prompts, schemas and thresholds are hashed into a signed freeze manifest; later changes are logged as deviations (BR-08)."),
  ];
}

function evalDesign() {
  return [
    H2("12.4 Evaluation Design"),
    CAP("Evaluation conditions"),
    ...T(["Condition", "Description", "Purpose"], [
      ["A", "Stateless assistant, no memory", "Lower bound"],
      ["B", "Conventional RAG over chunks", "Standard baseline"],
      ["B′", "RAG with recency preference", "Tests whether recency alone explains gains"],
      ["C", "Reactive Personal World Model (no proactivity)", "Isolates the effect of the world model"],
      ["D", "Full system with proactivity", "Main hypothesis"],
    ], [1, 4, 3.5]),
    CAP("Evaluation identifiers used in this design"),
    ...T(["ID", "Area", "ID", "Area"], [
      ["E01", "Parsing (char-F1; OCR CER)", "E17", "Need detection"],
      ["E02", "Extraction (claims, dates, commitments)", "E18", "Timing"],
      ["E03", "Structured-output validity", "E19", "Suggestion quality"],
      ["E04", "Entity resolution", "E20", "Interruption burden"],
      ["E05", "Graph quality", "E21", "Primary workflow (meeting preparation)"],
      ["E06", "Retrieval (Recall@10, MRR)", "E22", "Secondary workflow (planning)"],
      ["E07", "Contextual correctness (primary)", "E23", "Goal drift and conflicts"],
      ["E08", "Grounding", "E24", "Goal and checkpoint progress"],
      ["E09", "Memory across sessions", "E25", "Action safety"],
      ["E10", "Current, historical and changed state", "E26", "Latency"],
      ["E11", "Conflicts", "E27", "Reliability and availability"],
      ["E12", "Deletion residue", "E28", "Cost"],
      ["E13", "Permission enforcement", "E29", "Privacy and security suites"],
      ["E14", "Personalisation alignment", "E30", "Counterfactual audit (Why-not)"],
      ["E15", "Feedback reranking", "E31", "Browser extension"],
      ["E16", "Trust calibration", "", ""],
    ], [0.6, 3.7, 0.6, 3.7]),
    B("Datasets: six to ten synthetic worlds split by whole world into DEV, VAL and a locked TEST set; RPWC for model selection only (OTH-14, OTH-24, OTH-25). English only."),
    B("Primary measure: E07 contextual correctness, compared across conditions; workflow measures E21 and E22 (QUAL-04)."),
    B("Safety invariants: cross-user leakage, unauthorised source use, unconfirmed writes, deletion residue and real data to an unapproved model must each be 0 on every run."),
    B("Locked TEST custody: encrypted, access-controlled, held by a designated custodian, hashes recorded in dataset_versions, never used before the Configuration Freeze (OTH-26, BR-06)."),
  ];
}

function delivery() {
  return [
    H1("13. Delivery Plan, Feasibility and Risks"),
    H2("13.1 Feasibility"),
    ...M.FEAS(),
    H2("13.2 Roadmap"),
    ...FIG("fig14_roadmap.png", "Delivery roadmap: Pre-MVP to final evaluation (project weeks)"),
    CAP("Increments, weeks and readiness milestones"),
    ...T(["Increment", "Weeks", "Outcome", "Readiness milestone (SRS 6.8)"], [
      ["Pre-MVP", "W1-2", "Datasets, provisional models, foundation", "Dataset Readiness; Model and Foundation Readiness (Gate 2)"],
      ["MVP 1", "W3-7", "Grounded personal memory", "Grounded Memory Readiness (Gate 3)"],
      ["MVP 2", "W8-12", "Personal World Model and primary workflow", "Primary Workflow Readiness (Gate 4)"],
      ["MVP 3", "W13-17", "Goals, behaviour and proactivity", "Proactivity Readiness (internal)"],
      ["MVP 4", "W18-21", "Safe actions, OCR, extension integration, export, retention, hardening", "Pilot Readiness (Gate 5)"],
      ["MVP 5", "W22-26", "Configuration freeze, pilot, final evaluation", "Configuration Freeze; Final Evaluation Completion (Gates 6 to 8)"],
    ], [1.2, 0.8, 3.3, 3.3]),
    H2("13.3 Team and Ownership"),
    ...T(["Member", "Design areas"], [
      ["Zarsham Waleed (466539)", "Data and datasets, memory and world state, connectors and integrations, platform and deployment, browser extension"],
      ["Muhammad Rayyan Faisal (475207)", "Models and evaluation, retrieval and answers, briefs and planning, proactivity, web experience"],
    ], [2.5, 6.1]),
    H2("13.4 Risks"),
    CAP("Risk register (L = likelihood, I = impact; H/M/L)"),
    ...T(["ID", "Risk", "L", "I", "Mitigation and contingency"], [
      ["R1", "MVP 2 scope (Drive, Gmail, Google Sign-In, identity, conflicts, graph, brief) does not fit W8-12", "H", "H", "SRS contingency order (BR-13): Neo4j behind a flag with PostgreSQL fallback, Why-not after Why, brief over Calendar, documents and Drive first"],
      ["R2", "Claim extraction quality below the QUAL-05 target on a 4B model", "M", "H", "Prompt and schema tuning, 9B comparison, user confirmation for low-confidence claims, span verification"],
      ["R3", "Multi-source brief latency above the PERF-04 target on an 8 GB GPU", "M", "M", "Slot-based packaging, pre-generation before the meeting, caching, smaller context"],
      ["R4", "Google External Testing refresh tokens expire after 7 days", "H", "M", "Expiry warning and reauthorisation flow; app verification route decided before the pilot"],
      ["R5", "Prompt injection through documents, email and web pages", "M", "H", "Content-as-data prompting, grounding, tool allow-lists, confirmations, injection suite"],
      ["R6", "Two-person team: single points of failure", "M", "M", "Clear ownership, decision records, CI gates, shared reviews"],
      ["R7", "Evaluation bias if the locked TEST set leaks", "M", "M", "Custodian, encryption, hashes, no TEST use before the freeze"],
      ["R8", "Ethics determination delays the pilot", "M", "M", "Apply early; the synthetic final evaluation stands on its own"],
      ["R9", "Extension and core contracts drift apart", "M", "M", "Versioned contract, mock backend, contract tests, alignment before MVP 4"],
    ], [0.5, 3.2, 0.4, 0.4, 4.1]),
  ];
}

function decisions() {
  return [
    H1("14. Design Decisions and Open Issues"),
    H2("14.1 Architecture Decision Records"),
    ...M.ADR(),
    H2("14.2 Open Issues"),
    P("Items not yet decided. The design keeps each one configurable or behind an interface, so closing it does not change the architecture."),
    CAP("Open issues"),
    ...T(["ID", "Issue", "Owner", "Target"], [
      ["OI-01", "Pilot hosting and GPU host; final latency recalibration on that hardware (PERF-13)", "Zarsham Waleed", "Before MVP 4 (W18)"],
      ["OI-02", "Final champion and fallback models; embedder comparison (qwen3-embedding vs bge-m3)", "Muhammad Rayyan Faisal", "Before MVP 2 (W8)"],
      ["OI-03", "Applicable ethics determination for the pilot with real data", "Team with advisor", "Before MVP 5 (W22)"],
      ["OI-04", "Number of synthetic worlds and cases within the SRS range", "Muhammad Rayyan Faisal", "Before Configuration Freeze"],
      ["OI-05", "Retention durations (provisional values in SRS Section 6.6)", "Zarsham Waleed", "Before the pilot"],
      ["OI-06", "Alignment of the browser-extension contract with the core design", "Zarsham Waleed", "Before MVP 4 (W18)"],
      ["OI-07", "File format accepted for uploaded emails when Gmail is not connected", "Zarsham Waleed", "Before MVP 2 (W8)"],
      ["OI-08", "Digest channel for notifications beyond the in-app feed", "Muhammad Rayyan Faisal", "Before MVP 3 (W13)"],
      ["OI-09", "Who holds the locked TEST custodian role", "Team with advisor", "Before Dataset Readiness"],
      ["OI-10", "Google app publishing route for the pilot (testing mode or verification)", "Zarsham Waleed", "Before MVP 4 (W18)"],
    ], [0.7, 4.5, 1.9, 1.5]),
  ];
}

function templateRationale() {
  return [
    H1("Appendix E. About this Template"),
    P("This SDS uses the team's own structure. A generic online SDS template was used as a starting reference; the table lists the gaps found in it and how this document closes them. The structure follows IEEE 1016 design viewpoints and C4-style architecture views."),
    ...T(["Gap in the reference template", "How this SDS addresses it", "Section"], [
      ["Requirements appear only at the end", "SRS baseline, increments and architecturally significant requirements up front", "2"],
      ["No record of changes from the proposal", "Changes-from-proposal table with reasons", "2.5"],
      ["No section for AI / model components", "Model registry, gateway and data-class policy, prompting, grounding, agents, limits, model evaluation", "6"],
      ["Interaction section without state machines or sequences", "Runtime sequences and state machines for facts, connections, deletion and actions", "4, 5"],
      ["No schema evolution or API versioning", "Migrations, incremental tables, versioned API and events", "7.6, 8.4"],
      ["Security without privacy", "Privacy by design: purpose binding, minimisation, data classes, user rights, ethics", "9.4"],
      ["No operations view", "Observability, monitoring, backup and restore", "10.5, 10.6"],
      ["Testing reduced to one paragraph", "Traceability to SRS IDs, test levels, evaluation design with conditions and safety invariants", "12"],
      ["No feasibility, roadmap or ownership", "Feasibility, roadmap with readiness milestones, team ownership", "13"],
      ["Risks without likelihood and impact; open issues without owners", "Scored risk register; open issues with owners and targets", "13.4, 14"],
    ], [2.8, 4.2, 1.5]),
  ];
}

module.exports = { drivers, ai, privacy, ops, evolution, apiver, release, evalDesign, delivery, decisions, templateRationale };
