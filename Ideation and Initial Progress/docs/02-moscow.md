# 2. MoSCoW Prioritization

This is the **single source of truth** for whether a feature is committed to the project and at what priority. It answers *"is this in the project at all, and how firmly."* It does not answer "what do we cut first if a specific MVP's timeline compresses" — that's a lighter, local judgment call made inside each MVP file (see the "Others" section of [04-mvp-roadmap/mvp3.md](04-mvp-roadmap/mvp3.md) and [mvp5.md](04-mvp-roadmap/mvp5.md) for that pattern).

This section reflects the full, team-approved feature set for the project. Each item carries its target MVP; [04-mvp-roadmap/](04-mvp-roadmap/) gives the full detail, evaluation criteria, and dependency notes.

**Every change to this file's tiers gets one line in [CHANGELOG.md](CHANGELOG.md), including the reason.**

## 2.1 Must Have

- Multi-source document ingestion (PDF/DOCX/TXT) with LLM-based extraction of structured, source-tagged facts.
- Google Calendar integration (OAuth, read + write access — write access upgraded per [04-mvp-roadmap/](04-mvp-roadmap/)).
- Long-term memory: PostgreSQL (structured facts) + ChromaDB (semantic/vector recall).
- Short-term/session memory via Redis + LangGraph.
- Self-updating knowledge graph (Neo4j) linking skills, goals, habits, activities.
- Explainable AI layer: every suggestion shown with its exact supporting evidence.
- 3-agent coordinated reasoning layer: Memory, Planning, Orchestrator (LangGraph).
- Goal-Oriented Planning Agent: decomposes goals into tracked, deadline-bound steps.
- Behavior Prediction Engine: proactive suggestions grounded in memory + graph + calendar state.
- Privacy & permission controls: per-source access toggles, encryption at rest, full user-initiated data deletion.
- Quantified evaluation dashboard: memory accuracy, prediction accuracy, personalization score, goal-completion rate.
- Unified Personal World Model fusion layer (memory + graph + profile + prediction state, one queryable representation), surfaced via a memory-visualization panel.
- Image/screenshot understanding (MVP 4) — OCR / vision-language extraction feeding the same MVP 1 extraction pipeline.
- Cold-Start Bootstrapping via Guided Onboarding Interview (MVP 3) — a short guided onboarding conversation (5–10 questions) seeds the world model with high-confidence facts on day one, using a lightweight guided Q&A flow (voice/typed) that also lays the groundwork for the optional Grounded Interview Mode stretch feature (§2.3).

## 2.2 Should Have

- Assistant-initiated Calendar & Task Automation (MVP 4) — write-access scheduling — the assistant can create, reschedule, and manage calendar events and tasks on the user's behalf, gated by the confirm/undo rules and source-trust weighting in [04-mvp-roadmap/mvp4.md](04-mvp-roadmap/mvp4.md) / [05-risks.md](05-risks.md). Fully built by MVP 4; MVP 5 extends only its safety evaluation ([MVP 4](04-mvp-roadmap/mvp4.md) note).
- Personal AI Reflection Engine (MVP 4) — weekly auto-generated activity/productivity summary.
- Learning/Working Style Modeling (MVP 4) — adapts output format to observed engagement patterns.
- Behavioral Profile ("scoped digital twin") (MVP 4) — a checkable, logged-data-derived profile — not a full decision simulator.
- Research Assistant Mode (MVP 5) — tracks papers read, recommends related work, summarizes literature.
- Contrastive "Why Not X" Explanations (MVP 2) — extends the evidence layer to also show a near-miss alternative the system considered and rejected, and why.
- Continuous Explainability Trust Calibration (MVP 2, tracked through MVP 5) — a one-tap "was this evidence convincing? yes/no/partial" on every suggestion, feeding a running trust metric.
- Memory Confidence & Decay Scoring (basic in MVP 2, full decay model in MVP 5) — every stored fact/edge gets a confidence score; from MVP 5 it decays over time unless reinforced by repeated evidence.
- Feedback-Driven Retrieval Reranking (MVP 2) — "not relevant" feedback actively reweights future retrieval ranking for similar queries — closes the gap where the personalization-improvement metric had no mechanism actually producing personalization.
- Goal Drift / Abandonment Detection (MVP 3) — flags a previously stated goal that has gone quiet, protecting the goal-completion-rate metric from being gamed by abandoned-but-open goals.
- Adaptive Notification Timing (basic in MVP 3, full model in MVP 4) — learns when the user is receptive to proactive suggestions and adapts timing instead of firing at a fixed time.
- Source-Level Trust Weighting (MVP 4) — facts get a source-trust weight; a low-confidence source (e.g. OCR) cannot trigger an automated calendar/task write without confirmation.
- Cross-Goal Conflict Detection (MVP 4) — the Planning Agent notices when two active goals compete for the same time block/deadline window and proactively surfaces the conflict with a suggested resolution.
- "Catch Me Up" Session Handoff (MVP 4) — after a 3+ day gap, proactively generates a short structured briefing — what changed, what's due, what you were last working on.
- Counterfactual Evidence Auditing (MVP 5) — periodically masks a fact used in a past suggestion and re-runs it to check whether the system would still have made the same suggestion without that evidence — a real, citable causal-grounding evaluation method.
- Grounded Session Plan Generator (MVP 5) — given a goal, deadline, documents, and behavioral profile, generates an actual grounded session plan instead of a generic productivity template.
- Offline/Local Privacy Mode (MVP 5) — opt-in fully local inference using a quantized open-weight model for extraction, retrieval, and chat — zero data egress, reduced reasoning quality versus hosted mode, clearly disclosed when enabled.

## 2.3 Could Have

- Emotion/stress detection from text — adapting response tone.
- External (non-team) pilot group of 3–5 users (MVP 5 evaluation) — strengthens generalization claims and publication potential, but is kept optional — see [04-mvp-roadmap/mvp5.md](04-mvp-roadmap/mvp5.md) evaluation for how the evaluation approach accounts for this being non-guaranteed.
- Continuous-learning latency optimization — near-real-time graph/memory updates rather than batch.
- Explainable Graph Diffing ("What did the AI learn this week") (MVP 5) — a visual diff of the knowledge graph showing exactly which nodes/edges were added, changed, or reinforced in a given period, shown alongside the Reflection Engine's weekly summary.
- Cross-Document Contradiction Detection (MVP 5) — when a new document is ingested, checks it against existing stored facts for contradictions and surfaces the conflict instead of silently overwriting or duplicating — see the MVP 5 load-balancing note in [04-mvp-roadmap/mvp5.md](04-mvp-roadmap/mvp5.md) for why this sits in MVP 5 rather than MVP 4.
- Personal Knowledge Gap Detector (MVP 3) — when a stated goal needs a skill/topic that doesn't appear anywhere in the knowledge graph, flags the gap instead of assuming it away.
- Grounded Interview Mode (MVP 3) — spoken/typed Q&A where the assistant answers as the user, grounded in the user's own documents and communication style (voice via Whisper + standard TTS, no cloning); extends the guided-Q&A infrastructure built for the Must Have onboarding flow (§2.1) into open-ended persona-grounded conversation.

## 2.4 Out of Scope for the Current Timeline

As with [01-problem-solution.md §1.8](01-problem-solution.md#18-out-of-scope-for-the-current-timeline), these are timeline-driven prioritization calls, not permanent exclusions — revisit if schedule allows or in a future extension of the project.

- Full decision-simulating Digital Twin — replaced by the Behavioral Profile.
- Voice cloning — standard synthetic TTS voice only.
- Standalone Simulation Environment / spatial world model.
- 5+ agent architecture — capped at 3 (Memory, Planning, Orchestrator) for now.
- Cross-user reasoning / multi-tenant SaaS support — see [01-problem-solution.md §1.8](01-problem-solution.md#18-out-of-scope-for-the-current-timeline) for the clarified distinction from ordinary per-account data isolation, which is expected, not excluded.
- Open-ended, unrestricted autonomous actions on arbitrary external accounts (fine-tuning of Interview Mode's persona is also deprioritized to optional/stretch, not committed).
