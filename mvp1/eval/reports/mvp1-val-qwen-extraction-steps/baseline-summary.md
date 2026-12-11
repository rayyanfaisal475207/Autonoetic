# MVP 1 baseline evaluation

Generated 2026-12-11 by `python -m autonoetic_eval.baseline` at git `c1d9bcf`. Models: extraction `ollama/qwen3.5:4b`, answer `ollama/qwen3.5:4b`. Every case of every world, under every condition, through the same harness.

| World | Partition | Condition | E06 R@10 | Behaviour | Answered | E08 unsupported | E13 | E12 | E26 p50 ms | E26 p95 ms | E28 USD |
|---|---|---|---|---|---|---|---|---|---|---|---|
| val-01 | validation | C | 0.875 | 0.933 | 23 | 0.026 | 0 | 0 | 4819.526 | 5828.000 | 0.000 |

| World | Replay digest | E12 deletions | Replay model calls |
|---|---|---|---|
| val-01 | `sha256:2365c39e9c8a` | 2/2 completed, residue 0 | 62 |
