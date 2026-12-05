// Blocks moved from the v0.9 layout into the v1.0 sections.
const L = require("./lib");
const { P, H3, T, KV, FIG, CAP } = L;
const comp = (name, rows) => [H3(name), ...KV(rows, [1.3, 4.7])];
const ASSUMP = () => [
    ...T(["ID", "Assumption or constraint", "Impact on the design"], [
      ["AC-1", "Single developer-class GPU (RTX 4060, 8 GB VRAM) for inference", "4B-class quantised champion model (Q4_K_M); 9B fallback; strict token budgets"],
      ["AC-2", "Real personal data never leaves the deployment for an unapproved model", "Data-class policy in the gateway; hosted APIs only for synthetic data (ADR 004)"],
      ["AC-3", "English is the evaluated language", "No translation layer; Unicode and language labels kept for later"],
      ["AC-4", "Google APIs in testing mode (unverified app, test users only)", "Refresh tokens can expire after 7 days; reauthorisation flow and expiry check"],
      ["AC-5", "Team of two members, 26-week schedule (W1 to W26)", "Incremental MVPs, capability flags (Neo4j optional), cut order per MVP"],
      ["AC-6", "No commercial SLA", "95% availability in declared pilot hours, RPO 24 h, RTO 4 h"],
      ["AC-7", "Datasets are synthetic worlds (DEV, VAL, locked TEST) plus RPWC", "Generator, governance and locked test custodian (disclosed limitation, Section 12.4)"],
    ], [0.7, 3.8, 4]),
];
const LLM = () => [
    ...comp("6.2.1 Gateway specification (C35) [Built]", [
      ["Purpose", "The only path to any model; enforces the data-class policy"],
      ["Inputs", "Task name, messages, response schema, data class (synthetic, real, mixed)"],
      ["Outputs", "Validated structured output, usage and latency records"],
      ["Internal logic", "Route by task from config/models/registry.yaml → refuse if data class is real and the target is not approved local → call adapter (stub, Ollama, hosted) → validate JSON schema → one repair → log"],
      ["Interfaces", "Python library used by api and worker; adapters behind a protocol"],
      ["Constraints", "Real data never to an unapproved or hosted model (safety invariant = 0)"],
      ["Error handling", "Timeout and retry once; then fallback order: champion → approved fallback (R0/R1 only) → template → abstain"],
    ]),
];
const AGENTS = () => [
    ...comp("6.5.1 Agent specification (C19 to C21) [Planned MVP 2 to 3]", [
      ["Purpose", "Handle steps where the model must choose the next step, wait for approval or resume later"],
      ["Inputs", "Typed state (Pydantic v2) persisted by PostgresSaver"],
      ["Outputs", "Handoff contracts; plan proposals; action proposals for confirmation"],
      ["Internal logic", "Orchestrator delegates to Memory Agent (retrieval rounds) and Planning Agent (plans). Tool allow-lists per agent; prohibited behaviour enforced in code"],
      ["Interfaces", "Same pipeline nodes as MVP 1, wired into a graph only when needed"],
      ["Constraints", "Interactive: 12 steps, 3 memory delegations, 10 LLM calls, 30 s; background: 20 steps, 16 calls, 120 s [Provisional]"],
      ["Error handling", "Limit breach → partial answer with disclosure or abstain; pending confirmations expire after 30 min (interactive)"],
    ]),
    ...FIG("fig15_agents.png", "Agent boundaries and handoffs (planned, added only where needed)", 8.0),
];
const FEAS = () => [
    ...T(["Dimension", "Assessment"], [
      ["Technical", "The riskiest parts (RLS isolation, outbox consistency, verified deletion, grounded answers on a 4B local model, real Google OAuth) are already built and measured. Remaining risk is extraction quality and multi-source latency."],
      ["Hardware", "Qwen3.5-4B Q4_K_M with the embedder fits an RTX 4060 8 GB; 9B fallback is slower. The pilot GPU host is chosen in MVP 4."],
      ["Cost", "Open-weight local models; hosted APIs only on synthetic data; cost tracked per run (E28)."],
      ["Schedule", "Phase 0 and MVP 1 complete. MVP 2 must be complete for mid-defense (Gate 4); its cut order (risk R1) protects the primary workflow. Neo4j and the extension are behind flags so they can slip without blocking the evaluated workflows."],
      ["Team", "Two members with split ownership (Section 14.3)."],
    ], [1.4, 7]),
];
const ADR = () => [
    CAP("Recorded decisions"),
    ...T(["ID", "Decision", "Rationale", "Status"], [
      ["ADR 001", "All MVP code lives under mvp1/ as one code base (A26 extends it to later MVPs)", "One workspace, one CI; avoids copying code per MVP", "Accepted"],
      ["ADR 002", "Database access through roles app_rw, eval_ro, outbox_relay; SECURITY DEFINER auth functions; SameSite=Strict cookies", "RLS cannot be bypassed by the app; least privilege", "Accepted"],
      ["ADR 003", "Object storage behind an ObjectStore interface, filesystem volume in MVP 1 (MinIO dropped, A12)", "Fewer services; S3 adapter can be added later", "Accepted"],
      ["ADR 004 (D-04)", "Hosted model APIs allowed on synthetic data only", "Speeds dataset work without risking real data", "Accepted 3 Dec 2026"],
      ["ADR 005 (D-07)", "Up to three agents, each added only where a workflow needs branching, approvals or resume; MVP 1 is a typed pipeline", "Determinism, testability, lower cost", "Accepted 4 Dec 2026"],
      ["A1", "Incremental schema rollout matrix (tables arrive with the MVP that needs them)", "Avoids unused tables and migrations", "Accepted (Gate 1)"],
      ["A2", "Every vector stores embedding_model_version; re-embed job switches models", "Embedder choice can change without data loss", "Accepted"],
      ["A6", "Email/password auth in MVP 1", "Fewer external dependencies for the core", "Accepted; Google Sign-In added in MVP 2"],
      ["D-01", "PostgreSQL canonical; Chroma and Neo4j derived", "Integrity, RLS, rebuildability", "Spec-level"],
      ["E-03", "MVP 1 wireframes accepted", "UI baseline", "Accepted 3 Dec 2026"],
      ["D-10 to D-16", "MVP 2 decisions: Gmail scope (D-10), Drive scope drive.file + Picker (D-11), .eml fallback (D-12), staging VM and push channels (D-13), brief generation model (D-14), early extension work (D-15), identity policy v1 (D-16)", "See REF-4", "D-11, D-12, D-16 proposed; others open (OI-13)"],
    ], [1.1, 3.5, 2.6, 1.4]),
];
module.exports = { ASSUMP, LLM, AGENTS, FEAS, ADR };
