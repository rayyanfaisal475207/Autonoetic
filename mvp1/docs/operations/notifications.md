# Notification service v1 (MVP3 M3-13)

The notification service (C26) delivers what the Timing Engine decides, durably and within the
mode's budgets. It covers REQ-4.16-02, -03, -04, -06, -07 and -08, keeps REQ-4.16-01 and -11,
and covers PERF-05, SAFE-09 and OTH-08.

It is on when the Timing Engine and the suggestion generator are both v1
(`AUTONOETIC_TIMING_ENGINE=v1`, `AUTONOETIC_SUGGESTION_GENERATOR=v1`). Both are `v1` by default
since the M3-26 release candidate (REQ-4.15-13; [pipeline-defaults.md](pipeline-defaults.md)). With either set to `v0`, the delivery
job returns `pipeline_v0` and does nothing, and the feed behaves as in MVP 1 apart from the new
IDs and receipts below.

## Budgets (REQ-4.16-02, proposed)

`config/notifications/notifications-v1.yaml` holds the budgets. The run records the file's
content-addressed version.

| Mode | Interruptions a day | New feed items in 24 h | Minimum P |
|---|---|---|---|
| Off | 0 | 0 | — (nothing shown) |
| Minimal | 0 (in-app only) | 5 | 0.65 |
| Balanced (default) | 3 | 10 | — |
| High | 5 | 15 | — |

- Interruptions count by the user's local day. A unit test keeps the per-mode numbers equal to
  `timing-v1.yaml`, which the Timing Engine plans with.
- One interruption per topic in 24 hours, unless the state materially changed (a new
  `state_hash`). The second one becomes a feed item (`SAME_TOPIC_WITHIN_24H`).
- An interruption past the day's budget becomes a feed item. The Timing Engine already decides
  `in_app_only` with `BUDGET_EXHAUSTED`. Delivery checks again (`INTERRUPTION_BUDGET`), because
  the count may have changed since the decision.
- New feed items are counted over a rolling 24 hours. One past the cap is not delivered: the
  `BUDGET` gate fails, or the background pass records `INSIGHT_BUDGET`.
- Minimal shows only candidates with P ≥ 0.65 (`MODE_MINIMAL_LOW_SCORE`).

`autonoetic/notifications/policy.py` holds these rules as pure functions. The delivery pass, the
`BUDGET` gate and the evaluation all use them.

## Quiet hours (REQ-4.16-03)

The Timing Engine applies quiet hours (see [timing-engine.md](timing-engine.md)):

- An interruption due inside them is scheduled for their end.
- If no slot is left before its latest useful time, it becomes a feed item.
- A critical item interrupts quiet hours only when the user has opted in.

At delivery the Timing Engine runs again, so an item whose slot has since moved into quiet hours
(the user changed them) is rescheduled the same way.

## The durable schedule (REQ-4.16-04, -08; OTH-08)

A `schedule_at` decision becomes one row in `scheduled_notifications`, the `NotificationSchedule`
contract (migration `0050_notifications_v1`). PostgreSQL is its only home. Redis carries at most
a copy of the delivery job's request.

- **One pending item per topic and channel.** A later decision at another time reschedules it:
  the old row is cancelled with `RESCHEDULED`, and the new row keeps the same suggestion ID.
- **IDs** are `notification_id_for(suggestion, channel, scheduled_for)`, a UUIDv5. The suggestion
  ID is chosen when the topic is first scheduled, so every retry names the same suggestion and the
  same feed item. Cards pulled into an open session use their delivery time.
- **Claiming.** Each user has a `notification_delivery` job (M3-01, `schedules-v1.yaml`). Every
  new row pulls the job's next run forward to the row's time. The scheduler claims due jobs every
  60 s, and the job also sweeps hourly. Within a run:
  - the due rows are locked with `FOR UPDATE SKIP LOCKED`;
  - every gate runs again, with `REVALIDATE_AT_DELIVERY` against the state the item was
    scheduled in (the session limit aside, as there is no session);
  - the Timing Engine decides again for that moment;
  - an item that is still due is written to the feed, and its row is marked `sent` in the same
    transaction.
- **After detection.** A Need Detector v1 pass that changed a need (an event, or the 15-minute
  tick) runs the delivery pass at once. This keeps normal events within PERF-05's 5 minutes.
- **Redis down.** If the scheduler cannot send a `notification_delivery` run to the broker, it
  runs the delivery itself from the PostgreSQL run row (`INLINE_WHEN_BROKER_DOWN`). The run row
  and the derived IDs keep it to one delivery, including when Redis returns and the run is sent
  again (`duplicate`).
- **One pass per user at a time.** An advisory lock (`suggestion_pass:<user>`) stops the app's
  pass, a delivery run and an event's pass from delivering one topic twice.
- `GET /api/v1/notifications/scheduled` lists the schedule: pending items soonest first, then the
  latest others.

## Cancellation with STATE_CHANGED (REQ-4.16-06)

`subject_ids` lists what an item rests on: the goals and milestones, tasks, calendar events, facts,
source items and sources behind its need. Triggers from migration 0050 cancel the pending items
whose subjects change, in the same transaction as the change, whatever code path makes it:

| Change | Trigger |
|---|---|
| A goal's status changes | `goals` `AFTER UPDATE OF status` |
| A task is completed | `tasks` status becomes `done` |
| An event is cancelled | `calendar_events` status becomes `cancelled` |
| A source is disconnected | `sources.connection_status` becomes `disconnected` |
| A fact gets a new version | `fact_versions` `AFTER INSERT` |

Other ways an item is cancelled:

- a gate fails at delivery: `failed_gate` is set, for example `REVALIDATE_AT_DELIVERY`;
- its need is gone: `NEED_GONE`;
- it passed its latest useful time: `EXPIRED`;
- it was bundled into a digest: `BUNDLED`;
- a cited source item was deleted: `EVIDENCE_DELETED`, and the item is removed from
  `subject_ids`.

Every cancellation writes a `cancelled` receipt and one `notification.cancelled` outbox event
(`NotificationCancelledPayload`, aggregate `scheduled_notification`, at the item's
`row_version` after the cancel). Cancellations made in Python write them in
`notifications.schedule.cancel`. Those made in SQL by the triggers above, and by
`cancel_for_subjects` for a deleted item, write them in `cancel_scheduled_notifications`
(migration 0056), in the same statement that cancels the item. That keeps the outbox's write
order and makes the event exactly once: only an item moved from `pending` is returned, and a
cancelled item is never pending again. Its `subject_ids` are the item's subjects that changed,
and its `trace_id` is null. The badge stream does not forward cancellations: a scheduled item
that never reached the feed has nothing to withdraw there.

## Receipts (REQ-4.16-07)

`delivery_receipts` holds at most one receipt per notification, channel and status:

| Status | When |
|---|---|
| `queued` | The item is scheduled |
| `sent` | It is written to the feed |
| `delivered` | Its client first receives it: an open session's card, the feed listing or the SSE stream |
| `opened` | It is read |
| `acted` | The user accepts its suggestion |
| `cancelled` | The scheduled item is cancelled |
| `failed` | Reserved for a channel that can fail (email, M3-14) |
| `unknown` | It was sent but not delivered within 24 h |

MVP 1's `read` stays only for the rows it wrote. The receipts' foreign key to `notifications` was
dropped, because a queued or cancelled item never reaches the feed.

The hourly `notification_reconcile` job does three things:

- records `unknown` for an item sent but not delivered within 24 hours;
- archives feed items older than 14 days, which are then neither listed nor counted;
- cancels pending items past their latest useful time, and pulls the delivery job forward when an
  item is more than 5 minutes overdue (a safety net for a lost run).

## SSE (REQ-4.16-01)

`GET /api/v1/notifications/stream` sends two events:

- `notifications.badge` with the unread count;
- `notification.created` (contracts 1.8.0, `NotificationCreated`) for each new feed item: its ID,
  kind, need type and whether it interrupted.

A streamed item counts as delivered. The web client listens only to `notifications.badge`, which
also refreshes the feed.

## PERF-05

The target is: normal events in the feed within 5 minutes of their trigger, time-critical ones
within 1 minute, where the settings allow it.

| Path | Trigger to feed |
|---|---|
| An event the detector reacts to | The same worker run (detection, then delivery) |
| A scheduled item | At most one claim interval (60 s) after its time |
| A run lost to a Redis or worker restart | Sent again after `redispatch_after` (300 s), or run inline by the scheduler when the send fails |

`tests/integration/test_notifications_v1.py` measures these on the simulated clock. With
`AUTONOETIC_PERF_REAL=1` it also measures them on a real local run: the relay, the worker's
dispatch and the scheduler's loop (30 s poll, 60 s claim) on a clock that moves with the wall
clock, against real PostgreSQL and Redis. That takes about 3 minutes, so CI skips it.

Measured on 2026-12-31 on the development laptop (PostgreSQL 16 and Redis 7 in Docker):

| Run | Event: trigger to feed | Scheduled item: slot to feed |
|---|---|---|
| Simulated clock | the relay rounds of the upload, parse and detection (seconds); asserted ≤ 5 min, or ≤ 1 min when critical | 30 s: the test claims 30 s after the slot; the bound is one claim interval (60 s) |
| Real local run | 2.4 s | 51 s |

## Evaluation

`autonoetic_eval.mvp3.product_notifications` applies the policy to the Timing Engine's decisions
in the model-free replay, so the `notifications` stage and E20 are measured. The replay cannot
wait for a slot, so a `schedule_at` is admitted when its case is asked. Revalidation at delivery is
tested on the database instead.
