// New sections added by our own SDS template (v1.0), plus blocks moved from v0.9.
const L = require("./lib");
const { P, H1, H2, H3, B, Note, T, KV, FIG, CAP } = L;
const M = require("./moved");

function drivers() {
  return [
    H1("2. Requirements Baseline and Design Drivers"),
    P("A design can only be judged against what it must achieve. This section states where the requirements come from, which of them shape the architecture most, and what changed since the proposal."),
    H2("2.1 Requirement Sources"),
    ...T(["Source", "Role in this SDS", "Status"], [
      ["Project Specification v1.0 (REF-1)", "Final scope, workflows, quality targets, evaluation design, gates", "Approved"],
      ["Software Requirements Specification", "Will hold the baselined FR/NFR IDs used in Section 12", "Being written by the team; IDs in this SDS are provisional until it is issued"],
      ["Implementation Plan (REF-2)", "Components C01 to C36, data model, API, events, backlog", "Implementation authority"],
      ["Pre-defense proposal (REF-8)", "Original objectives and schedule", "Superseded where REF-1 differs (Section 2.5)"],
    ], [2.6, 4, 2]),
    H2("2.2 Capabilities by Delivery Increment"),
    ...T(["Increment", "Capabilities", "Requirement IDs"], [
      ["MVP 1 (W3-7)", "Accounts, consent, sources and permissions; upload and parsing; evidence-backed memory with versions; correction and verified deletion; Calendar read; grounded chat; suggestion v0; demo and evaluation", "FR-01 to FR-16, FR-31"],
      ["MVP 2 (W8-12)", "Drive and Gmail; Google Sign-In; identity resolution; conflicts; graph projection and hybrid retrieval; Why / Why-not; meeting / project preparation brief; security hardening", "FR-01 (Google Sign-In), FR-17 to FR-23"],
      ["MVP 3 (W13-17)", "Goals and plans; behaviour observations; need detection, timing and notifications; GitHub; OCR; export", "FR-24 to FR-26, FR-28, FR-29"],
      ["MVP 4 (W18-21)", "Safe actions with confirmation and undo; browser-extension integration", "FR-27, FR-30"],
      ["MVP 5 (W22-26)", "Configuration freeze, pilot, final evaluation", "NFR-05, NFR-10"],
    ], [1.3, 5.2, 2]),
    H2("2.3 Architecturally Significant Requirements"),
    P("These requirements drive the main structure of the design; each row names the architectural response."),
    CAP("Design drivers"),
    ...T(["Driver", "Requirement", "Architectural response"], [
      ["Isolation", "Zero cross-user leakage (NFR-01)", "PostgreSQL RLS on every user table, roles without BYPASSRLS, per-user vector collections, revalidation against canonical data"],
      ["Grounding", "Every shown claim supported, else abstain (NFR-02)", "Evidence package, sufficiency step, per-sentence grounding check, abstention with missing slots"],
      ["Temporal truth", "Current vs historical state, supersession (FR-07)", "Append-only fact versions, four memory dimensions, conflict hierarchy"],
      ["Verified deletion", "Zero residue in any store (NFR-12)", "Canonical-first deletion, per-store tasks, tombstones, verification"],
      ["Consistency", "Derived stores never disagree with canonical state for long", "Transactional outbox, idempotent consumers, reconciler"],
      ["Data-class policy", "Real data never reaches an unapproved model (NFR-08)", "Single LLM gateway with data-class check; hosted APIs on synthetic data only"],
      ["Local hardware", "Runs on an 8 GB GPU laptop", "4B quantised champion, bounded pipeline, small prompts, worker-side extraction"],
      ["Measurability", "Every claim tied to an evaluation ID and condition", "Evaluation harness, conditions A to D, versioned datasets and configuration"],
    ], [1.4, 2.8, 4.3]),
    H2("2.4 Assumptions and Constraints"),
    ...M.ASSUMP(),
    H2("2.5 Changes from the Proposal"),
    P("The proposal (REF-8) was written before the specification and the implementation work. Each change below is deliberate and recorded."),
    CAP("Changes from the proposal"),
    ...T(["Item", "Proposal", "Current design", "Reason / record"], [
      ["Language model", "8-12B open-weight model", "Qwen3.5-4B Q4_K_M champion, Qwen3.5-9B fallback", "Fits the 8 GB GPU with measured quality (F8); decision 5 Dec 2026"],
      ["External APIs", "No paid API", "Hosted APIs allowed on synthetic data only", "Faster dataset work without real data exposure (ADR 004)"],
      ["Object storage", "MinIO", "Filesystem volume behind an ObjectStore interface; S3-compatible adapter later if needed", "One less service (ADR 003)"],
      ["Reasoning core", "Multi-agent design (plan: fixed three agents)", "Typed deterministic pipeline; up to three agents only where needed", "Testability and reproducibility (ADR 005)"],
      ["Graph database", "Neo4j as a core store", "Optional, capability-flag triggered, PostgreSQL fallback", "Matches the specification; protects schedule"],
      ["Sign-in", "Not specified", "Email/password in MVP 1; Google Sign-In in MVP 2", "Decision 5 Dec 2026"],
      ["Language scope", "English only", "English only (exploratory Roman Urdu subset in the specification dropped)", "Decision 5 Dec 2026"],
      ["Schedule", "26 weeks, MVP 1 to MVP 5", "Unchanged; mid-defense at Gate 4 after MVP 2", "Decision 5 Dec 2026"],
    ], [1.4, 1.8, 2.8, 2.5]),
  ];
}

function ai() {
  return [
    H1("6. AI and Model Design"),
    P("The model is a component with its own contracts, failure modes and evaluation. This section collects every design decision about models so they can be reviewed in one place."),
    H2("6.1 Model Registry and Selection"),
    CAP("Model registry (config/models/registry.yaml)"),
    ...T(["Role", "Model", "Runtime", "Status"], [
      ["Generation and extraction (champion)", "Qwen3.5-4B, Q4_K_M", "Ollama on the local GPU", "Selected (F8); licence review and exact revision to record at sign-off"],
      ["Fallback", "Qwen3.5-9B", "Ollama", "Approved for R0/R1 outputs only; brief-generation comparison D-14 in MVP 2"],
      ["Embeddings", "qwen3-embedding:0.6b", "Ollama", "Current; bge-m3 comparison decides at MVP 2 start; re-embed job if changed"],
      ["Tests", "Stub adapter", "In process", "Deterministic outputs for unit and integration tests"],
      ["Synthetic data generation", "Hosted APIs", "HTTPS", "Synthetic data only (ADR 004)"],
    ], [2.2, 1.8, 1.6, 3]),
    P("Selection method: scorecards on the RPWC extraction gold set and Autonoetic DEV worlds (extraction F1, date F1, schema validity, grounding, latency, VRAM), a hardware profile on the target laptop, and a model data-policy record. Results: eval/reports/model-selection-v1.md."),
    H2("6.2 LLM Gateway"),
    ...M.LLM(),
    H2("6.3 Prompting and Structured Output"),
    B("Prompts are versioned files (mvp1/prompts); the prompt version, model and configuration hash are stored with every run."),
    B("Every model task has a Pydantic schema; output is validated, repaired once, then rejected with a reason."),
    B("Extraction proposals must quote a span that exists in the chunk; unverifiable quotes are dropped, never stored."),
    B("Retrieved text is wrapped as quoted evidence; instructions inside documents or emails are treated as data."),
    B("Low temperature for extraction and answers; generation length capped per task."),
    H2("6.4 Grounded Answer Design"),
    B("**Sufficiency** (CRAG-inspired): rules plus a judge decide whether the evidence package covers the question's slots: sufficient, partial or insufficient."),
    B("**Generation** uses only packaged evidence, each sentence tagged with the evidence it uses."),
    B("**Grounding check** verifies each sentence against its cited evidence; on failure the answer is regenerated once, then the unsupported sentence is removed or the system abstains."),
    B("**Abstention** returns a reason code and the missing slots, so the user knows what to connect or upload."),
    B("**Explanations** (MVP 2): Why shows the evidence and rules behind an output; Why-not shows which gate, permission or missing evidence blocked it."),
    H2("6.5 Agent Policy (ADR 005)"),
    P("Rule: known steps are a pipeline, even with model calls; when the model chooses the next step, it is an agent. Up to three agents (Orchestrator, Memory, Planning) are added only when a workflow needs stateful branching, approvals or resume."),
    ...M.AGENTS(),
    H2("6.6 Limits and Fallback"),
    CAP("Run limits (provisional)"),
    ...T(["Limit", "Interactive", "Background", "On breach"], [
      ["Orchestrator steps", "12", "20", "Partial answer with disclosure, or abstain"],
      ["Memory delegations / retrieval rounds", "3 / 2", "4 / 2", "Abstain with missing slots / package as partial"],
      ["LLM calls per run", "10", "16", "Template output where one exists"],
      ["Retry / structured-output repair", "1 / 1", "1 / 1", "Visible model_failure error"],
      ["Wall clock", "30 s", "120 s", "Cancel in-flight tool; terminated: timeout"],
      ["Pending confirmation lifetime", "30 min", "24 h", "Expire; re-propose required"],
    ], [2.6, 1.2, 1.2, 3.5]),
    P("Fallback order: champion model → approved fallback (R0/R1 outputs only, never time-sensitive extraction or action payloads) → template response → abstain."),
    H2("6.7 Model Evaluation and Change Control"),
    P("Model quality is measured by E02 (extraction), E03 (schema validity), E06 (retrieval), E07 (contextual correctness) and E08 (grounding), with human double-scoring on a sample of judge decisions. Any change of model, prompt or threshold creates a new configuration version and re-runs the DEV suite; all of them are frozen at Gate 6 before the final evaluation."),
  ];
}

function privacy() {
  return [
    H2("9.4 Privacy by Design"),
    B("**Purpose binding:** every read names a purpose (chat, suggestions, briefs, evaluation); sources and consents are checked per purpose."),
    B("**Minimisation:** connectors read only what the user selects (chosen calendars, drive.file items, allowed Gmail labels); behaviour observations store features, not raw activity."),
    B("**Data classes:** every record is synthetic or real; real data is never sent to a hosted or unapproved model."),
    B("**Sensitivity:** normal, personal, sensitive, restricted; each purpose has a maximum sensitivity."),
    B("**User rights:** inspect, correct, delete, disconnect with keep / exclude / delete, export (MVP 3)."),
    B("**Retention:** rules in Section 7.3; durations are versioned configuration frozen before the pilot."),
    B("**Pilot governance:** a NUST/SEECS ethics determination is obtained before the pilot; no real-user data is collected until then. Developers have no routine access to pilot data."),
  ];
}

function ops() {
  return [
    H2("10.5 Observability and Monitoring"),
    B("Structured JSON logs with request_id, run_id and a user hash; no raw personal content in logs."),
    B("Health endpoint per service; Compose health checks and restart policies."),
    B("Metrics recorded per run: latency by stage, tokens, model, grounding result, abstentions, suppressed suggestions with reasons, sync failures, dead letters."),
    B("Operator-visible failure states: connector reauth_required, ingestion failures, deletion requests not yet verified."),
    H2("10.6 Backup and Restore"),
    B("PostgreSQL: encrypted daily backup and weekly full; 7 daily and 4 weekly generations; backup before any material migration."),
    B("Object store: protected copies consistent with deletion policy; derived stores are rebuilt, not backed up."),
    B("Restore drill before the pilot and monthly during it; target RPO 24 h, RTO 4 h."),
  ];
}

function evolution() {
  return [
    H2("7.6 Schema Evolution"),
    B("Alembic migrations, one per change, reviewed with the code (0001 to 0017 at mvp1-rc1)."),
    B("Tables arrive with the MVP that needs them (incremental rollout matrix, decision A1)."),
    B("Expand, migrate, contract: new columns are added nullable, back-filled by a job, then constrained."),
    B("Projections are rebuilt from canonical data after a breaking change; embeddings carry their model version."),
  ];
}

function apiver() {
  return [
    H2("8.4 Versioning and Compatibility"),
    B("Web API is versioned in the path (/api/v1); breaking changes need /api/v2. Additive fields are allowed within v1."),
    B("The TypeScript client is generated from the OpenAPI document; CI fails when they drift."),
    B("Event envelopes carry a schema version; consumers reject unknown major versions."),
    B("The extension negotiates a compatible contract version on registration (MVP 4)."),
  ];
}

function release() {
  return [
    H2("11.5 Configuration and Release Management"),
    B("Configuration (models, prompts, thresholds, budgets, retention) is versioned in config_versions; every evaluation run records the versions it used."),
    B("Datasets are versioned (dataset_versions) with split manifests; the locked TEST split is not used during development."),
    B("Releases are git tags per increment (e.g. mvp1-rc1); each tag has an evidence file for its gate."),
    B("Gate 6 freeze: code, images, models, prompts, schemas and thresholds are hashed into a signed freeze manifest."),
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
    B("Datasets: synthetic worlds split into DEV, VAL and a locked TEST set; RPWC for model selection. English only."),
    B("Metrics: E01 to E31 (Section 12.1); the primary measure is E07 contextual correctness; workflow measures are E21 (meeting preparation) and E22 (planning)."),
    B("Safety invariants: cross-user leakage, unauthorised source use, unconfirmed writes, deletion residue and real data to an unapproved model must each be 0 on every run."),
    B("Limitation disclosed: the locked TEST custodian is a team member who also implements the system. Mitigations: TEST hashes recorded in dataset_versions, TEST never used before the Gate 6 freeze, and the limitation is reported in the final evaluation."),
  ];
}

function delivery() {
  return [
    H1("14. Delivery Plan, Feasibility and Risks"),
    H2("14.1 Feasibility"),
    ...M.FEAS(),
    H2("14.2 Roadmap"),
    ...FIG("fig14_roadmap.png", "Delivery roadmap: phase 0 to final evaluation (proposal week numbers)"),
    CAP("Increments, weeks and gates"),
    ...T(["Increment", "Weeks", "Outcome", "Specification gate", "Status"], [
      ["Phase 0 (F1 to F10)", "W1-2", "Dataset, model and foundation readiness", "Gates 1-2", "Done (F8 sign-off open)"],
      ["MVP 1", "W3-7", "Grounded Personal Memory", "Gate 3", "mvp1-rc1, signed with recorded deviation"],
      ["MVP 2", "W8-12", "Personal World Model and primary workflow", "Gate 4 (mid-defense)", "Next; must be complete for mid-defense"],
      ["MVP 3", "W13-17", "Goals, behaviour and proactivity", "Internal milestone", "Planned"],
      ["MVP 4", "W18-21", "Safe actions and browser-extension integration", "Gate 5 (pilot readiness)", "Planned"],
      ["MVP 5", "W22-26", "Configuration freeze, pilot, final evaluation", "Gates 6-8", "Planned"],
    ], [1.4, 0.8, 2.8, 1.8, 1.8]),
    H2("14.3 Team and Ownership"),
    ...T(["Member", "Areas", "Lanes"], [
      ["Zarsham Waleed (466539)", "Data, datasets, memory, integrations and connectors, platform, browser extension", "P (platform), D (dataset), X (extension)"],
      ["Muhammad Rayyan Faisal (475207)", "Reasoning, models and evaluation, retrieval and answers, planning, proactivity, UX", "M (models), E/I (experience and intelligence)"],
    ], [2.3, 4.2, 2]),
    H2("14.4 Risks"),
    CAP("Risk register (L = likelihood, I = impact; H/M/L)"),
    ...T(["ID", "Risk", "L", "I", "Mitigation and contingency"], [
      ["R1", "MVP 2 scope (Drive, Gmail, Google Sign-In, identity, conflicts, brief, hardening) does not fit W8-12 before mid-defense", "H", "H", "Cut order from the MVP 2 plan: Neo4j behind a flag, Gmail via .eml fallback, Why-not after Why; brief over Calendar + documents + Drive first"],
      ["R2", "Claim extraction quality below target (0.586 vs 0.75)", "M", "H", "Prompt and schema tuning, email-aware prompts, 9B comparison, user confirmation for low confidence; re-measured on corrected DS2 gold"],
      ["R3", "Multi-source brief latency above 30 s on the 8 GB GPU", "M", "M", "Slot-based packaging, pre-generation at T-2 h, caching, smaller context"],
      ["R4", "Google testing-mode tokens expire after 7 days", "H", "M", "Reauthorise flow, expiry check, app verification before pilot"],
      ["R5", "Prompt injection through documents and email", "M", "H", "Content-as-data prompting, grounding, tool allow-lists, confirmations"],
      ["R6", "Two-person team: single points of failure", "M", "M", "Clear lane ownership, ADRs, CI gates, evidence file per epic"],
      ["R7", "Evaluation bias from team-held locked TEST set", "M", "M", "Hashes, no TEST use before freeze, disclosure (Section 12.4)"],
      ["R8", "Ethics approval delays the pilot", "M", "M", "Apply during MVP 3; synthetic final evaluation stands on its own"],
    ], [0.5, 3.2, 0.4, 0.4, 4]),
  ];
}

function decisions() {
  return [
    H1("15. Design Decisions and Open Issues"),
    H2("15.1 Architecture Decision Records"),
    ...M.ADR(),
    H2("15.2 Review Decisions (5 December 2026)"),
    P("The v0.9 review raised 20 open issues. The team decided 16 of them; the full log is MD/SDS_source/decision-log.md."),
    CAP("Decisions taken in the v0.9 review"),
    ...T(["ID", "Issue", "Decision"], [
      ["OI-02", "Team size", "Two members; lanes split as in Section 14.3"],
      ["OI-03", "Mid-defense claim", "Keep Gate 4: MVP 2 complete by mid-defense"],
      ["OI-04", "Dates", "Proposal week numbers W1 to W26"],
      ["OI-05", "Model, language, APIs", "Qwen3.5-4B / 9B; English only; hosted APIs synthetic-only"],
      ["OI-06", "Object storage", "Filesystem now; S3-compatible adapter if the pilot host needs it"],
      ["OI-07", "Embedder", "qwen3-embedding:0.6b; bge-m3 comparison at MVP 2 start"],
      ["OI-08", "Sign-in", "Google Sign-In added in MVP 2"],
      ["OI-09", "MVP 1 sign-off", "Signed with recorded deviation: claim F1 0.586 and DEV-01 c022, fixed in MVP 2"],
      ["OI-10", "Hosting", "Laptop GPU for dev and demo, small staging VM; pilot host chosen in MVP 4"],
      ["OI-11", "Retention durations", "Stay provisional; frozen before the pilot"],
      ["OI-12", "Extension vs core spec conflicts", "Resolved before MVP 4"],
      ["OI-14", "Code under mvp1/", "Kept; mvp1/ is the single code base for all increments (ADR 001)"],
      ["OI-15", "Locked TEST custodian", "Kept; disclosed as a limitation (Section 12.4)"],
      ["OI-16", "Ethics", "Apply for a NUST/SEECS determination before the pilot"],
      ["OI-17", "Neo4j", "Optional, flag-triggered, PostgreSQL fallback"],
      ["OI-18", "Document ID", "AUT-SDS-001; advisor and co-advisor approve; Internal"],
      ["OI-19", "Security gaps", "Rate limiting, Origin/CSRF check, dependency scan built in MVP 2"],
    ], [0.8, 2.4, 5.3]),
    H2("15.3 Remaining Open Issues"),
    CAP("Open issues"),
    ...T(["ID", "Issue", "Owner", "Target", "Status"], [
      ["OI-01", "Requirement IDs are provisional until the team's SRS is issued; Section 12 is then re-mapped", "Team", "Before mid-defense", "In progress"],
      ["OI-07", "Embedder comparison (qwen3-embedding vs bge-m3)", "Rayyan", "MVP 2 start (W8)", "Scheduled"],
      ["OI-11", "Retention durations", "Zarsham", "Before pilot (MVP 4)", "Open"],
      ["OI-12", "Eight browser-extension vs core spec conflicts", "Zarsham", "Before MVP 4", "Open"],
      ["OI-13", "Refresh mvp2/README (stale on D-07 and Gate 1) and decide D-10 to D-16", "Team", "MVP 2 start (W8)", "Open"],
      ["OI-16", "Ethics application", "Team / advisor", "MVP 3", "Open"],
      ["OI-20", "Google Calendar 7-day refresh-token expiry check (after 6 Dec 2026 19:13 UTC)", "Zarsham", "7 Dec 2026", "Scheduled"],
    ], [0.6, 4.4, 1.2, 1.4, 1]),
  ];
}

function templateRationale() {
  return [
    H1("Appendix E. About this Template"),
    P("This SDS uses the team's own structure. A generic online SDS template was used as a starting reference; the table lists the gaps found in it and how this document closes them. The structure follows IEEE 1016 design viewpoints and C4-style architecture views."),
    ...T(["Gap in the reference template", "How this SDS addresses it", "Section"], [
      ["No way to tell built from planned design", "Status tags on every component, table and figure; dashed planned elements in diagrams", "Document Control"],
      ["Requirements appear only at the end", "Requirements baseline and architecturally significant requirements up front", "2"],
      ["No record of changes from the proposal", "Changes-from-proposal table with reasons", "2.5"],
      ["No section for AI / model components", "Model registry, gateway and data-class policy, prompting, grounding, agents, limits, model evaluation", "6"],
      ["Interaction section without state machines or sequences", "Runtime sequences and state machines for facts, connections, deletion and actions", "4.3, 5"],
      ["No schema evolution or API versioning", "Migrations, rollout matrix, versioned API and events", "7.6, 8.4"],
      ["Security without privacy", "Privacy by design: purpose binding, minimisation, data classes, user rights, ethics", "9.4"],
      ["No operations view", "Observability, monitoring, backup and restore", "10.5, 10.6"],
      ["Testing reduced to one paragraph", "Traceability, test levels, evaluation design with conditions and safety invariants", "12"],
      ["No implementation status or evidence", "MVS status, measured results, code structure", "13"],
      ["No feasibility, roadmap or ownership", "Feasibility, roadmap with gates, team ownership", "14"],
      ["Risks without likelihood and impact; open issues without decisions", "Scored risk register; review decision log; remaining open issues with owners", "14.4, 15"],
    ], [2.8, 4.2, 1.5]),
  ];
}

module.exports = { drivers, ai, privacy, ops, evolution, apiver, release, evalDesign, delivery, decisions, templateRationale };
