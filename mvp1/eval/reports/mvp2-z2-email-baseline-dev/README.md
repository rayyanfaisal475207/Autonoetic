# Z2 baseline: extraction on DEV email and documents with the MVP 1 configuration

2026-12-13 12:28–12:58 PKT (07:28–07:58 UTC). The baseline for M11: the extraction defaults MVP 1 recorded, run on DEV-01 and DEV-02, on **every message the app can read** (DS5 email gold, `mvp2/extraction.jsonl`) and on the MVP 1 document versions (DS2 gold). Its saved drafts are reused, with no model call, for the relation baseline and the relation call (see [mvp2-z2-relations-v1-dev](../mvp2-z2-relations-v1-dev/README.md)). An earlier attempt was stopped without a result: [mvp2-z2-email-baseline-dev-attempt1](../mvp2-z2-email-baseline-dev-attempt1/README.md).

    uv run --env-file .env --package autonoetic-eval python -m autonoetic_eval.mvp2_extraction datasets/worlds/dev-01 datasets/worlds/dev-02 --sources emails,documents --out eval/reports/mvp2-z2-email-baseline-dev/mvp2-extraction.json

| Field | Value |
|---|---|
| Code | `mvp2/zarsham` at `594b656` (the merge of `main`, contracts 1.5.0), plus the uncommitted Z2 runner (`autonoetic_eval/mvp2_extraction.py`, committed with the email section) |
| Dataset | DEV-01 and DEV-02 rebuilt with `main`'s generator (`6a43138`) before any measurement: email gold 64 and 61 spans, DS2 document gold 218 and 162 spans, relation gold 50 and 48 rows |
| Model | Qwen3.5-4B (`qwen3.5:4b`, Q4_K_M, `d8b0f5e9760c`), the `.env` extraction route: temperature 0, seed 42, `num_ctx` 16384, thinking off, `max_tokens` 2048 |
| Settings | the defaults: extraction prompt v2, all seven extraction steps, value pass off, `AUTONOETIC_INJECTION_SCAN=all`, email section off (`AUTONOETIC_EXTRACTION_EMAIL_SECTION=off`), relations off, commitments v1 |
| How an email is read | exactly as the worker reads it: the `.eml` through `autonoetic.email` (subject, header paragraph, new body text; quoted text and the signature removed), the backend chunker, the injection detector on every email chunk, `provenance="email"`, the message's `Date` as the anchor. The gold text is the new body; predictions are shifted to it, and a prediction from the subject or header lines matches nothing |
| Hardware | the advisor's PC (RTX 2070, 8 GB, Ollama 0.40.21) through an ngrok tunnel; health check passed before the run; latency includes the tunnel's round trip |
| Run | 0 failed sources, 0 provider retries; E03 404/404 structured calls valid (1 repaired); DEV-01 880 s, DEV-02 861 s |
| Data | synthetic only (ADR 004); DEV only |

## Result (E02 matcher: same kind, IoU ≥ 0.5, dates by resolved value)

**Email gold** (137 messages: 65 DEV-01, 72 DEV-02):

| | Claim F1 (P, R) | Date F1 (P, R) | Commitment F1 (P, R) | Entity F1 |
|---|---|---|---|---|
| DEV-01 | 0.217 (0.139, 0.500) | 0.968 | 0.375 (0.667, 0.261) | 0.082 |
| DEV-02 | 0.067 (0.038, 0.250) | 0.769 | 0.647 (0.786, 0.550) | 0.008 |
| **DEV pooled** | **0.132** (0.080, 0.389); tp 7, fp 81, fn 11 | **0.866** (0.873, 0.859) | **0.515** (0.739, 0.395); tp 17, fp 6, fn 26 | 0.042 |

Extraction time per message: p50 7.4 s / 8.2 s, p95 10.8 s / 12.3 s (DEV-01 / DEV-02), two calls each (answer and gleaning).

**DS2 document gold** (the same code and settings as MVP 1's record run):

| | Claim F1 (P, R) | Date F1 | Commitment F1 | Entity F1 |
|---|---|---|---|---|
| DEV pooled | 0.771 (0.869, 0.693); tp 113, fp 17, fn 50 | 0.936 | 0.645 | 0.542 |

The documents reproduce the [record run](../mvp1-record-extraction/README.md) (claim F1 0.771, tp 113 / fp 17 / fn 50 in both; date F1 0.936 against 0.937, inside the run-to-run variation): the runner adds nothing of its own.

## What the email numbers show

- **Claims.** 39 of the 81 false positives come from the header lines: `email_of` and `handle_of` claims built from the From, To and Cc addresses (the header is not gold: it is not a statement of the message). The rest are body phrases the gold does not hold (a course code, "about ten pages", a status word).
- **Commitments.** Recall 0.395: the model turns "I will email the internship contract by Friday 6 March." into a `has_deadline` claim and lists no commitment at all (in 17 of the 23 DEV-01 commitments, including every "I will … by <date>" sentence of the sender's).
- **Entities.** Every person on the From, To and Cc lines becomes an entity, quoted from the header (entity F1 is not a target).

These are what the email section addresses: [mvp2-z2-email-section-dev](../mvp2-z2-email-section-dev/README.md).

## Relations and commitment owners (relation gold, no model call)

Scored by `autonoetic_eval.mvp2_relations` on this run's drafts ([relations.json](relations.json)). The baseline relations are MVP 1's: the main answer's `supervised_by`, `member_of` and `works_on` claims read as relations.

| DEV pooled | Value |
|---|---|
| Relations (subject, predicate, object): P / R / F1 | 0.326 / 0.441 / **0.375** (tp 15, fp 31, fn 19; 1 Drive-only gold row out of reach) |
| Proposals with the gold's predicate and object but another subject (wrong owner) | 12 (17 before a scorer fix for parts given as text, [mvp2-z2-relations-v1-dev](../mvp2-z2-relations-v1-dev/README.md)) |
| Commitment owners, the text names the owner: correct / wrong / left uncertain | 13 / 10 / 2 (owner accuracy 0.52) |
| The text names nobody: kept uncertain / owner given silently | 0 / 1 |
| Commitments matched to a gold row | 27 of 63 |

Wrong owners are mostly a reversed `member_of` ("StudySync member_of Hira Siddiqui" for "Group members: Hira Siddiqui, …") and a project's supervisor given to another entity. Wrong commitment owners are mostly a to-do item given to the person it mentions ("Send Grace Liu the revised UAT plan" owned by Grace Liu, not the user).
