# MVP 1 — Core Foundation: Grounded Memory & One Proactive Suggestion

**Objective:** prove that persistent memory + real personal context produces materially better, proactive output than a stateless chatbot, with the smallest system that demonstrates it end to end. This MVP is deliberately kept minimal — it is the foundation every later MVP builds on.

## Included

- Document upload (PDF/DOCX/TXT) with LLM-based extraction of topics, interests, and key facts.
- Google Calendar integration (read): routine detection, free-time detection, upcoming-event awareness.
- Long-term memory: PostgreSQL (structured facts), ChromaDB (semantic/vector recall).
- Basic RAG pipeline so chat answers are grounded in the user's own uploaded material.
- One proactive suggestion per session (calendar state + retrieved memory → LLM prompt).
- Minimal dashboard: chat interface + a "what the AI currently knows about you" panel.

## Others

None — every feature above is committed (Must Have). See [../02-moscow.md](../02-moscow.md) for the full tier list.

## Evaluation

≥ 90% of sampled chat answers traceable to an uploaded document; team-rated relevance of the daily suggestion over a 2-week internal pilot; chat response latency < 5s.

**Baseline for comparison:** a plain stateless RAG chatbot with no persistent memory and no calendar awareness — run the same queries against both to substantiate the "materially better" claim.
