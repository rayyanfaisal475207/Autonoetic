# Round 7: E05, two general fixes (DEV, 4B)

2026-12-25. Both fixes were measured on DEV-01, DEV-02 and DEV-03 by replaying the graph and commitment parts from the cached 4B extraction. No model call was made. VAL is not used: both VAL worlds are spent.

## What the wrong relations were

All three DEV worlds were checked, relation by relation, against DS5b's relation gold. The false positives fell into three groups:

| Group | Rows | Fix |
|---|---|---|
| A commitment that names nobody ("Someone should…", "We'll…") is listed under its suggested owner, which the system itself keeps as uncertain | 5 false positives, and as many gold rows missed | **(a)** In the E05 adapter, an uncertain owner is no owner. This is R7's policy, which the commitment score already uses (`kept_uncertain`). |
| `works_on` from one person to another ("Priya works_on Dr. Hana, teaching assistant"; "Sam works_on Tom") | 7 false positives | **(b)** In the product's relationship step: a person works on a project, course or organisation, never on a person. Such a claim stays a fact and makes no relationship. No gold row has a person as a `works_on` object. |
| A qualifier the gold states in other words ("studysync fyp group", "cs-401 teaching assistant"), or an entity identity never resolved | most of the rest | Not changed. The first is how the gold writes qualifiers; the second is E04. |

## Results

| World | Precision before | After | Recall before | After |
|---|---|---|---|---|
| DEV-01 | 0.574 | **0.630** | 0.540 | **0.580** |
| DEV-02 | 0.551 | **0.630** | 0.563 | **0.604** |
| DEV-03 | 0.737 | **0.778** | 0.646 | 0.646 |

Owner accuracy rises with recall. Commitment F1 is unchanged: 0.753, owner accuracy 0.988, silent assignments 0. No correct relation was lost.

E05 is still under 0.8. Most of what is left is qualifiers worded differently from the gold. Matching a qualifier by its words, not as an exact string, would change how E05 is scored, so it is for the team to decide.

Results: [results.json](results.json).
