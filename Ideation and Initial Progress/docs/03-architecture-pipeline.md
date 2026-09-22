# 3. Project Structure & Technology Stack

## 3.1 Layered Architecture

Input Layer → Data Acquisition & Extraction → Memory Layer → Personal World Model → Reasoning Layer (incl. Action Layer) → Interaction Layer. Each layer maps to one or more MVPs; earlier MVPs implement a strict subset of this end-state architecture.

| Layer | Role | Key Components |
|---|---|---|
| Input | Captures raw user data as it naturally arrives | Documents (PDF/DOCX/TXT), Google Calendar, pasted email/task text; from MVP 4: voice (Whisper), images (OCR/VLM) |
| Extraction | Converts raw input into structured, source-tagged facts | LLM-driven extraction service tagging every fact with source + timestamp + source-trust weight (MVP 4) for evidence tracing |
| Memory | Stores facts at the right durability/query profile | Redis + LangGraph (short-term), PostgreSQL (structured long-term), ChromaDB (semantic/vector), confidence/decay scoring (MVP 2 basic, MVP 5 full) |
| World Model | Fuses memory + graph into one queryable identity representation | Fusion layer (from MVP 4) over facts + Neo4j graph → identity, knowledge, goals, preferences, habits |
| Reasoning | Decides what to do, predicts what's needed, plans, and acts | 3-agent LangGraph (Memory, Planning, Orchestrator), Behavior Prediction Engine (with Adaptive Notification Timing), Explainable AI layer (with contrastive + counterfactual checks), Action Executor (calendar/task automation, source-trust gated) |
| Interaction | Surfaces output to the user | Next.js dashboard (chat, memory visualization, prediction panel, evaluation panel, graph diff view); from MVP 4: voice I/O for Interview Mode |

**Deployment modes:** Hosted (default) — all LLM calls via the hosted API. Offline/Local (opt-in, [MVP 5](04-mvp-roadmap/mvp5.md)) — extraction, retrieval, and chat run against a local open-weight model; reasoning quality is expected to be lower than hosted mode, and this trade-off is disclosed to the user in-product when the mode is enabled.

## 3.2 Repository / Folder Structure (Proposed)

```
autonoetic/
├── backend/
│   ├── app/
│   │   ├── ingestion/          # document parsing, OCR/VLM (MVP1, MVP4)
│   │   ├── extraction/         # LLM-based fact + entity/relationship extraction (MVP1, MVP2)
│   │   ├── memory/
│   │   │   ├── short_term/     # Redis + LangGraph session state
│   │   │   ├── long_term/      # PostgreSQL + ChromaDB access layer, confidence/decay scoring (MVP2/5)
│   │   │   └── graph/          # Neo4j client, schema, graph-write pipeline (MVP2), graph-diff (MVP5)
│   │   ├── world_model/        # fusion layer (MVP4-5)
│   │   ├── agents/
│   │   │   ├── memory_agent/
│   │   │   ├── planning_agent/     # incl. goal-drift + cross-goal-conflict detection (MVP3/4)
│   │   │   └── orchestrator/
│   │   ├── prediction/         # Behavior Prediction Engine + Adaptive Notification Timing (MVP3/4)
│   │   ├── explainability/     # evidence-chain tracing, contrastive explanations (MVP2), counterfactual audit (MVP5)
│   │   ├── actions/            # calendar/task action executor + undo log + source-trust gating (MVP4)
│   │   ├── interview_mode/     # Whisper STT, TTS, persona-constrained generation, onboarding flow (MVP3)
│   │   ├── llm/                # provider-agnostic wrapper: hosted backend + local backend (MVP5)
│   │   ├── evaluation/         # metrics collection, dashboard aggregation (MVP1-5)
│   │   └── api/                # FastAPI routes, WebSocket handlers
│   └── tests/
├── frontend/
│   ├── app/                    # Next.js pages (chat, memory panel, graph view + diff, evaluation dashboard)
│   ├── components/
│   └── lib/
├── infra/
│   ├── docker-compose.yml      # Postgres, Neo4j, Redis, ChromaDB, backend, frontend
│   └── migrations/
├── docs/
│   ├── (this documentation — see docs/README.md for the full index)
│   └── resources/               # non-prose reference artifacts (spreadsheets, raw data)
└── pilot-data/                  # gitignored — real team/pilot user data for evaluation
```

## 3.3 Technology Stack

| Layer | Technology | Why |
|---|---|---|
| Frontend | Next.js / React, Tailwind CSS | Fast to build a dashboard-heavy UI with a large component ecosystem |
| Backend | Python, FastAPI, WebSockets | Async-native, strong typing via Pydantic, streaming chat/prediction updates |
| AI Orchestration | LangGraph | Purpose-built for stateful, multi-agent workflows with explicit control flow |
| LLM Access (hosted, default) | Hosted LLM API via a provider-agnostic wrapper | Avoids vendor lock-in; cheap model for extraction, stronger model for reasoning |
| LLM Access (offline mode, MVP 5) | Quantized open-weight model (e.g. Mistral 7B) via llama.cpp/Ollama | Enables fully on-device inference for privacy-maximizing users; opt-in, with disclosed quality trade-off |
| Embeddings | Sentence-Transformers (open-source) | No per-call cost, local, sufficient quality for personal-document semantic recall |
| Vector DB | ChromaDB | Lightweight, sufficient for single-user-per-deployment scale |
| Relational DB | PostgreSQL | Structured profile facts, goals, activity-logging schema |
| Graph DB | Neo4j | Purpose-built for relationship queries — what the explainability layer needs |
| Session Memory | Redis | Fast in-memory store for LangGraph session state |
| Speech-to-Text | Whisper (open-source) | Mature, self-hostable, no per-call cost |
| Text-to-Speech | Open-source TTS (standard voice, no cloning) | Meets Interview Mode need without consent/ethics overhead |
| Vision / OCR | Open VLM or OCR pipeline (e.g. Tesseract + layout parsing) | Sufficient for typed/printed assignment sheets/screenshots |
| Calendar / Task APIs | Google Calendar API (read + write), Google Tasks API | Well-documented; write access required for the automation feature ([MVP 4](04-mvp-roadmap/mvp4.md)) |
| Deployment | Docker Compose (dev/demo); managed hosting for DBs where feasible | Portable for demo environments, reproducible for evaluation |
