// Sections 6 to 9.
const L = require("./lib");
const { P, H1, H2, H3, B, Note, T, KV, FIG, CAP } = L;

function s6() {
  return [
    H1("6. Interface Design"),
    H2("6.1 User Interface Design"),
    P("The web app follows the wireframes accepted on 3 Dec 2026 (decision E-03). Design rules: every answer shows its citations inline and opens the evidence inspector; every remembered item shows where it came from, when it is valid and how to correct or delete it; demo data is always bannered; suggestions show why they appeared and how to get fewer."),
    ...FIG("fig18_ui_map.png", "Screen map and navigation (built screens solid, planned dashed)"),
    CAP("Screens"),
    ...T(["Screen", "Purpose", "Key elements", "Status"], [
      ["Register / Sign-in", "Account and session", "Email, password, consent step", "[Built]"],
      ["Overview", "Today at a glance", "Upcoming events, current suggestion, ingestion status", "[Built]"],
      ["Chat", "Grounded Q&A", "Streaming answer, citation chips, abstention with missing slots, feedback", "[Built]"],
      ["Memory + Fact detail", "Inspect and control memory", "Facts with status, version history, evidence, correct, delete, confirm", "[Built]"],
      ["Documents", "Upload and track", "Drag-drop, progress (job.progress), versions, delete", "[Built]"],
      ["Calendar", "Connected calendars", "Events, calendar selection, sync status, reauthorise", "[Built]"],
      ["Suggestions", "Proactive cards", "Card with why, evidence, Suggest now, Fewer suggestions, history", "[Built] v0"],
      ["Sources / Settings", "Control", "Per-purpose permissions, disconnect, consents, budgets and modes", "[Built]"],
      ["Evaluation", "Evaluator-only", "Latest run per condition and metric", "[Built]"],
      ["Briefs, Goals, People, Actions, Notifications", "MVP 2 to MVP 4 workflows", "Meeting brief, plan proposals, entity merge review, action confirmation", "[Planned]"],
    ], [1.8, 1.7, 3.8, 1.2]),
    P("Accessibility target: WCAG 2.1 AA for colour contrast, keyboard navigation and focus order (shadcn/ui primitives are built on Radix with ARIA support); checked by the Playwright end-to-end and accessibility job in CI."),

    H2("6.2 External Interfaces"),
    CAP("External interfaces"),
    ...T(["Interface", "Protocol / auth", "Data exchanged", "Status"], [
      ["Google Calendar API v3", "HTTPS, OAuth 2 (PKCE, offline access), sync tokens", "Calendars, events (read); create/update in MVP 4", "[Built] read"],
      ["Google Drive / Docs API", "OAuth 2, changes feed", "Files the user selects, revisions", "[Planned MVP 2]"],
      ["Gmail API", "OAuth 2, history id; .eml upload alternative", "Messages from allowed labels only", "[Planned MVP 2]"],
      ["GitHub API", "OAuth app / fine-grained token", "Issues, PRs, commits for chosen repos", "[Planned MVP 3]"],
      ["Ollama", "HTTP on localhost / compose network", "Prompts, structured outputs, embeddings", "[Built]"],
      ["Hosted model APIs", "HTTPS, API key in secrets", "Synthetic data only (ADR 004)", "[Built] adapter, policy-gated"],
      ["Browser extension /ext/v1", "Bearer token from device registration, version negotiation", "Approved page events, rules sync", "[Planned MVP 4]"],
      ["Mock providers", "Local HTTP", "Deterministic Calendar (and later Drive, Gmail) fixtures", "[Built] Calendar"],
    ], [2, 2.6, 2.8, 1.2]),
    H2("6.3 Internal APIs"),
    P("All endpoints are under /api/v1: JSON bodies, cookie session and RFC 9457 problem+json errors."),
    CAP("Internal REST API (built)"),
    ...T(["Endpoint", "Method", "Request", "Response", "Purpose"], [
      ["/auth/register, /auth/login, /auth/logout", "POST", "email, password", "session cookie", "Accounts and sessions"],
      ["/me, /profile, /sessions/{id}/revoke", "GET/PUT/POST", "profile fields", "user, profile", "Profile and session control"],
      ["/consents", "GET/POST", "purpose, granted", "consent list", "Consent per purpose"],
      ["/sources, /sources/{id}/permissions", "GET/POST/PUT", "purpose, allow/deny", "source, permissions", "Sources and per-purpose permission"],
      ["/documents", "POST/GET/DELETE", "multipart file", "document, versions, status", "Upload, list, delete"],
      ["/documents/{id}/events", "GET (SSE)", "-", "job.progress", "Ingestion progress"],
      ["/connections/google/start, /callback", "GET", "-", "redirect, account", "OAuth connection"],
      ["/connections/{id}/sync, /reauthorize, /disconnect, /calendars", "POST/PUT", "choice (keep, exclude, delete)", "status", "Connection lifecycle"],
      ["/calendar/events", "GET", "range", "events", "Synced events"],
      ["/memory/facts, /memory/facts/{id}", "GET/DELETE", "filters", "facts with versions and evidence", "Memory view and delete"],
      ["/memory/corrections", "POST", "fact_id, new value", "new version", "User correction"],
      ["/memory/commitments, /memory/confirmations/{id}/confirm|reject", "GET/POST", "-", "commitment, confirmation", "Commitments and confirmations"],
      ["/chat/sessions, /chat/sessions/{id}/messages", "POST (SSE)", "question", "run.*, answer.*", "Grounded chat"],
      ["/evidence/{kind}/{ref}", "GET", "-", "quote, location, source", "Evidence inspector"],
      ["/feedback", "POST", "target, typed feedback", "feedback event", "Typed feedback"],
      ["/suggestions/current, /suggest-now, /fewer", "GET/POST", "-", "suggestion", "Proactive cards"],
      ["/deletions", "GET", "-", "requests and verification", "Deletion status"],
      ["/eval/runs", "GET", "-", "runs, metrics", "Evaluator view (role-gated)"],
      ["/health", "GET", "-", "component health", "Liveness and readiness"],
    ], [2.8, 1.1, 1.5, 1.8, 1.6]),
    P("Planned additions: /briefs (MVP 2), /entities/{id}/merge and /unmerge (MVP 2), /conflicts (MVP 2), /why and /why-not explanations (MVP 2), /goals and /plans (MVP 3), /notifications and /observations (MVP 3), /actions (MVP 4), /export (MVP 3), /ext/v1 (MVP 4)."),
    H3("6.3.1 SSE events"),
    ...T(["Event", "Payload"], [
      ["run.started", "run_id, workflow"],
      ["run.status", "stage: retrieving, checking_evidence, generating, verifying"],
      ["answer.delta / answer.citation", "text / claim_index, evidence_id"],
      ["answer.completed", "message_id, grounding: pass | partial"],
      ["answer.abstained", "reason_code, missing_slots"],
      ["run.error", "code, retryable"],
      ["job.progress", "document_id, stage, pct"],
    ], [2.5, 6]),
    H3("6.3.2 Internal event envelope"),
    P("Outbox events carry event_id, event_type (e.g. `document.version_created`, `fact.version_written`, `fact.deleted`, `source.permission_changed`, `calendar.event_synced`), schema version, user_id, aggregate id and version, occurred_at and payload. Consumers are idempotent by (event_id, consumer) and record offsets in consumer_offsets."),
  ];
}

function s7() {
  return [
    H1("9. Security and Privacy Design"),
    H2("7.1 Authentication and Authorization"),
    B("Email and password with argon2id hashing; credentials checked inside SECURITY DEFINER functions so the API role cannot read hashes. Google Sign-In (OpenID Connect) is added in MVP 2 and links to the same account model."),
    B("Server-side sessions with hashed tokens in HttpOnly, Secure, SameSite=Strict cookies (the CSRF defence in MVP 1, ADR 002); revocation per session. An explicit Origin/CSRF-token check is added in MVP 2."),
    B("Roles: `app_rw` (API and workers, RLS enforced), `eval_ro` (evaluation, read-only), `outbox_relay` (outbox only); login roles `autonoetic_api`, `autonoetic_eval`, `autonoetic_relay`. No application role has BYPASSRLS (ADR 002)."),
    B("Authorisation is purpose-based: a source must be permitted for the purpose (chat, suggestions, briefs, evaluation) and consent for that purpose must be active. Evaluator screens are role-gated."),
    H2("7.2 Data Protection"),
    B("Row-Level Security on every user-owned table keyed on `app.user_id`, set per transaction; per-user Chroma collections; revalidation against PostgreSQL before any derived hit is used."),
    B("OAuth tokens and PKCE verifiers encrypted with AES-256-GCM (key id stored for rotation) in a separate `secrets` schema; keys from environment secrets, never in the repository (secret-scan CI job)."),
    B("TLS for all external traffic; local model inference keeps real data inside the deployment. The gateway refuses to send real data to a hosted or unapproved model."),
    B("Deletion nulls content immediately and verifies cleanup in every store; backups follow the same retention and are rotated (7 daily, 4 weekly)."),
    B("Developers have no routine access to raw pilot data; temporary support access needs a purpose, an expiry and an audit record."),
    H2("7.3 Security Controls"),
    B("Input validation via Pydantic; upload MIME sniffing and size limits; parameterised SQL only."),
    B("Untrusted content handling: text from documents, emails and web pages is data, never instructions. Prompts mark retrieved content as quoted evidence; tool allow-lists limit what any agent can call; actions need explicit payload confirmation."),
    B("Rate limits per user and per IP in Redis and login throttling [Planned MVP 2]."),
    B("Append-only, hash-chained audit log; CI isolation job runs cross-user tests against a real PostgreSQL with RLS."),
    B("Pinned dependency versions (uv.lock, package-lock.json), images built in CI, secret scanning; dependency vulnerability scanning added to CI in MVP 2."),
    ...require("./content5").privacy(),
    H2("7.4 Threats and Mitigations"),
    CAP("Threat model (STRIDE-oriented)"),
    ...T(["Threat", "Impact", "Mitigation", "Verified by"], [
      ["Cross-user data leakage (Information disclosure)", "Privacy breach", "RLS, per-user collections, revalidation, no BYPASSRLS roles", "Isolation CI job; invariant = 0"],
      ["Prompt injection in a document or email (Tampering)", "Wrong answer or unwanted action", "Content-as-data prompting, grounding check, tool allow-lists, confirmation for writes", "Injection cases in E-suite"],
      ["Session hijack / CSRF (Spoofing)", "Account takeover", "HttpOnly SameSite=Strict cookies, revocation; CSRF token and rate limits in MVP 2", "API security tests"],
      ["Token theft from database", "Access to user's Google data", "AES-256-GCM encryption, separate schema, least privilege", "Code review, secret scan"],
      ["Deleted data resurfacing", "Broken user trust, legal risk", "Immediate null + tombstones + verified cascade + revalidation", "E12 = 0"],
      ["Real data sent to hosted model", "Privacy breach", "Data-class policy in gateway; hosted only for synthetic", "Gateway policy tests; invariant = 0"],
      ["Unauthorised source use", "Use beyond consent", "Per-purpose permissions + consent in `retrieval_eligibility`", "Invariant = 0"],
      ["Unconfirmed write action", "Unwanted change at provider", "payload_hash confirmation, idempotency, R5 never", "Invariant = 0 (MVP 4)"],
      ["Audit tampering (Repudiation)", "Undetectable misuse", "Append-only table, hash chain, no update grants", "Audit verification test"],
      ["Queue flood / large uploads (DoS)", "Service degradation", "Size limits, rate limits, bounded worker concurrency", "Load test before pilot"],
    ], [2.2, 1.5, 3.2, 1.7]),
  ];
}

function s8() {
  return [
    H1("10. Quality Attributes and Operations"),
    CAP("Quality attribute targets"),
    ...T(["Attribute", "Requirement", "Design strategy", "Current evidence"], [
      ["Performance", "API < 1 s, retrieval < 2 s, first token < 3 s, simple answer < 10 s, complex < 30 s (p95, provisional)", "Bounded pipeline, small quantised model, streaming, caching of plans", "Condition C p50 ≈ 5.5 s, p95 8 to 9.8 s (simple-answer target met; first-token not yet measured separately)"],
      ["Grounding", "Grounded ≥ target; unsupported claims minimal; abstain when insufficient", "Evidence package, sufficiency, per-sentence grounding, one regeneration", "Grounded 95.4% / 97.7%, unsupported 4.6% / 2.3% (DEV)"],
      ["Retrieval quality", "Recall@10 at target", "Dense + lexical fusion, revalidation", "Recall@10 0.917 (DEV, condition C)"],
      ["Scalability", "Pilot users on one machine; worker scale-out", "Stateless API, queue-based workers, per-user collections", "Compose profiles; not load-tested yet"],
      ["Availability", "95% in declared pilot hours; RPO 24 h, RTO 4 h", "Health checks, restart policies, degraded modes, backups", "Health endpoint; restore test pending"],
      ["Security / privacy", "Five safety invariants = 0", "Section 9", "All invariants 0 at mvp1-rc1"],
      ["Maintainability", "Typed contracts, ≥ 1 test per rule, ADRs", "Modular monolith, uv workspace, generated client", "CI gates; 50 backend test modules"],
      ["Reproducibility", "Same config gives same results", "Pinned models and prompts, dataset versions, frozen config before final evaluation", "dataset_versions, config_versions, eval_runs"],
      ["Usability", "Users can inspect, correct, delete within the UI", "Evidence inspector, memory detail, typed feedback", "27/27 demonstration steps passed"],
    ], [1.4, 2.6, 2.4, 2.2]),
    H2("8.1 Performance"),
    P("Latency is dominated by local generation on the 8 GB GPU. Strategies: keep prompts small by packaging only the needed evidence slots; stream tokens; run embedding and extraction on the worker so the read path only generates; limit the pipeline to one regeneration; fall back to the template or abstention instead of waiting. Targets are re-measured and frozen on the final hardware before Gate 6."),
    H2("8.2 Scalability"),
    P("The API is stateless and can run as several replicas behind the web tier; workers scale per queue (ingestion, extraction, embedding, projection, connectors). Projections are partitioned per user. The design target is the pilot population on one host, not internet scale; the spec explicitly claims no commercial scale."),
    H2("8.3 Reliability and Availability"),
    P("The transactional outbox guarantees that a committed change eventually reaches every projection; the reconciler repairs drift; retries use jittered backoff with ≤ 5 attempts then dead letter; connectors keep cursors and resync on cursor loss. Compose restart policies and health checks restart failed services. An offline synthetic demo path keeps the demonstration available without internet."),
    H2("8.4 Maintainability"),
    P("Module ownership follows the component matrix; contracts are typed end to end (Pydantic to OpenAPI to TypeScript); ADRs record decisions; the commit policy, lint, type-check, test, contract-drift, isolation, web, docker-build and secret-scan jobs must pass before merge."),
  ];
}

function s9() {
  return [
    H1("11. Deployment and DevOps"),
    H2("9.1 Deployment Diagram"),
    ...FIG("fig12_deployment.png", "Deployment: development laptop, staging VM and pilot host", 8.4),
    H2("9.2 Environments"),
    CAP("Environments"),
    ...T(["Environment", "Purpose", "Host", "Data", "Status"], [
      ["Development", "Daily work and tests", "Team laptops (RTX 4060 8 GB), Docker Compose", "Synthetic worlds, mock providers", "[Built]"],
      ["CI", "Quality gates on every PR", "GitHub Actions runners with PostgreSQL service", "Fixtures only", "[Built]"],
      ["Staging", "Real Google OAuth checks, demo rehearsal", "Single VM (D-13)", "Test users' own data", "Small VM with a domain (D-13); used 29 Nov 2026 for real Google OAuth"],
      ["Pilot / final evaluation", "Pilot with consenting users; frozen configuration", "Chosen in MVP 4 (GPU host)", "Real data, consented", "[Planned MVP 5]; needs ethics determination"],
    ], [1.5, 2, 2.5, 1.7, 1.6]),
    H2("9.3 Infrastructure Requirements"),
    ...T(["Resource", "Minimum", "Notes"], [
      ["GPU", "NVIDIA 8 GB VRAM (RTX 4060 class)", "Qwen3.5-4B Q4_K_M plus embedder; 9B fallback needs more headroom"],
      ["CPU / RAM", "8 cores / 32 GB", "PostgreSQL, Chroma, workers, Next.js"],
      ["Storage", "100 GB SSD + backups", "Pilot storage 5 GB per user [Provisional]"],
      ["Network", "HTTPS public endpoint for OAuth callback", "Required for Google connectors"],
      ["Software", "Docker Engine + Compose v2, NVIDIA container toolkit, Ollama", "Compose profiles: foundation, memory (+ graph in MVP 2)"],
    ], [1.5, 2.8, 4.2]),
    H2("9.4 CI/CD Pipeline"),
    P("Trunk-based with short-lived branches and pull requests. Every PR runs the jobs below; merges to main are fast-forwarded locally; release candidates are tagged (e.g. mvp1-rc1). A nightly workflow runs the evaluation suite on DEV worlds and stores results in eval_runs."),
    ...T(["Job", "Checks"], [
      ["commit-policy", "Author identity and attribution policy on every new commit"],
      ["python", "ruff lint and format, mypy, pytest for backend, contracts, mock providers, world generator and eval"],
      ["contract-drift", "OpenAPI document matches the generated TypeScript client"],
      ["isolation", "Cross-user RLS tests on real PostgreSQL 16"],
      ["web", "Lint, type-check, component tests, production build, Playwright end-to-end and accessibility (Chromium)"],
      ["docker-build", "All service images build"],
      ["secret-scan", "No secrets in the diff"],
      ["nightly eval", "DEV subset replays of the evaluation conditions; metrics to eval_runs"],
    ], [1.6, 6.9]),
    ...FIG("fig19_ci.png", "CI/CD pipeline and release flow"),
  ];
}

module.exports = { s6, s7, s8, s9 };
