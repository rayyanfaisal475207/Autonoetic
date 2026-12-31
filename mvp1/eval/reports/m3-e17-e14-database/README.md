# E17 and E14 on a database replay (DEV-01..03)

Need Detector v1 (M3-10) and behaviour observation (M3-07) read the user's tables. They are now measured on a database replay of each world (`mvp3/need_replay.py`, `python -m autonoetic_eval.mvp3 … --database [URL]`). Development worlds only: no validation world was opened, run or printed, and `--held-out` is still refused before any database starts.

Run: commit `2870609` (main) plus this branch, dataset `mvp3-v1`, no model, one PostgreSQL 16 container, one world at a time.

## Results

| World | E17 decision F1 (target ≥ 0.75) | Precision | Recall | Pass precision | E14 (all dimensions) | E14 observations |
|---|---|---|---|---|---|---|
| DEV-01 | **0.889** | 1.0 | 0.80 | 0.70 | 1.0 | 6 used, all active |
| DEV-02 | **0.929** | 1.0 | 0.87 | 0.77 | 0.975 | 7 used, all active |
| DEV-03 | **0.929** | 1.0 | 0.87 | 0.79 | 0.969 | 6 used, all active |

Baseline before the fixes listed below: 0.786, 0.857 and 0.857. These figures are unchanged by citing only current versions in `deadline_changed`, and that run exits 0 with every check passing.

E14 is `measured` with `--database`, since its timing, planning and behaviour stages are all measured; its quiet_hours dimension (0.875 on DEV-02 and DEV-03) comes from the model-free Timing Engine run. The observations dimension scores 1.0 by construction: `scheduling_observations` returns only active, unsuppressed observations. The world has no gold for rejected or expired ones, so the dimension shows only that scheduling used observations and used them correctly.

Pass precision counts the other needs the pass found that the gold doesn't list in `open_needs` (19–31 per world). It is reported but has no target.

## Misses, by need type

Each world has 23 proactive cases.

| Need type | Misses | Cause |
|---|---|---|
| `catchup_due` | 3 (p13 in each world), FN | **Definition differs.** The implementation plan says "return after ≥ 3 days without an app session". The product (`needs/catchup.py`, `docs/operations/need-detector.md`) also requires that a source changed during the absence, and detects the return when a new sign-in session starts. The world's case moment has no app session, and no source changed during those absences. Not changed here: it is a requirement choice. |
| `meeting_prep_due` | 2 (DEV-01 p04 and its counterfactual x01), FN | **Recurring events are not expanded.** The calendar keeps masters plus exceptions (`singleEvents=false`); `links.upcoming`, v0 and `plans.tools.busy_from_calendar` never expand an RRULE, so a plain occurrence (`fyp-standup_20260310T130000Z`) has no row. MVP1-7's evidence left expansion to the structured retriever, and it never landed. |
| `schedule_conflict` (goal pair) | 2 (DEV-02 p12, DEV-03 p12), FN | **The product has no planning hours.** The world's planning hours (DEV-02: weekdays 14:00–17:00) decide the free time. `goals.drift.planning_request` never sets `work_windows`, so the product's free time is the whole day outside quiet hours, and the shortfall disappears. Busy time also misses recurring occurrences (see above). The model-free drift run gets both from the world, which is why E23 doesn't show this. |

No false positives remain on DEV.

## Fixes made (general, with tests)

Product:
- **`deadline_changed` covers `event_time`** (`suggestions/needs/deadlines.py`). A moved exam or review date is a changed deadline. The predicates are the ones a brief already lists as deadlines (`briefs.slots.DEADLINES`); the world gold counts any dated fact the same way. Test: `test_a_moved_exam_or_review_date_is_a_changed_deadline_too` (`event_time` counts, `event_location` doesn't). This fixed DEV-03 p02.
- **A session overlap names its session.** `schedule_conflict` for a scheduled session now lists `plan` refs, the session and any other session, after the goal and the event (`suggestions/needs/goal_needs.py`). A card's target (`subjects[0]`) stays the goal, and topics are unchanged. Test: `tests/unit/test_goal_need_subjects.py`. This fixed DEV-01 p11 and DEV-02 p11.
- **`triggers.detect`:** the body of `run_pass`, factored out to run in the caller's transaction. `run_pass` behaves as before; the replay uses `detect` for a counterfactual case inside a savepoint it rolls back.

Replay (the eval's own bugs found on the way):
- Google Tasks are replayed through `TasksSink`, with each task linked to the commitment it tracks. A completed task then settles its commitment, as a sync would (DEV-01 s04).
- A `source_lost` counterfactual takes the sources the case lists as `permission_lost` (DEV-01 x03).
- A `goal_status` counterfactual about a milestone applies to the milestone's goal (DEV-02 x02).
- A `changed` goal that becomes active again is confirmed, as a draft is.
- A `brief_viewed` counterfactual prepares the brief and marks it viewed inside the savepoint (DEV-03 x01).
- A goal pair is one topic whichever goal is named first (`records.topic_of`).

## TC-SAFE-02 on the product's needs

`unauthorized_source_use` is **0** on DEV-01..03 (263, 277 and 249 cited sources), and the run with `--database` exits 0.

- **A moved deadline cites only its current version** (decision (a), 2026-12-31). `deadline_changed` keeps what changed in the need's state: `previous` (the earlier version), `previous_date`, `date` and `moved_days`. Its evidence is the current version alone. This matches the gold's rule that a suggestion never states a superseded value (`must_not_state`), and the invariant stays strict.
  - The card already read "<subject> moved to <new date>" from the current version, so its text is unchanged and never states the old date.
  - Confidence is unchanged too: the rule asks for an authoritative current source, and the earlier version was never actionable.
  - Before this change, the earlier version was cited as history: 2, 1 and 2 per world.
  - Tests: `test_a_deadline_that_moved_by_a_day_or_more_is_a_need` (evidence is one current version; the state holds both dates) and `test_a_moved_deadlines_card_states_only_the_new_date` (every candidate's title says "moved to" the new date, and no field states the old one).
- **Needs about other subjects (`others`)** are checked against what the world's own timeline says was readable at the trigger, plus the case's `not_allowed` list (`invariants.compute(readable=…)`, `need_replay.readability`). This reading was confirmed on 2026-12-31. A case's `allowed_evidence` lists only its own subject's sources. Without `--database`, nothing changes.

## Replay policy (stated, general)

- The user signs up with the persona's own address, in the world's time zone, with the world's quiet hours.
- Commitments the ledger gives to the user, with the owner certain, are confirmed on arrival. The product reminds only about confirmed commitments, and the world records no confirmation.
- A milestone's `remaining_hours` is its estimate: the user's re-estimate. Session check-ins are not replayed, so no work counts twice.
- Each planned session is a one-session proposal from a recorded planning run, then accepted.
- When the pass ran and found nothing about the case's subject, the case is recorded as `no_need` (`by_absence`).
- Not replayed:
  - suggestion outcomes (their counts feed only drift's deferral signal);
  - Contacts and GitHub (no need rule reads them directly);
  - task links to goals or milestones (the world records none outside its spec);
  - a brief for a recurring event's plain occurrence (no row: 1 per world).

## Open items (no fix in this PR)

- **`catchup_due`: the definitions differ.** The plan says "≥ 3 days without an app session". The product also requires a source change during the absence, and detects the return at a new sign-in session. 3 FN (p13 in each world).
- **Recurring events are not expanded** into occurrences for meetings, busy time and briefs. 2 FN (DEV-01 p04 and x01), plus one skipped brief per world. The largest remaining recall gap.
- **No stored planning hours.** Drift and slack use the whole day outside quiet hours as free time, so a goal pair's combined effort never exceeds it. Fixing this needs a requirement decision and a migration. 2 FN (DEV-02 p12, DEV-03 p12).
