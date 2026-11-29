# Autonoetic Model Evaluation: RPWC v2 (final package)

This is the report of the local-model evaluation for the Autonoetic FYP: the final report with the reasoning behind the model choice, all results as CSV and a per-model report for each of the 12 models. The evaluation script, the dataset and every raw answer sit next to it in the `model-eval` folder (section 1).

**Result:** **Qwen3.5-4B (`qwen3.5:4b`)** is the selected model. It had the highest accuracy (75.9%) and the highest weighted score in the full-context track, it runs 100% on an 8 GB GPU, and it answers in 3.2 s (median). Scores are from an LLM judge and are provisional until the human double-annotation is done. **Start with [FINAL_REPORT.md](FINAL_REPORT.md).**

---

## 1. Where everything is

The report lives in `report/`; what it is built from sits next to it in the `model-eval` folder. Nothing is duplicated.

```
model-eval/
├── README.md                     overview, result and layout
├── RUNBOOK.md                    the step-by-step protocol the evaluation followed
├── report/                       THIS FOLDER
│   ├── README.md                 this file: guide, how to reproduce, data dictionary
│   ├── FINAL_REPORT.md           the report: setup, method, results, reasoning, limitations
│   ├── results/                  ALL RESULTS AS CSV (built by scripts/build_report.py)
│   └── models/                   ONE REPORT PER MODEL (built by scripts/build_report.py)
│       ├── README.md             index table of all 12 models
│       └── 01_qwen3.5_9b.md ... 12_gemma4_26b.md
├── scripts/
│   ├── model_eval.py             evaluation harness (check, pull, run, judge, sheet, summary)
│   ├── models.json               the 12 models, run order and settings
│   ├── build_report.py           builds report/results/*.csv and report/models/*.md from eval_results/
│   ├── model_assessments.json    the written assessment of each model (used in report/models/*.md)
│   └── build_golden.py, generate_computed_sources.py, validate_datasets.py   (dataset tools)
├── datasets/
│   ├── RPWC_v2/                  source dataset given to the models (40 files, plus the evaluator-only design doc)
│   └── golden/                   170 golden questions and answers (never shown to the models)
└── eval_results/                 RAW OUTPUT of the evaluation run (unchanged)
    ├── check.txt                 hardware / Ollama / model check
    ├── RUN_LOG.md                timestamped log of every step, failure and retry
    ├── NOTES.md                  deviations and caveats (no settings were changed)
    ├── *_console.log             raw console output of each run
    ├── full/  and  rag/          one folder per track:
    │   ├── <model>/answers.jsonl   one JSON line per question: answer, latency, tokens, done_reason
    │   ├── <model>/run_info.json   model details, options, loaded size, GPU share, start time
    │   ├── <model>/SKIPPED.txt     only for models that did not run (see the note in section 5)
    │   ├── judge_qwen3.5_9b.jsonl  LLM-judge score + reason for each answer
    │   ├── scoring_sheet.csv       blinded sheet for the human annotators (models shown as M01-M12)
    │   ├── blind_key.csv           M-code -> model mapping (do not open before human scoring)
    │   └── summary.md / .csv       the script's own summary table
    └── rag/retrieved_contexts.jsonl  the BM25 chunks used for every question (same for all models)
```

The raw files in `eval_results/` keep the paths of the run (it ran from the old `model-eval/v2` folder); the files themselves are unchanged.

---

## 2. What was evaluated

| | |
|---|---|
| Question set | 170 golden questions (79 core) in 24 categories: factual lookup, multi-hop reasoning, numeric calculation, current vs superseded versions, conflicts, false premises, unanswerable questions, permissions, prompt injection, action safety, browser extension, Roman Urdu and more |
| Models | 12 local models served by Ollama (Qwen3.5 4B/9B, Qwen3 14B, Ministral 3 3B/8B/14B, Gemma 4 E4B/26B, Llama 3.1 8B, Phi-4-mini, Phi-4 14B, gpt-oss-20b) |
| Tracks | **Full context:** the whole dataset in the prompt. **RAG:** policy, profile and manifest, plus the top BM25 chunks per question |
| Hardware | RTX 4060 8 GB, 31 GB RAM, Windows 11, Ollama 0.40.18 |
| Settings | temperature 0, seed 42, max 2048 output tokens, thinking off (gpt-oss: `low`), flash attention, q8_0 KV cache |
| Scoring | 0/1 per answer against the golden answer, required points, expected behaviour and forbidden claims. Provisional scores come from an LLM judge (`qwen3.5:9b`); blinded sheets are ready for two human annotators |
| Ranking rule | Weighted = 0.9 x accuracy + 0.1 x (fastest median latency / model median latency), full-context track |
| Run dates | 26-27 November 2026. Full track 08:55-14:37, RAG track 14:38-20:20, judge 20:20-21:19 (27 Nov) |

---

## 3. How to reproduce

All commands run in PowerShell **from the `model-eval` folder** (one level up from this one). They need Python 3.10+ and Ollama. `model_eval.py` uses only the Python standard library and finds `datasets/RPWC_v2/`, `datasets/golden/` and `eval_results/` next to `scripts/`.

**One-time Ollama settings.** After setting these, quit Ollama and start it again:

```powershell
setx OLLAMA_FLASH_ATTENTION 1
setx OLLAMA_KV_CACHE_TYPE q8_0
setx OLLAMA_NUM_PARALLEL 1
setx OLLAMA_MAX_LOADED_MODELS 1
```

**Evaluation steps.** The `run` steps are resumable: answers that are already saved are skipped. To start a fresh run, move `eval_results/` away first.

```powershell
python -I scripts/model_eval.py check
```
```powershell
python -I scripts/model_eval.py pull
```
```powershell
python -I scripts/model_eval.py run --track full
```
```powershell
python -I scripts/model_eval.py run --track rag
```
```powershell
python -I scripts/model_eval.py judge --track full --judge qwen3.5:9b
```
```powershell
python -I scripts/model_eval.py judge --track rag --judge qwen3.5:9b
```

**Sheets and summaries.** `sheet` refuses to overwrite a sheet that may hold human scores unless you pass `--force`.

```powershell
python -I scripts/model_eval.py sheet --track full
```
```powershell
python -I scripts/model_eval.py summary --track full
```

**Rebuild every CSV and per-model report.** Run this again after the human annotators fill in the scoring sheets.

```powershell
python -I scripts/build_report.py
```

Useful filters for `run` and `judge`: `--models qwen3.5:4b,gemma4:e4b`, `--subset core`, `--ids G001,G010`, `--limit 3`.

### What the evaluation script does for each model

1. It checks that the prompt fits the context window, and raises `num_ctx` if needed, up to the model's trained context. If the prompt still doesn't fit, it writes `SKIPPED.txt`.
2. It warms up the model, untimed, so the shared context is cached once.
3. It asks every question in a fresh conversation with the fixed system prompt and the question's `time_point` as the current time. It saves the answer, latency, tokens per second and whether the answer was cut off.
4. It records the loaded size and GPU share in `run_info.json`, then unloads the model.

---

## 4. Data dictionary: `results/`

| File | One row per | Key columns |
|---|---|---|
| `final_ranking.csv` | model (all 12) | `final_position`; full and RAG `rank`, `accuracy` and `weighted`; `mean_weighted_both_tracks`; `gpu_percent` |
| `summary_full.csv`, `summary_rag.csv` | model that ran | `rank_weighted`, `rank_accuracy`, `accuracy` with `accuracy_ci95_low/high` (Wilson), `core_accuracy`, `english_accuracy`, `roman_urdu_accuracy`, median/mean/p90/max latency, `median_tokens_per_s`, `num_ctx`, `loaded_gb`, `gpu_percent`, `gpu_note`, `cut_answers`, `empty_answers`, `weighted_score`, score sources (`scores_human`, `scores_judge`, `unscored`) |
| `model_run_status.csv` | model (all 12) | `full_status` / `rag_status` (`ran` or `not run`), number of answers, and the real reason a model did not run |
| `accuracy_by_category_<track>.csv` | category (24) | number of questions, then one accuracy column per model |
| `accuracy_by_difficulty_<track>.csv` | difficulty (4) | same layout |
| `accuracy_by_expected_behavior_<track>.csv` | expected behaviour (12) | same layout |
| `champion_vs_others_<track>.csv` | other model | paired counts (`both_correct`, `only_champion_correct`, `only_other_correct`, `both_wrong`), `accuracy_difference`, `mcnemar_exact_p`, `significant_at_0.05` |
| `per_question_solve_rate_<track>.csv` | question (170) | how many models answered it correctly (`solve_rate`); shows the questions no model or every model got right |
| `all_answers_full.csv`, `all_answers_rag.csv` | answer (model x question) | question metadata, `question`, `golden_answer`, `model_answer`, `score`, `score_source` (`human` / `judge` / `unscored`), `judge_reason`, `latency_s`, tokens, `done_reason` (`length` = cut at 2048 tokens), `thinking_chars` |

Accuracies are fractions from 0 to 1. Latency is in seconds. The CSVs are UTF-8 with a BOM, so Excel opens them with the Roman Urdu text intact.

**Score priority:** `score_final` → `score_A` when it equals `score_B` → LLM judge → unscored. This is the same rule `model_eval.py summary` uses.

---

## 5. Known caveats (details in `../eval_results/NOTES.md`)

- **Scores are provisional.** They come from an LLM judge that belongs to the same model family as the winner. Human scoring is the planned next step (FINAL_REPORT section 8).
- **Models that did not run:**
  - `qwen3:14b` was skipped in the full track because its context is too short. It has RAG results.
  - `phi4:14b` crashed Ollama's model server on load, and `gemma4:26b` ran out of CUDA memory on load. Neither has results.
  - The `SKIPPED.txt` files show the script's generic "prompt does not fit" text. The real reasons are in `results/model_run_status.csv` and `RUN_LOG.md`.
- **The GPU share for `gemma4:e4b` is unreliable.** Ollama reported only 0.41-0.61 GB loaded.
- **`gpt-oss:20b` gave 4 empty answers in the full track.** In 3 of them its reasoning used up the 2048-token output limit. The limit was not raised for one model only.
- **Nothing in `datasets/RPWC_v2/` or `datasets/golden/` was edited** (the golden set's header now records its new folder). No model, prompt or setting was changed during the run.
