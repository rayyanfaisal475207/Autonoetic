# Autonoetic — MVP 1 Implementation Plan

**Status:** Draft for team review. This is the execution-level plan underneath `docs/04-mvp-roadmap/mvp1.md` (which stays the spec-level source of truth — this file answers "how do we actually build it," not "what did we commit to"). Nothing here changes MoSCoW tiers or MVP scope; if anything below reveals a scope/dependency change, that gets promoted back into `docs/` per the discipline in `docs/README.md`.

**Location note:** deliberately placed at the Autonoetic repo root, not inside `docs/` — this is a working implementation plan, not part of the versioned spec set.

---

## 1. Purpose

MVP 1 has to prove one narrow claim — persistent memory + real personal context beats a stateless chatbot — while also shipping the much larger product/UX surface the team approved (see `docs/CHANGELOG.md`, 2026-08-08 entry, "MVP 1 scope substantially expanded"). This plan exists to make that buildable: it reviews the research already grounding the project, adds new research specific to what MVP 1 needs, specifies the architecture (including upgrades borrowed from two reference chatbot codebases already discussed with the team), plans the demo/test data the pilot needs, and breaks the whole thing into phases and modules with explicit dependencies.

---

## 2. Research Grounding Review (from the Final FYP Document)

Summarizing what's already cited in `Final Documentation/Personal AI World Model - Final FYP Document.docx` (Section 2), specifically the pieces MVP 1 actually draws on:

| Paper / System | Relevance to MVP 1 |
|---|---|
| **Mem0** — Building Production-Ready AI Agents with Scalable Long-Term Memory (arXiv:2504.19413) | The extraction pattern (LLM turns unstructured text into structured facts via entity extraction + relationship generation) is close to exactly what MVP 1's document/calendar extraction needs. Reports 26% recall improvement / 90%+ token savings — directional benchmarks, not guaranteed targets. |
| **Zep** — A Temporal Knowledge Graph Architecture for Agent Memory (arXiv:2501.13956) | Its Graphiti engine's approach to timestamping extracted facts is directly relevant to how MVP 1's facts should be stored so MVP 2's graph can consume them cleanly later — this is the concrete reason MVP 1's schema needs to get fact versioning right from day one (see §4.3 below). |
| **LLM-empowered Knowledge Graph Construction: A Survey** (arXiv:2510.20345) | The "extract-define-canonicalize" pipeline pattern — used to shape MVP 1's extraction step so facts are already graph-ready by MVP 2, without MVP 1 needing to build the graph itself. |
| **Retrieval-Augmented Generation: A Comprehensive Survey** (arXiv:2506.00054) | Reference architecture for MVP 1's RAG pipeline — chunking, retrieval, robustness strategies. |
| **Proactive Agent: Shifting LLM Agents from Reactive Responses to Active Assistance** (arXiv:2410.12361v3) | Formalizes MVP 1's "one proactive suggestion per session" feature as a defensible methodology. |
| **Need Help? Designing Proactive AI Assistants for Programming** (CHI 2025, arXiv:2410.04596) | Timing matters more than content for whether a suggestion helps or annoys; direct basis for MVP 1's suggestion design and the "manual fewer-suggestions override" already in `mvp1.md`. |
| **7 World-Model Sources (JEPA lineage)** | Conceptual grounding only — these are video/robotics self-supervised world models, a different lineage from Autonoetic's personal/relational world model. Two portable ideas: embedding-space quality checks (verify ChromaDB isn't collapsed before building retrieval on it) and masking-to-verify-structure (ancestor of MVP 5's Counterfactual Evidence Auditing, not MVP 1 scope). |

---

## 3. New Research (2025–2026) — filling gaps the original grounding didn't cover

MVP 1 needs two things the original citation set doesn't directly address: how *personal* (not conversational-turn) memory should be structured for graph-readiness, and how to actually generate test/demo data for a personal-memory system before real pilot data exists. New research below, gathered specifically for this plan.

### 3.1 Personal/graph-structured memory architecture

- **Associa** — "Bridging Intuitive Associations and Deliberate Recall: Empowering LLM Personal Assistant with Graph-Structured Long-term Memory" (ACL 2025 Findings, Zhang/Yuan/Jiang) [aclanthology.org/2025.findings-acl.901]. Builds an **event-centric memory graph** and retrieves evidence via two collaborating mechanisms: *Intuitive Association* (extracts evidence-rich subgraphs using Prize-Collecting Steiner Tree optimization) and *Deliberate Recall* (iteratively refines queries for more complete evidence collection). Directly relevant: this is a more current, more personal-assistant-specific version of the Zep/Mem0 pattern already cited, and it's event-centric rather than turn-centric — a better structural fit for Autonoetic's documents+calendar model than a conversation-log-oriented memory design would be. **Actionable for MVP 1:** even without MVP 2's Neo4j graph, MVP 1's Postgres fact schema should store facts as *event/entity-centric* records (not flat conversation turns) so the transition to Associa-style subgraph retrieval in MVP 2 doesn't require a data migration.
- **AdaMem** — "Learning What to Remember for Personalized Long-Horizon LLM Agents" (arXiv:2606.21144). Addresses *what* to persist, not just how — relevant to MVP 1's extraction step deciding which facts are worth storing at all, and a forward-looking reference for MVP 2/5's confidence-decay scoring design.
- **MAGMA / EverMemOS** (Jan 2026) — emerging multi-graph and self-organizing memory-OS architectures. Too recent/early to build against directly, but worth tracking as the field's direction — noted here rather than acted on for MVP 1.

### 3.2 World models — 2026 landscape check

Re-verified the project's naming/scoping argument (`docs/01-problem-solution.md` §1.7) against the current state of the field rather than only what was known when the doc was first written:

- Yann LeCun left Meta in late 2025 to found Advanced Machine Intelligence Labs, built around JEPA (Joint Embedding Predictive Architecture) — predicting in representation space, explicitly *not* an LLM/text-based approach.
- Fei-Fei Li's World Labs raised $1B in early 2026 for "spatial intelligence" — 3D physical-environment world models (their product, Marble, turns a sentence/photo/clip into an explorable 3D environment).
- NVIDIA Cosmos (trained on 20M hours of real-world video) confirms the same physical/spatial-world direction at industry scale.

**Conclusion: this confirms, not weakens, Autonoetic's existing naming decision.** As of 2026, "world model" as a term is even more strongly associated with physical/spatial modeling than when the project doc was first written — the explicit disclaimer in `01-problem-solution.md` §1.7 (Autonoetic borrows the architectural *style*, not the domain) is more necessary now, not less. No change needed to that section; this is a confirmation, recorded here for the record.

### 3.3 Test/demo data methodology for personal-memory systems

- **PersonaBench** (arXiv:2502.20616) — evaluates models on understanding personal information via *synthetic* private user data generated around defined personas. Directly usable pattern for MVP 1's demo/test data (§5 below): generate a synthetic "student persona" with documents, calendar, and a ground-truth Q&A set, rather than inventing test cases ad hoc.
- **MemArena** (arXiv:2608.02613) — an ego-centric benchmark for on-device personal-memory assistants: 50 simulated agent-personas over 15 simulated days, evidence-linked evaluation instances (every test question has a traceable ground-truth answer). This "evidence-linked" pattern is exactly what MVP 1's "≥90% traceable" metric needs a real test set to check against, not just ad hoc sampling.
- **ConvoMem** (arXiv:2511.10523) — a useful caution, not a pattern to copy: for small conversation/document volumes (their finding: under ~150 conversations), heavy RAG machinery may not outperform simpler recency-based retrieval. Relevant to MVP 1's cold-start reality — the team's own pilot data volume will be small initially, so evaluation should include a check that RAG is actually outperforming a naive "most recent document" baseline, not just the stateless-chatbot baseline already planned.

**Sources:** [Associa / ACL Anthology](https://aclanthology.org/2025.findings-acl.901/) · [AdaMem](https://arxiv.org/pdf/2606.21144) · [PersonaBench](https://arxiv.org/pdf/2502.20616) · [MemArena](https://arxiv.org/html/2608.02613) · [ConvoMem](https://arxiv.org/html/2511.10523v1) · [World Models Are AI's Next Frontier — TIME](https://time.com/article/2026/07/15/world-models-are-ai-s-next-frontier/) · [Words to Worlds — Fei-Fei Li & Yann LeCun](https://medium.com/@hiconcep/words-to-worlds-the-last-engine-733c4162d85a)

---

## 4. Required Architecture — what MVP 1 needs beyond "basic RAG pipeline"

The original `mvp1.md` spec said "basic RAG pipeline." Given the team's earlier review of two reference chatbot codebases (a general RAG chatbot and Muhafiz, a production evidence-intelligence platform) and the research above, MVP 1's actual pipeline needs to be more specific than that phrase implied. None of this is new scope — it's the concrete design behind features already in `mvp1.md`'s Included list.

### 4.1 Query pipeline (replaces the plain "basic RAG pipeline" line)

```
User query
    │
    ▼
Query Rewriter (LLM) — resolve pronouns/context, standalone query
    │
    ▼
Router (LLM) — DIRECT (no retrieval needed) vs RAG (needs retrieval)
    │                                          │
    ▼ DIRECT                                   ▼ RAG
Direct answer                    Hybrid Retrieval:
                                    ChromaDB (semantic) + Postgres tsvector (keyword)
                                    → RRF fusion (k=60)
                                    │
                                    ▼
                                  Relevance Evaluator (LLM) — sufficient?
                                    │ no → retry loop (improved query, capped retries)
                                    │      → exhausted → safe "not enough information" response
                                    ▼ yes
                                  Response Generator (LLM) — answers only from retrieved evidence
                                    │
                                    ▼
                                  Grounding check — does the answer's claims trace to the
                                    retrieved evidence? Reject/abstain rather than serve
                                    an unverified claim (lighter-weight version of a full
                                    Verifier gate — MVP 2 can formalize this further
                                    alongside the knowledge graph)
```

This is a genuine build-cost increase over "basic RAG," but it's what makes the ≥90% traceability bar and the citation UI (already committed in `mvp1.md`) actually work, rather than being asserted.

### 4.2 Deterministic vs. LLM extraction split

Dates, deadlines, course codes, and similarly fixed-format fields get extracted with regex/rule-based parsing, not the LLM — cheaper, more reliable, and frees the LLM extraction step for genuinely open-ended facts (topics, interests, context). Directly improves the memory-accuracy evaluation criterion at no added architectural risk.

### 4.3 Fact storage schema — event/entity-centric, append-only, per-user isolated

Per the Associa/Zep research above, facts should not be stored as flat key-value rows that get overwritten on update. Postgres schema for MVP 1:

- `facts` table: `fact_id`, **`user_id` (required FK, not nullable)**, `subject`, `predicate`, `object` (or a flexible JSONB payload), `source_doc_id`, `extracted_at`, `confidence` (basic score, full decay model is MVP 5), `superseded_by` (nullable FK to a newer fact — append-only, never deleted/overwritten in place).
- This is a schema decision that costs nothing extra to make correctly now and a real migration if skipped — the same logic already applied to the pipeline-observability schema below.

**Every user-scoped table gets a required `user_id` column — not optional, not "add later."** This is what makes "separate brains per account" actually true rather than assumed: `facts`, `documents`, `sessions`, `pipeline_runs`, `suggestions` all carry `user_id`, and every read query filters by it (`WHERE user_id = <current account>`). Two team members using the same running deployment during the pilot must never see each other's facts, documents, or suggestions — this is standard per-account data isolation, not the "shared-model" concept that's out of scope (see the clarified wording in `docs/01-problem-solution.md` §1.8 and `docs/02-moscow.md` §2.4 — those exclude the AI *merging or reasoning across* multiple people's data, not multiple people simply having separate accounts on the same app).

### 4.4 Pipeline observability — Postgres, not a separate SQLite store

Both reference chatbots logged every pipeline step to SQLite. Given Autonoetic already commits to Postgres + ChromaDB + Redis + Neo4j (four storage systems by MVP 2), adding a fifth (SQLite) is unnecessary operational overhead for a 4-person team. Instead: three Postgres tables — `sessions`, `pipeline_runs` (**`user_id`**, query, routing decision, retry count, outcome, total latency), `pipeline_steps` (per-step name, status, duration, truncated input/output snapshot). This is what powers MVP 1's "internal metrics view" (already a Core System item in `mvp1.md`) and gives MVP 2's explainability layer a ready-made evidence trail instead of retrofitting one.

### 4.5 What this does *not* include (explicitly out of MVP 1 architecture)
- No knowledge graph (Neo4j) — MVP 2.
- No cross-encoder reranker, no query-expansion-by-multiple-variants — real quality levers, but an added latency/cost layer; hold for MVP 2 unless the week-3/4 checkpoint (§7) shows retrieval quality is the bottleneck, not extraction quality.
- No formal multi-check "Verifier" agent (Muhafiz's pattern) — MVP 1 does a lighter grounding check inline; a dedicated verification stage is a good MVP 2 addition once the knowledge graph gives it more to check claims against.

---

## 5. Demo / Test Data Plan

Two data tracks, matching the existing consent approach (`docs/07-data-ethics.md` — wait, see note below) — real pilot data from the team, plus a synthetic set for testing before real data is ready and for the "sample/demo data mode" feature.

> **Note:** the data-ethics doc was removed from `docs/` per an earlier team decision — the consent principles it described (team members as informed participants, opt-out for voice data, full deletion rights) should still be honored operationally even without a standalone file; flagging this here since this plan depends on that consent framing.

### 5.1 Real pilot data (primary, for the actual 2-week evaluation)
- Each of the 4 team members uploads their own real, current material: course syllabi, lecture notes, project briefs, assignment sheets (PDF/DOCX/TXT — matches MVP 1's committed formats).
- Each team member connects their own real Google Calendar (read-only).
- This is what MVP 1's actual evaluation criteria run against — matches the project's existing informed-consent framing (team members as primary data sources through MVP 1–4).

### 5.2 Synthetic test/demo data (for early automated testing + the demo-data-mode feature)
Following the PersonaBench/MemArena pattern — generate this *before* real data is ready, so testing isn't blocked on the team's own document collection:

- **1–2 synthetic personas** (e.g. "graduate student, CS, mid-semester") with a fabricated but internally consistent document set: a syllabus, 3–5 lecture-note files, a project brief, a few calendar events (exam dates, office hours, deadlines).
- **A ground-truth Q&A set** — for every synthetic document, write 5–10 questions with known correct answers and the exact source excerpt each answer should trace to. This is what makes the "≥90% traceable" metric checkable by an automated test, not only manual sampling — directly implements the MemArena "evidence-linked evaluation instance" pattern.
- **A stale/superseded-fact test case** — e.g. two versions of a syllabus with a changed deadline — to sanity-check the append-only fact schema (§4.3) actually supersedes correctly rather than duplicating or silently overwriting.
- This synthetic set doubles as the content behind the "sample/demo data mode" UI feature already committed in `mvp1.md`.

### 5.3 Baseline comparison data
- The same query set (drawn from both the synthetic ground-truth Q&A and real team usage) run against both Autonoetic and the plain stateless-chatbot baseline, per `mvp1.md`'s evaluation section.
- Per the ConvoMem caution (§3.3), also compare against a naive "most recent document" retrieval baseline — cheap to build, and confirms the RAG pipeline is earning its complexity rather than just beating the lowest possible bar.

---

## 6. Implementation Plan — Phases → Modules

Ordered by dependency. Each module maps back to a category in `docs/04-mvp-roadmap/mvp1.md`'s Included list.

### Phase 0 — Foundations & Infrastructure
*Nothing downstream can start until this exists.*
- **0.1 Repo & infra skeleton** — `docker-compose.yml` (Postgres, ChromaDB, Redis), FastAPI app skeleton, Next.js app skeleton (per `docs/03-architecture-pipeline.md` §3.2).
- **0.2 Auth & OAuth** — email + Google OAuth signup/login (Onboarding). Blocking dependency for Calendar integration (0.4) and everything user-scoped.
- **0.3 Postgres schema v1** — `users`, `facts` (§4.3 design), `sessions`, `pipeline_runs`, `pipeline_steps` (§4.4 design), `documents`, `suggestions` (with accept/reject/ignore tracking columns from day one). **Every table except `users` itself carries a required `user_id` FK** — each account's data is fully isolated, so multiple team members can safely use the same running deployment during the pilot without seeing each other's facts/documents/suggestions (see §4.3's isolation note).
- **0.4 Synthetic test dataset** — build the persona + ground-truth Q&A set (§5.2) in parallel with 0.1–0.3, so it's ready the moment extraction (Phase 1) needs something to test against.

### Phase 1 — Extraction & Memory Core
*The actual research-proof foundation. Highest priority once Phase 0 is done.*
- **1.1 Document ingestion** — upload endpoint, format validation, PDF/DOCX/TXT parsing, duplicate-hash detection (Ingestion).
- **1.2 Extraction pipeline** — deterministic regex extraction for dates/deadlines (§4.2) + LLM extraction for open-ended facts, writing into the `facts` schema (§4.3).
- **1.3 Long-term memory storage** — ChromaDB embedding + indexing, Postgres fact writes, wired to 0.3's schema.
- **1.4 Google Calendar integration (read)** — routine/free-time/upcoming-event detection, calendar sync status UI, selective calendar sync (Ingestion).
- **1.5 Ingestion status & reliability UX** — queued/processing/done/failed states, error states with retry, empty states (Reliability).

### Phase 2 — RAG & Chat Core
*Depends on Phase 1 having real (or synthetic) facts to retrieve.*
- **2.1 Hybrid retrieval** — ChromaDB semantic + Postgres tsvector keyword + RRF fusion (§4.1).
- **2.2 Query pipeline** — Query Rewriter → Router → Relevance Evaluator + retry loop → Response Generator → grounding check (§4.1, full pipeline).
- **2.3 Chat UI** — session list, streaming/typing indicator, clickable source citations, copy/export, edit-and-re-ask (Chat & Dashboard).
- **2.4 "What the AI knows about you" panel** — grouped by topic/source, filter/sort (Chat & Dashboard, Memory Visibility).
- **2.5 Baseline chatbot** — the stateless comparison system (§5.3) — small, standalone, needed before evaluation (Phase 7) can run.

### Phase 3 — Proactive Suggestion & Feedback Core
*Depends on Phase 1 (memory) and Phase 0.3 (calendar state).*
- **3.1 Suggestion generation** — calendar state + retrieved memory → one proactive suggestion per session.
- **3.2 Suggestion UX** — dedicated card, dismiss/snooze/act, manual trigger, frequency override (Proactive Suggestion UX).
- **3.3 Accept/reject/ignore tracking** — writes to the `suggestions` schema (0.3) — **this is the load-bearing item flagged in `mvp1.md`; do not deprioritize.**
- **3.4 Suggestion history log.**

### Phase 4 — Onboarding & Account Setup UX
*Can start in parallel with Phase 2/3 once auth (0.2) exists — mostly frontend work, low backend coupling.*
- **4.1 Calendar connection wizard** with plain-language scope explanation.
- **4.2 Guided first-document upload flow.**
- **4.3 Welcome walkthrough.**
- **4.4 Privacy/permission setup screen** (per-source toggles at onboarding).
- **4.5 "Your AI is learning" progress indicator** — wired to Phase 1.5's ingestion status.
- **4.6 Skip/defer options; sample/demo data mode** — wired to §5.2's synthetic dataset.

### Phase 5 — Memory Visibility & Settings UX
*Depends on Phase 1 (facts exist) and Phase 0.2 (auth).*
- **5.1 "Why do you know this?"** — source + date on any fact, reuses Phase 2's citation infrastructure.
- **5.2 Inline fact correction** — baseline memory review/edit (moved forward from MVP 2 per team decision — see `docs/CHANGELOG.md`).
- **5.3 Delete one fact without deleting its source document.**
- **5.4 Document tagging.**
- **5.5 Settings**: per-source toggles as real UI, "delete all my data" with confirmation + completion state (distinct from account deletion), data export (JSON/PDF), basic profile (name, timezone), notification inbox/email digest/quiet hours.

### Phase 6 — Reliability, Platform & Internal Tooling
*Cross-cutting — some pieces (error states) should actually be built alongside Phases 1–3, not bolted on after. Listed here as a checkpoint, not a strict "build last."*
- **6.1 Graceful error states** across extraction, calendar rate-limits, LLM timeouts — should be implemented per-module as each module is built, not deferred.
- **6.2 Visible LLM-throttling feedback.**
- **6.3 App-level offline/no-network handling.**
- **6.4 Mobile-responsive layout pass.**
- **6.5 Internal metrics view** — reads from `pipeline_runs`/`pipeline_steps` (0.3/4.4) — **the other load-bearing item; needed before Phase 7 can actually run the evaluation.**

### Phase 7 — Testing, Evaluation & Pilot
*Final phase — cannot start meaningfully until Phases 1–3 and 6.5 exist.*
- **7.1 Automated grounding test** — run the synthetic ground-truth Q&A set (§5.2) through the pipeline, check traceability automatically, not just by sampling.
- **7.2 Baseline comparison run** — Autonoetic vs. stateless chatbot vs. naive-recency baseline (§5.3), same query set, all three.
- **7.3 2-week internal team pilot** — real data (§5.1), daily suggestion relevance rated by the team, latency measured via the internal metrics view.
- **7.4 Evaluation write-up** — consolidate against `mvp1.md`'s stated bars (≥90% traceable, daily suggestion relevance, <5s latency).

---

## 7. Suggested Checkpoint & Fallback (recommendation, not yet in `docs/`)

Given the scope-realism concern already raised about MVP 1 (see prior conversation / `docs/CHANGELOG.md`), this plan recommends a **week 3–4 checkpoint**: if Phases 0–2 (the actual research core) aren't functionally demoable by then, the first items to cut are the ones with zero evaluation payoff — full-text search, document tagging, mobile-responsive pass, sample/demo-data mode, email digest/quiet hours (Phases 4.6, 5.4, 5.5's notification pieces, 6.4). This mirrors the demotion-order pattern already used in `docs/04-mvp-roadmap/mvp5.md`. **This fallback list is not yet written into `docs/04-mvp-roadmap/mvp1.md`'s "Others" section** — flagging it here since `mvp1.md` currently states "Others: None," which is the one inconsistency with the rest of the roadmap's risk-handling pattern. Recommend adding it there if the team agrees — say the word and I'll write it in.

---

## 8. Open Questions for the Team
- Confirm the deterministic-extraction field list (dates, deadlines, course codes — anything else with a fixed format worth pulling out of the LLM path?).
- Confirm who owns building the synthetic persona/test dataset (Phase 0.4) — it's on the critical path for Phase 7 and can start immediately, independent of everything else.
- Decide whether the lighter inline grounding check (§4.1) is sufficient for MVP 1, or whether a small dedicated verification step is worth pulling forward from the "MVP 2" instinct — this is a real scope call, not a foregone conclusion.
