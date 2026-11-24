# Evidence — MVP1 3 Parse, chunk and project

| Field | Value |
|---|---|
| Epic | MVP1 3 — Parse, chunk and project (mvp1/README.md §7) |
| Lane | P — Platform / backend |
| Status | **Done**, with one dependency open: the real embedding model (lane M, adjustment A2) |
| Recorded | 2026-11-25 |
| Final commit verified | `acbec05` |

## What was delivered

| Commit | Module |
|---|---|
| `46fcfe8` | Parsers: PDF (pypdf; pages without a text layer counted → `partial`), DOCX (python-docx headings, lists, tables; raw-XML fallback), TXT (BOM, UTF-8, `charset-normalizer`; Markdown headings). One canonical text per document. |
| `f3cee84` | Deterministic heading-aware chunker (exact substrings; UUIDv5 IDs; sentence splitting for long paragraphs). Migration `0006_chunks`: `chunks` with a generated `tsvector` (English, or `simple` for Roman Urdu) and a GIN index, `embedding_refs`, `consumer_offsets`, `reconciliation_runs`. Idempotent parse service consuming `source_item.changed`. |
| `cb9377e` | `Embedder` interface (hashing stand-in for dev/CI; HTTP client for a text-embeddings-inference server), Chroma vector store (per user and model, vectors and metadata only, telemetry off), the chunk projector, and the event dispatcher with consumer offsets. |
| `fb87895` | Reconciliation (missing, stale, orphaned) and full rebuild from PostgreSQL. |
| `4244ab6` | Celery app and outbox relay process; Compose `memory` profile (Chroma, worker, relay). |
| `acbec05` | E01 scorer and CLI, generated gold corpus, unit tests and pipeline integration tests. |

## Done-when (plan) → evidence

| Criterion | Evidence |
|---|---|
| E01 parsing char-F1 ≥ 0.98 on DS3 | **Mean 1.000 (minimum 1.000) on the generated gold corpus** (6 files: multi-line PDFs, styled DOCX with headings, list and table, UTF-8 / UTF-16 Roman Urdu / cp1252 TXT). **DS3 itself (60 files, dataset lane) doesn't exist yet.** Run `python -m autonoetic.parsing.quality <folder>` on it when it does. |
| Chunk IDs deterministic | Same document → same IDs; a different version → disjoint IDs; every chunk equals `canonical[char_start:char_end]`, also enforced by a database CHECK |
| Projection idempotent | The same event delivered 3 times plus a full outbox re-publish → 1 chunk and 1 vector; consumer offsets skip repeats |
| Chroma rebuild equals the original | After drift repair and after `rebuild_user`, the collection's IDs, embeddings and metadata equal the original exactly |

## Verification

| Check | Result |
|---|---|
| Backend unit tests | 84 passed |
| Integration tests on `postgres:16-alpine` + `chromadb/chroma:1.5.9` (isolation, foundation, contract, accounts, documents, pipeline) | **126 passed** |
| Pipeline scenarios | End to end; per-tenant keyword search (`websearch_to_tsquery`, stemmed); Roman Urdu kept with the `simple` dictionary; replacement keeps v1 chunks and adds v2; redelivery changes nothing; no-text PDF → `parsed`, `searchable = false`, `no_text`; unreadable bytes → `failed`, `parse_error`; reconciliation found and fixed 1 missing, 1 stale and 1 orphaned vector |
| ruff, format check, mypy `--strict` | Clean |
| GitHub CI on `acbec05` | `mvp1-ci` pass: python, isolation (with Chroma), contract-drift, docker-build, secret-scan (run 45493252293). `commit-policy` pass (run 45493252220). |
| Docker `memory` profile | Upload → relay → worker `parser` → `chunks.created` → worker `chroma_projector`; the SSE stream reports `parsed`; PostgreSQL holds 2 chunks and the user's Chroma collection holds 2 vectors. The backlog from an earlier upload was also processed when the worker started. |

## Decisions and differences from the plan

- **Embedding model not downloaded yet.** Choosing and serving the model is lane M's decision (A2: provisional `bge-base-en-v1.5`). The weights are a download of about 70–440 MB, and C: had about 1 GB free. Until it's chosen, the hashing embedder runs dev, CI and the Docker stack. It's deterministic and fine for testing projection, rebuild and reconciliation, but **it is not semantic and must not be used for retrieval evaluation**. Switching is configuration only: set `AUTONOETIC_EMBEDDER=http`, the server URL and the exact model version. Vectors record their model version, so reconciliation re-projects everything after a change.
- **No pdfplumber yet.** pypdf scores 1.0 on the generated corpus. pdfplumber gets added if DS3's layout-hard files (tables, multi-column pages) show a gap.
- **Approximate token counts** (words and punctuation), so no tokenizer model is needed. The embedding model's own length limit applies at embedding time.
- **Language tagging** is a small Roman Urdu word list used only to pick the keyword dictionary. It isn't a language-identification model.
- **`projection_status`** from the plan isn't created: `embedding_refs` covers Chroma. It arrives with Neo4j in MVP 2.
- **Reconciliation runs per user.** A scheduled run over all users needs an operator role and is planned with MVP4 7 (operations).
- **`packaging` is now declared explicitly.** Celery's Redis transport needs it, and the worker image crashed without it.

## Still open

- **Lane M:** choose the embedding model and serving route (a text-embeddings-inference image, or a small fastembed/ONNX server), then record it in `config/models/registry.yaml`.
- **Dataset lane:** DS3, then run E01 on it.
- **MVP1 6** uses these chunks: keyword (`tsv`), semantic (Chroma) and structured retrieval, each candidate revalidated against PostgreSQL and `source_eligible`.
