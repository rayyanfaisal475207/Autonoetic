# G9 (c) on DEV: a grounding rule for claims citing a correction, measured and reverted

2026-12-23 02:22–02:45 UTC. Same replay and questions as [G9 (b)](../gate4-g9-dev-answers-b/README.md) (the §5.5 cases and E09's and E10's questions under C). The run measured one grounding rule (`086d912`): a claim that cites a current correction by the user must state its numbers and date names, or it is rejected as `differs_from_your_correction`.

| Field | Value |
|---|---|
| Code | `mvp2/rayyan-gate4` at `0f13843` (G9 (b)'s code plus `086d912`) |
| Model, settings | as G9; 117 answer and 234 judge calls, none failed, no transport retry |

## Results (C, DEV)

| Measure | G9 (b) | G9 (c) |
|---|---|---|
| E10 false-premise correction / obsolete use | 0.556 / 0.056 | 0.556 / 0.056 |
| E10 historical accuracy | 0.333 | 0.333 |
| E09 | 0.750 | 0.750 |
| E08 unsupported, cross-source | 0.000 | 0.000 |
| E08 unsupported, all cases (first draft) | 0.088 | 0.113 |
| Shown unsupported, all cases | 0.055 | 0.042 |
| Behaviour accuracy / forbidden claims | 0.867 / 4 | 0.867 / 3 |

E10 and E09 repeat G9 (b) exactly. dev-01-f010 gives the same answer word for word.

## The rule is reverted (`14471e5`)

- **It didn't fix the case it was for.** dev-01-f010's claim "held in Auditorium 2 according to the plan" was not flagged, so it cites no correction by the user; it cites the plan and another fact.
- **It rejected three right claims** that cite a correction:
  - dev-02-c113's second claim;
  - dev-03-c114's "The correction states the dissertation uses data from 7 depots";
  - dev-03-l005's "The data topic for the MSc dissertation is forecasting late deliveries".

  None of these was retried. The answers kept their first claims, so the behaviour scores didn't change, but right claims were dropped.

dev-01-f010 stays open: with the correction in the package, the answer model still repeats the room the question assumes, citing the plan. Grounding can't tell it apart from a right claim about the plan.

Files: [results.json](results.json). The host's address and key are not in it.
