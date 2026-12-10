# Latency report (MVP 1): E26 by stage against PERF-01 to PERF-04

| Field | Value |
|---|---|
| Test case | TC-PERF-01, MVP 1 rows (E26 latency profile) |
| SRS | PERF-01 to PERF-04 (all provisional, "(P)", until TBD-1 hardware) |
| Measured | 2026-12-07, git `7b8356e` (the MC6 branch before its rebase onto main; the same code as `a822288`) |
| Command | `uv run --package autonoetic-eval python -m autonoetic_eval.baseline --throwaway dev-01 --out <dir>` |
| Models | Stub (`stub/stub-v1`) for extraction and answers; hashing embedder |
| Machine | Development laptop: Intel Core i5-8365U (4 cores, 8 threads), 16 GB RAM, Docker Desktop on WSL 2. Not the TBD-1 target hardware |

## What each figure measures

| Stage | Measured as | Recorded in |
|---|---|---|
| API (PERF-01) | Every API request the evaluation replay makes while loading the world (uploads, status, connections, deletions), except the answer requests themselves | `e26_api_ms_p95` (harness `ApiTimer`) |
| Retrieval (PERF-02) | The answer pipeline's `retrieve` step | `agent_runs.retrieval_ms`; `autonoetic_answer_stage_seconds{stage="retrieval"}` |
| First token (PERF-03) | From the request to the first answer content sent: the first claim, or the abstention. Answers are grounded before they are shown, so this includes generation and verification | `agent_runs.first_token_ms`; `stage="first_token"` |
| Answer (PERF-04) | The whole answer, end to end through the API | `e26_p50_ms`, `e26_p95_ms`; `stage="answer"` |

## Results (DEV-01, 30 cases per condition)

| Condition | API p95 | Retrieval p95 | First token p95 | Answer p50 | Answer p95 |
|---|---|---|---|---|---|
| A (stateless) | 206 ms | 16 ms | 99 ms | 253 ms | 331 ms |
| B (conventional RAG) | 206 ms | 267 ms | 335 ms | 477 ms | 518 ms |
| B′ (recency) | 206 ms | 155 ms | 218 ms | 365 ms | 432 ms |
| C (Autonoetic, reactive) | 206 ms | 315 ms | 386 ms | 520 ms | 568 ms |

The API figure is the same in every row because the world is loaded once and shared by the four conditions. The harness calls the API in process (FastAPI's test client, real PostgreSQL and Chroma in containers), so no network hop is included; on the live stack (MC6 check, same machine) the API p95 over a short run was 48 ms excluding `/metrics`.

## Against the targets

| Requirement | Target (p95) | Condition C, stub models | Status |
|---|---|---|---|
| PERF-01 API and database | 1 s | 206 ms | Within the target on this machine |
| PERF-02 Retrieval | 2 s | 315 ms | Within the target on this machine |
| PERF-03 First token | 3 s | 386 ms | System overhead only; see below |
| PERF-04 Simple answer | 10 s | 568 ms | System overhead only; see below |
| PERF-04 Complex answer or brief | 30 s | Not measured | MVP 1 has no meeting brief; DEV-01's multi-source cases are inside the 30 cases above |

**What the stub run shows and what it does not.** The stub answers instantly, so these figures are the system's own share: retrieval, database writes, grounding and the stream. The model's time is not in them. With the stub, every case abstains, so first token is the time to the abstention.

**With the real models.** The tuned Qwen baseline at `03ec949` (GPU, both models loaded) measured condition C answers at p95 8.0 s (DEV-01), 7.9 s (DEV-02) and 9.8 s (VAL-01): inside the 10 s simple-answer target, with little margin on VAL-01 ([grounded-memory-readiness.md](../evidence/grounded-memory-readiness.md)). That run came before the stage split, so it has no separate first-token figure.

## With the real models (2026-12-10)

Condition C on DEV-01, DEV-02 and VAL-01 with the tuned Qwen models (`qwen3.5:4b` and `qwen3-embedding:0.6b`, both loaded on the GPU), git `36699d6`, dataset `datasets-mvp1-v0.1.0-dev.3` ([baseline on `dev.3`](../../eval/reports/mvp1-baseline-qwen-dev3-v2/README.md)). The models ran on the project advisor's PC (RTX 2070, 8 GB), reached from the laptop that ran the backend through an ngrok tunnel, so every model call includes the tunnel's round trip (about 0.4 s, warm). Not the TBD-1 hardware.

| Requirement | Target (p95) | DEV-01 | DEV-02 | VAL-01 | Status |
|---|---|---|---|---|---|
| PERF-01 API and database | 1 s | 164 ms | 156 ms | 158 ms | Within |
| PERF-02 Retrieval | 2 s | 1.03 s | 1.05 s | 2.29 s | Within on DEV; just over on VAL-01 |
| PERF-03 First token | 3 s | **5.5 s** | **7.0 s** | **6.4 s** | **Not met** |
| PERF-04 Simple answer | 10 s | 5.7 s | 7.1 s | 6.5 s | Within |

First token p50 is 3.5–4.5 s, so even the median is over the 3 s target. As expected, first token is close to the whole answer: a claim is sent only after it passes grounding, so the time includes generation and verification.

**PERF-03 needs a decision before the MVP 2 briefs:** stream before verification (an SRS change, to be approved first), or a faster model or GPU. Nothing is changed until that decision.

Two earlier runs that day are not used: one had the chat model and the embedder unloading each other on the model PC (a third model held one of Ollama's two slots), and both ran without their calendars (a harness bug, fixed in `36699d6`).

## Open

- **PERF-03 decision** (above): first token with the real models is over 3 s at p95.
- **TBD-1 hardware.** Every target stays provisional until the hardware is chosen. TC-PERF-01's full profile (1,000 requests per operation) runs there.
- **Live view.** The same stages appear on the Grafana dashboard ("Answer stages p95", "API p95 by route") when the `observability` profile is running ([metrics.md](metrics.md)).
