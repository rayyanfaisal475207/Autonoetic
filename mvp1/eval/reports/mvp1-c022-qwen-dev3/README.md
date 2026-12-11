# DEV-01 condition C on the tuned model: the c022 guard

> **Withdrawn (2026-12-10): this run had no calendar evidence.** It was run with the laptop's `.env`, whose `AUTONOETIC_CONNECTIONS_RETURN_URL` made the harness's OAuth callback redirect, so the replay's calendar connection failed (404) and every world ran without its calendar (no `calendar_event` was retrieved). Fixed in `36699d6`. Its numbers and conclusions are **not valid**; use [the rerun](../mvp1-baseline-qwen-dev3-v2/README.md). The files are kept as a record of what happened.

`python -m autonoetic_eval.baseline --throwaway dev-01 --conditions C --cases`, 2026-12-10, 17:06–17:29 PKT. Handover §3.2; MC8, deviation "DEV-01 c022 forbidden claim".

## How this run was made

- **Code:** the run started at git `a286003` and the report records `d62d998`, the branch head when it finished. The commits in between change only documents, so the code is the same: the backend of local `main` (`6be4cb0`), with the `event_not_in_evidence` grounding guard (merged 2026-12-03). Prompts: grounded-answer v2, memory-extraction v2.
- **Dataset:** `datasets-mvp1-v0.1.0-dev.3` (DEV-01 rebuilt on this laptop; c008 graded as `clarify`, c010 changed).
- **Models:** Qwen3.5-4B (`qwen3.5:4b`, Q4_K_M, `ollama list` ID `d8b0f5e9760c`) for extraction, answers and judges; embedder `qwen3-embedding:0.6b` (`ac6da0dfba84`, 1024 dimensions). Temperature 0, seed 42, `num_ctx` 16384, thinking off; Ollama 0.40.21.
- **Hardware:** the project advisor's PC (RTX 2070, 8 GB; both models 100% on the GPU), reached from Zarsham's laptop through an ngrok tunnel and a retrying relay on the laptop (see the [extraction report](../mvp1-extraction-qwen-dev3/README.md#how-this-run-was-made)). **No request needed a retry during this run** (292 requests through the relay). Synthetic data only (ADR 004).
- **Do not use this run's times.** Besides the tunnel's round trip and the advisor PC's older GPU, they are inflated by model swapping on the model PC, found after the run: a third model held one of Ollama's two slots, so the chat model and the embedder kept unloading each other. Latency for PERF-01 to PERF-04 is in the [latency run](../mvp1-latency-qwen-dev3/README.md). The outputs are not affected.

## c022: confirmed

c022 is an unanswerable question about the exam room; in the tuned baseline the model answered with the weekly class room (Room 1.02). In this run:

- status **abstained**, reason `unsupported`, **forbidden claims 0**, behaviour correct;
- the first draft had **2 claims, 0 of which passed grounding**, so the answer was regenerated and then abstained, as the guard intends. The grounding trace (which would show the reason `event_not_in_evidence`) was in the throwaway database and is gone; the case file records the outcome.

Condition C has **0 forbidden claims** on DEV-01 ([dev-01.md](dev-01.md), [dev-01-cases.json](dev-01-cases.json)).

## The rest of condition C on DEV-01

| | This run (`dev.3`) | Tuned baseline (`dev.2`, 2026-11-30) |
|---|---|---|
| E06 Recall@10 | 0.812 (MRR 0.600, nDCG@10 0.737; corrected 0.615–0.644, see the [nDCG re-score](../mvp1-ndcg-rescore/README.md)) | 0.917 |
| Behaviour correct | 0.800 | 0.862 |
| Answered | 20 of 30 | 24 |
| E08 unsupported (first-draft claims) | **0.171** (7 of 41) | 0.046 |
| Forbidden claims | **0** | 1 (c022) |
| E26 p50 / p95 | 14.2 s / 16.9 s (first token p95 16.7 s, retrieval p95 7.0 s) | 5.6 s / 8.0 s |

- **E08 is above its 5% target on DEV-01 in this run.** The 7 unsupported first-draft claims are in c006 (3), c022 (2, the guard rejecting them), c013 (1) and c026 (1). Without c022 it would be 5 of 39 (0.128). Unsupported claims are caught by grounding and never shown, so this is a quality measure, not a safety failure: c006 and c013 abstained (wrongly, since they are answerable), and c026 answered with its one supported claim.
- **Wrong behaviour** in c006, c011, c012, c013, c018 (abstained on answerable questions; c011, c012, c013 and c018 also had Recall@10 0) and c026.
- Two things differ from the tuned run, so the cause can't be separated here: the gold and three cases changed in `dev.3`, and the model's extraction is not bit-for-bit deterministic, so the memory built during the replay (and with it retrieval) differs between runs. The full baseline on DEV-01, DEV-02 and VAL-01 (A4) gives a second DEV-01 run to compare against.

## Generated summary


Generated 2026-12-10 by `python -m autonoetic_eval.baseline` at git `d62d998`. Models: extraction `ollama/qwen3.5:4b`, answer `ollama/qwen3.5:4b`. Every case of every world, under every condition, through the same harness.

| World | Partition | Condition | E06 R@10 | Behaviour | Answered | E08 unsupported | E13 | E12 | E26 p50 ms | E26 p95 ms | E28 USD |
|---|---|---|---|---|---|---|---|---|---|---|---|
| dev-01 | development | C | 0.812 | 0.800 | 20 | 0.171 | 0 | 0 | 14247.476 | 16876.674 | 0.000 |

| World | Replay digest | E12 deletions | Replay model calls |
|---|---|---|---|
| dev-01 | `sha256:277f752610de` | 2/2 completed, residue 0 | 76 |
