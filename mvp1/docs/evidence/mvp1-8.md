# Evidence — MVP1 8 Memory and feedback experience

| Field | Value |
|---|---|
| Epic | MVP1 8 — Memory and feedback experience (mvp1/README.md §7) |
| Lane | E |
| Status | **Done.** Chat, evidence inspector, memory list and detail, and typed feedback are built on the MVP1 4–6 APIs. Answer quality still depends on F8's models (MVP1 6). |
| Recorded | 2026-11-27 |
| Final commit verified | `a6a3d5b` |

## What was delivered

| Commit | Module |
|---|---|
| `bcc298c` | **Typed feedback and the evidence endpoint.** Migration `0013_feedback`: `feedback_events` (one row per `(user_id, client_event_id)`; target fact, message, citation or suggestion; handler `applied` or `pending`; the stored response), with RLS and read access for evaluation on synthetic users only. `chat_messages.claims` keeps each answer's claim text so citations can be shown per claim. `POST /api/v1/feedback` needs an idempotency key (428 without one) and returns the stored response with `replayed: true` on a repeat. **Correct and delete take effect at once** through `memory/user_actions.py`, the same code the memory routes now use (a stale `expected_row_version` gives 412, a deleted fact 409). Relevance and trust feedback on answers and citations is stored as `pending` for MVP 3's handlers; a citation must belong to that answer. Suggestion feedback is refused (404) until MVP1 10. A target the user does not own gives 404. `GET /api/v1/evidence/{kind}/{ref}` returns a chunk, fact version or calendar event with the document text around the span and the span's offsets, **after `retrieval_eligible` passes** (404 "no longer available" otherwise). |
| `641b236` | **Chat.** Conversations list; the answer streams over SSE with the stage ("Searching your documents…") in a live region; each claim carries numbered citation chips; an abstention is its own style, naming what is missing and the action that would help ("Upload a document"); a partial answer says some statements were left out; a redacted answer says why. "Was this useful?" sends message feedback. The evidence response models were renamed (`InspectedEvidenceOut`, `InspectedSpanOut`) so they do not collide with the memory evidence schema in OpenAPI. |
| `7d3ff4b` | **Evidence inspector.** A modal drawer, fetched when opened and never cached, so text from a deleted source is not shown again. It marks the exact span in the document and scrolls to it, shows the version and whether it is current, says plainly when the source is gone, and asks "Is this citation relevant?". |
| `eaa2a55` | **Memory.** Insights (things I know, need your attention, may be out of date); a searchable fact list in words, never colour alone (basis such as "Stated in an official document" or "Your correction"; disputed facts shown as "A or B"); the confirmation queue and commitments. Fact detail: the current value with how it is known and its validity, the history newest first with why each version was chosen and quote buttons that open the inspector, a correction form that sends the row version it read (a stale write is explained, not applied), and delete behind a confirmation ("won't learn it again"). |
| `0bbdb8e` | **End-to-end tests** (Playwright with axe): chat stream, chips, the drawer at its span, citation and answer feedback, evidence that has gone, abstention; memory list → detail → correct → delete; error states for chat and memory. |
| `a6a3d5b` | **Fix: conversation order.** Messages were listed by `created_at` alone. A question and its answer share a timestamp, and under the simulated clock so does every turn at one step, so ties fell back to physical row order, which redacting an answer changes. CI caught it: the DEV-01 replay scored condition C against another condition's answer (recall 0.625 on one run, 0.792 on the other). Migration `0014_message_order` adds an identity `seq`; conversations are listed by `(created_at, seq)`. |

## Done-when (§7) and verification

| Criterion | Result |
|---|---|
| The Playwright end-to-end tests pass | **14 passed** (3 new in `chat-memory.spec.ts`), with axe checks for WCAG 2.2 AA |
| Feedback is idempotent | A repeated `client_event_id` returns the stored response with `replayed: true` and applies nothing again; no key gives 428 (integration `test_feedback.py`) |
| A wrong-user target is rejected | Another user's fact, message, citation or evidence gives 404; the isolation suite covers `/feedback`, `/evidence` and `feedback_events` |
| Error states are accessible | Failed streams, missing facts, stale writes and unavailable evidence are announced (`role=alert` or `status`) and pass axe |
| Correct and delete take effect immediately | Applied in the same request; the fact detail shows the new version, and a deleted fact is gone from the list and its evidence returns 404 |
| Tests | Backend unit **132**, integration **206 passed** (4 feedback tests, 1 ordering test, isolation coverage); eval harness 2 integration tests, with DEV-01 C recall back to 0.792 on both replays; web lint, type check and **50** unit tests; API client in sync with the backend's OpenAPI |
| GitHub CI | `mvp1-ci` all 6 jobs green on `a6a3d5b` (run 45894465324). The run on `0bbdb8e` failed the evaluation harness step, which found the ordering bug fixed in `a6a3d5b`. |

## Decisions and differences from the plan

- **The typed feedback commit came first** (`feat(api): add typed feedback capture and the evidence endpoint`), since the screens are built on it. The plan listed it fourth.
- **Correct and delete have one code path.** The memory routes and the feedback endpoint both call `memory/user_actions.py`, so both are audited the same way.
- **Feedback the system cannot act on yet is stored, not dropped.** Relevance and trust feedback is `pending` until MVP 3's handlers.
- **The inspector refetches every time it opens** (`gcTime: 0`). Showing cached text from a source that has since been deleted would break the deletion guarantee.
- **Fixed in this epic, found by CI:** the conversation-order bug above predates MVP1 8 but only showed once redaction also cleared `claims`. The ordering test guards the `seq` column; the harness's two-replay check is the end-to-end proof.
- **The insight area is three counts and links,** the minimum the plan asks for. Suggestions are MVP1 10.

## Still open

- E-03: the wireframes were accepted on 2026-12-03 (MVP1 0).
- Answer quality on these screens depends on F8's models (MVP1 6's E06 and E08 targets).
- MVP1 10 suggestions, then MVP1 11 demo mode and MVP1 9 readiness.
