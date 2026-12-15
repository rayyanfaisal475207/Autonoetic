# MVP 1 baseline evaluation

Generated 2026-12-12 by `python -m autonoetic_eval.baseline` at git `49ee5eb`. Models: extraction `ollama/qwen3.5:4b`, answer `ollama/qwen3.5:4b`. Every case of every world, under every condition, through the same harness.

| World | Partition | Condition | E06 R@10 | Behaviour | Answered | E08 unsupported | E08 shown | E13 | E12 | E26 p50 ms | E26 p95 ms | E28 USD |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| dev-01 | development | C | 0.875 | 0.867 | 22 | 0.079 | 0.057 | 0 | 0 | 4881.784 | 5974.654 | 0.000 |
| dev-02 | development | C | 0.917 | 0.867 | 22 | 0.089 | 0.024 | 0 | 0 | 4719.806 | 5959.045 | 0.000 |

| World | Replay digest | E12 deletions | Replay model calls |
|---|---|---|---|
| dev-01 | `sha256:b00a8facf037` | 2/2 completed, residue 0 | 67 |
| dev-02 | `sha256:20211c7732a8` | 2/2 completed, residue 0 | 64 |
