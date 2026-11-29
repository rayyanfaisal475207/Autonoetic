# RPWC v2 evaluation run log

PC: RTX 4060 8 GB (driver 616.64), 31.2 GB RAM, Windows 11, Python 3.12.10, Ollama 0.40.18. Models on C: (172 GB free), OLLAMA_MODELS not set.

## Setup (2026-11-26)

- 15:2x: `setx` for OLLAMA_FLASH_ATTENTION=1, OLLAMA_KV_CACHE_TYPE=q8_0, OLLAMA_NUM_PARALLEL=1, OLLAMA_MAX_LOADED_MODELS=1. `powercfg /change standby-timeout-ac 0`.
- Ollama server (started 15:00) could not be stopped by the assistant (Access is denied). Its server.log showed the old config (flash attention off, KV cache default). Waiting for a manual Quit + restart from the tray.
- 15:34: user quit and restarted Ollama. server.log confirms FLASH_ATTENTION=true, KV_CACHE_TYPE=q8_0, NUM_PARALLEL=1, MAX_LOADED_MODELS=1. Saved `check.txt`.
- 15:3x: started `pull` for all 12 models. The smoke test waits until all downloads finish (rule 4: no big downloads while answers are timed).
- 19:58: pull stalled on llama3.1:8b at 2.0/4.9 GB (no disk writes since 19:38). Stopped and restarted `pull` with the user's OK; it resumed and finished llama3.1:8b, phi4-mini:3.8b, ministral-3:3b. 22:30: 7/12 installed, ministral-3:14b at 62%, ~1.7 MB/s.
- 2026-11-27 08:51: pull finished, all 12 models installed (no failed tags, no models.json changes).
- 08:5x: smoke test `run --track full --models qwen3.5:4b --limit 3`. Prompt = 48,753 tokens, so num_ctx auto-raised 49152 -> 57344. Loaded 3.99 GB, 100% GPU. G001 7.0 s, G002 3.2 s, G003 2.6 s, ~54 tok/s, all done=stop, all 3 correct vs golden. Deleted `eval_results/full/qwen3.5_4b` afterwards.
  Note: at ~48.7K prompt tokens, qwen3:14b (~40K ctx) and phi4:14b (16K) are expected to be SKIPPED in the full track.
- Before the full run: other jobs on the PC (27 python outreach workers, Steam) were idle (0 CPU over 10 s, GPU 0%, 3 MiB).
## Full track (started 2026-11-27 08:55)

| Model | Start | Prompt tok / num_ctx | Loaded / GPU | Median latency | Errors | Cut |
|---|---|---|---|---|---|---|
| qwen3.5:9b | 08:55 | 48,753 / 57344 | 7.09 GB / 73.3% | 8.3 s | 0 | 0 |
| qwen3.5:4b | 09:24 | 48,753 / 57344 | 3.99 GB / 100% | 3.2 s | 0 | 0 |
| ministral-3:8b | 09:37 | 47,824 / 53248 | 9.07 GB / 55.4% | 22.3 s | 0 | 0 |
| gemma4:e4b | 10:52 | 50,571 / 57344 | 0.61 GB / 100% (*) | 1.5 s | 0 | 0 |
| llama3.1:8b | 10:58 | 42,199 / 49152 | 8.23 GB / 71.4% | 6.9 s | 0 | 3 (G047, G112, G116) |
| phi4-mini:3.8b | 11:39 | 42,134 / 49152 | 5.77 GB / 100% | 1.6 s | 0 | 0 |
| ministral-3:3b | 11:46 | 47,824 / 53248 | 5.15 GB / 100% | 3.6 s | 0 | 0 |
| ministral-3:14b | 12:01 | 47,824 / 53248 | 12.61 GB / 39.2% | 35.9 s | 0 | 0 |
| qwen3:14b | 14:02 | 46,484 / 40960 | - | SKIPPED (trained ctx 40960 < needed ~53248; expected) | - | - |
| phi4:14b | 14:02 | - | - | SKIPPED (trained ctx 16384; expected). Note: Ollama's llama-server crashed on load (ggml-impl.h fatal error, exit 0xc0000409) instead of a clean "too long" reply. | - | - |
| gpt-oss:20b | 14:04 | 42,205 / 49152 | 13.16 GB / 40.2% | 6.7 s | 0 | 3 (G029, G074, G168) |
| gemma4:26b | 14:34 | - | - | LOAD FAILED: `CUDA error: shared object initialization failed` (ggml-cuda.cu:119), exit 0xc0000409. SKIPPED.txt says "prompt does not fit", but that is wrong: it was a load crash, not a context skip. | - | - |

Full track ended 14:35. 0 errors in any answers file.

- gpt-oss:20b has 4 empty answers: G029, G074, G168 used all 2048 output tokens on thinking (6-8K thinking chars, think="low") and never wrote an answer; G058 stopped normally after 60 tokens with an empty answer. Limit not raised (runbook: don't raise for one model). These will score 0.
- 14:36-14:37: retried gemma4:26b on its own (`run --track full --models gemma4:26b`). Prompt 50,575 tokens; load at num_ctx 57344 failed twice with `CUDA error: out of memory` (Ollama: "llama-server reported out-of-memory during startup"). GPU was empty before the retry (3 MiB used, no model loaded); free system RAM 16.6 GB of 31.2 GB. **Logged as: does not run on this PC (full track).** SKIPPED.txt again says "prompt does not fit", but the real cause is the out-of-memory load failure. Continuing per runbook.

## RAG track (14:38-20:19, rag_chars 20000, num_ctx 16384 for all; 170 retrieved contexts saved)

| Model | Start | Prompt tok (warm-up) | Loaded / GPU | Median latency | Errors | Cut / empty |
|---|---|---|---|---|---|---|
| qwen3.5:9b | 14:39 | 13,263 | 6.04 GB / 85.5% | 11.1 s | 0 | 0 / 0 |
| qwen3.5:4b | 15:11 | 13,263 | 3.2 GB / 100% | 6.2 s | 0 | 0 / 0 |
| ministral-3:8b | 15:29 | 13,183 | 6.25 GB / 81.8% | 12.3 s | 0 | 0 / 0 |
| gemma4:e4b | 16:06 | 13,568 | 0.41 GB / 100% (*unreliable, see full track*) | 3.5 s | 0 | 0 / 0 |
| llama3.1:8b | 16:17 | 11,970 | 5.49 GB / 100% | 5.7 s | 0 | 0 / 0 |
| phi4-mini:3.8b | 16:36 | 11,895 | 3.55 GB / 100% | 3.1 s | 0 | 1 (G123) / 0 |
| ministral-3:3b | 16:45 | 13,183 | 3.1 GB / 100% | 4.4 s | 0 | 0 / 0 |
| ministral-3:14b | 16:59 | 13,183 | 9.3 GB / 54.1% | 26.8 s | 0 | 0 / 0 |
| qwen3:14b | 18:24 | 12,811 | 10.2 GB / 58.0% | 20.0 s | 0 | 0 / 0 |
| phi4:14b | ~19:25 | - | - | LOAD FAILED: llama-server crash, exit 0xc0000409 (same as full track) | - | - |
| gpt-oss:20b | 19:25 | 11,966 | 13.1 GB / 43.2% | 17.9 s | 0 | 0 / 1 |
| gemma4:26b | ~20:18 | - | - | LOAD FAILED: `CUDA error: out of memory` at num_ctx 16384 | - | - |

- 20:19-20:20: retried phi4:14b and gemma4:26b each on its own (`run --track rag --models <tag>`). phi4:14b: same llama-server crash (exit 0xc0000409) on both warm-up attempts. gemma4:26b: same `CUDA error: out of memory` on both warm-up attempts. **Both logged as: does not run on this PC (RAG track).** phi4:14b therefore has no results in either track.

## Judge (step 5.5)

- 20:20-20:47: `judge --track full --judge qwen3.5:9b`: 1530 answers judged, 0 unparsed.
- 20:47-21:19: `judge --track rag --judge qwen3.5:9b`: 1700 answers, 1 unparsed (ministral-3:8b G136: the judge wrote invalid JSON, with Roman Urdu text after the object). Left unscored for the human annotators; not re-run (temperature 0, so a re-run would most likely give the same output).

## Sheets, summaries, packaging (21:19-21:2x)

- `sheet` + `summary` for both tracks: full 1530 rows (9 models), RAG 1700 rows (10 models). All scores so far are provisional LLM-judge scores.
- Re-saved `check.txt` (all 12 models installed).
- Zipped `eval_results` to `eval_results_RPWC_v2.zip` (in `model-eval/v2`). The extra `*_console.log` files are the raw console output of each run, kept for reference.

(*) gemma4:e4b: `/api/ps` reported only 0.61 GB loaded, which cannot be the whole 6.6 GB model. The answers are real and sensible (spot-checked G001, G002), so the loaded-size/GPU% figure for this model is unreliable; check it by hand (`ollama ps` while it is loaded) before quoting it in the report. Script not changed.

- `check` passed: GPU, RAM, disk, Python, Ollama reachable; 0 of 12 models installed; 40 source files (~34.6K tokens by chars/4), 170 questions, 79 core.
