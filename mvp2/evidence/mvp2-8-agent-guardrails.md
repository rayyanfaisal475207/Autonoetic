# MVP2 8 — Agent guardrails (C19–C21 groundwork)

| Field | Value |
|---|---|
| Epic | MVP2 8, agent guardrails part (mvp2/README.md §8; REMAINING_WORK_PLAN §3 R8) |
| Status | Built and tested locally; the brief part of MVP2 8 is still to come |
| Code | branch `claude/rayyan-r8a-guardrails-3e462b` (from `mvp2/rayyan`): `5df4a2c` (db), `da4ece0` (agents); no CI run yet (not pushed) |
| Data | none (scripted model, synthetic tenants made by the tests) |
| Requirements | SRS REQ-4.22-08, -09, -10, -11 (partly, see Open items), -12; Test Plan TC-4.22-04, TC-4.22-05; ADR 005 |

## What was shown

- **Role registry capped at three** (`agents/roles.py`): Orchestrator (`chat_turn`), Memory agent
  (`conflict_review`) and Planning agent (`planning`), each with a fixed tool allow-list and the
  roles it may delegate to. The registry is built once from frozen specs into a read-only
  mapping; a fourth or duplicate role is refused, and nothing can add a role, tool or permission
  at runtime. The database accepts only these three role values.
- **Tool allow-lists** (`agents/policy.py`): a call outside the calling role's list, or to a tool
  the workflow did not register, raises `ToolNotAllowed`. The refusal is written to
  `agent_tool_calls`, and the run stops with status `failed` and no answer.
- **Immutable run context** (`agents/context.py`): user, data class, role, mode, purpose,
  allowed sources and configuration version are injected once from the Policy Enforcer, in a
  frozen dataclass. The stored copy (`agent_runs.run_context`, with role, mode, limits and
  configuration version) is frozen by a trigger, and a finished agent run is final. Allowed
  sources can only narrow: a call can't name another source, a tool can't return a finding from
  one, and on resume they are intersected with what is eligible then.
- **Run limits** (`agents/limits.py`), interactive / background: 12 / 20 steps, 10 / 16 model
  calls, 30 / 120 s of active time (time spent waiting for a confirmation doesn't count).
- **Delegation limits**: 3 / 4 memory delegations, 2 retrieval rounds per delegation and 2 / 3
  planning delegations. Hitting any limit ends the run with a **disclosed partial answer**
  (`partial`, with the findings so far and the reason, for example "Partial answer: the run
  reached its step limit (12 steps, interactive). It covers only what was found before the run
  stopped."), or `abstained` when nothing was found. It is never an error.
- **No canonical writes**: tools are read-only by definition (`effect="read"`; any other effect
  is refused when the tool is defined). Each tool call runs in a `READ ONLY` tenant transaction
  checked by the Policy Enforcer (consent and source eligibility). A flush guard refuses ORM
  writes and a statement guard refuses anything that isn't a plain read, including `COMMIT`,
  `SET TRANSACTION READ WRITE` and `set_config` (which could move the RLS tenant). PostgreSQL
  refuses whatever gets past them (SQLSTATE 25006). The run's own records are written by the
  store, never by an agent or a tool.
- **Durable checkpoints with resume** (`agents/store.py`): one append-only `agent_checkpoints`
  row per node, committed before the run moves on. A run paused for confirmation, or whose
  worker died, resumes in a new worker from the last completed node. A decision already made is
  not asked for again, and a tool call that was cut off runs again (safe, because tools are
  read-only). Checkpoints are deleted when the run ends, since they hold what it found.
- **Run record**: an agent run is an `agent_runs` row, so the brief pipeline's `agent_run_id`
  points at the same table. Each row has the role, mode, run context, configuration version,
  the limits that applied, `limits_used`, status, termination reason and an IDs-only decision
  trace.
- **LangGraph decision**: not added in MVP 2. See ADR 005's consequences: no MVP 2 workflow
  starts an agent; its PostgreSQL saver creates tables outside Alembic with no RLS or isolation
  coverage; and it would add `langchain-core` to the lock file. The checkpointer is
  framework-neutral and shaped like LangGraph's `BaseCheckpointSaver`, so a saver over the same
  table can plug in later.

Migration `0034_agent_runs` (`down_revision = "0029_identity"`, re-pointed when merged):

- four nullable columns on `agent_runs`;
- widened `workflow` and `status` checks, plus a shape check;
- the frozen-run trigger;
- `agent_checkpoints` and `agent_tool_calls`, both with RLS, append-only, and in the isolation
  suite.

## Tests and runs

Every model call in these tests is the scripted stub (`tests/agent_helpers.py`), never a real
model.

| Test | Covers |
|---|---|
| `tests/unit/test_agents.py` (37) | registry ceiling and immutability; allow-lists (`ToolNotAllowed`, `TOOL_NOT_REGISTERED`); delegation rules; sources never widened; write-effect tools refused; frozen context; TC-4.22-04 through a run (allow-list refusal recorded, context unchanged, finding from a foreign source refused, ungrounded claims dropped); TC-4.22-05 limit matrix (6 limits × 2 modes) with disclosed partial answers; per-delegation retrieval rounds; model failure; confirmation pause and resume; declined confirmation; other user can't resume; revoked source and withdrawn consent on resume; crash and resume |
| `tests/integration/test_agents.py` (29) | TC-4.22-04 on PostgreSQL: `ToolNotAllowed` recorded in `agent_tool_calls` and `agent_runs`; eight kinds of write refused with nothing written (ORM insert, `INSERT`, `INSERT` inside `WITH`, `UPDATE facts`, `DELETE`, `SET TRANSACTION READ WRITE`, `COMMIT`, `set_config` tenant switch); read-only session reads only the user's rows; stored context, role, mode, limits and configuration version can't be changed, even by the owner; finished run is final; pipeline runs unaffected. TC-4.22-05 on PostgreSQL: limit matrix (12 runs) with recorded reason, `limits_used`, trace and checkpoints dropped; paused run resumed by a restarted worker; crashed run resumed from its durable checkpoint (no repeated decision); two workers can't resume one checkpoint; excluded source dropped on resume; checkpoints and tool calls append-only |
| `tests/integration/test_isolation.py` | `agent_checkpoints` and `agent_tool_calls` fail closed with no tenant; `test_agent_runs_checkpoints_and_tool_calls_never_cross_users` (B sees nothing of A's run, can't attach a checkpoint or tool call to it, can't resume it) |
| `tests/integration/test_agent_runs_migration.py` | 0034 on MVP 1-shaped runs: every value kept, the rows read as pipeline runs, a running extraction run still finishes, `paused` refused for a pipeline run |

Gate results on this branch (local, 2026-12-13, before push; no CI run yet):

| Check | Result |
|---|---|
| `ruff check`, `ruff format --check` (five packages), cypher lint | passed |
| mypy: backend, contracts, mock providers, world generator, eval | no issues |
| `pytest`: backend / contracts / mock providers / world generator / eval | 529 / 102 / 62 / 249 / 76 passed |
| `pytest -m integration` in `services/backend` | 552 passed, 1 error: `test_drive.py::test_picked_files_are_fetched_exported_and_parsed_like_uploads` failed in its fixture with argon2 `Memory allocation error` while other suites shared the PC; `test_drive.py` re-run alone: 39 passed |
| Contract schema `--check`, OpenAPI `--check` | up to date |
| `pytest -m integration` in `eval` | **not completed**: cut off when the disk filled; re-run by the coordinator on the merged `mvp2/rayyan` branch |

`requirements.txt` and `uv.lock` are unchanged (no dependency added).

## Metrics against targets

| Target (REQ-4.22-10) | Interactive | Background | Test |
|---|---|---|---|
| Steps | 12 | 20 | `STEP_LIMIT` scenario, both modes |
| Model calls | 10 | 16 | `MODEL_CALL_LIMIT` |
| Wall clock (active) | 30 s | 120 s | `WALL_CLOCK_LIMIT` |
| Memory delegations | 3 | 4 | `MEMORY_DELEGATION_LIMIT` |
| Retrieval rounds per delegation | 2 | 2 | `RETRIEVAL_ROUND_LIMIT`, plus reset per delegation |
| Planning delegations | 2 | 3 | `PLANNING_DELEGATION_LIMIT` |

Each limit allows exactly its value, and the next attempt ends the run with `partial` and the
limit's reason code.

## Found and fixed

- The registration flow gives every user an uploads source as well as their connected one, so
  a run's allowed sources are what the caller narrows them to. The tests narrow explicitly.
- A tool session is scoped by RLS to the user, not to the run's sources. Tools must read only
  `call.source_ids`, and the runner refuses any finding whose source is outside them.

## Open items

- **Brief part of R8**: the brief pipeline records its run through `start_run`/`finish_run`
  (workflow `meeting_brief`, which 0035 must add to `agent_runs_workflow_check`, keeping 0034's
  values) and references it as `agent_run_id`. It uses the same `RunLimits`/`RunBudget` without
  an agent.
- **REQ-4.22-11 in full** belongs to the first workflow that introduces an agent. It must:
  revalidate each output's evidence with `retrieval_eligible` before showing it, as the answer
  pipeline does (deleting a single item while a run is paused is not caught by the source-level
  check); return superseded or deleted items only for history requests, labelled; and run the
  prompt-injection suite (TC-SAFE-01) through it.
- **Wall clock**: checked between nodes, so one blocking call can overrun by its own length; the
  gateway's timeouts bound it.
- **LangGraph**: add it, pinned and licence-checked, with a saver over `agent_checkpoints` when
  a workflow first needs graph features.
- Tracker row in README §16 is left to the coordinator.
