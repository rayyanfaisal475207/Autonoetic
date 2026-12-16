# MVP2 8 — Meeting briefs (C17, C18; brief part of R8)

| Field | Value |
|---|---|
| Epic | MVP2 8, brief part (mvp2/README.md §8 MVP2 8, steps 1–12; REMAINING_WORK_PLAN §3 R8) |
| Status | Built and tested locally with the scripted model; E21 on the real model is Z4's |
| Code | branch `worktree-agent-a4e3856bf86896d8c` (from `mvp2/rayyan` at `7e9e98f`): `7802312` (db), `a7eb944` (resolution, window, slots), `444eaba` (changes, commitments, questions), `1f13aad` (generation, grounding, template, API), `236c1aa` (change trigger, outdated), `64cd11f` (T−2 h delivery), `36abe0b` (web), `c8a7a23` (E21 adapter); not pushed, no CI run yet |
| Data | none (scripted model `briefs/scripted.py`, synthetic tenants made by the tests) |
| Requirements | SRS REQ-4.12-01 to -17, REQ-4.7-16, REQ-4.22-08 to -12 (pipeline side), SEC-08; Test Plan TC-4.12-01 to -06, TC-4.7-07, TC-4.22-04, TC-4.22-05, TC-SEC-03, TC-SEC-05 |

## What was shown

- **Typed pipeline, steps 1–12** (`autonoetic/briefs/`), run as a `meeting_brief` record in
  `agent_runs` under R8a's `RunBudget` (interactive 12 steps / 10 model calls / 30 s, background
  20 / 16 / 120 s) with no agent: authorize (Policy Enforcer context, sources allowed for
  `planning`), resolve the meeting and its project (keywords, `works_on` with two participants,
  from usable sources only), choose the window (series' previous occurrence, latest overlapping
  meeting on the project, else 30 days), retrieve slots (purpose, participants, project state,
  deadlines, linked documents), changes (fact versions before → after, new document versions),
  open commitments, contradiction and owner questions, sufficiency, generate, ground, store,
  deliver, feedback.
- **The model writes only** the purpose, talking points and an optional narrative; every
  structured section comes from the slots. **Grounding** drops unsupported items, retries once,
  then keeps only the structured sections (`structured_only`). A gateway failure or a limit
  reached gives the **template brief** (`template`); too little evidence gives a **minimal
  brief** with the explicit gaps (`minimal`).
- **Schema validator**: every item needs at least one evidence ID, except a `missing_evidence`
  question (the contract, plus a deferred database trigger on `brief_items`). Evidence must come
  from the slots (an invented ID is refused), and `retrieval_eligible` is checked again on store
  and on every read: an item whose source is no longer allowed is hidden and the brief is
  marked outdated (`evidence_unavailable`). Participants carry only a cited role from recorded
  relationships; a free-form person summary is unsupported and dropped.
- **Missing access** always lists what was not used: unconnected Drive or Gmail, disconnected,
  excluded or not-allowed sources, and up to five unselected Gmail labels by name.
- **Triggers**: manual "Prepare me" (`POST /briefs`); **background** (hourly `BriefSchedule`:
  meetings in the next 24 h with another participant and no viewed brief); **change** (a new
  document version or new evidence within 72 h of the meeting, run by the `brief_refresher`
  consumer after extraction) remakes the brief and marks the old one `outdated` with
  `replaced_by`.
- **Outdated on correction and undo (TC-4.7-07)**: briefs are registered on R4's dependents
  hook (`world_state.dependents`, name `briefs`), so a correction, undo, superseding value or
  deletion of a cited fact marks each citing brief `outdated` with the reason. Deleting a cited
  document redacts the items that cite it (`evidence_deleted`) before the memory is removed, and
  the deletion residue check covers brief evidence.
- **Delivery at T−2 h**: a brief made ahead is the meeting's `meeting_prep_due` card from
  `deliver_at` (start − 2 h, A19), titled "Your brief for … is ready", citing the event and up to
  two brief citations, with "Open brief". Before then the meeting gets no card unless the user
  asks ("Suggest now"). Meetings without a brief keep the 24 h document card.
- **API** (`api/routes_briefs.py`): `GET /briefs`, `POST /briefs {event_id | project_id}`,
  `GET /briefs/{id}` (marks viewed; `Cache-Control: no-store`; citations with source titles;
  feedback summary), `POST /briefs/{id}/feedback` (section usefulness 1–5, citation relevance,
  convincing, "something missing"; append-only). Unknown or another user's IDs are 404 before the
  body is checked. **SEC-08**: new `brief` class (burst 10, 6 per minute) for `POST /briefs`;
  feedback uses the `feedback` class; reads stay in the default class; policy version
  `2026-12-13.2`.
- **Web** (`apps/web`, wireframes §14): Briefs list and brief view, "Prepare me" on each upcoming
  calendar event and on a project's memory page, numbered citation chips opening the evidence
  inspector, "Not used in this brief" always visible, outdated / minimal / template notices,
  Regenerate, and the four kinds of feedback.

Migration `0035_meeting_briefs` (`down_revision = "0033_commitments_full"`; forward-only):

- `meeting_briefs`, `brief_items`, `brief_item_evidence`, `brief_feedback` (append-only), each
  with RLS (`app_rw` own rows, `eval_ro` synthetic users only) and in the isolation suite;
- the deferred "every item cited" trigger; `project_entity_id` cascades with the project;
- `agent_runs_workflow_check` widened with `meeting_brief` (0034's values kept).

## Tests and runs

Every model call is the scripted model (`ScriptedBriefModel`: grounded, invents a citation,
writes a person summary, or broken), never a real model.

| Test | Covers |
|---|---|
| `tests/unit/test_briefs.py` (18) | distinctive terms, keyword and `works_on` matching, project choice; window rules; temporal precision; why a source was unused and missing access (Gmail labels); uncertain owners become questions; the one uncited question; template talking points; grounding accepts cited text, refuses a person summary or invented citation; the prompt fences the slots; the scripted model cites only slot evidence |
| `tests/integration/test_briefs.py` (16) | **TC-4.12-05** complete brief from Calendar and uploads only, Drive and Gmail listed as not connected; **no person summary, no invented citation**; template on model failure; minimal brief with gaps; project brief without an event; **zero items from a source not allowed for planning**, and a source disallowed after generation hides its items and outdates the brief; Prepare me again replaces the live brief; feedback on sections, citations, convincing, missing; **TC-SEC-03 on the brief routes**: idempotent replay (no second model call), 403 without the CSRF token and from a foreign Origin (also on feedback), 429 with `Retry-After` per class, feedback in its own bucket; **TC-4.22-04/-05 through `agents/`**: the run is recorded in `agent_runs` with the pipeline's steps and the background limits, and a limit reached gives the template; **TC-4.7-07** a correction, its undo and a deletion each mark the brief outdated; change trigger within 72 h; background briefs and the hourly schedule; deletion redacts cited items; **delivery at T−2 h** |
| `tests/integration/test_isolation.py` | the four brief tables fail closed with no tenant; B can't read, view, give feedback on or prepare from A's brief |
| `tests/integration/test_meeting_briefs_migration.py` | upgrade from 0035's parent (found dynamically), tables, RLS, the citation trigger, append-only feedback, the widened workflow check |
| `tests/integration/test_agents.py`, `test_agent_runs_migration.py` | R8a's guardrail suites (TC-4.22-04, TC-4.22-05) re-run after `read_only_session` moved to module level |
| `tests/integration/test_suggestions.py` (15), plus the pipeline, memory, metrics, conflicts-undo and deletion tests touched by the new consumer | unchanged behaviour with `brief_refresher` and the T−2 h rule |
| `apps/web` vitest `briefs.test.tsx` (11) | citation numbering, gaps and banner text; every item has a chip; participants by role only; inspector fetches evidence itself; outdated → Regenerate; replaced → newer brief; minimal brief and the uncited question; four kinds of feedback with their bodies; 404; Prepare me for a project and its 409 refusal; Briefs list; axe |
| `apps/web/e2e/briefs.spec.ts` (Playwright + axe) | Prepare me on a calendar event opens a cited brief; chips on every item; Not used in this brief; feedback; an outdated brief explains why and regenerates |
| `eval/tests/test_mvp2_brief_adapter.py` (3) | E21 adapter: a brief that says what the gold says scores 1.0 on every part; each mistake moves only its own part |

Gate results on this branch (local, 2026-12-13; no CI run yet):

| Check | Result |
|---|---|
| `ruff check`, `ruff format --check` (`mvp1`) | passed |
| mypy: backend (285 files), eval (50 files) | no issues |
| backend `tests/unit` | 629 passed |
| targeted backend integration (`test_briefs`, `test_isolation`, `test_meeting_briefs_migration`, `test_agents`, `test_agent_runs_migration`) | 164 passed |
| `test_suggestions.py` (integration) | 15 passed |
| pipeline / memory / metrics / conflicts-undo / deletion tests touched by the new consumer | 28 passed |
| web lint, typecheck | passed |
| web vitest | 156 passed (24 files) |
| Playwright `e2e/briefs.spec.ts`; `documents-calendar.spec.ts` calendar test (touched) | 1 passed; 1 passed |
| eval `test_mvp2_brief_adapter.py` | 3 passed |
| `commit-policy.sh --range 7e9e98f..HEAD` | passed |

The full backend integration suite, the eval integration suite and the world-generator suite
were **not** run here (another test run and module build shared the PC).

**TC-SEC-05**: no dependency added; `uv.lock`, `requirements.txt` and `package-lock.json` are
unchanged, so the CI scans see the same inputs as the last passing run.

**OpenAPI**: additive only (3 paths, 29 schemas); `packages/api-client` regenerated;
`CHANGELOG-API.md` entry "2026-12-13 — MVP2 8 meeting briefs" with the changed suggestion and
outdated behaviour.

## Done-when (model-free)

| Done when | Shown by |
|---|---|
| every item has evidence (schema-enforced) | contract validator + deferred trigger (migration test); grounding unit tests; every integration brief checked item by item |
| zero items from a disallowed source | `test_zero_items_from_a_source_not_allowed_for_planning`; `test_a_source_disallowed_after_generation_hides_its_items_and_outdates_the_brief` |
| a complete brief with Calendar and uploads only | `test_a_complete_brief_from_calendar_and_uploads_only` |
| no free-form person summary | `test_no_free_form_person_summary_and_no_invented_citation`; unit grounding test |
| guardrail tests pass with the pipeline running through `agents/` | `test_agents.py`, `test_agent_runs_migration.py`; `test_the_pipeline_runs_under_the_agents_limits` |
| TC-4.7-07 | `test_a_correction_its_undo_and_a_deletion_mark_the_brief_outdated` |
| rate limits on brief routes | `test_brief_routes_are_rate_limited_csrf_checked_and_replayed` |

## Decisions

- Evidence kinds are `chunk`, `fact_version` and `calendar_event`; `brief_item_evidence` has no
  foreign key to `source_items` (a deletion redacts items itself, then the residue check proves
  nothing is left).
- Project resolution uses only projects with a planning-eligible fact or alias, so a project
  known only from a disallowed source is never named (the brief asks "Which project …?").
- Deleting the only document that names a project deletes the project entity, and its project
  briefs cascade with it.
- `brief_refresher` runs after `extractor` on `DOCUMENT_VERSION_PARSED`; the schedule ticks hourly
  in the scheduler loop.
- The E21 adapter keeps only the missing-access reasons the DS6a gold can express
  (`disconnected` and `unavailable` → `permission_lost`; label selections, exclusions and
  purpose choices left out). The gold has `too_large`, which the product never reports.

## Real-model measurement: E21 and brief p95 (Z4, 2026-12-15)

Z4 replays each DEV world through the product with the real extraction model and presses "Prepare me" on each base meeting scenario's calendar event at T−2 h: this pipeline with `brief` v2 on Qwen3.5-4B, then `GET /briefs/{id}` through R10's brief adapter, placed in the world by where each citation's evidence lies (`autonoetic_eval.mvp2.real_model`, part `briefs`).

| DEV (24 base briefs) | Value | Target |
|---|---|---|
| Contextual correctness | **0.042** | ≥ 0.8 |
| Traceability | 0.225 | ≥ 0.9 |
| Change recall / contradiction recall | 0.200 / 0.000 | ≥ 0.8 |
| Commitment F1 | 0.131 | — |
| Forbidden claims / misattributions | 6 / 0 | 0 / 0 |
| Missing access correct / on time | 0.833 / 1.0 | — |
| **Brief p95 (PERF-04)** | **11.05 s** (re-run 11.18 s) | < 30 s, **met** |

**E21 not met on DEV.** Every brief was generated by the model and passed grounding; the facts never reached the slots. Of the 70 items the gold requires, 51 were stored under another subject than the meeting's project (often the event itself, "Final report submission" `event_time`, or an unmerged variant of the course's name), 10 not stored with the gold value, and 9 under the project; 13 of 24 briefs resolved no project at all (all of DEV-02). 4 of the 6 forbidden claims are this pipeline's own change text naming the superseded value. Goes back to the gather by project (R8), merging a course's code and full name (R3) and the fact's subject in extraction (Z2's prompts). Reports: [DEV](../../mvp1/eval/reports/mvp2-z4-b-dev/README.md), [diagnostic re-run](../../mvp1/eval/reports/mvp2-z4-b-dev-rerun/README.md).

**VAL, run once (2026-12-15), 16 base briefs:** correctness **0.031**, traceability 0.200, change recall 0.333, contradiction recall 0.000, commitment F1 0.268, 1 forbidden claim, 0 misattributions; **brief p95 8.56 s (PERF-04 met)**. 28 of 43 required items under another subject, 9 of 16 briefs with no project. Report: [VAL](../../mvp1/eval/reports/mvp2-z4-b-val/README.md).

## Open items

- **E21 on DEV meeting gold with the real model**: measured in Z4 (2026-12-15, above):
  correctness DEV 0.042, VAL 0.031, not met (the gathered facts, not the prompt); brief p95
  DEV 11.05 s, VAL 8.56 s, met.
- **Brief prompt `brief/v1` and scorecard** (Z3): the pipeline uses prompt ID `meeting-brief`,
  version `1`, route `brief`; swap in Z3's prompt when it lands.
- Full backend integration and eval suites, and CI, after merge.
- Tracker row in README §16 is left to the coordinator.
