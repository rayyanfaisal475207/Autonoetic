# Model evaluation

How Autonoetic's local language model was chosen: the evaluation datasets, the scripts, every raw answer and the final report. Run on 26-27 November 2026 on the evaluation PC (RTX 4060 8 GB, Windows 11, Ollama).

**Start with the final report: [report/FINAL_REPORT.md](report/FINAL_REPORT.md).**

## Result

**Qwen3.5-4B (`qwen3.5:4b`, Q4_K_M on Ollama) is the selected model**, with Qwen3.5-9B as the backup.

- On 170 golden questions about a fictional user's data, it had the highest accuracy (75.9%) and the highest weighted score (0.730) in the full-context track. It came 2nd in the RAG track by 0.001.
- It runs entirely on the 8 GB target GPU and answers in 3.2 s (median).
- Twelve models were shortlisted and ten ran on the evaluation PC. Qwen3-14B ran in the RAG track only; Phi-4 14B and Gemma 4 26B did not load ([report/results/model_run_status.csv](report/results/model_run_status.csv)).

**The scores are provisional.** An LLM judge (`qwen3.5:9b`) scored every answer 0 or 1. The blinded human double-annotation is the next step (final report, section 8); the sheets are in `eval_results/<track>/scoring_sheet.csv`.

| Final position | Model | Full-context accuracy | Full weighted | RAG accuracy | RAG weighted | On GPU |
|---|---|---|---|---|---|---|
| 1 | Qwen3.5-4B | 75.9% | 0.730 | 68.2% | 0.664 | 100% |
| 2 | Gemma 4 E4B | 65.9% | 0.693 | 64.1% | 0.665 | 100% |
| 3 | Qwen3.5-9B | 72.4% | 0.669 | 67.1% | 0.631 | 73% |
| 4 | Ministral 3 8B | 71.2% | 0.647 | 68.6% | 0.643 | 55% |
| 5 | gpt-oss-20b | 68.2% | 0.637 | 68.2% | 0.631 | 40% |
| 6 | Ministral 3 14B | 70.0% | 0.634 | 68.2% | 0.626 | 39% |
| 7 | Ministral 3 3B | 53.5% | 0.525 | 54.7% | 0.563 | 100% |
| 8 | Phi-4-mini | 41.8% | 0.473 | 47.6% | 0.529 | 100% |
| 9 | Llama 3.1 8B | 48.8% | 0.462 | 50.0% | 0.504 | 71% |
| 10 | Qwen3-14B | not run | | 66.5% | 0.614 | 58% |

Weighted = 0.9 × accuracy + 0.1 × (fastest median latency / model median latency), fixed before the run; the ranking uses the full-context track. Full table: [report/results/final_ranking.csv](report/results/final_ranking.csv). One report per model: [report/models/](report/models/README.md).

## What is where

```
model-eval/
├── README.md            this file
├── RUNBOOK.md           the step-by-step protocol the evaluation followed (and how to re-run it)
├── report/              the outcome
│   ├── FINAL_REPORT.md  setup, method, results, reasoning, limitations, next steps
│   ├── README.md        guide to the report: how to reproduce, data dictionary, caveats
│   ├── results/         every result as CSV (ranking, accuracy by category / difficulty / behaviour,
│   │                    significance tests, per-question solve rates, every answer)
│   └── models/          one report per model, with an index
├── eval_results/        the raw output of the run, unchanged: answers, latency, run info, judge
│                        scores, blinded scoring sheets, console logs, run log and notes
├── datasets/            what the models were evaluated on
│   ├── README.md        the datasets, categories, scoring rules, assumptions
│   ├── PREPARATION.md   how they were prepared
│   ├── VALIDATION_REPORT.md
│   ├── RPWC_v2/         the source world: one fictional user's synced data (what the model reads)
│   └── golden/          170 golden questions and answers (never shown to a model)
├── scripts/             model_eval.py (the evaluation), build_report.py (the report), models.json,
│                        model_assessments.json, and the dataset tools
└── archive/rpwc-v1/     the superseded v1 datasets, kept for reference
```

"RPWC v2" is the dataset's name and version (the Reference Personal World Corpus, rebuilt for the final plan). The `RPWC_v2/` folder keeps that name because the prompts labelled every file `RPWC_v2/<path>` and the golden set's evidence references use the same paths.

## Reproduce

Everything uses the Python standard library only. Commands run from this folder.

Re-check the datasets and rewrite `datasets/VALIDATION_REPORT.md` (the golden set and the computed source files have their own build scripts; see [datasets/README.md](datasets/README.md)):

```powershell
python -I scripts/validate_datasets.py
```

Rebuild every result CSV and model report from `eval_results/` (for example after the human scoring):

```powershell
python -I scripts/build_report.py
```

Re-run the evaluation itself (needs Ollama and the models; full steps in [RUNBOOK.md](RUNBOOK.md)):

```powershell
python -I scripts/model_eval.py check
```

## History

- **Datasets v2** (RPWC v2 and its golden set) were built and validated on the `model-eval-updated-dataset` branch and merged into `main`.
- **The evaluation run** of 26-27 November 2026 was exported from the evaluation PC and added on 29 November 2026.
- **The folder was reorganised** the same day: `v2/` was split into `datasets/`, `scripts/`, `eval_results/` and `report/`; the report package's duplicate copies of the dataset and raw results were removed; and the v1 files moved to `archive/rpwc-v1/`.
  - The scripts were re-pointed and re-run: they rebuild the same golden set, computed files, result CSVs and model reports, and the same prompt bundle the models saw.
  - The raw files in `eval_results/` keep the paths of the run (the old `model-eval/v2` folder).

## Where this is used

The MVP 1 plan (`mvp1/README.md`, Foundation 8) takes its provisional models from evaluations like this one. The MVP 1 code still runs on its stub model until a model is wired into the gateway and the MVP 1 baseline is re-run (`mvp1/docs/evidence/grounded-memory-readiness.md`).
