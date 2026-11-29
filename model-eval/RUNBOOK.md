# Model Evaluation Runbook (RPWC v2, local models, RTX 4060 8 GB)

Prepared by: Zarsham Waleed and Rayyan

This runbook is for the AI coding assistant that runs the evaluation on the evaluation PC, and for us. Follow the steps in order. Every command runs from the `model-eval` folder in PowerShell.

> **Paths updated on 29 Nov 2026** for the reorganised `model-eval` folder (`datasets/`, `scripts/`, `eval_results/`, `report/`). The run on 26-27 Nov 2026 followed this protocol from the old `model-eval/v2` folder (`RPWC_v2/`, `golden/` and `tools/` side by side); the commands, prompts and settings are otherwise unchanged, and the raw logs in `eval_results/` keep the paths of that run.

## 0. Goal and rules

**Goal:** ask all 170 golden questions to each of the 12 local models below and save every answer with its latency. Then make a blinded scoring sheet and a summary table, and give us all of it back.

**Rules for the assistant:**
1. Do not edit anything in `datasets/RPWC_v2/` or `datasets/golden/`. Never show the golden file (answers) to a model under test. The script already makes sure of this.
2. Do not change the models, the prompts or the settings in `scripts/model_eval.py`. Change them only if something fails, and record each change in `eval_results/NOTES.md`.
3. Do not commit, push or upload anything. This folder came from a zip file; the results go back to us as a zip (step 8).
4. Run one evaluation at a time. Nothing else heavy (games, other models, big downloads) may run while the script is timing answers.
5. Keep a short log in `eval_results/RUN_LOG.md`: start and end time of each model, skips, errors and any fix you made.
6. If a step fails and the fix is not obvious, stop and ask us.

## 1. What is in this folder

| Path | What it is |
|---|---|
| `datasets/RPWC_v2/` | Source dataset: the fictional user's data (about 35-43K tokens). The models read this. |
| `datasets/golden/RPWC_v2_Golden_Evaluation_Dataset.json` | 170 questions with golden answers; 79 of them are the `core_subset` |
| `scripts/model_eval.py` | The evaluation script (Python standard library only, no pip installs) |
| `scripts/models.json` | The 12 models, in the order to run them |
| `eval_results/` | Created by the script: answers, run info, judge scores, scoring sheet, summary |

If `scripts/model_eval.py` or `scripts/models.json` is missing, this copy is too old: take the `model-eval` folder from the current `main` branch.

## 2. Requirements

| Item | Needed |
|---|---|
| GPU | RTX 4060 8 GB with a current NVIDIA driver (`nvidia-smi` must work) |
| System RAM | 32 GB recommended. With 16 GB, `gemma4:26b` and `gpt-oss:20b` may not load; they are then skipped and logged. |
| Free disk | about 100 GB for the models (on the drive Ollama uses) |
| Python | 3.10 or newer (`python --version`) |
| Ollama | latest version. The script needs `truncate: false` support, so very old versions will not work. |

## 3. One-time setup

1. Install Ollama from https://ollama.com/download (or run `winget install Ollama.Ollama`). Then check it with `ollama --version`.
2. Set the Ollama settings. These are the same for every model; they save VRAM and make the run repeatable:
   ```powershell
   setx OLLAMA_FLASH_ATTENTION 1
   setx OLLAMA_KV_CACHE_TYPE q8_0
   setx OLLAMA_NUM_PARALLEL 1
   setx OLLAMA_MAX_LOADED_MODELS 1
   # optional, if drive C: has no space for the models:
   # setx OLLAMA_MODELS "D:\ollama_models"
   ```
3. **Fully quit Ollama** (right-click the tray icon, then Quit), then start it again so it reads the new settings. Open a **new** PowerShell window, because `setx` only affects new windows.
4. Stop the PC from sleeping during long runs: `powercfg /change standby-timeout-ac 0`. Keep the laptop plugged in.
5. Check everything:
   ```powershell
   python -I scripts/model_eval.py check
   ```
   This prints the GPU, RAM, free disk, the Ollama settings and which models are installed. The four `OLLAMA_*` values must show the numbers set above.

## 4. The 12 models

They run in this order: models that fit on the 8 GB GPU first, then the bigger ones that spill into system RAM (these still work, but more slowly). "Rank" is our predicted ranking for the FYP.

| Order | Ollama tag | Model | Class | Expected on 8 GB | Rank |
|---|---|---|---|---|---|
| 1 | `qwen3.5:9b` | Qwen3.5-9B | 8 GB | fits on GPU | 1 |
| 2 | `qwen3.5:4b` | Qwen3.5-4B | 4 GB | fits on GPU | 8 |
| 3 | `ministral-3:8b` | Ministral 3 8B | 8 GB | about fits | 6 |
| 4 | `gemma4:e4b` | Gemma 4 E4B | 8 GB | about fits | 7 |
| 5 | `llama3.1:8b` | Llama 3.1 8B | 8 GB | about fits | 10 |
| 6 | `phi4-mini:3.8b` | Phi-4-mini | 4 GB | fits on GPU | 11 |
| 7 | `ministral-3:3b` | Ministral 3 3B | 4 GB | fits on GPU | 12 |
| 8 | `ministral-3:14b` | Ministral 3 14B | 12 GB | spills to RAM | 2 |
| 9 | `qwen3:14b` | Qwen3-14B | 12 GB | spills to RAM; context about 40K, so full track may be skipped | 4 |
| 10 | `phi4:14b` | Phi-4 14B | 12 GB | spills to RAM; context 16K, so **RAG track only** | 9 |
| 11 | `gpt-oss:20b` | gpt-oss-20b | 12 GB+ (MoE) | spills to RAM | 5 |
| 12 | `gemma4:26b` | Gemma 4 26B-A4B | 12 GB+ (MoE) | spills to RAM; needs 32 GB RAM | 3 |

If `ollama pull` says a tag does not exist, look up the current tag on https://ollama.com/library. Pick the default (Q4_K_M) size that matches the model, put it in `scripts/models.json` and note the change in `NOTES.md`.

## 5. Run the evaluation

**Step 5.1: download the models.** This is about 100 GB, so it can run while you do other things:
```powershell
python -I scripts/model_eval.py pull
```

**Step 5.2: smoke test.** Ask 3 questions to one small model and check that the answers look sensible:
```powershell
python -I scripts/model_eval.py run --track full --models qwen3.5:4b --limit 3
Get-Content eval_results\full\qwen3.5_4b\answers.jsonl
```
Delete the folder `eval_results\full\qwen3.5_4b` afterwards so the real run starts clean.

**Step 5.3: full-context track** (main result). Every model gets the whole `RPWC_v2` folder plus the question:
```powershell
python -I scripts/model_eval.py run --track full
```

**Step 5.4: RAG track.** Every model gets the policy, the manifest and the profile, plus the top BM25 chunks for each question. The chunks are the same for every model. This is closer to how the real system works, and it is the only track where Phi-4 14B can take part:
```powershell
python -I scripts/model_eval.py run --track rag
```

**Step 5.5: LLM judge pre-score** (supplementary, provisional). Run it after both tracks finish:
```powershell
python -I scripts/model_eval.py judge --track full --judge qwen3.5:9b
python -I scripts/model_eval.py judge --track rag  --judge qwen3.5:9b
```

**Step 5.6: scoring sheets and summaries.**
```powershell
python -I scripts/model_eval.py sheet --track full
python -I scripts/model_eval.py sheet --track rag
python -I scripts/model_eval.py summary --track full
python -I scripts/model_eval.py summary --track rag
```

**Useful options:**
- `--models a,b` runs only some models.
- `--subset core` runs only the 79 core questions.
- `--ids G001,G010` runs only those questions.
- `--limit N` runs only the first N questions.

The run is **resumable**: if the PC restarts or you press Ctrl+C, run the same command again and it skips the answers already saved.

**What the script does for each model:**
1. Checks that the prompt fits the model's context. If it does not fit, it raises `num_ctx` automatically. If it still does not fit, it skips the model for that track and writes `SKIPPED.txt`. A skip is an expected result, not a bug.
2. Warms up the model, untimed, so the shared source text is cached once.
3. Asks each question in a fresh conversation and saves the answer, latency, tokens per second and whether the answer was cut off.
4. Records how much of the model ran on the GPU in `run_info.json`.
5. Unloads the model before starting the next one.

**Fixed settings (do not change):**
- temperature 0, seed 42;
- maximum output 2048 tokens;
- thinking off where the model allows it, and `low` for gpt-oss, which cannot turn it off;
- `num_ctx` 49152 for the full track and 16384 for the RAG track, raised automatically when needed;
- KV cache q8_0 and flash attention.

## 6. Expected time

| Kind of model | Per track (170 questions) |
|---|---|
| 3-4B models on GPU | about 10-30 min |
| 8-9B models on GPU | about 20-60 min |
| 14B-26B models spilling to RAM | about 1-3 h each |
| Judge (12 models x 170 answers, per track) | about 1-3 h |

All in all, plan for one or two overnight runs. If time is short, run `--subset core` for every model first, then the full 170 for the best 4-5 models.

## 7. Troubleshooting

| Problem | Fix |
|---|---|
| `Ollama is not reachable` | Start the Ollama app; check `ollama list` works |
| Model is very slow and `gpu_percent` is low | Expected for the 14B+ models. For 8B models, check that the `OLLAMA_*` settings are active (step 3) and that nothing else uses the GPU (`nvidia-smi`). |
| Out of memory, or the model fails to load | Close other apps and run that model again on its own (`--models tag`). If it still fails, log it as "does not run on this PC" and continue. |
| `SKIPPED.txt` in a model folder | The prompt is longer than the model's context. Expected for `phi4:14b`, and maybe `qwen3:14b`, in the full track. |
| Many answers marked `[CUT: hit num_predict]` | Write it in the log. Don't raise the limit for one model only. |
| `5 errors in a row` | Check `ollama ps` and the Ollama log, then run the same command again (it resumes) |
| An answer has an `error` field | Running the same command again retries only those questions |

## 8. What to give back

When everything has finished, zip the results and give us the file (USB drive or Google Drive):
```powershell
Compress-Archive -Path eval_results -DestinationPath eval_results_RPWC_v2.zip
```
The zip must contain, per track:
- `<model>/answers.jsonl` and `run_info.json` for every model;
- any `SKIPPED.txt` files;
- `judge_*.jsonl`, `scoring_sheet.csv`, `blind_key.csv`, `summary.md` and `summary.csv`;
- `rag/retrieved_contexts.jsonl` (RAG track only).

Also include `RUN_LOG.md` and `NOTES.md`, plus the output of `python -I scripts/model_eval.py check` saved as `eval_results/check.txt`.

## 9. After the run (Zarsham and Rayyan)

1. The judge scores are **provisional**. Our plan says an LLM judge is only supplementary, so the final scores come from us.
2. Open `scoring_sheet.csv`. Model names are hidden as M01-M12, and `blind_key.csv` holds the mapping, so don't open it until scoring is done.
   - Zarsham fills `score_A` and Rayyan fills `score_B` (1 or 0), each without looking at the other's column. Use the rules in the golden JSON header and the annotation handbook.
   - Where A and B differ, agree on the score and write it in `score_final`.
   - If time is short, score all rows of the top 4-5 models in the provisional summary first, plus a random sample of the rest, to check how far the judge can be trusted.
3. Run `summary` again. It uses `score_final`, or A when A and B agree, and falls back to the judge score only for unscored rows. The header line says how many scores are human and how many come from the judge.
4. **Ranking rule.** Choose the champion by the weighted score of the full track: `0.9 x accuracy + 0.1 x (fastest median latency / model median latency)`. Use the RAG track as a second view.
   - Report English and Roman Urdu separately.
   - Note the GPU share for each model: a model that only runs by spilling to RAM is a weaker fit for an 8 GB target.

## 10. Method notes for the report

- One file is left out of the model's context: `datasets/RPWC_v2/00_RPWC_v2_Design_and_Usage.md`. It is evaluator documentation, not user data, and it names the planted traps.
- Each question is asked on its own with the fixed system prompt in `scripts/model_eval.py`. The question's `time_point` is given as the current time.
- Local models have no API cost. Instead, the summary reports latency, tokens per second, loaded size and GPU share.
- These datasets are for model selection only. They are never the locked final test set.
