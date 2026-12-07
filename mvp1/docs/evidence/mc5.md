# Evidence — MC5 Insight feed, notifications and suggestion stage records

| Field | Value |
|---|---|
| Epic | MC5 — Insight feed, notifications and suggestion stage records (mvp1/README.md §7, Phase 4) |
| Lane | E/I |
| SRS | REQ-4.16-01, REQ-4.16-05, REQ-4.16-11, REQ-4.15-17 |
| Status | **Done.** Each suggestion pass records its needs, candidates and timing decisions, linked by IDs to each other and to the pass's run. A delivered suggestion becomes one in-app feed item with delivery and read receipts. The header badge follows a Server-Sent Events stream. Snoozes hold back one item, a topic or a kind until they end, and the need is then gated again. Deleting evidence redacts the feed item and leaves no residue (E12 still 0). |
| Recorded | 2026-12-07 |
| Final commit verified | `00ccb5e` |

## What was delivered

| Commit | Module |
|---|---|
| `f98e977` | **Tables** (REQ-4.15-17, REQ-4.16-01, -05, -11). Migration 0023 (after MC4's 0022) adds:<br>• `need_predictions`: need type, topic, state hash, score inputs, evidence as IDs only, due time, status `detected` or `withdrawn`.<br>• `suggestion_candidates`: score, components and the first gate failed. A check enforces that the status is `suppressed` exactly when a gate is set.<br>• `timing_decisions`: `deliver_now` or `suppress`, the reason, and the suggestion delivered. A check enforces that a suggestion is linked exactly when the decision is `deliver_now`.<br>• `notifications`: in-app only; unique per suggestion.<br>• `delivery_receipts`: `delivered`, then `read`.<br>• `snoozes`: scope `item`, `topic` or `need_type`, an end time, and `cancelled_at`.<br>All six tables are under RLS with the synthetic-only evaluator policy. The application role has only the privileges each table needs. |
| `efc96b2` | **Stage records.** Every pass writes:<br>• one need prediction per detected need, linked to the pass's `suggestion` run;<br>• one candidate per need, with its score, components and first failed gate (`eligible`, `suppressed` or `below_threshold`);<br>• one timing decision per candidate: `shown` for the delivered one; `gate`, `low_score` or `lower_rank` for the rest.<br>Deleting a source item empties the evidence of every need that cites it and marks the need `withdrawn`. The E12 residue count includes these records. |
| `db0325d` | **API.**<br>• `GET /notifications`: the feed, newest first, at most 50, with the unread count.<br>• `POST /notifications/{id}/read`: idempotent; a read item stays read, and a second call records no second receipt.<br>• `POST /notifications/read-all`.<br>• `GET /notifications/stream`: sends `notifications.badge` with the unread count on open and whenever the count changes, otherwise a keep-alive. The server closes it after 55 s, and EventSource reconnects.<br>• `GET`, `POST` and `DELETE /snoozes`.<br>A feed item's ID is `uuid5` of its suggestion's ID, so a retried delivery never adds a second item. Snoozes are checked in the duplicate gate. An item snooze must name an existing source item of the user's (404 otherwise), and a need-type snooze must name a known type (422 otherwise). Withdrawing a suggestion redacts its feed item: the title becomes "Withdrawn insight" and the body the withdrawal reason. Deleting an item removes its snoozes. The new SSE event is in the contracts (1.3.0 schemas regenerated). |
| `b719375` | **Cited items.** Each live feed item lists the active source items its card cites, which are the targets of an item snooze. A withdrawn item lists none. |
| `00ccb5e` | **Web.**<br>• **Insights** page: the feed with New/Read/Withdrawn, Mark as read, and Mark all as read.<br>• Snooze menu: one cited item, this topic, or the whole kind; for 1 day, 3 days or 1 week.<br>• Snoozed list: active snoozes, each with End snooze.<br>• Header bell: links to the feed. Its accessible name gives the unread count from the badge stream ("Insights, 2 unread").<br>• Wireframe §7a added. |

## Done-when (§7) and verification

| Criterion | Result |
|---|---|
| Each stage writes its own record, linked by IDs | `test_suggestions` (`stages` helper):<br>• a delivered pass is `[(deadline_at_risk, eligible, no gate, deliver_now, shown, linked suggestion)]`;<br>• an unauthorized source or a conflict gives `suppressed` with gate `authorization` or `conflict`, and `suppress`;<br>• every row links to the pass's run. |
| The badge updates over SSE in Playwright | `e2e/insights.spec.ts` mocks the stream as `text/event-stream`. The bell starts at "Insights, none unread". After a delivery, the next badge event makes it "Insights, 1 unread" without a reload. Mark as read takes it back to none. axe reports no violations on the feed or the open snooze menu. Integration test `test_a_delivered_card_reaches_the_feed_with_a_live_badge_and_read_state` reads the real stream: 0, then 1 after delivery, then 0 after read. |
| A snoozed topic stays silent until its end and is then gated again | `test_a_snoozed_type_topic_or_item_stays_silent_until_its_end_then_is_gated_again`:<br>• a need-type snooze, a topic snooze and an item snooze each give `duplicate`, with candidate gate `duplicate` recorded three times;<br>• a cancelled snooze leaves the active list;<br>• after the clock passes every end, the same need passes every gate and is shown, with a fresh `deliver_now` record. |
| Notification text is redacted after its evidence is deleted (E12 still 0) | The deletion test checks:<br>• the feed item is `withdrawn`, "Withdrawn insight", with no source text and no cited items;<br>• the item's snooze is gone;<br>• need records keep no reference to the item;<br>• the deletion request is verified with residue 0.<br>`suggestion_residue` counts suggestion evidence, need records and item snoozes. |
| Isolation covers the new tables and routes | The six tables are in the empty-for-another-tenant list. The OpenAPI-generated route sweep gets a foreign `notification_id` and `snooze_id`: read and DELETE are 404 for another user's IDs. Afterwards the other user's item is still unread and their snooze still active. |
| Tests | Backend: **204** unit; **293** integration (2 new MC5 tests, plus assertions added to 4 suggestion tests and the isolation suite), all on the branch rebased onto MC4.<br>Web: lint, type check, build, **75** unit (4 new); Playwright **27 passed** (1 new) with axe.<br>Eval: **22** unit, **4** integration (E12 deletion residue still 0). |

## Decisions and differences from the plan

- **Snoozes act through the duplicate gate.** A snoozed need is "nothing new to show" until the snooze ends. Its candidate is recorded as `suppressed` by `duplicate`, so the stage records say why it was silent. A snooze is never deleted when it ends: `until` and `cancelled_at` keep its history. Only deleting the snoozed item removes it.
- **One extra commit, `feat(api): name the source items behind each feed item`.** It is not in the plan's four messages. The item snooze needs a source item to target, and a feed item did not say which items its card rests on.
- **The badge stream polls the database every 2 s** for that user's unread count, and it closes after 55 s. MVP 1 has one API process, so a polling loop is simpler than a pub/sub channel. EventSource reconnects on its own, and the web keeps the last count.
- **The per-suggestion "Not now" stays as it was** (feedback that snoozes the one card for a day). Scoped snoozes are added next to it in the feed.

## Still open

- Notifications are in-app only. Push and email channels are MVP 2 (REQ-4.16-11's other channels).
- MC6 can count badge streams and feed reads in its metrics.
