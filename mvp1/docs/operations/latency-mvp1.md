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

## After the latency work (2026-12-11)

The same three worlds, same models, host and tunnel, at git `8fb678c` with the defaults after Phases 1 to 4 ([final baseline](../../eval/reports/mvp1-baseline-qwen-final/README.md)). No request was re-sent through the relay, so no case is affected by a tunnel retry.

| Requirement | Target (p95) | DEV-01 | DEV-02 | VAL-01 | Status |
|---|---|---|---|---|---|
| PERF-01 API and database | 1 s | 184 ms | 177 ms | 174 ms | Within |
| PERF-02 Retrieval | 2 s | 1.05 s | 0.83 s | **0.92 s** | **Within everywhere** |
| PERF-03 First token | 3 s | **5.26 s** | **5.41 s** | **5.04 s** | **Not met** |
| PERF-04 Simple answer | 10 s | 5.43 s | 5.56 s | 5.19 s | Within |

First token p50 is 4.27–4.64 s (it was 3.45–4.53 s; see the report's list of what got worse).

**Where the time goes.** Each model call now records the server's own timings (load, prefill, decode) beside its wall time ([profile](../../eval/reports/mvp1-dev-qwen-phase2-v2/README.md#latency-by-step-and-by-model-call-perf-03-profile)). For a typical answered question (p50, ms):

| Step | Time | Of which |
|---|---|---|
| Retrieval | ~770 | the question's embedding ~540 (mostly the tunnel), now run while the database retrievers run (`94be0d5`) |
| Sufficiency judge | ~1,100 | network ~340, prefill ~400 (~1,200 tokens), decode ~300 (~24 tokens) |
| Generation | ~1,800 | network ~340, prefill ~400 (~1,450 tokens), decode ~1,000 (~80 tokens) |
| Grounding judge | ~780 | network ~340, prefill ~290 (~600 tokens), decode ~94 (9 tokens) |

The tunnel's round trip is about 1.4 s per answer (four crossings). Models stay loaded (load ≤ 60 ms at p95 with both models resident; no third model).

**What was tried, on DEV only** (pooled DEV-01 + DEV-02, p95 first token):

| Option | First token p95 | Quality | Kept as |
|---|---|---|---|
| Release each claim when it is grounded (`AUTONOETIC_ANSWER_RELEASE=first_claim`) | 5.14 / 5.21 s (−0.1 to −0.2 s) | unchanged within noise; the whole answer 0.6–0.7 s slower | setting, off ([report](../../eval/reports/mvp1-dev-qwen-release-first-claim/README.md)) |
| No sufficiency judge (`AUTONOETIC_ANSWER_SUFFICIENCY_JUDGE=off`) | 4.19 / 4.00 s (−1.1 to −1.4 s) | behaviour 51 → 55 of 60; E08 0.086 → 0.091, citation accuracy 0.70 → 0.67; one missed abstention | setting, judge on ([report](../../eval/reports/mvp1-dev-qwen-sufficiency-off/README.md)) |
| Embed the question while the database retrievers run | retrieval p50 ~780–810 → ~740–775 ms | none (same retrieval) | default (`94be0d5`) |

Claim-by-claim release saves little because the grounding judge writes about 9 tokens: judging one claim instead of all of them saves its decode for the rest (under 0.1 s), while the round trip and the prefill stay. Smaller `num_ctx` and fewer evidence chunks were not tried: prefill is 0.3–0.5 s per call at ~1,500 tokens, so they could save at most a few hundred milliseconds and would risk recall. VAL-01's retrieval p95 of 2.29 s was not the question's embedding: the baseline's VAL-01 replay made 666 model calls because of an outbox bug (fixed in `a479e3f`), keeping the model host and the tunnel busy while the answers ran; without it, 0.70 s (Phase 2 run) and 0.92 s (this run).

**PERF-03 still needs a decision.** Even with every option above, the measured floor through this host is about 4 s at p95. The remaining options are for the team: turn the sufficiency judge off (about 4.0–4.2 s, the quality trade above), run the models next to the backend rather than through a tunnel (about 1.4 s less per answer), a faster GPU or model (generation decode is about 1 s), or stream before verification (an SRS change, to be approved first). The 3 s target and the definition of first token are unchanged.

## Where first-token time goes, and what keeps behaviour identical (2026-12-12)

From the final baseline's saved cases, with Ollama's own timings for every model call ([split report](../../eval/reports/mvp1-latency-split-dev3/README.md); condition C, p50 unless marked):

| | DEV-01 | DEV-02 | VAL-01 |
|---|---|---|---|
| First token, **measured** p50 / p95 (PERF-03) | 4.64 / **5.26 s** | 4.44 / **5.41 s** | 4.27 / **5.04 s** |
| Model time on the host (prefill / decode) | 2.70 s (1.12 / 1.29) | 2.57 s (0.98 / 1.29) | 2.36 s (0.96 / 1.25) |
| Tunnel, three model calls | 1.02 s | 1.01 s | 1.02 s |
| Retrieval (of which the question's embedding) | 0.77 s (0.54) | 0.76 s (0.54) | 0.77 s (0.54) |
| Backend, the rest | 0.09 s | 0.10 s | 0.10 s |
| **Estimated with co-located models** p50 / p95 | 3.29 / 3.89 s | 3.08 / 3.89 s | 2.89 / 3.67 s |

The tunnel costs 340 ms per model call (p50; p95 379 ms). **The co-located figure is an estimate** (each case's measured network time removed, and 340 ms from the question's embedding), **not the PERF-03 measurement**; it stays over 3 s at p95.

Changes that keep the behaviour identical:

- **Generate while the sufficiency judge runs** (discard if insufficient): a probe of the host (one request alone, then two at once, three times) shows the second of two concurrent requests waits for the first (server time 2.8–2.9 s against 1.2–1.4 s alone, same prefill and decode): the host serves one request at a time, so this cannot help there. Not built; the host was not changed.
- **A fixed prompt prefix for Ollama's cache:** the three calls start with different system prompts and the host keeps one slot, so there is nothing to reuse without moving the evidence before the instructions (new model input, to be re-validated). At most generation's prefill, 0.36–0.39 s.
- **Trimming evidence:** new model input; at most a few hundred milliseconds.

No change lowered first-token p95 with identical behaviour, so nothing changed and no DEV baseline was re-run for it. Two runs the same night with the extraction steps ([DEV](../../eval/reports/mvp1-dev-qwen-extraction-steps/README.md), [VAL-01](../../eval/reports/mvp1-val-qwen-extraction-steps/README.md)) measured 5.87 / 5.38 / 5.67 s p95: the same prompt sizes and model work, with the question's embedding through the tunnel taking 716–827 ms at p50 instead of ~540 ms.

## Record run of the chosen configuration (2026-12-12)

The MVP 1 configuration decided on 2026-12-12 by Zarsham Waleed and Muhammad Rayyan Faisal (the extraction steps and `AUTONOETIC_INJECTION_SCAN=all` as defaults, the sufficiency judge on), measured once at git `327bc6e` with no override ([record baseline](../../eval/reports/mvp1-record-baseline/README.md)). Same models, host and tunnel as above; the tunnel's round trip was 332 ms per model call at p50.

| Requirement | Target (p95) | DEV-01 | DEV-02 | VAL-01 | Status |
|---|---|---|---|---|---|
| PERF-01 API and database | 1 s | 188 ms | 191 ms | 186 ms | Within |
| PERF-02 Retrieval | 2 s | 1.22 s | 1.27 s | 1.25 s | Within |
| PERF-03 First token, **measured** | 3 s | **5.72 s** | **5.21 s** | **5.40 s** | **Not met: accepted deviation** |
| PERF-04 Simple answer | 10 s | 5.85 s | 5.38 s | 5.57 s | Within |

First token p50: 4.66 / 4.69 / 4.58 s. Where it goes (p50, [split](../../eval/reports/mvp1-record-baseline/split.txt)): model time on the host 2.50–2.66 s (prefill 1.06–1.22 s, decode 1.25–1.31 s), the tunnel for the model calls 0.96–1.00 s, retrieval 0.95–1.00 s (of which the question's embedding 0.71–0.76 s, mostly the tunnel; about 0.54 s on 2026-12-11), the backend about 0.1 s.

**Estimated with co-located models** (each case's measured tunnel time removed, and 340 ms from the question's embedding): p95 **4.40 / 3.89 / 4.11 s**, p50 3.33 / 3.35 / 3.27 s. **This is an estimate, not the PERF-03 measurement**; it is still over 3 s.

**Decision (2026-12-12, decided by Zarsham Waleed and Muhammad Rayyan Faisal):** PERF-03 is recorded as an MVP 1 deviation ([readiness record](../evidence/grounded-memory-readiness.md#accepted-deviations-decided-2026-12-12)); the sufficiency judge stays on. The 3 s target and the definition of first token are unchanged; the SRS is not changed.

**These are the final MVP 1 numbers.** The investigations later on 2026-12-12 (demonstration step 5, DEV-02 c022) changed no code, so the configuration was not run again.

## Open

- **PERF-03** is an accepted MVP 1 deviation (2026-12-12; record run 5.21–5.72 s at p95). For MVP 2: models next to the backend (estimated 3.9–4.4 s in the record run), a faster GPU or model, a host that serves requests in parallel (which would also allow generating while the sufficiency judge runs), or streaming before verification (an SRS change, approved first).
- **TBD-1 hardware.** Every target stays provisional until the hardware is chosen. TC-PERF-01's full profile (1,000 requests per operation) runs there.
- **Live view.** The same stages appear on the Grafana dashboard ("Answer stages p95", "API p95 by route") when the `observability` profile is running ([metrics.md](metrics.md)).
