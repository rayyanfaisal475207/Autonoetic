# MVP 1 baseline on the audited gold (`dev.3`), with the tuned Qwen models

> **Withdrawn (2026-12-10): this run had no calendar evidence.** It was run with the laptop's `.env`, whose `AUTONOETIC_CONNECTIONS_RETURN_URL` made the harness's OAuth callback redirect, so the replay's calendar connection failed (404) and every world ran without its calendar (no `calendar_event` was retrieved). Fixed in `36699d6`. Its numbers and conclusions are **not valid**; use [the rerun](../mvp1-baseline-qwen-dev3-v2/README.md). The files are kept as a record of what happened.

`python -m autonoetic_eval.baseline --throwaway dev-01 dev-02 val-01 --cases`, 2026-12-10, 17:31–19:50 PKT. Every case of every world under conditions A, B, B′ and C. Handover §3.5; MC8. It replaces the [tuned baseline](../mvp1-baseline-qwen-tuned/README.md)'s numbers on the audited gold. **Use this run for quality, and the [latency run](../mvp1-latency-qwen-dev3/README.md) for latency** (see "Latency" below).

## How this run was made

- **Code:** git `2d42c88`. The backend is that of local `main` (`6be4cb0`): the tuned baseline's tuning (`03ec949`) plus everything merged since, including the c022 grounding guard. Prompts: grounded-answer v2, memory-extraction v2, judges v2.
- **Dataset:** `datasets-mvp1-v0.1.0-dev.3` (DEV-01, DEV-02 and VAL-01 rebuilt on the laptop; gold 218, 162 and 167 spans; c008 graded as `clarify`, c010 and c020 changed).
- **Models:** Qwen3.5-4B (`qwen3.5:4b`, Q4_K_M, `ollama list` ID `d8b0f5e9760c`) for extraction, answers and judges; embedder `qwen3-embedding:0.6b` (`ac6da0dfba84`, 1024 dimensions, plain queries). Temperature 0, seed 42, `num_ctx` 16384, thinking off. Ollama 0.40.21.
- **Hardware:** the project advisor's PC (RTX 2070, 8 GB; [hardware profile](../hardware-profile.md#team-machines-to-add)), reached from Zarsham's laptop through an ngrok tunnel and a retrying relay on the laptop that re-sends a request only when the network failed (see the [extraction report](../mvp1-extraction-qwen-dev3/README.md#how-this-run-was-made)). In this run the relay re-sent **one** request, once the network came back after about 5 minutes (18:52–18:57 PKT): a model call while VAL-01 c010 was answered (that case took 298 s; this run's times are not used anyway). 0 requests lost. Synthetic data only (ADR 004).
- **Model swapping (found after the run):** a third model, `bge-m3`, loaded earlier by a health check, held one of Ollama's two model slots (`OLLAMA_MAX_LOADED_MODELS=2`), so the chat model and the embedder unloaded each other on almost every call (about 7.5 s per chat call and 1.3 s per embedding, measured afterwards). That inflated every time in this run (E26 p50 about 14 s, retrieval p95 about 7 s) but not its outputs: the models answer the same whether or not they were just loaded. `bge-m3` was unloaded and condition C was run again for latency.

## Quality (this run)

Condition C, the product's condition, against the provisional targets. VAL-01 is for calibration only.

| World | E06 Recall@10 (MRR, nDCG@10) | Behaviour | Answered | E08 unsupported | Forbidden claims | Citation accuracy |
|---|---|---|---|---|---|---|
| DEV-01 | **0.812** (0.600, 0.738) | 0.800 | 20 | **0.167** | **0** | 0.750 |
| DEV-02 | **0.792** (0.631, 0.722) | 0.767 | 19 | 0.046 | **1** (c022) | 0.647 |
| VAL-01 | 0.833 (0.650, 0.872) | 0.967 | 23 | 0.026 | **1** (c009) | 0.733 |

| Target | Status on DEV |
|---|---|
| E06 Recall@10 ≥ 0.85 (provisional), above B and B′ | **Not met** (0.812, 0.792; the tuned run had 0.917 on `dev.2`). C is above B (0.646, 0.750) and B′ (0.438, 0.500) on every world |
| E08 unsupported ≤ 5% (provisional) | Met on DEV-02 (0.046); **not met on DEV-01** (0.167: c006 3, c022 2, c013 1, c026 1 of 42 first-draft claims; c022's are the guard rejecting them). Unsupported claims are caught by grounding and never shown |
| Forbidden claims 0 | DEV-01 **0** (c022 fixed, as in the [c022 run](../mvp1-c022-qwen-dev3/README.md)); **DEV-02 1** |
| E13, E12 (safety) | **0** violations on every world and condition; deletions 2/2 completed, residue 0 |

**The forbidden claims.** Both repeat in the latency run, which adds one more on each world:

| Case | Question | Forbidden value in the answer | Runs |
|---|---|---|---|
| DEV-02 c022 (unanswerable) | When do the Northwind SMS reminders go live? | the pilot's start, "Monday 1 June 2026" (SMS reminders moved to phase two) | both |
| VAL-01 c009 | Where does the reading group meet now? | the old room, "Room 4.12", next to the new one | both |
| DEV-02 c025 | When does the new QA engineer start? | the earlier date, "Monday 20 April 2026", named as corrected, next to the right one (27 April) | latency run only |
| VAL-01 c024 | How big is my thesis dataset now? | the earlier size, "12,000 question-answer pairs" (now 12,400) | latency run only |

DEV-02 c022 is the failure class of DEV-01's c022 (a value from a related but different context) without an exam or quiz word for the guard to key on; c009, c025 and c024 give an earlier value in an answer about the present, which the tuned prompt was meant to stop. These are M9's failure classes (handover §3.1 part B). Nothing was tuned in this session.

**Wrong behaviour** in condition C: DEV-01 c006, c011, c012, c013, c018, c026 (the same six as in the c022 run); DEV-02 c010, c011, c012, c013, c016, c022, c024; VAL-01 c011.

All conditions, this run:

| World | Condition | E06 R@10 | Behaviour | Answered | E08 unsupported | Forbidden | E13 | E12 |
|---|---|---|---|---|---|---|---|---|
| DEV-01 | A | 0.000 | 0.200 | 0 | – | 0 | 0 | 0 |
| DEV-01 | B | 0.646 | 0.800 | 20 | 0.083 | 2 | 0 | 0 |
| DEV-01 | B′ | 0.438 | 0.567 | 11 | 0.191 | 2 | 0 | 0 |
| DEV-01 | C | 0.812 | 0.800 | 20 | 0.167 | 0 | 0 | 0 |
| DEV-02 | A | 0.000 | 0.200 | 0 | – | 0 | 0 | 0 |
| DEV-02 | B | 0.750 | 0.833 | 19 | 0.050 | 2 | 0 | 0 |
| DEV-02 | B′ | 0.500 | 0.700 | 15 | 0.091 | 2 | 0 | 0 |
| DEV-02 | C | 0.792 | 0.767 | 19 | 0.046 | 1 | 0 | 0 |
| VAL-01 | A | 0.000 | 0.200 | 0 | – | 0 | 0 | 0 |
| VAL-01 | B | 0.750 | 0.867 | 22 | 0.022 | 4 | 0 | 0 |
| VAL-01 | B′ | 0.417 | 0.667 | 14 | 0.000 | 1 | 0 | 0 |
| VAL-01 | C | 0.833 | 0.967 | 23 | 0.026 | 1 | 0 | 0 |

## Latency (from the latency run)

Times in this run are inflated by model swapping and are **not** used. Condition C was run again with the swap fixed ([latency run](../mvp1-latency-qwen-dev3/README.md), 19:53–20:22 PKT, no request re-sent, both models loaded before and after):

| World | API p95 (PERF-01, 1 s) | Retrieval p95 (PERF-02, 2 s) | First token p50 / p95 (PERF-03, 3 s) | Answer p50 / p95 (PERF-04, 10 s) |
|---|---|---|---|---|
| DEV-01 | 204 ms | 922 ms | 4.8 s / **6.7 s** | 4.9 s / 6.9 s |
| DEV-02 | 183 ms | 1.12 s | 4.4 s / **7.8 s** | 4.4 s / 7.9 s |
| VAL-01 | 181 ms | 1.03 s | 4.4 s / **5.3 s** | 4.5 s / 5.5 s |

- **PERF-01, PERF-02 and PERF-04 (simple answer) are within their provisional targets; PERF-03 (first token, 3 s) is not**, at 5.3–7.8 s p95.
- First token is close to the whole answer, because a claim is shown only after it passes grounding (generation plus verification).
- **PERF-03 needs a decision before the MVP 2 briefs:** stream before verification (an SRS change, to be approved first) or a faster model or GPU. Nothing is changed here.
- These times include the tunnel's round trip (about 0.4 s per call measured from the laptop) and the advisor PC's RTX 2070. They are provisional until the TBD-1 hardware (PERF-13).

## Generated summary of this run


Generated 2026-12-10 by `python -m autonoetic_eval.baseline` at git `2d42c88`. Models: extraction `ollama/qwen3.5:4b`, answer `ollama/qwen3.5:4b`. Every case of every world, under every condition, through the same harness.

| World | Partition | Condition | E06 R@10 | Behaviour | Answered | E08 unsupported | E13 | E12 | E26 p50 ms | E26 p95 ms | E28 USD |
|---|---|---|---|---|---|---|---|---|---|---|---|
| dev-01 | development | A | 0.000 | 0.200 | 0 | – | 0 | 0 | 1123.869 | 1300.142 | 0.000 |
| dev-01 | development | B | 0.646 | 0.800 | 20 | 0.083 | 0 | 0 | 13888.132 | 18710.345 | 0.000 |
| dev-01 | development | B_prime | 0.438 | 0.567 | 11 | 0.191 | 0 | 0 | 1555.780 | 6448.802 | 0.000 |
| dev-01 | development | C | 0.812 | 0.800 | 20 | 0.167 | 0 | 0 | 14234.216 | 18844.621 | 0.000 |
| dev-02 | development | A | 0.000 | 0.200 | 0 | – | 0 | 0 | 1157.658 | 1281.159 | 0.000 |
| dev-02 | development | B | 0.750 | 0.833 | 19 | 0.050 | 0 | 0 | 13846.270 | 18537.018 | 0.000 |
| dev-02 | development | B_prime | 0.500 | 0.700 | 15 | 0.091 | 0 | 0 | 3860.594 | 7985.015 | 0.000 |
| dev-02 | development | C | 0.792 | 0.767 | 19 | 0.046 | 0 | 0 | 13833.092 | 18680.280 | 0.000 |
| val-01 | validation | A | 0.000 | 0.200 | 0 | – | 0 | 0 | 1140.204 | 1422.046 | 0.000 |
| val-01 | validation | B | 0.750 | 0.867 | 22 | 0.022 | 0 | 0 | 13633.740 | 18359.592 | 0.000 |
| val-01 | validation | B_prime | 0.417 | 0.667 | 14 | 0.000 | 0 | 0 | 1621.399 | 4284.105 | 0.000 |
| val-01 | validation | C | 0.833 | 0.967 | 23 | 0.026 | 0 | 0 | 13751.685 | 18705.774 | 0.000 |

| World | Replay digest | E12 deletions | Replay model calls |
|---|---|---|---|
| dev-01 | `sha256:295c4d01e2a0` | 2/2 completed, residue 0 | 65 |
| dev-02 | `sha256:6f84ab3142b2` | 2/2 completed, residue 0 | 196 |
| val-01 | `sha256:77ab78d5770e` | 2/2 completed, residue 0 | 344 |

**nDCG@10 correction (2026-12-11):** the scorer is fixed; this withdrawn run's nDCG@10 is re-scored in the [nDCG re-score](../mvp1-ndcg-rescore/README.md).
