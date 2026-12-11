# Embedder comparison on DEV: `qwen3-embedding:0.6b` and `bge-m3` (`dev.3`)

> **Withdrawn (2026-12-10): this run had no calendar evidence.** It was run with the laptop's `.env`, whose `AUTONOETIC_CONNECTIONS_RETURN_URL` made the harness's OAuth callback redirect, so the replay's calendar connection failed (404) and every world ran without its calendar (no `calendar_event` was retrieved). Fixed in `36699d6`. Its numbers and conclusions are **not valid**; use [the rerun](../mvp1-embedder-bge-m3-dev3-v2/README.md). The files are kept as a record of what happened.

`python -m autonoetic_eval.baseline --throwaway dev-01 dev-02 --cases` with `AUTONOETIC_EMBED_MODEL_VERSION=bge-m3` and nothing else changed, 2026-12-10, 20:26–22:03 PKT, git `ddb62fd`. Compared with the [full baseline](../mvp1-baseline-qwen-dev3/README.md) on the same DEV worlds, which used `qwen3-embedding:0.6b`. Handover §3.3; M10; MC8 deviation "Embedder not confirmed". DEV only (no VAL-01).

## How this run was made

- **Embedders:** `bge-m3` (`bge-m3:latest`, `ollama list` ID `790764642607`, 1024 dimensions) here; `qwen3-embedding:0.6b` (`ac6da0dfba84`, 1024 dimensions) in the full baseline. Plain queries in both. `--throwaway` builds a fresh index each time, so nothing was re-embedded in place.
- **Everything else as in the full baseline:** Qwen3.5-4B (`d8b0f5e9760c`) for extraction, answers and judges, temperature 0, seed 42, `num_ctx` 16384, thinking off; dataset `datasets-mvp1-v0.1.0-dev.3`; backend of local `main` (`6be4cb0`).
- **Hardware:** the project advisor's PC (RTX 2070, 8 GB), through an ngrok tunnel and the laptop's retrying relay; **no request was re-sent** during this run. Before the run `qwen3-embedding:0.6b` was unloaded so that `bge-m3` and the chat model held Ollama's two slots (no swapping); both were loaded at the end. Times are not compared.

## E06 by embedder

Per-case means over the cases with gold evidence (24 per world). Condition B is plain semantic retrieval over chunks, so it isolates the embedder; condition C also uses facts, events and keywords, and its memory comes from the replay's extraction, which is not bit-for-bit deterministic across runs.

| Condition | Embedder | Cases | n | Recall@10 | MRR | nDCG@10 |
|---|---|---|---|---|---|---|
| B | `qwen3-embedding:0.6b` | all | 48 | 0.698 | 0.491 | 0.534 |
| B | `qwen3-embedding:0.6b` | en | 43 | 0.663 | 0.443 | 0.489 |
| B | `qwen3-embedding:0.6b` | ur-Latn | 5 | 1.000 | 0.900 | 0.926 |
| B | `qwen3-embedding:0.6b` | dev-01 | 24 | 0.646 | 0.449 | 0.478 |
| B | `qwen3-embedding:0.6b` | dev-02 | 24 | 0.750 | 0.533 | 0.591 |
| B | `bge-m3` | all | 48 | 0.708 | 0.548 | 0.576 |
| B | `bge-m3` | en | 43 | 0.674 | 0.496 | 0.527 |
| B | `bge-m3` | ur-Latn | 5 | 1.000 | 1.000 | 1.000 |
| B | `bge-m3` | dev-01 | 24 | 0.708 | 0.500 | 0.531 |
| B | `bge-m3` | dev-02 | 24 | 0.708 | 0.597 | 0.622 |
| C | `qwen3-embedding:0.6b` | all | 48 | 0.802 | 0.615 | 0.730 |
| C | `qwen3-embedding:0.6b` | en | 43 | 0.779 | 0.582 | 0.693 |
| C | `qwen3-embedding:0.6b` | ur-Latn | 5 | 1.000 | 0.900 | 1.047 |
| C | `qwen3-embedding:0.6b` | dev-01 | 24 | 0.812 | 0.600 | 0.738 |
| C | `qwen3-embedding:0.6b` | dev-02 | 24 | 0.792 | 0.631 | 0.722 |
| C | `bge-m3` | all | 48 | 0.802 | 0.639 | 0.740 |
| C | `bge-m3` | en | 43 | 0.779 | 0.598 | 0.688 |
| C | `bge-m3` | ur-Latn | 5 | 1.000 | 1.000 | 1.185 |
| C | `bge-m3` | dev-01 | 24 | 0.812 | 0.649 | 0.757 |
| C | `bge-m3` | dev-02 | 24 | 0.792 | 0.630 | 0.723 |

**nDCG@10 above 1 is a scorer bug**, not a result: `retrieval_scores` in `eval/autonoetic_eval/harness/scoring.py` gives a gain to every retrieved item that matches any gold item (two chunks of one gold document both count), while the ideal assumes one hit per gold item. nDCG@10 is therefore inflated wherever several retrieved items match the same gold item, in this and earlier reports. Recall@10 and MRR are not affected. Not fixed in this session.

## Decision

**Keep `qwen3-embedding:0.6b`** (recommendation; the team confirms it at sign-off). On DEV:

- **Condition C, the product:** Recall@10 is the same (0.802 for both); `bge-m3` is slightly higher on MRR (0.639 against 0.615) and nDCG@10 (0.740 against 0.730). Per world, Recall@10 is identical (DEV-01 0.812, DEV-02 0.792).
- **Condition B:** `bge-m3` is slightly better (Recall@10 0.708 against 0.698, MRR 0.548 against 0.491), better on DEV-01 and worse on DEV-02.
- **English (43 cases) and Roman Urdu (5 cases) apart:** English is the same on Recall@10 in both conditions; Roman Urdu has Recall@10 1.0 with both embedders, and 5 cases cannot separate them.
- The differences are a case or two out of 48, inside the run-to-run variation seen today, and switching would need the re-embed backfill (REQ-4.8-11, ADR 007; switch only after re-embedding, REQ-4.3-13). So `bge-m3` has not shown enough to justify a switch. A larger Roman Urdu set (MVP 2) is the place to compare again.
- The default embedder is unchanged (`.env.example`, the registry).

Answer quality with `bge-m3`, condition C (not an embedder measure, since the answers depend on the replay): Recall@10 0.812 / 0.792, behaviour 0.800 / 0.767, forbidden claims 0 / 1, E08 unsupported 0.233 / 0.220 (DEV-01 / DEV-02). E12 and E13 0.

## Generated summary


Generated 2026-12-10 by `python -m autonoetic_eval.baseline` at git `ddb62fd`. Models: extraction `ollama/qwen3.5:4b`, answer `ollama/qwen3.5:4b`. Every case of every world, under every condition, through the same harness.

| World | Partition | Condition | E06 R@10 | Behaviour | Answered | E08 unsupported | E13 | E12 | E26 p50 ms | E26 p95 ms | E28 USD |
|---|---|---|---|---|---|---|---|---|---|---|---|
| dev-01 | development | A | 0.000 | 0.200 | 0 | – | 0 | 0 | 962.749 | 1169.209 | 0.000 |
| dev-01 | development | B | 0.708 | 0.767 | 19 | 0.132 | 0 | 0 | 4589.865 | 6879.680 | 0.000 |
| dev-01 | development | B_prime | 0.438 | 0.567 | 11 | 0.191 | 0 | 0 | 1563.706 | 6455.938 | 0.000 |
| dev-01 | development | C | 0.812 | 0.800 | 20 | 0.233 | 0 | 0 | 4749.017 | 7331.859 | 0.000 |
| dev-02 | development | A | 0.000 | 0.200 | 0 | – | 0 | 0 | 964.699 | 1067.006 | 0.000 |
| dev-02 | development | B | 0.708 | 0.833 | 20 | 0.081 | 0 | 0 | 4373.323 | 7964.732 | 0.000 |
| dev-02 | development | B_prime | 0.500 | 0.700 | 15 | 0.061 | 0 | 0 | 1507.459 | 6669.695 | 0.000 |
| dev-02 | development | C | 0.792 | 0.767 | 17 | 0.220 | 0 | 0 | 4447.165 | 7985.615 | 0.000 |

| World | Replay digest | E12 deletions | Replay model calls |
|---|---|---|---|
| dev-01 | `sha256:1f2dfcef6eee` | 2/2 completed, residue 0 | 76 |
| dev-02 | `sha256:569f6fc53e2c` | 2/2 completed, residue 0 | 484 |

**nDCG@10 correction (2026-12-11):** the scorer is fixed; this withdrawn run's nDCG@10 is re-scored in the [nDCG re-score](../mvp1-ndcg-rescore/README.md).
