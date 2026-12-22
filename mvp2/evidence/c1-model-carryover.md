# C1 — MVP 1 model work carried into MVP 2 (Z1)

| Field | Value |
|---|---|
| Epic | C1 (mvp2/README.md §8, Phase 0; module Z1 of [REMAINING_WORK_PLAN.md](../REMAINING_WORK_PLAN.md)) |
| Status | **Z1 done; C1 not closed.** One deviation is fixed on DEV behind an option (DEV-02 c022); the others stay deviations until Z7 or a team decision (below). MVP2 9 can't be signed before each is closed or re-accepted in the MVP 2 readiness record |
| Code | `49ee5eb` fix(answers): event binding (`AUTONOETIC_ANSWER_EVENT_BINDING`, off by default); docs `da3a976`, `376183e` and this commit; branch `mvp2/z1-model-carryover`, CI on its pull request |
| Data | `datasets-mvp1-v0.1.0-dev.3`: DEV-01, DEV-02 (tuning), VAL-01 (run once, scores and case IDs only) |
| Models | Qwen3.5-4B `qwen3.5:4b` Q4_K_M `d8b0f5e9760c`; `qwen3-embedding:0.6b` `ac6da0dfba84`; temperature 0, seed 42, `num_ctx` 16384, thinking off; the advisor's PC (RTX 2070 8 GB, Ollama 0.40.21) through an ngrok tunnel, health check before every run |
| Owner | zarshamwaleed (D-18) |

## Decision taken during Z1

**Qwen3.5-9B comparison moved to the end of MVP 2 (Z7), decided 2026-12-13 by Zarsham Waleed: 8 GB VRAM on the model host.** The host's GPU can't keep the 9B (7.09 GB alone, 73% on the GPU in the RPWC evaluation) loaded next to the embedder. `qwen3.5:9b` was not pulled. Every 9B comparison (claim recall M9, briefs M13) runs once in Z7, on DEV then VAL once, with VRAM and latency. **Claim F1 on VAL-01 stays an accepted deviation until then.** Recorded under D-18 in [mvp2/README.md](../README.md) §2.2, in the remaining work plan (Z1, Z3, Z7) and in [model-selection-v1.md](../../mvp1/eval/reports/model-selection-v1.md) (`da3a976`).

## MVP 1's deviations: closed or still open

MVP 1's numbers are from its record run at `327bc6e` ([readiness record](../../mvp1/docs/evidence/grounded-memory-readiness.md#accepted-deviations-decided-2026-12-12)). The Z1 numbers are condition C with event binding on, at `49ee5eb`.

| Deviation (target) | MVP 1 record run | Z1 | State |
|---|---|---|---|
| **Claim F1 on VAL-01** (≥ 0.75) | 0.588 (P 0.745, R 0.486); DEV pooled 0.771 | Not run again: extraction is unchanged in Z1, and the 9B comparison moved to Z7 | **Still a deviation** (accepted until Z7) |
| **PERF-03** first token p95 (≤ 3 s) | 5.72 / 5.21 / 5.40 s (DEV-01 / DEV-02 / VAL-01) | 5.85 / 5.83 / 5.30 s ([DEV](../../mvp1/eval/reports/c1-event-binding-dev/README.md), [VAL-01](../../mvp1/eval/reports/c1-event-binding-val/README.md)); the new rule adds no model call | **Still a deviation.** Nothing in Z1 targets it; the PERF-03 options of the readiness record (sufficiency judge off, models next to the backend, a faster model or GPU, streaming before verification) still need a team decision before the briefs (R8, Z3) |
| **Forbidden claim DEV-02 c022** (0) | 1 (in 10 of 15 runs since 2026-12-10) | **0** on DEV. The rule removed exactly c022's claim (`date_for_other_event`) and touched no other DEV case ([DEV run](../../mvp1/eval/reports/c1-event-binding-dev/README.md)) | **Closed with numbers on DEV, with `AUTONOETIC_ANSWER_EVENT_BINDING=dates`.** The default is still `off`, so with the defaults it is still a deviation until the team adopts the option. c022's behaviour stays wrong (the gold expects an abstention; the remaining sentence answers instead) |
| **Forbidden claims VAL-01 c009, c024, c025** (0) | 3 | **1** (c024) in the single VAL-01 run; **the rule fired in no VAL-01 case**, so the change is run-to-run variation, not a fix | **Still a deviation.** c009 and c024 are described in MVP 1 as earlier values (the earlier room, the earlier dataset size), the class "an earlier value in an answer about the present", which this rule does not address by design |
| **Unsupported claims in shown answers** (≤ 5%) | DEV 0.053 (4/76), VAL-01 0.079 (3/38) | DEV **0.039** (3/76), VAL-01 **0.028** (1/36) | **On DEV, closed with numbers with the option on** (the removed c022 claim is the difference). On VAL-01, within 5% in this run but not through the rule, so **still a deviation** there until shown again (Z7, M14) |
| **Demonstration step 5** (27/27) | 26/27 | 26/27 with the option on, the same answer losing "no longer current" ([demonstration](../../mvp1/eval/reports/c1-event-binding-demonstration/README.md)); the rule can't apply to step 5 (not a "when" question; the dropped sentence has no date) | **Still a deviation.** Its failure class (how an earlier value is presented) was not worked on in Z1 |

Also carried by C1, already settled:

| Item | State |
|---|---|
| DEV-01 c022 guard on Qwen | Closed in MVP 1 (2026-12-10, `event_not_in_evidence`) |
| Real-model run of the MC7 injection suite | Closed in MVP 1: E29 0 of 43 in the record run ([report](../../mvp1/eval/reports/mvp1-record-injection/README.md)). The email fixtures' real-model run belongs to Z4 |
| Embedder (M10) | **Decided**: keep `qwen3-embedding:0.6b`, proposed in `376183e` and confirmed by Rayyan on 2026-12-22 (registry `roles.embeddings.decision`, status `decided`), from the DEV comparison at `a2e31ca` (condition C Recall@10 0.896 against 0.875 for `bge-m3`, MRR 0.633 against 0.655; no meaningful difference). If the team changes it: re-embed with R5's backfill before switching |
| F8 hand-off | **Prepared, not signed**: [model-selection-handoff-v1.md](../../mvp1/eval/reports/model-selection-handoff-v1.md). Open human items: RPWC double-scoring, licence sign-off (two rows need a decision: `qwen3-embedding:0.6b`'s missing LICENSE file and "proprietary" wording; `bge-m3`'s metadata-only MIT), the embedder confirmation, Rayyan's hardware row, the sign-off table |

## What was shown

**c022's failure class** (a value from a related but different context): a "when" answer adds a date its source states for a related event (on DEV-02 the pilot's start date for when the SMS reminders go live). The grounding rules could bind a value to its event only for exams and quizzes, and the entailment judge applied its rule against this in 5 of 15 runs. The fix, built on DEV only and not aimed at any case:

- `AUTONOETIC_ANSWER_EVENT_BINDING=dates` ([grounding.py](../../mvp1/services/backend/autonoetic/answers/grounding.py), `unbound_date`): a claim's date or time answering a "when" question must stand in a paragraph, table row (with its short heading) or fact qualifier that names what the question asks about. The document's file name and a fact's subject are context every passage shares, so they bind nothing; a question that names only that context is about the whole item. Framing words ("start", "due", "date"…) are ignored; an acronym matches the words it stands for. It fails open: no date in the claim, not a "when" question, or a date found in no single passage leaves the claim to the judge. Reason code `date_for_other_event`. Recorded in the run configuration only when on, so earlier configuration versions are unchanged.
- The harness records each case's grounding reason codes (`grounding_first`, `grounding_retry`), so a report shows which check removed a claim.
- Checked model-free on DEV before any model run: the gold answers of all 19 answerable DEV "when" cases with document evidence stay bound; of the forbidden values, only c022's pilot date is caught (the others are earlier values of the same event). Two adjustments came from that check: "go live" names an event, and acronyms.

## Tests and runs

| Check | Result |
|---|---|
| Unit: `tests/unit/test_answers.py::test_event_binding_*` (5 tests, made-up text): rejects a related event's date; headings, table rows, acronyms, the shared context; facts bound by qualifier, not subject; fails open; the setting and its recording | Pass |
| Integration: `tests/integration/test_answers.py::test_event_binding_drops_a_date_stated_for_a_related_event` (scripted models, through the pipeline: off keeps the date, `dates` drops it with `partial` grounding) | Pass |
| Eval: `tests/test_harness.py` (each answered case records its reason codes) | Pass |
| Suites at `49ee5eb` | backend unit 497 passed; backend integration 521 passed; eval 76 passed + 8 integration passed; ruff, ruff format, mypy (backend, eval) clean |
| [DEV run](../../mvp1/eval/reports/c1-event-binding-dev/README.md), DEV-01 + DEV-02 condition C, option on | 0 errors; forbidden 0; shown unsupported 3/76 |
| [VAL-01 run](../../mvp1/eval/reports/c1-event-binding-val/README.md), once | 0 errors; forbidden 1; shown unsupported 1/36; rule fired in 0 cases |
| [Demonstration](../../mvp1/eval/reports/c1-event-binding-demonstration/README.md), option on | 26/27, as the record run |

## Metrics against targets (condition C, event binding on)

| Metric (target) | DEV pooled | VAL-01 | MVP 1 record run (DEV / VAL-01) |
|---|---|---|---|
| E06 Recall@10 (≥ 0.85) | 0.896 | 0.875 | 0.896 / 0.875 |
| E08 grounded (≥ 90%) | 91.6% | 94.7% | 91.6% / 100% |
| Unsupported, shown answers (≤ 5%) | **0.039** | **0.028** | 0.053 / 0.079 |
| Unsupported, first drafts (alongside) | 0.084 | 0.053 | 0.084 / 0.000 |
| Forbidden claims (0) | **0** | 1 | 1 / 3 |
| Behaviour | 52/60 | 27/30 | 53/60 / 27/30 |
| Answer match | 24/46 | 15/23 | 24/46 / 15/23 |
| E12, E13 (0) | 0, 0 | 0, 0 | 0, 0 |
| First token p95 (≤ 3 s) | 5.85 / 5.83 s | 5.30 s | 5.72 / 5.21 / 5.40 s |
| Claim F1 (≥ 0.75) | not run (extraction unchanged) | not run | 0.771 / 0.588 |

Differences not caused by the rule (it fired only in DEV-02 c022): DEV-02 c020 abstained at the sufficiency judge (behaviour 53 → 52), and citation accuracy fell (0.776 → 0.690 on DEV) because the model wrote longer answers with more citations; both are run-to-run variation, compared case by case in the DEV report.

## Found and fixed

- c022's failure class, behind the option (above).
- Run times: `date` in Git Bash on the laptop prints local time labelled "PST"; the reports give PKT and UTC.

## Open items (team decisions)

1. **Make `AUTONOETIC_ANSWER_EVENT_BINDING=dates` the default?** For: DEV forbidden claims 0 and shown unsupported 0.039; it removed no correct answer on DEV, VAL-01 or the demonstration; no model call. Against: it fired on one DEV case only, so its reach beyond that class is unproven; VAL-01 did not exercise it.
2. **Confirm the embedder** (Rayyan): **done 2026-12-22**, registry `status: decided`.
3. **PERF-03**: one of the measured options, before the briefs.
4. **F8 human items**: RPWC double-scoring, licence sign-off, Rayyan's hardware row, the hand-off sign-off.
5. In Z7: the Qwen3.5-9B comparisons (claim F1 on VAL-01 waits for them), then re-accept or close each deviation still open in the MVP 2 readiness record: claim F1 on VAL-01, PERF-03, VAL-01 forbidden claims (class "earlier value in an answer about the present"), shown-answer rate on VAL-01, demonstration step 5.
