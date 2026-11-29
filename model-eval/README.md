# Model evaluation

How Autonoetic's local language model was chosen: the evaluation datasets, the scripts, every raw answer and the final report.

| What | Where |
|---|---|
| **Final report and the selected model** | [v2/Model_Evaluation_Final_Report/FINAL_REPORT.md](v2/Model_Evaluation_Final_Report/FINAL_REPORT.md) |
| Guide to the final package (contents, how to reproduce, data dictionary) | [v2/Model_Evaluation_Final_Report/README.md](v2/Model_Evaluation_Final_Report/README.md) |
| One report per model | [v2/Model_Evaluation_Final_Report/models/](v2/Model_Evaluation_Final_Report/models/README.md) |
| All results as CSV: ranking, accuracy by category, difficulty and expected behaviour, per-question solve rates, every answer | [v2/Model_Evaluation_Final_Report/results/](v2/Model_Evaluation_Final_Report/results/) |
| Raw run output: answers, latency, judge scores, blinded scoring sheets, logs | [v2/eval_results/](v2/eval_results/) |
| Datasets v2: the RPWC v2 source world and the 170-question golden set | [v2/README.md](v2/README.md) |
| How the datasets were prepared, and their validation | [v2/DATASET_PREPARATION.md](v2/DATASET_PREPARATION.md), [v2/validation_report.md](v2/validation_report.md) |
| The protocol the run followed | [v2/MODEL_EVAL_RUNBOOK.md](v2/MODEL_EVAL_RUNBOOK.md) |
| Scripts | [v2/tools/](v2/tools/) (datasets and the eval); [v2/Model_Evaluation_Final_Report/scripts/](v2/Model_Evaluation_Final_Report/scripts/) (the eval and the report builder) |
| Datasets v1 (superseded, kept for reference) | `RPWC.zip`, `RPWC_Golden_Evaluation_Dataset.json` |

## Result

**Qwen3.5-4B (`qwen3.5:4b`, Q4_K_M on Ollama) is the selected model**, with Qwen3.5-9B as the backup. On 170 golden questions about a fictional user's data it had the highest accuracy (75.9%) and weighted score (0.730) in the full-context track. It came 2nd in the RAG track by 0.001, runs entirely on the 8 GB target GPU and answers in 3.2 s (median). Twelve models were shortlisted; ten ran on the RTX 4060 8 GB evaluation PC.

**The scores are provisional.** An LLM judge (`qwen3.5:9b`) scored every answer 0 or 1; the blinded human double-annotation is the next step (final report, section 8).

## Where this is used

The MVP 1 plan (`mvp1/README.md`, Foundation 8) picks its provisional models from evaluations like this one. The MVP 1 code still runs on its stub model until a model is wired into the gateway and the MVP 1 baseline is re-run (`mvp1/docs/evidence/grounded-memory-readiness.md`).
