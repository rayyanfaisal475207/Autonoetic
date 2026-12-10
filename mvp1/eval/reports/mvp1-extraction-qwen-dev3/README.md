# Claim F1 on the audited gold (`dev.3`)

`python -m autonoetic_eval.extraction_eval` on DEV-01 and DEV-02, 2026-12-10. This re-measures the extraction scores of the [tuned baseline](../mvp1-baseline-qwen-tuned/README.md) against the audited gold, because those reports kept only counts and could not be re-scored. Handover §3.1 part A; MC8, deviation "Claim F1 below target".

## How this run was made

- **Code:** git `12c7c60` (DEV-01) and `78d702f` (DEV-02). Neither commit changes the backend or the extraction evaluation since `6be4cb0` (local `main`), so both worlds ran the same extraction code: prompt `memory-extraction` v2, with the gleaning pass, evidence repairs and email and table complements of the tuned baseline.
- **Dataset:** `datasets-mvp1-v0.1.0-dev.3` (the DS1 audit fixes). The worlds were rebuilt on this laptop before the run: gold spans DEV-01 218, DEV-02 162. DS4 added MVP 2 parts to these worlds, but every MVP 1 output keeps its hash ([CHANGELOG](../../../datasets/CHANGELOG.md)), so this is the `dev.3` MVP 1 gold.
- **Model:** Qwen3.5-4B, `qwen3.5:4b` (Q4_K_M), `ollama list` ID `d8b0f5e9760c`, Ollama 0.40.21, through the native `ollama` adapter. Settings: temperature 0, seed 42, `num_ctx` 16384, thinking off, maximum output 2048 tokens.
- **Hardware:** the project advisor's PC (NVIDIA GeForce RTX 2070, 8 GB; [hardware profile](../hardware-profile.md#team-machines-to-add)), with the chat model and the embedder both loaded 100% on the GPU, reached from Zarsham's laptop through an ngrok tunnel. Synthetic worlds only (ADR 004).
- **Network:** the tunnel dropped for seconds at a time, and the laptop lost its internet connection for about an hour (15:55–16:55 PKT). A first attempt was discarded: it had 7 and 2 failed documents and E03 0.80 and 0.74, all from network failures (ngrok `ERR_NGROK_3200`, `ERR_NGROK_3004`, connection resets). For the runs reported here, the backend reached the tunnel through a retrying relay on the laptop. The relay re-sends a request only when the network failed and Ollama never answered; Ollama's own replies pass through unchanged. Generation is deterministic at these settings, so a re-sent request asks for the same answer. DEV-01 (15:40–15:54 PKT): 0 failed documents, 0 provider retries, the relay re-sent requests during short drops (no request lost). DEV-02 (17:00–17:05 PKT, run again after the outage): 0 failed documents, 0 provider retries, 0 re-sent requests. Timings are not reported here; they would include the tunnel's round trip.

## Results

Pooled over both worlds: tp, fp and fn summed, then precision, recall and F1 (as in the tuned README's "Extraction (E02, E03)" table).

| Kind | tp | fp | fn | Precision | Recall | F1 | Target |
|---|---|---|---|---|---|---|---|
| **Claim** | 84 | 49 | 79 | 0.632 | 0.515 | **0.568** | ≥ 0.75: **not met** |
| Date | 57 | 1 | 9 | 0.983 | 0.864 | **0.919** | ≥ 0.9: **met** |
| Commitment | 10 | 0 | 11 | 1.000 | 0.476 | 0.645 | |
| Entity | 96 | 123 | 34 | 0.438 | 0.738 | 0.550 | |

**E03 schema validity: 1.0** (130 of 130 structured calls, 0 repaired). Target ≥ 98%: **met**. 0 failed documents.

Per world:

| World | Documents | Claim F1 (P, R) | Date F1 | Commitment F1 | Entity F1 | E03 | File |
|---|---|---|---|---|---|---|---|
| DEV-01 | 33 | 0.678 (0.729, 0.633) | 0.957 | 0.588 | 0.495 | 1.0 (66/66) | [extraction-dev-01.json](extraction-dev-01.json) |
| DEV-02 | 32 | 0.389 (0.458, 0.339) | 0.873 | 0.714 | 0.626 | 1.0 (64/64) | [extraction-dev-02.json](extraction-dev-02.json) |

## What it means

- **Claim F1 is 0.568 on the audited gold**, against 0.586 on `dev.2` with the same code. The deviation stands: claim F1 stays below 0.75. **Recall (0.515) is still the larger loss**, as before (0.518), which is what prompt v3 (M9, handover §3.1 part B) is for.
- The two numbers are not a like-for-like comparison of the model. The gold changed (55 spans removed, new rules for offices, examinations and commitment due dates), and the model's extraction is not bit-for-bit deterministic across runs: it predicted 133 claims here, against 126 in the tuned run.
- DEV-02 is much weaker than DEV-01 on claims (0.389 against 0.678). The predictions are kept in the reports, so part B can see which claims are missed per document.
- Entity F1 fell (0.719 to 0.550) because the audit removed names that only refer, which the model still extracts: 123 entity false positives.
- If the gold changes again, re-score without a model: `python -m autonoetic_eval.extraction_eval <world> --rescore <report> --out <new report>`.
