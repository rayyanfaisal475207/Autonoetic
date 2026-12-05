// Front matter and sections 1-3.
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
      ["Status", "Baseline for mid-defense. MVP 1 sections are as-built; MVP 2 to MVP 5 sections are the approved design. Requirement IDs are provisional until the SRS is issued"],
      ["Prepared by", "Zarsham Waleed (466539), Muhammad Rayyan Faisal (475207)"],
      ["Advisor / Co-advisor", "Ma'am Seemab Latif / Ma'am Naima Iltaf"],
      ["Organization", "School of Electrical Engineering and Computer Science (SEECS), NUST, Islamabad"],
      ["Date", "5 December 2026"],
      ["Baseline", "Repository tag mvp1-rc1; Project Specification v1.0 (19 Sep 2026); Updated Implementation Plan"],
    ], [1, 3]),
  ];
}

function control() {
  return [
    H1("Document Control"),
    H2("Revision History"),
    ...T(["Version", "Date", "Author", "Description of change"], [
      ["0.1", "28 Nov 2026", "Project team", "Structure adopted from the SEECS SDS template; sections mapped to the Project Specification and Implementation Plan"],
      ["0.5", "3 Dec 2026", "Project team", "Architecture, data and interface design drafted from the MVP 1 code base and Gate 1 decisions (A1 to A12, D-04, E-03)"],
      ["0.9", "5 Dec 2026", "Project team", "D-07 / ADR 005 folded in; as-built status at mvp1-rc1; full traceability, open-issues register and mid-defense mapping added"],
      ["1.0", "5 Dec 2026", "Project team", "Own SDS template (requirements baseline, AI and model design, privacy, operations, evaluation design, delivery plan added); 16 review decisions applied; gate mapping corrected"],
    ], [1, 1.4, 1.4, 5]),
    H2("Review and Approval"),
    ...T(["Role", "Name", "Signature", "Date"], [
      ["Author", "Muhammad Rayyan Faisal", "", ""],
      ["Author", "Zarsham Waleed", "", ""],
      ["Advisor (reviewer)", "Ma'am Seemab Latif", "", ""],
      ["Co-advisor (reviewer)", "Ma'am Naima Iltaf", "", ""],
      ["Mid-defense committee", "", "", ""],
    ], [2, 2.5, 2, 1.5]),
    H2("Reference Documents"),
    ...T(["ID", "Document", "Authority"], [
      ["REF-1", "Autonoetic Project Specification v1.0 (19 Sep 2026)", "Final scope: what the system must do, evaluation design, gates"],
      ["REF-2", "Autonoetic Updated Implementation Plan (components C01 to C36, data model, API, events, backlog)", "Implementation authority: how it is built"],
      ["REF-3", "mvp1/README.md: MVP 1 plan, Gate 1 decisions A1 to A12, status tracker", "As-built record for MVP 1"],
      ["REF-4", "mvp2/README.md: MVP 2 plan (draft), decisions D-10 to D-16, A13 to A27", "Planned design for MVP 2"],
      ["REF-5", "Architecture Decision Records 001 to 005 (mvp1/docs/adr)", "Recorded design decisions"],
      ["REF-6", "docs/evidence/grounded-memory-readiness.md and per-epic evidence files", "Measured results"],
      ["REF-7", "Browser Extension Scope Specification", "Exploratory; workstream of MVP 4, not a standalone project"],
      ["REF-8", "18080_Proposal_Autonoetic.pdf (pre-defense proposal)", "Original proposal; superseded where REF-1 differs"],
    ], [0.8, 4.5, 3.5]),
    H2("Status Conventions Used in this Document"),
    P("The template has no way to tell built design from planned design, which matters at mid-defense. Every component, table and figure in this SDS therefore carries one of the following tags."),
    ...T(["Tag", "Meaning"], [
      ["**[Built]**", "Implemented and merged at tag mvp1-rc1, with evidence in REF-6"],
      ["**[Built, partial]**", "Implemented but an acceptance target is not yet met; the gap is named"],
      ["**[Planned MVP n]**", "Approved design (REF-1, REF-2) scheduled for MVP n; not built"],
      ["**[Provisional]**", "A number or choice that will be calibrated and frozen before final evaluation"],
      ["**[Open]**", "Not decided; listed in the open-issues register (Section 15.3) with an ID OI-nn"],
    ], [1.6, 6]),
    P("In diagrams, solid navy boxes are built components, the dark navy cylinder is the canonical PostgreSQL store, and dashed grey boxes are planned components."),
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
    P("This Software Design Specification (SDS) describes how Autonoetic is designed: its architecture, components, data, interfaces, security, quality attributes, deployment and the trace from requirements to design to tests. It is written for the FYP mid-defense evaluation and is the design baseline the team builds MVP 2 to MVP 5 against."),
    P("It answers three questions for a reviewer: (1) is the architecture coherent and able to carry the full scope, (2) what is already built and how well it works (the Minimum Viable System, MVS), and (3) is the rest feasible on the stated hardware and timeline."),
    H2("1.2 Scope"),
    P("Autonoetic is a privacy-first personal assistant that keeps an evidence-backed Personal World Model (PWM) of one user's people, projects, documents, meetings, commitments, deadlines and goals. Every remembered claim points to the source text that supports it, has a time of validity, and can be inspected, corrected or deleted by the user."),
    P("**In scope (FYP):**"),
    B("Primary evaluated workflow: contextual meeting and project preparation (a cited meeting brief that states what changed, open commitments, conflicts and missing evidence)."),
    B("Secondary evaluated workflow: proactive goals, deadlines and work planning, with budgeted, gated, explainable suggestions."),
    B("Sources: uploaded documents (PDF, DOCX, TXT; OCR later), Google Calendar (read; write actions in MVP 4), Google Drive and Gmail (MVP 2), GitHub (MVP 3), and a browser extension that sends approved events (MVP 4)."),
    B("Grounded chat with citations and abstention, a memory view, evidence inspector, correction, deletion with verified cleanup, typed feedback and an evaluation harness comparing conditions A, B, B′, C and D."),
    P("**Out of scope:** voice, live meeting transcription, autonomous high-risk actions, commercial 24/7 availability, languages other than English for evaluation, and use of real personal data with any hosted model."),
    H2("1.3 Intended Audience"),
    ...T(["Reader", "What they need from this SDS"], [
      ["Mid-defense committee, advisors", "Design drivers, architecture, MVS evidence, feasibility, traceability (Sections 2 to 4, 12 to 14)"],
      ["Developers on the team", "Component contracts, AI design, data model, APIs, error handling (Sections 5 to 8)"],
      ["Test and evaluation owners", "Design-for-test hooks, requirement-to-test trace, evaluation IDs E01 to E31 (Section 12)"],
      ["Pilot ethics and privacy reviewers", "Security, privacy, consent, retention, deletion and data-class policy (Section 9)"],
    ], [2.5, 6]),
    H2("1.4 Definitions, Acronyms and Abbreviations"),
    P("Short list here; the full glossary is Appendix B."),
    ...T(["Term", "Definition"], [
      ["PWM", "Personal World Model: the user's entities, facts, relationships, commitments and goals, each backed by evidence"],
      ["Canonical store", "PostgreSQL. The only source of truth; every other store is derived and rebuildable"],
      ["Projection", "A derived copy (Chroma vectors, Neo4j graph) built from canonical rows via the outbox"],
      ["Outbox", "A table written in the same transaction as a state change; a relay turns rows into queue tasks"],
      ["RLS", "Row-Level Security: PostgreSQL policies that restrict every row to app.user_id"],
      ["Grounded", "Every claim in an answer cites evidence that supports it; otherwise the system abstains"],
      ["Conditions A, B, B′, C, D", "A stateless; B conventional RAG; B′ recency RAG; C reactive PWM; D full PWM with proactivity"],
      ["R0 to R5", "Action risk classes from read-only (R0) to prohibited (R5)"],
      ["MVS", "Minimum Viable System shown at mid-defense (MVP 1 at mvp1-rc1)"],
    ], [2, 6.5]),
    H2("1.5 Document Organisation"),
    P("Sections 2 to 4 give the requirements baseline and the architecture; Sections 5 to 9 the detailed design (components, AI and models, data, interfaces, security and privacy); Sections 10 and 11 quality, operations and deployment; Section 12 verification and traceability; Section 13 what is built; Section 14 the delivery plan and risks; Section 15 decisions and open issues. Appendix E explains how this template was designed."),
    H2("1.6 References"),
    P("See the Reference Documents table in Document Control (REF-1 to REF-8). External standards and libraries referenced: RFC 9457 (problem+json), OWASP ASVS 4 (security checklist), PostgreSQL 16 documentation (RLS, SKIP LOCKED), Google Calendar API v3 sync tokens, Celery 5.7, Chroma 1.5, Neo4j 5 Community, Ollama."),
  ];
}

function s2() {
  return [
    H1("3. Architecture Overview"),
    H2("2.1 System Context"),
    P("Autonoetic sits between one user and that user's own sources. It reads only what the user has connected and permitted for a named purpose, stores canonical state in PostgreSQL, runs all inference on a local model through an LLM gateway, and answers in a web app. External model APIs may be used only for synthetic data (ADR 004)."),
    ...FIG("fig01_context.png", "System context: the user, sources, local model runtime and the Autonoetic boundary"),
    H2("2.2 Design Goals"),
    ...T(["Goal", "What it means in the design", "Where it shows"], [
      ["Evidence before answer", "No claim reaches the user unless it cites evidence; insufficient evidence leads to abstention or a question", "Read path (Fig. 5), grounding check, E06 to E08"],
      ["One source of truth", "PostgreSQL is canonical; vectors and graph are derived through the outbox and can be rebuilt", "Write path (Fig. 4), reconciliation"],
      ["Isolation by construction", "RLS on every user table plus per-user vector collections; cross-user leakage is a safety invariant that must equal 0", "Section 9, isolation CI job"],
      ["Time-aware memory", "Facts are versioned with validity, supersession and four independent memory dimensions", "Fig. 8, Section 7"],
      ["User control", "Inspect, correct, delete, disconnect, mute, budget; deletion verified across every store", "Fig. 9, E12"],
      ["Deterministic first", "Known steps are a typed pipeline; agents only where a workflow needs branching, approvals or resume", "ADR 005, Section 6"],
      ["Local and frugal", "Fits an RTX 4060 8 GB laptop GPU; Docker Compose; no paid API on real data", "Section 11"],
      ["Measurable", "Every claim maps to an evaluation ID and a condition comparison", "Section 12"],
    ], [1.8, 4.2, 2.5]),
    H2("3.3 Design Approach and Patterns"),
    P("The system is a modular monolith (one FastAPI code base, one worker code base) deployed as several containers, with an event-driven write path and a synchronous, bounded read path. The key design patterns are:"),
    B("**Transactional outbox** for every state change that must reach a projection, queue or audit log, so a crash cannot leave PostgreSQL and Chroma out of step."),
    B("**Typed pipeline** for the answer path (plan, retrieve, revalidate, fuse, package, sufficiency, generate, ground, regenerate once). Each node has typed input and output, so it can later be wired into an agent graph without a rewrite."),
    B("**Policy enforcement point** in front of every read: `retrieval_eligibility` (SQL) checks owner, claim status, source policy, per-purpose permission, consent, validity and sensitivity."),
    B("**Connector SDK** with one lifecycle (connect, sync, cursor, retry, reauthorise, disconnect) shared by every provider and by the mock providers used in tests."),
    B("**LLM gateway** as the only path to a model: routing by task, data-class policy, structured output with one repair, cost and latency logging."),
    ...FIG("fig02_layers.png", "Logical layer model: input to interaction, with evaluation and operations alongside", 8.2),
  ];
}

function s3() {
  return [
    H1("4. Architecture Views"),
    H2("3.1 Architectural Style"),
    P("**Layered modular monolith with an event-driven write path.** The API, workers and relay share one Python package with clear module boundaries (auth, policy, ingestion, parsing, extraction, memory, projection, retrieval, answers, suggestions, connectors, deletion, llm_gateway). This keeps a two-person team productive while still allowing the worker pool to scale out separately from the API."),
    ...T(["Alternative considered", "Why not chosen"], [
      ["Microservices per capability", "Too much operational overhead for a two-person team and a single machine; cross-service transactions would weaken the outbox guarantee"],
      ["Graph database as the source of truth", "RLS, constraints, migrations and audit are stronger in PostgreSQL; Neo4j Community has no per-row security. Neo4j stays a derived projection (MVP 2)"],
      ["Fixed three-agent LangGraph harness from MVP 1 (D-07 option a)", "Rejected in ADR 005: known steps are cheaper, testable and reproducible as a typed pipeline; agents added only where a workflow needs them"],
      ["Vector store only (classic RAG)", "Cannot represent time, supersession, deletion or conflicts; this is condition B, kept only as a baseline"],
    ], [2.5, 6]),
    H2("4.2 Container View"),
    P("Container view of the deployed system. All services run under Docker Compose profiles (foundation, memory); Ollama runs on the host GPU."),
    ...FIG("fig03_containers.png", "Container architecture: client, application, data and external tiers"),
    H2("4.3 Component Catalogue"),
    P("The implementation plan defines 36 components (C01 to C36). The table groups them by subsystem with their status at mvp1-rc1."),
    CAP("Major components"),
    ...T(["Component", "Responsibility", "Technology", "Dependencies", "Status"], [
      ["Web app (C01)", "Screens: register, sign-in, overview, chat, memory, documents, calendar, suggestions, sources, settings, evaluation", "Next.js 16, React 19, TS, shadcn/ui, TanStack Query", "API client generated from OpenAPI", "[Built]"],
      ["API gateway (C02)", "REST /api/v1, SSE, session cookies (SameSite=Strict), problem+json errors; rate limiting planned before pilot", "FastAPI, Uvicorn, Pydantic v2", "Auth, policy, PostgreSQL, Redis", "[Built]"],
      ["Auth and sessions (C03)", "Email/password (argon2), sessions, revocation, roles", "argon2-cffi, SECURITY DEFINER functions", "PostgreSQL", "[Built] email/password; Google Sign-In [Planned MVP 2]"],
      ["Policy and consent (C04, C05)", "Consents, per-purpose source permissions, retrieval eligibility, audit", "SQL functions, RLS", "PostgreSQL", "[Built]"],
      ["Ingestion (C06, C07)", "Upload, inspect, store object, version, parse job", "pypdf, pdfplumber, python-docx", "Object store, outbox", "[Built]; OCR [Planned MVP 3]"],
      ["Parser and chunker (C08)", "Layout-aware parsing, tables, headings, quality flags, chunking", "pdf_layout, chunker", "Ingestion", "[Built]"],
      ["Extraction (C09, C10)", "Evidence-backed claim, date and commitment extraction with verification", "LLM gateway, JSON schema", "Parser, gateway", "[Built, partial]: claim F1 0.586 < 0.75"],
      ["Memory service (C11 to C13)", "Facts, fact versions, corrections, supersession, confirmations, deletion state", "SQLAlchemy 2.1, SQL", "PostgreSQL", "[Built]"],
      ["Identity resolution (C14)", "Entity matching, merge and unmerge", "Scoring rules + SQL", "Memory", "[Planned MVP 2]"],
      ["Projection (C15)", "Outbox relay, chunk and embedding projection, reconciliation", "Celery, Chroma client", "Outbox, Chroma", "[Built]"],
      ["Graph projection (C15b)", "Entity-relationship graph, CTE fallback", "Neo4j 5 Community", "Outbox", "[Planned MVP 2]"],
      ["Retrieval (C16)", "Query plan, dense + lexical retrievers, revalidation, fusion, evidence package", "Chroma, PostgreSQL FTS", "Policy, projection", "[Built]; graph and hybrid [Planned MVP 2]"],
      ["Answer pipeline (C17)", "Sufficiency, generation, grounding check, one regeneration, abstention", "LLM gateway", "Retrieval", "[Built]"],
      ["Meeting brief (C18)", "MeetingBrief v1 across Calendar, Drive, Gmail, documents", "Pipeline nodes", "Retrieval, commitments", "[Planned MVP 2]"],
      ["Agents (C19 to C21)", "Orchestrator, Memory, Planning agents, only where needed", "LangGraph + PostgresSaver", "Pipeline nodes", "[Planned MVP 2 to 3] (ADR 005)"],
      ["Goals and planning (C22)", "Goal lifecycle, PlanProposal v1", "Pipeline + Planning agent", "Memory", "[Planned MVP 3]"],
      ["Proactivity (C23 to C26)", "Need detector, timing engine, generator and ranker, delivery gates, notifications", "Celery beat, SQL rules", "Retrieval, policy", "[Built] v0 (MVP1 10); full [Planned MVP 3]"],
      ["Feedback (C27)", "Typed feedback, mutation path, reranking signals", "SQL", "Memory", "[Built] typed feedback"],
      ["Actions (C28)", "R0 to R5 actions with confirmation, idempotency, verify, undo", "Connector SDK", "Policy", "[Planned MVP 4]"],
      ["Connectors (C29 to C33)", "SDK; Google Calendar read; Drive; Gmail; GitHub; extension events", "httpx, OAuth 2 + PKCE, AES-256-GCM encrypted tokens", "Policy, outbox", "Calendar [Built]; others planned"],
      ["Deletion (C34)", "Deletion requests, tasks across stores, tombstones, verification", "Celery", "All stores", "[Built]"],
      ["LLM gateway (C35)", "Routing, data-class policy, adapters (stub, Ollama, hosted), repair, pricing", "httpx, Pydantic", "Model registry", "[Built]"],
      ["Evaluation harness (C36)", "Runs conditions A to D on worlds, scores E01 to E31, stores eval_runs", "Python, eval_ro role", "All", "[Built] skeleton + MVP 1 metrics"],
    ], [1.6, 3.1, 1.8, 1.4, 1.3]),
    H2("3.4 Runtime View"),
    P("Two paths dominate the runtime. The **write path** is asynchronous: a request commits canonical rows and outbox rows in one transaction; the relay claims outbox rows with `FOR UPDATE SKIP LOCKED` (woken by LISTEN/NOTIFY, with a 1-second poll as fallback) and enqueues Celery tasks; workers parse, extract, embed and project. The **read path** is synchronous and bounded: the API plans a retrieval, revalidates every candidate against canonical PostgreSQL, builds an evidence package, decides sufficiency, generates and checks grounding, streaming progress over SSE."),
    ...FIG("fig04_write_path.png", "Write path: upload to canonical memory and derived projections"),
    ...FIG("fig05_read_path.png", "Read path: question to cited answer or abstention", 8.4),
    H2("3.5 Technology Stack"),
    CAP("Technology stack"),
    ...T(["Layer", "Technology (pinned version)", "Reason"], [
      ["Frontend", "Next.js 16.4.6, React 19.3.1, TypeScript 5.9.3, Tailwind 4.3.5, shadcn/ui, TanStack Query", "Server components, typed client from OpenAPI, accessible primitives"],
      ["Backend", "Python 3.12, FastAPI ≥ 0.115, Pydantic v2, SQLAlchemy ≥ 2.1, psycopg 3, Alembic ≥ 1.20", "Typed contracts, async I/O, mature migrations"],
      ["Workers", "Celery 5.7.0 + beat, Redis 7 broker", "Retries, scheduling, routing by queue"],
      ["Canonical store", "PostgreSQL 16 (RLS, SKIP LOCKED, LISTEN/NOTIFY, FTS)", "One source of truth with row security and transactions"],
      ["Vector store", "Chroma 1.5.9 (chromadb-client 1.5.9), per-user collections", "Simple, local, rebuildable"],
      ["Graph store", "Neo4j 5 Community (capability flag) with PostgreSQL recursive CTE fallback", "Multi-hop queries for briefs; optional"],
      ["Object store", "Filesystem volume behind an ObjectStore interface (ADR 003)", "MinIO dropped (A12); S3-compatible adapter later"],
      ["Parsing", "pypdf 7.0.1, pdfplumber, python-docx 1.2.0", "Text PDFs, tables, DOCX; OCR in MVP 3"],
      ["Models", "Ollama; Qwen3.5-4B Q4_K_M champion, Qwen3.5-9B fallback, qwen3-embedding:0.6b", "Fits 8 GB VRAM; embedder confirmed by bge-m3 comparison at MVP 2 start"],
      ["Security", "argon2id (argon2-cffi), AES-256-GCM token encryption with key rotation, SameSite=Strict cookies, hash-chained audit log", "OWASP ASVS L2 controls"],
      ["Tooling", "uv workspace, ruff, mypy, pytest, Playwright, GitHub Actions, Docker Compose", "Reproducible builds and CI gates"],
    ], [1.4, 4, 3]),
  ];
}

module.exports = { cover, control, toc, s1, s2, s3 };
