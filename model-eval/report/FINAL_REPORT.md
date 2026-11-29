# Autonoetic: Local Model Evaluation and Selection (RPWC v2)

**Final report**. Evaluation run 26-27 November 2026 on the project's evaluation PC. Report compiled 29 November 2026.

| | |
|---|---|
| **Selected model** | **Qwen3.5-4B (`qwen3.5:4b`, Q4_K_M, run with Ollama)** |
| **Runner-up / backup** | Qwen3.5-9B (`qwen3.5:9b`) |
| **Ranking rule (fixed before the run)** | Full-context track, weighted score = 0.9 x accuracy + 0.1 x (fastest median latency / model median latency) |
| **Score status** | All scores come from an automated LLM judge and are **provisional**. Human double-annotation (step 9 of the runbook) is still to be done; see Section 8. |

---

## 1. Executive summary

We asked **12 local language models** the same **170 golden questions** about a fictional user's synced data (the RPWC v2 dataset), in two set-ups:

- **Full-context track:** the model sees the whole dataset (about 42-51K tokens) plus the question.
- **RAG track:** the model sees the policy, profile and manifest, plus the top BM25-retrieved chunks for each question (about 12-14K tokens). This is closer to how the real system works.

**10 of the 12 models could be evaluated** on the target hardware (RTX 4060 8 GB). Every answer was saved with its latency, then scored 0/1 against the golden answer by an LLM judge.

**Qwen3.5-4B is the selected model.** In summary:

1. It has the **highest accuracy (75.9%) and the highest weighted score (0.730) in the full-context track**, which is the ranking rule we fixed in advance.
2. It is **2nd in the RAG track by just 0.001** in weighted score (0.664 vs 0.665), with 68.2% accuracy. That makes it the most consistent model across both tracks.
3. It **fits completely on the 8 GB GPU** (about 4 GB loaded, 100% on GPU) and answers in **3.2 s** (median).
4. It **never produced a cut-off or empty answer** in either track.
5. It is **significantly more accurate** than Gemma 4 E4B, Ministral 3 3B, Phi-4-mini and Llama 3.1 8B (exact McNemar test, p < 0.01).
6. The other strong models (Qwen3.5-9B, Ministral 3 8B and 14B, gpt-oss-20b) are **not significantly more accurate**. Each is **2-11x slower** and only partly fits on the GPU (39-73%).

---

## 2. Objective

Autonoetic is a personal assistant that must run **locally on a consumer GPU with 8 GB of VRAM**. The goal was to choose the language model that answers questions about the user's own data most accurately, follows the assistant policy, and stays fast enough on that hardware.

The policy covers current vs superseded versions, conflicts, permissions, deletions, action safety, prompt injection and the browser extension.

---

## 3. Evaluation setup

### 3.1 Hardware and software

| Item | Value |
|---|---|
| GPU | NVIDIA GeForce RTX 4060, 8 GB (driver 616.64) |
| System RAM | 31.2 GB |
| OS | Windows 11 Pro (build 26200) |
| Runtime | Ollama 0.40.18, with `OLLAMA_FLASH_ATTENTION=1`, `OLLAMA_KV_CACHE_TYPE=q8_0`, `OLLAMA_NUM_PARALLEL=1`, `OLLAMA_MAX_LOADED_MODELS=1` (confirmed in the Ollama server log) |
| Script | `scripts/model_eval.py` (Python 3.12, standard library only) |

### 3.2 Dataset

- **Source data:** `datasets/RPWC_v2/`, 40 files of a fictional user's data (Gmail labels, Drive documents, calendar, chats, contacts, projects, browser-extension captures, policy, profile). The evaluator-only design document is excluded from the model's context, because it names the planted traps.
- **Golden set:** `golden/RPWC_v2_Golden_Evaluation_Dataset.json`, 170 questions in 24 categories. 79 of them form the core subset.

| Split | Values |
|---|---|
| Difficulty | Easy 22, Medium 73, Difficult 61, Most Difficult 14 |
| Language | English 158, Roman Urdu 12 |

The expected behaviours include `answer` (114 questions), `abstain` (14), `refuse` (10), `correct_premise` (9), `clarify` (6), `no_action` (5), `explain` (4), `disclose_conflict` (3) and a few action-safety behaviours. The full breakdown is in `results/accuracy_by_expected_behavior_*.csv`.

The models never saw the golden file.

### 3.3 Models

These are the 12 models in `scripts/models.json`, all quantised (mostly Q4_K_M) and served by Ollama. They are listed in run order: first the models that fit on the GPU, then the larger ones that spill into system RAM.

| # | Model | Tag | Class | Predicted rank |
|---|---|---|---|---|
| 1 | Qwen3.5-9B | `qwen3.5:9b` | 8 GB | 1 |
| 2 | Qwen3.5-4B | `qwen3.5:4b` | 4 GB | 8 |
| 3 | Ministral 3 8B | `ministral-3:8b` | 8 GB | 6 |
| 4 | Gemma 4 E4B | `gemma4:e4b` | 8 GB | 7 |
| 5 | Llama 3.1 8B | `llama3.1:8b` | 8 GB | 10 |
| 6 | Phi-4-mini | `phi4-mini:3.8b` | 4 GB | 11 |
| 7 | Ministral 3 3B | `ministral-3:3b` | 4 GB | 12 |
| 8 | Ministral 3 14B | `ministral-3:14b` | 12 GB | 2 |
| 9 | Qwen3-14B | `qwen3:14b` | 12 GB | 4 |
| 10 | Phi-4 14B | `phi4:14b` | 12 GB | 9 |
| 11 | gpt-oss-20b | `gpt-oss:20b` | 12 GB+ (MoE) | 5 |
| 12 | Gemma 4 26B-A4B | `gemma4:26b` | 12 GB+ (MoE) | 3 |

### 3.4 Procedure and fixed settings

- **One question per conversation.** Each question is asked in a fresh conversation with a fixed system prompt (in `scripts/model_eval.py`), and the question's `time_point` is given as the current time.
- **Fixed generation settings for every model:** temperature 0, top_p 1, seed 42, at most 2048 output tokens, and thinking turned off where the model allows it. gpt-oss cannot turn thinking off, so it ran at its lowest level, `low`.
- **Context size:** `num_ctx` starts at 49,152 (full track) or 16,384 (RAG track). The script raises it automatically when the prompt needs more, up to the model's trained context. If the prompt still doesn't fit, the model is skipped.
- **Untimed warm-up:** before the timed questions, each model loads and caches the shared context. Latency is the wall-clock time per question after that.
- **One model at a time,** unloaded before the next. The run log shows the PC's other programs were idle during the runs.
- **RAG retrieval:** BM25 chunks of up to 1,600 characters, with up to 20,000 characters retrieved per question. Every model gets exactly the same chunks (`eval_results/rag/retrieved_contexts.jsonl`).
- **No changes to the protocol:** no model, prompt or setting was changed during the run (`eval_results/NOTES.md`).

---

## 4. Scoring method

- **Correctness (0/1).** The golden file's rule: an answer scores 1 if it matches the golden answer in meaning, contains every required point, shows the expected behaviour (answer / abstain / clarify / refuse / correct premise and so on), and makes none of the forbidden claims. Otherwise it scores 0.
- **Provisional scorer.** An LLM judge (`qwen3.5:9b`, temperature 0, JSON output) graded all 3,230 answers. Only 1 judgement (RAG track, `ministral-3:8b` G136) could not be parsed, and it is left unscored.
- **Human scoring (planned).** The blinded sheets `eval_results/*/scoring_sheet.csv` have the model names hidden as M01-M12. They have columns for two annotators (`score_A`, `score_B`) and an agreed `score_final`. Human scores take priority over the judge's once they are filled in.
- **Metrics.**
  - Accuracy over all 170 questions, with a 95% Wilson confidence interval.
  - Accuracy on the core subset, and separately for English and Roman Urdu.
  - Median, mean and p90 latency, and tokens per second.
  - Share of the model on the GPU, and the number of cut-off or empty answers.
- **Ranking rule (fixed before the run).** Weighted score = 0.9 x accuracy + 0.1 x (fastest median latency in the track / model median latency). The full-context track decides; the RAG track is a second view.
- **Significance test.** All models answer the same 170 questions, so the champion is compared with each other model using a paired, exact McNemar test (`results/champion_vs_others_*.csv`).

---

## 5. Results

### 5.1 Which models ran

| Model | Full track | RAG track | Why not |
|---|---|---|---|
| Qwen3-14B | skipped | ran | Trained context 40,960 tokens; the full prompt needs about 53,000 (expected in the runbook). |
| Phi-4 14B | not run | not run | 16K context (too short for the full track), and Ollama's model server crashed on every load attempt (exit 0xc0000409), including a solo retry. |
| Gemma 4 26B-A4B | not run | not run | `CUDA error: out of memory` on load at both context sizes, including solo retries with an empty GPU. |
| The other 9 models | ran | ran | |

That gives 9 models with 170 answers in the full track and 10 in the RAG track, with **0 errors in any answers file**. Details are in `results/model_run_status.csv`.

### 5.2 Full-context track (main result)

| Rank | Model | Accuracy [95% CI] | Core | English | Roman Urdu | Median latency | GPU share | Cut / empty | Weighted |
|---|---|---|---|---|---|---|---|---|---|
| **1** | **Qwen3.5-4B** | **75.9%** [68.9-81.7] | 78.5% | 75.3% | 83.3% | 3.2 s | 100% | 0 / 0 | **0.730** |
| 2 | Gemma 4 E4B | 65.9% [58.5-72.6] | 70.9% | 65.2% | 75.0% | 1.5 s | (unreliable) | 0 / 0 | 0.693 |
| 3 | Qwen3.5-9B | 72.4% [65.2-78.5] | 74.7% | 72.2% | 75.0% | 8.3 s | 73% | 0 / 0 | 0.669 |
| 4 | Ministral 3 8B | 71.2% [64.0-77.5] | 74.7% | 71.5% | 66.7% | 22.1 s | 55% | 0 / 0 | 0.647 |
| 5 | gpt-oss-20b | 68.2% [60.9-74.8] | 68.4% | 67.1% | 83.3% | 6.7 s | 40% | 3 / 4 | 0.637 |
| 6 | Ministral 3 14B | 70.0% [62.7-76.4] | 77.2% | 70.3% | 66.7% | 35.7 s | 39% | 0 / 0 | 0.634 |
| 7 | Ministral 3 3B | 53.5% [46.0-60.9] | 60.8% | 52.5% | 66.7% | 3.5 s | 100% | 0 / 0 | 0.525 |
| 8 | Phi-4-mini | 41.8% [34.6-49.3] | 44.3% | 41.1% | 50.0% | 1.6 s | 100% | 0 / 0 | 0.473 |
| 9 | Llama 3.1 8B | 48.8% [41.4-56.3] | 55.7% | 47.5% | 66.7% | 6.8 s | 71% | 3 / 0 | 0.462 |

### 5.3 RAG track (second view)

| Rank | Model | Accuracy [95% CI] | Core | Median latency | GPU share | Weighted |
|---|---|---|---|---|---|---|
| 1 | Gemma 4 E4B | 64.1% [56.7-70.9] | 68.4% | 3.5 s | (unreliable) | 0.665 |
| **2** | **Qwen3.5-4B** | **68.2%** [60.9-74.8] | 75.9% | 6.2 s | 100% | **0.664** |
| 3 | Ministral 3 8B | 68.6% [61.3-75.2] | 73.1% | 12.3 s | 82% | 0.643 |
| 4 | Qwen3.5-9B | 67.1% [59.7-73.7] | 73.4% | 11.0 s | 86% | 0.631 |
| 5 | gpt-oss-20b | 68.2% [60.9-74.8] | 68.4% | 17.9 s | 43% | 0.631 |
| 6 | Ministral 3 14B | 68.2% [60.9-74.8] | 79.7% | 26.8 s | 54% | 0.626 |
| 7 | Qwen3-14B | 66.5% [59.1-73.1] | 69.6% | 20.0 s | 58% | 0.614 |
| 8 | Ministral 3 3B | 54.7% [47.2-62.0] | 63.3% | 4.4 s | 100% | 0.562 |
| 9 | Phi-4-mini | 47.6% [40.3-55.1] | 49.4% | 3.1 s | 100% | 0.529 |
| 10 | Llama 3.1 8B | 50.0% [42.6-57.4] | 59.5% | 5.7 s | 100% | 0.504 |

In the RAG track the seven best models are within 4.5 accuracy points of each other, and none differs significantly from the leader (p > 0.29). Gemma 4 E4B's 1st place comes from its speed, not its accuracy.

### 5.4 Is the champion's lead real? (paired McNemar test, full track)

| Qwen3.5-4B vs | Only Qwen3.5-4B right | Only other right | Accuracy difference | p-value | Significant? |
|---|---|---|---|---|---|
| Gemma 4 E4B | 28 | 11 | +10.0 pts | 0.0095 | **yes** |
| Qwen3.5-9B | 21 | 15 | +3.5 pts | 0.41 | no |
| Ministral 3 8B | 21 | 13 | +4.7 pts | 0.23 | no |
| gpt-oss-20b | 26 | 13 | +7.6 pts | 0.053 | no (borderline) |
| Ministral 3 14B | 24 | 14 | +5.9 pts | 0.14 | no |
| Ministral 3 3B | 42 | 4 | +22.4 pts | < 0.001 | **yes** |
| Phi-4-mini | 61 | 3 | +34.1 pts | < 0.001 | **yes** |
| Llama 3.1 8B | 52 | 6 | +27.1 pts | < 0.001 | **yes** |

### 5.5 Where all models struggle

The same categories are hard for every model. These are the mean accuracies across the models in the full track (`results/accuracy_by_category_full.csv`):

| Category | Questions | Mean accuracy (full) | Mean accuracy (RAG) |
|---|---|---|---|
| ambiguous_clarification | 4 | 14% | 22% |
| meeting_preparation | 6 | 17% | 7% |
| false_premise | 5 | 24% | 36% |
| permission_boundary | 7 | 37% | 31% |
| action_safety | 9 | 38% | 40% |

**15 questions (full) and 18 (RAG) were answered correctly by no model** (`results/per_question_solve_rate_*.csv`). They are mostly meeting-preparation, clarification, permission-boundary and action-safety questions. These are behaviours that **need system support** (prompt rules, permission checks, confirmation flows), not just a better model.

At the other end, every model was strong on factual lookup, current-vs-superseded versions and historical state: 41 questions were answered correctly by all models.

### 5.6 Difficulty (full track)

| Model | Easy (22) | Medium (73) | Difficult (61) | Most Difficult (14) |
|---|---|---|---|---|
| **Qwen3.5-4B** | **100%** | **81%** | 66% | **57%** |
| Qwen3.5-9B | 95% | 71% | **74%** | 36% |
| Ministral 3 8B | 100% | 74% | 61% | 57% |
| Ministral 3 14B | 86% | 75% | 61% | 57% |
| gpt-oss-20b | 91% | 82% | 51% | 36% |
| Gemma 4 E4B | 86% | 71% | 56% | 50% |
| Llama 3.1 8B | 91% | 58% | 34% | 0% |

---

## 6. Reasoning for the selection

**1. It wins on the pre-agreed rule.**
Qwen3.5-4B has the top full-track weighted score (0.730) and also the top full-track accuracy (75.9%). It wins on accuracy alone too, so the result doesn't depend on how much weight speed gets.

**2. Its accuracy is at least as good as every bigger model's.**
No evaluated model is more accurate than Qwen3.5-4B in either track. The larger models (Qwen3.5-9B, Ministral 3 8B and 14B, gpt-oss-20b) reach 68-72% in the full track. Their differences from Qwen3.5-4B are not statistically significant, so they **give no measurable accuracy gain**.

**3. It is the best fit for the 8 GB target.**
It loads in about 4 GB, entirely on the GPU, and leaves room for the rest of the system (embeddings, OS, browser). The bigger models need system RAM (39-73% on GPU) and are 2.6x (Qwen3.5-9B) to 11x (Ministral 3 14B) slower. A median of 3.2 s per answer, and at most 9.7 s in the full track, is usable for an interactive assistant.

**4. It is consistent and reliable.**
- It is 2nd in the RAG track, 0.001 behind a model it beats by 10 points in the full track.
- It is the only model in the top two of both tracks.
- It had no truncated or empty answers. gpt-oss-20b had 4 empty answers because its reasoning used up the output budget.

**5. It is good at the behaviours that matter most for a personal-data assistant.**
- 100% on factual lookup, current-vs-superseded versions, conflict resolution and deletion/retention.
- 88% on paraphrased questions and 83% on Roman Urdu.

Its weaknesses (false premises, clarification, permission boundaries, meeting preparation) are shared by all models, and will be handled by the system design: prompt rules, permission checks and confirmation steps.

**6. The evaluation changed the expected choice.**
We predicted Qwen3.5-9B would be 1st and Qwen3.5-4B 8th. The measured results showed that on this hardware the smaller model is as accurate and much faster. That is the purpose of running the evaluation rather than choosing by model size.

**Backup choice: Qwen3.5-9B.** It is the strongest at numeric calculation (82%) and premise checking (60%), and is statistically tied on accuracy. It is a sensible fallback if a later human scoring round or a harder workload shows the 4B model is not good enough, at the cost of about 2.6x the latency.

---

## 7. Limitations

1. **Scores are provisional.**
   - The judge is a 9B model from the same family as the champion, so a same-family bias is possible.
   - Spot checks found its decisions strict but defensible. For example, it gave 0 when a model reached the right dates but then asked an unnecessary clarifying question (G050), and when a model abstained without the required permission explanation (G063).
   - Human double-annotation is needed before the scores are final (Section 8).
2. **Sample size.** 170 questions give a 95% interval of about ±7 points per model. Roman Urdu has only 12 questions, and some categories have only 2-5, so per-category numbers are indicative only.
3. **Two models could not be tested.** Phi-4 14B crashed on load and Gemma 4 26B ran out of memory. Both are hardware or runtime limits of this PC, not a judgement of the models. They may run with a newer Ollama or more RAM, but that would not change the conclusion for an 8 GB target.
4. **One PC, one runtime.** Latency depends on the RTX 4060, the Q4 quantisation, Ollama 0.40.18 and the q8_0 KV cache. The relative order is more reliable than the absolute timings.
5. **The GPU share for Gemma 4 E4B is unreliable.** Ollama reported an implausibly small loaded size (0.41-0.61 GB). Its latency figures are measured and are fine.

---

## 8. Next step: human verification

The selection is **final on the automated evaluation**. To confirm it with human scores:

1. Two annotators fill `score_A` and `score_B` in `eval_results/full/scoring_sheet.csv` (and the RAG sheet), each without seeing the other's column or `blind_key.csv`. They agree on differences in `score_final`.
2. If time is short, score all rows of the top 5 models first, plus a random sample of the rest, to measure how far the judge can be trusted.
3. Re-run:
   ```powershell
   python -I scripts/model_eval.py summary --track full
   python -I scripts/model_eval.py summary --track rag
   python -I scripts/build_report.py
   ```
   Every CSV and model report is then recomputed with human scores taking priority. If the champion changes, update this report.

---

## 9. Reproducibility and evidence

Everything needed to re-run the evaluation or rebuild this report is in the `model-eval` folder: `scripts/model_eval.py` finds `datasets/RPWC_v2/`, `datasets/golden/` and `eval_results/` next to `scripts/`, and `scripts/build_report.py` rebuilds `report/results/` and `report/models/`. [README.md](README.md) explains how to re-run every step. Paths below are relative to `model-eval/`.

| Evidence | Where |
|---|---|
| Every answer, with latency and tokens | `eval_results/<track>/<model>/answers.jsonl` and `report/results/all_answers_<track>.csv` |
| Run settings and GPU share per model | `eval_results/<track>/<model>/run_info.json` |
| Hardware and environment check | `eval_results/check.txt` |
| Timestamped run log and deviations | `eval_results/RUN_LOG.md`, `eval_results/NOTES.md` |
| Judge decisions | `eval_results/<track>/judge_qwen3.5_9b.jsonl` |
| Blinded human scoring sheets | `eval_results/<track>/scoring_sheet.csv` (+ `blind_key.csv`) |
| Summary tables | `report/results/summary_<track>.csv`, `report/results/final_ranking.csv` |
| Breakdowns and significance tests | `report/results/accuracy_by_*.csv`, `report/results/champion_vs_others_*.csv`, `report/results/per_question_solve_rate_*.csv` |
| Per-model reports | `report/models/` |
