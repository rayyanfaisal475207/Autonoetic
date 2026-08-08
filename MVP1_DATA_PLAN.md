# Autonoetic — MVP 1 Data Plan

**Status:** Actionable now — data collection/generation can start before the team meeting resolves deadlines, role assignments, and the other open items in `MVP1_IMPLEMENTATION_PLAN.md` §8. This file exists so that work isn't blocked on the meeting.

**Relationship to other docs:** this is the detailed, execution-level version of `MVP1_IMPLEMENTATION_PLAN.md` §5 (Demo/Test Data Plan) — that section explains *why* two data tracks exist and what research grounds them; this file specifies exactly what to produce, in what format, and how much.

---

## 0. Two data tracks — don't conflate them

| | **Track A: Real pilot data** | **Track B: Synthetic test data** |
|---|---|---|
| Purpose | The actual 2-week evaluation MVP 1's success bars are measured against | Automated testing before real data exists, plus the "sample/demo data mode" feature |
| Source | Each team member's own real documents/calendar | Fabricated but internally consistent |
| Consent | Already covered — team members are informed participants by default | N/A — no real personal data involved |
| Who can start now | Every team member, independently, today | Whoever the team meeting assigns (see §4) — can also start today if someone volunteers ahead of the meeting |

---

## 1. Track A — Real Pilot Data (each team member gathers their own)

### 1.1 Documents
**Accepted formats:** PDF, DOCX, TXT only (matches MVP 1's committed ingestion scope — do not gather `.md`, `.pptx`, `.xlsx`, images, or scanned PDFs; those aren't supported until later MVPs).

**What to gather, per person — minimum 8–10 documents total, covering at least 3 of these categories:**
- Course syllabus/syllabi (current semester)
- Lecture notes (a spread across at least 2–3 different topics/weeks, not all from one lecture)
- A project brief or assignment sheet with a stated deadline
- Any other real, current material you'd naturally want an assistant to know about (reading list, thesis proposal, meeting notes — your call)

**Why the minimum matters:** per the ConvoMem research finding cited in the implementation plan, systems tested on too little data can't meaningfully distinguish "RAG is working" from "RAG barely has anything to retrieve." 8–10 real documents per person (32–40 team-wide) is a reasonable floor to actually exercise retrieval quality.

**File naming:** no system requirement, but for your own sanity during the pilot, prefix each file with your initials and a short label, e.g. `RF-syllabus-cs401.pdf`, `RF-lecturenotes-week3.docx` — makes it much easier to manually verify traceability later (the "≥90% traceable" metric requires someone to check answers against source documents by eye for a sample).

**What NOT to upload:** anything containing another person's private information you don't have their consent to share, or anything outside your own coursework/project material — this is a personal-assistant pilot per-user, not a shared corpus.

### 1.2 Calendar
- Connect your **real Google Calendar** (read-only, per MVP 1's scope) once the OAuth flow exists.
- No special preparation needed — MVP 1 reads whatever routine/free-time/upcoming-event data is already there. If your calendar is mostly empty, consider adding a few real upcoming deadlines/events before the pilot starts, so there's something for the proactive-suggestion feature to actually work with.

### 1.3 When to gather this
Can start **immediately** — this doesn't depend on any team-meeting decision. The only thing blocking *upload* is the ingestion endpoint existing (Phase 1 of the implementation plan); gathering and organizing the files on your own machine can happen now.

---

## 2. Track B — Synthetic Test Data (for automated testing + demo mode)

This needs to exist before Phase 7 (Testing & Evaluation) can run automated grounding checks, and ideally before Phase 1 so extraction can be tested against something before real data is ready. Per the PersonaBench/MemArena research pattern cited in the implementation plan:

### 2.1 The persona
Build **1–2 fictional personas** (e.g. "graduate CS student, mid-semester, thesis + 2 courses"). Each persona needs:

- **A name and a short 2–3 sentence backstory** (program, year, current focus) — just enough to make the generated documents internally consistent with each other.
- **A document set**, same format constraints as Track A (PDF/DOCX/TXT), covering:
  - 1 syllabus (with at least 3 concrete dates: exam date, 2 assignment deadlines)
  - 3–5 lecture-note files, each tied to a specific week/topic mentioned in the syllabus
  - 1 project brief with its own deadline
  - Total: **6–8 documents per persona**
- **A calendar data set** — doesn't need real Google Calendar integration to build; a simple list of events (title, date, time) matching the syllabus's dates plus a few unrelated routine events (e.g. "gym, Mon/Wed/Fri 6pm") to test routine-detection.

### 2.2 The ground-truth Q&A set — the actual test harness
This is the part that makes MVP 1's evaluation metric checkable by a script, not just by manual sampling. **Format: a CSV or JSON file**, one row/object per question, with these exact fields:

| Field | Example |
|---|---|
| `question` | "When is my final exam for the algorithms course?" |
| `expected_answer` | "December 12th, 2026" |
| `source_document` | `syllabus_algorithms.pdf` |
| `source_excerpt` | The exact sentence/line in the document the answer should trace back to |
| `persona` | Which of the 1–2 personas this belongs to |

**Volume:** 5–10 questions per document (so ~40–60 questions per persona, ~80–120 total across 2 personas) — matches the MemArena "evidence-linked evaluation instance" pattern: every question must have a known-correct, traceable answer, not a vague "seems reasonable" check.

### 2.3 The stale-fact test case
One deliberately-versioned document pair, to sanity-check the append-only fact schema actually supersedes correctly:
- `syllabus_v1.pdf` — original deadline stated
- `syllabus_v2.pdf` — same document, one deadline changed, re-uploaded later
- One ground-truth question that should return the *v2* answer after v2 is uploaded, not a stale v1 answer.

### 2.4 Who builds this, and how
**Open item for the team meeting** (see §4) — but if someone wants to start immediately: the fastest path is writing the persona backstory by hand (15–20 minutes), then using an LLM to draft the document content against that backstory (with a human pass to check internal consistency — dates need to actually match across documents), then hand-writing the ground-truth Q&A pairs directly from the documents you just created (so you, the human, know the "correct" answer with certainty — don't generate the Q&A set with an LLM without checking it, since the whole point is a trustworthy ground truth).

---

## 3. Format Requirements Summary (quick reference)

| Data type | Format | Where it's used |
|---|---|---|
| Real documents | PDF / DOCX / TXT | Ingestion (Phase 1), pilot evaluation (Phase 7) |
| Real calendar | Google Calendar (OAuth, read) | Ingestion (Phase 1) |
| Synthetic documents | PDF / DOCX / TXT (same constraint) | Early testing, demo mode |
| Synthetic calendar | Plain list (title/date/time) — CSV or JSON, no OAuth needed | Early testing, demo mode |
| Ground-truth Q&A set | CSV or JSON, fields: `question` / `expected_answer` / `source_document` / `source_excerpt` / `persona` | Automated grounding test (Phase 7.1) |

---

## 4. Open Items — bring these to the team meeting

- [ ] **Deadline** for Track A (each person's real documents gathered + uploaded) — *TBD, discuss in meeting.*
- [ ] **Deadline** for Track B (synthetic dataset + ground-truth Q&A set complete) — *TBD, discuss in meeting.* This one matters more than it looks — it's on the critical path for Phase 7 and can start independently of everything else, so assigning it early is high leverage.
- [ ] **Who owns Track B** — one person, or split (one builds the persona/documents, another writes the Q&A set independently, so the Q&A author isn't just checking their own work)?
- [ ] **Minimum document count per person for Track A** — this file proposes 8–10; confirm or adjust as a team.
- [ ] Confirm the two personas' subject areas (both CS students? Or deliberately different fields, to test whether extraction generalizes beyond one domain?).

---

## 5. What you can do right now, before the meeting
1. Start gathering your own 8–10 real documents (Track A) — no dependency on anyone else.
2. If you want to get ahead on Track B, draft one persona backstory and outline what documents it needs — the team meeting can then just confirm/adjust rather than starting from zero.
