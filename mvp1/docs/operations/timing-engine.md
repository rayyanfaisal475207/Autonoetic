# Timing Engine v1 (MVP3 M3-12)

The Timing Engine (C24) decides when and where a suggestion is delivered (REQ-4.15-09). It runs
after need detection, the gates and the score in `suggestions/service.py`. Each candidate gets
one of five decisions:

| Decision | Meaning | Card shown when the app asks now? |
|---|---|---|
| `deliver_now` | Interrupt now (a normal or high notification) | Yes |
| `in_app_only` | Show in the app or feed, never interrupt | Yes |
| `schedule_at` | Interrupt later, at `scheduled_for` | No (`reason: "timing"`) |
| `bundle_into` | Put it in the next digest (`digest_id`, M3-14) | No (`reason: "timing"`) |
| `suppress` | Not delivered; `suppress_reason` says why | No |

Each decision is stored in `timing_decisions` as a `TimingDecision` v1 record (migration
`0041_timing_engine`) with:

- the timing confidence, which is `window_fit × receptiveness_prior × (1 − conflict_penalty)`,
  with each part stored;
- the reason codes;
- the latest useful time;
- `receptiveness_applied`;
- the configuration version.

## Switching it on

`AUTONOETIC_TIMING_ENGINE` is `v1` by default since the M3-26 release candidate, when the full
proactive pipeline was in place (REQ-4.15-13; see [pipeline-defaults.md](pipeline-defaults.md)).
`v0` is MVP 1's behaviour, the detector's fixed lead windows and the top eligible need
delivered now; it stays selectable to reproduce runs recorded with it.

## Rule order

1. **"Suggest now"** bypasses this stage only (REQ-4.15-14). The card is shown at once and the
   decision is recorded as `in_app_only` with `SUGGEST_NOW`. The user asked from inside the app,
   so it is never an interruption:
   - it uses no interruption budget;
   - it ignores quiet hours, which keeps the quiet-hours rule true for every decision.

   The gates, the budget gate included, still run before this stage.
2. **Mode Off** gives `in_app_only` (`MODE_OFF`).
3. **The latest useful time**, `t_latest`, is the due time minus `latest_before_min` (for a
   meeting brief, the start minus 30 min). After it, the decision is `suppress` (`EXPIRED`).
4. **Stale goals** (REQ-4.15-11). An item from a changed, abandoned or past-deadline goal that
   is not a check-in is suppressed (`CHECK_IN_ONLY`). A check-in (`goal_stalled`) is in-app only.
5. **Weak needs and bands** (REQ-4.15-03, -08, -10):
   - suppressed: need confidence below 0.4, or a score below the insight band;
   - in-app only: uncertain needs, the insight band, insufficient evidence, Minimal mode, and
     in-app types (`catchup_due`).
6. **The target time** is now, or the due time minus the type's lead time when that is later. A
   meeting brief's lead time is 2 h.
7. **Quiet hours and busy events.** These are read in the user's IANA zone by the wall clock, so
   they behave the same across DST changes:
   - A target inside quiet hours moves to their end. A meeting brief instead moves to the
     evening before, 60 min before quiet hours start.
   - A target inside a busy event moves to the event's end.
   - Only a critical item interrupts a busy event. A critical item interrupts quiet hours only
     when the user opted in (`critical_opt_in`, REQ-4.16-03).
   - An item is critical when P ≥ 0.80, urgency ≥ 0.85, impact ≥ 0.75 and the user opted in.
   - If no slot exists before `t_latest`, the decision is `in_app_only` (`NO_ALLOWED_SLOT`):
     the notification becomes a feed item.
8. **Poor timing is delayed.** If the timing confidence is below 0.2 (for example right next to
   a busy block), the slot moves clear of the block, as long as that is still before
   `t_latest`.
9. **Receptiveness** (MVP 4) is a hook, `TimingContext.receptiveness`. It is called only when
   `receptiveness.enabled` is true, and it is false.
10. **The budget** is the mode's interruptions for the slot's local day: Balanced 3, High 5,
    Minimal and Off 0. When it is used up, the item is bundled into the next digest if there is
    one, and otherwise shown in-app only. The interruptions counted are v1's `deliver_now`
    decisions whose card was shown.

## Snooze re-entry (REQ-4.16-05)

A snoozed item re-enters the timing stage at the end of its snooze and is gated again first.
This goes through M3-01's scheduler:

- Every user has a `snooze_reentry` job, an hourly sweep in
  `config/scheduling/schedules-v1.yaml`.
- Snoozing, either a card's own snooze or `POST /api/v1/snoozes`, pulls the job's next run
  forward to the snooze end.
- After each run, the job's next run moves to the next pending snooze end when that comes
  before the next sweep.
- The handler runs `suggestions.service.reenter` for the user.
  - It gates again with authorization, freshness, conflict, unresolved and duplicate. The
    session's one-card budget does not apply, because no session is open; the engine applies
    the interruption budget instead.
  - It records the decisions with `reentry_key` set to `suggestion:<id>` or `snooze:<id>`, so a
    snooze re-enters only once.
- Nothing is shown at re-entry. The app's next pass shows what may be shown, and M3-13 turns
  scheduled decisions into notifications.
- While the engine is `v0`, the job returns `timing_v0` and does nothing.

## Configuration

The values are in `config/proactive/timing-v1.yaml`, which `AUTONOETIC_TIMING_CONFIG` can
override. Every value is provisional. The ones that neither the SRS nor the main plan gives are
marked PROPOSED and need the team's approval:

- `delay_below`;
- the 60-minute previous-evening offset;
- the lead times other than the brief's;
- the in-app channels of `goal_stalled` and `catchup_due`;
- the 15-minute busy margin;
- the hourly re-entry sweep.

## For M3-13 and M3-15

- **M3-13 (notifications).** Read the v1 `schedule_at` and `deliver_now` rows: `engine = 'v1'`,
  `scheduled_for`, and `candidate_id` through `suggestion_candidates`. Then write
  `NotificationSchedule` rows with `notification_id_for`. Each pass decides again, so a topic can
  have several `schedule_at` rows. Use the latest one per topic.
- **M3-15 (feedback).** A snooze already schedules its re-entry. "Wrong time" feedback belongs
  to the receptiveness hook in MVP 4.

## Known limits

- The busy blocks are every timed, non-transparent Calendar event that is not cancelled. A
  declined invitation still counts as busy.
- There is no preferred work window yet (M3-07). `window_fit` is never 1 and `deadline_at_risk`
  is timed as soon as allowed.
- A snooze whose need is no longer found records nothing. It is looked at again on each sweep
  for 2 days, then left.
