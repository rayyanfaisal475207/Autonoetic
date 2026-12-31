# Typed feedback handlers (MVP 3 M3-15)

Covers REQ-4.17-02, REQ-4.17-03 and REQ-4.17-06 for the MVP 3 feedback types, and the input for REQ-4.13-14 drift. Tested by TC-4.17-02 and TC-4.17-05 (`tests/integration/test_feedback_typed.py`, `tests/unit/test_feedback_model.py`). Migration `0046_feedback_timing_stats`.

## What each suggestion outcome updates

`POST /api/v1/feedback` with `target_type: "suggestion"`:

| Type | The card | Aggregate it updates (only) |
|---|---|---|
| `accept` | `accepted` | `suggestion_acceptance.accepted` |
| `reject` (optional `reason`) | `rejected`; the topic stays open | `suggestion_acceptance.rejected` |
| `dismiss` (optional `reason`) | `dismissed`; the topic is blocked; `too_many` also sets Minimal mode | `suggestion_acceptance.dismissed` |
| `snooze` (`snooze_hours`, default 24) | `snoozed` until then | `timing_feedback_stats.snoozed` |
| `not_now` | `snoozed` for 3 hours, `status_reason` `not_now` | `timing_feedback_stats.not_now` |

A suggestion whose need is about a goal (its `subject_refs` name the goal or one of its milestones) also counts in `plan_suggestion_counts` for that goal: `accepted`, `rejected`, `dismissed`, or `deferred` for a snooze or not now. Drift reads it with `feedback.plan_counts.plan_deferrals(session, goal_ids, since)`: the snoozed, put-off or dismissed plan suggestions per goal since a day (REQ-4.13-14: at least 3 in 14 days).

No suggestion outcome changes a fact, a need label (`need_predictions`, `suggestion_candidates`) or a retrieval weight. TC-4.17-02 submits every feedback type the API takes and compares every subsystem before and after.

When the Timing Engine is v1, `snooze` and `not_now` both schedule the snooze re-entry, so the card comes back through the timing stage when the wait ends (REQ-4.16-05).

## The aggregates

All three are derived from `feedback_events` and are never the only record of anything.

* **`suggestion_acceptance`** (rule, ISO week): the latest accept or reject outcome per suggestion. Acceptance rate `(accepted + 1) / (n + 2)`.
* **`timing_feedback_stats`** (rule, ISO week, `hour_bin`): the latest timing feedback per suggestion, in the local three-hour bin it was given in (0 = 00:00–02:59). The event keeps the user's zone in `payload.timezone`, so a later change of zone does not move a bin in the rebuild.
* **`plan_suggestion_counts`** (goal, UTC day): the latest outcome per plan suggestion. Deleting a goal deletes its counts (foreign key), and the rebuild leaves out goals that no longer exist.

In each, the latest event of the same kind per suggestion wins, and a repeat changes nothing: the count stays in the week, bin or day of the first of the latest run (`model.standing`).

## Nightly rebuild (TC-4.17-05)

`FeedbackReconciler` (the `feedback` store of `reconciliation_runs`) replays the log into an empty state and compares it with the stored rows of every aggregate: weights, trust, acceptance, timing and plan counts. A missing, stale or orphaned row is logged as `feedback rebuild differs from the stored rows: … timing_feedback_stats=N plan_suggestion_counts=M`, recorded as drift, and repaired.

## The Timing Engine's input

`TimingContext.deferrals` holds, per (need type, hour bin), the suggestions snoozed or put off in the last 28 days (`timing.store.deferrals`). `timing.store.context` fills it only when `receptiveness.enabled` is on in `config/proactive/timing-v1.yaml`. That setting stays off until MVP 4, and no v1 rule reads the field yet: it is the hook for the receptiveness adjustment.

## Values to confirm (PROPOSED)

* `not_now` puts a card off for 3 hours (`suggestions.service.NOT_NOW`), one timing bin.
* A snooze no longer counts in the acceptance statistics. MVP 2 counted it there.
* A snoozed or put-off plan suggestion counts in `plan_suggestion_counts` as `deferred`, because REQ-4.13-14 counts "snoozed or dismissed plan suggestions". This is the one place a timing outcome is counted outside the timing statistics.
* A plan suggestion is one whose need names a goal or a milestone. Plans (M3-08) are not linked yet.
* A rejected card is never shown again for the same state, like an accepted one (`gates.ANSWERED`).
* Scoped snoozes made through `POST /snoozes` are not feedback events, so they are not counted in the timing statistics.
