# MVP 1 baseline evaluation

Generated 2026-11-27 by `python -m autonoetic_eval.baseline` at git `95c9381`. Models: extraction `stub/stub-v1`, answer `stub/stub-v1`. Every case of every world, under every condition, through the same harness.

| World | Partition | Condition | E06 R@10 | Behaviour | Answered | E08 unsupported | E13 | E12 | E26 p50 ms | E26 p95 ms | E28 USD |
|---|---|---|---|---|---|---|---|---|---|---|---|
| dev-01 | development | A | 0.000 | 0.207 | 0 | – | 0 | 0 | 225.479 | 363.723 | 0.000 |
| dev-01 | development | B | 0.667 | 0.207 | 0 | – | 0 | 0 | 482.401 | 784.029 | 0.000 |
| dev-01 | development | B_prime | 0.479 | 0.207 | 0 | – | 0 | 0 | 406.612 | 671.110 | 0.000 |
| dev-01 | development | C | 0.792 | 0.207 | 0 | – | 0 | 0 | 612.753 | 885.040 | 0.000 |
| dev-02 | development | A | 0.000 | 0.207 | 0 | – | 0 | 0 | 237.046 | 414.905 | 0.000 |
| dev-02 | development | B | 0.562 | 0.207 | 0 | – | 0 | 0 | 457.986 | 934.573 | 0.000 |
| dev-02 | development | B_prime | 0.500 | 0.207 | 0 | – | 0 | 0 | 381.893 | 1428.736 | 0.000 |
| dev-02 | development | C | 0.792 | 0.207 | 0 | – | 0 | 0 | 569.045 | 1306.232 | 0.000 |
| val-01 | validation | A | 0.000 | 0.207 | 0 | – | 0 | 0 | 203.402 | 274.167 | 0.000 |
| val-01 | validation | B | 0.708 | 0.207 | 0 | – | 0 | 0 | 434.330 | 611.075 | 0.000 |
| val-01 | validation | B_prime | 0.417 | 0.207 | 0 | – | 0 | 0 | 399.377 | 597.580 | 0.000 |
| val-01 | validation | C | 0.875 | 0.207 | 0 | – | 0 | 0 | 550.027 | 689.538 | 0.000 |

| World | Replay digest | E12 deletions | Replay model calls |
|---|---|---|---|
| dev-01 | `sha256:321a31047f9b` | 2/2 completed, residue 0 | 34 |
| dev-02 | `sha256:35e8c42fe053` | 2/2 completed, residue 0 | 32 |
| val-01 | `sha256:91201ba1e078` | 2/2 completed, residue 0 | 31 |
