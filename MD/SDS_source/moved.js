// Shared blocks used by content5.js.
const L = require("./lib");
const { P, H3, T, KV, FIG, CAP } = L;
const comp = (name, rows) => [H3(name), ...KV(rows, [1.3, 4.7])];
const ASSUMP = () => [
    ...T(["ID", "Assumption or constraint", "SRS", "Impact on the design"], [
      ["AC-1", "Development GPU is an 8 GB laptop GPU; a small staging VM is available", "AS-02, AS-03", "4B-class quantised champion; 9B fallback; strict token budgets; pilot host decided later"],
      ["AC-2", "Real personal data never reaches an unapproved model", "SEC-16, AS-11", "Data-class policy in the gateway; hosted APIs only for synthetic data"],
      ["AC-3", "English is the only product and evaluation language", "OTH-09, OTH-10", "No translation layer; Unicode text and language labels kept"],
      ["AC-4", "Google APIs run in External Testing mode", "AS-01, constraint 8", "Refresh tokens expire after 7 days: expiry warning and reauthorisation flow"],
      ["AC-5", "Two-member team; 26-week schedule (W1 to W26)", "AS-07", "Incremental MVPs, capability flags (Neo4j optional), cut order per MVP"],
      ["AC-6", "No commercial availability commitment", "QUAL-01", "95% in declared pilot hours, RPO 24 h, RTO 4 h"],
      ["AC-7", "Evaluation uses synthetic worlds (DEV, VAL, locked TEST) plus RPWC for model selection only", "OTH-14, OTH-24 to OTH-29", "World generator, dataset governance, locked-test custody (Section 12.4)"],
      ["AC-8", "Synchronous database access on Windows development machines", "constraint 2.5", "psycopg in synchronous mode inside the API; workers run in Docker"],
    ], [0.6, 3.2, 1.4, 3.4]),
];
const LLM = () => [
    ...comp("6.2.1 Gateway specification (C35)", [
      ["Purpose", "The only path to any model; enforces the data-class policy, budgets and accounting"],
      ["Inputs", "Task name, messages, response schema, data class (synthetic, real, mixed)"],
      ["Outputs", "Validated structured output; model, prompt version, tokens and latency records"],
      ["Internal logic", "Route by task from the model registry → refuse and audit if the data class is real and the target is not approved for real data → call the adapter (stub, local OpenAI-compatible, hosted with explicit enable, price and spend cap) → validate JSON schema → one repair → record"],
      ["Interfaces", "Python library used by the API and workers; adapters behind one protocol, so a model change is a configuration change"],
      ["Constraints", "Real data never to an unapproved or hosted model (safety invariant = 0); no secrets in prompts"],
      ["Error handling", "Timeout and one retry for recoverable errors; non-retryable errors not retried; circuit breaker with a visible degraded state; fallback order champion → approved fallback (R0/R1 only) → template → abstain"],
      ["SRS", "REQ-4.22-01 to REQ-4.22-07, REQ-4.22-14; SEC-16"],
    ]),
];
const AGENTS = () => [
    ...comp("6.5.1 Agent specification (C19 to C21), MVP 2 to 3", [
      ["Purpose", "Handle steps where the model must choose the next step, wait for approval or resume later"],
      ["Inputs", "Typed state (Pydantic v2) persisted by the PostgreSQL checkpointer; authenticated context injected once and immutable"],
      ["Outputs", "Handoff contracts; plan proposals; action proposals for confirmation; agent_runs and decision traces (ids only)"],
      ["Internal logic", "Orchestrator delegates to the Memory Agent (retrieval rounds) and the Planning Agent (plans). Every tool call passes the policy enforcer; calls outside a role's allow-list fail with ToolNotAllowed; no agent writes canonical data, queries stores directly, calls connectors or sends notifications"],
      ["Interfaces", "The same pipeline nodes as the typed pipelines, wired into a graph only where needed"],
      ["Constraints", "Interactive / background: 12 / 20 steps, 3 / 4 memory delegations, 10 / 16 model calls, 30 / 120 s [Provisional]"],
      ["Error handling", "Limit breach → terminate with a recorded reason and a disclosed partial answer or abstention; pending confirmations expire (30 min interactive, 24 h background)"],
      ["SRS", "REQ-4.22-08 to REQ-4.22-13; BR-03"],
    ]),
    ...FIG("fig15_agents.png", "Agent boundaries and handoffs (added only where a workflow needs them)", 8.0),
];
const FEAS = () => [
    ...T(["Dimension", "Assessment"], [
      ["Technical", "Every mechanism uses established, documented technology (PostgreSQL RLS, transactional outbox, Celery, Chroma, OAuth 2 with PKCE, OpenAI-compatible local inference). The highest technical risks are extraction quality on a 4B model and multi-source latency; both have fallbacks (confirmation of low-confidence claims, template briefs, pre-generation)."],
      ["Hardware", "A 4B quantised model with the embedder fits an 8 GB GPU; the 9B fallback is slower. The pilot GPU host is an open SRS item."],
      ["Cost", "Open-weight local models; hosted APIs only on synthetic data, with a configured price and spend cap; cost recorded per run."],
      ["Schedule", "The increments build on each other: MVP 1 proves the memory core, MVP 2 delivers the primary workflow, MVP 3 the secondary workflow. Neo4j and the extension are behind capability flags, so they can slip without blocking the evaluated workflows; the SRS contingency order (BR-13) governs any cuts."],
      ["Team", "Two members with split ownership (Section 13.3)."],
    ], [1.4, 7]),
];
const ADR = () => [
    CAP("Recorded design decisions"),
    ...T(["ID", "Decision", "Rationale", "SRS link"], [
      ["ADR 001", "One repository and one code base for all increments", "One workspace and one CI; no copying of code between MVPs", "OTH-22, QUAL-07"],
      ["ADR 002", "Database access through least-privilege roles without BYPASSRLS; authentication functions as SECURITY DEFINER", "RLS cannot be bypassed by the application", "SEC-01, SEC-04"],
      ["ADR 003", "Object storage behind an ObjectStore interface; filesystem first, S3-compatible backend before the pilot", "One less service during development", "constraint 2.5 (object storage)"],
      ["ADR 004", "Hosted model APIs allowed on synthetic data only", "Faster dataset work without exposing real data", "SEC-16"],
      ["ADR 005", "Typed pipelines by default; up to three agents, each added only where a workflow needs branching, approvals or resumption", "Determinism, testability, lower cost", "REQ-4.22-08"],
      ["ADR 006", "PostgreSQL canonical; Chroma and Neo4j derived through the outbox; Neo4j optional behind a capability flag", "Integrity, RLS, rebuildability; schedule protection", "OTH-06, REQ-4.8-08, REQ-4.8-09"],
      ["ADR 007", "Tables arrive with the increment that first needs them; every vector stores its embedding model version", "No unused schema; embedder can change without data loss", "OTH-05, REQ-4.3-13"],
      ["ADR 008", "Email/password sign-in in MVP 1; Google Sign-In in MVP 2 as an identity separate from connector authorization", "Fewer external dependencies for the core", "REQ-4.1-15"],
      ["ADR 009", "Proactivity split into need, suggestion, timing and delivery components with separate records", "Each decision can be evaluated separately", "REQ-4.15-17"],
    ], [0.9, 3.6, 2.5, 1.6]),
];
module.exports = { ASSUMP, LLM, AGENTS, FEAS, ADR };
