# Evidence — MVP1 4 Evidence-backed memory extraction

| Field | Value |
|---|---|
| Epic | MVP1 4 — Evidence-backed memory extraction (mvp1/README.md §7) |
| Lanes | M + P |
| Status | **Built and tested on the stub model.** The real E02/E03 numbers wait for a model (F8): the pipeline, checks and scorer are proven, the model's quality is not. |
| Recorded | 2026-11-26 |
| Final commit verified | `42a5b1b` |

## What was delivered

| Commit | Module |
|---|---|
| `2933498` | **Tables** (migration `0009_memory`, all under RLS with synthetic-only `eval_ro` read): `entities` (minimal, A1), `evidence` (offsets and a hash into a chunk, never a copy of the text), `extraction_runs`, `extraction_proposals`, `facts`, `fact_versions` (**append-only**, enforced by a trigger), `fact_version_evidence`, `commitments`, `commitment_evidence`. `fact_version_eligible` is the retrieval rule for facts. Contracts 1.3.0 adds the `combined` extraction task. |
| `c0a76c1` | **Extraction.** One `generate_structured` call per chunk batch (about 2,500 tokens) on the gateway's `extraction` route, prompt `memory-extraction` v1. The model copies quotes and values and never gives offsets. The document sits in a fenced data block, its closing tag is neutralised, and the output has no instruction field. Dates are read by `dateparser` anchored to the document's upload time in the user's time zone; the model's reading is a fallback (confidence × 0.8) and a disagreement is recorded (× 0.9). |
| | **Verification: no fact without evidence.** A quote must be found in a chunk, exactly or with whitespace, quote marks and dashes normalised. An entity's name, and a claim's value, date or object, must be inside the quote. Identical quotes for separate items map to successive occurrences. Failures are stored as rejected proposals with a reason: `quote_not_found`, `value_not_in_evidence`, `date_not_in_evidence`, `object_not_in_evidence`, `unknown_subject`, `name_not_in_evidence`, `no_value`. |
| `edfa7f2` | **World state (C13 basic).** Facts keyed by `claim_key` (subject, predicate, qualifier), with the four dimensions kept apart: retention tier, claim status, claim stability (from the predicate), verification. Reason codes: `FIRST_EVIDENCE`, `REINFORCED`, `SAME_SOURCE_NEWER_VERSION` / `OLDER_SOURCE_VERSION`, `HIGHER_AUTHORITY` / `LOWER_AUTHORITY`, `NEWER_EQUAL_AUTHORITY` / `OLDER_EQUAL_AUTHORITY`, `UNRESOLVED_CONFLICT` (stable, equal authority: the fact is disputed with no current version), `USER_CONFIRMED` / `BELOW_USER_CONFIRMED`. Authority comes from the document's kind as the model classifies it (official, record, participant, personal, hearsay), and a claim marked hearsay is `informal_third_party`. Schedule facts get `valid_until` and `stale_after` at the event time; status facts are stale after 30 days, roles after 180, contacts after 365. |
| | **Commitments and goals.** Commitments are de-duplicated by description and stay `proposed` until confirmed; an owner that cannot be checked is dropped, leaving the status `uncertain`. Goals are proposals only (A9). |
| | **Confirmation path.** Claims under 0.6 confidence, every commitment and every goal wait for the user. Confirming a claim creates a `user_confirmed` version through the same rules; an item whose document was deleted cannot be confirmed. API: `GET /memory/facts` (current, or `include_history`), `GET /memory/commitments`, `GET /memory/confirmations`, `POST /memory/confirmations/{id}/confirm` and `/reject`, each with the exact quoted evidence. |
| | **Pipeline and deletion.** The `extractor` consumer runs on `document_version.parsed`. It is idempotent per version, model and prompt version, discards results for a document deleted meanwhile, and retries only when every batch failed at the provider. Deleting a document removes its evidence, runs, proposals and commitments. Fact versions left without evidence are deleted and the fact is re-decided from what remains, so a fact also stated elsewhere survives. Orphaned entities are removed, and evidence counts toward E12 residue. |
| `42a5b1b` | **E02 / E03 harness** (`autonoetic_eval.extraction_eval`). It runs the worker's own extraction code on each world document version, chunked by the backend chunker and anchored at its timeline upload time, then matches predictions to DS2 gold by kind (entity, claim, date with an equal resolved value, commitment) at IoU ≥ 0.5. It reports P/R/F1, schema validity after repair, tokens and cost, against the targets claim F1 ≥ 0.75, date F1 ≥ 0.9 and E03 ≥ 98%. |

## Done-when (§7) and verification

| Criterion | Result |
|---|---|
| E03 schema validity ≥ 98% after one repair | Measured by the harness and by run statistics (`repaired_calls`, `invalid_calls`). Unit-tested: an invalid first reply then a valid one counts as valid and repaired. **The real rate needs a model.** |
| Span-integrity tests pass | Every stored evidence span equals its chunk substring (integration). Normalised matching maps back to the source characters (unit). Wrong chunk labels are fixed only when unambiguous. |
| E02 claim F1 ≥ 0.75, date F1 ≥ 0.9 | **Harness proven, model not measured.** An oracle that proposes exactly DEV-01's gold scores **1.0 on all four kinds** (85 entities, 53 claims, 33 dates including the Roman Urdu date via the model fallback, 6 commitments) through the real extraction code. The plain stub scores 0. The real numbers come with F8's model on DEV-01/02 and VAL-01. |
| Facts without evidence are rejected | A hallucinated weight (`value_not_in_evidence`) and an invented quote (`quote_not_found`) are rejected and stored with reasons; the database requires content or deletion on every version. |
| Integration (PostgreSQL + Chroma, stub model) | 9 memory tests: upload → facts with exact evidence, rejected and pending items, run statistics; idempotent re-run; v2 supersedes v1 with history kept; a value restated after being superseded becomes current again; hearsay loses to the official notice (`LOWER_AUTHORITY`); two equal participant notes leave the examiner disputed; confirm and reject through the API (409 on a second decision, 404 on an unknown ID); deletion leaves E12 = 0 while a fact also stated elsewhere survives and orphaned entities go; fact versions refuse in-place edits; a real user's document never reaches a hosted model (run `failed` / `policy_blocked`, audited). |
| Isolation | The 9 new tables are in the fail-closed and RLS checks; the confirm and reject routes return 404 for another user's proposal. |
| Tests | Backend unit **128** (15 new); integration ****182 passed** against `postgres:16-alpine` + `chromadb/chroma:1.5.9` (10 new: 9 memory, 1 isolation route)**; eval 8 (2 new); contracts 60; ruff, format, mypy `--strict` clean; OpenAPI and the web client regenerated |
| GitHub CI | `mvp1-ci` all 6 jobs green on `42a5b1b` (run 45685179220): python, isolation, contract-drift, web (OpenAPI and client in sync), docker-build, secret-scan; `commit-policy` green |
| Cost | $0: every test uses the stub |

## Decisions and differences from the plan

- **One combined pass per batch** (`ExtractionTask.COMBINED`, contracts 1.3.0) instead of separate entity, claim, commitment and goal runs: one call per batch is cheaper and keeps claim subjects and commitment owners pointing at mentions from the same call. Single-kind tasks stay available.
- **Authority from the model's document classification.** Uploads carry no type, so the model labels each document's kind, and hearsay statements inside a document are marked per claim. This is an inference, recorded per evidence row; a user correction (MVP1 5) outranks it.
- **Exact-name entity matching joins same-name people without emails** (A1's stated limitation); different emails keep them apart. Identity resolution is MVP 2.
- **Status changes are recorded as outbox events** (`fact.version_created`, `fact.superseded`, `fact.disputed`, `fact.deleted`) with reason codes on the versions, not as separate audit rows.
- **Low-confidence threshold 0.6, provisional**, to be tuned on DEV worlds only, never on VAL-01.
- **Still MVP1 5:** user corrections of a fact, supersession of facts missing from a new document version, and the remaining conflict rules (corroboration escalation, material-claim review).

## Still open

- E02/E03 with F8's provisional model on DEV-01, DEV-02 and VAL-01; tune the prompt on DEV only.
- MVP1 5's remaining work, now unblocked; MVP1 8 screens for facts, evidence and confirmations.
