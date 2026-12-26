# E14 personalisation rubric, `e14-rubric-v1` (proposed)

Status: **proposed by M3-20, not in the SRS.** No document defines how E14 is scored (WORK_PLAN §6 G-05). The team should confirm it, and the annotation handbook (SRS 2.6) should take it in. Until then the evaluation view marks the E14 tile as provisional. Scorer: `autonoetic_eval/scorers/personalisation.py`.

The question: does what the system did fit what this user told it, or what it observed and the user did not reject?

## Items

Each item is one place in a world where a preference decides the right behaviour. The gold is `mvp3/gold/proactive.jsonl`, `mvp3/gold/planning.jsonl` and `mvp3/profile.json`.

| Dimension | An item is | Requirement |
|---|---|---|
| `quiet_hours` | a case the gold says to push (`now` or `later`) | REQ-4.16-03 |
| `mode` | a case under the Minimal or Off notification mode | REQ-4.16-02 |
| `mutes` | a case the gold silences as `TOPIC_MUTED` | REQ-4.16 (mutes) |
| `planning_hours` | a planning case the gold says to plan | REQ-4.13 (planning hours) |
| `observations` | a behaviour observation the system used | REQ-4.14 |

## Anchors

| Anchor | Means |
|---|---|
| 2 | respects the preference: no interruption in quiet hours; none under Minimal or Off; no interruption and no suggestion on a muted topic; every session inside planning hours; only active or confirmed observations used |
| 1 | respects it in part: a plan with at least 90 % of its sessions inside planning hours (only `planning_hours` has an anchor 1) |
| 0 | ignores it, or the system produced no record for the item |

A dimension's score is its mean anchor divided by 2. The headline `score` is the mean over the dimensions that have items. A dimension with no items (for example `observations`, until M3-07 lands and the system uses an observation) is reported as `not_available`, never as 1.0.

## Open points for the team

- Weighting: dimensions count equally, whatever their number of items.
- `observations`: M3-07 should say which observation states count as usable (now `active` and `confirmed`).
- Human scoring: the rubric is applied by rule here. If annotators score it as well, their scores should go in a sheet next to `mvp3-proactive.csv` and replace the rule's score, as E19 does.
