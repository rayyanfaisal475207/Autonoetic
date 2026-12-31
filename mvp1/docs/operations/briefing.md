# Daily briefing and commitment tracking (MVP 3 M3-18)

Covers REQ-4.19-01 (daily briefing), REQ-4.19-04 (commitments linked to goals and projects, status from evidence), REQ-4.19-05 (reminders only through the gates) and SAFE-06. Tested by TC-4.19-02 and the briefing steps of TC-4.19-01 (`tests/integration/test_briefing_commitments.py`, `tests/unit/test_briefing_compose.py`). Catch-up is MVP 4 and weekly reflection MVP 5 (decision D-01), so TC-4.19-01's other steps are not run here. Migration `0053_briefing_commitments` (number provisional). Values: `config/briefing/briefing-v1.yaml` (PROPOSED).

Both workflows are demonstrations (BR-11): the API marks them `demonstration: true` and the screens say so.

| Part | Where |
|---|---|
| Composing the briefing (pure: no database, no model) | `autonoetic/briefing/compose.py` |
| What it reads | `autonoetic/briefing/gather.py` |
| Storing, delivering, the scheduled job, deletion | `autonoetic/briefing/service.py` |
| Config | `autonoetic/briefing/config.py`, `config/briefing/briefing-v1.yaml` |
| Status from evidence and links | `autonoetic/commitments/evidence.py` |
| Routes | `api/routes_briefing.py`, `api/routes_commitments.py` |
| Screens | `apps/web/src/components/briefing/`, `apps/web/src/components/commitments/` |

## The briefing

The `daily_briefing` job (M3-01, `config/scheduling/schedules-v1.yaml`) runs once a day at the user's briefing time, 08:00 local unless they change it (`PUT /briefing/settings`). A late run is still made within the 2-hour misfire grace. `POST /briefing` makes one on demand at any time.

| Section | What it holds |
|---|---|
| Schedule | today's events from a connected calendar, not cancelled, in the user's time zone |
| Priorities | at most `max_priorities` (3) active goals: by priority, then the nearest of the next open milestone's due date and the goal's target date, then title |
| Deadlines | open tasks, open milestones, goal target dates and the user's own commitments due within `deadline_days` (3) local days, overdue ones included and marked |
| Commitments | open commitments due within `commitment_days` (7) or undated, the user's own and those awaited from others, and those with an owner still unclear |
| Conflicts | facts with competing values waiting for review, and today's overlapping events |
| Focus | the top priority (its next milestone when it has one), with the longest free block of the rest of today's working hours (`work_day`), if one of at least `min_focus_minutes` exists and a calendar is connected |

Every item cites the records it rests on (calendar events, goals, milestones, tasks, commitments, conflicts, evidence). An item that can't be cited is left out. Each section has at most `max_items` (5) items. Only evidence whose source item is active is used.

**No calendar connected.** A user with no connected `gcal_calendar` source and no connected source holding calendar events gets a briefing of `scope` `goals_only`: the priorities only, with a disclosure that starts "No calendar is connected, so this briefing lists your goals only."

**Delivery.** A scheduled briefing is stored once a day per user (its ID is derived from the user and the local date, so a repeated run is a no-op) and delivered as an in-app feed item: `kind` and `need_type` `daily_briefing`, `topic_key` `briefing:{date}`, title "Your daily briefing", a body of counts only, `interrupt` false. It doesn't count against the insight budget. An on-demand briefing is stored but not delivered.

**Mode Off.** With notification mode `off` the scheduled job stores and delivers nothing (`skipped:mode_off`). On demand still works: the user asked.

**Deletion.** Deleting a source item deletes every briefing that cites it (`forget_item`), and the deletion coordinator's residue check counts what's left (E12).

## Commitments

Commitments keep MVP 2's controls: confirming the owner and due date, Not mine, and the status. Two are added:

* **Links**: `PUT /commitments/{id}/links` links a commitment to one of the user's goals, a project (an active entity of type `project`) and a task. A task resting on a goal links that goal too, unless another is given.
* **Delete**: `DELETE /commitments/{id}` rejects the commitment's confirmation, so it is no longer listed, briefed or reminded of. Pending proposals about it are rejected with `user_deleted`.

**Status from evidence.** An open commitment becomes done, with `status_set_by` `evidence`, when:

| Evidence | `status_evidence` | When |
|---|---|---|
| a linked task is completed | `task_completed` | the task's completion (`tasks/hooks.py`), or at linking if the task is already done |
| a reply the user sent | `reply_sent` | a message labelled SENT in the same thread and source, after the message the commitment was extracted from; only for the user's own commitments (state `mine`) |

The user's own mark is `user_mark`. A status the user set is never changed by evidence. Each change is audited (`commitment.status_from_evidence`, actor `system`).

**Reminders** stay those of MVP 2 (`commitment_due`, through the gates): none for an owner not confirmed as the user, none for a commitment awaited from someone else, and nobody else is ever contacted (TC-4.19-02).

## Evaluation

The MVP 3 evaluation has no stage for these workflows (`eval/autonoetic_eval/mvp3/stages.py`), so none is wired.
