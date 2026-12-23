# G7 (b) on DEV: E04 with an accepted ask counted as a merge

2026-12-23. The model-free E04 run (`python -m autonoetic_eval.mvp2.e04`, DEV-01..03, the eval Postgres and Chroma) at `c5626d2`, the first with the team decision of 2026-12-23: a pair of one person that the product put to the user (`needs_review`, band `ask_user`) counts as joined, as the simulated user accepts it, and an ask about two people is declined, never a false merge (`d882114`; REQ-4.8-03 lets a name-only pair reach an ask at most). The metric change is for the supervisor's sign-off. `auto_pairwise_*` keep the merges-only measure.

| World | Merges only F1 | With accepted asks F1 | P | Merged + asked, of true pairs | False merges |
|---|---|---|---|---|---|
| DEV-01 | 0.390 | 0.465 | 1.000 | 8 + 2 of 33 | 0 |
| DEV-02 | 0.615 | 0.667 | 1.000 | 16 + 2 of 36 | 0 |
| DEV-03 | 0.593 | 0.754 | 1.000 | 16 + 7 of 38 | 0 |
| **DEV pooled** | **0.544** | **0.646** | 1.000 | 40 + 11 of 107 | 0 |

Pooled rows are summed from the world counts (precision 1.0 everywhere, so F1 follows from recall: 40/107 and 51/107). Target pairwise F1 ≥ 0.85: **not met**.

**What is left:** 56 true pairs are neither merged nor asked. By DS5a reason, pooled over DEV (see [report.md](report.md)): first names 4 of 18 joined, none asked; initials none joined, 2 of 12 asked; nicknames 5 of 12 joined; cross-source 31 of 53 joined and 9 asked. The four personal-address pairs in each world, which the gold itself wants asked, are asked in no world (0 of 12). Raising an ask for these is the next lever. It needs no SRS change, since an ask is what REQ-4.8-03 allows, but it is a product change for MVP 3.

**A caveat on counting asks:** the replay left 392–500 review questions open per world. Counting an accepted ask as a merge rewards asking, and a user would not answer hundreds of questions. Any later run should report the number of asks raised next to this F1.

Files: [results.json](results.json), [report.md](report.md). Model-free; no host was used.
