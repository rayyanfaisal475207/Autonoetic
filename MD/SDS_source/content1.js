// Front matter and sections 1, 3 and 4.
const L = require("./lib");
const { D, C, P, H1, H1n, H2, H3, B, Note, T, KV, FIG, CAP, BR } = L;
const { Paragraph, TextRun, AlignmentType, TableOfContents } = D;

function cover() {
  return [
    new Paragraph({ spacing: { before: 1800, after: 120 }, children: [new TextRun({ text: "SOFTWARE DESIGN SPECIFICATION", bold: true, size: 22, color: C.accent })] }),
    new Paragraph({ spacing: { after: 120 }, children: [new TextRun({ text: "Autonoetic", bold: true, size: 64, color: C.navy })] }),
    new Paragraph({ spacing: { after: 480 }, children: [new TextRun({ text: "An evidence-backed Personal World Model for contextual preparation and proactive assistance", size: 26, color: C.text })] }),
    ...KV([
      ["Project name", "AUTONOETIC: A Cognitive World Model for Human Assistance"],
      ["Document ID", "AUT-SDS-001"],
      ["Version", "1.0"],
      ["Classification", "Internal (project team, advisors, evaluation committee)"],
      ["Status", "Design baseline for MVP 1 to MVP 5"],
      ["Prepared by", "Zarsham Waleed (466539), Muhammad Rayyan Faisal (475207)"],
      ["Advisor / Co-advisor", "Dr Seemab Latif / Dr Naima Iltaf"],
      ["Organization", "School of Electrical Engineering and Computer Science (SEECS), NUST, Islamabad"],
      ["Date", "5 October 2026"],
      ["Requirements baseline", "Software Requirements Specification v1.1 (29 September 2026)"],
    ], [1, 3]),
  ];
}

function control() {
  return [
    H1("Document Control"),
    H2("Revision History"),
    ...T(["Version", "Date", "Author", "Description of change"], [
      ["0.1", "20 Sep 2026", "Zarsham Waleed, Muhammad Rayyan Faisal", "Document structure; introduction; requirements baseline from SRS v1.0 and the architecturally significant requirements"],
      ["0.2", "23 Sep 2026", "Zarsham Waleed, Muhammad Rayyan Faisal", "Architecture overview and views: system context, design goals, containers, component catalogue, write and read paths, technology stack"],
      ["0.3", "26 Sep 2026", "Zarsham Waleed, Muhammad Rayyan Faisal", "Detailed design of the core components (API and auth, ingestion, extraction and memory, projection, retrieval and answers, Calendar, deletion); AI and model design; data model and dictionary"],
      ["0.4", "28 Sep 2026", "Zarsham Waleed, Muhammad Rayyan Faisal", "Interface design; security and privacy design with threat model; quality attributes, operations and deployment"],
      ["0.5", "30 Sep 2026", "Zarsham Waleed, Muhammad Rayyan Faisal", "Browser extension ingest design after SRS v1.1; design of the later-increment components (identity and graph, Drive and Gmail, goals and planning, behaviour observation, notifications, safe actions, export)"],
      ["0.6", "2 Oct 2026", "Zarsham Waleed, Muhammad Rayyan Faisal", "Verification and traceability to the SRS requirement IDs; test levels and evaluation design"],
      ["1.0", "5 Oct 2026", "Zarsham Waleed, Muhammad Rayyan Faisal", "Design baseline: delivery plan and risks, design decisions and open issues; consistency review against the SRS"],
    ], [0.8, 1.2, 2.2, 4.4]),
    H2("Review and Approval"),
    ...T(["Role", "Name", "Signature", "Date"], [
      ["Author", "Muhammad Rayyan Faisal", "", ""],
      ["Author", "Zarsham Waleed", "", ""],
      ["Advisor (reviewer)", "Dr Seemab Latif", "", ""],
      ["Co-advisor (reviewer)", "Dr Naima Iltaf", "", ""],
    ], [2, 2.5, 2, 1.5]),
    H2("Reference Documents"),
    ...T(["ID", "Document", "Use in this SDS"], [
      ["REF-1", "Autonoetic Software Requirements Specification v1.1 (29 September 2026)", "Requirements this design realises; all requirement IDs (REQ, PERF, SAFE, SEC, QUAL, BR, OTH) come from it"],
      ["REF-2", "Autonoetic pre-defense proposal", "Original objectives and schedule (Section 2.5)"],
      ["REF-3", "IEEE Std 1016-2009, Software Design Descriptions", "Design viewpoints used to structure this document"],
      ["REF-4", "RFC 9457, Problem Details for HTTP APIs; RFC 6749 and RFC 7636 (OAuth 2.0, PKCE)", "Error format; connector and extension authorization"],
      ["REF-5", "OWASP Application Security Verification Standard 4.0", "Security control checklist (Section 9)"],
      ["REF-6", "WCAG 2.2 (W3C Recommendation)", "Accessibility target (Section 8.1)"],
      ["REF-7", "PostgreSQL 16 documentation (row-level security, SKIP LOCKED, LISTEN/NOTIFY); Google Calendar, Drive, Gmail, Tasks and People API documentation; Chrome Extensions (Manifest V3) documentation", "Platform behaviour the design relies on"],
    ], [0.8, 4.5, 3.5]),
    H2("Conventions Used in this Document"),
    ...T(["Marker", "Meaning"], [
      ["**MVP n**", "The delivery increment that first introduces a component, table, endpoint or behaviour, matching the MVP column of the SRS"],
      ["**[Provisional]**", "A number or choice calibrated on validation data and frozen at the Configuration Freeze (SRS provisional values (P))"],
      ["**[Open]**", "Not yet decided; listed in the open-issues register (Section 14.2)"],
      ["**REQ-4.n-kk, PERF-kk, …**", "Requirement IDs from the SRS (REF-1)"],
    ], [2, 6]),
    P("In diagrams, the dark navy cylinder is the canonical PostgreSQL store; dashed grey boxes are optional components or components introduced in a later increment."),
  ];
}

function toc() {
  return [
    new Paragraph({ pageBreakBefore: true, spacing: { after: 200 }, children: [new TextRun({ text: "Table of Contents", bold: true, size: 34, color: C.navy })] }),
    new TableOfContents("Table of Contents", { hyperlink: true, headingStyleRange: "1-2" }),
    P("(Right-click and choose Update Field in Word if page numbers are missing.)", { run: { italics: true, color: C.grey, size: 17 } }),
  ];
}

function s1() {
  return [
    H1("1. Introduction"),
    H2("1.1 Purpose"),
    P("This Software Design Specification (SDS) describes how Autonoetic is designed: its architecture, components, models, data, interfaces, security and privacy, quality attributes, deployment, and the trace from every SRS requirement to a design element and a verification method. It is the design baseline for all five increments (MVP 1 to MVP 5) and follows the Software Requirements Specification v1.1 (REF-1)."),
    P("It answers three questions for a reviewer: (1) is the architecture coherent and able to carry the full scope of the SRS; (2) how is each requirement realised and how will it be verified; and (3) is the design feasible on the stated hardware, team and timeline."),
    H2("1.2 Scope"),
    P("Autonoetic is a privacy-first personal assistant that keeps an evidence-backed Personal World Model (PWM) of one user's people, projects, documents, meetings, commitments, deadlines and goals. Every remembered claim points to the source text that supports it, has a time of validity, and can be inspected, corrected or deleted by the user."),
    P("**In scope (FYP):**"),
    B("Primary evaluated workflow: contextual meeting and project preparation (a cited brief that states what changed, open commitments, conflicts and missing evidence; SRS 4.12)."),
    B("Secondary evaluated workflow: proactive goals, deadlines and work planning, with budgeted, gated, explainable suggestions (SRS 4.13 to 4.16)."),
    B("Sources: uploaded PDF, DOCX and TXT documents (OCR of printed text in MVP 4), Google Calendar (MVP 1; write actions in MVP 4), Google Drive and Gmail (MVP 2), Google Tasks, Contacts and GitHub (MVP 3), Jira if a workflow needs it (MVP 4), and the Chrome browser extension (integrated in MVP 4)."),
    B("Grounded chat with citations and abstention, a memory view, evidence inspector, correction, deletion with verified cleanup, typed feedback, safe reversible actions, export, and an evaluation harness comparing conditions A, B, B′, C and D."),
    P("**Out of scope** (SRS 6.9 and 2.8): voice and live meeting transcription; general image understanding; Roman Urdu, Urdu script and other languages; autonomous or third-party-facing actions; sending email; a psychological digital twin; commercial-scale operation; and use of real personal data with any hosted model."),
    H2("1.3 Intended Audience"),
    ...T(["Reader", "What they need from this SDS"], [
      ["Evaluation committee, advisors", "Design drivers, architecture, feasibility and traceability (Sections 2 to 4, 12 and 13)"],
      ["Developers on the team", "Component contracts, AI design, data model, APIs, error handling (Sections 5 to 8)"],
      ["Test and evaluation owners", "Requirement-to-design-to-test trace, test levels, evaluation IDs E01 to E31 (Section 12)"],
      ["Pilot ethics and privacy reviewers", "Security, privacy, consent, retention, deletion and data-class policy (Section 9)"],
    ], [2.5, 6]),
    H2("1.4 Definitions, Acronyms and Abbreviations"),
    P("Short list here; the full glossary is Appendix B and the SRS glossary applies throughout."),
    ...T(["Term", "Definition"], [
      ["PWM", "Personal World Model: the user's entities, facts, relationships, commitments and goals, each backed by evidence"],
      ["Canonical store", "PostgreSQL. The only source of truth; every other store is derived and rebuildable"],
      ["Projection", "A derived copy (Chroma vectors, optional Neo4j graph) built from canonical rows via the outbox"],
      ["Outbox", "A table written in the same transaction as a state change; a relay turns rows into queue tasks"],
      ["RLS", "Row-Level Security: PostgreSQL policies that restrict every row to app.user_id"],
      ["Grounded", "Every claim in an answer cites evidence that supports it; otherwise the system abstains"],
      ["Conditions A, B, B′, C, D", "A stateless; B conventional RAG; B′ recency RAG; C reactive PWM; D full PWM with proactivity"],
      ["R0 to R5", "Action risk classes from no external effect (R0) to prohibited (R5)"],
      ["C01 to C38", "Component identifiers used in this SDS (Section 4.3)"],
    ], [2, 6.5]),
    H2("1.5 Document Organisation"),
    P("Section 2 gives the requirements baseline and design drivers; Sections 3 and 4 the architecture; Sections 5 to 9 the detailed design (components, AI and models, data, interfaces, security and privacy); Sections 10 and 11 quality, operations and deployment; Section 12 verification and traceability to the SRS; Section 13 the delivery plan, feasibility and risks; Section 14 design decisions and open issues. Appendix E explains how this document's structure was chosen."),
  ];
}

function s2() {
  return [
    H1("3. Architecture Overview"),
    H2("2.1 System Context"),
    P("Autonoetic sits between one user and that user's own sources. It reads only what the user has connected and permitted for a named purpose, stores canonical state in PostgreSQL, runs inference on real data with local open-weight models through one LLM gateway, and serves a web application and a Chrome extension. Hosted model APIs may process synthetic data only (SEC-16)."),
    ...FIG("fig01_context.png", "System context: the user, sources, local model runtime and the Autonoetic boundary"),
    H2("2.2 Design Goals"),
    ...T(["Goal", "What it means in the design", "SRS requirements"], [
      ["Evidence before answer", "No claim reaches the user unless it cites evidence; insufficient evidence leads to abstention or a question", "REQ-4.9, SAFE-03"],
      ["One source of truth", "PostgreSQL is canonical; vectors and graph are derived through the outbox and can be rebuilt", "OTH-06, REQ-4.8-10"],
      ["Isolation by construction", "RLS on every user table plus per-user vector collections; cross-user leakage is a safety invariant that must equal 0", "SEC-01, SEC-02"],
      ["Time-aware memory", "Facts are versioned with validity, supersession and four independent memory dimensions", "REQ-4.7, OTH-03, OTH-04"],
      ["User control", "Inspect, correct, delete, disconnect, mute, budget; deletion verified across every store", "BR-01, REQ-4.11, REQ-4.21"],
      ["Deterministic first", "Known steps are a typed pipeline; agents only where a workflow needs branching, approvals or resumption", "REQ-4.22-08, BR-03"],
      ["Local and frugal", "Fits an 8 GB laptop GPU; Docker Compose; no hosted model on real data", "AS-02, AS-03, SEC-16"],
      ["Measurable", "Every claim maps to an evaluation ID and a condition comparison", "REQ-4.23, QUAL-04, QUAL-05"],
    ], [1.8, 4.4, 2.3]),
    H2("3.3 Design Approach and Patterns"),
    P("The system is a modular monolith (one FastAPI code base, one worker code base) deployed as several containers, with an event-driven write path and a synchronous, bounded read path. The key design patterns are:"),
    B("**Transactional outbox** for every state change that must reach a projection, queue or audit log, so a crash cannot leave PostgreSQL and the derived stores out of step."),
    B("**Typed pipeline** for the answer and brief paths (plan, retrieve, revalidate, fuse, package, sufficiency, generate, ground, regenerate once). Each node has typed input and output, so it can be wired into an agent graph without a rewrite."),
    B("**Policy enforcement point** in front of every read: `retrieval_eligibility` (SQL) checks owner, claim status, source policy, per-purpose permission, consent, validity and sensitivity."),
    B("**Connector SDK** with one lifecycle (connect, sync, cursor, retry, reauthorise, disconnect) shared by every provider and by the mock providers used in tests."),
    B("**LLM gateway** as the only path to a model: routing by task, data-class policy, structured output with one repair, cost and latency logging."),
    B("**Staged proactivity**: need detection, suggestion generation and ranking, timing, delivery gates and action are separate components with their own records, so each decision can be evaluated separately (REQ-4.15-17)."),
    ...FIG("fig02_layers.png", "Logical layer model: input to interaction, with evaluation and operations alongside", 8.2),
  ];
}

const CAT = [
  ["Web app (C01)", "Screens for chat, memory, documents, sources, briefs, goals, insights, actions, privacy, evaluation", "Next.js, React, TypeScript, shadcn/ui, TanStack Query", "Generated API client", "1"],
  ["API gateway (C02)", "REST /api/v1 and /ext/v1, SSE, cookie sessions, CSRF token, rate limits, idempotency keys, problem+json errors", "FastAPI, Uvicorn, Pydantic v2, Redis", "Auth, policy, PostgreSQL", "1"],
  ["Auth and sessions (C03)", "Email/password (argon2id), sessions, lockout, reauthentication, Google Sign-In (OIDC, MVP 2), roles", "argon2-cffi, SECURITY DEFINER functions", "PostgreSQL", "1"],
  ["Policy and consent (C04, C05)", "Consents, per-purpose source permissions, retrieval eligibility, real-data gate, audit", "SQL functions, RLS", "PostgreSQL", "1"],
  ["Upload and ingestion (C06, C07)", "Upload, content inspection, hashing, object storage, document versions, parse jobs", "python-magic, object store", "Object store, outbox", "1"],
  ["Parsing, OCR and chunking (C08)", "Layout-aware parsing, tables, headings, scan detection, OCR (MVP 4), chunking", "pypdf, pdfplumber, python-docx; OCRmyPDF, Tesseract", "Ingestion", "1 (OCR 4)"],
  ["Extraction (C09, C10)", "Evidence-backed claim, date and commitment extraction with span verification", "LLM gateway, JSON schema", "Parser, gateway", "1"],
  ["World-state service (C11 to C13)", "Facts, fact versions, corrections, supersession, conflicts, confirmations", "SQLAlchemy 2, SQL", "PostgreSQL", "1"],
  ["Identity resolution (C14)", "Mention collection, candidate scoring, merge, review, unmerge, relationships", "Scoring rules, SQL", "World state", "2"],
  ["Projection and reconciliation (C15)", "Outbox relay, embedding and vector projection, graph projection (optional), backfill, drift repair", "Celery, Chroma, Neo4j 5 (flag)", "Outbox", "1 (graph 2)"],
  ["Retrieval (C16)", "Query plan, structured, keyword, semantic and graph retrievers, revalidation, fusion, evidence package", "PostgreSQL FTS, Chroma, Neo4j or recursive CTE", "Policy, projections", "1 (graph 2)"],
  ["Answer and explanation pipeline (C17)", "Sufficiency, generation, grounding check, regeneration, abstention, Why and Why-not", "LLM gateway", "Retrieval", "1"],
  ["Meeting brief (C18)", "MeetingBrief v1 across Calendar, documents, Drive and Gmail", "Typed pipeline", "Retrieval, world state", "2"],
  ["Agents (C19 to C21)", "Orchestrator, Memory Agent, Planning Agent, only where a workflow needs them", "LangGraph, PostgreSQL checkpointer", "Pipeline nodes, policy", "2 to 3"],
  ["Goals and planning (C22)", "Goal lifecycle, milestones, scheduler, PlanProposal v1, checkpoints, drift", "Scheduler + Planning Agent", "World state, calendar", "3"],
  ["Need detector (C23)", "Allow-listed need rules with confidence components", "SQL rules, Celery beat", "World state, calendar", "1 (v0), 3"],
  ["Timing engine (C24)", "Deliver now, schedule, bundle, in-app only or suppress", "Rules", "Profile, calendar", "3"],
  ["Suggestion generator, ranker and delivery policy (C25)", "Typed candidates, intervention score, eight delivery gates", "Rules + LLM gateway for wording", "Retrieval, policy", "1"],
  ["Notification service (C26)", "Insight feed, SSE badge, durable scheduling, receipts, optional digest channel [Open]", "PostgreSQL scheduler, SSE", "Delivery policy", "1 (feed), 3"],
  ["Feedback service (C27)", "Typed, immutable, idempotent feedback events and handlers", "SQL", "World state, retrieval", "1"],
  ["Action executor (C28)", "R0 to R5 classification, preview, payload-hash confirmation, execution, verification, undo", "Connector write adapters", "Policy, connectors", "4"],
  ["Connector SDK (C29)", "Shared lifecycle, cursors, retries, error classes, contract suite, mock providers", "httpx, OAuth 2 + PKCE, AES-256-GCM tokens", "Policy, outbox", "1"],
  ["Google Calendar connector (C30)", "Calendar read, incremental sync, push channels (MVP 2), writes (MVP 4)", "Calendar API v3", "SDK", "1"],
  ["Drive and Gmail connectors (C31)", "Picker-selected Drive files; label-selected Gmail messages; uploaded-email fallback [Open]", "Drive API v3, Gmail API", "SDK, ingestion", "2"],
  ["Additional connectors (C32)", "Google Tasks, Contacts, GitHub App; Jira if needed", "Tasks, People, GitHub REST", "SDK", "3 (Jira 4)"],
  ["Extension ingest API (C33)", "/ext/v1 batches, content submission, rule sync, commands, deletions", "FastAPI, OAuth PKCE device tokens", "Policy, ingestion", "4"],
  ["Deletion orchestrator and retention (C34)", "Deletion requests, per-store tasks, tombstones, verification, retention jobs, restore replay", "Celery", "All stores", "1 (retention 4)"],
  ["LLM gateway and model registry (C35)", "Routing, data-class policy, adapters (stub, local, hosted), repair, budgets, circuit breaker", "httpx, Pydantic", "Model registry", "Pre"],
  ["Evaluation harness and demo mode (C36)", "Conditions A to D, scorers E01 to E31, runs, annotation, freeze, demo worlds", "Python, eval_ro role, DVC", "All", "Pre"],
  ["Behaviour observation (C37)", "Activity events, windowed features, observations with support and decay", "SQL, Celery", "Connectors, world state", "3"],
  ["Export service (C38)", "Tenant-only asynchronous export archive", "Celery, object store", "All stores", "4"],
];

function s3() {
  return [
    H1("4. Architecture Views"),
    H2("3.1 Architectural Style"),
    P("**Layered modular monolith with an event-driven write path.** The API, workers and relay share one Python package with clear module boundaries (auth, policy, ingestion, parsing, extraction, world state, identity, projection, retrieval, answers, briefs, planning, behaviour, proactivity, notifications, feedback, actions, connectors, deletion, llm_gateway, evaluation). This keeps a two-person team productive while still allowing the worker pool to scale separately from the API."),
    ...T(["Alternative considered", "Why not chosen"], [
      ["Microservices per capability", "Too much operational overhead for a two-person team and a single host; cross-service transactions would weaken the outbox guarantee"],
      ["Graph database as the source of truth", "RLS, constraints, migrations and audit are stronger in PostgreSQL; Neo4j Community has no per-row security. Neo4j stays an optional derived projection (REQ-4.8-08)"],
      ["Fixed three-agent harness for every request", "Known steps are cheaper, testable and reproducible as a typed pipeline; agents are added only where a workflow needs them (REQ-4.22-08)"],
      ["Vector store only (classic RAG)", "Cannot represent time, supersession, deletion or conflicts; this is condition B, kept only as a baseline"],
    ], [2.5, 6]),
    H2("4.2 Container View"),
    P("Container view of the deployed system. Services run under Docker Compose capability profiles (foundation, memory, world-model, proactivity, actions-extension); the model runtime uses the host GPU."),
    ...FIG("fig03_containers.png", "Container architecture: client, application, data and external tiers"),
    H2("4.3 Component Catalogue"),
    P("The design has 38 components (C01 to C38). The table gives each component's responsibility, technology, dependencies and the increment that introduces it; Section 12 traces every SRS feature to these components."),
    CAP("Component catalogue"),
    ...T(["Component", "Responsibility", "Technology", "Depends on", "MVP"], CAT, [1.7, 3.2, 1.8, 1.4, 0.8]),
    H2("3.4 Runtime View"),
    P("Two paths dominate the runtime. The **write path** is asynchronous: a request commits canonical rows and outbox rows in one transaction; the relay claims outbox rows with `FOR UPDATE SKIP LOCKED` (woken by LISTEN/NOTIFY, with a 1-second poll as fallback) and enqueues Celery tasks; workers parse, extract, embed and project. The **read path** is synchronous and bounded: the API plans a retrieval, revalidates every candidate against canonical PostgreSQL, builds an evidence package, decides sufficiency, generates and checks grounding, streaming progress over SSE."),
    ...FIG("fig04_write_path.png", "Write path: upload to canonical memory and derived projections"),
    ...FIG("fig05_read_path.png", "Read path: question to cited answer or abstention", 8.4),
    H2("3.5 Technology Stack"),
    CAP("Technology stack"),
    ...T(["Layer", "Technology (pinned at implementation)", "Reason"], [
      ["Frontend", "Next.js (App Router), React, TypeScript, Tailwind, shadcn/ui, TanStack Query", "Server components, typed client from OpenAPI, accessible primitives"],
      ["Backend", "Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2, psycopg 3, Alembic", "Typed contracts, mature migrations"],
      ["Workers", "Celery 5 + beat, Redis 7 broker", "Retries, scheduling, routing by queue"],
      ["Canonical store", "PostgreSQL 16 (RLS, SKIP LOCKED, LISTEN/NOTIFY, full-text search)", "One source of truth with row security and transactions"],
      ["Vector store", "Chroma server, per-user collections", "Simple, local, rebuildable"],
      ["Graph store", "Neo4j 5 Community behind a capability flag, with a PostgreSQL recursive-CTE fallback", "Multi-hop queries for briefs and explanations; optional"],
      ["Object store", "Filesystem volume behind an ObjectStore interface; S3-compatible backend before the pilot", "One less service during development"],
      ["Parsing and OCR", "pypdf, pdfplumber, python-docx; OCRmyPDF and Tesseract (MVP 4)", "Text PDFs, tables, DOCX; printed-text OCR"],
      ["Models", "Local OpenAI-compatible runtime (Ollama, llama.cpp or vLLM); Qwen3.5-4B champion, Qwen3.5-9B fallback, qwen3-embedding:0.6b [Provisional]", "Fits 8 GB VRAM; final selection frozen at the Configuration Freeze"],
      ["Agents", "LangGraph with a PostgreSQL checkpointer (only for agent workflows)", "Interrupts and resumption for confirmations"],
      ["Extension", "Chrome Manifest V3, TypeScript, shared contracts package", "Least-privilege browser client"],
      ["Security", "argon2id, AES-256-GCM token encryption with key rotation, SameSite cookies with CSRF token, hash-chained audit log", "OWASP ASVS controls (REF-5)"],
      ["Tooling", "uv workspace, ruff, mypy, pytest, Playwright, GitHub Actions, Docker Compose", "Reproducible builds and CI gates"],
    ], [1.4, 4.2, 2.9]),
  ];
}

module.exports = { cover, control, toc, s1, s2, s3 };
