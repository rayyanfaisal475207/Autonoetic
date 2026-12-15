# C1 step 3: event binding on DEV (DEV-01, DEV-02; condition C)

`uv run --env-file binding.env --package autonoetic-eval python -m autonoetic_eval.baseline --throwaway dev-01 dev-02 --conditions C --cases --out eval/reports/c1-event-binding-dev`, 2026-12-13 01:09–01:30 PKT (2026-12-12 20:09–20:30 UTC), git `49ee5eb`. Z1 step 3 (c022's failure class, M9): the DEV measurement of `AUTONOETIC_ANSWER_EVENT_BINDING=dates` ([`49ee5eb`](../../services/backend/autonoetic/answers/grounding.py)). `binding.env` is `.env` with that one line added; every other setting is the default of the chosen MVP 1 configuration. Run once; no rerun, nothing tuned after it.

| Field | Value |
|---|---|
| Settings | **event binding `dates`** (the only change from the defaults); extraction prompt v2 with all seven extraction steps, value pass off; `AUTONOETIC_INJECTION_SCAN=all`; answer prompt v2; grounding judge v4; sufficiency judge v2, on; `unsupported_claims drop`; `past_filter 2`; `release batch` |
| Dataset | `datasets-mvp1-v0.1.0-dev.3` (gold spans 218 / 162, worlds rebuilt in this worktree and checked) |
| Models | Qwen3.5-4B (`qwen3.5:4b`, Q4_K_M, `d8b0f5e9760c`) for extraction, answers and both judges; `qwen3-embedding:0.6b` (`ac6da0dfba84`); temperature 0, seed 42, `num_ctx` 16384, thinking off |
| Hardware | the advisor's PC (RTX 2070, 8 GB, Ollama 0.40.21, one slot; `qwen3.5:4b` 3.44 GB and `qwen3-embedding:0.6b` 1.01 GB loaded, both 100% GPU, before and after the run) through an ngrok tunnel; **latency includes the tunnel's round trip**. Health check passed before the run |
| Run health | 0 case errors; replay 67 / 64 model calls; deletions 2/2 per world, E12 residue 0; E13 0 |
| Data | synthetic only (ADR 004). DEV only |

Files: [baseline-summary.md](baseline-summary.md) (the harness's summary), [dev-01.md](dev-01.md), [dev-02.md](dev-02.md), `*-cases.json` (per case, now with each claim's grounding reason codes, `grounding_first` / `grounding_retry`).

## What the rule did

It rejected a claim in **one case of 60: DEV-02 c022**, and nowhere else. The first draft answered the unanswerable "When do the Northwind SMS reminders go live?" with two claims, the second being the pilot's start date; grounding gave `["supported", "date_for_other_event"]`, `drop` removed the date, and the shown answer is "The Northwind SMS reminders are scheduled to go live in phase two, after the pilot." **Forbidden claims 0** in c022. The entailment judge had passed that same claim in 10 of 15 earlier runs; here the rule decided it before the judge was asked.

c022's behaviour is still wrong: the gold expects an abstention, and the remaining sentence answers instead (grounded and true; see the readiness record's note that whether the gold should accept it is a dataset question, unchanged here). It still counts as one unsupported shown claim.

No other case had a claim rejected by the rule (every other case's reason codes are free of `date_for_other_event`), so it removed no correct answer on DEV.

## Condition C against the targets, and against the record run

The record run ([mvp1-record-baseline](../mvp1-record-baseline/README.md), `327bc6e`, event binding not available) is the control: same models, data and defaults.

| Metric (target) | DEV-01 | DEV-02 | **DEV pooled** | Record run, DEV pooled |
|---|---|---|---|---|
| E06 Recall@10 (≥ 0.85) | 0.875 | 0.917 | **0.896** | 0.896 |
| Behaviour | 26/30 | 26/30 | 52/60 | 53/60 |
| Answer match | 14/23 | 10/23 | 24/46 | 24/46 |
| **Forbidden claims (0)** | 0 | 0 | **0** | 1 (DEV-02 c022) |
| Answered | 22 | 22 | 44 | 45 |
| E08 grounded (≥ 90%) | 92.1% (35/38) | 91.1% (41/45) | **91.6%** (76/83) | 91.6% (76/83) |
| **Unsupported claims, shown answers (≤ 5%)** | 2/35 (0.057) | 1/41 (0.024) | **3/76 (0.039)** | 4/76 (0.053) |
| Unsupported claims, first drafts (reported alongside) | 3/38 (0.079) | 4/45 (0.089) | 7/83 (0.084) | 7/83 (0.084) |
| Citation accuracy | 0.690 (29/42) | 0.690 (29/42) | 0.690 | 0.776 (59/76) |
| E12, E13 | 0, 0 | 0, 0 | 0, 0 | 0, 0 |

The shown claims counted: DEV-01 c026 (2: another event named as the hackathon after its only source was deleted, a different failure, unchanged) and DEV-02 c022 (1: the sentence left after the date was dropped).

**Differences not caused by the rule** (it fired only in c022), compared case by case with the record run:

- DEV-02 c020 abstained (`judge_insufficient`: the sufficiency judge, before any answer or grounding), where the record run answered it: behaviour 27 → 26 on DEV-02.
- Citation accuracy 0.776 → 0.690: in seven answered cases the model wrote longer answers with extra claims and citations (for example DEV-02 c005, c009, c001), all passing grounding; the cited items are fewer of the gold's. Answer match is unchanged (24/46).

Both are model variation between runs, of the size seen before (two runs of identical settings differed in 4 of 60 DEV cases, [repeat](../mvp1-dev-qwen-repeat/README.md)).

## Latency (condition C, p95; tunnel included)

| Target | SRS | DEV-01 | DEV-02 | Record run (DEV-01 / DEV-02) |
|---|---|---|---|---|
| PERF-01 API and database | 1 s | 220 ms | 187 ms | 188 / 191 ms |
| PERF-02 Retrieval | 2 s | 1.38 s | 1.25 s | 1.22 / 1.27 s |
| **PERF-03 First token** | 3 s | **5.85 s** | **5.83 s** | 5.72 / 5.21 s |
| PERF-04 Simple answer | 10 s | 5.97 s | 5.96 s | 5.85 / 5.38 s |

First token p50 4.70 / 4.53 s. The rule is a few string checks with no model call; model calls in the cases are 77 / 73 (record run 77 / 75). PERF-03 stays not met, as before.

## Before this run (model-free, DEV only)

The rule was built from the failure class and checked without a model on DEV-01 and DEV-02 before the run: each answerable "when" case's gold answer as a claim, citing its gold documents (19 cases with document evidence): **0 rejected**. Each forbidden value of a case, cited from every document version that states it: only c022's pilot date is caught; the others are earlier values of the same event (the past filter's class), which the rule rightly leaves alone. Two adjustments came from that check, before any model run: "go live" names an event in project plans ("Go-live | …"), so "go" and "live" are not treated as framing words; and an acronym in the question ("UAT") matches the words it stands for ("User acceptance testing starts | …").

## Result

On DEV, with the rule on: **forbidden claims 0** (from 1), **unsupported shown claims 3/76 = 0.039**, within the 5% target (from 0.053); every other target as in the record run. VAL-01 is run once next ([c1-event-binding-val](../c1-event-binding-val/README.md)). Whether to make `dates` the default is a team decision.
