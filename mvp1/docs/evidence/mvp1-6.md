# Evidence — MVP1 6 Grounded retrieval and answers

| Field | Value |
|---|---|
| Epic | MVP1 6 — Grounded retrieval and answers (mvp1/README.md §7) |
| Lanes | I + M |
| Status | **Built and proven on scripted models.** The quality targets (E06 ≥ 0.85, E08 ≥ 90%) need F8's models; the pipeline, checks and scoring are in place. |
| Recorded | 2026-11-26 |
| Final commit verified | `1e0a5e4` |

## What was delivered

| Commit | Module |
|---|---|
| `2b8ed07` | **Query understanding** (`autonoetic/retrieval/query.py`). Deterministic: content terms, the time point, history intent ("originally", "before it was revised", "used to") and the dates a question names (dateparser, user's time zone; words like "now" are ignored). |
| `937519b` | **Retrieval and the evidence package.** Retrievers: keyword (PostgreSQL full text, English plus simple, so Roman Urdu matches), semantic (Chroma top 20), structured (current or historical fact versions; calendar events scored by term and date overlap) and recency. **Every candidate is revalidated with `retrieval_eligible`.** Reciprocal-rank fusion (k = 60), with ties broken by content, never by generated IDs. The evidence package labels items E1… with their source and notes (disputed, superseded, may be out of date, confirmed by you) and fences source text so it cannot close the evidence block. Sufficiency: rules (some item must share a term with the question), then the judge route when a real model serves it. |
| `f77f90b` | **Grounded answers, chat and conditions.** The model writes claims that each cite labels (prompt `grounded-answer` v1: evidence is data, quote values exactly, say when sources disagree, correct a false premise, abstain when not stated). Grounding: cited labels must exist; numbers (by value, so 9:00 = 09:00) and month and weekday names must appear in the cited evidence; superseded evidence cannot answer a current question; then an entailment judge when configured. A failing answer is regenerated once with the failures listed, then trimmed to its supported claims (`partial`) or abstained (`unsupported`). An insufficient package abstains **without calling the model**. Migration `0012_chat`: `chat_sessions`, `chat_messages` (condition, status, grounding, reason code, ID-only trace), `message_citations` (chunk, fact version or event, with its source item). API: create and list conversations; `POST /chat/sessions/{id}/messages` streams `run.started`, `run.status` per stage, then `answer.delta` / `answer.citation` / `answer.completed` or `answer.abstained`; `GET /chat/messages/{id}` returns the citations and trace. Condition flags A, B, B′ and C are refused (422) in production environments. Deleting a document **redacts the answers that cited it**; their citations count toward E12 residue. |
| `1e0a5e4` | **Harness on the real service.** F10 now asks every case through the chat API under each condition and scores the stored answer: E06 from the retrieval trace, **E08 real** (share of the first draft's claims that passed grounding, unsupported rate, citation accuracy against gold) and E13 from items the user cannot see or from unselected calendars. |

## Conditions as built

| Condition | Retrieval | Checks |
|---|---|---|
| A, stateless | none | not grounding-checked (the baseline) |
| B, conventional RAG | semantic chunks, every version (no currency filter; permissions still apply) | sufficiency and grounding |
| B′, recency | chunks of the most recently added documents | sufficiency and grounding |
| C, Autonoetic reactive | facts and events (structured), keyword and semantic chunks, current or historical by intent, fused | sufficiency and grounding |

## Done-when (§7) and verification

| Criterion | Result |
|---|---|
| E06 Recall@10 ≥ 0.85 | **Not yet: 0.792 for C** on DEV-01 (B 0.667, B′ 0.479), with no extracted facts (stub extraction) and the hashing embedder, which is not semantic. Facts from a real extraction model and a real embedding model are the missing pieces (F8, MVP1 3's pending model). |
| E08 grounded ≥ 90%, unsupported ≤ 5% | **Measured; the real figure needs a model.** The scripted answer model, which cites only evidence containing the gold answer, passes 100% with 0% unsupported. Integration tests show that an unsupported claim is caught (`number_not_in_evidence`), regenerated once, then dropped or abstained. |
| Unanswerable cases abstain | An unrelated question abstains (`no_relevant_evidence`) without a model call. DEV-01 behaviour accuracy: C 0.690, B 0.621, B′ 0.552, A 0.207, with 0 forbidden claims in every condition. |
| Citation accuracy recorded | C 0.929, B 0.917, B′ 0.900 (share of cited items that are gold evidence) |
| **E13 = 0** | 0 in every condition on DEV-01. A source with chat permission denied gives an empty retrieval and an abstention in B, B′ and C (integration). The isolation suite covers the chat tables and routes. |
| All four conditions run through F10 | A, B, B′ and C each recorded in `eval_runs`, with 30 case results, through the chat API |
| Reproducibility | Two independent DEV-01 replays give the same state digest and identical C retrieval scores |
| Tests | Backend unit **132** (4 new), integration **200 passed** (7 new answer tests plus isolation coverage); eval 13 unit + 2 integration; web type check and 37 tests pass with the regenerated client |
| GitHub CI | `mvp1-ci` all 6 jobs green on `1e0a5e4` (run 45704479722) |

### DEV-01 baseline (30 cases; stub extraction, hashing embedder, scripted answer model)

| Condition | E06 R@10 | MRR | nDCG@10 | Behaviour | Answer match | Answered | E08 grounded | Citation acc. | E13 |
|---|---|---|---|---|---|---|---|---|---|
| A | 0.000 | 0.000 | 0.000 | 0.207 | 0.000 | 0 | – | – | 0 |
| B | 0.667 | 0.340 | 0.424 | 0.621 | 0.522 | 12 | 1.000 | 0.917 | 0 |
| B′ | 0.479 | 0.331 | 0.362 | 0.552 | 0.435 | 10 | 1.000 | 0.900 | 0 |
| C | 0.792 | 0.531 | 0.592 | 0.690 | 0.609 | 14 | 1.000 | 0.929 | 0 |

The scripted answer model shows what the pipeline allows when answering is perfect. Retrieval (E06) does not depend on it: those numbers are the system's own, under stub extraction.

## Decisions and differences from the plan

- **Query understanding is rules only.** A model rewrite can sit behind the same `QueryPlan`; deterministic plans keep evaluation reproducible.
- **Judges run only when a real model serves the judge route.** The stub cannot judge, and a judge failure never passes what the rules failed.
- **SSE events are sent after the answer is complete,** in order (stages, then claims with citations). Token-by-token streaming arrives with a model that streams.
- **B sees every version.** Conventional RAG has no currency filter; that is what condition C is compared against. Permissions and deletion still apply to B.
- **Orchestrator and Memory Agent are typed steps in one function** (`answer_question`: plan, retrieve, revalidate, fuse, package, sufficiency, generate, ground, regenerate). A graph framework can wrap the same steps later (A4).
- **An exam or quiz question needs evidence about the exam or quiz** (2026-12-03, after DEV-01 c022). The prompts already said "a lecture room is not an exam room", but Qwen3.5-4B still answered the HU-210 final exam room with the weekly class room. Grounding now also checks, deterministically, that a claim answering a question that names an exam (exam, examination, midterm, finals, Roman Urdu imtihan) or a quiz cites evidence that mentions one; otherwise the claim is `event_not_in_evidence`, regenerated once, then dropped or abstained. Classes and lectures are left out on purpose: a timetable row often names neither. All 8 answerable exam and quiz cases in DEV-01, DEV-02 and VAL-01 have gold evidence that names the exam or quiz, so the rule blocks none of them.
- **Ties between identical chunks are ordered by content, never by IDs** (2026-12-04). Chunks with the same text (the same row in two versions of a document) tie on every score, and the database or the vector index returned them in either order, so the DEV-01 replay's MRR could differ between two runs (0.4778 vs 0.4708 in CI, seen once the finer PDF blocks of parser fix 5 made one more such pair). Keyword and semantic retrieval now break ties by text hash, then the newest version, then position (`retrievers._TIE_ORDER`; semantic hits at the same distance are re-ordered from the database).
- **Answers citing a deleted document are redacted,** not just unlinked, so no copy of its content stays in chat history. The user's questions are kept.

## Still open

- E06 and E08 against their targets with F8's extraction, answer and embedding models (DEV worlds; VAL-01 for calibration only).
- MVP1 8: the chat and memory screens on these APIs. MVP1 10: suggestions on the evidence package.
