# Planning Agent and plan proposals (MVP3 M3-08)

| Field | Value |
|---|---|
| Requirements | REQ-4.13-03, -05, -08 to -11, -16, -17; REQ-4.22-08 to -13; BR-02 |
| Design | SDS 4.1.11 (C21, C22), 6.5 (agents), 6.6 (confirmation lifetime); ADR 005; WORK_PLAN D-03 |
| Tests | TC-4.13-05, TC-4.22-04 and -05 for the planning role, TC-SAFE-01 through the agent: `services/backend/tests/integration/test_plans.py`; units in `tests/unit/test_plans.py` |
| Code | `services/backend/autonoetic/plans/`, `autonoetic/agents/graph_saver.py`, `autonoetic/api/routes_plans.py` |
| Configuration | `config/planning/agent-v1.yaml` (`AUTONOETIC_PLANNING_AGENT_CONFIG` overrides the path); the engine's `config/planning/planning-v1.yaml` |
| Storage | migration `0047_plans`: `plan_proposals`, `plan_sessions`, `plan_triggers` (RLS, forward-only) |

The Planning Agent is the `planning` role of `agents/roles.py` wired into a LangGraph workflow. ADR 005
adds an agent only where a workflow needs branching, approvals or resumption; planning needs all
three. Its steps are known, so they are fixed nodes; the only model call proposes milestones.

## The workflow

```
START → propose ─┬─ no plan, a limit, a refusal ─────────────→ END
                 └→ milestones ─┬─ nothing to decide, a limit → END
                                └→ await_decision ⟲ (one interrupt per decision) → END
```

- **propose**: the role's three tools, each through the agent policy gate (allow-list, sources
  inside the immutable run context, a read-only tenant session with the write guards):
  - `read_commitments`: goals and milestones;
  - `read_calendar_window`: busy time from the planning-eligible calendar sources, the sessions
    already accepted (as busy), quiet hours, scheduling observations and stated work times;
  - `draft_plan`: M3-06's engine, then its hard-constraint checker on the best plan and the
    runner-up.

  A break in the best plan stores nothing (`HARD_CONSTRAINT_VIOLATION`). A break in the
  runner-up drops the runner-up. The workflow, never a tool, stores the plan as `proposed`; an
  undecided older plan becomes `superseded`.
- **milestones**: for active goals with no live milestone (up to `max_goals_per_run`), one call
  on the `planning` route (prompt `planning-milestones` v1). Rules:
  - the goal's text is sent as data, with flagged spans removed;
  - the answer must match a closed schema;
  - flagged drafts are dropped;
  - M3-05 validates and stores the rest as `proposed`.

  Without a real model on the `planning` route (the default stub), this node does nothing.
- **await_decision**: `interrupt` with code `PLAN_DECISION`. The API records each decision, then
  resumes the run. The run ends when no session is undecided, or when the plan expired, was
  superseded or was removed.

Checkpoints go to `agent_checkpoints` through `AgentCheckpointSaver`:

- one LangGraph thread per `agent_runs` row;
- each saver is bound to one user's tenant transaction;
- a checkpoint must follow the latest stored one, so a second worker is refused
  (`CHECKPOINT_CONFLICT`);
- `durability="sync"`, so a worker that dies resumes from the last finished node.

Any new `PlanningAgent` instance resumes any run.

Limits are the agent limits of the run's mode (interactive for "Plan my week", background for
the rest). A limit ends the run `partial` with its reason and keeps what was already stored. A
guardrail refusal ends it `failed`.

## What the agent never does

| Never | How it is held |
|---|---|
| completes a goal or milestone | no tool writes; milestones are only proposed (M3-05's `propose`, actor `agent`) |
| schedules a session | only `POST …/accept` (the user) makes a session `scheduled`; the database refuses `scheduled` without a decision |
| schedules into quiet or busy time | the engine plans around both; its checker must find nothing before the plan is stored |
| writes to a provider | the calendar add records a draft only (`provider_write: false`, D-03) |
| follows text in a goal or event | goal text reaches the model redacted, as data; event titles never reach it |

## API

| Route | Does |
|---|---|
| `POST /api/v1/plans` | "Plan my week": runs the agent now, returns the run's status and the plan |
| `GET /api/v1/plans`, `GET /api/v1/plans/{id}` | plans with their sessions as they stand |
| `POST /api/v1/plans/{id}/sessions/{sid}/accept` | accept; with `start` and `end`, accept at the user's own times (an edit) |
| `POST /api/v1/plans/{id}/sessions/{sid}/reject` | reject |
| `POST /api/v1/plans/{id}/sessions/{sid}/calendar` | the separate calendar-add step: a draft, no provider write |
| `GET /api/v1/plans/{id}/why-not` | why not the runner-up, from the recorded losing factors in fixed sentences |

An edit must:

- stay inside the plan's week;
- be in the future;
- be at most 12 hours long;
- not overlap another session.

Errors: 409 `ALREADY_DECIDED`, `PLAN_EXPIRED`, `PLAN_CLOSED`, `SESSION_OVERLAP` or
`SESSION_NOT_ACCEPTED`; 422 for a bad edit.

## Triggers

| Trigger | Source | Mode |
|---|---|---|
| weekly window | `weekly_planning` job | background |
| daily check | `daily_check` job (off by default; skipped when the last plan is under 20 h old) | background |
| deadline change | `milestone.changed` / `task.changed` with `due_changed` (task linked to a goal or milestone); a goal's target date | background |
| goal needs | `plans.requests.goal_need`, called by M3-09 for each detected `goal_stalled`, `missing_milestone` or `schedule_conflict` need that is not check-in only | background |
| ≥ 2 h newly free within 48 h | `source_item.*` of a calendar item, against the busy basis of the last plan | background |
| "Plan my week" | `POST /plans` | interactive |

Event triggers record a `plan_triggers` row (one per deduplication key) and pull the user's
`plan_upkeep` job forward by `event_debounce_s`, so a burst of changes makes one plan. Within
`min_replan_interval_s` of the last plan they wait.

`plan_upkeep` also:

- expires undecided plans (30 min interactive, 24 h background; SDS 6.6);
- opens the session-end checkpoint of accepted sessions that ended;
- resumes paused runs whose plan closed, and runs left `running` more than 10 minutes.

## Deletion

- `goals.cleanup` removes plans that cite deleted evidence or a removed goal (sessions go by
  cascade).
- The deletion service counts any plan left as residue.
