# Where first-token time goes, and what can lower it without changing behaviour (PERF-03)

2026-12-12. **No new baseline run.** Part 1 reads the saved condition C cases of the [final baseline](../mvp1-baseline-qwen-final/README.md) (git `8fb678c`, `datasets-mvp1-v0.1.0-dev.3`, Qwen3.5-4B `d8b0f5e9760c` and `qwen3-embedding:0.6b` `ac6da0dfba84` on the advisor's PC, RTX 2070 8 GB, through an ngrok tunnel; Ollama 0.40.21). Each case keeps, for every model call, the call's time seen by the backend and Ollama's own `load_duration`, `prompt_eval_duration` and `eval_duration`. Part 2 is a probe of the model host (12 short synthetic requests, no world text). Only latency fields were read from VAL-01's saved cases: no case, gold or failure. Script: [split.py](split.py) (`uv run --package autonoetic-eval python eval/reports/mvp1-latency-split-dev3/split.py eval/reports/mvp1-baseline-qwen-final dev-01,dev-02,val-01`); output: [split-final-baseline.txt](split-final-baseline.txt).

## 1. The split (condition C, p50 unless marked; nearest-rank percentiles, as the harness)

| | DEV-01 | DEV-02 | VAL-01 |
|---|---|---|---|
| **First token, measured** p50 / **p95** | 4,638 / **5,263** ms | 4,442 / **5,413** ms | 4,271 / **5,039** ms |
| Retrieval (of which the question's embedding, in parallel) | 774 (540) | 760 (539) | 769 (544) |
| Model time on the host (prefill / decode / load), all calls before the first token | 2,704 (1,120 / 1,291 / 27) | 2,571 (983 / 1,289 / 28) | 2,359 (963 / 1,248 / 24) |
| Tunnel and queue, model calls (3 per answered case) | 1,022 | 1,014 | 1,020 |
| Backend, outside retrieval and model calls | 93 | 100 | 101 |
| Estimated with co-located models, p50 / p95 | 3,289 / 3,885 | 3,084 / 3,887 | 2,890 / 3,670 |
| (the same, keeping retrieval as measured) | 3,630 / 4,225 | 3,425 / 4,227 | 3,230 / 4,010 |

- The tunnel costs **340 ms per model call** (p50; p95 379 ms over 223 calls): the call's time minus Ollama's own. An answered case makes three model calls before its first token (sufficiency judge, generation, grounding judge) and one embedding call: about **1.4 s** per answer.
- **"Estimated with co-located models" is an estimate, not the PERF-03 measurement.** It subtracts each case's measured network time on its model calls, and 340 ms (the median network time of a call) from the question's embedding, from the measured first token. The measured PERF-03 numbers stay 5.26 / 5.41 / 5.04 s. The second line keeps retrieval as measured, in case the database retrievers, which run beside the embedding, are the slower half.
- **Even with the models next to the backend, p95 stays over 3 s** (3.7–3.9 s estimated): the host's model time is 2.4–2.7 s at p50, of which generation's decode (73–84 tokens at about 81–84 tokens/s, about 1 s) and three prefills (about 1 s together).

## 2. Changes that keep the behaviour identical

| Option | What was checked | Result |
|---|---|---|
| Start generation while the sufficiency judge runs, discard it if the judge says insufficient | Probe: one request alone, then two at once, three times each (about 1,290 prompt and 70 output tokens, `num_predict` 80) | **Not possible on this host.** Alone: 1.19–1.36 s on the server. In a pair, the second request's server time is 2.80 and 2.91 s with the **same** prefill (0.56 s) and decode (0.81 s) as alone: it waited for the first. Both requests took 3.8–4.2 s, the sum of the two. Ollama serves one request at a time here (`OLLAMA_NUM_PARALLEL` 1 in effect), so a parallel generation would delay the judge by its own length. Not built; the host's set-up was not changed |
| A fixed prompt prefix so Ollama reuses its cache | The three calls of an answer begin with three different system prompts (`answers/evidence.py`, `generate.py`, `grounding.py`), and the host keeps one cache slot, so consecutive calls share no prefix | **Not done.** A shared prefix needs the evidence moved before the instructions in at least two prompts: new model input, so new behaviour, to be re-validated on DEV. The most it could save is generation's prefill, 360–390 ms at p50 |
| Trim evidence tokens | Prefill of all three calls is about 1.0 s at p50 | **Not done.** Fewer tokens is new model input; at most a few hundred milliseconds, and the co-located estimate is 0.7–0.9 s over the target |

**Verdict.** No change that keeps the behaviour identical lowers first-token p95 on this host, so no DEV baseline was re-run for Phase 2 and nothing changed. PERF-03 still needs the team decision recorded in [latency-mvp1.md](../../../docs/operations/latency-mvp1.md): the options measured so far are the sufficiency judge off (about 4.0–4.2 s through the tunnel), streaming before verification (an SRS change), a host that serves requests in parallel (then speculative generation becomes possible), or models next to the backend (estimated 3.7–3.9 s p95, still over 3 s).

## Probe output (server times from Ollama, seconds)

| Request | Wall (through the tunnel) | Server total | Prefill (tokens) | Decode (tokens) |
|---|---|---|---|---|
| warm-up (not counted) | 2.604 | 1.673 | 0.773 (1,287) | 0.829 (71) |
| alone 0 | 2.051 | 1.359 | 0.559 (1,288) | 0.770 (66) |
| alone 1 | 2.074 | 1.191 | 0.558 (1,288) | 0.606 (52) |
| pair 0, first | 2.846 | 1.409 | 0.555 (1,288) | 0.816 (70) |
| pair 0, second | 4.237 | **2.800** | 0.558 (1,288) | 0.816 (70) |
| pair 1, first | 2.459 | 1.523 | 0.555 (1,288) | 0.934 (80) |
| pair 1, second | 3.835 | **2.910** | 0.561 (1,288) | 0.806 (69) |

Both requests of pair 0 took 4.238 s together, and of pair 1 3.836 s. Run 2026-12-12 about 00:22 PKT, between two extraction jobs (no other model job running).
