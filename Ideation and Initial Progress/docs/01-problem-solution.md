# 1. Project Idea

## 1.1 Problem Statement

Conventional AI assistants operate on a stateless request-response cycle: each query is answered in isolation, with no persistent understanding of who the user is, what they are working on, or what they will need next. This produces three concrete deficiencies:

- No personal understanding — a query like "help me prepare for my exam" carries no context about which course, prior performance, or available time.
- Shallow, session-bound memory that does not persist or compound across weeks of activity.
- Purely reactive behavior, where the system never surfaces a need before the user explicitly articulates it.

## 1.2 Proposed Solution

Autonoetic: a personal AI assistant that builds a persistent, structured model of the user — their knowledge, goals, habits, and behavior — from their own documents, calendar, and, in later stages, voice and images. It uses a world-model-style architecture (a self-updating knowledge graph as its reasoning substrate) as the underlying technique, not as the project's name. Instead of only answering questions, it remembers across sessions, reasons over a self-updating knowledge graph of the user's skills and goals, predicts needs proactively, plans toward stated goals, explains the evidence behind every suggestion it makes, and — for a scoped set of actions — can act on the user's behalf (e.g. scheduling and task management) rather than only advising. The system runs by default against a hosted LLM API; privacy-maximizing users may instead opt into a fully local/offline inference mode ([MVP 5](04-mvp-roadmap/mvp5.md)), trading some reasoning quality for zero data egress.

## 1.3 Why Now

*(Placeholder — add the timing argument here: why this is solvable today and wasn't a couple of years ago, e.g. cheap/capable hosted LLM APIs, mature vector/graph DB tooling, open-weight models good enough for an offline fallback. Keep it to a few sentences.)*

## 1.4 Objectives

- **O1 — Grounded personal context:** ingest a user's own documents, calendar, and (from MVP 4) voice/images, and ground all answers in that material rather than generic knowledge.
- **O2 — Persistent, structured memory:** maintain short-term and long-term memory across sessions using vector, relational, and graph storage.
- **O3 — Relationship-based reasoning:** move beyond flat vector similarity to a self-updating knowledge graph connecting skills, goals, habits, and activities.
- **O4 — Proactive, explainable prediction:** surface needs before they are asked for, with every suggestion traceable to specific supporting evidence.
- **O5 — Goal-oriented planning with measurable tracking:** decompose a stated goal into ordered, deadline-bound steps and report completion rate, protected against silently stale/abandoned goals ([MVP 3](04-mvp-roadmap/mvp3.md)).
- **O6 — Assistant-initiated action:** for a defined, reversible set of actions (calendar scheduling, task creation/management), let the assistant act on the user's behalf rather than only suggest. Fully built and functionally complete in MVP 4; MVP 5 extends only the safety evaluation of this capability, not its functionality (see [MVP 4](04-mvp-roadmap/mvp4.md) note).
- **O7 — Quantified self-evaluation:** measure and report memory accuracy, prediction accuracy, and personalization improvement rather than asserting them.
- **O8 — Offline-capable privacy mode:** allow the user to opt into a fully local/offline inference mode using an open-weight model for extraction, retrieval, and chat, trading some reasoning quality for zero data egress, with a clear in-product disclosure of that trade-off when the mode is enabled.

## 1.5 Target Users

- University / graduate students with recurring deadlines, coursework, and multi-step personal projects (primary demo persona).
- Knowledge workers and researchers managing multiple concurrent projects, papers, and goals.
- Privacy-conscious users who want fine-grained control over which personal data sources the AI may access, full authority to delete that data, and — via the Offline/Local Privacy Mode ([MVP 5](04-mvp-roadmap/mvp5.md)) — the option to keep all inference fully on-device.

## 1.6 Research Contribution & Novelty

General "personal AI with memory" is being pursued broadly across the industry and is not itself novel. This project's contribution is a specific architecture: a self-updating, LLM-populated knowledge graph used as a reasoning substrate rather than flat vector recall; an explainability layer that traces every proactive suggestion back to its exact source evidence and verifies that evidence causally via counterfactual auditing; a scoped, reversible action layer that lets the assistant act, not just advise, gated by source-trust weighting; and a quantified evaluation framework applied to all of it — a combination not commonly published together by comparable open frameworks (Mem0, Zep, Letta) as of this writing.

| Differentiator | What most existing tools do | What this project does |
|---|---|---|
| Reasoning backbone | Flat vector search over memories | A self-updating knowledge graph capturing relationships between goals, skills, and activities, with confidence scores that decay unless reinforced ([MVP 2](04-mvp-roadmap/mvp2.md) / [MVP 5](04-mvp-roadmap/mvp5.md)) |
| Explainability | Black-box recommendations | Every suggestion shown with its exact evidence chain, a rejected near-miss alternative, and a counterfactual check confirming the evidence actually mattered |
| Action | Suggest only, or unrestricted agent actions | A small, fixed, reversible/confirmable action set gated by source-trust weighting — the assistant genuinely does things, without open-ended risk |
| Evaluation rigor | No published accuracy metrics | Measured memory accuracy, prediction accuracy, personalization score, and a causal counterfactual-audit pass rate, tracked over time |

## 1.7 Naming Note: "Autonoetic" and "World Model"

The project is named **Autonoetic**. The term "world model" in current AI research most often refers to models of the physical or spatial world (video/robotics self-supervised learning) — Autonoetic borrows that architectural style (a self-updating, queryable model of the user built from ingested facts and relationships) as its underlying technique, but is a model of the user's personal world — facts, relationships, goals, habits — not a spatial/physical model, and "world model" is not the project's name. This scoping is deliberate and should be stated explicitly in the introduction of the final report to pre-empt the question rather than leave it for a supervisor to raise.

## 1.8 Out of Scope for the Current Timeline

The items below are out of scope given the 8-month delivery window. This is a prioritization decision driven by the available timeline, not a permanent rejection — if schedule allows, or in a future extension of the project, any of these could be reconsidered.

- **Full decision-simulating Digital Twin:** cannot be validated without extensive real decision history unavailable within the current timeline; replaced by the measurable Behavioral Profile ([MVP 4](04-mvp-roadmap/mvp4.md)). Out of scope for now — adds user-experience polish rather than core research/evaluation value.
- **Voice cloning:** adds consent, ethics-review, and misuse-risk overhead disproportionate to its contribution to the core research claim within this timeline. Standard synthetic TTS voice used instead. Out of scope for now.
- **Standalone Simulation Environment / Mini World Model:** no real sensor or location data source feeds it within the current scope; would be a disconnected demo feature rather than genuine reasoning over the world model. Out of scope for now.
- **Full multi-agent system (5+ agents):** three agents (Memory, Planning, Orchestrator) already demonstrate coordinated reasoning within the available timeline; a larger swarm adds debugging and evaluation overhead disproportionate to its value for a 4-person team. Out of scope for now.
- **Cross-user reasoning / multi-tenant SaaS support:** the AI merging, cross-referencing, or reasoning across multiple people's data (e.g. a shared organizational knowledge base, or one deployment serving many unrelated customer accounts with admin/billing/org-management features) is out of scope for this timeline. **This does not exclude ordinary multi-account use** — separate team members each having their own login with fully isolated data (their own facts, documents, calendar, suggestions — never visible to or merged with anyone else's) is expected and required for the MVP 1 pilot, where each of the 4 team members tests as their own account on a shared deployment. What's excluded is one world model spanning multiple people, not multiple people each having their own separate world model.
- **Open-ended autonomous actions on arbitrary external accounts:** superseded by the scoped calendar/task automation feature ([MVP 4](04-mvp-roadmap/mvp4.md)) — real action capability, but bounded to a defined, reversible set. Broader autonomy is out of scope for now.

See also [02-moscow.md §2.4](02-moscow.md#24-out-of-scope-for-the-current-timeline) for the corresponding MoSCoW-level out-of-scope list.
