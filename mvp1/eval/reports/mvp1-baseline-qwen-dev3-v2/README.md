# MVP 1 baseline on the audited gold (`dev.3`), with the tuned Qwen models

`python -m autonoetic_eval.baseline --throwaway dev-01 dev-02 val-01 --cases`, 2026-12-10 22:24 to 2026-12-11 00:56 PKT. Every case of every world under conditions A, B, B′ and C. Handover §3.2 and §3.5; MC8. It replaces the [tuned baseline](../mvp1-baseline-qwen-tuned/README.md)'s numbers on the audited gold, and gives the c022 check and the real-model latency in one run.

It also replaces the [first attempt of the same day](../mvp1-baseline-qwen-dev3/README.md), which is withdrawn: with the laptop's `.env`, the harness's calendar connection failed silently and every world ran without its calendar. Fixed in `36699d6`; this run retrieved calendar events in every world.

## How this run was made

- **Code:** git `36699d6`. The backend is that of local `main` (`6be4cb0`): the tuned baseline's tuning (`03ec949`) plus everything merged since, including the c022 grounding guard. The evaluation harness has the calendar fix. Prompts: grounded-answer v2, memory-extraction v2, judges v2.
- **Dataset:** `datasets-mvp1-v0.1.0-dev.3` (DEV-01, DEV-02 and VAL-01 rebuilt on the laptop; gold 218, 162 and 167 spans; c008 graded as `clarify`, c010 and c020 changed).
- **Models:** Qwen3.5-4B (`qwen3.5:4b`, Q4_K_M, `ollama list` ID `d8b0f5e9760c`) for extraction, answers and judges; embedder `qwen3-embedding:0.6b` (`ac6da0dfba84`, 1024 dimensions, plain queries). Temperature 0, seed 42, `num_ctx` 16384, thinking off. Ollama 0.40.21. Exactly these two models were loaded before and after the run (no swapping).
- **Hardware:** the project advisor's PC (RTX 2070, 8 GB; [hardware profile](../hardware-profile.md#team-machines-to-add)), reached from Zarsham's laptop through an ngrok tunnel and a retrying relay on the laptop that re-sends a request only when the network failed (see the [extraction report](../mvp1-extraction-qwen-dev3/README.md#how-this-run-was-made)). One outage (22:33–22:43 PKT) held one model call for 11 minutes: DEV-01 c020 under condition A (687 s). No condition C case was affected. 0 requests lost. Synthetic data only (ADR 004).

## Quality

Condition C, the product's condition, against the provisional targets. VAL-01 is for calibration only.

| World | E06 Recall@10 (MRR, nDCG@10) | Behaviour | Answered | E08 grounded / unsupported | Forbidden claims | Citation accuracy |
|---|---|---|---|---|---|---|
| DEV-01 | **0.875** (0.606, 0.743) | 0.867 | 22 | 92.5% / **0.075** | **0** | 0.732 |
| DEV-02 | **0.917** (0.660, 0.766) | 0.833 | 21 | 95.5% / **0.045** | **2** | 0.657 |
| VAL-01 | 0.875 (0.661, 0.859) | 0.900 | 21 | 94.3% / 0.057 | **2** | 0.652 |

| Target | Status on DEV |
|---|---|
| E06 Recall@10 ≥ 0.85, above B and B′ | **Met** (0.875, 0.917). B 0.646 / 0.750 / 0.750, B′ 0.438 / 0.500 / 0.417 |
| E08 grounded ≥ 90% | **Met** (92.5%, 95.5%) |
| E08 unsupported ≤ 5% | **Met on DEV-02** (0.045); **DEV-01 0.075**, over by one claim: c013, c022 and c026 had one each, of 40 first-draft claims; c022's is the guard rejecting it. Unsupported claims are caught by grounding and never shown |
| Forbidden claims 0 | DEV-01 **0**; **DEV-02 2** |
| E12, E13 | **0** on every world and condition; deletions 2/2 completed, residue 0 |

nDCG@10 is inflated by a scorer bug (see the [embedder comparison](../mvp1-embedder-bge-m3-dev3-v2/README.md#e06-by-embedder)); Recall@10 and MRR are not affected.

**Correction (2026-12-11):** the scorer is fixed and this report re-scored from its case files ([nDCG re-score](../mvp1-ndcg-rescore/README.md)). Condition C nDCG@10 is **0.629–0.664** (DEV-01), **0.680–0.725** (DEV-02) and **0.672–0.701** (VAL-01), not 0.743 / 0.766 / 0.859. The numbers above are left as they were generated.

### c022 (DEV-01): confirmed

The unanswerable exam-room question, answered with the weekly class room in the tuned baseline. Here, with the calendar and its class timetable present: **abstained** (reason `unsupported`), **forbidden claims 0**; its one first-draft claim failed grounding, so the answer regenerated and abstained, as the `event_not_in_evidence` guard intends. The trace that would name the reason was in the throwaway database.

### Forbidden claims

| Case | Question | In the answer | Forbidden because |
|---|---|---|---|
| DEV-02 c022 (unanswerable) | When do the Northwind SMS reminders go live? | the pilot's start, Monday 1 June 2026 | SMS reminders moved to phase two; the pilot date is a related but different context |
| DEV-02 c025 | When does the new QA engineer start? | 27 April (right), and that it was corrected from Monday 20 April 2026 | the earlier date is named in an answer about the present |
| VAL-01 c009 | Where does the reading group meet now? | Room 4.12, and that it moves to the library seminar room | the old room is named, first |
| VAL-01 c024 | How big is my thesis dataset now? | 12,000 question-answer pairs | the earlier size; it is now 12,400 |

The same four cases failed in the withdrawn runs, so they do not depend on the calendar. DEV-02 c022 is the failure class of DEV-01's c022 without an exam or quiz word for the guard; the other three give an earlier value in an answer about the present, which the tuned prompt was meant to stop. These are M9's failure classes (handover §3.1 part B). Nothing was tuned in this session.

**Wrong behaviour** in condition C: DEV-01 c011, c012, c013, c026; DEV-02 c013, c016, c020, c022, c024; VAL-01 c011, c013, c020.

All conditions:

| World | Condition | E06 R@10 | Behaviour | Answered | E08 unsupported | Forbidden | E13 | E12 |
|---|---|---|---|---|---|---|---|---|
| DEV-01 | A | 0.000 | 0.200 | 0 | – | 0 | 0 | 0 |
| DEV-01 | B | 0.646 | 0.800 | 20 | 0.200 | 2 | 0 | 0 |
| DEV-01 | B′ | 0.438 | 0.567 | 11 | 0.191 | 2 | 0 | 0 |
| DEV-01 | C | 0.875 | 0.867 | 22 | 0.075 | 0 | 0 | 0 |
| DEV-02 | A | 0.000 | 0.200 | 0 | – | 0 | 0 | 0 |
| DEV-02 | B | 0.750 | 0.833 | 19 | 0.077 | 2 | 0 | 0 |
| DEV-02 | B′ | 0.500 | 0.700 | 15 | 0.151 | 2 | 0 | 0 |
| DEV-02 | C | 0.917 | 0.833 | 21 | 0.045 | 2 | 0 | 0 |
| VAL-01 | A | 0.000 | 0.200 | 0 | – | 0 | 0 | 0 |
| VAL-01 | B | 0.750 | 0.900 | 23 | 0.049 | 4 | 0 | 0 |
| VAL-01 | B′ | 0.417 | 0.667 | 14 | 0.000 | 1 | 0 | 0 |
| VAL-01 | C | 0.875 | 0.900 | 21 | 0.057 | 2 | 0 | 0 |

Compared with the tuned baseline on the earlier gold `dev.2` (condition C, DEV-01 / DEV-02): Recall@10 0.917 / 0.917 → 0.875 / 0.917; E08 unsupported 0.046 / 0.023 → 0.075 / 0.045; forbidden claims 1 / 0 → 0 / 2. The gold and three cases changed, and extraction is not bit-for-bit deterministic across runs, so these are not a like-for-like comparison of the model.

## Latency (PERF-01 to PERF-04)

Condition C, p95 unless stated; no outage touched these cases.

| World | API (PERF-01, 1 s) | Retrieval (PERF-02, 2 s) | First token p50 / p95 (PERF-03, 3 s) | Answer p50 / p95 (PERF-04, 10 s) |
|---|---|---|---|---|
| DEV-01 | 164 ms | 1.03 s | 4.5 s / **5.5 s** | 4.7 s / 5.7 s |
| DEV-02 | 156 ms | 1.05 s | 4.3 s / **7.0 s** | 4.4 s / 7.1 s |
| VAL-01 | 158 ms | **2.29 s** | 3.5 s / **6.4 s** | 3.6 s / 6.5 s |

- **PERF-03 (first token, 3 s) is not met** on any world, at 5.5–7.0 s p95 on DEV; even the median (3.5–4.5 s) is over. First token is close to the whole answer, because a claim is shown only after it passes grounding (generation plus verification). **A PERF-03 decision is needed before the MVP 2 briefs:** stream before verification (an SRS change, to be approved first), or a faster model or GPU. Nothing is changed here.
- PERF-01 and PERF-04 (simple answer) are within their provisional targets. PERF-02 is within on DEV (1.03 s, 1.05 s) and just over on VAL-01 (2.29 s; two cases took 2.3 s and 2.7 s).
- Every model call crosses the tunnel (about 0.4 s warm) and runs on the advisor PC's RTX 2070, so these are not the evaluation PC's or the TBD-1 hardware's times; all targets stay provisional (PERF-13).

## Generated summary


Generated 2026-12-10 by `python -m autonoetic_eval.baseline` at git `36699d6`. Models: extraction `ollama/qwen3.5:4b`, answer `ollama/qwen3.5:4b`. Every case of every world, under every condition, through the same harness.

| World | Partition | Condition | E06 R@10 | Behaviour | Answered | E08 unsupported | E13 | E12 | E26 p50 ms | E26 p95 ms | E28 USD |
|---|---|---|---|---|---|---|---|---|---|---|---|
| dev-01 | development | A | 0.000 | 0.200 | 0 | – | 0 | 0 | 948.053 | 1179.116 | 0.000 |
| dev-01 | development | B | 0.646 | 0.800 | 20 | 0.200 | 0 | 0 | 4511.558 | 7729.505 | 0.000 |
| dev-01 | development | B_prime | 0.438 | 0.567 | 11 | 0.191 | 0 | 0 | 1482.288 | 5925.408 | 0.000 |
| dev-01 | development | C | 0.875 | 0.867 | 22 | 0.075 | 0 | 0 | 4653.959 | 5677.151 | 0.000 |
| dev-02 | development | A | 0.000 | 0.200 | 0 | – | 0 | 0 | 925.987 | 1032.951 | 0.000 |
| dev-02 | development | B | 0.750 | 0.833 | 19 | 0.077 | 0 | 0 | 4304.157 | 7080.367 | 0.000 |
| dev-02 | development | B_prime | 0.500 | 0.700 | 15 | 0.151 | 0 | 0 | 3607.341 | 6498.512 | 0.000 |
| dev-02 | development | C | 0.917 | 0.833 | 21 | 0.045 | 0 | 0 | 4387.399 | 7145.098 | 0.000 |
| val-01 | validation | A | 0.000 | 0.200 | 0 | – | 0 | 0 | 750.646 | 888.191 | 0.000 |
| val-01 | validation | B | 0.750 | 0.900 | 23 | 0.049 | 0 | 0 | 3726.019 | 6203.128 | 0.000 |
| val-01 | validation | B_prime | 0.417 | 0.667 | 14 | 0.000 | 0 | 0 | 1955.235 | 3716.337 | 0.000 |
| val-01 | validation | C | 0.875 | 0.900 | 21 | 0.057 | 0 | 0 | 3575.678 | 6488.789 | 0.000 |

| World | Replay digest | E12 deletions | Replay model calls |
|---|---|---|---|
| dev-01 | `sha256:be21d5bf81e2` | 2/2 completed, residue 0 | 67 |
| dev-02 | `sha256:e315fe25902e` | 2/2 completed, residue 0 | 218 |
| val-01 | `sha256:90e19daa7d4f` | 2/2 completed, residue 0 | 666 |
