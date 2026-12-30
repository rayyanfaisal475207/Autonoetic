# Drift, cross-goal conflicts and goal needs (MVP 3 M3-09)

Covers REQ-4.13-14 (drift check-ins), REQ-4.13-15 (cross-goal conflicts) and REQ-4.15-11 (check-ins only for changed or abandoned goals), with the goal need types of REQ-4.15-01. Tested by TC-4.13-06 and the M3-09 part of TC-4.15-06 (`tests/integration/test_goal_drift.py`, `tests/unit/test_goal_drift.py`). Migration `0049_goal_drift`. Values: `config/planning/drift-v1.yaml`.

| Part | Where |
|---|---|
| The rules (pure: no database, no model) | `autonoetic/planning/drift.py` |
| What they read, the check-in job and the answers | `autonoetic/goals/drift.py` |
| The need rules for Need Detector v1 | `autonoetic/suggestions/needs/goal_needs.py` |
| The answer route | `POST /api/v1/goals/{goal_id}/check-in` (`api/routes_goals.py`) |
| Conflicts in a plan | `plans/tools.py` `draft_plan` → `PlanProposal.conflicts` |
| The model-free evaluation | `eval/autonoetic_eval/mvp3/product_drift.py` (E22, E23) |

## Drift

An active goal with an open milestone drifts when any of these holds:

| Signal | Reason code | Value |
|---|---|---|
| no linked activity for 10 days | `INACTIVE_10_DAYS` | `drift.inactive_days` (SRS) |
| a milestone's date passed without completion | `MILESTONE_DATE_PASSED` | – |
| at least 3 plan suggestions about it snoozed, put off or dismissed in 14 days | `SUGGESTIONS_REFUSED` | `drift.deferrals_min`, `drift.deferrals_days` (SRS) |

Linked activity is the goal's own user or provider-verified history (`goal_events`) and the `activity_events` linked to the goal, its milestones or its tasks. The app's own doings are not work on a goal: opening the app (`app.session`), showing or answering a suggestion (`app.suggestion_*`) and notifications (`app.notification_*`). The idle clock starts at the latest of the goal's status change, its last linked activity and the last check-in answer. Plan suggestions put off are M3-15's `plan_suggestion_counts`, read with `feedback.plan_counts.plan_deferrals`.

A changed goal (its completion condition changed and not confirmed again) is asked after 10 days without a decision (`GOAL_AWAITING_DECISION`; `drift.changed_wait_days`, PROPOSED). An abandoned, paused or completed goal never drifts. An active goal whose own target date passed is M3-05's overdue check-in ("Past its date"), so drift adds nothing for that alone.

A passed date never completes a milestone or changes a goal's status (REQ-4.13-13): the milestone reads `overdue` and the user decides.

## The check-in

The hourly `goal_drift` job raises one in-app notification per drifting goal: `kind` `goal_checkin`, `topic_key` `goal:{goal_id}`, title "Still on track? {goal}", and a body that says what was found and the options. The item's ID is derived from the goal and what was found, so the job is safe to repeat; when the drift is gone (a milestone done, new activity) an unread item is withdrawn. Mode `off` and a snoozed topic raise nothing. Drift check-ins are in-app only (team decision 2026-12-27).

The answer, `POST /goals/{goal_id}/check-in`:

| Option | What happens |
|---|---|
| `archive` | the goal is abandoned (the lifecycle has no archived status; abandoned is terminal and keeps the history) |
| `adjust` | the new `target_date` and the listed milestones' `due` and `estimate_hours` |
| `recommit` | nothing changes; a changed goal is confirmed again |

A changed goal is offered adjust and re-commit only: the lifecycle allows a changed goal to become active again, not abandoned. The answer is a `checkin_answered` goal event by the user, with the option, the signals and the configuration version. Dates passed and plan suggestions put off before it no longer count, and the idle clock restarts from it. Migration 0049 adds the event and requires `actor = 'user'` for it, beside M3-05's rule for the user's other decisions.

## Cross-goal conflicts

Two active goals compete when their next dated milestones need more hours than are free before the earlier deadline. The later milestone needs before that deadline only what the free time between the two deadlines cannot hold. A pair competes only when the later one needs some: otherwise the earlier milestone is short on its own, which is the planner's infeasible milestone, not a conflict. Free time is the planning engine's: planning hours (or the whole day) minus quiet hours and calendar events. A session the user accepted is work on a goal, so need rules do not count it as busy. The Planning Agent's request counts it, so a new plan never double-books.

The suggested resolution (`conflicts.reduce_scope_share`, rule PROPOSED):

1. different priorities: `defer_other`, the lower-priority goal waits;
2. different deadlines: `defer_other`, the later goal waits;
3. otherwise `extend` when the shortfall is at most half the hours both need, else `reduce_scope`.

Each draft plan lists them in `PlanProposal.conflicts` (`kind` `goal_competition`, both goals, `shortfall_hours`, `suggested_resolution`, both goals' evidence), shown by `GET /plans/{plan_id}`.

A scheduled session that overlaps a calendar event or another scheduled session, still ahead, is a `schedule_conflict` need with `move_session`.

## Goal needs (Need Detector v1)

| Need type | Fires when | Topic |
|---|---|---|
| `goal_stalled` | drift (above) | `goal_stalled:{goal}` |
| `missing_milestone` | a target date and no milestone due on or before it, or an open milestone without an estimate | `missing_milestone:{goal}` |
| `schedule_conflict` | two goals competing; a session overlapping an event or another session | `schedule_conflict:goals:{a}:{b}`, `schedule_conflict:session:{s}:{x}` |
| `deadline_at_risk` | goal slack below zero at a milestone's deadline | `deadline_at_risk:milestone:{m}` |

The evidence is the user's own goal records (`app_record` evidence: the goal's confirmation, an accepted session) and, for an overlap, the calendar event. Each detected `goal_stalled`, `missing_milestone` or `schedule_conflict` need that is not check-in only asks the Planning Agent for a plan (`plans.requests.goal_need`, once per need).

**REQ-4.15-11.** A changed or abandoned goal, or an active goal past its own date, is measured like any other, but its findings carry `check_in_only`. The engine records its deadline risk as `no_need` with `CHECK_IN_ONLY` and lets only `goal_stalled`, the check-in, through. The same holds for a stated deadline (M3-10's rule) of a project whose goals are all changed or abandoned.

## Evaluation

The drift stage of `autonoetic_eval.mvp3` is measured model-free. `product_drift` builds the rules' input from the world's goal and milestone versions, linked activity and refused plan suggestions, and applies a counterfactual case's change. Nothing comes from the gold. It gives each planning case's `check_in` and `conflicts`, and the need of each proactive `goal_stalled` and goal-pair `schedule_conflict` case (only the need record; timing and suggestions still run on the gold need). On DEV-01 to DEV-03, E23 is 1.0 (every drift and conflict found, no false positive) and E22's drift and competing outcomes are right.

## Values to approve

PROPOSED in `drift-v1.yaml`:

- `changed_wait_days` 10: when a changed goal awaiting confirmation is asked;
- the resolution rule and `reduce_scope_share` 0.5;
- the hourly `goal_drift` job (`config/scheduling/schedules-v1.yaml`).
