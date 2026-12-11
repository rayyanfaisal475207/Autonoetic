# Deterministic steps after extraction, and scorer 2, measured on saved DEV drafts (claim F1)

2026-12-12. Brief, Phase 1 steps 1–3, 5 and 6. **No model call:** each row replays the model drafts saved by two runs on DEV, [prompt v2](../mvp1-extraction-qwen-v2-drafts-dev3/README.md) and [prompt v4](../mvp1-extraction-qwen-v4-drafts-dev3/README.md) (Qwen3.5-4B `d8b0f5e9760c`, `datasets-mvp1-v0.1.0-dev.3`, the advisor's PC through an ngrok tunnel), through the deterministic steps and the verifier, and scores them against the gold. The same drafts always give the same scores (the replay of a run with no step equals the run's saved scores), so the differences below are the steps' alone, with none of the run-to-run variation of a new model run (±0.02 claim F1).

    AUTONOETIC_EXTRACTION_STEPS='["roles","spans","exclusions","names","tables","dates","dedupe"]' \
      uv run --package autonoetic-eval python -m autonoetic_eval.extraction_eval datasets/worlds/dev-01 \
      --replay eval/reports/mvp1-extraction-qwen-v2-drafts-dev3/extraction-dev-01.json --out …

Tuned on DEV-01 and DEV-02 only; VAL-01 was not read. Every rule comes from the written DS2 annotation rules ([ds2-coverage.md](../../../docs/evidence/ds2-coverage.md)) or a general language pattern; the unit tests use made-up text only (`services/backend/tests/unit/test_extraction_steps.py`). Files: the final replays [extraction-v2-steps-dev-01.json](extraction-v2-steps-dev-01.json), [extraction-v2-steps-dev-02.json](extraction-v2-steps-dev-02.json), their [breakdown](breakdown-v2-steps.md), and the grid script [grid.py](grid.py).

## The steps (`AUTONOETIC_EXTRACTION_STEPS`, each selectable; empty is the MVP 1 behaviour)

| Step | Module | What it does | DS2 basis |
|---|---|---|---|
| `roles` | `extraction/roles.py` | A person the model listed, named with a role cue word (nearest cue before the name in its clause, "X (sponsor)", "X will join as co-supervisor", or a column headed "Owner"), whom no claim already gives a role there, gets the claim with the sentence as its quote: `supervised_by` (subject the document's project, course, organisation or event; else the document itself) for authority cues, `works_on` (only when the line names the project) for working cues. Never for authorship, issuer, greeting, address or attendance cues, "Ask X", or policy wording. A `supervised_by` written backwards (person as subject) is turned round | Rule 2 "Roles" and its cue lists; rule 5 and the audit's clarifications |
| `spans` | `extraction/spans.py` | A value extended to its whole phrase inside its quote: the status phrase after a short label up to the end of the sentence or a ", so / because" clause; "<amount> per / a <unit>"; "<number> <things> in <Place>"; a whole bulleted item for `topic_of`; "Title: subtitle"; an `assessment_weight` cut to its percentage | Rule 1 ("the span is the value exactly as written: … the percentage or amount, … the status phrase, the scope item"), review notes ("spanned whole") |
| `exclusions` | `extraction/exclusions.py` | Dropped: a value that is policy wording or a change description; a person claim whose cue is authorship, an issuer, an address or attendance list, or an instruction without a role word; a role given only in policy wording; fragments (one lowercase word, a value starting with a modal or a preposition, a deadline or due date with no day or time); unmarked checklist items | Rule 5 "Not gold" |
| `names` | `extraction/names.py` | An entity name written with other punctuation than the text ("ABC-12 Roof Works" for "ABC-12: Roof Works") is re-anchored to the text when exactly one such text exists, so its claims are not lost as `unknown_subject` | (verifier repair; no rule changed) |
| `tables` | `extraction/tables.py` | A row of a table with a date and a place column (an itinerary, a timetable) whose label the model listed no entity for becomes an `event` entity, so the existing table complement gives its date and place a subject | (complement of the existing table rule) |
| `dates` | `extraction/names.py` | A `date_text` with other separators than its quote ("… 2026 at 10:00" for "… 2026, 10:00"), same words in the same order, takes the quote's wording, so the verifier reads it | (verifier repair) |
| `dedupe` | `extraction/spans.py` | A later claim whose text value is the same as, or part of, an earlier claim's value where their quotes overlap is dropped: one statement, one claim (the same value stated in two places stays two claims) | Rule 1, "one claim per statement" |

Order in `finish_batch`: `names`, `dates`, the e-mail complement, `tables`, the table complement, `spans`, `dedupe`, `exclusions`, `roles`, then verification.

## Scorer 2: role claims scored on the person's name (Phase 1 step 6)

**The mismatch.** DS2 rule 2: "A person named with a role word toward a subject is a claim, and **the span is the name** … For `works_on`/`member_of` the subject is the person and the value is the project." Scorer 1 (`extraction_eval`) scored every claim on its *value* span. A `works_on` claim stored exactly as the rule says (subject the person, value the project) therefore has its value span on the project's name and **can never match** the gold span on the person's name: it counts as one false positive and one miss. Rule 1 still spans a scope item given as text ("X will build **the web client**"), and the gold does both.

**The fix** (`fix(eval)` commit, test `test_a_role_claim_is_scored_on_the_persons_name_as_the_ds2_rule_spans_it`): a `works_on` or `member_of` claim **whose value is an entity and whose subject is a person** is scored on the person's name inside its quote; every other claim, including a scope item given as text, is scored on its value as before. `--replay --role-span value` reproduces scorer 1. The gold, the cases and the stored facts are unchanged. It is the scorer's reading of a written rule, so Rayyan should confirm it (handover).

**How much of the gain is the scorer:** +0.006 with no step (0.568 → 0.574), **+0.014 with all steps (0.764 → 0.778)**. Every number below is given with both scorers.

## Result, pooled DEV-01 + DEV-02 (claim tp / fp / fn; target claim F1 ≥ 0.75, date F1 ≥ 0.9)

Prompt v2 drafts:

| Steps | Claim F1, scorer 1 (P, R) | tp / fp / fn | Claim F1, scorer 2 | Date F1 | Commitment F1 | Entity F1 |
|---|---|---|---|---|---|---|
| none (MVP 1) | 0.568 (0.632, 0.515) | 84 / 49 / 79 | 0.574 | 0.919 | 0.645 | 0.550 |
| `roles` alone | 0.633 | 99 / 51 / 64 | 0.652 | 0.919 | 0.645 | 0.550 |
| `spans` alone | 0.621 | 91 / 39 / 72 | 0.628 | 0.919 | 0.645 | 0.550 |
| `exclusions` alone | 0.622 | 84 / 23 / 79 | 0.622 | 0.919 | 0.645 | 0.542 |
| `names` alone | 0.572 | 85 / 49 / 78 | 0.579 | 0.928 | 0.645 | 0.549 |
| `tables` alone | 0.587 | 88 / 49 / 75 | 0.593 | 0.919 | 0.645 | 0.544 |
| `dates` alone | 0.568 | 84 / 49 / 79 | 0.574 | 0.928 | 0.645 | 0.550 |
| `dedupe` alone | 0.570 | 84 / 48 / 79 | 0.576 | 0.919 | 0.645 | 0.550 |
| roles + spans | 0.684 | 106 / 41 / 57 | 0.703 | 0.919 | 0.645 | 0.550 |
| + exclusions | 0.735 | 107 / 21 / 56 | 0.749 | 0.919 | 0.645 | 0.550 |
| + names | 0.740 | 108 / 21 / 55 | 0.753 | 0.928 | 0.645 | 0.549 |
| + tables | 0.757 | 112 / 21 / 51 | 0.770 | 0.928 | 0.645 | 0.542 |
| + dates | 0.757 | 112 / 21 / 51 | 0.770 | 0.936 | 0.645 | 0.542 |
| **+ dedupe (all seven)** | **0.764 (0.862, 0.687)** | **112 / 18 / 51** | **0.778** | **0.936** | **0.645** | 0.542 |

Per world, all seven, scorer 2: DEV-01 claim 0.818 (P 0.892, R 0.755), DEV-02 0.714 (P 0.851, R 0.615).

Prompt v4 drafts (extraction `max_tokens` 4,096):

| Steps | Claim F1, scorer 1 | Scorer 2 | Date F1 | Commitment F1 |
|---|---|---|---|---|
| none | 0.660 (0.741, 0.595) | 0.667 | 0.842 | 0.688 |
| all seven | 0.757 (0.826, 0.699) | 0.757 | 0.921 | 0.688 |

### Prompt combinations (Phase 1 step 5)

| | Claim F1, scorer 1 / 2 | Date F1 | Commitment F1 | Model work |
|---|---|---|---|---|
| **v2 + all steps** | **0.764 / 0.778** | **0.936** | 0.645 | one run (DEV 11 min 48 s) |
| v4 + all steps | 0.757 / 0.757 | 0.921 | 0.688 | one run, `max_tokens` 4,096 (15 min 0 s) |
| v4's claims + v2's dates and commitments, all steps (offline merge of the two runs' drafts) | 0.754 / 0.761 | 0.936 | 0.645 | both runs (26 min 48 s) |

With the steps, prompt v2 is as good as v4 on claims and better on dates, in one cheaper run, and v4's commitments fell to 0.250 on VAL-01 ([v4 on VAL-01](../mvp1-extraction-qwen-v4-val/README.md)). No merge is needed: **v2 stays the prompt.**

### What was not done or did not help

- **The value pass** (Phase 1 step 4): with all steps, 0.745 / 0.751 against 0.764 / 0.778, and 50–80% more extraction time ([report](../mvp1-extraction-qwen-v2-valuepass-dev3/README.md)). Not adopted; an option, off by default.
- **`qwen3.5:9b`** (Phase 1 step 7): not on the model host (`/api/tags` lists `qwen3.5:4b`, `qwen3-embedding:0.6b` and `bge-m3` on 2026-12-12), so not run.
- Left on DEV (scorer 2, all seven steps; [breakdown](breakdown-v2-steps.md)): 49 missed claims (`topic_of` 28: not extracted; `works_on` 8: a working role whose line doesn't name the project, so the verifier, which needs the value inside the quote, can't keep it; `assessment_weight` 4; `supervised_by` 5) and 16 false positives (scope and policy sentences that need reading, claims inside commitments, two status phrases at a second occurrence).

## Decision on the default

On DEV, all seven steps raise claim F1 by 0.196 (scorer 1) and date F1 by 0.017, leave commitment F1 unchanged, and lower entity F1 by 0.008 (the four itinerary rows become event entities, which the gold does not span; entity F1 has no target). Because the steps also change what goes into memory, the answers were measured on DEV with them before the default changed: see the DEV baseline reported with the default change.
