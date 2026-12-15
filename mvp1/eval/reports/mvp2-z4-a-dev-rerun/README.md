# Z4 (a) on DEV, re-run for diagnostics: DEV-01 and DEV-02 done, DEV-03 failed

2026-12-15 12:51–13:29 UTC. The [DEV run](../mvp2-z4-a-dev/README.md) again, with one diagnostic added to each E11 observation: which gold values any stored fact version states, and in how many stored facts. No score or scorer changed. Same code otherwise, same settings, same model.

    uv run --env-file z4.env --package autonoetic-eval python -m autonoetic_eval.mvp2.real_model datasets/worlds/dev-01 datasets/worlds/dev-02 datasets/worlds/dev-03 --server <throwaway PostgreSQL> --chroma-url <throwaway Chroma> --cache-dir .local/z4-cache --parts e11,commitments --out-dir eval/reports/mvp2-z4-a-dev-rerun

## What happened

- **The cache missed every call** (0 hits of 455). The run was meant to replay the DEV run's extraction answers. The replay user's address carries a random tag, and the extraction prompt names the user ("The user is Hira Siddiqui <hira.siddiqui+…>"), so every request was new. So this run called the model again, a second, independent real-model run of DEV-01 and DEV-02. The tag is now fixed per world (`z4dev01`…), which makes later parts replay the same extraction.
- **DEV-03 failed at step 1** with `password authentication failed for user "autonoetic_relay"`. While this run was going, I started a short debugging replay (to find why the cache missed) on the same throwaway PostgreSQL server. Creating its database bootstrapped the server-wide login roles with new passwords, so this run could no longer connect. The cause is the evaluation setup, not the product. No other run shares the server while a run is going.

## Result (DEV-01 and DEV-02 only)

| World | E11 selection (DEV run) | Detection recall (DEV run) | Commitment F1 (DEV run) | Owners given where nobody is named | Extraction calls failed |
|---|---|---|---|---|---|
| DEV-01 | 0.250 (0.250) | 0.250 (0.250) | 0.585 (0.531) | 3 (2) | 2 of 221 |
| DEV-02 | 0.143 (0.071) | 0.143 (0.071) | 0.348 (0.372) | 3 (3) | 0 of 232 |

Two runs of the same settings give the same picture, with one or two conflicts and about 0.05 of commitment F1 between them: the model's answers at temperature 0 are not identical from run to run on this host.

## The diagnostic: where each gold conflict's values went

For each of the 26 gold conflicts of DEV-01 and DEV-02 (`gold_values_stated`, `gold_values`, `stored_facts_holding_them` in [results.json](results.json)):

| What extraction left the conflict hierarchy | Conflicts | Detected |
|---|---|---|
| Only one gold value stated anywhere | 14 | 4 (all by the user's correction) |
| Every gold value stated, each in a different stored fact | 11 | 1 |
| One value missing, the rest in separate stored facts | 1 | 0 |

This is the evidence for the likely cause recorded in the [DEV run](../mvp2-z4-a-dev/README.md): extraction recall of the second source's value, and the same fact stored under different keys.
