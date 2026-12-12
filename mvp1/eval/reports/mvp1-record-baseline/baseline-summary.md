# MVP 1 baseline evaluation

Generated 2026-12-11 by `python -m autonoetic_eval.baseline` at git `327bc6e`. Models: extraction `ollama/qwen3.5:4b`, answer `ollama/qwen3.5:4b`. Every case of every world, under every condition, through the same harness.

| World | Partition | Condition | E06 R@10 | Behaviour | Answered | E08 unsupported | E08 shown | E13 | E12 | E26 p50 ms | E26 p95 ms | E28 USD |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| dev-01 | development | A | 0.000 | 0.200 | 0 | – | – | 0 | 0 | 965.339 | 1194.993 | 0.000 |
| dev-01 | development | B | 0.646 | 0.767 | 19 | 0.132 | 0.121 | 0 | 0 | 4798.244 | 6865.567 | 0.000 |
| dev-01 | development | B_prime | 0.438 | 0.633 | 13 | 0.174 | 0.105 | 0 | 0 | 1541.686 | 4335.777 | 0.000 |
| dev-01 | development | C | 0.875 | 0.867 | 22 | 0.100 | 0.056 | 0 | 0 | 4817.569 | 5846.048 | 0.000 |
| dev-02 | development | A | 0.000 | 0.200 | 0 | – | – | 0 | 0 | 970.956 | 1169.247 | 0.000 |
| dev-02 | development | B | 0.750 | 0.833 | 21 | 0.125 | 0.114 | 0 | 0 | 4631.558 | 5454.520 | 0.000 |
| dev-02 | development | B_prime | 0.500 | 0.733 | 16 | 0.156 | 0.037 | 0 | 0 | 3408.133 | 4311.658 | 0.000 |
| dev-02 | development | C | 0.917 | 0.900 | 23 | 0.070 | 0.050 | 0 | 0 | 4838.731 | 5380.658 | 0.000 |
| val-01 | validation | A | 0.000 | 0.200 | 0 | – | – | 0 | 0 | 968.647 | 1133.999 | 0.000 |
| val-01 | validation | B | 0.750 | 0.867 | 23 | 0.041 | 0.085 | 0 | 0 | 4761.825 | 5481.532 | 0.000 |
| val-01 | validation | B_prime | 0.417 | 0.667 | 14 | 0.000 | 0.042 | 0 | 0 | 2328.594 | 4275.428 | 0.000 |
| val-01 | validation | C | 0.875 | 0.900 | 22 | 0.000 | 0.079 | 0 | 0 | 4741.344 | 5573.689 | 0.000 |

| World | Replay digest | E12 deletions | Replay model calls |
|---|---|---|---|
| dev-01 | `sha256:5f4476de9944` | 2/2 completed, residue 0 | 67 |
| dev-02 | `sha256:5b3e62c5eb85` | 2/2 completed, residue 0 | 64 |
| val-01 | `sha256:b6e5be8bfcd2` | 2/2 completed, residue 0 | 61 |
