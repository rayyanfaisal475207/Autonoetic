# MVP 1 baseline evaluation

Generated 2026-12-11 by `python -m autonoetic_eval.baseline` at git `1e1c35b`. Models: extraction `ollama/qwen3.5:4b`, answer `ollama/qwen3.5:4b`. Every case of every world, under every condition, through the same harness.

| World | Partition | Condition | E06 R@10 | Behaviour | Answered | E08 unsupported | E13 | E12 | E26 p50 ms | E26 p95 ms | E28 USD |
|---|---|---|---|---|---|---|---|---|---|---|---|
| dev-01 | development | C | 0.875 | 0.833 | 21 | 0.054 | 0 | 0 | 4747.581 | 6033.311 | 0.000 |
| dev-02 | development | C | 0.917 | 0.867 | 22 | 0.024 | 0 | 0 | 4723.343 | 5546.321 | 0.000 |

| World | Replay digest | E12 deletions | Replay model calls |
|---|---|---|---|
| dev-01 | `sha256:d9aae8fd5d8e` | 2/2 completed, residue 0 | 66 |
| dev-02 | `sha256:47364b029b8e` | 2/2 completed, residue 0 | 63 |
