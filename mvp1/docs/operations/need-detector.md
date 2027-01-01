# Need Detector v1 (MVP3 M3-10)

| Field | Value |
|---|---|
| Requirements | REQ-4.15-01 to REQ-4.15-04, the need part of REQ-4.15-11, REQ-4.12-01 (background briefs) |
| Code | `services/backend/autonoetic/suggestions/needs/`, selected in `suggestions/detector.py` (`Detection`) |
| Schema | migration `0039_need_detector_v1` (columns of `need_predictions`; workflow `need_detection` in `agent_runs`) |
| Configuration | `config/proactive/needs-v1.yaml` (path `AUTONOETIC_NEEDS_CONFIG`); every value is provisional until the Configuration Freeze |
| Setting | `AUTONOETIC_NEED_DETECTOR`: `v1` (default since M3-26) or `v0` |
| Tests | `tests/unit/test_need_detector.py` (rules at their thresholds, TC-4.15-05), `tests/integration/test_need_detector.py` (Neo4j on and off) |

## Choosing the version

With `v0`, nothing in this document happens: no record, no event consumer, and the hourly job ends with the outcome `detector_v0`. `v1` is the default since the M3-26 release candidate, when the whole pipeline became available (REQ-4.15-13; see [pipeline-defaults.md](pipeline-defaults.md)); `v0` stays selectable to reproduce runs recorded with it. Set the same value for the API, the worker, the graph worker and the maintenance worker (`infra/compose/compose.yaml` does).

## The rules

| Need type | Fires when | Holds until |
|---|---|---|
| `meeting_prep_due` | a timed event starts within 24 h, has another participant or a linked project, and its brief has not been viewed | the event starts |
| `deadline_at_risk` | a stated deadline is within 72 h | the deadline |
| `commitment_due` | a commitment the user confirmed as their own is due within 48 h | the due time |
| `deadline_changed` | a new version moved a deadline (`has_deadline`, `due_date`, or the date of an exam or review, `event_time`) by a day or more. It cites the current version only; the earlier version and both dates are kept in the need's state | 7 days, or the deadline if sooner |
| `contradiction_detected` | an open conflict concerns something an event in the next 7 days, or an active goal, depends on | the event starts |
| `catchup_due` | the user is back after 3 days or more (REQ-4.19-02), whether or not anything changed: the subjects are the sources that changed (at most 7, none deleted), or with no change the sources it looked at, and the state names the `catchup_shell` template ("Nothing important changed.") | 24 hours; recorded only, never a card |
| `goal_stalled`, `missing_milestone`, `schedule_conflict` | no rule yet: M3-09 registers them (`needs/goals.py`) | – |

"Suggest now" looks further ahead (7 days for meetings, 14 for the others with a window). A need found only that way carries `BEYOND_LEAD_WINDOW`.

People and projects come from the graph through `retrieval.graph.neighbours`, so the needs are the same with Neo4j on, off or down. A project that only the title names has entity confidence 0.6 at most, so a meeting with no other link is `uncertain`.

## Confidence and evidence

`need_confidence = rule strength × evidence confidence × entity confidence`. At 0.6 or more the need is `detected`; from 0.4 it is `uncertain` (an in-app insight at most); below that it is recorded as `no_need`.

One actionable signal from an authoritative source is enough. Otherwise two signals of different origins are needed. Signals with the same origin, such as two summaries of one email, count once.

## Records

One record per topic is open at a time. A pass that finds nothing new writes nothing. When the state behind a need changes, the old record is closed (`resolved`, or `expired` past its validity) and a new one opens with a `need.detected` event. Deleting a source withdraws the needs it supported and removes their evidence.

## Triggers

* the hourly `need_detection` job (see [scheduled-jobs.md](scheduled-jobs.md)), which runs every rule;
* calendar, fact, conflict, goal and plan events, which run only the rules they can affect (`needs/triggers.py`). With the graph on, a change that the graph holds is looked at on queue `graph`, right after its projection, because the rules read the graph;
* "Suggest now".

Commitments have no change event, so a change to one is seen at the next tick or "Suggest now".
