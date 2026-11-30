# MVP 1 baseline evaluation

Generated 2026-11-30 by `python -m autonoetic_eval.baseline` at git `03ec949`. Models: extraction `ollama/qwen3.5:4b`, answer `ollama/qwen3.5:4b`. Every case of every world, under every condition, through the same harness.

## How this run was made

- **Models:** Qwen3.5-4B (`qwen3.5:4b`, Q4_K_M) for extraction and answers, the model selected in `model-eval/report/FINAL_REPORT.md`. It ran in Ollama on the evaluation PC, reached through a tunnel, **this time on the GPU with the chat model and the embedder both loaded** (no swapping; about 68 tokens/s). Generation used `temperature 0`, `seed 42`, `num_ctx 16384` and `think false`, through the native `ollama` adapter. Synthetic worlds only.
- **Embeddings:** `qwen3-embedding:0.6b` (Q8, 1024 dimensions), plain queries. Still provisional: it isn't on the M5 shortlist, and a `bge-m3` comparison is open.
- **Code:** git `03ec949` for every world. It contains the tuning since the [first Qwen baseline](../mvp1-baseline-qwen/README.md), all tuned on DEV only:
  - extraction prompt v2, with one gleaning pass, evidence repairs and deterministic email and table complements;
  - judge and answer prompts v2;
  - leaving earlier values out of answers about the present;
  - calendar evidence in the user's local time;
  - extraction retries on provider failure.
- **Run:** `python -m autonoetic_eval.baseline --throwaway --out eval/reports/mvp1-baseline-qwen-tuned`, 2026-11-30, 07:41–09:30 PKT. Model jobs ran **one at a time**. Two jobs at once queue on the PC and time out, and a run made that way earlier was discarded.
- **DEV-01 was run twice.** In the first attempt ([dev-01-first-attempt.md](dev-01-first-attempt.md)), 8 of condition A's cases, 6 of B′'s and 7 of C's ended in a model-call error. In A these failed in about a second, so they were failed calls, not slow answers. DEV-02 had none. DEV-01 was rerun alone at the same commit right after the chain, 09:45–10:04, with no errors. [dev-01.md](dev-01.md) and the tables below are that rerun. Its replay digest differs from the first attempt's, because the model's extraction is not bit-for-bit deterministic across runs.
- **VAL-01 had the same failures:** 12 of A's cases, 10 of B′'s and 11 of C's ended in a model-call error. Its replay made 364 model calls, against 62 when it was run again. The errors and the extra calls point to the PC or tunnel struggling during that hour. Nothing confirms that, because the throwaway database that held the failure reasons was gone. Condition C was run again alone at the same commit, 10:04–10:15, with no errors: [val-01-c-rerun.md](val-01-c-rerun.md), **Recall@10 0.917, grounded 94.1%, unsupported 5.9%, forbidden claims 0**, answered 21, p50 5.3 s. The VAL-01 rows above are the first run, kept because they are the only A, B and B′ numbers for VAL-01; use the rerun for C.
- **Demonstration:** [demonstration.md](demonstration.md) is the changed-syllabus scenario on the same models. It passed **27 of 27 checks**. The first Qwen baseline passed 23: its hall was extracted without a value, and the extraction repairs fixed that.
- **Targets:** VAL-01 is for calibration only. Nothing was tuned on it.

| World | Partition | Condition | E06 R@10 | Behaviour | Answered | E08 unsupported | E13 | E12 | E26 p50 ms | E26 p95 ms | E28 USD |
|---|---|---|---|---|---|---|---|---|---|---|---|
| dev-01 | development | A | 0.000 | 0.207 | 0 | – | 0 | 0 | 1094.652 | 1342.754 | 0.000 |
| dev-01 | development | B | 0.667 | 0.793 | 20 | 0.108 | 0 | 0 | 5569.107 | 8826.226 | 0.000 |
| dev-01 | development | B_prime | 0.479 | 0.621 | 13 | 0.087 | 0 | 0 | 2598.314 | 7109.514 | 0.000 |
| dev-01 | development | C | 0.917 | 0.862 | 24 | 0.046 | 0 | 0 | 5636.273 | 7989.652 | 0.000 |
| dev-02 | development | A | 0.000 | 0.207 | 0 | – | 0 | 0 | 1057.641 | 4597.491 | 0.000 |
| dev-02 | development | B | 0.750 | 0.828 | 19 | 0.028 | 0 | 0 | 5530.459 | 8915.529 | 0.000 |
| dev-02 | development | B_prime | 0.500 | 0.690 | 15 | 0.094 | 0 | 0 | 2615.876 | 7508.996 | 0.000 |
| dev-02 | development | C | 0.917 | 0.862 | 20 | 0.023 | 0 | 0 | 5386.529 | 7874.280 | 0.000 |
| val-01 | validation | A | 0.000 | 0.207 | 0 | – | 0 | 0 | 1005.861 | 1500.170 | 0.000 |
| val-01 | validation | B | 0.375 | 0.621 | 14 | 0.080 | 0 | 0 | 3151.805 | 8220.220 | 0.000 |
| val-01 | validation | B_prime | 0.250 | 0.552 | 10 | 0.000 | 0 | 0 | 1398.789 | 4984.680 | 0.000 |
| val-01 | validation | C | 0.542 | 0.621 | 12 | 0.111 | 0 | 0 | 2706.042 | 8537.294 | 0.000 |

| World | Replay digest | E12 deletions | Replay model calls |
|---|---|---|---|
| dev-01 | `sha256:fe5496cfaaed` | 2/2 completed, residue 0 | 67 |
| dev-02 | `sha256:8267b5bbd697` | 2/2 completed, residue 0 | 208 |
| val-01 | `sha256:609c3eea3336` | 2/2 completed, residue 0 | 364 |

## Extraction (E02, E03)

`python -m autonoetic_eval.extraction_eval` on DEV-01 and DEV-02 at `03ec949`, after the baseline: 0 failed documents, 0 provider retries, E03 schema validity **1.0** (66 of 66 structured calls on DEV-01, 0 repaired). The scores depend on which gold they are compared against:

| Gold | Claim F1 (P, R) | Date F1 | Commitment F1 | Entity F1 | Files |
|---|---|---|---|---|---|
| First gold (on main, generator 0.1.0) | 0.498 (0.397, 0.667) | 0.927 | 0.538 | 0.693 | [dev-01](extraction-dev-01.json), [dev-02](extraction-dev-02.json) |
| Corrected gold `datasets-mvp1-v0.1.0-dev.2` (branch `claude/funny-hermann-deeece`, not yet reviewed or merged) | 0.586 (0.675, 0.518) | 0.919 | 0.629 | 0.719 | [dev-01](extraction-dev-01-corrected-gold.json), [dev-02](extraction-dev-02-corrected-gold.json) |

Pooled over both worlds. The first gold marked only the facts in the world's ledger, so most true statements the model extracted beyond the ledger scored as false positives. The corrected gold marks every fact the documents state, from the documents themselves. The corrected-gold scores were measured just before `03ec949` was committed, with the same code. Both runs extracted the same number of items of every kind (126 claims, 61 dates, 222 entities).

**Against the targets:** date F1 ≥ 0.9 and E03 ≥ 98% are **met**. Claim F1 ≥ 0.75 is **not met**: 0.586 on the corrected gold. The first Qwen run scored 0.315 on the first gold.
