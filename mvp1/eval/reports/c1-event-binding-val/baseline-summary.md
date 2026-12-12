# MVP 1 baseline evaluation

Generated 2026-12-12 by `python -m autonoetic_eval.baseline` at git `49ee5eb`. Models: extraction `ollama/qwen3.5:4b`, answer `ollama/qwen3.5:4b`. Every case of every world, under every condition, through the same harness.

| World | Partition | Condition | E06 R@10 | Behaviour | Answered | E08 unsupported | E08 shown | E13 | E12 | E26 p50 ms | E26 p95 ms | E28 USD |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| val-01 | validation | C | 0.875 | 0.900 | 22 | 0.053 | 0.028 | 0 | 0 | 4472.520 | 5419.408 | 0.000 |

| World | Replay digest | E12 deletions | Replay model calls |
|---|---|---|---|
| val-01 | `sha256:f97087cf3602` | 2/2 completed, residue 0 | 61 |
