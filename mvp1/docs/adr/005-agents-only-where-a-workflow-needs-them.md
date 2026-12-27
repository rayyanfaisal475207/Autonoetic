# 005 — Agents only where a workflow needs them (D-07)

| Field | Value |
|---|---|
| Status | **Accepted** 2026-12-04 (Gate 1, D-07, option b) |
| Date | 2026-12-04 |
| Deciders | rayyanfaisal475207 (repository owner) |
| Workstream | Intelligence / Platform |
| Related | Spec §10.4–10.5, §20.3; implementation plan, product principle 4 and P-5, "Agent Architecture and LangGraph States"; `mvp1/README.md` §2.1 (D-07), §4 A4; ADR 004 |

## Context

- **The plan and the spec disagreed.** The plan's product principle 4 fixed "exactly three reasoning agents" (Orchestrator, Memory Agent, Planning Agent) as a Must Have. The spec (§10.4–10.5, §20.3) makes deterministic services the default, and uses LangGraph only for bounded workflows that need it.
- **MVP 1 already took the deterministic route (A4).** Its answer path is a typed pipeline of node functions: plan, retrieve, revalidate, fuse, package, sufficiency, generate, ground, regenerate. Each step calls the model where it needs to, and it meets its retrieval and grounding targets on the DEV worlds.
- **Real uploads vary without limit.** Long formal documents, minute sheets, notes and tables all arrive, so understanding them can't rely on a hand-written rule per format. Scalability matters at two levels: volume (thousands of documents per user) and capability (open-ended tasks).

## Decision

**Option (b): up to three agents (Orchestrator, Memory, Planning), each added only when a workflow needs stateful branching, approvals or resume, and justified at its MVP. Everything else is a deterministic service, which may call the model inside fixed steps.**

The rule for every new workflow:

> **If the steps are known in advance, it is a pipeline, even if some steps call the model.
> If the model must decide the next step, it is an agent.**

Applied to Autonoetic:

| Work | Form | Why |
|---|---|---|
| Upload, parse, chunk, extract, verify, store, project, delete | **Pipeline** (workers) | The same steps for every document. Scales by adding workers; retryable, cacheable and replayable, at a known cost per document. **Never an agent on the ingestion path.** |
| Understanding a document (what it decides, who owns which action, what is due) | **A model step in the pipeline** | Document-type profiles (minutes, syllabus, contract, notes, email, report) guide one extraction call into the same verified schema. A new document type adds a profile and evaluation cases, not a code path. |
| Verification (quotes exist in the text, dates parse, schema valid, permissions, grounding) | **Deterministic** | The model proposes; code verifies. |
| Answering a question: retrieve, check evidence, answer, ground | **Pipeline** | The MVP 1 path. Fixed steps. |
| A chat turn that may need to clarify, look further or ask for approval | **Orchestrator agent**, from MVP 2–3 | The next step depends on what it finds. |
| Sources disagree and the deterministic rules can't settle it | **Memory agent**, from MVP 2 | Runs only when a conflict is flagged, never on every document. |
| Goals, plans, tasks, and actions that need confirmation | **Planning agent**, from MVP 3–4 | Multi-step, stateful, resumable. |

Each agent is introduced in the MVP whose workflow needs it, with that workflow named as its justification. Agents have step, time and retry limits, use only allow-listed deterministic tools, and never write canonical data. The plan's boundary rules (no canonical writes, `AuthContext` immutable, policy enforced by code) are unchanged.

## Alternatives considered

| Option | Why not chosen |
|---|---|
| (a) Amend the spec to three fixed bounded agents | Agents with nothing to decide would add latency, cost and non-determinism to fixed workflows, and the spec treats a fixed agent architecture as superseded (§20.3) |
| Agents everywhere, including ingestion | Per-document loops of unknown length and cost don't scale to thousands of uploads, and they make results hard to replay and evaluate |
| Hand-written rules for each document format | Doesn't scale to the variety of real uploads; meaning belongs in the model step, and only structure in code |

## Consequences

- **Easier:** ingestion scales horizontally at a predictable cost; evaluation replays stay deterministic; the MVP 1 pipeline needs no rewrite. Its node functions can be wired into LangGraph when an agent needs them (A4).
- **Harder:** each agent must be justified by a named workflow in its MVP, so "three agents" is a ceiling, not a target.
- **To test:** an agent's step, time and retry limits; that it can't route around policy nodes; its cost and latency per turn (E26, E28); and evaluation against the pipeline-only baseline on the same cases.
- **LangGraph not added yet (MVP2 8, 2026-12-13).** The guardrails every agent reuses (role registry, allow-lists, immutable context, run and delegation limits, durable checkpoints with resume) are built in `autonoetic/agents/` without `langgraph`. Reasons: no MVP 2 workflow starts an agent, so the dependency would ship unused; LangGraph's PostgreSQL saver creates and migrates its own tables outside Alembic, with no `user_id`, row-level security or isolation-suite coverage, which every tenant table here must have; and it brings `langchain-core` and its tree into a lock file the team keeps small. Instead, `agent_checkpoints` (migration `0034_agent_runs`) is RLS-protected and append-only, and the store's `put` / `latest` / `history` are shaped like LangGraph's `BaseCheckpointSaver` (`thread_id` = run ID, `checkpoint_id` = `seq`). The first workflow that needs LangGraph adds it, pinned exactly and with its licence checked, with a saver over that table.
- **LangGraph added (MVP3 M3-08, 2026-12-27).** The Planning Agent is the first workflow that needs it: it branches on what it finds, waits for the user's decision on every proposed session, and that wait outlives requests and worker restarts. `langgraph==1.3.6` is pinned exactly; its tree's licences are on the allow-list except `meteorjson` (MPL-2.0 AND (Apache-2.0 OR MIT), waived in `security/osv-scanner.toml` like `orjson`). LangGraph's own PostgreSQL saver is not used: `autonoetic/agents/graph_saver.py` is a `BaseCheckpointSaver` over `agent_checkpoints`, so checkpoints keep RLS, the append-only trigger and the isolation suite. The steps are still fixed nodes (known steps are a pipeline); the one model call proposes milestones. See `docs/operations/planning-agent.md`.
- **Documents to align:** the plan's product principle 4 and P-5 now read "up to three agents" with this rule. The agent architecture section keeps the three roles as the ceiling, each built in the MVP that needs it.
