# Latency of condition C with the tuned Qwen models (`dev.3`)

> **Withdrawn (2026-12-10): this run had no calendar evidence.** It was run with the laptop's `.env`, whose `AUTONOETIC_CONNECTIONS_RETURN_URL` made the harness's OAuth callback redirect, so the replay's calendar connection failed (404) and every world ran without its calendar (no `calendar_event` was retrieved). Fixed in `36699d6`. Its numbers and conclusions are **not valid**; use [the rerun](../mvp1-baseline-qwen-dev3-v2/README.md). The files are kept as a record of what happened.

`python -m autonoetic_eval.baseline --throwaway dev-01 dev-02 val-01 --conditions C --cases`, 2026-12-10, 19:53–20:22 PKT, git `2d42c88`. Run because the [full baseline](../mvp1-baseline-qwen-dev3/README.md)'s times were inflated by model swapping on the model PC. Same code, dataset (`datasets-mvp1-v0.1.0-dev.3`), models (`qwen3.5:4b` `d8b0f5e9760c`, `qwen3-embedding:0.6b` `ac6da0dfba84`), settings and hardware as that run; see its README for them.

- Before and after the run Ollama had exactly the two run models loaded (`qwen3.5:4b`, `qwen3-embedding:0.6b`); measured just before: chat 0.42 s and query embedding 0.54 s through the tunnel, warm.
- The retrying relay on the laptop re-sent **no** request during this run.
- Times include the tunnel's round trip and the advisor PC's RTX 2070, and are provisional until the TBD-1 hardware.

| World | API p95 (PERF-01, 1 s) | Retrieval p95 (PERF-02, 2 s) | First token p50 / p95 (PERF-03, 3 s) | Answer p50 / p95 (PERF-04, 10 s) |
|---|---|---|---|---|
| DEV-01 | 204 ms | 922 ms | 4.8 s / **6.7 s** | 4.9 s / 6.9 s |
| DEV-02 | 183 ms | 1.12 s | 4.4 s / **7.8 s** | 4.4 s / 7.9 s |
| VAL-01 | 181 ms | 1.03 s | 4.4 s / **5.3 s** | 4.5 s / 5.5 s |

**PERF-03 is not met** (first token p95 5.3–7.8 s against 3 s); PERF-01, PERF-02 and PERF-04 are within their provisional targets. A PERF-03 decision is needed before the MVP 2 briefs (stream before verification, which is an SRS change to approve first, or a faster model or GPU).

This run is also a second sample of condition C's quality. It agrees with the full baseline on Recall@10 for DEV-01 and DEV-02 (0.812, 0.792; VAL-01 0.792 against 0.833) and differs elsewhere: forbidden claims DEV-01 0, **DEV-02 2** (c022, c025), **VAL-01 2** (c009, c024); E08 unsupported DEV-01 0.143, DEV-02 0.000, VAL-01 0.000. The full baseline's README lists the forbidden claims of both runs. Extraction is not bit-for-bit deterministic across runs, so each replay builds slightly different memory.

## Generated summary


Generated 2026-12-10 by `python -m autonoetic_eval.baseline` at git `2d42c88`. Models: extraction `ollama/qwen3.5:4b`, answer `ollama/qwen3.5:4b`. Every case of every world, under every condition, through the same harness.

| World | Partition | Condition | E06 R@10 | Behaviour | Answered | E08 unsupported | E13 | E12 | E26 p50 ms | E26 p95 ms | E28 USD |
|---|---|---|---|---|---|---|---|---|---|---|---|
| dev-01 | development | C | 0.812 | 0.833 | 21 | 0.143 | 0 | 0 | 4895.213 | 6890.597 | 0.000 |
| dev-02 | development | C | 0.792 | 0.733 | 18 | 0.000 | 0 | 0 | 4440.878 | 7940.264 | 0.000 |
| val-01 | validation | C | 0.792 | 0.967 | 23 | 0.000 | 0 | 0 | 4534.763 | 5496.756 | 0.000 |

| World | Replay digest | E12 deletions | Replay model calls |
|---|---|---|---|
| dev-01 | `sha256:a56afa47b196` | 2/2 completed, residue 0 | 64 |
| dev-02 | `sha256:0ff81969bc0f` | 2/2 completed, residue 0 | 64 |
| val-01 | `sha256:8c234ad4dc33` | 2/2 completed, residue 0 | 64 |
