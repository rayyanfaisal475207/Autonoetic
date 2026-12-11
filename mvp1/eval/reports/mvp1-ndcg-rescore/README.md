# E06 nDCG@10 re-scored after the scorer fix

2026-12-11, no model. `python -m autonoetic_eval.harness.rescore_ndcg <report folder> --json <file>` on every report that kept its case outputs (`--cases`), dataset `datasets-mvp1-v0.1.0-dev.3` (the worlds' case files give each case's gold count). Fixed in the same commit as this folder, on branch `mvp1/mc8-close-out` after `bf6f307`.

## The bug and the fix

`retrieval_scores` (`eval/autonoetic_eval/harness/scoring.py`) gave a gain to **every** retrieved item that overlapped any gold item, while the ideal DCG assumes one relevant item per gold item. When several chunks or facts overlap the same gold span, they all counted, and nDCG@10 went above 1 (up to 1.72 for a case).

The fix keeps the metric's definition (binary relevance, log2 discount, ideal = the gold items at the top ranks) and counts **each gold item once, at the rank of the first retrieved item that covers it**. nDCG@10 is now ≤ 1 by construction; Recall@10 and MRR are unchanged. A test covers it (`test_ndcg_counts_each_gold_item_once_and_stays_within_one`). From now on, each saved case also keeps `e06_gold_hits` (which gold items each top-10 item covers), so future reports re-score exactly.

## How the old reports were re-scored

The old case files keep, per case, Recall@10, MRR and the inflated nDCG@10 (full precision), but not which gold item each retrieved item matched. From them:

- the first hit's rank is 1/MRR, and the number of gold items covered is Recall@10 × gold count;
- the set of hit ranks is recovered exactly from the old DCG by subset sum (it succeeded for all 568 cases with a hit);
- when a case covers one gold item, or has one hit rank, the corrected value is **exact**; otherwise the new gains lie on some of the recovered hit ranks, and the table gives the **lowest–highest** possible value.

Reports without case files (the tuned and earlier baselines, `docs/evidence/f10.md`, `docs/evidence/mvp1-6.md`) cannot be re-scored; their nDCG@10 may be inflated and should be read as an upper bound. No target uses nDCG@10 in MVP 1.

## Corrected numbers

Condition C (the product), mean over the 24 cases with gold evidence per world. Full tables for every condition are in the `.md` files here; per-case values in the `.json` files.

| Report | World | Old | Corrected | Exact cases | Old cases above 1 |
|---|---|---|---|---|---|
| [baseline `dev.3` v2](../mvp1-baseline-qwen-dev3-v2/README.md) (of record) | DEV-01 | 0.743 | 0.629–0.664 | 21/24 | 4 |
| | DEV-02 | 0.766 | 0.680–0.725 | 21/24 | 1 |
| | VAL-01 | 0.859 | 0.672–0.701 | 22/24 | 10 |
| [embedder `bge-m3` v2](../mvp1-embedder-bge-m3-dev3-v2/README.md) | DEV-01 | 0.754 | 0.661–0.700 | 21/24 | 4 |
| | DEV-02 | 0.746 | 0.665–0.707 | 21/24 | 2 |
| [c022 check](../mvp1-c022-qwen-dev3/README.md) | DEV-01 | 0.737 | 0.615–0.644 | 22/24 | 5 |
| [baseline `dev.3`, withdrawn](../mvp1-baseline-qwen-dev3/README.md) | DEV-01 | 0.738 | 0.615–0.644 | 22/24 | 4 |
| | DEV-02 | 0.722 | 0.628–0.673 | 21/24 | 3 |
| | VAL-01 | 0.872 | 0.654–0.683 | 22/24 | 11 |
| [embedder `bge-m3`, withdrawn](../mvp1-embedder-bge-m3-dev3/README.md) | DEV-01 | 0.757 | 0.647–0.675 | 22/24 | 5 |
| | DEV-02 | 0.723 | 0.626–0.668 | 21/24 | 2 |

Conditions B and B′ moved little (B DEV-01 0.452 → 0.434–0.452; B′ DEV-01 unchanged), because plain chunk retrieval rarely returns two chunks of one gold span.

### The embedder comparison, corrected

DEV-01 and DEV-02 pooled (48 cases; English 43, Roman Urdu 5), as in the [embedder report](../mvp1-embedder-bge-m3-dev3-v2/README.md#e06-by-embedder):

| Condition | Cases | `qwen3-embedding:0.6b` old → corrected | `bge-m3` old → corrected |
|---|---|---|---|
| B | all | 0.522 → 0.493–0.522 | 0.560 → 0.530–0.560 |
| B | en | 0.475 → 0.442–0.475 | 0.509 → 0.475–0.509 |
| B | ur-Latn | 0.926 → 0.926 | 1.000 → 1.000 |
| C | all | 0.754 → 0.654–0.694 | 0.750 → 0.663–0.704 |
| C | en | 0.720 → 0.623–0.667 | 0.707 → 0.624–0.669 |
| C | ur-Latn | 1.047 → 0.926 | 1.120 → 1.000 |

The ranges overlap for every row; the embedder decision (keep `qwen3-embedding:0.6b`) does not depend on nDCG@10 and stands.
