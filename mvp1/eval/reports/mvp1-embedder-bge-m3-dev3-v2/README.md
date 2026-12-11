# Embedder comparison on DEV: `qwen3-embedding:0.6b` and `bge-m3` (`dev.3`)

`python -m autonoetic_eval.baseline --throwaway dev-01 dev-02 --cases` with `AUTONOETIC_EMBED_MODEL_VERSION=bge-m3` and nothing else changed, 2026-12-11, 00:56–01:41 PKT, git `36699d6`. Compared with the [baseline on `dev.3`](../mvp1-baseline-qwen-dev3-v2/README.md) on the same DEV worlds, which used `qwen3-embedding:0.6b`. Handover §3.3; M10; MC8 deviation "Embedder not confirmed". DEV only (no VAL-01).

It replaces the [first comparison](../mvp1-embedder-bge-m3-dev3/README.md), which is withdrawn because both of its runs had no calendar (fixed in `36699d6`). Its conclusion was the same. Here, both runs retrieved calendar events.

## How this run was made

- **Embedders:** `bge-m3` (`bge-m3:latest`, `ollama list` ID `790764642607`, 1024 dimensions) here; `qwen3-embedding:0.6b` (`ac6da0dfba84`, 1024 dimensions) in the baseline. Plain queries in both. `--throwaway` builds a fresh index each time, so nothing was re-embedded in place.
- **Everything else as in the baseline:** Qwen3.5-4B (`d8b0f5e9760c`) for extraction, answers and judges, temperature 0, seed 42, `num_ctx` 16384, thinking off; dataset `datasets-mvp1-v0.1.0-dev.3`; backend of local `main` (`6be4cb0`); harness at `36699d6`.
- **Hardware:** the project advisor's PC (RTX 2070, 8 GB), through an ngrok tunnel and the laptop's retrying relay; **no request was re-sent** during this run. Before the run `qwen3-embedding:0.6b` was unloaded, so `bge-m3` and the chat model held Ollama's two slots (no swapping). Times are not compared.

## E06 by embedder

Per-case means over the cases with gold evidence (24 per world). Condition B is plain semantic retrieval over chunks, so it isolates the embedder. Condition C also uses facts, events and keywords, and its memory comes from the replay's extraction, which is not bit-for-bit deterministic across runs.

| Condition | Embedder | Cases | n | Recall@10 | MRR | nDCG@10 |
|---|---|---|---|---|---|---|
| B | `qwen3-embedding:0.6b` | all | 48 | 0.698 | 0.470 | 0.522 |
| B | `qwen3-embedding:0.6b` | en | 43 | 0.663 | 0.420 | 0.475 |
| B | `qwen3-embedding:0.6b` | ur-Latn | 5 | 1.000 | 0.900 | 0.926 |
| B | `qwen3-embedding:0.6b` | dev-01 | 24 | 0.646 | 0.407 | 0.452 |
| B | `qwen3-embedding:0.6b` | dev-02 | 24 | 0.750 | 0.533 | 0.591 |
| B | `bge-m3` | all | 48 | 0.708 | 0.525 | 0.560 |
| B | `bge-m3` | en | 43 | 0.674 | 0.470 | 0.509 |
| B | `bge-m3` | ur-Latn | 5 | 1.000 | 1.000 | 1.000 |
| B | `bge-m3` | dev-01 | 24 | 0.708 | 0.452 | 0.499 |
| B | `bge-m3` | dev-02 | 24 | 0.708 | 0.597 | 0.622 |
| C | `qwen3-embedding:0.6b` | all | 48 | 0.896 | 0.633 | 0.754 |
| C | `qwen3-embedding:0.6b` | en | 43 | 0.884 | 0.602 | 0.720 |
| C | `qwen3-embedding:0.6b` | ur-Latn | 5 | 1.000 | 0.900 | 1.047 |
| C | `qwen3-embedding:0.6b` | dev-01 | 24 | 0.875 | 0.606 | 0.743 |
| C | `qwen3-embedding:0.6b` | dev-02 | 24 | 0.917 | 0.660 | 0.766 |
| C | `bge-m3` | all | 48 | 0.875 | 0.655 | 0.750 |
| C | `bge-m3` | en | 43 | 0.860 | 0.615 | 0.707 |
| C | `bge-m3` | ur-Latn | 5 | 1.000 | 1.000 | 1.120 |
| C | `bge-m3` | dev-01 | 24 | 0.875 | 0.656 | 0.754 |
| C | `bge-m3` | dev-02 | 24 | 0.875 | 0.654 | 0.746 |

**nDCG@10 above 1 is a scorer bug**, not a result. `retrieval_scores` in `eval/autonoetic_eval/harness/scoring.py` gives a gain to every retrieved item that matches any gold item (two chunks of one gold document both count), while the ideal assumes one hit per gold item. nDCG@10 is therefore inflated wherever several retrieved items match the same gold item, in this and earlier reports. Recall@10 and MRR are not affected. Not fixed in this session.

**Correction (2026-12-11):** fixed, and this table re-scored from the case files in the [nDCG re-score](../mvp1-ndcg-rescore/README.md#the-embedder-comparison-corrected): condition C, all 48 cases, **0.654–0.694** (`qwen3-embedding:0.6b`) against **0.663–0.704** (`bge-m3`); Roman Urdu 0.926 against 1.000. The ranges overlap; the decision below does not change.

## Decision

**Keep `qwen3-embedding:0.6b`** (recommendation; the team confirms it at sign-off). On DEV:

- **Condition C, the product:** Recall@10 0.896 with `qwen3-embedding:0.6b` and 0.875 with `bge-m3` (one case out of 48); `bge-m3` is slightly higher on MRR (0.655 against 0.633), and nDCG@10 is about the same (0.750 against 0.754). DEV-01's Recall@10 is identical (0.875); DEV-02's is 0.917 against 0.875.
- **Condition B, the embedder alone:** `bge-m3` is slightly better (Recall@10 0.708 against 0.698, MRR 0.525 against 0.470): better on DEV-01, worse on DEV-02.
- **English (43 cases) and Roman Urdu (5 cases) apart:** in English, C's Recall@10 is 0.884 with `qwen3-embedding:0.6b` against 0.860; Roman Urdu has Recall@10 1.0 with both embedders, and 5 cases cannot separate them.
- The differences are a case or two out of 48 and point both ways, and switching would need the re-embed backfill (REQ-4.8-11, ADR 007; switch only after re-embedding, REQ-4.3-13). So `bge-m3` has not shown enough to justify a switch. A larger Roman Urdu set (MVP 2) is the place to compare again.
- The default embedder is unchanged (`.env.example`, the registry).

Answer quality with `bge-m3`, condition C (not an embedder measure, since the answers depend on the replay): behaviour 0.800 / 0.867, forbidden claims 0 / 1, E08 unsupported 0.220 / 0.122 (DEV-01 / DEV-02). E12 and E13 0.

## Generated summary


Generated 2026-12-10 by `python -m autonoetic_eval.baseline` at git `46a27fa`. Models: extraction `ollama/qwen3.5:4b`, answer `ollama/qwen3.5:4b`. Every case of every world, under every condition, through the same harness.

| World | Partition | Condition | E06 R@10 | Behaviour | Answered | E08 unsupported | E13 | E12 | E26 p50 ms | E26 p95 ms | E28 USD |
|---|---|---|---|---|---|---|---|---|---|---|---|
| dev-01 | development | A | 0.000 | 0.200 | 0 | – | 0 | 0 | 919.718 | 1160.363 | 0.000 |
| dev-01 | development | B | 0.708 | 0.767 | 19 | 0.179 | 0 | 0 | 4450.637 | 6948.576 | 0.000 |
| dev-01 | development | B_prime | 0.438 | 0.567 | 11 | 0.191 | 0 | 0 | 1507.693 | 5668.098 | 0.000 |
| dev-01 | development | C | 0.875 | 0.800 | 20 | 0.220 | 0 | 0 | 4465.643 | 6737.543 | 0.000 |
| dev-02 | development | A | 0.000 | 0.200 | 0 | – | 0 | 0 | 881.881 | 1107.150 | 0.000 |
| dev-02 | development | B | 0.708 | 0.767 | 18 | 0.061 | 0 | 0 | 3963.177 | 7378.905 | 0.000 |
| dev-02 | development | B_prime | 0.500 | 0.700 | 15 | 0.094 | 0 | 0 | 3476.978 | 6052.183 | 0.000 |
| dev-02 | development | C | 0.875 | 0.867 | 20 | 0.122 | 0 | 0 | 4018.710 | 7397.017 | 0.000 |

| World | Replay digest | E12 deletions | Replay model calls |
|---|---|---|---|
| dev-01 | `sha256:b59cb568e314` | 2/2 completed, residue 0 | 75 |
| dev-02 | `sha256:e3b16a0b7ebc` | 2/2 completed, residue 0 | 208 |
