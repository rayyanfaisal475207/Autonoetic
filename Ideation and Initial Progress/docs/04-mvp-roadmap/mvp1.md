# MVP 1 — Core Foundation: Grounded Memory & One Proactive Suggestion

**Objective:** prove that persistent memory + real personal context produces materially better, proactive output than a stateless chatbot, with the smallest *system-architecture* footprint that demonstrates it end to end. The core proof (long-term memory + basic RAG + one proactive suggestion, evaluated against a stateless baseline) stays minimal on purpose. The **product/UX surface around that core has been deliberately broadened** (team decision, see `CHANGELOG.md`) — the team chose to accept a real timeline/scope tradeoff in exchange for having a genuinely usable, demoable product from MVP 1 rather than a backend proof-of-concept with a bare chat box. This is a bigger MVP 1 than the roadmap originally sized; if the 1.5–2 month window gets tight, the "Others" section below and the category groupings here are the intended first candidates to trim.

## Included

### Core System
- Document upload (PDF/DOCX/TXT) with LLM-based extraction of topics, interests, and key facts.
- Google Calendar integration (read): routine detection, free-time detection, upcoming-event awareness.
- Long-term memory: PostgreSQL (structured facts), ChromaDB (semantic/vector recall).
- Basic RAG pipeline so chat answers are grounded in the user's own uploaded material.
- One proactive suggestion per session (calendar state + retrieved memory → LLM prompt).
- **Explicit accept/reject/ignore tracking per suggestion.** Not optional polish — MVP 2's Feedback-Driven Retrieval Reranking and Trust Calibration, and MVP 3's Adaptive Notification Timing, all depend on this signal existing from day one (MVP 3 already assumes it: "feedback already being collected since MVP 1").
- **Basic internal metrics view** (extraction success rate, latency, suggestion-relevance ratings). Load-bearing, not a nice-to-have — this is literally what makes this MVP's own evaluation criteria (below) checkable during the 2-week pilot instead of just asserted.

### Onboarding & Account Setup
- Signup/login (email + Google OAuth in one step, since Calendar needs OAuth anyway).
- Google Calendar connection wizard with a plain-language explanation of what scopes are being granted.
- Guided first-document upload flow ("upload your syllabus/notes to get started"), not a bare file picker.
- Welcome walkthrough explaining what the AI can and can't see before first real use.
- Initial privacy/permission setup screen — per-source toggles set during onboarding, not buried later in settings.
- "Your AI is learning" progress indicator during initial extraction, so cold start isn't a silent blank wait.
- Skip/defer options for a user not ready to connect calendar or upload docs yet.
- Sample/demo data mode so someone can explore the UI before trusting it with real personal data.

### Document & Calendar Ingestion
- Drag-and-drop multi-file upload with a per-file progress bar.
- Format validation with a clear rejection message for unsupported files, before upload starts.
- Ingestion status view — queued / processing / done / failed, per document.
- Re-upload/replace flow for a corrected version of a document.
- Manual delete of one uploaded document (and everything it fed into memory).
- Duplicate-document detection on upload (hash-check before re-ingesting the same file).
- Calendar sync status — last synced, next sync, manual "refresh now" button.
- Selective calendar sync — choose which calendars feed the AI, not all-or-nothing.

### Chat & Core Dashboard
- Persistent session list — rename, delete past conversations.
- "What the AI knows about you" panel, grouped by topic/source, not a flat dump.
- Clickable source citations in chat answers (jump to the exact excerpt) — makes the "≥90% traceable" evaluation bar below actually checkable, not just sampled by hand.
- Copy / export a single chat response.
- Edit-and-re-ask on your last message, not just a fresh question.
- Streaming/typing indicator on generation.
- Full-text search across documents and chat history.

### Proactive Suggestion UX
- A dedicated "today's suggestion" card, separate from chat, with dismiss/snooze/act buttons.
- Suggestion history log — what was suggested each day and what you did about it.
- Manual "give me a suggestion now" trigger, not only the automatic once-per-session one.
- Manual "fewer suggestions" frequency override.

### Settings, Privacy & Permissions
- Per-source toggle switches (documents/calendar) as an actual UI, not just a backend flag.
- "Delete all my data" with a confirmation step and a visible completion state — kept distinct from account deletion.
- Data export — download everything stored about you (JSON or PDF).
- Basic profile settings — name, timezone.
- In-app notification inbox/badge for new suggestions, an optional email digest, and a quiet-hours setting for suggestion delivery.

### Memory & Knowledge Visibility
- "Why do you know this?" on any stored fact — source document + date.
- Inline fact correction — a baseline memory review/edit UI, moved forward from MVP 2 (see `mvp2.md`, which extends this once the knowledge graph exists).
- Delete one fact without deleting its whole source document.
- Filter/sort the "what the AI knows" panel by source or date.
- Manual tagging of uploaded documents (e.g. "Thesis," "Coursework").

### Reliability & Edge Cases
- Graceful error states — extraction failure, calendar rate-limit, LLM timeout — each with a retry option.
- Empty states for every panel (no documents yet, no suggestions yet) with a clear next action.
- Visible feedback when the hosted LLM is throttled/rate-limited, instead of a silent hang.
- App-level offline/no-network handling (distinct from the MVP 5 offline-LLM mode — this is just "the user's own internet dropped").

### Platform
- Mobile-responsive chat layout.

## Others

None — every feature above is committed (Must Have) per the team's scope decision. See [../02-moscow.md](../02-moscow.md) for the global tier list and `CHANGELOG.md` for the reasoning behind this MVP's expanded scope.

## Evaluation

≥ 90% of sampled chat answers traceable to an uploaded document; team-rated relevance of the daily suggestion over a 2-week internal pilot; chat response latency < 5s. The internal metrics view (Core System, above) is what makes these numbers measurable rather than asserted during the pilot.

**Baseline for comparison:** a plain stateless RAG chatbot with no persistent memory and no calendar awareness — run the same queries against both to substantiate the "materially better" claim.
