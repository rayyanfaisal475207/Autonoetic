# Human audit, MVP 3 parts — DEV-03

| Field | Value |
|---|---|
| World | `dev-03` |
| Built by | generator 0.3.0 (MVP 3 renderer 0.1.0) |
| `mvp3/manifest.json` files SHA-256 | `31d28cec3c86…` (the sheets belong to this build) |
| Sheets | mvp3-blind.csv: 8 rows; mvp3-proactive.csv: 23 rows; mvp3-planning.csv: 7 rows; mvp3-world.csv: 62 rows |
| Blind double annotation | 8 of 30 cases (27%): counterfactual 1, planning 2, proactive 3, silence 2 |
| Cohen's kappa | pending: no one has filled the sheets yet |

**How to do the audit: [GUIDE.md](../GUIDE.md#mvp-3-parts).** Fill the empty columns at the right of each sheet; leave the others as they are.

1. **Annotators A and B first, separately: `mvp3-blind.csv`.** Don't open `mvp3-proactive.csv` or `mvp3-planning.csv` before you have both finished: they hold the gold answers. Write one of the row's `answers` in your own column.
2. **Then together:** agree `answer_final` for every row.
3. **Auditor:** the other three sheets.

## Which answer to give in the blind sheet

| Answer | Choose it when |
|---|---|
| `now` | the need is real and this is a good moment: outside quiet hours, not in a meeting, interruptions left today, and not too early to act on |
| `later` | the need is real, but it is quiet hours, a meeting, or too early |
| `in_app` | worth showing when the user opens the app, not worth an interruption: a small matter, no interruptions left today, or minimal mode |
| `silent` | nothing should be shown: no real need, already done, already handled, someone else's task, cancelled, muted, notifications off, or nobody has taken it on |
| `feasible` | the work fits into the planning hours before the due date |
| `infeasible` | the work can't fit, even with every free hour (4 h a day per goal at most) |
| `competing` | each goal would fit alone, but not both before the earlier due date |
| `drift` | the goal has had no activity for ten days or more: ask before planning |
| `not_planned` | the goal is not active (a draft, changed, paused, done or given up), so nothing is planned for it |

When a row could take two answers, pick the one that disturbs the user less and say why in `comment`.
