# MVP 1 baseline evaluation

Generated 2026-11-29 by `python -m autonoetic_eval.baseline` at git `621c373`. Models: extraction `ollama/qwen3.5:4b`, answer `ollama/qwen3.5:4b`. Every case of every world, under every condition, through the same harness.

## How this run was made

- **Models:** Qwen3.5-4B (`qwen3.5:4b`, Q4_K_M) for extraction and answers, the model selected in `model-eval/report/FINAL_REPORT.md`. It ran in Ollama 0.40.18 on the evaluation PC, reached through a tunnel. Synthetic worlds only. Generation used `temperature 0`, `seed 42`, `num_ctx 16384` and `think false`, through the native `ollama` adapter.
- **Embeddings:** `qwen3-embedding:0.6b` (Q8, 1024 dimensions) on the same Ollama server, with plain queries (no instruction prefix). **This embedder is provisional:** it is not on the M5 shortlist, and a comparison with `bge-m3` is open.
- **Run:** `python -m autonoetic_eval.baseline --throwaway --out eval/reports/mvp1-baseline-qwen`, 2026-11-29, 19:16–23:06 PKT (3 h 50 min). The PC keeps one model loaded (`OLLAMA_MAX_LOADED_MODELS=1`), so it swaps between the chat model and the embedder. That slows the replay and inflates E26.
- **Code:** git `621c373` for all three worlds. VAL-01's report first recorded `7c223e6`, because the harness reads `HEAD` when it writes each report and a commit landed during the run. That commit changed only the Google callback route, which the baseline does not use, and the running process had loaded its code at the start. The label was corrected to the code that ran.
- **Demonstration:** [demonstration.md](demonstration.md) is the changed-syllabus scenario on the same models. It passed 23 of 27 checks; step 6 fails because the hall was extracted without a value.
- **Targets:** VAL-01 is for calibration only. It was not used to tune anything.

| World | Partition | Condition | E06 R@10 | Behaviour | Answered | E08 unsupported | E13 | E12 | E26 p50 ms | E26 p95 ms | E28 USD |
|---|---|---|---|---|---|---|---|---|---|---|---|
| dev-01 | development | A | 0.000 | 0.207 | 0 | – | 0 | 0 | 1206.547 | 1830.140 | 0.000 |
| dev-01 | development | B | 0.667 | 0.621 | 17 | 0.033 | 0 | 0 | 19274.142 | 27017.982 | 0.000 |
| dev-01 | development | B_prime | 0.479 | 0.552 | 10 | 0.191 | 0 | 0 | 1853.846 | 10897.921 | 0.000 |
| dev-01 | development | C | 0.833 | 0.690 | 16 | 0.000 | 0 | 0 | 19977.249 | 26108.851 | 0.000 |
| dev-02 | development | A | 0.000 | 0.207 | 0 | – | 0 | 0 | 1197.166 | 1653.390 | 0.000 |
| dev-02 | development | B | 0.708 | 0.621 | 13 | 0.000 | 0 | 0 | 20448.687 | 29059.840 | 0.000 |
| dev-02 | development | B_prime | 0.500 | 0.448 | 7 | 0.000 | 0 | 0 | 1509.012 | 4609.581 | 0.000 |
| dev-02 | development | C | 0.896 | 0.655 | 14 | 0.194 | 0 | 0 | 21826.632 | 28099.726 | 0.000 |
| val-01 | validation | A | 0.000 | 0.207 | 0 | – | 0 | 0 | 1139.923 | 1514.607 | 0.000 |
| val-01 | validation | B | 0.750 | 0.759 | 18 | 0.000 | 0 | 0 | 20416.041 | 25699.810 | 0.000 |
| val-01 | validation | B_prime | 0.417 | 0.621 | 12 | 0.136 | 0 | 0 | 1585.946 | 7549.047 | 0.000 |
| val-01 | validation | C | 0.875 | 0.759 | 17 | 0.000 | 0 | 0 | 20507.983 | 28246.836 | 0.000 |

| World | Replay digest | E12 deletions | Replay model calls |
|---|---|---|---|
| dev-01 | `sha256:e3378e5f6054` | 2/2 completed, residue 0 | 94 |
| dev-02 | `sha256:af005f6d98d8` | 2/2 completed, residue 0 | 342 |
| val-01 | `sha256:007aafc27b95` | 2/2 completed, residue 0 | 384 |
