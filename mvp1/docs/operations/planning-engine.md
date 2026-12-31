# Planning engine v1 (MVP3 M3-06)

| Field | Value |
|---|---|
| Requirements | REQ-4.13-06 to REQ-4.13-10, REQ-4.14-05 (only active observations) |
| Design | SDS 4.3.6 (work-session scheduling), 4.1.11 (C21, C22) |
| Tests | TC-4.13-03 (property-based), TC-4.13-04: `services/backend/tests/unit/test_planning.py` |
| Code | `services/backend/autonoetic/planning/` |
| Configuration | `config/planning/planning-v1.yaml` (`AUTONOETIC_PLANNING_CONFIG` overrides the path) |
| Storage | none: the engine is pure. No migration, so `0044_planning` is not used |
| Evaluation | E22, `eval/autonoetic_eval/mvp3/product_planning.py` |

The planning engine is the deterministic planner behind the Planning Agent (M3-08). It is a set
of pure functions:

- no model call;
- no database access;
- no clock: the request's `now` is the only time it knows.

The same request gives the same plan, whatever order its lists are in (QUAL-06).

## How M3-08 uses it

1. Read the user's current state and build a `PlanningRequest` (`planning/model.py`):
   - goals with their milestones (`GoalInput`, `MilestoneInput`);
   - the busy blocks from free/busy, quiet hours and the time zone;
   - `behaviour.service.scheduling_observations(session)`;
   - the stated work times (`user_profiles.preferred_work_times` or `behaviour.service.preferences`);
   - `parts_of_day` from the behaviour configuration.
   Accepted sessions of earlier plans go in as busy blocks.
2. Call `planning.scheduler.plan(request)`. It returns a `PlanResult` with:
   - the best plan and a runner-up;
   - the losing factors;
   - each goal's slack;
   - what was left out, and why.
3. Check it with `planning.check.violations(request, result.best.sessions)`. The list must be
   empty; the property tests hold it to 0.
4. Store `planning.proposal.to_proposal(result, proposal_id=, trigger=, generated_at=)`, a
   `PlanProposal` v1. M3-08 owns `plan_proposals`, `plan_sessions` and their migration.
5. Show each session with `planning.proposal.explain(session)`. The sentences are fixed, one
   per reason code, from the configuration.

What M3-08 must supply for each goal:

- **Evidence.** `GoalInput.evidence_ids` is what every session cites. For an extracted goal it
  is the goal's evidence. For a goal the user stated, it is the `goal_events` ID of the
  confirmation. A milestone with nothing to cite is left out (`NO_EVIDENCE`), because
  `PlanSession` needs an evidence ID (REQ-4.13-09).
- **Deadlines.** `Deadline` values with `recorded_at` and `superseded`. A date-only deadline
  ends at the end of that local day.
- **Done hours.** `MilestoneInput.done_hours` holds the hours already reported at
  checkpoints.

## The rules

### Current state only (REQ-4.13-06)

- **Goals.** Only `active` goals are planned. Completed, changed, abandoned, draft and paused
  goals are left out, each with a reason (`GOAL_COMPLETED`, ...).
- **Milestones.** Only `planned` and `in_progress` milestones are planned.
  - Done, skipped and obsolete ones meet a dependency, as does an open one with no effort left.
  - A `proposed` milestone (not yet confirmed) blocks whatever depends on it.
  - So do a milestone without an estimate, an unknown one, one in a goal that is not active,
    and a cycle (M3-05 refuses cycles; this is a safeguard).
- **Deadlines.** A superseded deadline is never read. Of the current ones, the latest recorded
  wins. A milestone is due by its own deadline or its goal's, whichever is earlier.

### Remaining effort, available time and slack (REQ-4.13-07)

- **Remaining effort** = the estimate × the observed ratio − the done hours, rounded up to the
  15-minute slot.
  - The ratio comes from an active `session_duration_calibration` observation: the goal's own,
    then its project's, then the user's.
  - It is clamped to [0.5, 2.0].
- **Available time** = the time from now to the deadline, minus quiet hours, minus busy blocks.
  When planning hours are given, only the time inside them counts.
- **Slack** = available − remaining. A goal whose slack is under 25 % of its remaining effort
  is at risk, and its sessions carry `DEADLINE_RISK`.

### Placement (REQ-4.13-08)

Milestones are placed earliest-deadline-first, in DAG order:

- A milestone waits until everything it depends on is placed.
- Of the ready ones, the one with the earliest effective deadline goes next. The effective
  deadline is the milestone's own, or the earliest deadline of anything that depends on it,
  whichever comes first.

Each milestone's sessions:

- start on the 15-minute local grid, after its dependencies' last session and before its
  deadline;
- last 45–120 minutes;
- are at most 2 per goal per local day;
- never cross local midnight;
- are never in busy or quiet time;
- keep at least 15 minutes from every busy block and every other session.

Session lengths follow three rules:

- A remainder shorter than 45 minutes is never left over: 130 minutes is split 85 + 45.
- A remainder under 45 minutes still gets one 45-minute session.
- Where one long session would waste the rest of a window, two shorter ones are placed. In
  20:00–22:30, that is 90 + 45 instead of 120.

Quiet hours, planning hours and local days are read in the user's zone. At a DST change the
engine leans to the safe side:

- a quiet window starts at the earlier reading of an ambiguous or missing wall-clock time and
  ends at the later one;
- planning hours do the opposite.

The checker reads quiet hours with the Timing Engine's own rule, minute by minute.

The engine places work up to the latest deadline, at most 90 days ahead, so it can judge
feasibility. It proposes only the sessions inside the request's horizon.

### Best plan and runner-up

There is one plan per strategy. All are earliest-deadline-first:

| Strategy | Free time tried first |
|---|---|
| `preferred_first` | the preferred work window, then any free time |
| `earliest` | the first free time |
| `spread` | one session per goal per day, then up to 2 |

The preferred window comes from the user's stated work times. Without them, it comes from
active `preferred_work_window` observations about the user, the goal or its project.

Plans are ranked in this order:

1. fewest hours left unplaced before deadlines;
2. the weighted sum of `preferred_share` (0.5), `deadline_margin` (0.3) and `spread` (0.2);
3. the strategy order.

The runner-up is the next plan that differs from the best. `losing_factors` holds the
runner-up's factors minus the best plan's. That is what "Why not X" (M3-08) explains.

### Reason codes and evidence (REQ-4.13-09)

Every session carries `EARLIEST_DEADLINE` and `FREE_TIME`. It may also carry:

- `DEADLINE_RISK`;
- `PREFERRED_WINDOW`, with the observation's ID;
- `STATED_WORK_TIME`;
- `EFFORT_CALIBRATED`, with the observation's ID;
- `AFTER_DEPENDENCY`.

Its evidence IDs are those of the goal, the milestone and their current deadlines.

### Infeasible milestones (REQ-4.13-10)

A milestone that cannot be fully placed before its deadline is reported with:

- the remaining, placed and available hours;
- the shortfall (remaining − placed);
- the options `extend`, `reduce_scope` and `defer_other`.

The reason is one of:

- `NOT_ENOUGH_TIME`;
- `OVERDUE`: the deadline has passed. It is never treated as completion (REQ-4.13-13);
- `DEPENDENCY_SHORTFALL`: something it depends on is short, so it is not placed.

Two cases are listed as `unscheduled` instead, not as infeasible:

- work with no deadline;
- work with a deadline past the 90-day lookahead.

## Not here

- **Cross-goal conflicts and drift check-ins** (REQ-4.13-14, -15) are M3-09's
  (`planning/drift.py`, [goal-drift.md](goal-drift.md)), on the same `planning.availability`
  and `planning.state`.
- **Triggers, proposals storage, accept/edit/reject, and the calendar step** are M3-08's.

## Values to approve

These are PROPOSED in `planning-v1.yaml`:

- the 15-minute slot grid;
- the 90-day lookahead;
- the calibration parameter name `ratio` and its [0.5, 2.0] clamp. M3-07 has no rule producing
  `session_duration_calibration` yet;
- the 25 % deadline-risk threshold;
- the three strategies and the scoring weights;
- the wording of the reason sentences.

The SRS values are kept as given (P in the SRS): 45–120 minutes, 2 per goal per day, and at
least 15 minutes of buffer. The engine applies the buffer to busy events as well as to other
sessions.
