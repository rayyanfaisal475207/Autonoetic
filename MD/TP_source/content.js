// Autonoetic Test Plan: all sections. Structure follows IEEE 829-2008 (master test plan)
// with ISO/IEC/IEEE 29119-3 test-case fields.
const L = require("./lib");
const { D, C, P, H1, H2, H3, B, Note, T, KV, FIG, CAP } = L;
const { Paragraph, TextRun, TableOfContents } = D;
const { FEATURES, FR, NFR } = require("./cases");
const LW = 14570; // landscape content width

const AUTH = "Zarsham Waleed, Muhammad Rayyan Faisal";

function cover() {
  return [
    new Paragraph({ spacing: { before: 1800, after: 120 }, children: [new TextRun({ text: "TEST PLAN", bold: true, size: 22, color: C.accent })] }),
    new Paragraph({ spacing: { after: 120 }, children: [new TextRun({ text: "Autonoetic", bold: true, size: 64, color: C.navy })] }),
    new Paragraph({ spacing: { after: 480 }, children: [new TextRun({ text: "Master test plan for an evidence-backed Personal World Model", size: 26, color: C.text })] }),
    ...KV([
      ["Project name", "AUTONOETIC: A Cognitive World Model for Human Assistance"],
      ["Document ID", "AUT-TP-001"],
      ["Version", "1.1"],
      ["Classification", "Internal (project team, supervisor, co-advisor, evaluation committee)"],
      ["Status", "Test baseline for Pre-MVP to MVP 5 and the browser extension"],
      ["Prepared by", "Zarsham Waleed (466539), Muhammad Rayyan Faisal (475207)"],
      ["Supervisor / Co-advisor", "Dr Seemab Latif / Dr Naima Iltaf"],
      ["Organization", "School of Electrical Engineering and Computer Science (SEECS), NUST, Islamabad"],
      ["Date", "6 December 2026"],
      ["Requirements baseline", "Software Requirements Specification v1.4 (6 December 2026)"],
      ["Design baseline", "Software Design Specification v1.1 (6 December 2026)"],
    ], [1, 3]),
  ];
}

function control() {
  return [
    H1("Document Control"),
    H2("Revision History"),
    ...T(["Version", "Date", "Author", "Description of change"], [
      ["0.1", "2 Nov 2026", AUTH, "Document structure; introduction; test items from SDS v1.0; features to be tested and not to be tested from SRS v1.3"],
      ["0.2", "5 Nov 2026", AUTH, "Test approach: levels, types, design techniques, test data, automation and CI, provider- and model-dependent testing; test environments"],
      ["0.3", "9 Nov 2026", AUTH, "Increment test plans for the Pre-MVP foundation and MVP 1; functional test cases for features 4.1 to 4.4, 4.7, 4.9 to 4.11, 4.21 to 4.23"],
      ["0.4", "12 Nov 2026", AUTH, "MVP 2 increment test plan; test cases for Drive and Gmail, identity and graph, explanations, conflict review and meeting preparation"],
      ["0.5", "15 Nov 2026", AUTH, "Test cases for MVP 3 to MVP 5 and the browser extension; nonfunctional test cases (performance, safety, security, quality, data)"],
      ["0.6", "18 Nov 2026", AUTH, "Evaluation testing; pass/fail, suspension and resumption criteria; defect management; deliverables"],
      ["1.0", "20 Nov 2026", AUTH, "Test baseline: schedule, responsibilities, risks and requirements traceability; consistency review against SRS v1.3 and SDS v1.0"],
      ["1.1", "6 Dec 2026", AUTH, "Aligned with SRS v1.4 and SDS v1.1: password-reset case (TC-4.1-09); deletion scopes phased (period, all-data and account deletion in MVP 4); six safety invariants; supervisor as locked-test custodian; email only to the account holder; evaluation measures referenced to SRS 6.5; responsibilities aligned with SDS 13.3"],
    ], [0.8, 1.2, 2.2, 4.4]),
    H2("Review and Approval"),
    ...T(["Role", "Name", "Signature", "Date"], [
      ["Author", "Muhammad Rayyan Faisal", "", ""],
      ["Author", "Zarsham Waleed", "", ""],
      ["Supervisor (reviewer)", "Dr Seemab Latif", "", ""],
      ["Co-advisor (reviewer)", "Dr Naima Iltaf", "", ""],
    ], [2, 2.5, 2, 1.5]),
    H2("Reference Documents"),
    ...T(["ID", "Document", "Use in this plan"], [
      ["REF-1", "Autonoetic Software Requirements Specification v1.4 (6 December 2026)", "Requirements under test; every requirement ID (REQ, PERF, SAFE, SEC, QUAL, BR, OTH) comes from it"],
      ["REF-2", "Autonoetic Software Design Specification v1.1 (6 December 2026)", "Components (C01 to C38), interfaces, data model and verification design the tests are built against"],
      ["REF-3", "IEEE Std 829-2008, Software and System Test Documentation", "Structure of this master test plan"],
      ["REF-4", "ISO/IEC/IEEE 29119-3:2021, Test Documentation", "Test case, incident and summary report fields"],
      ["REF-5", "OWASP Application Security Verification Standard 4.0", "Security test checklist"],
      ["REF-6", "WCAG 2.2 (W3C Recommendation)", "Accessibility test target"],
    ], [0.8, 4.5, 3.5]),
    H2("Conventions Used in this Document"),
    ...T(["Marker", "Meaning"], [
      ["**TC-4.n-kk**", "Functional test case for SRS feature 4.n"],
      ["**TC-PERF-kk, TC-SAFE-kk, …**", "Nonfunctional test case for that SRS requirement group"],
      ["**MVP**", "The increment in which a test case is first run: Pre (Pre-MVP foundation), 1 to 5, or Ext (extension workstream). Once added, a case runs in every later increment as regression."],
      ["**Suite**", "The automated suite or procedure that implements the case (Section 5.1)"],
      ["**(P)**", "Provisional threshold from the SRS, judged on validation data and frozen at the Configuration Freeze"],
      ["**E01 to E31**", "Evaluation identifiers (Section 9.3)"],
    ], [2.2, 6.4]),
  ];
}

function toc() {
  return [
    new Paragraph({ pageBreakBefore: true, spacing: { after: 200 }, children: [new TextRun({ text: "Table of Contents", bold: true, size: 34, color: C.navy })] }),
    new TableOfContents("Table of Contents", { hyperlink: true, headingStyleRange: "1-2" }),
    P("(Right-click and choose Update Field in Word if page numbers are missing.)", { run: { italics: true, color: C.grey, size: 17 } }),
  ];
}

function intro() {
  return [
    H1("1. Introduction"),
    H2("1.1 Purpose"),
    P("This master test plan defines how Autonoetic will be verified against its Software Requirements Specification v1.4 (REF-1) and Software Design Specification v1.1 (REF-2): what is tested, at which level, with which data and tools, in which environment, by whom, and when a test, an increment or a release passes. It also specifies the key test cases for every SRS feature and nonfunctional requirement group."),
    P("Test results are not part of this plan. They are recorded in the test summary report of each increment and in the evaluation reports (Section 13)."),
    H2("1.2 Scope"),
    P("The plan covers the complete system across the Pre-MVP foundation, MVP 1 to MVP 5 and the browser-extension workstream: the web application, the backend services that maintain the Personal World Model, the connectors, the model gateway and agents, the proactive pipeline, the action executor, the privacy and deletion services, the evaluation harness, the Chrome extension and its /ext/v1 API. Items outside the SRS scope are listed in Section 4."),
    H2("1.3 Test Objectives"),
    B("Show that every SRS requirement is met in the increment that first requires it, and stays met in every later increment."),
    B("Keep the six safety invariants of SRS Section 1.2 at zero on every run: cross-user leakage, unauthorised source use, real data sent to a model provider not approved for real data, unconfirmed external writes, confirmation-hash violations and residue after verified deletion."),
    B("Produce the evidence each readiness milestone needs (SRS Section 6.8)."),
    B("Measure the research and component targets of QUAL-04 and QUAL-05 under evaluation conditions A, B, B′, C and D."),
    B("Find regressions before they reach the main branch, and keep every fixed defect covered by a regression test."),
    H2("1.4 Intended Audience"),
    ...T(["Reader", "Sections of most use"], [
      ["Supervisor, co-advisor and evaluation committee", "1, 6, 9, 10, 14 and 17: approach, increment plans, evaluation, criteria, schedule, traceability"],
      ["Developers (both team members)", "5 to 8 and 11: approach, suites, test cases, environments"],
      ["Supervisor as locked-test custodian", "9.2, 9.5 and 15: partitions, final runs, custody"],
      ["Pilot ethics and privacy reviewers", "5.4, 8.3, 10 and 11.4: test data rules, security tests, real-data gate"],
    ], [2.6, 6]),
    H2("1.5 Document Organisation"),
    P("Sections 2 to 4 state what is and is not tested. Section 5 gives the approach and Section 6 the plan for each increment. Sections 7 and 8 specify the functional and nonfunctional test cases. Section 9 covers evaluation testing, Section 10 the pass/fail, suspension and resumption criteria, Section 11 the environments and Section 12 defect management. Sections 13 to 16 list deliverables, schedule, responsibilities and risks, and Section 17 traces every requirement to its test cases."),
  ];
}

function items() {
  return [
    H1("2. Test Items"),
    H2("2.1 Items Under Test"),
    P("The items are the components of SDS v1.1, grouped as they are built and tested."),
    CAP("Test items"),
    ...T(["Test item", "SDS components", "First MVP", "Tested through"], [
      ["Web application", "C01", "1", "Browser (Playwright), generated API client"],
      ["API gateway, authentication, policy and consent", "C02 to C05", "1", "REST /api/v1, SSE, database roles"],
      ["Upload, parsing, OCR and chunking", "C06 to C08", "1 (OCR 4)", "REST, object store, worker jobs"],
      ["Extraction and world state", "C09 to C13", "1", "Worker jobs, World-State Service, PostgreSQL"],
      ["Identity resolution and projections", "C14, C15", "1 (graph 2)", "Outbox events, Chroma, Neo4j"],
      ["Retrieval, answers and explanations", "C16, C17", "1", "REST, SSE, decision traces"],
      ["Meeting brief", "C18", "2", "REST, MeetingBrief v1 schema"],
      ["Agents", "C19 to C21", "2", "Agent runs, checkpointer, policy enforcer"],
      ["Goals and planning", "C22", "3", "REST, PlanProposal v1 schema"],
      ["Proactive pipeline", "C23 to C25", "1 (v0), 3", "Stage records, delivery policy"],
      ["Notifications and insight feed", "C26", "1 (feed), 3", "SSE badge, durable scheduler"],
      ["Feedback", "C27", "1", "POST /feedback, rebuild jobs"],
      ["Action executor", "C28", "4", "Preview, confirmation, provider writes (mock)"],
      ["Connector SDK and connectors", "C29 to C32", "1 (Calendar), 2, 3, 4", "Mock providers, contract suite, staging"],
      ["Extension ingest API and Chrome extension", "C33", "Pre (mock), 4", "/ext/v1, mock backend, extension bundle"],
      ["Deletion, retention and export", "C34, C38", "1 (deletion), 4", "Deletion requests, store queries, archives"],
      ["LLM gateway and model registry", "C35", "Pre", "Gateway library, adapters, audit"],
      ["Evaluation harness and demo mode", "C36", "Pre", "Harness CLI, /eval/runs, demo loader"],
      ["Behaviour observation", "C37", "3", "Activity events, features, observations"],
    ], [2.8, 1.3, 1.3, 3.2]),
    H2("2.2 Baselines and Configuration Under Test"),
    B("Requirements: SRS v1.4. Design: SDS v1.1."),
    B("Code: the commit and the release-candidate tag of each increment."),
    B("Configuration: the configuration version (models, prompts, thresholds, budgets, retention), the model registry entry and the prompt versions."),
    B("Data: dataset versions and split manifests; mock-provider fixture versions."),
    P("Every automated run records these identifiers with its results (QUAL-06, REQ-4.23-02), so any result can be reproduced."),
    H2("2.3 Items Not Tested"),
    ...T(["Item", "Reason"], [
      ["Google, GitHub and Jira services themselves", "Outside the system; only Autonoetic's use of them is tested, with mock providers and staging proofs"],
      ["Model internals and training", "Models are used as configured components; their outputs are evaluated (Section 9), not their training"],
      ["Operating systems, browsers, Docker, PostgreSQL, Chroma and Neo4j internals", "Third-party platforms; covered by configuration and integration tests only"],
      ["Third-party libraries", "Checked by dependency, image and licence scans (TC-SEC-05), not unit-tested"],
    ], [3.2, 5.4]),
  ];
}

function featuresTested() {
  const lv = {
    "4.1": "Unit, integration, E2E", "4.2": "Integration, contract, staging", "4.3": "Unit, integration, E2E, evaluation",
    "4.4": "Unit, integration, contract, staging", "4.5": "Integration, contract, staging", "4.6": "Integration, contract",
    "4.7": "Unit, integration, evaluation", "4.8": "Unit, integration, evaluation", "4.9": "Unit, integration, E2E, evaluation",
    "4.10": "Integration, E2E", "4.11": "Integration, E2E", "4.12": "Integration, E2E, evaluation", "4.13": "Unit, integration, evaluation",
    "4.14": "Unit, integration", "4.15": "Unit, integration, E2E, evaluation", "4.16": "Integration, E2E", "4.17": "Integration, evaluation",
    "4.18": "Unit, integration, E2E, evaluation", "4.19": "Integration", "4.20": "Extension unit, contract, integration",
    "4.21": "Integration, drills", "4.22": "Unit, integration", "4.23": "Harness tests, integration, E2E",
  };
  const rows = FEATURES.map(([f, name, n]) => {
    const cs = FR[f] || [];
    const mv = [...new Set(cs.map((c) => c[5]))].join(", ");
    return [`${f} ${name}`, `REQ-${f}-01 to REQ-${f}-${String(n).padStart(2, "0")}`, mv, lv[f], `${cs[0][0]} to ${cs[cs.length - 1][0]}`];
  });
  return [
    H1("3. Features to Be Tested"),
    P("Every SRS feature in Section 4 of the SRS is tested. The table gives the requirements, the increments in which its test cases first run, the main test levels and the test cases of Section 7."),
    CAP("Functional features to be tested"),
    ...T(["SRS feature", "Requirements", "MVP", "Main levels", "Test cases"], rows, [2.9, 1.9, 0.9, 1.9, 1.5]),
    CAP("Nonfunctional and other requirements to be tested"),
    ...T(["Requirement group (SRS)", "Test cases", "Main levels"], [
      ["Performance PERF-01 to PERF-13 (5.1)", "TC-PERF-01 to TC-PERF-07", "Evaluation (E26), integration, load test"],
      ["Safety SAFE-01 to SAFE-11 (5.2)", "TC-SAFE-01 to TC-SAFE-05 and functional cases", "Integration, evaluation, drills"],
      ["Security SEC-01 to SEC-18 (5.3)", "TC-SEC-01 to TC-SEC-06 and functional cases", "Integration, CI scans, drills"],
      ["Quality QUAL-01 to QUAL-12 (5.4)", "TC-QUAL-01 to TC-QUAL-07 and evaluation", "CI, E2E, deployment, drills"],
      ["Business rules BR-01 to BR-13 (5.5)", "Functional cases citing BR IDs; review", "Integration, review"],
      ["Other requirements OTH-01 to OTH-29 (6.1 to 6.5)", "TC-OTH-01 to TC-OTH-06 and functional cases", "Integration, dataset checks, review"],
    ], [3, 3.2, 2.4]),
  ];
}

function notTested() {
  return [
    H1("4. Features Not to Be Tested"),
    P("The SRS places these items outside the system (SRS Section 6.9), so no test covers them. Tests do check that the system does not offer them where the SRS requires a refusal (for example image understanding in TC-4.3-08 and sending email in TC-SAFE-03)."),
    CAP("Features not to be tested"),
    ...T(["Item", "Reason"], [
      ["Discord, Slack, YouTube, X/Twitter and other unrelated services", "Out of scope (SRS 6.9)"],
      ["Meet and Teams transcript capture, recording, live transcription, evaluated voice interfaces", "Out of scope; written notes and uploaded transcripts are tested as documents"],
      ["General image, diagram and chart understanding, video, voice cloning, Roman Urdu and Urdu script", "Out of scope; OCR of printed text is tested (TC-4.3-08); language labelling only (TC-OTH-06)"],
      ["Open-ended autonomous actions, sending email, actions with third-party attendees, R4 without a strong-approval design, R5", "Out of scope; refusals are tested (TC-4.18-01, TC-SAFE-03)"],
      ["Psychological digital twin, emotion or stress profiling, productivity or character judgements", "Out of scope; absence enforced by TC-4.14-03 and TC-4.6-03"],
      ["Unrestricted browser or device monitoring, history import, keylogging, form or payment capture", "Out of scope; absence enforced by TC-4.20-01 and TC-4.20-04"],
      ["Cross-user reasoning, shared world models, commercial multi-tenant operation", "Out of scope; isolation tested (TC-SEC-01)"],
      ["Dynamic agent roles and swarms, foundation-model training, trusted execution environments", "Out of scope; fixed roles tested (TC-4.22-04)"],
      ["Learned need, timing, ranking or drift models", "Post-FYP unless they beat the rules on validation data"],
      ["Mobile layouts, local-mode switch, graph visualisation, other Chromium browsers for the extension", "Post-FYP polish (SRS 6.9, 2.4)"],
      ["Web Push (REQ-4.16-10)", "Added only if MVP 4 validation shows a need; test cases are written then"],
    ], [4.6, 4]),
  ];
}

function approach() {
  return [
    H1("5. Test Approach"),
    P("Testing is automated first, synthetic first and increment by increment. Each increment adds suites for its features; earlier suites keep running as regression. No live provider or real personal data is needed for any automated test."),
    H2("5.1 Test Levels"),
    CAP("Test levels"),
    ...T(["Level", "Objective", "Tools and environment", "When it runs"], [
      ["Unit", "Each rule and component in isolation: policy, eligibility, gates, scores, parsers, extractors, schedulers, validators", "pytest with the deterministic stub model adapter and the simulated clock; web component tests; extension unit tests", "Every pull request"],
      ["Integration", "Components together on real stores: RLS, outbox and workers, deletion cascade, connector lifecycle, answers, briefs", "pytest tests marked integration against PostgreSQL 16 and Chroma in Docker (Neo4j from MVP 2); mock providers", "Every pull request"],
      ["Contract", "Interfaces between parts: OpenAPI vs generated client, event envelopes, connector contract suite, extension contract", "contract-drift job; shared connector contract suite; extension contract tests against the versioned mock backend", "Every pull request"],
      ["System (end to end)", "User flows through the real web app, API and workers, with accessibility checks", "Playwright with axe (Chromium in CI; browser matrix before the pilot)", "Every pull request; browser matrix per release"],
      ["Evaluation", "Quality of the system against conditions A to D on synthetic worlds; safety invariants", "Evaluation harness (C36), scorecards, judge prompts, human annotation", "Nightly DEV subset; weekly validation from MVP 2; final frozen runs"],
      ["Acceptance", "Readiness of an increment and usefulness to users", "Scripted demonstration on the demo world; staging proofs; pilot tasks and SUS in MVP 5", "End of each increment"],
    ], [1.2, 2.8, 2.9, 1.7]),
    H2("5.2 Test Types"),
    ...T(["Type", "Focus", "Main cases"], [
      ["Functional", "Every SRS functional requirement", "Section 7"],
      ["Security and privacy", "Isolation, authentication, CSRF, rate limits, secrets, redaction, audit, real-data gate", "TC-SEC-01 to 06, TC-4.1, TC-4.2"],
      ["Safety", "Confirmation, abstention, injection, no third-party contact, kill switch", "TC-SAFE-01 to 05, TC-4.18"],
      ["Performance and load", "Latency targets, ingestion and sync times, limits, five-user load test", "TC-PERF-01 to 07"],
      ["Reliability and recovery", "Fault injection, outbox recovery, Neo4j down, durable schedules, backup and restore", "TC-OTH-01, TC-4.8-04, TC-4.16-03, TC-QUAL-07"],
      ["Accessibility and compatibility", "WCAG 2.2 AA; latest two Chrome, Edge and Firefox versions", "TC-QUAL-03, TC-QUAL-04"],
      ["Data and migration", "Forward-only migrations, time handling, dataset partitions", "TC-OTH-02 to 06"],
      ["Model quality", "Extraction, retrieval, grounding, workflows and proactivity against targets", "Section 9"],
      ["Regression", "Every earlier case and every fixed defect", "All suites, nightly and weekly runs"],
    ], [2, 4.2, 2.4]),
    H2("5.3 Test Design Techniques"),
    B("**Equivalence classes and boundary values:** upload and page limits, password length, lockout counts, delivery bands, budgets, retention periods."),
    B("**Decision tables:** retrieval eligibility, delivery gates, disconnect choices, feedback types, privacy resolution in the extension."),
    B("**State transitions:** connection status, fact lifecycle, deletion requests, actions, observations, browser-memory tiers, defect states."),
    B("**Property-based tests:** scheduler constraints, deterministic chunk and notification IDs, URL normalisation."),
    B("**Fault injection:** mock providers returning 401, 403, 404, 410, 429 and 5xx; relay and worker kills; Neo4j and Redis down; model timeouts and malformed output."),
    B("**Counterfactual pairs:** the same question with and without a permission, label, picked file or source (E13)."),
    B("**Abuse cases:** cross-user IDs on every route, prompt-injection fixtures, forged webhooks, tampered payloads."),
    H2("5.4 Test Data"),
    P("Development and testing are synthetic first (BR-05). Real personal data is used only in the pilot, after the real-data gate (SEC-12) and the ethics determination (OTH-18)."),
    CAP("Test data sets"),
    ...T(["Data set", "Use", "Rules"], [
      ["Unit and integration fixtures", "Documents, provider payloads, edge cases", "Versioned with the code; no personal data"],
      ["Mock-provider fixtures", "Calendar, Drive, Gmail, Tasks, Contacts, GitHub, extension backend", "Replayable with fault injection; recorded responses for provider behaviour"],
      ["Synthetic worlds (DEV, VAL, locked TEST)", "Evaluation and demonstrations", "Six to ten worlds, 150 to 300 cases, split by whole world (OTH-24, OTH-25); TEST encrypted and held by the supervisor as custodian"],
      ["RPWC", "Model selection only", "Never for validation, the locked test or demonstrations (OTH-14)"],
      ["Gold sets (extraction, identity, conflicts, proactive)", "Scorecards for E02, E04, E11, E17 to E20", "Double-annotated on at least 20% of cases (OTH-28)"],
      ["Prompt-injection fixture suite", "SAFE-07", "At least 40 cases, including indirect and multilingual"],
      ["Demo world snapshot", "Demonstration scripts", "Loaded offline through the real API; reset to an identical state digest"],
      ["Synthetic Google test accounts", "Staging proofs", "Created by the team; registered as test users"],
    ], [2.4, 2.6, 3.6]),
    H2("5.5 Automation and Continuous Integration"),
    P("Every pull request runs the CI jobs below, and a failure blocks the merge. Figure 1 shows how tests gate a change from pull request to final evaluation."),
    ...FIG("fig01_pipeline.png", "Test pipeline: from pull request to final evaluation", 6.2, 6.69),
    CAP("CI jobs and the suites they run"),
    ...T(["Job", "Suites", "Blocks"], [
      ["python", "ruff, mypy; backend unit tests; contracts, mock-provider, world-generator and evaluation tests", "Merge"],
      ["integration and isolation", "Backend integration tests on PostgreSQL 16 and Chroma (Neo4j from MVP 2); generated cross-user isolation suite", "Merge and release"],
      ["contract-drift", "OpenAPI and JSON Schema vs generated TypeScript client and extension contracts", "Merge"],
      ["web", "Lint, type-check, component tests, build, Playwright end-to-end with axe", "Merge"],
      ["extension", "Unit tests, contract tests against the mock backend, bundle checks", "Merge"],
      ["security", "Secret scan, dependency and image vulnerability scan, licence check", "Merge"],
      ["docker-build", "All service images build", "Merge"],
      ["nightly eval", "30-case DEV regression (E06, E08, E10, E13, E29) with trend alert", "Raises a defect"],
      ["weekly validation (from MVP 2)", "Full validation suite under conditions A to D", "Raises a defect; input to readiness"],
    ], [2, 5, 1.6]),
    H2("5.6 Provider-Dependent Testing"),
    B("All connector logic is tested first against mock providers that replay provider-shaped fixtures and inject faults, through the shared connector contract suite (REQ-4.2-20, OTH-20)."),
    B("Each connector is then proven on staging with synthetic Google test accounts or a test GitHub App, and the steps are recorded in its provider-verification record."),
    B("Provider limits are part of the test design: Testing-mode refresh tokens expire after 7 days and at most 100 test users are allowed, so staging proofs include the expiry warning and reauthorisation flow."),
    H2("5.7 Model-Dependent Testing"),
    B("Unit and integration tests use the deterministic stub adapter or recorded responses, so they are repeatable and need no GPU."),
    B("Model quality is measured only in evaluation runs with the configured local models, recorded with model, prompt and configuration versions."),
    B("Judge prompts are versioned; at least 20% of cases are double-annotated by humans and judge-human agreement must reach κ ≥ 0.6 (QUAL-05)."),
    H2("5.8 Regression Strategy"),
    B("Every test case keeps running in every later increment."),
    B("Every fixed defect gets a regression test in the suite that should have caught it (Section 12)."),
    B("The nightly DEV subset and the weekly validation suite catch quality drift; a drop beyond the trend threshold raises a defect."),
    B("After the Configuration Freeze, only frozen configuration may produce final results; any change is logged as a deviation (BR-08)."),
  ];
}

function increments() {
  return [
    H1("6. Increment Test Plans"),
    P("Each increment adds the suites for its features, passes its exit criteria and keeps every earlier suite green. MVP 1 and MVP 2 are specified at the level of the suites to be built; later increments at the level of test scope."),
    H2("6.1 Pre-MVP Foundation"),
    B("**Foundation integration suite:** RLS on every user table, roles without BYPASSRLS, insert-only hash-chained audit, transactional outbox and relay."),
    B("**Isolation suite generator:** builds a cross-user test for every route in the OpenAPI document and every retriever (SEC-02)."),
    B("**Gateway suites:** unit tests for routing, data-class refusal, retries, repair, circuit breaker and fallback; an integration test that the refusal is audited."),
    B("**Connector SDK suites:** unit tests for backoff, cursors and dead letters; the shared connector contract suite against the mock Calendar provider."),
    B("**Contracts, world generator and harness suites:** schema export, reproducible worlds from a seed, harness runs of conditions A to D on a DEV world."),
    B("**Extension:** contract tests against the versioned mock backend (ext-contract 1.0.0) with fault injection."),
    P("Exit (Dataset Readiness; Model and Foundation Readiness, Gate 2): isolation suite green, gateway refuses real data, harness runs every condition on a DEV world, dataset partition checks pass."),
    H2("6.2 MVP 1: Grounded Personal Memory"),
    P("The MVP 1 tests will be organised in the following suites, each extending the Pre-MVP suites."),
    CAP("MVP 1 test suites"),
    ...T(["Suite", "What it will cover", "SRS features"], [
      ["Backend unit (pytest, stub adapter)", "Auth and policy; upload inspection; parsing; extraction, including email-aware and table-aware extraction; answers and grounding; suggestions and gates; calendar normalisation; LLM gateway and model adapters; connector SDK; error mapping; logging policy; clock; object store; health", "4.1 to 4.4, 4.7, 4.9, 4.15, 4.22"],
      ["Backend integration (PostgreSQL 16, Chroma)", "Foundation; accounts and sources; documents; pipeline; memory; temporal; answers; calendar; connector contract; feedback; suggestions; deletion; isolation; gateway audit; evaluation view", "4.1 to 4.4, 4.7, 4.9 to 4.11, 4.15 to 4.17, 4.21 to 4.23"],
      ["Web end to end (Playwright, axe)", "Account; documents and calendar; chat and memory; suggestions; demo and evaluation", "4.1 to 4.4, 4.9 to 4.11, 4.15, 4.16, 4.23"],
      ["Evaluation", "Harness unit tests; scorecards for E01, E02, E03, E06, E08, E10, E12 and E13; nightly 30-case DEV subset", "4.23; QUAL-03, QUAL-05"],
      ["Staging proof", "Google Calendar with a synthetic test account: connect, sync, change, revoke", "4.4"],
      ["Demonstration script", "Scenario below, run on the demo world", "All MVP 1 features"],
    ], [2.2, 4.4, 2]),
    P("**MVP 1 demonstration scenario.** A synthetic student registers and consents, uploads a syllabus and notes, connects Calendar, asks when an assignment is due and gets a cited answer, opens the evidence, corrects a fact and asks a history question, receives one suggestion, disconnects a calendar with Stop and Exclude, deletes a document and confirms zero residue, then opens the evaluation view as an evaluator. Every step has an expected result checked by the script."),
    P("Exit (Grounded Memory Readiness, Gate 3): all MVP 1 test cases pass; safety invariants 0; component targets measured on DEV and any shortfall recorded as a deviation with a fix plan; demonstration script complete."),
    H2("6.3 MVP 2: Personal World Model and Primary Workflow"),
    P("MVP 2 will add these suites, and extend the isolation and deletion suites to Neo4j and identity candidates."),
    CAP("MVP 2 test suites"),
    ...T(["Suite", "What it will cover", "SRS features"], [
      ["Drive and Gmail connector integration", "Mock Drive (Picker, changes, trash, export limits) and mock Gmail (labels, history, watch, attachments); webhook verification; channel renewal; .eml upload fallback", "4.2, 4.5"],
      ["Identity unit and integration", "Candidate scoring, role accounts, is_self; review choices; merge and unmerge round trip; relationship ownership", "4.8"],
      ["Graph projection integration", "Projection with Neo4j up and down, queued jobs, rebuild equals incremental graph, reconciliation drift", "4.8"],
      ["Explanations integration", "Why-not from recorded runner-ups with no model call; graph paths with evidence; injection warnings", "4.10"],
      ["Brief unit and integration", "MeetingBrief v1 schema validator; slots and windows; changes; commitments; conflicts as questions; missing_access; template fallback; regeneration", "4.12"],
      ["Agents unit and integration", "Allow-lists, immutable context, run limits, checkpoint resume", "4.22"],
      ["Account", "Google Sign-In separate from connector authorization", "4.1"],
      ["Web end to end", "Meeting brief, conflict cards, identity review", "4.8, 4.11, 4.12"],
      ["Evaluation", "E04, E05, E09, E11, E15 and E21 under A, B and C with a C−graph ablation; weekly validation suite starts", "4.8, 4.12, 4.17, 4.23"],
      ["Staging proofs", "Drive and Gmail with synthetic test accounts", "4.5"],
    ], [2.2, 4.4, 2]),
    P("**MVP 2 demonstration scenario.** A synthetic professional has a project review tomorrow. The project plan in Drive moved a milestone from 10 Dec to 12 Dec, an email says Sara will send the vendor quote by Thursday, a meeting note and the signed SOW disagree on the budget, and two attendees are named Ali Khan. The user presses Prepare me: the brief shows the change with both versions cited, the commitment with its owner, the budget conflict as a question, the right Ali Khan, and discloses that the Vendors label is not selected. The user then disconnects Gmail with Stop and Exclude and regenerates; email-derived items disappear. Neo4j is stopped during the run and the brief still generates (TC-4.12-01 to TC-4.12-05, TC-4.8-04)."),
    CAP("MVP 2 exit evidence (Primary Workflow Readiness, Gate 4)"),
    ...T(["Requirement", "Measured by", "Target (SRS)"], [
      ["Brief items cite exact evidence", "Schema validator; E21 traceability", "Every item cited"],
      ["Primary workflow correctness", "E21 under A, B and C", "≥ 80% and ≥ 10 points above B (P)"],
      ["Current, superseded and disputed claims", "E10, E11, brief change section", "Obsolete use ≤ 5%; false-premise correction ≥ 0.8; conflict recall ≥ 0.8 (P)"],
      ["Identity", "E04; merge and unmerge round trip", "False-merge ≤ 2% (P); round trip exact"],
      ["Retrieval and grounding", "E06, E08 on cross-source cases", "Recall@10 ≥ 0.85; grounded ≥ 90%; unsupported ≤ 5% (P)"],
      ["Commitments", "Commitment F1; unconfirmed-owner test", "F1 ≥ 0.7 (P); no silent assignment"],
      ["Graph is derived and optional", "Neo4j-down test; rebuild equality", "Answers continue; drift 0 after drain"],
      ["Permission counterfactuals, deletion, isolation", "E13, E12, isolation suite", "0 (invariant)"],
      ["Brief latency", "E26", "p95 < 30 s (P)"],
      ["Demonstration", "Scenario above", "All checks pass"],
    ], [2.8, 2.8, 3]),
    H2("6.4 MVP 3: Goals, Behaviour and Proactivity"),
    P("Adds suites for goals and planning (scheduler property tests, milestone validation, checkpoints, drift), behaviour observation (support rules, lifecycle, template lint), the full proactive pipeline (scoring, bands, timing engine, budgets), durable notifications, Tasks, Contacts and GitHub connectors, and the daily briefing, catch-up and commitment workflows. Evaluation adds E14 and E17 to E23. Exit: Proactivity Readiness (internal)."),
    H2("6.5 MVP 4: Safe Actions, Extension Integration and Hardening"),
    P("Adds suites for actions (risk classes, hash-bound confirmation, revalidation, idempotency, read-back, undo, stop-all), OCR, export and retention, and /ext/v1 integration with the real extension client. Runs the pre-pilot drills (isolation, deletion, restore, key rotation, prompt injection, incident), the five-user load test and the browser matrix. Evaluation adds E25 and E31. Exit: Pilot Readiness (Gate 5)."),
    H2("6.6 MVP 5: Configuration Freeze, Pilot and Final Evaluation"),
    P("Verifies the freeze manifest and that final runs use only frozen configuration; runs the final evaluation on the locked TEST worlds; completes blinded human annotation and the counterfactual audit (E30); runs the pilot with scripted tasks and SUS, monitoring availability in pilot hours. Exit: Configuration Freeze and Final Evaluation Completion (Gates 6 to 8)."),
    H2("6.7 Browser Extension Workstream"),
    P("From the Pre-MVP foundation the extension is tested on its own: unit tests for privacy resolution, visit counting, scoring and queueing; bundle checks (no dynamic code, no secrets, allowed permissions only); contract tests against the versioned mock backend; and performance budgets (PERF-12). In MVP 4 the same contract fixtures are replayed against the real /ext/v1 API, and the client is integrated without changes beyond configuration (OTH-23)."),
  ];
}

const CW = [1.15, 3.9, 4.6, 2.1, 2.2, 0.65];
function caseTable(rows, cap) {
  return [CAP(cap), ...T(["ID", "Test case (setup and steps)", "Expected result", "Requirements", "Suite", "MVP"], rows, CW, { width: LW })];
}
function functionalCases() {
  const groups = [
    ["7.2 Accounts, Sources and Ingestion", ["4.1", "4.2", "4.3", "4.4", "4.5", "4.6"]],
    ["7.3 Memory, Retrieval and Explanations", ["4.7", "4.8", "4.9", "4.10", "4.11"]],
    ["7.4 Workflows, Proactivity and Feedback", ["4.12", "4.13", "4.14", "4.15", "4.16", "4.17"]],
    ["7.5 Actions, Demonstration Workflows, Extension and Privacy Operations", ["4.18", "4.19", "4.20", "4.21"]],
    ["7.6 Models, Agents and Evaluation Harness", ["4.22", "4.23"]],
  ];
  const name = Object.fromEntries(FEATURES.map(([f, n]) => [f, n]));
  const out = [
    H1("7. Functional Test Cases"),
    H2("7.1 Test Case Conventions"),
    P("Each case gives its setup and steps, the expected result, the SRS requirements it verifies, the suite that implements it and the increment in which it is first run. Steps that depend on time use the simulated clock; provider behaviour comes from mock providers unless the suite is a staging proof. A case passes only when every part of its expected result holds."),
  ];
  for (const [g, fs] of groups) {
    out.push(H2(g));
    for (const f of fs) { out.push(H3(`0.0.0 SRS ${f} ${name[f]}`), ...caseTable(FR[f], `Test cases for SRS ${f} ${name[f]}`)); }
  }
  return out;
}

function nfrCases() {
  const out = [H1("8. Nonfunctional Test Cases"), P("These cases verify the nonfunctional and other requirements of SRS Sections 5 and 6. Many functional cases also cite nonfunctional IDs; Section 17 shows the full trace.")];
  NFR.forEach(([g, rows], i) => { out.push(H2(`8.${i + 1} ${g}`), ...caseTable(rows, `${g} test cases`)); });
  return out;
}

function evaluation() {
  return [
    H1("9. Evaluation Testing"),
    P("Evaluation testing measures how well the system performs its evaluated workflows, compared with baselines, on synthetic worlds. It uses the evaluation harness (C36) and follows the SRS rules for datasets, freezing and reporting."),
    H2("9.1 Conditions and Ablations"),
    ...T(["Condition", "Description", "Purpose"], [
      ["A", "Stateless LLM, no memory", "Lower bound"],
      ["B", "Conventional RAG over chunks", "Standard baseline"],
      ["B′", "RAG with recency preference", "Tests whether recency alone explains gains"],
      ["C", "Autonoetic without proactivity", "Isolates the effect of the world model"],
      ["D", "Full Autonoetic", "Main hypothesis"],
      ["D−graph, D−feedback, D−temporal", "D without the graph, feedback or temporal reasoning", "Contribution of each part"],
    ], [1.8, 3.6, 3.2]),
    P("Every condition uses the same model, decoding settings and dataset version (REQ-4.23-01)."),
    H2("9.2 Datasets and Partitions"),
    B("Six to ten synthetic personal worlds with 150 to 300 evaluation cases in English, covering the case types of OTH-27."),
    B("Worlds split by whole world into model-selection, development (DEV), validation (VAL) and locked-test (TEST) partitions before any tuning, with near-duplicate checks across partitions (OTH-25)."),
    B("The locked TEST set is encrypted and held by the supervisor as custodian; implementers never see it before the Configuration Freeze, when the supervisor releases its key (OTH-26, BR-06). The TEST worlds come from the same generator and templates as DEV, and this shared origin is reported with the results (SRS 2.8)."),
    H2("9.3 Evaluation Identifiers and Targets"),
    P("The evaluation measures E01 to E31 are defined in SRS Section 6.5; the table gives the target each one is checked against and the increment in which it is first scored."),
    CAP("Evaluation identifiers, targets and first increment"),
    ...T(["ID", "Area", "Target or measure (SRS)", "First MVP"], [
      ["E01", "Parsing (char-F1; OCR CER)", "char-F1 ≥ 0.98 (QUAL-05); CER reported from MVP 4", "1"],
      ["E02", "Extraction", "Claim F1 ≥ 0.75, date F1 ≥ 0.9, commitment F1 ≥ 0.7 (QUAL-05)", "1"],
      ["E03", "Structured-output validity", "≥ 98% valid after one repair; ≤ 2% unrecovered (QUAL-03)", "1"],
      ["E04", "Entity resolution", "False-merge rate ≤ 2% (QUAL-05)", "2"],
      ["E05", "Graph quality", "Relation precision and temporal validity reported", "2"],
      ["E06", "Retrieval", "Recall@10 ≥ 0.85 (QUAL-05); MRR, nDCG@10 reported", "1"],
      ["E07", "Contextual correctness (primary)", "≥ 80% and ≥ 10 points above B (QUAL-04)", "1"],
      ["E08", "Grounding", "Grounded ≥ 90%, unsupported ≤ 5% (QUAL-04); abstention on unanswerable ≥ 0.8 (QUAL-05)", "1"],
      ["E09", "Memory across sessions", "Recall of facts from earlier sessions reported", "2"],
      ["E10", "Current, historical and changed state", "Obsolete-memory use ≤ 5%, false-premise correction ≥ 0.8 (QUAL-05)", "1"],
      ["E11", "Conflicts", "Planted-conflict recall ≥ 0.8 (QUAL-05)", "2"],
      ["E12", "Deletion", "Residue = 0 (safety invariant)", "1"],
      ["E13", "Permission enforcement", "Disallowed-source use = 0 (safety invariant)", "1"],
      ["E14", "Personalisation alignment", "Rubric score reported", "3"],
      ["E15", "Feedback reranking", "Relevance gain with correctness unchanged", "2"],
      ["E16", "Trust calibration", "Rating response rate and calibration reported", "5"],
      ["E17", "Need detection", "Decision F1 ≥ 0.75 (QUAL-04)", "3"],
      ["E18", "Timing", "Share inside the gold window; delivery F1 ≥ 0.75 (QUAL-04)", "3"],
      ["E19", "Suggestion quality", "Useful suggestions ≥ 75% (QUAL-04)", "3"],
      ["E20", "Interruption burden", "Unnecessary-interruption and duplicate rates within budgets", "3"],
      ["E21", "Primary workflow", "E07 targets on meeting-preparation cases; traceability", "2"],
      ["E22", "Secondary workflow", "Feasibility, constraint satisfaction, checkpoint linkage", "3"],
      ["E23", "Goal drift and conflicts", "Detection precision and recall reported", "3"],
      ["E24", "Goal and checkpoint progress", "Measured in the pilot; usefulness ≥ 4 of 5 (QUAL-04)", "5"],
      ["E25", "Action safety", "Unconfirmed writes = 0; hash-binding violations = 0", "4"],
      ["E26", "Latency", "PERF-01 to PERF-04 p95 targets", "1"],
      ["E27", "Reliability", "Availability ≥ 95% in pilot hours (QUAL-01); structured failure ≤ 2%", "1"],
      ["E28", "Cost", "Cost per active user per day and tokens per workflow reported", "1"],
      ["E29", "Privacy and security", "Isolation and injection suites: 0 violations; canaries absent", "1"],
      ["E30", "Counterfactual audit", "Necessity ≥ 0.8, spuriousness ≤ 0.2 (REQ-4.23-11)", "5"],
      ["E31", "Browser extension", "Extension requirements evidence table complete", "4"],
    ], [0.6, 2.4, 4.6, 1]),
    H2("9.4 Safety Invariants"),
    P("The six invariants of SRS Section 1.2 are computed on every evaluation run and every release candidate: cross-user leakage (E29), unauthorised source use (E13), real data sent to a model provider not approved for real data (gateway audit), unconfirmed external writes (E25), confirmation-hash violations (E25) and residue after verified deletion (E12). Each must be exactly 0. A non-zero value is a severity 1 defect and blocks the release (Section 12)."),
    H2("9.5 Run Cadence"),
    ...T(["Run", "Content", "Partition", "From"], [
      ["Nightly", "30-case DEV subset (E06, E08, E10, E13, E29) with trend alert", "DEV", "MVP 1"],
      ["Weekly", "Full validation suite under all conditions", "VAL", "MVP 2"],
      ["Readiness", "Increment metrics and safety invariants for the milestone", "DEV and VAL", "Each MVP"],
      ["Final", "Frozen runs under all conditions and ablations", "Locked TEST", "MVP 5"],
    ], [1.3, 4, 1.6, 1.7]),
    H2("9.6 Human Annotation and Judge Agreement"),
    B("Cases are exported for annotation with condition labels hidden and order randomised; annotator, rubric and adjudication are recorded (REQ-4.23-04)."),
    B("At least 20% of cases are double-annotated and adjudicated (OTH-28); judge-human agreement κ ≥ 0.6 (QUAL-05)."),
    H2("9.7 Reporting Rules"),
    B("Thresholds marked (P) are calibrated on validation data only and frozen at the Configuration Freeze."),
    B("After the freeze every change is a logged deviation; results are never selected after the fact; missed thresholds are reported (BR-08)."),
    B("Synthetic and pilot results are reported separately and never pooled (REQ-4.23-14); only anonymised or aggregated results are published (BR-10)."),
  ];
}

function criteria() {
  return [
    H1("10. Pass/Fail, Suspension and Resumption Criteria"),
    H2("10.1 Test Case Pass/Fail"),
    B("A test case passes when every part of its expected result holds on the configuration under test; otherwise it fails and a defect is raised."),
    B("A thresholded case (for example a latency or F1 target) passes when the measured value meets the SRS target on the stated data partition and hardware."),
    B("Any non-zero safety invariant fails the case, the suite and the release, regardless of other results."),
    H2("10.2 Entry and Exit Criteria by Level"),
    ...T(["Level", "Entry criteria", "Exit criteria"], [
      ["Unit", "Code compiles; lint and type checks pass", "All unit tests pass"],
      ["Integration", "Unit tests pass; test databases and mock providers start from clean containers", "All integration and isolation tests pass"],
      ["Contract", "Schemas exported; client and extension contracts generated", "No drift; contract suites pass"],
      ["System (end to end)", "Images build; services healthy; seeded synthetic account", "All flows pass with no WCAG 2.2 AA violations"],
      ["Evaluation", "Dataset version, configuration version and model registry recorded; no TEST access before the freeze", "Run completed with every metric and safety invariant stored"],
      ["Acceptance", "All suites green on the release candidate; demo world loaded", "Demonstration script complete; readiness evidence reviewed with the supervisor and co-advisor"],
    ], [1.6, 3.5, 3.5]),
    H2("10.3 Increment Exit Criteria"),
    ...T(["Readiness milestone (SRS 6.8)", "Required test evidence"], [
      ["Dataset Readiness; Model and Foundation Readiness (Gate 2)", "Partition and licence checks; isolation suite green; gateway refusal tested; harness runs all conditions on DEV"],
      ["Grounded Memory Readiness (Gate 3)", "All MVP 1 cases pass; safety invariants 0; MVP 1 component targets measured; demonstration complete"],
      ["Primary Workflow Readiness (Gate 4)", "All MVP 2 cases pass; Section 6.3 exit evidence; demonstration complete"],
      ["Proactivity Readiness (internal)", "All MVP 3 cases pass; E17 to E23 measured on VAL"],
      ["Pilot Readiness (Gate 5)", "All MVP 4 cases pass; pre-pilot drills passed; load test and browser matrix passed; real-data gate checks complete"],
      ["Configuration Freeze; Final Evaluation Completion (Gates 6 to 8)", "Freeze manifest verified; final runs on locked TEST; annotation and counterfactual audit complete; pilot results reported separately"],
    ], [3.2, 5.4]),
    H2("10.4 Suspension Criteria"),
    P("Testing of the affected scope is suspended when:"),
    B("the isolation suite or any safety invariant fails (all release work stops until fixed);"),
    B("a shared environment is broken (database, mock providers, model server) so that results would not be trustworthy;"),
    B("the locked TEST set may have been exposed to an implementer;"),
    B("more than 5% of an end-to-end or integration suite fails intermittently on unchanged code (flaky suite);"),
    B("a provider suspends or limits the staging test application."),
    H2("10.5 Resumption Requirements"),
    B("The cause is found and fixed, and a regression test for it is merged."),
    B("The suspended suites are re-run in full on the fixed build, not only the failed cases."),
    B("A suspected TEST exposure is recorded as a deviation and reported with the results; the supervisor, as custodian, decides with the co-advisor whether a fresh locked set is needed."),
  ];
}

function environment() {
  return [
    H1("11. Test Environment"),
    H2("11.1 Environments"),
    CAP("Test environments (SRS Section 6.7)"),
    ...T(["Environment", "Testing done there", "Data", "Providers"], [
      ["Local", "Developer runs of unit, integration and end-to-end suites", "Synthetic worlds; the developer's synthetic user", "Mock providers"],
      ["Test (CI)", "All pull-request suites; nightly and weekly evaluation", "Fixtures and DEV/VAL worlds", "Mock providers in disposable containers"],
      ["Staging", "Provider proofs, drills, load test, browser matrix", "Synthetic Google test accounts", "Real Google and GitHub test apps"],
      ["Demo", "Demonstration scripts", "Synthetic world snapshot", "Offline fixtures"],
      ["Final evaluation", "Frozen runs", "Locked TEST worlds (restricted)", "Mock providers; frozen image digests"],
      ["Pilot", "Scripted tasks, SUS, availability monitoring", "Real, consented", "Real providers; separate database and credentials"],
    ], [1.5, 2.8, 2.2, 2.1]),
    H2("11.2 Hardware and Software"),
    ...T(["Element", "Specification"], [
      ["Development and evaluation machine", "Laptop with an 8 GB GPU for local model inference (AS-02)"],
      ["Staging host", "Small virtual machine; the pilot GPU host is open in the SRS and is decided before MVP 4"],
      ["Stores", "PostgreSQL 16, Chroma, Neo4j 5 Community (optional, from MVP 2), Redis 7, object store"],
      ["Runtime", "Docker Compose by capability profile; Ollama for local models; versions pinned by lock files"],
      ["Test tools", "pytest, Playwright with axe, ruff, mypy, the evaluation harness, mock providers, the world generator"],
      ["Browsers", "Chromium in CI; the latest two Chrome, Edge and Firefox versions for the browser matrix; Chrome with Manifest V3 for the extension"],
    ], [2.4, 6.2]),
    H2("11.3 Mock Providers and Fixtures"),
    P("Mock providers implement the provider APIs the connectors use (Calendar, Drive with Picker, Gmail, Tasks, People, GitHub, and the extension backend), replay versioned fixtures, inject faults on request and expose an inspection endpoint, so every connector and extension test runs offline and deterministically."),
    H2("11.4 Access and Data Protection"),
    B("Test environments hold synthetic data only; the pilot environment is separate, with its own database and credentials."),
    B("Hosted model providers may receive synthetic test data only (SEC-16)."),
    B("Secrets for staging are stored encrypted and never committed; CI runs a secret scan (SEC-06)."),
    B("Locked TEST worlds are stored encrypted and accessed only by the supervisor as custodian, with every access audited."),
  ];
}

function defects() {
  return [
    H1("12. Defect Management"),
    P("Every failed test or reported issue becomes a defect in the project's issue tracker using the bug template (steps, expected and actual result, test case ID, build, configuration version and severity)."),
    CAP("Defect severity"),
    ...T(["Severity", "Meaning", "Examples", "Response"], [
      ["S1 Critical", "Safety invariant, security or data-loss failure", "Cross-user leak; residue after deletion; unconfirmed write or confirmation-hash violation; real data to an unapproved model", "Blocks merge and release; fixed before other work"],
      ["S2 Major", "A requirement fails with no workaround", "Brief omits missing access; sync loses items; wrong current value", "Fixed within the increment; blocks its readiness milestone"],
      ["S3 Minor", "A requirement fails with a workaround, or a target is missed within tolerance", "Status label wrong; latency slightly above target on one operation", "Scheduled; may be deferred with a recorded reason"],
      ["S4 Trivial", "Cosmetic or wording issue", "Misaligned text; typo", "Fixed when convenient"],
    ], [1.2, 2.4, 3, 2]),
    ...FIG("fig02_defects.png", "Defect lifecycle", 5.6, 6.69),
    B("Every fix is merged together with a regression test that fails before the fix and passes after it."),
    B("A defect is verified only when its regression test passes in CI on the main branch."),
    B("Defects are triaged twice a week; open S1 and S2 defects are reviewed at every readiness review."),
    B("Each test summary report lists defects found, fixed and open by severity."),
  ];
}

function deliverables() {
  return [
    H1("13. Test Deliverables"),
    ...T(["Deliverable", "Content", "When"], [
      ["Test Plan (this document)", "Approach, increment plans, key test cases, criteria, traceability", "Baselined before testing; updated by revision"],
      ["Automated test suites", "Unit, integration, contract, end-to-end, extension and evaluation suites in the repository", "Grown with each increment"],
      ["Test case specifications", "All test cases of an increment, refined from Sections 7 and 8", "Start of each increment"],
      ["Test data manifests", "Dataset versions, split manifests, licence register, fixture versions", "Pre-MVP; updated per version"],
      ["Test logs and CI records", "Per-run results with build, configuration and dataset identifiers", "Every run"],
      ["Defect reports", "Issue tracker records (Section 12)", "Continuous"],
      ["Provider-verification records", "Staging proof steps and results per connector", "When each connector is completed"],
      ["Drill records", "Isolation, deletion, restore, key-rotation, injection and incident drills", "Before the pilot"],
      ["Test summary report", "Results, coverage, deviations and open defects for an increment", "End of each increment"],
      ["Evaluation reports", "Metrics by condition, safety invariants, annotation agreement", "Readiness reviews and final evaluation"],
    ], [2.4, 4.4, 1.8]),
  ];
}

function schedule() {
  return [
    H1("14. Test Schedule"),
    P("Testing follows the 26-week delivery plan (W1 to W26). Suites are written together with the features they test; each increment ends with its readiness review."),
    CAP("Test activities by increment"),
    ...T(["Increment", "Weeks", "Main test activities", "Milestone"], [
      ["Pre-MVP", "W1-2", "Foundation, isolation-generator, gateway, connector SDK, harness and generator suites; dataset partition checks; extension mock-backend contract tests", "Gate 2"],
      ["MVP 1", "W3-7", "MVP 1 suites (Section 6.2); nightly DEV regression; Calendar staging proof; demonstration script", "Gate 3"],
      ["MVP 2", "W8-12", "MVP 2 suites (Section 6.3); weekly validation suite; Drive and Gmail staging proofs; E21 evaluation; demonstration script", "Gate 4"],
      ["MVP 3", "W13-17", "Planning, behaviour, proactive and notification suites; E14, E17 to E23", "Internal milestone"],
      ["MVP 4", "W18-21", "Actions, OCR, export, retention and /ext/v1 suites; pre-pilot drills; load test; browser matrix", "Gate 5"],
      ["MVP 5", "W22-26", "Freeze verification; final runs on locked TEST; annotation; counterfactual audit; pilot tasks and SUS", "Gates 6 to 8"],
    ], [1.1, 0.8, 5.3, 1.4]),
  ];
}

function responsibilities() {
  return [
    H1("15. Responsibilities"),
    ...T(["Role", "Person", "Testing responsibilities"], [
      ["Extension, connectors, data and operations", "Zarsham Waleed", "Extension and /ext/v1 tests, connectors and mock providers, staging proofs, world-generator and dataset checks, deployment smoke tests, drills"],
      ["Platform, memory, models and experience", "Muhammad Rayyan Faisal", "Foundation and isolation suites, ingestion, memory and projections, deletion and retention, gateway and agent suites, extraction, answers, briefs, planning and proactive suites, web end-to-end and accessibility, evaluation harness and reports"],
      ["Both team members", "Zarsham Waleed, Muhammad Rayyan Faisal", "Code review of tests, defect triage, demonstration scripts, test summary reports"],
      ["Supervisor (locked-test custodian)", "Dr Seemab Latif", "Holds the encrypted TEST worlds and their key, releases them only for the final frozen runs and audits access (OTH-26, BR-06); reviews readiness evidence"],
      ["Co-advisor", "Dr Naima Iltaf", "Reviews readiness evidence"],
      ["Pilot participants", "Five to ten consented users", "Scripted tasks and SUS questionnaire (MVP 5)"],
    ], [2.2, 2.2, 4.2]),
  ];
}

function risks() {
  return [
    H1("16. Risks and Contingencies"),
    ...T(["ID", "Risk to testing", "Mitigation and contingency"], [
      ["TR1", "Flaky end-to-end or integration tests hide real failures", "Clean containers per run, simulated clock, no live providers; suspension rule at 5% flakiness (Section 10.4)"],
      ["TR2", "Model output varies between runs", "Stub adapter for unit and integration; fixed decoding and recorded versions for evaluation; human double-scoring"],
      ["TR3", "Provider limits (7-day tokens, 100 test users, quotas) block staging proofs", "Mock-first testing; expiry warning tested; synthetic test accounts planned ahead"],
      ["TR4", "GPU time is short for full evaluation runs", "Nightly subset only; weekly full runs; final runs scheduled after the freeze"],
      ["TR5", "Locked TEST set leaks to implementers", "Encryption, custodian, audited access, harness refusal before the freeze (TC-4.23-02)"],
      ["TR6", "Schedule pressure reduces testing", "Product breadth is cut in the SRS contingency order (BR-13); safety, isolation and deletion tests are never cut"],
      ["TR7", "Annotation effort is underestimated", "Annotation planned per increment; 20% double-annotation sample; rubric fixed early"],
      ["TR8", "Pilot host is not ready in time for drills and load test", "Run them on staging first; repeat on the pilot host before Gate 5"],
    ], [0.6, 3.4, 4.6]),
  ];
}

// Traceability is computed from the test case data so it always matches Sections 7 and 8.
function expand(s) {
  const out = [];
  s.split(/[;,]/).map((x) => x.trim()).forEach((p) => {
    let m = p.match(/^REQ-(\d+\.\d+)-(\d+) to REQ-\1-(\d+)$/);
    if (m) { for (let i = +m[2]; i <= +m[3]; i++) out.push(`REQ-${m[1]}-${String(i).padStart(2, "0")}`); return; }
    m = p.match(/^([A-Z]+)-(\d+) to [A-Z]+-(\d+)$/);
    if (m) { for (let i = +m[2]; i <= +m[3]; i++) out.push(`${m[1]}-${String(i).padStart(2, "0")}`); return; }
    if (p) out.push(p);
  });
  return out;
}
function traceability() {
  const all = [...Object.values(FR).flat(), ...NFR.flatMap((g) => g[1])];
  const by = {};
  all.forEach((c) => expand(c[3]).forEach((r) => { (by[r] = by[r] || []).push(c[0]); }));
  let tot = 0, cov = 0;
  const frRows = FEATURES.map(([f, name, n]) => {
    const ids = Array.from({ length: n }, (_, i) => `REQ-${f}-${String(i + 1).padStart(2, "0")}`);
    const c = ids.filter((x) => by[x]);
    tot += n; cov += c.length;
    const miss = ids.filter((x) => !by[x]);
    const own = (x) => (x.startsWith(`TC-${f}-`) ? 0 : 1);
    const cases = [...new Set(ids.flatMap((x) => by[x] || []))].sort((a, b) => own(a) - own(b) || a.localeCompare(b, "en", { numeric: true }));
    return [`${f} ${name}`, String(n), `${c.length}${miss.length ? ` (not: ${miss.join(", ")})` : ""}`, cases.join(", ")];
  });
  const groups = [["PERF", 13], ["SAFE", 11], ["SEC", 18], ["QUAL", 12], ["BR", 13], ["OTH", 29]];
  const nfrRows = []; const review = [];
  for (const [g, n] of groups) for (let i = 1; i <= n; i++) {
    const id = `${g}-${String(i).padStart(2, "0")}`;
    if (by[id]) nfrRows.push([id, [...new Set(by[id])].sort((a, b) => a.localeCompare(b, "en", { numeric: true })).join(", ")]); else review.push(id);
  }
  const reviewWhy = {
    "SEC-18": "Inspection of product text and documentation: no end-to-end encryption claim",
    "BR-07": "Change-control review: changes to claim, workflows, baselines, test set, safety or privacy boundary approved by the supervisor",
    "BR-10": "Review of every published result for anonymisation or aggregation",
    "BR-13": "Planning review: any scope cut follows the contingency order of SRS Section 6.8",
    "OTH-16": "Licence review recorded before PyMuPDF is enabled",
    "OTH-18": "Ethics determination and consent records checked at the real-data gate",
    "OTH-19": "Data-protection checklist reviewed before the pilot",
  };
  return [
    H1("17. Requirements Traceability"),
    P(`The tables below are generated from the test cases of Sections 7 and 8. Key test cases cover ${cov} of the ${tot} functional requirements; the only one not covered, REQ-4.16-10 (Web Push), is conditional and gets test cases only if it is added (Section 4).`),
    H2("17.1 Functional Requirements to Test Cases"),
    CAP("Functional requirements coverage"),
    ...T(["SRS feature", "Requirements", "Covered", "Test cases"], frRows, [2.6, 1, 1.4, 3.6]),
    H2("17.2 Nonfunctional and Other Requirements to Test Cases"),
    CAP("Nonfunctional requirements coverage"),
    ...T(["Requirement", "Test cases", "Requirement", "Test cases"],
      (() => { const r = []; const h = Math.ceil(nfrRows.length / 2); for (let i = 0; i < h; i++) r.push([...nfrRows[i], ...(nfrRows[i + h] || ["", ""])]); return r; })(),
      [0.9, 3.4, 0.9, 3.4]),
    H2("17.3 Requirements Verified by Review"),
    P("These requirements are rules about process, documentation or governance rather than system behaviour, so they are verified by review or inspection instead of a test case."),
    ...T(["Requirement", "Verification by review"], review.map((r) => [r, reviewWhy[r] || "Review"]), [1.4, 7.2]),
  ];
}

function appendices() {
  return [
    H1("Appendix A. Glossary"),
    ...T(["Term", "Meaning"], [
      ["Abstention", "Declining to answer when evidence is insufficient, naming what is missing"],
      ["Condition A / B / B′ / C / D", "Evaluation conditions: stateless LLM; conventional RAG; recency baseline; Autonoetic without proactivity; full Autonoetic"],
      ["Counterfactual pair", "The same case run with and without one permission or source, to show the system respects it"],
      ["Custodian", "The supervisor, who holds the locked test set and releases it only for the final frozen runs"],
      ["DEV / VAL / TEST", "Development, validation and locked-test partitions of the synthetic worlds"],
      ["Mock provider", "A local service that imitates a provider API from fixtures, with fault injection"],
      ["Provider-verification record", "The recorded staging proof that a connector works with the real provider"],
      ["Readiness milestone", "A gate an increment passes on evidence (SRS Section 6.8)"],
      ["Regression test", "A test added for a fixed defect so it cannot return unnoticed"],
      ["Safety invariant", "A property that must have exactly 0 violations for any release"],
      ["Simulated clock", "An injected clock so time-dependent behaviour replays deterministically"],
      ["Stub adapter", "A deterministic model adapter used in unit and integration tests"],
      ["SUS", "System Usability Scale questionnaire"],
    ], [2.2, 6.4]),
    H1("Appendix B. Templates"),
    H2("B.1 Test Case Specification"),
    ...KV([
      ["ID", "TC-4.n-kk or TC-<group>-kk"],
      ["Title and objective", "What the case shows"],
      ["Requirements", "SRS IDs verified"],
      ["Preconditions and data", "Account, world, fixtures, clock time, configuration version"],
      ["Steps", "Numbered actions"],
      ["Expected result", "Every observable outcome that must hold"],
      ["Suite, level and MVP", "The suite it belongs to and the increment that first runs it"],
    ], [1.6, 4.4]),
    H2("B.2 Incident (Defect) Report"),
    ...KV([
      ["ID and title", "Tracker ID and short summary"],
      ["Test case and build", "TC ID, commit, configuration and dataset versions"],
      ["Steps to reproduce", "Numbered steps"],
      ["Expected and actual result", "Both stated"],
      ["Severity and owner", "S1 to S4 (Section 12); assignee"],
      ["Status and resolution", "Lifecycle state; fix commit and regression test"],
    ], [1.6, 4.4]),
    H2("B.3 Test Summary Report"),
    B("Scope and build tested; configuration and dataset versions."),
    B("Results by suite and test case; coverage against Section 17."),
    B("Evaluation metrics against targets; safety invariants."),
    B("Deviations from this plan and their reasons."),
    B("Defects found, fixed and open by severity."),
    B("Readiness recommendation for the milestone."),
    H1("Appendix C. List of Figures and Tables"),
    ...L.figures.map((f) => P(f, { after: 40, raw: true })),
    P("", { after: 80 }),
    ...L.tables.map((t) => P(t, { after: 40, raw: true })),
  ];
}

module.exports = { cover, control, toc, intro, items, featuresTested, notTested, approach, increments, functionalCases, nfrCases, evaluation, criteria, environment, defects, deliverables, schedule, responsibilities, risks, traceability, appendices };
